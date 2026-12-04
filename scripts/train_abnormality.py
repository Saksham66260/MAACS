import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_engine.abnormality.fusion_model import FusionGATNet, biometric_vector
from ai_engine.classification.base import ImageClassifier
from ai_engine.ingestion.loader import load_image_path
from ai_engine.measurements.biometry import z_score

LABELS = ["iugr", "microcephaly", "hydrocephalus"]


class AsymmetricLoss(nn.Module):
    def __init__(self, gamma_neg=4.0, gamma_pos=1.0, clip=0.05):
        super().__init__()
        self.gamma_neg = gamma_neg
        self.gamma_pos = gamma_pos
        self.clip = clip

    def forward(self, logits, targets):
        probs = torch.sigmoid(logits)
        probs_neg = (1 - probs + self.clip).clamp(max=1)
        loss_pos = targets * torch.log(probs.clamp(min=1e-8)) * (1 - probs) ** self.gamma_pos
        loss_neg = (1 - targets) * torch.log(probs_neg.clamp(min=1e-8)) * (1 - probs_neg) ** self.gamma_neg
        return -(loss_pos + loss_neg).mean()


def value(row, key):
    item = row.get(key)
    if item is None or (isinstance(item, float) and math.isnan(item)):
        return None
    return float(item)


def featurize(table, classifier, base_dir):
    embeddings, biometrics, gas, targets = [], [], [], []
    for _, row in table.iterrows():
        path = Path(row["image_path"])
        if not path.is_absolute():
            path = base_dir / path
        gray = load_image_path(path).gray
        embeddings.append(classifier.embed(gray)[0])
        ga = value(row, "ga_weeks")
        hc = value(row, "hc_mm")
        ac = value(row, "ac_mm")
        measurements = {
            "hc_z": z_score("HC", hc, ga)["z"] if hc and ga else None,
            "ac_z": z_score("AC", ac, ga)["z"] if ac and ga else None,
            "lvw_mm": value(row, "lvw_mm"),
        }
        bio, ga_tensor = biometric_vector(measurements, ga)
        biometrics.append(bio[0])
        gas.append(ga_tensor[0])
        targets.append(torch.tensor([float(row[label]) for label in LABELS]))
    return torch.stack(embeddings), torch.stack(biometrics), torch.stack(gas), torch.stack(targets)


def auc(scores, labels):
    order = np.argsort(scores)
    ranks = np.empty(len(scores))
    ranks[order] = np.arange(1, len(scores) + 1)
    positives = labels == 1
    n_pos, n_neg = positives.sum(), (~positives).sum()
    if n_pos == 0 or n_neg == 0:
        return None
    return float((ranks[positives].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def main():
    parser = argparse.ArgumentParser(description="Train the multi-label IUGR / microcephaly / hydrocephalus fusion model.")
    parser.add_argument("--csv", required=True, help="Columns: image_path, ga_weeks, hc_mm, ac_mm, lvw_mm, iugr, microcephaly, hydrocephalus")
    parser.add_argument("--epochs", type=int, default=150)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--val-fraction", type=float, default=0.2)
    parser.add_argument("--loss", choices=["asymmetric", "bce"], default="asymmetric")
    parser.add_argument("--version", default="1.0.0")
    parser.add_argument("--output", default=str(ROOT / "model_weights" / "abnormality_fusion.pth"))
    args = parser.parse_args()

    table = pd.read_csv(args.csv)
    missing = [c for c in ["image_path", "ga_weeks", *LABELS] if c not in table.columns]
    if missing:
        sys.exit(f"CSV is missing columns: {missing}")
    classifier = ImageClassifier("plane_classifier")
    print(f"Extracting embeddings for {len(table)} images")
    embedding, biometric, ga, target = featurize(table, classifier, Path(args.csv).resolve().parent)
    generator = torch.Generator().manual_seed(11)
    order = torch.randperm(len(target), generator=generator)
    cut = max(1, int(len(order) * args.val_fraction))
    val_idx, train_idx = order[:cut], order[cut:]

    model = FusionGATNet(embedding_dim=embedding.shape[1], num_labels=len(LABELS))
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-3)
    criterion = AsymmetricLoss() if args.loss == "asymmetric" else nn.BCEWithLogitsLoss()
    best = float("inf")
    best_state = None
    for epoch in range(args.epochs):
        model.train()
        optimizer.zero_grad()
        loss = criterion(model(embedding[train_idx], biometric[train_idx], ga[train_idx]), target[train_idx])
        loss.backward()
        optimizer.step()
        model.eval()
        with torch.no_grad():
            val_loss = criterion(model(embedding[val_idx], biometric[val_idx], ga[val_idx]), target[val_idx]).item()
        if val_loss < best:
            best = val_loss
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        if (epoch + 1) % 10 == 0:
            print(f"epoch {epoch + 1:4d} train {loss.item():.4f} val {val_loss:.4f}")
    model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        probs = torch.sigmoid(model(embedding[val_idx], biometric[val_idx], ga[val_idx])).numpy()
    metrics = {label: {"auc": auc(probs[:, i], target[val_idx][:, i].numpy())} for i, label in enumerate(LABELS)}
    torch.save({"state_dict": best_state, "labels": LABELS, "embedding_dim": int(embedding.shape[1]), "version": args.version, "metrics": metrics}, args.output)
    print(json.dumps(metrics, indent=2))
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()

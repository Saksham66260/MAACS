import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from torch.utils.data import DataLoader, Subset, WeightedRandomSampler
from torchvision import datasets, transforms

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_engine.classification.architectures import SUPPORTED_ARCHS, build_classifier, split_model
from scripts.metrics import classification_report

DEFAULT_OUTPUT = {"plane_classifier": "plane_classifier.pth", "brain_subplane": "brain_subplane_classifier.pth"}


class FocalLoss(nn.Module):
    def __init__(self, gamma=2.0, smoothing=0.05, weight=None):
        super().__init__()
        self.gamma = gamma
        self.smoothing = smoothing
        self.register_buffer("weight", weight)

    def forward(self, logits, target):
        num_classes = logits.shape[1]
        log_probs = F.log_softmax(logits, dim=1)
        with torch.no_grad():
            smooth = torch.full_like(log_probs, self.smoothing / max(1, num_classes - 1))
            smooth.scatter_(1, target.unsqueeze(1), 1 - self.smoothing)
        focal = (1 - log_probs.exp()) ** self.gamma
        loss = -(smooth * focal * log_probs)
        if self.weight is not None:
            loss = loss * self.weight.unsqueeze(0)
        return loss.sum(dim=1).mean()


def grayscale_loader(path):
    with open(path, "rb") as handle:
        return Image.open(handle).convert("L")


def build_transforms(size, mean, std):
    train = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.RandomApply([transforms.RandomAffine(degrees=12, translate=(0.06, 0.06), scale=(0.9, 1.1))], p=0.8),
        transforms.RandomHorizontalFlip(),
        transforms.ColorJitter(brightness=0.25, contrast=0.25),
        transforms.Grayscale(num_output_channels=3),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
        transforms.RandomErasing(p=0.15, scale=(0.02, 0.08)),
    ])
    evaluation = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.Grayscale(num_output_channels=3),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])
    return train, evaluation


def normalization(name):
    return ([0.5] * 3, [0.5] * 3) if name == "half" else ([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])


def set_backbone_trainable(model, trainable):
    _, head = split_model(model)
    head_ids = {id(p) for p in head.parameters()}
    for parameter in model.parameters():
        if id(parameter) not in head_ids:
            parameter.requires_grad = trainable


def set_head_dropout(model, rate):
    if rate is None:
        return
    _, head = split_model(model)
    for module in head.modules():
        if isinstance(module, nn.Dropout):
            module.p = rate


@torch.no_grad()
def predict(model, loader, device):
    model.eval()
    truth, predicted = [], []
    for images, labels in loader:
        predicted.extend(model(images.to(device)).argmax(1).cpu().tolist())
        truth.extend(labels.tolist())
    return truth, predicted


def stratified_folds(targets, folds, seed):
    rng = np.random.default_rng(seed)
    assignment = np.zeros(len(targets), dtype=int)
    targets = np.asarray(targets)
    for label in np.unique(targets):
        indices = np.where(targets == label)[0]
        rng.shuffle(indices)
        for position, index in enumerate(indices):
            assignment[index] = position % folds
    return [(np.where(assignment != k)[0], np.where(assignment == k)[0]) for k in range(folds)]


def train_model(train_data, val_data, targets, classes, hp, device, log=print):
    counts = Counter(targets)
    class_weight = torch.tensor([len(targets) / (len(classes) * max(1, counts[i])) for i in range(len(classes))], dtype=torch.float32)
    if hp["balanced_sampler"]:
        sampler = WeightedRandomSampler([1.0 / counts[t] for t in targets], num_samples=len(targets), replacement=True)
        train_loader = DataLoader(train_data, batch_size=hp["batch_size"], sampler=sampler, num_workers=hp["workers"])
        loss_weight = None
    else:
        train_loader = DataLoader(train_data, batch_size=hp["batch_size"], shuffle=True, num_workers=hp["workers"])
        loss_weight = class_weight
    val_loader = DataLoader(val_data, batch_size=hp["batch_size"], num_workers=hp["workers"])
    model = build_classifier(hp["arch"], len(classes), pretrained=hp["pretrained"]).to(device)
    set_head_dropout(model, hp.get("dropout"))
    criterion = FocalLoss(hp["gamma"], hp["smoothing"], loss_weight).to(device)
    best_f1, best_state, best_report, stale, history = -1.0, None, None, 0, []
    optimizer = scheduler = None
    for epoch in range(hp["epochs"]):
        frozen = hp["pretrained"] and epoch < hp["freeze_epochs"]
        set_backbone_trainable(model, not frozen)
        if optimizer is None or epoch == hp["freeze_epochs"]:
            params = [p for p in model.parameters() if p.requires_grad]
            optimizer = torch.optim.AdamW(params, lr=hp["lr"] * (3 if frozen else 1), weight_decay=hp["weight_decay"])
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, hp["epochs"] - epoch))
        model.train()
        started, running, seen = time.time(), 0.0, 0
        for images, labels in train_loader:
            images, labels = images.to(device), labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(model(images), labels)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            optimizer.step()
            running += loss.item() * images.size(0)
            seen += images.size(0)
        scheduler.step()
        report = classification_report(*predict(model, val_loader, device), classes)
        history.append({"epoch": epoch + 1, "loss": running / max(1, seen), "val_accuracy": report["accuracy"], "val_macro_f1": report["macro_f1"]})
        log(f"  epoch {epoch + 1:3d} loss {running / max(1, seen):.4f} acc {report['accuracy']:.4f} macroF1 {report['macro_f1']:.4f}{' [frozen backbone]' if frozen else ''} {time.time() - started:.0f}s")
        if report["macro_f1"] > best_f1:
            best_f1, best_report, stale = report["macro_f1"], report, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            stale += 1
            if stale >= hp["patience"]:
                log("  early stopping")
                break
    return best_state, best_report, history


def hyperparameters(args):
    return {
        "arch": args.arch,
        "pretrained": args.pretrained,
        "epochs": args.epochs,
        "freeze_epochs": args.freeze_epochs,
        "batch_size": args.batch_size,
        "lr": args.lr,
        "weight_decay": args.weight_decay,
        "gamma": args.gamma,
        "smoothing": args.smoothing,
        "dropout": args.dropout,
        "balanced_sampler": args.balanced_sampler,
        "workers": args.workers,
        "patience": args.patience,
    }


def load_datasets(data, size, norm):
    mean, std = normalization(norm)
    train_tf, eval_tf = build_transforms(size, mean, std)
    data = Path(data)
    train_aug = datasets.ImageFolder(data / "train", transform=train_tf, loader=grayscale_loader)
    train_eval = datasets.ImageFolder(data / "train", transform=eval_tf, loader=grayscale_loader)
    val = datasets.ImageFolder(data / "val", transform=eval_tf, loader=grayscale_loader)
    if train_aug.classes != val.classes:
        if not set(val.classes) <= set(train_aug.classes):
            sys.exit(f"Validation classes {val.classes} are not a subset of training classes {train_aug.classes}")
        missing = sorted(set(train_aug.classes) - set(val.classes))
        print(f"Warning: validation split has no images for {missing}")
        remap = {val.class_to_idx[c]: train_aug.class_to_idx[c] for c in val.classes}
        val.samples = [(path, remap[target]) for path, target in val.samples]
        val.imgs = val.samples
        val.targets = [target for _, target in val.samples]
        val.classes = train_aug.classes
        val.class_to_idx = train_aug.class_to_idx
    return train_aug, train_eval, val, mean, std


def parser():
    p = argparse.ArgumentParser(description="Train the MAACS plane or brain subplane classifier (focal loss, label smoothing, class-aware sampling, two-phase fine-tuning, optional k-fold cross-validation).")
    p.add_argument("--data", required=True, help="ImageFolder root with train/ and val/")
    p.add_argument("--task", choices=list(DEFAULT_OUTPUT), required=True)
    p.add_argument("--arch", choices=SUPPORTED_ARCHS, default="efficientnet_b3")
    p.add_argument("--pretrained", action="store_true", help="Start from ImageNet weights (downloaded once)")
    p.add_argument("--size", type=int, default=224)
    p.add_argument("--epochs", type=int, default=25)
    p.add_argument("--freeze-epochs", type=int, default=3)
    p.add_argument("--batch-size", type=int, default=32)
    p.add_argument("--lr", type=float, default=3e-4)
    p.add_argument("--weight-decay", type=float, default=1e-4)
    p.add_argument("--gamma", type=float, default=2.0)
    p.add_argument("--smoothing", type=float, default=0.05)
    p.add_argument("--dropout", type=float, default=None)
    p.add_argument("--balanced-sampler", action="store_true")
    p.add_argument("--normalization", choices=["half", "imagenet"], default="half")
    p.add_argument("--folds", type=int, default=1, help="k-fold cross-validation on the training split before the final model")
    p.add_argument("--cv-only", action="store_true")
    p.add_argument("--params", help="JSON file of hyperparameters from tune_hyperparameters.py")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--patience", type=int, default=6)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--version", default="1.1.0")
    p.add_argument("--output", default=None)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    hp = hyperparameters(args)
    if args.params:
        tuned = json.loads(Path(args.params).read_text())
        hp.update({k: v for k, v in tuned.get("best_params", tuned).items() if k in hp})
        print("Using tuned hyperparameters:", {k: hp[k] for k in tuned.get("best_params", tuned) if k in hp})
    train_aug, train_eval, val, mean, std = load_datasets(args.data, args.size, args.normalization)
    classes = train_aug.classes
    print(f"Device {device} · classes {classes} · train {dict(Counter(train_aug.targets))} · val {dict(Counter(val.targets))}")
    output = Path(args.output or ROOT / "model_weights" / DEFAULT_OUTPUT[args.task])
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = {"task": args.task, "hyperparameters": hp, "classes": classes}

    if args.folds > 1:
        fold_reports = []
        for k, (train_idx, val_idx) in enumerate(stratified_folds(train_aug.targets, args.folds, args.seed)):
            print(f"Fold {k + 1}/{args.folds}: {len(train_idx)} train / {len(val_idx)} validation")
            targets = [train_aug.targets[i] for i in train_idx]
            _, report, _ = train_model(Subset(train_aug, train_idx), Subset(train_eval, val_idx), targets, classes, hp, device)
            fold_reports.append(report)
        keys = ("accuracy", "macro_f1", "macro_precision", "macro_recall", "weighted_f1")
        summary["cross_validation"] = {
            "folds": args.folds,
            **{k: {"mean": float(np.mean([r[k] for r in fold_reports])), "std": float(np.std([r[k] for r in fold_reports]))} for k in keys},
            "per_fold": fold_reports,
        }
        cv = summary["cross_validation"]
        print(f"Cross-validation: accuracy {cv['accuracy']['mean']:.4f} ± {cv['accuracy']['std']:.4f} · macro F1 {cv['macro_f1']['mean']:.4f} ± {cv['macro_f1']['std']:.4f}")
        if args.cv_only:
            output.with_suffix(".cv.json").write_text(json.dumps(summary, indent=2))
            return summary

    print("Final training on the full training split, validated on the held-out split")
    state, report, history = train_model(train_aug, val, train_aug.targets, classes, hp, device)
    torch.save(
        {
            "state_dict": state,
            "arch": args.arch,
            "classes": classes,
            "version": args.version,
            "input_size": [args.size, args.size],
            "mean": mean,
            "std": std,
            "metrics": report,
            "hyperparameters": hp,
        },
        output,
    )
    summary.update(validation=report, history=history, checkpoint=str(output))
    output.with_suffix(".metrics.json").write_text(json.dumps(summary, indent=2))
    print(f"Validation accuracy {report['accuracy']:.4f} · macro F1 {report['macro_f1']:.4f}. Saved {output}")
    return summary


if __name__ == "__main__":
    main()

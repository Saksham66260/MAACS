import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_engine.classification.architectures import SUPPORTED_ARCHS
from scripts.train_classifier import load_datasets, train_model

SPACE = {
    "lr": [1e-4, 2e-4, 3e-4, 5e-4, 1e-3],
    "weight_decay": [1e-5, 1e-4, 5e-4, 1e-3],
    "batch_size": [16, 32, 48],
    "gamma": [0.0, 1.0, 2.0, 3.0],
    "smoothing": [0.0, 0.05, 0.1],
    "dropout": [0.2, 0.3, 0.4, 0.5],
    "balanced_sampler": [True, False],
}


def main():
    parser = argparse.ArgumentParser(description="Random-search hyperparameter tuning for the MAACS classifiers (learning rate, batch size, weight decay, dropout, focal gamma, label smoothing, sampler).")
    parser.add_argument("--data", required=True)
    parser.add_argument("--task", choices=["plane_classifier", "brain_subplane"], required=True)
    parser.add_argument("--arch", choices=SUPPORTED_ARCHS, default="efficientnet_b3")
    parser.add_argument("--pretrained", action="store_true")
    parser.add_argument("--trials", type=int, default=12)
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--size", type=int, default=224)
    parser.add_argument("--normalization", choices=["half", "imagenet"], default="half")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    train_aug, _, val, _, _ = load_datasets(args.data, args.size, args.normalization)
    trials = []
    for trial in range(args.trials):
        params = {k: random.choice(v) for k, v in SPACE.items()}
        hp = dict(params, arch=args.arch, pretrained=args.pretrained, epochs=args.epochs, freeze_epochs=min(2, args.epochs - 1), workers=args.workers, patience=args.epochs)
        print(f"Trial {trial + 1}/{args.trials}: {params}")
        _, report, _ = train_model(train_aug, val, train_aug.targets, train_aug.classes, hp, device)
        trials.append({"params": params, "macro_f1": report["macro_f1"], "accuracy": report["accuracy"]})
        print(f"  -> macro F1 {report['macro_f1']:.4f}")
    trials.sort(key=lambda t: -t["macro_f1"])
    best = trials[0]
    output = Path(args.output or ROOT / "model_weights" / f"{args.task}.tuning.json")
    output.write_text(json.dumps({"task": args.task, "arch": args.arch, "best_params": best["params"], "best_macro_f1": best["macro_f1"], "trials": trials}, indent=2))
    print(f"Best macro F1 {best['macro_f1']:.4f} with {best['params']}")
    print(f"Saved {output}. Train the final model with: python scripts/train_classifier.py --task {args.task} --data {args.data} --arch {args.arch} --params {output}")
    return float(np.mean([t["macro_f1"] for t in trials]))


if __name__ == "__main__":
    main()

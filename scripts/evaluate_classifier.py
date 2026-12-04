import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_engine.classification.base import ImageClassifier
from scripts.metrics import classification_report

EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


def main():
    parser = argparse.ArgumentParser(description="Evaluate an installed MAACS classifier on an ImageFolder split using the exact inference preprocessing.")
    parser.add_argument("--task", choices=["plane_classifier", "brain_subplane"], required=True)
    parser.add_argument("--data", required=True, help="Folder with one sub-folder per class")
    parser.add_argument("--uncertainty", action="store_true", help="Also compute MC Dropout statistics")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    classifier = ImageClassifier(args.task)
    classes = classifier.classes
    truth, predicted, flagged, stds = [], [], 0, []
    root = Path(args.data)
    for index, name in enumerate(classes):
        folder = root / name
        if not folder.exists():
            print(f"Missing class folder {folder}; skipping")
            continue
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in EXTENSIONS:
                continue
            gray = np.asarray(Image.open(path).convert("L"))
            result = classifier.predict(gray, with_uncertainty=args.uncertainty)
            truth.append(index)
            predicted.append(classes.index(result["label"]))
            if args.uncertainty:
                stds.append(result["uncertainty"]["predicted_class_std"])
                flagged += int(result["uncertainty"]["flagged"])
    report = classification_report(truth, predicted, classes)
    report["model"] = classifier.describe()
    if args.uncertainty and truth:
        report["uncertainty"] = {"mean_predicted_class_std": float(np.mean(stds)), "flagged_fraction": flagged / len(truth)}
    print(json.dumps({k: v for k, v in report.items() if k not in ("confusion_matrix",)}, indent=2))
    print("Confusion matrix (rows = truth):")
    for name, row in zip(classes, report["confusion_matrix"]):
        print(f"  {name:18s} {row}")
    output = Path(args.output or ROOT / f"{args.task}_metrics.json")
    output.write_text(json.dumps(report, indent=2))
    print(f"Saved {output}")


if __name__ == "__main__":
    main()

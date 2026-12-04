import argparse
import csv
import sys
from pathlib import Path

import cv2
import numpy as np


def read_volume(path):
    try:
        import SimpleITK as sitk
    except ImportError:
        sys.exit("SimpleITK is required: pip install SimpleITK")
    image = sitk.ReadImage(str(path))
    return sitk.GetArrayFromImage(image), image.GetSpacing()


def to_uint8(frame):
    frame = frame.astype(np.float32)
    lo, hi = np.percentile(frame, 0.5), np.percentile(frame, 99.5)
    return np.clip((frame - lo) / max(hi - lo, 1e-6) * 255, 0, 255).astype(np.uint8)


def main():
    parser = argparse.ArgumentParser(description="Convert ACOUSLIC-AI sweeps (.mha) into 2D abdomen image / mask pairs for AC segmentation training.")
    parser.add_argument("--source", required=True, help="ACOUSLIC-AI root containing images/ and masks/")
    parser.add_argument("--output", default="data/abdomen_ac")
    parser.add_argument("--max-frames", type=int, default=12, help="Frames kept per sweep")
    parser.add_argument("--include-suboptimal", action="store_true", help="Also keep frames labelled 2 (suboptimal plane)")
    args = parser.parse_args()

    source = Path(args.source)
    image_files = sorted((source / "images").rglob("*.mha"))
    mask_index = {p.name: p for p in (source / "masks").rglob("*.mha")}
    if not image_files:
        sys.exit(f"No .mha sweeps found under {source / 'images'}")
    out_images = Path(args.output) / "images"
    out_masks = Path(args.output) / "masks"
    out_images.mkdir(parents=True, exist_ok=True)
    out_masks.mkdir(parents=True, exist_ok=True)
    rows = []
    for image_path in image_files:
        mask_path = mask_index.get(image_path.name)
        if mask_path is None:
            continue
        volume, spacing = read_volume(image_path)
        labels, _ = read_volume(mask_path)
        wanted = (1, 2) if args.include_suboptimal else (1,)
        frames = [z for z in range(labels.shape[0]) if np.isin(labels[z], wanted).any()]
        if not frames:
            continue
        areas = np.array([np.isin(labels[z], wanted).sum() for z in frames])
        keep = [frames[i] for i in np.argsort(-areas)[: args.max_frames]]
        for z in sorted(keep):
            name = f"{image_path.stem}_{z:04d}.png"
            cv2.imwrite(str(out_images / name), to_uint8(volume[z]))
            cv2.imwrite(str(out_masks / name), (np.isin(labels[z], wanted) * 255).astype(np.uint8))
            rows.append({"filename": name, "pixel_spacing_mm": float(spacing[0]), "label": int(labels[z].max())})
        print(f"{image_path.name}: {len(keep)} frames")
    with open(Path(args.output) / "pixel_spacing.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["filename", "pixel_spacing_mm", "label"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} image/mask pairs to {Path(args.output).resolve()}")


if __name__ == "__main__":
    main()

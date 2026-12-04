import argparse
import json
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_engine.measurements.geometry import ellipse_dict, ellipse_measurements, fit_ellipse_to_mask
from ai_engine.segmentation.base import build_segmentation_model
from scripts.metrics import dice_iou

TASKS = {
    "head_hc": {"arch": "unetplusplus", "encoder": "resnet34", "file": "hc_unetpp_resnet34.pth"},
    "ventricular_lvw": {"arch": "unet", "encoder": "resnet18", "file": "lvw_unet_resnet18.pth"},
    "abdomen_ac": {"arch": "unetplusplus", "encoder": "resnet34", "file": "ac_unetpp_resnet34.pth"},
}
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)


def filled_from_outline(outline):
    binary = (outline > 127).astype(np.uint8)
    points = cv2.findNonZero(binary)
    mask = np.zeros_like(binary)
    if points is None or len(points) < 5:
        return mask
    ellipse = cv2.fitEllipse(points)
    cv2.ellipse(mask, ellipse, 1, thickness=cv2.FILLED)
    return mask


def collect_pairs(args):
    pairs = []
    spacing = {}
    if args.hc18:
        root = Path(args.hc18)
        for annotation in sorted(root.glob("*_Annotation.png")):
            image = annotation.with_name(annotation.name.replace("_Annotation", ""))
            if image.exists():
                pairs.append((image, annotation, True))
        csv = next(iter(root.parent.glob("*pixel_size*.csv")), None) or next(iter(root.glob("*pixel_size*.csv")), None)
        if csv is not None:
            table = pd.read_csv(csv)
            for _, row in table.iterrows():
                spacing[row["filename"]] = (float(row["pixel size(mm)"]), float(row.get("head circumference (mm)", np.nan)))
    else:
        images = Path(args.images)
        masks = Path(args.masks)
        for image in sorted(p for p in images.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}):
            candidates = [masks / image.name, masks / f"{image.stem}.png", masks / f"{image.stem}_mask.png"]
            mask = next((c for c in candidates if c.exists()), None)
            if mask is not None:
                pairs.append((image, mask, args.outline_masks))
    return pairs, spacing


class SegmentationDataset(Dataset):
    def __init__(self, pairs, size, augment):
        self.pairs = pairs
        self.height, self.width = size
        self.augment = augment

    def __len__(self):
        return len(self.pairs)

    def __getitem__(self, index):
        image_path, mask_path, outline = self.pairs[index]
        image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        raw = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
        mask = filled_from_outline(raw) if outline else (raw > 127).astype(np.uint8)
        image = cv2.resize(image, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
        mask = cv2.resize(mask, (self.width, self.height), interpolation=cv2.INTER_NEAREST)
        if self.augment:
            if random.random() < 0.5:
                image, mask = image[:, ::-1], mask[:, ::-1]
            if random.random() < 0.3:
                image, mask = image[::-1], mask[::-1]
            if random.random() < 0.7:
                angle = random.uniform(-20, 20)
                scale = random.uniform(0.85, 1.15)
                matrix = cv2.getRotationMatrix2D((self.width / 2, self.height / 2), angle, scale)
                matrix[:, 2] += [random.uniform(-0.06, 0.06) * self.width, random.uniform(-0.06, 0.06) * self.height]
                image = cv2.warpAffine(np.ascontiguousarray(image), matrix, (self.width, self.height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
                mask = cv2.warpAffine(np.ascontiguousarray(mask), matrix, (self.width, self.height), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
            if random.random() < 0.6:
                alpha = random.uniform(0.75, 1.3)
                beta = random.uniform(-25, 25)
                image = np.clip(image.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)
            if random.random() < 0.3:
                noise = np.random.gamma(4.0, 0.25, image.shape).astype(np.float32)
                image = np.clip(image.astype(np.float32) * noise, 0, 255).astype(np.uint8)
        array = np.stack([np.ascontiguousarray(image).astype(np.float32) / 255.0] * 3, axis=0)
        array = (array - MEAN) / STD
        return torch.from_numpy(array), torch.from_numpy(np.ascontiguousarray(mask)[None].astype(np.float32)), image_path.name


def dice_bce(logits, target):
    bce = F.binary_cross_entropy_with_logits(logits, target)
    probs = torch.sigmoid(logits)
    intersection = (probs * target).sum(dim=(1, 2, 3))
    dice = 1 - (2 * intersection + 1) / (probs.sum(dim=(1, 2, 3)) + target.sum(dim=(1, 2, 3)) + 1)
    return bce + dice.mean()


@torch.no_grad()
def validate(model, loader, device, spacing, task):
    model.eval()
    dices, ious, errors = [], [], []
    for images, masks, names in loader:
        probs = torch.sigmoid(model(images.to(device))).cpu().numpy()
        for prob, mask, name in zip(probs, masks.numpy(), names):
            predicted = prob[0] >= 0.5
            dice, iou = dice_iou(predicted, mask[0] > 0.5)
            dices.append(dice)
            ious.append(iou)
            if task == "head_hc" and name in spacing:
                image = cv2.imread(str(next(p for p in loader.dataset.pairs if p[0].name == name)[0]), cv2.IMREAD_GRAYSCALE)
                full = cv2.resize(predicted.astype(np.uint8), (image.shape[1], image.shape[0]), interpolation=cv2.INTER_NEAREST)
                ellipse, _ = fit_ellipse_to_mask(full)
                pixel, reference = spacing[name]
                if ellipse is not None and not np.isnan(reference):
                    errors.append(abs(ellipse_measurements(ellipse_dict(ellipse))["circumference_px"] * pixel - reference))
    result = {"dice": float(np.mean(dices)), "iou": float(np.mean(ious))}
    if errors:
        result["hc_mae_mm"] = float(np.mean(errors))
    return result


def main():
    parser = argparse.ArgumentParser(description="Train HC, LVW or AC segmentation models used by MAACS.")
    parser.add_argument("--task", choices=list(TASKS), required=True)
    parser.add_argument("--hc18", help="HC18 training_set folder (images with *_Annotation.png ellipse outlines)")
    parser.add_argument("--images", help="Folder of images")
    parser.add_argument("--masks", help="Folder of binary masks with matching file names")
    parser.add_argument("--outline-masks", action="store_true", help="Masks are ellipse outlines that should be filled")
    parser.add_argument("--size", type=int, nargs=2, default=[320, 480], metavar=("HEIGHT", "WIDTH"))
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--val-fraction", type=float, default=0.15)
    parser.add_argument("--encoder-weights", default=None, help="e.g. imagenet (downloads once)")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--patience", type=int, default=12)
    parser.add_argument("--version", default="1.0.0")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if not args.hc18 and not (args.images and args.masks):
        sys.exit("Provide --hc18 or both --images and --masks")

    random.seed(7)
    torch.manual_seed(7)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    pairs, spacing = collect_pairs(args)
    if len(pairs) < 4:
        sys.exit(f"Found only {len(pairs)} image/mask pairs")
    random.shuffle(pairs)
    cut = max(1, int(len(pairs) * args.val_fraction))
    val_pairs, train_pairs = pairs[:cut], pairs[cut:]
    print(f"{len(train_pairs)} training and {len(val_pairs)} validation pairs")
    size = tuple(args.size)
    train_loader = DataLoader(SegmentationDataset(train_pairs, size, True), batch_size=args.batch_size, shuffle=True, num_workers=args.workers, drop_last=True)
    val_loader = DataLoader(SegmentationDataset(val_pairs, size, False), batch_size=args.batch_size, num_workers=args.workers)

    spec = TASKS[args.task]
    model = build_segmentation_model(spec["arch"], spec["encoder"], encoder_weights=args.encoder_weights).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, total_steps=args.epochs * max(1, len(train_loader)))
    output = Path(args.output or ROOT / "model_weights" / spec["file"])
    output.parent.mkdir(parents=True, exist_ok=True)
    best = -1.0
    stale = 0
    history = []
    for epoch in range(args.epochs):
        model.train()
        started = time.time()
        total = 0.0
        for images, masks, _ in train_loader:
            images, masks = images.to(device), masks.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = dice_bce(model(images), masks)
            loss.backward()
            optimizer.step()
            scheduler.step()
            total += loss.item()
        metrics = validate(model, val_loader, device, spacing, args.task)
        history.append({"epoch": epoch + 1, "loss": total / max(1, len(train_loader)), **metrics})
        print(f"epoch {epoch + 1:3d} loss {total / max(1, len(train_loader)):.4f} " + " ".join(f"{k} {v:.4f}" for k, v in metrics.items()) + f" {time.time() - started:.0f}s")
        if metrics["dice"] > best:
            best = metrics["dice"]
            stale = 0
            torch.save({"state_dict": model.state_dict(), "arch": spec["arch"], "encoder": spec["encoder"], "input_size": list(size), "version": args.version, "metrics": metrics, "epoch": epoch + 1}, output)
        else:
            stale += 1
            if stale >= args.patience:
                print("Early stopping")
                break
    output.with_suffix(".metrics.json").write_text(json.dumps({"best_dice": best, "history": history}, indent=2))
    print(f"Best Dice {best:.4f}. Saved {output}. MAACS uses it for new analyses automatically.")


if __name__ == "__main__":
    main()

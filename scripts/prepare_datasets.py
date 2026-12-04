import argparse
import random
import shutil
import sys
from pathlib import Path

import pandas as pd

PLANE_MAP = {"fetal brain": "head", "fetal abdomen": "abdomen"}
SUBPLANE_MAP = {"trans-thalamic": "transthalamic", "trans-cerebellum": "transcerebellar", "trans-ventricular": "transventricular"}


def split(items, val_fraction, seed):
    items = sorted(items)
    random.Random(seed).shuffle(items)
    cut = int(round(len(items) * (1 - val_fraction)))
    return items[:cut], items[cut:]


def copy_group(rows, image_dir, out_dir, label, subset):
    target = out_dir / subset / label
    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for name in rows:
        source = image_dir / f"{name}.png"
        if source.exists():
            shutil.copy2(source, target / source.name)
            copied += 1
    return copied


def patient_split(df, val_fraction, seed, label_column):
    dominant = df.groupby("Patient_num")[label_column].agg(lambda s: s.value_counts().index[0])
    train_patients, val_patients = set(), set()
    for _, patients in dominant.groupby(dominant):
        members = sorted(patients.index.tolist())
        if len(members) == 1:
            train_patients.update(members)
            continue
        train, val = split(members, val_fraction, seed)
        if not val:
            val, train = train[-1:], train[:-1]
        train_patients.update(train)
        val_patients.update(val)
    return train_patients, val_patients


def main():
    parser = argparse.ArgumentParser(description="Build ImageFolder datasets from FETAL_PLANES_DB for the plane and brain subplane classifiers.")
    parser.add_argument("--source", required=True, help="Folder containing FETAL_PLANES_DB_data.csv and Images/")
    parser.add_argument("--output", default="data")
    parser.add_argument("--val-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--use-official-split", action="store_true", help="Use the Train column of the CSV instead of a patient-level random split")
    args = parser.parse_args()

    source = Path(args.source)
    csv = source / "FETAL_PLANES_DB_data.csv"
    images = source / "Images"
    if not csv.exists() or not images.exists():
        sys.exit(f"Expected {csv} and {images}")
    df = pd.read_csv(csv, sep=";")
    df.columns = [c.strip() for c in df.columns]
    df["plane_class"] = df["Plane"].str.strip().str.lower().map(PLANE_MAP).fillna("other")
    if args.use_official_split and "Train" in df.columns:
        df["subset"] = df["Train"].map(lambda v: "train" if int(v) == 1 else "val")
    else:
        train_patients, _ = patient_split(df, args.val_fraction, args.seed, "plane_class")
        df["subset"] = df["Patient_num"].map(lambda p: "train" if p in train_patients else "val")

    output = Path(args.output)
    plane_dir = output / "plane"
    subplane_dir = output / "brain_subplane"
    for directory in (plane_dir, subplane_dir):
        if directory.exists():
            shutil.rmtree(directory)

    for (subset, label), group in df.groupby(["subset", "plane_class"]):
        count = copy_group(group["Image_name"].tolist(), images, plane_dir, label, subset)
        print(f"plane      {subset:5s} {label:18s} {count}")

    brain = df[df["plane_class"] == "head"].copy()
    brain["sub_class"] = brain["Brain_plane"].str.strip().str.lower().map(SUBPLANE_MAP)
    brain = brain.dropna(subset=["sub_class"])
    if not (args.use_official_split and "Train" in df.columns):
        brain_train, _ = patient_split(brain, args.val_fraction, args.seed + 1, "sub_class")
        brain["subset"] = brain["Patient_num"].map(lambda p: "train" if p in brain_train else "val")
    for (subset, label), group in brain.groupby(["subset", "sub_class"]):
        count = copy_group(group["Image_name"].tolist(), images, subplane_dir, label, subset)
        print(f"subplane   {subset:5s} {label:18s} {count}")
    print(f"Datasets written to {output.resolve()}")


if __name__ == "__main__":
    main()

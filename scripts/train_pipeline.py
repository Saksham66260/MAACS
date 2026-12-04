import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
WEIGHTS = ROOT / "model_weights"

OVERRIDES = {
    "fetal_planes_db": "--fetal-planes-db",
    "plane_imagefolder": "--plane-data",
    "subplane_imagefolder": "--subplane-data",
    "hc18_training_set": "--hc18",
    "lvw_images": "--lvw-images",
    "lvw_masks": "--lvw-masks",
    "acouslic_root": "--acouslic",
    "ac_images": "--ac-images",
    "ac_masks": "--ac-masks",
    "abnormality_csv": "--abnormality-csv",
}


class Runner:
    def __init__(self, log_dir, stop_on_error):
        self.log_dir = log_dir
        self.stop_on_error = stop_on_error
        self.results = []

    def run(self, name, script, arguments):
        command = [sys.executable, str(SCRIPTS / script), *[str(a) for a in arguments]]
        log_path = self.log_dir / f"{len(self.results) + 1:02d}_{name}.log"
        print(f"\n=== {name} ===\n$ {' '.join(command)}")
        started = time.time()
        with open(log_path, "w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in process.stdout:
                sys.stdout.write(line)
                log.write(line)
            code = process.wait()
        entry = {"step": name, "ok": code == 0, "seconds": round(time.time() - started, 1), "log": str(log_path)}
        self.results.append(entry)
        if code != 0:
            print(f"!!! {name} failed (exit {code}); see {log_path}")
            if self.stop_on_error:
                raise SystemExit(code)
        return code == 0


def present(value):
    return bool(value) and Path(value).exists()


def backup(filename):
    target = WEIGHTS / filename
    if target.exists():
        shutil.copy2(target, WEIGHTS / f"{target.stem}.previous{target.suffix}")


def classifier_step(runner, task, data, cfg, quick):
    if not cfg.get("enabled", True) or not present(data):
        print(f"--- skipping {task}: no dataset")
        return
    epochs = 1 if quick else cfg.get("epochs", 25)
    common = ["--task", task, "--data", data, "--arch", cfg.get("arch", "efficientnet_b3"), "--batch-size", cfg.get("batch_size", 32), "--workers", 0 if quick else 2]
    if cfg.get("pretrained"):
        common.append("--pretrained")
    params = None
    if cfg.get("tune_trials", 0) > 0:
        params = WEIGHTS / f"{task}.tuning.json"
        tune = ["--trials", 1 if quick else cfg["tune_trials"], "--epochs", 1 if quick else max(2, epochs // 4), "--output", params]
        tune_args = ["--task", task, "--data", data, "--arch", cfg.get("arch", "efficientnet_b3"), "--workers", 0 if quick else 2]
        if cfg.get("pretrained"):
            tune_args.append("--pretrained")
        if not runner.run(f"{task}_tuning", "tune_hyperparameters.py", tune_args + tune):
            params = None
    train = common + ["--epochs", epochs, "--patience", 6]
    if cfg.get("balanced_sampler"):
        train.append("--balanced-sampler")
    if cfg.get("folds", 1) > 1:
        train += ["--folds", 2 if quick else cfg["folds"]]
    if params:
        train += ["--params", params]
    backup("plane_classifier.pth" if task == "plane_classifier" else "brain_subplane_classifier.pth")
    if runner.run(task, "train_classifier.py", train):
        runner.run(f"{task}_evaluation", "evaluate_classifier.py", ["--task", task, "--data", Path(data) / "val", "--uncertainty", "--output", WEIGHTS / f"{task}.evaluation.json"])


def segmentation_step(runner, task, cfg, quick, filename, hc18=None, images=None, masks=None):
    if not cfg.get("enabled", True):
        return
    if hc18 and present(hc18):
        data = ["--hc18", hc18]
    elif present(images) and present(masks):
        data = ["--images", images, "--masks", masks]
    else:
        print(f"--- skipping {task}: no dataset")
        return
    arguments = ["--task", task, *data, "--epochs", 1 if quick else cfg.get("epochs", 60), "--batch-size", cfg.get("batch_size", 8), "--workers", 0 if quick else 2]
    if quick:
        arguments += ["--size", 128, 192]
    if cfg.get("encoder_weights") and not quick:
        arguments += ["--encoder-weights", cfg["encoder_weights"]]
    backup(filename)
    runner.run(task, "train_segmentation.py", arguments)


def main():
    parser = argparse.ArgumentParser(description="Run the complete MAACS training pipeline: dataset preparation, hyperparameter tuning, cross-validation, training and evaluation of every model, installing the results into model_weights/.")
    parser.add_argument("--config", default=str(ROOT / "configs" / "training.yaml"))
    for key, flag in OVERRIDES.items():
        parser.add_argument(flag, dest=key)
    parser.add_argument("--only", nargs="+", choices=["plane_classifier", "brain_subplane", "head_hc", "ventricular_lvw", "abdomen_ac", "abnormality_fusion"])
    parser.add_argument("--quick", action="store_true", help="One epoch per stage to check that every dataset and step is wired correctly")
    parser.add_argument("--stop-on-error", action="store_true")
    args = parser.parse_args()

    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    data = dict(config.get("datasets") or {})
    for key in OVERRIDES:
        if getattr(args, key):
            data[key] = getattr(args, key)
    only = set(args.only or [])
    wanted = lambda name: not only or name in only

    log_dir = ROOT / "storage" / "training" / datetime.now().strftime("%Y%m%d_%H%M%S")
    log_dir.mkdir(parents=True, exist_ok=True)
    runner = Runner(log_dir, args.stop_on_error)
    WEIGHTS.mkdir(exist_ok=True)

    plane_data = data.get("plane_imagefolder")
    subplane_data = data.get("subplane_imagefolder")
    if present(data.get("fetal_planes_db")) and (wanted("plane_classifier") or wanted("brain_subplane")):
        prepared = ROOT / "storage" / "datasets"
        if runner.run("prepare_fetal_planes", "prepare_datasets.py", ["--source", data["fetal_planes_db"], "--output", prepared]):
            plane_data = plane_data or str(prepared / "plane")
            subplane_data = subplane_data or str(prepared / "brain_subplane")

    if wanted("plane_classifier"):
        classifier_step(runner, "plane_classifier", plane_data, config.get("plane_classifier", {}), args.quick)
    if wanted("brain_subplane"):
        classifier_step(runner, "brain_subplane", subplane_data, config.get("brain_subplane", {}), args.quick)
    if wanted("head_hc"):
        segmentation_step(runner, "head_hc", config.get("head_hc", {}), args.quick, "hc_unetpp_resnet34.pth", hc18=data.get("hc18_training_set"))
    if wanted("ventricular_lvw"):
        segmentation_step(runner, "ventricular_lvw", config.get("ventricular_lvw", {}), args.quick, "lvw_unet_resnet18.pth", images=data.get("lvw_images"), masks=data.get("lvw_masks"))
    if wanted("abdomen_ac"):
        ac_images, ac_masks = data.get("ac_images"), data.get("ac_masks")
        if present(data.get("acouslic_root")) and not (present(ac_images) and present(ac_masks)):
            prepared = ROOT / "storage" / "datasets" / "abdomen_ac"
            if runner.run("prepare_acouslic", "prepare_acouslic.py", ["--source", data["acouslic_root"], "--output", prepared]):
                ac_images, ac_masks = str(prepared / "images"), str(prepared / "masks")
        segmentation_step(runner, "abdomen_ac", config.get("abdomen_ac", {}), args.quick, "ac_unetpp_resnet34.pth", images=ac_images, masks=ac_masks)
    fusion_cfg = config.get("abnormality_fusion", {})
    if wanted("abnormality_fusion") and fusion_cfg.get("enabled", True):
        if present(data.get("abnormality_csv")):
            backup("abnormality_fusion.pth")
            runner.run("abnormality_fusion", "train_abnormality.py", ["--csv", data["abnormality_csv"], "--epochs", 5 if args.quick else fusion_cfg.get("epochs", 150)])
        else:
            print("--- skipping abnormality_fusion: no labelled CSV")

    runner.run("installed_models", "manage.py", ["check-models"])
    summary = {"finished_at": datetime.now().isoformat(timespec="seconds"), "steps": runner.results}
    (log_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print("\n=== Summary ===")
    for step in runner.results:
        print(f"  {'OK  ' if step['ok'] else 'FAIL'} {step['step']:28s} {step['seconds']:>8.1f}s")
    print(f"Logs: {log_dir}")
    print("Trained weights are installed in model_weights/ and are used by the running app for new analyses.")
    if any(not s["ok"] for s in runner.results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

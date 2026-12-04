import os
from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def project_path(value):
    path = Path(value)
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def _config_dir():
    return Path(os.environ.get("MAACS_CONFIG_DIR", PROJECT_ROOT / "configs"))


@lru_cache(maxsize=1)
def model_config():
    with open(_config_dir() / "models.yaml", "r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    weights_dir = os.environ.get("MAACS_MODEL_DIR")
    for spec in data["models"].values():
        if weights_dir and spec.get("weights"):
            spec["weights"] = str(Path(weights_dir) / Path(spec["weights"]).name)
    return data


@lru_cache(maxsize=1)
def clinical_config():
    with open(_config_dir() / "clinical.yaml", "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def model_spec(name):
    return model_config()["models"][name]


def pipeline_version():
    return model_config()["pipeline_version"]


def preprocessing_version():
    return model_config()["preprocessing_version"]


def device():
    requested = os.environ.get("MAACS_DEVICE", "auto").lower()
    import torch

    if requested == "cpu":
        return torch.device("cpu")
    if requested.startswith("cuda") and torch.cuda.is_available():
        return torch.device(requested)
    if requested == "auto" and torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")

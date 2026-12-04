import logging
import tempfile
import zipfile
from pathlib import Path

import torch
import torch.nn as nn
from torchvision import models

logger = logging.getLogger("maacs.models")

SUPPORTED_ARCHS = (
    "mobilenet_v3_small_plane",
    "mobilenet_v3_small",
    "mobilenet_v3_large",
    "efficientnet_b0",
    "efficientnet_b1",
    "efficientnet_b2",
    "efficientnet_b3",
    "efficientnet_b4",
    "efficientnet_b5",
    "resnet18",
    "resnet34",
    "resnet50",
)

TIMM_CANDIDATES = (
    "efficientnet_b0",
    "efficientnet_b1",
    "efficientnet_b2",
    "efficientnet_b3",
    "efficientnet_b4",
    "efficientnet_b5",
    "tf_efficientnet_b0",
    "tf_efficientnet_b3",
    "tf_efficientnet_b5",
)

STATE_KEYS = ("state_dict", "model_state_dict", "model_state", "model", "net", "weights", "params")
PREFIXES = ("module.", "model.", "net.", "network.", "_orig_mod.")


class TimmClassifier(nn.Module):
    def __init__(self, name, num_classes, pretrained=False):
        super().__init__()
        import timm

        self.timm_name = name
        self.net = timm.create_model(name, pretrained=pretrained, num_classes=num_classes)
        self.head = nn.Sequential(nn.Dropout(float(getattr(self.net, "drop_rate", 0.0) or 0.2)), self.net.get_classifier())

    def pooled(self, x):
        return self.net.forward_head(self.net.forward_features(x), pre_logits=True)

    def forward(self, x):
        return self.head(self.pooled(x))


def build_classifier(arch, num_classes, pretrained=False):
    weights = "DEFAULT" if pretrained else None
    if arch.startswith("timm:"):
        return TimmClassifier(arch.split(":", 1)[1], num_classes, pretrained)
    if arch == "mobilenet_v3_small_plane":
        model = models.mobilenet_v3_small(weights=weights)
        model.classifier[3] = nn.Sequential(nn.Linear(1024, 512), nn.ReLU(), nn.Dropout(0.3), nn.Linear(512, num_classes))
    elif arch in ("mobilenet_v3_small", "mobilenet_v3_large"):
        model = getattr(models, arch)(weights=weights)
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, num_classes)
    elif arch.startswith("efficientnet_b"):
        model = getattr(models, arch)(weights=weights)
        model.classifier[1] = nn.Linear(model.classifier[1].in_features, num_classes)
    elif arch in ("resnet18", "resnet34", "resnet50"):
        model = getattr(models, arch)(weights=weights)
        model.fc = nn.Sequential(nn.Dropout(0.3), nn.Linear(model.fc.in_features, num_classes))
    else:
        raise ValueError(f"Unsupported classifier architecture: {arch}")
    return model


def feature_layer(model):
    if isinstance(model, TimmClassifier):
        net = model.net
        for name in ("bn2", "conv_head", "norm"):
            if hasattr(net, name):
                return getattr(net, name)
        raise ValueError("Cannot determine the feature layer for this timm model")
    if hasattr(model, "features"):
        return model.features[-1]
    if hasattr(model, "layer4"):
        return model.layer4[-1]
    raise ValueError("Cannot determine the feature layer for this model")


def split_model(model):
    if isinstance(model, TimmClassifier):
        return model.pooled, model.head
    if hasattr(model, "features") and hasattr(model, "classifier"):
        def backbone(x):
            return torch.flatten(model.avgpool(model.features(x)), 1)

        return backbone, model.classifier
    if hasattr(model, "layer4"):
        def backbone(x):
            x = model.maxpool(model.relu(model.bn1(model.conv1(x))))
            x = model.layer4(model.layer3(model.layer2(model.layer1(x))))
            return torch.flatten(model.avgpool(x), 1)

        return backbone, model.fc
    raise ValueError("Cannot split this model into backbone and head")


def _materialize(path):
    path = Path(path)
    if path.is_file():
        return path, None
    if path.is_dir():
        handle = tempfile.NamedTemporaryFile(suffix=".pth", delete=False)
        handle.close()
        target = Path(handle.name)
        with zipfile.ZipFile(target, "w") as archive:
            for item in path.rglob("*"):
                if item.is_file():
                    archive.write(item, item.relative_to(path.parent))
        return target, target
    raise FileNotFoundError(f"Checkpoint not found: {path}")


def _strip(key):
    changed = True
    while changed:
        changed = False
        for prefix in PREFIXES:
            if key.startswith(prefix):
                key = key[len(prefix):]
                changed = True
    return key


def read_checkpoint(path):
    resolved, temporary = _materialize(path)
    try:
        checkpoint = torch.load(resolved, map_location="cpu", weights_only=False)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    meta = {}
    state = checkpoint
    if isinstance(checkpoint, nn.Module):
        meta = {"module_class": type(checkpoint).__name__}
        state = checkpoint.state_dict()
    elif isinstance(checkpoint, dict):
        for key in STATE_KEYS:
            value = checkpoint.get(key)
            if isinstance(value, nn.Module):
                state = value.state_dict()
                meta = {k: v for k, v in checkpoint.items() if k != key}
                break
            if isinstance(value, dict) and value and all(isinstance(v, torch.Tensor) for v in value.values()):
                state = value
                meta = {k: v for k, v in checkpoint.items() if k != key}
                break
    if not isinstance(state, dict):
        raise ValueError(f"Unrecognised checkpoint format in {path}")
    cleaned = {_strip(k): v for k, v in state.items() if isinstance(v, torch.Tensor)}
    if not cleaned:
        raise ValueError(f"No tensors found in checkpoint {path}")
    return cleaned, meta


def _get_module(model, path):
    module = model
    for part in path.split("."):
        if not hasattr(module, part) and not (part.isdigit() and isinstance(module, nn.Sequential)):
            return None
        module = module[int(part)] if part.isdigit() and isinstance(module, nn.Sequential) else getattr(module, part)
    return module


def _set_module(model, path, new):
    parent_path, _, name = path.rpartition(".")
    parent = _get_module(model, parent_path) if parent_path else model
    if name.isdigit() and isinstance(parent, nn.Sequential):
        parent[int(name)] = new
    else:
        setattr(parent, name, new)


def _build_from_state(state, prefix):
    weight = state.get(f"{prefix}.weight")
    if weight is not None:
        if weight.ndim == 2:
            return nn.Linear(weight.shape[1], weight.shape[0], bias=f"{prefix}.bias" in state)
        if weight.ndim == 1 and f"{prefix}.running_mean" in state:
            return nn.BatchNorm1d(weight.shape[0])
        if weight.ndim == 1:
            return nn.LayerNorm(weight.shape[0])
    indices = sorted({int(k[len(prefix) + 1:].split(".")[0]) for k in state if k.startswith(prefix + ".") and k[len(prefix) + 1:].split(".")[0].isdigit()})
    if not indices:
        return None
    layers = []
    previous_linear = False
    for i in range(indices[-1] + 1):
        if i in indices:
            layer = _build_from_state(state, f"{prefix}.{i}")
            layers.append(layer)
            previous_linear = isinstance(layer, (nn.Linear, nn.Sequential))
        else:
            layers.append(nn.ReLU() if previous_linear else nn.Dropout(0.3))
            previous_linear = False
    return nn.Sequential(*layers)


def adapt_to_state(model, state):
    model_keys = model.state_dict()
    problems = [k for k in state if k not in model_keys or model_keys[k].shape != state[k].shape]
    replaced = set()
    for key in problems:
        parts = key.split(".")[:-1]
        for depth in range(len(parts), 0, -1):
            path = ".".join(parts[:depth])
            module = _get_module(model, path)
            if module is not None and path not in replaced:
                if isinstance(module, (nn.Linear, nn.Sequential, nn.BatchNorm1d, nn.LayerNorm)):
                    built = _build_from_state(state, path)
                    if built is not None:
                        _set_module(model, path, built)
                        replaced.add(path)
                break
    return model


def infer_num_classes(state, fallback):
    candidates = [(k, v) for k, v in state.items() if k.endswith(".weight") and v.ndim == 2]
    if not candidates:
        return fallback
    return int(candidates[-1][1].shape[0])


def _try_load(arch, num_classes, state):
    model = build_classifier(arch, num_classes)
    try:
        model.load_state_dict(state, strict=True)
        return model
    except RuntimeError:
        pass
    model = adapt_to_state(model, state)
    model.load_state_dict(state, strict=True)
    return model


def _timm_state(state):
    return "conv_stem.weight" in state and any(k.startswith("blocks.") for k in state)


def load_classifier(path, arch, num_classes):
    state, meta = read_checkpoint(path)
    classes = meta.get("classes")
    count = len(classes) if classes else infer_num_classes(state, num_classes)
    if _timm_state(state):
        names = [meta["arch"].split(":", 1)[1]] if str(meta.get("arch", "")).startswith("timm:") else list(TIMM_CANDIDATES)
        wrapped = {f"net.{k}": v for k, v in state.items()}
        for name in names:
            try:
                model = TimmClassifier(name, count)
                missing, unexpected = model.load_state_dict(wrapped, strict=False)
                if not unexpected and all(k.startswith("head.") for k in missing):
                    meta = dict(meta, arch=f"timm:{name}")
                    return model.eval(), meta
            except Exception:
                continue
        raise ValueError("Checkpoint looks like a timm EfficientNet but no supported variant matched")
    order = []
    for candidate in (meta.get("arch"), arch, *SUPPORTED_ARCHS):
        if candidate and candidate not in order and not str(candidate).startswith("timm:"):
            order.append(candidate)
    errors = []
    for candidate in order:
        try:
            model = _try_load(candidate, count, state)
            if candidate != arch:
                logger.info("Checkpoint %s matched architecture %s", Path(path).name, candidate)
            return model.eval(), dict(meta, arch=candidate)
        except Exception as exc:
            errors.append(f"{candidate}: {str(exc).splitlines()[0][:120]}")
    raise ValueError(f"Could not match {Path(path).name} to a supported classifier architecture. Tried: " + "; ".join(errors[:4]))

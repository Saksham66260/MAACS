import logging
import threading

import cv2
import numpy as np
import torch

from ai_engine.classification.architectures import read_checkpoint
from ai_engine.config import device, model_spec, project_path

logger = logging.getLogger("maacs.models")

ENCODER_CANDIDATES = (
    "resnet34",
    "resnet18",
    "resnet50",
    "resnet101",
    "efficientnet-b0",
    "efficientnet-b3",
    "timm-efficientnet-b0",
    "timm-efficientnet-b3",
    "mobilenet_v2",
    "densenet121",
    "vgg16",
)


def build_segmentation_model(arch, encoder, encoder_weights=None, in_channels=3, classes=1):
    import segmentation_models_pytorch as smp

    arch = arch.lower().replace("+", "p")
    table = {
        "unetplusplus": smp.UnetPlusPlus,
        "unetpp": smp.UnetPlusPlus,
        "unet": smp.Unet,
        "deeplabv3plus": smp.DeepLabV3Plus,
        "deeplabv3": smp.DeepLabV3,
        "fpn": smp.FPN,
        "manet": smp.MAnet,
        "linknet": smp.Linknet,
        "pspnet": smp.PSPNet,
    }
    if arch not in table:
        raise ValueError(f"Unsupported segmentation architecture: {arch}")
    return table[arch](encoder_name=encoder, encoder_weights=encoder_weights, in_channels=in_channels, classes=classes)


def detect_layout(state):
    keys = list(state)
    if any(k.startswith("decoder.blocks.x_") for k in keys):
        arch = "unetplusplus"
    elif any(k.startswith("decoder.aspp") for k in keys) and any(k.startswith("decoder.block1") for k in keys):
        arch = "deeplabv3plus"
    elif any(k.startswith("decoder.p5") for k in keys):
        arch = "fpn"
    elif any(k.startswith("decoder.blocks.") for k in keys):
        arch = "unet"
    else:
        arch = None
    encoder = None
    if "encoder.conv1.weight" in state and "encoder.layer4.0.conv1.weight" in state:
        layer3 = {k.split(".")[2] for k in keys if k.startswith("encoder.layer3.")}
        bottleneck = any(k.startswith("encoder.layer1.0.conv3") for k in keys)
        depth = len(layer3)
        if bottleneck:
            encoder = "resnet101" if depth > 6 else "resnet50"
        else:
            encoder = "resnet34" if depth >= 6 else "resnet18"
    first = next((v for k, v in state.items() if k.startswith("encoder.") and v.ndim == 4), None)
    in_channels = int(first.shape[1]) if first is not None else 3
    head = next((v for k, v in state.items() if k.startswith("segmentation_head.") and k.endswith("weight") and v.ndim == 4), None)
    classes = int(head.shape[0]) if head is not None else 1
    return arch, encoder, in_channels, classes


class SegmentationModel:
    def __init__(self, config_key):
        self.config_key = config_key
        self.base_spec = model_spec(config_key)
        self.spec = dict(self.base_spec)
        self.arch = self.spec["arch"]
        self.encoder = self.spec["encoder"]
        self.version = str(self.spec.get("version", "0"))
        self.weights_path = project_path(self.spec["weights"])
        self.threshold = float(self.spec.get("threshold", 0.5))
        self.in_channels = 3
        self.classes = 1
        self.device = device()
        self._model = None
        self._loaded_mtime = None
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()

    def _mtime(self):
        try:
            return self.weights_path.stat().st_mtime
        except OSError:
            return None

    @property
    def available(self):
        return self.weights_path.exists()

    @property
    def loaded(self):
        return self._model is not None and self._loaded_mtime == self._mtime()

    def _load(self):
        state, meta = read_checkpoint(self.weights_path)
        arch_guess, encoder_guess, in_channels, classes = detect_layout(state)
        spec = dict(self.base_spec)
        for key in ("input_size", "mean", "std", "threshold"):
            if meta.get(key) is not None:
                spec[key] = meta[key]
        archs = [a for a in (meta.get("arch"), arch_guess, spec["arch"]) if a]
        encoders = [e for e in (meta.get("encoder"), encoder_guess, spec["encoder"], *ENCODER_CANDIDATES) if e]
        in_channels = int(meta.get("in_channels", in_channels))
        classes = int(meta.get("classes", classes)) if not isinstance(meta.get("classes"), (list, tuple)) else len(meta["classes"])
        tried = set()
        errors = []
        for arch in dict.fromkeys(archs):
            for encoder in dict.fromkeys(encoders):
                if (arch, encoder) in tried:
                    continue
                tried.add((arch, encoder))
                try:
                    model = build_segmentation_model(arch, encoder, in_channels=in_channels, classes=classes)
                    model.load_state_dict(state, strict=True)
                except Exception as exc:
                    errors.append(f"{arch}/{encoder}: {str(exc).splitlines()[0][:100]}")
                    continue
                self.arch, self.encoder = arch, encoder
                self.in_channels, self.classes = in_channels, classes
                self.spec = spec
                self.threshold = float(spec.get("threshold", 0.5))
                self.version = str(meta.get("version", spec.get("version", "0")))
                if (arch, encoder) != (self.base_spec["arch"], self.base_spec["encoder"]):
                    logger.info("%s matched %s/%s", self.weights_path.name, arch, encoder)
                return model
        raise ValueError(f"Could not match {self.weights_path.name} to a segmentation architecture. Tried: " + "; ".join(errors[:4]))

    @property
    def model(self):
        current = self._mtime()
        if self._model is None or current != self._loaded_mtime:
            with self._lock:
                current = self._mtime()
                if self._model is None or current != self._loaded_mtime:
                    if current is None:
                        raise FileNotFoundError(self.weights_path)
                    self._model = self._load().to(self.device).eval()
                    self._loaded_mtime = current
        return self._model

    def describe(self):
        return {
            "name": self.config_key,
            "arch": f"{self.arch}/{self.encoder}",
            "version": self.version,
            "weights": self.weights_path.name,
            "available": self.available,
            "loaded": self.loaded,
        }

    def _tensor(self, gray):
        height, width = self.spec["input_size"]
        resized = cv2.resize(gray, (int(width), int(height)), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
        mean = np.asarray(self.spec.get("mean", [0.485, 0.456, 0.406]), dtype=np.float32)
        std = np.asarray(self.spec.get("std", [0.229, 0.224, 0.225]), dtype=np.float32)
        channels = []
        for c in range(self.in_channels):
            channels.append((resized - mean[min(c, len(mean) - 1)]) / std[min(c, len(std) - 1)])
        return torch.from_numpy(np.stack(channels, axis=0)).unsqueeze(0)

    def _foreground(self, logits):
        if logits.shape[1] == 1:
            return torch.sigmoid(logits)[:, 0]
        probs = torch.softmax(logits, dim=1)
        channel = self.spec.get("foreground_class")
        if channel is not None:
            return probs[:, int(channel)]
        return 1.0 - probs[:, 0]

    @torch.no_grad()
    def predict(self, gray, tta=True):
        with self._infer_lock:
            model = self.model
            height, width = gray.shape
            tensor = self._tensor(gray).to(self.device)
            variants = [(tensor, None)]
            if tta:
                variants.append((torch.flip(tensor, dims=[3]), 2))
                variants.append((torch.flip(tensor, dims=[2]), 1))
            maps = []
            for batch, flip_dim in variants:
                prob = self._foreground(model(batch))
                if flip_dim is not None:
                    prob = torch.flip(prob, dims=[flip_dim])
                maps.append(prob[0].cpu().numpy())
        resized = [cv2.resize(m, (width, height), interpolation=cv2.INTER_LINEAR) for m in maps]
        mean = np.mean(resized, axis=0)
        return {
            "probability": mean,
            "mask": mean >= self.threshold,
            "tta_masks": [m >= self.threshold for m in resized],
            "model": {"name": self.config_key, "arch": f"{self.arch}/{self.encoder}", "version": self.version},
        }

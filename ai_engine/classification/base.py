import threading
import time

import torch

from ai_engine.classification.architectures import feature_layer, load_classifier, split_model
from ai_engine.config import clinical_config, device, model_spec, project_path
from ai_engine.explainability.gradcam import GradCAMPlusPlus
from ai_engine.preprocessing.transforms import classification_tensor
from ai_engine.uncertainty.mc_dropout import mc_dropout_probabilities, summarize


SYNONYMS = {
    "head": ("head", "brain", "fetalbrain", "skull", "cranium"),
    "abdomen": ("abdomen", "fetalabdomen", "abdominal", "ac"),
    "transcerebellar": ("transcerebellar", "transcerebellum", "tc", "cerebellar", "cerebellum"),
    "transthalamic": ("transthalamic", "tt", "thalamic"),
    "transventricular": ("transventricular", "tv", "ventricular"),
    "other": ("other", "others", "notarget", "background"),
}


def canonical_label(name, canonical):
    key = "".join(ch for ch in str(name).lower() if ch.isalnum())
    for label in canonical:
        if key == label or key in SYNONYMS.get(label, ()):
            return label
    if "other" in canonical:
        return "other"
    return None


class ClassifierUnavailable(RuntimeError):
    pass


class ImageClassifier:
    config_key = None

    def __init__(self, config_key=None):
        self.config_key = config_key or self.config_key
        self.spec = model_spec(self.config_key)
        self.classes = list(self.spec["classes"])
        self.display_names = dict(self.spec.get("display_names", {}))
        self.version = str(self.spec.get("version", "0"))
        self.arch = self.spec["arch"]
        self.weights_path = project_path(self.spec["weights"])
        self.device = device()
        self._model = None
        self._loaded_mtime = None
        self.raw_classes = list(self.classes)
        self.mapping = torch.eye(len(self.classes))
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self.load_seconds = None
        self.metadata = {}

    @property
    def available(self):
        return self.weights_path.exists()

    @property
    def loaded(self):
        return self._model is not None and self._loaded_mtime == self._mtime()

    def _mtime(self):
        try:
            return self.weights_path.stat().st_mtime
        except OSError:
            return None

    @property
    def model(self):
        current = self._mtime()
        if self._model is None or current != self._loaded_mtime:
            with self._lock:
                current = self._mtime()
                if self._model is None or current != self._loaded_mtime:
                    if current is None:
                        raise ClassifierUnavailable(f"Weights not found for {self.config_key}: {self.weights_path}")
                    started = time.perf_counter()
                    model, meta = load_classifier(self.weights_path, self.spec["arch"], len(self.spec["classes"]))
                    spec = dict(model_spec(self.config_key))
                    for key in ("mean", "std", "input_size"):
                        if meta.get(key):
                            spec[key] = list(meta[key])
                    self.spec = spec
                    self.arch = meta.get("arch", self.arch)
                    outputs = self._num_outputs(model)
                    raw = [str(c) for c in meta["classes"]] if meta.get("classes") else list(spec["classes"])
                    if len(raw) != outputs:
                        if outputs == len(spec["classes"]):
                            raw = list(spec["classes"])
                        else:
                            raise ValueError(f"{self.weights_path.name} predicts {outputs} classes; save the class names in the checkpoint ('classes') or update configs/models.yaml")
                    self.raw_classes = raw
                    self.classes = list(spec["classes"])
                    self.mapping = self._class_mapping(raw, self.classes)
                    self.version = str(meta.get("version", spec.get("version", "0")))
                    self.metadata = {k: v for k, v in meta.items() if isinstance(v, (str, int, float, list))}
                    self._model = model.to(self.device).eval()
                    self._loaded_mtime = current
                    self.load_seconds = round(time.perf_counter() - started, 3)
        return self._model

    def _class_mapping(self, raw, canonical):
        matrix = torch.zeros(len(raw), len(canonical))
        for i, name in enumerate(raw):
            target = canonical_label(name, canonical)
            if target is not None:
                matrix[i, canonical.index(target)] = 1.0
        if (matrix.sum(dim=0) == 0).any():
            missing = [c for j, c in enumerate(canonical) if matrix[:, j].sum() == 0]
            raise ValueError(f"{self.weights_path.name} has no output for: {', '.join(missing)}")
        return matrix

    def _to_canonical(self, probs):
        mapped = probs @ self.mapping
        return mapped / mapped.sum(dim=-1, keepdim=True).clamp(min=1e-12)

    @staticmethod
    def _num_outputs(model):
        _, head = split_model(model)
        linears = [m for m in head.modules() if isinstance(m, torch.nn.Linear)]
        return linears[-1].out_features if linears else -1

    def describe(self):
        return {
            "name": self.config_key,
            "arch": self.arch,
            "version": self.version,
            "classes": self.classes,
            "weights": str(self.weights_path.name),
            "available": self.available,
            "loaded": self.loaded,
        }

    def display(self, label):
        return self.display_names.get(label, label.replace("_", " ").title())

    def tensor(self, gray):
        return classification_tensor(gray, self.spec).to(self.device)

    @torch.no_grad()
    def embed(self, gray):
        backbone, _ = split_model(self.model)
        return backbone(self.tensor(gray)).cpu()

    def predict(self, gray, with_uncertainty=True, with_explanation=False):
        with self._infer_lock:
            return self._predict(gray, with_uncertainty, with_explanation)

    def _predict(self, gray, with_uncertainty, with_explanation):
        model = self.model
        tensor = self.tensor(gray)
        backbone, head = split_model(model)
        with torch.no_grad():
            features = backbone(tensor)
            logits = head(features)
            raw_probs = torch.softmax(logits, dim=1)[0].cpu()
        probs = self._to_canonical(raw_probs)
        index = int(probs.argmax())
        result = {
            "model": {"name": self.config_key, "arch": self.arch, "version": self.version},
            "label": self.classes[index],
            "display_label": self.display(self.classes[index]),
            "confidence": round(float(probs[index]), 6),
            "probabilities": {c: round(float(p), 6) for c, p in zip(self.classes, probs)},
            "embedding_dim": int(features.shape[1]),
        }
        if with_uncertainty:
            settings = clinical_config()["uncertainty"]
            samples = int(self.spec.get("mc_samples", 30))
            mc = self._to_canonical(mc_dropout_probabilities(head, features, samples=samples).cpu())
            result["uncertainty"] = summarize(
                mc,
                probs,
                std_threshold=float(settings["std_threshold"]),
                entropy_threshold=float(settings["entropy_threshold"]),
            )
        if with_explanation:
            cam, _ = GradCAMPlusPlus(model, feature_layer(model))(tensor, int(raw_probs.argmax()))
            result["_cam"] = cam
        result["_features"] = features.cpu()
        return result

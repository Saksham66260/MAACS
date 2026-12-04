import threading

import torch
import torch.nn as nn

from ai_engine.classification.architectures import read_checkpoint
from ai_engine.config import device, model_spec, project_path
from ai_engine.uncertainty.mc_dropout import mc_dropout_sigmoid

BIOMETRIC_FEATURES = ["hc_z", "ac_z", "lvw_scaled", "has_hc", "has_ac", "has_lvw"]


class FiLM(nn.Module):
    def __init__(self, condition_dim, feature_dim):
        super().__init__()
        self.gamma = nn.Linear(condition_dim, feature_dim)
        self.beta = nn.Linear(condition_dim, feature_dim)

    def forward(self, features, condition):
        return features * (1 + self.gamma(condition)) + self.beta(condition)


class LabelGraphAttention(nn.Module):
    def __init__(self, num_labels, dim, heads=4, dropout=0.2):
        super().__init__()
        self.label_embeddings = nn.Parameter(torch.randn(num_labels, dim) * 0.02)
        self.attention = nn.MultiheadAttention(dim, heads, dropout=dropout, batch_first=True)
        self.norm = nn.LayerNorm(dim)
        self.out = nn.Linear(dim, 1)

    def forward(self, context):
        batch = context.shape[0]
        nodes = self.label_embeddings.unsqueeze(0).expand(batch, -1, -1) + context.unsqueeze(1)
        attended, weights = self.attention(nodes, nodes, nodes, need_weights=True)
        nodes = self.norm(nodes + attended)
        return self.out(nodes).squeeze(-1), weights


class FusionGATNet(nn.Module):
    def __init__(self, embedding_dim=576, biometric_dim=len(BIOMETRIC_FEATURES), hidden=256, num_labels=3, dropout=0.3):
        super().__init__()
        self.image_proj = nn.Sequential(nn.Linear(embedding_dim, hidden), nn.GELU(), nn.Dropout(dropout))
        self.bio_proj = nn.Sequential(nn.Linear(biometric_dim, hidden // 2), nn.GELU(), nn.Dropout(dropout / 2))
        self.fuse = nn.Sequential(nn.Linear(hidden + hidden // 2, hidden), nn.GELU(), nn.Dropout(dropout))
        self.film = FiLM(1, hidden)
        self.graph = LabelGraphAttention(num_labels, hidden)

    def forward(self, embedding, biometrics, ga):
        fused = self.fuse(torch.cat([self.image_proj(embedding), self.bio_proj(biometrics)], dim=1))
        fused = self.film(fused, ga)
        logits, _ = self.graph(fused)
        return logits


def biometric_vector(measurement_map, ga_weeks):
    hc_z = measurement_map.get("hc_z")
    ac_z = measurement_map.get("ac_z")
    lvw = measurement_map.get("lvw_mm")
    vector = [
        float(hc_z) if hc_z is not None else 0.0,
        float(ac_z) if ac_z is not None else 0.0,
        float(lvw) / 10.0 if lvw is not None else 0.0,
        1.0 if hc_z is not None else 0.0,
        1.0 if ac_z is not None else 0.0,
        1.0 if lvw is not None else 0.0,
    ]
    ga = ((float(ga_weeks) if ga_weeks else 28.0) - 28.0) / 14.0
    return torch.tensor([vector], dtype=torch.float32), torch.tensor([[ga]], dtype=torch.float32)


class FusionPredictor:
    def __init__(self):
        self.spec = model_spec("abnormality_fusion")
        self.labels = list(self.spec["labels"])
        self.version = str(self.spec.get("version", "0"))
        self.weights_path = project_path(self.spec["weights"])
        self.device = device()
        self._model = None
        self._loaded_mtime = None
        self._lock = threading.Lock()
        self.embedding_dim = 576

    def _mtime(self):
        try:
            return self.weights_path.stat().st_mtime
        except OSError:
            return None

    @property
    def available(self):
        return self.weights_path.exists()

    def describe(self):
        return {
            "name": "abnormality_fusion",
            "arch": "FusionGATNet (image embedding + biometrics + GA FiLM + label graph attention)",
            "version": self.version,
            "weights": self.weights_path.name,
            "available": self.available,
            "loaded": self._model is not None and self._loaded_mtime == self._mtime(),
        }

    @property
    def model(self):
        current = self._mtime()
        if self._model is None or current != self._loaded_mtime:
            with self._lock:
                if self._model is None or current != self._loaded_mtime:
                    state, meta = read_checkpoint(self.weights_path)
                    self.embedding_dim = int(meta.get("embedding_dim", self.embedding_dim))
                    if meta.get("labels"):
                        self.labels = list(meta["labels"])
                    model = FusionGATNet(embedding_dim=self.embedding_dim, num_labels=len(self.labels))
                    model.load_state_dict(state, strict=True)
                    self._model = model.to(self.device).eval()
                    self._loaded_mtime = current
        return self._model

    def predict(self, embedding, measurement_map, ga_weeks, samples=None):
        model = self.model
        if embedding.shape[1] != self.embedding_dim:
            raise ValueError(f"fusion model expects {self.embedding_dim}-d embeddings but the plane classifier produces {embedding.shape[1]}; retrain it with scripts/train_abnormality.py")
        biometrics, ga = biometric_vector(measurement_map, ga_weeks)
        embedding = embedding.to(self.device)
        biometrics = biometrics.to(self.device)
        ga = ga.to(self.device)
        with torch.no_grad():
            deterministic = torch.sigmoid(model(embedding, biometrics, ga))[0].cpu()
        samples = samples or int(self.spec.get("mc_samples", 30))
        model.train()
        try:
            mc = mc_dropout_sigmoid(lambda: model(embedding, biometrics, ga), samples=samples)[:, 0].cpu()
        finally:
            model.eval()
        mean = mc.mean(dim=0)
        std = mc.std(dim=0)
        return {
            label: {
                "probability": round(float(deterministic[i]), 4),
                "mc_mean": round(float(mean[i]), 4),
                "mc_std": round(float(std[i]), 4),
            }
            for i, label in enumerate(self.labels)
        }

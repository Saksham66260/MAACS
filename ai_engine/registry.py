import threading

from ai_engine.abnormality.fusion_model import FusionPredictor
from ai_engine.classification.brain_subplane.model import BrainSubplaneClassifier
from ai_engine.classification.plane_classifier.model import PlaneClassifier
from ai_engine.segmentation.abdomen_ac.segmenter import AbdomenSegmenter
from ai_engine.segmentation.head_hc.segmenter import HeadSegmenter
from ai_engine.segmentation.ventricular_lvw.segmenter import VentricleSegmenter


class ModelRegistry:
    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self.plane = PlaneClassifier()
        self.subplane = BrainSubplaneClassifier()
        self.head = HeadSegmenter()
        self.ventricle = VentricleSegmenter()
        self.abdomen = AbdomenSegmenter()
        self.fusion = FusionPredictor()

    @classmethod
    def get(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def reset(cls):
        with cls._lock:
            cls._instance = None

    def warmup(self):
        loaded = []
        for classifier in (self.plane, self.subplane):
            if classifier.available:
                _ = classifier.model
                loaded.append(classifier.config_key)
        return loaded

    def describe(self):
        entries = []
        for name, item, task, status in (
            ("Plane classifier", self.plane, "Abdomen / Head / Other", "trained"),
            ("Brain subplane classifier", self.subplane, "Trans-cerebellar / Trans-thalamic / Trans-ventricular", "trained"),
            ("Head circumference segmentation", self.head, "Fetal skull segmentation for HC, BPD, OFD", "segmentation"),
            ("Lateral ventricle segmentation", self.ventricle, "Ventricular atrium segmentation for LVW", "segmentation"),
            ("Abdominal circumference segmentation", self.abdomen, "Fetal abdomen segmentation for AC", "segmentation"),
            ("Abnormality fusion model", self.fusion, "IUGR / Microcephaly / Hydrocephalus (learned)", "optional"),
        ):
            info = item.describe()
            info["title"] = name
            info["task"] = task
            info["slot"] = item.config_key if hasattr(item, "config_key") else "abnormality_fusion"
            info["path"] = f"model_weights/{info['weights']}"
            if task and status == "segmentation":
                info["mode"] = "deep_learning" if info["available"] else "classical"
            elif status == "optional":
                info["mode"] = "deep_learning" if info["available"] else "clinical_rule_engine"
            else:
                info["mode"] = "deep_learning" if info["available"] else "unavailable"
            entries.append(info)
        return entries

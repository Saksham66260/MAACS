import numpy as np

from ai_engine.config import clinical_config
from ai_engine.measurements.geometry import (
    ellipse_dict,
    ellipse_fit_quality,
    ellipse_measurements,
    fit_ellipse_to_mask,
)
from ai_engine.segmentation.base import SegmentationModel
from ai_engine.segmentation.classical import detect_ellipse, ellipse_mask

CLASSICAL_VERSION = "1.1.0"


def _tier(score, good, minimum):
    if score >= good:
        return "good"
    if score >= minimum:
        return "fair"
    return "poor"


class EllipseTargetSegmenter:
    target = None
    config_key = None
    fallback_mode = "ridge"
    min_ratio = 0.55

    def __init__(self):
        self.network = SegmentationModel(self.config_key)

    def describe(self):
        info = self.network.describe()
        info["fallback"] = f"classical_ellipse_{self.fallback_mode}"
        return info

    def _thresholds(self):
        settings = clinical_config()["segmentation"]
        if self.fallback_mode == "ridge":
            return float(settings["ellipse_ridge_good"]), float(settings["ellipse_ridge_min"])
        return float(settings["ellipse_edge_good"]), float(settings["ellipse_edge_min"])

    def _from_model(self, gray):
        prediction = self.network.predict(gray)
        mask = prediction["mask"]
        area_fraction = float(mask.mean())
        if area_fraction < float(clinical_config()["segmentation"]["model_min_area_fraction"]):
            return None
        ellipse, region = fit_ellipse_to_mask(mask)
        if ellipse is None:
            return None
        fit_iou = ellipse_fit_quality(region, ellipse)
        probability = prediction["probability"]
        confidence = float(probability[region].mean()) if region.any() else 0.0
        quality = float(np.clip(fit_iou * confidence, 0.0, 1.0))
        samples = []
        for tta_mask in prediction["tta_masks"]:
            tta_ellipse, _ = fit_ellipse_to_mask(tta_mask)
            if tta_ellipse is not None:
                samples.append(ellipse_measurements(ellipse_dict(tta_ellipse))["circumference_px"])
        return {
            "target": self.target,
            "method": "model",
            "model": prediction["model"],
            "mask": region,
            "probability": probability,
            "ellipse": ellipse_dict(ellipse),
            "quality": round(quality, 4),
            "quality_tier": _tier(quality, 0.8, 0.6),
            "fit_iou": round(fit_iou, 4),
            "circumference_samples_px": samples,
        }

    def _from_heuristic(self, gray, prior=None):
        detection = detect_ellipse(gray, mode=self.fallback_mode, min_ratio=self.min_ratio, prior=prior)
        if detection is None:
            return None
        good, minimum = self._thresholds()
        ellipse = detection["ellipse"]
        samples = [ellipse_measurements(ellipse_dict(ellipse))["circumference_px"]]
        for alternative in detection["alternatives"]:
            samples.append(ellipse_measurements(ellipse_dict(alternative))["circumference_px"])
        return {
            "target": self.target,
            "method": "heuristic",
            "model": {"name": f"classical_ellipse_{self.fallback_mode}", "arch": "ray-cast RANSAC ellipse fit", "version": CLASSICAL_VERSION},
            "mask": ellipse_mask(gray.shape, ellipse),
            "probability": None,
            "ellipse": ellipse_dict(ellipse),
            "quality": round(float(detection["score"]), 4),
            "quality_tier": _tier(detection["score"], good, minimum),
            "fit_iou": None,
            "circumference_samples_px": samples,
        }

    def run(self, gray, prior=None):
        errors = []
        if self.network.available:
            try:
                outcome = self._from_model(gray)
                if outcome is not None:
                    return outcome
                errors.append(f"{self.target.title()} model found no {self.target} in this image; the classical method was used instead")
            except Exception as exc:
                errors.append(f"{self.target.title()} model could not run ({exc}); the classical method was used instead")
        outcome = self._from_heuristic(gray, prior)
        if outcome is not None:
            outcome["notes"] = errors
        return outcome

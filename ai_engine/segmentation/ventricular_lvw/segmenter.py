from ai_engine.measurements.geometry import largest_component, principal_width
from ai_engine.segmentation.base import SegmentationModel
from ai_engine.segmentation.classical import detect_ventricle

CLASSICAL_VERSION = "1.0.0"


class VentricleSegmenter:
    target = "ventricle"
    config_key = "ventricular_lvw"

    def __init__(self):
        self.network = SegmentationModel(self.config_key)

    def describe(self):
        info = self.network.describe()
        info["fallback"] = "classical_ventricle_heuristic"
        return info

    def _from_model(self, gray):
        prediction = self.network.predict(gray)
        region = largest_component(prediction["mask"])
        if region.sum() < 20:
            return None
        width = principal_width(region)
        if width is None:
            return None
        samples = []
        for tta_mask in prediction["tta_masks"]:
            component = largest_component(tta_mask)
            if component.sum() >= 20:
                measured = principal_width(component)
                if measured:
                    samples.append(measured["width_px"])
        confidence = float(prediction["probability"][region].mean())
        return {
            "target": self.target,
            "method": "model",
            "model": prediction["model"],
            "mask": region,
            "probability": prediction["probability"],
            "width": width,
            "quality": round(confidence, 4),
            "quality_tier": "good" if confidence >= 0.8 else "fair" if confidence >= 0.6 else "poor",
            "width_samples_px": samples,
        }

    def _from_heuristic(self, gray, head_ellipse):
        if head_ellipse is None:
            return None
        detection = detect_ventricle(gray, head_ellipse)
        if detection is None:
            return None
        width = principal_width(detection["mask"])
        if width is None:
            return None
        score = detection["score"]
        return {
            "target": self.target,
            "method": "heuristic",
            "model": {"name": "classical_ventricle_heuristic", "arch": "dark-region analysis inside head ellipse", "version": CLASSICAL_VERSION},
            "mask": detection["mask"],
            "probability": None,
            "width": width,
            "quality": round(score, 4),
            "quality_tier": "fair" if score >= 0.5 else "poor",
            "width_samples_px": [width["width_px"], width["inscribed_diameter_px"]],
        }

    def run(self, gray, head_ellipse=None):
        notes = []
        if self.network.available:
            try:
                outcome = self._from_model(gray)
                if outcome is not None:
                    return outcome
                notes.append("Ventricle model found no ventricle in this image; the classical method was used instead")
            except Exception as exc:
                notes.append(f"Ventricle model could not run ({exc}); the classical method was used instead")
        outcome = self._from_heuristic(gray, head_ellipse)
        if outcome is not None:
            outcome["notes"] = notes
        return outcome

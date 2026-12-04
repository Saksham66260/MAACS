import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ai_engine.abnormality import risk_engine
from ai_engine.config import clinical_config, pipeline_version, preprocessing_version
from ai_engine.features.extractor import measurement_map, pooled_embedding
from ai_engine.ingestion.loader import LoadedImage, load_image_path
from ai_engine.measurements.calculator import ellipse_based, ventricle_based
from ai_engine.postprocessing.overlays import (
    COLORS,
    annotate_text,
    composite,
    rgba_caliper_overlay,
    rgba_ellipse_overlay,
    rgba_heatmap,
    save_png,
)
from ai_engine.preprocessing.quality import assess_quality
from ai_engine.registry import ModelRegistry


class PipelineError(RuntimeError):
    pass


def _clean(prediction):
    return {k: v for k, v in prediction.items() if not k.startswith("_")}


def _noop(progress, stage):
    return None


def _plan_measurements(plane_label, subplane_label):
    routing = clinical_config()["routing"]
    if plane_label == "head":
        return list(routing["measurements_by_subplane"].get(subplane_label, ["HC"]))
    return list(routing["measurements_by_plane"].get(plane_label, []))


class AnalysisPipeline:
    def __init__(self, registry=None):
        self.registry = registry or ModelRegistry.get()

    def analyze(
        self,
        image,
        output_dir,
        pixel_spacing_mm=None,
        ga_weeks=None,
        progress=None,
        override_plane=None,
        override_subplane=None,
        explain=True,
    ):
        started = time.perf_counter()
        progress = progress or _noop
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        if not isinstance(image, LoadedImage):
            image = load_image_path(image)
        gray = image.gray
        rgb = image.rgb
        spacing = pixel_spacing_mm or image.pixel_spacing_mm
        spacing_source = "manual" if pixel_spacing_mm else image.spacing_source
        routing_cfg = clinical_config()["routing"]
        flags = []
        timings = {}
        artifacts = []

        progress(8, "quality_check")
        t0 = time.perf_counter()
        quality = assess_quality(gray, rgb)
        timings["quality"] = round(time.perf_counter() - t0, 3)
        if not quality["acceptable"]:
            flags.append({"code": "low_quality", "severity": "warning", "message": "Image quality is below the recommended threshold"})

        progress(18, "plane_classification")
        t0 = time.perf_counter()
        plane = self.registry.plane.predict(gray, with_uncertainty=True, with_explanation=explain)
        timings["plane_classification"] = round(time.perf_counter() - t0, 3)
        plane_cam = plane.pop("_cam", None)
        embedding = pooled_embedding(plane.pop("_features", None))
        plane_label = plane["label"]
        if override_plane:
            plane["override"] = {"label": override_plane, "model_label": plane_label}
            plane_label = override_plane
        if plane["confidence"] < float(routing_cfg["plane_min_confidence"]):
            flags.append({"code": "low_plane_confidence", "severity": "warning", "message": f"Plane confidence {plane['confidence']:.2f} is below threshold"})
        if plane["uncertainty"]["flagged"]:
            flags.append({"code": "plane_uncertain", "severity": "warning", "message": "MC Dropout uncertainty exceeds the review threshold for plane classification"})

        progress(35, "subplane_classification")
        subplane = None
        subplane_cam = None
        head_probability = plane["probabilities"].get("head", 0.0)
        run_subplane = plane_label == "head" or head_probability >= float(routing_cfg["auxiliary_subplane_head_probability"])
        if run_subplane and self.registry.subplane.available:
            t0 = time.perf_counter()
            subplane = self.registry.subplane.predict(gray, with_uncertainty=True, with_explanation=explain and plane_label == "head")
            timings["subplane_classification"] = round(time.perf_counter() - t0, 3)
            subplane_cam = subplane.pop("_cam", None)
            subplane.pop("_features", None)
            subplane["role"] = "primary" if plane_label == "head" else "auxiliary"
            if override_subplane:
                subplane["override"] = {"label": override_subplane, "model_label": subplane["label"]}
            if plane_label == "head":
                subplane["joint_probability"] = round(plane["probabilities"]["head"] * subplane["confidence"], 6)
                if subplane["confidence"] < float(routing_cfg["subplane_min_confidence"]):
                    flags.append({"code": "low_subplane_confidence", "severity": "warning", "message": "Brain subplane confidence is low"})
                if subplane["uncertainty"]["flagged"]:
                    flags.append({"code": "subplane_uncertain", "severity": "warning", "message": "MC Dropout uncertainty exceeds the review threshold for subplane classification"})
        elif run_subplane:
            flags.append({"code": "subplane_unavailable", "severity": "info", "message": "Brain subplane model weights are not installed"})

        subplane_label = None
        if plane_label == "head":
            subplane_label = override_subplane or (subplane["label"] if subplane else None)
        planned = _plan_measurements(plane_label, subplane_label)
        routing = {
            "plane": plane_label,
            "plane_display": self.registry.plane.display(plane_label),
            "subplane": subplane_label,
            "subplane_display": self.registry.subplane.display(subplane_label) if subplane_label else None,
            "planned_measurements": planned,
            "decision": "biometry" if planned else "non_diagnostic_for_biometry",
            "reason": self._routing_reason(plane_label, subplane_label, planned),
            "overridden": bool(override_plane or override_subplane),
        }

        progress(50, "segmentation")
        segmentations = []
        measurements = []
        overlay_layers = []
        head_outcome = None
        t0 = time.perf_counter()
        if "HC" in planned or "LVW" in planned:
            head_outcome = self.registry.head.run(gray)
            if head_outcome is None:
                flags.append({"code": "hc_not_found", "severity": "warning", "message": "Fetal head boundary could not be detected"})
            else:
                measurements.extend(ellipse_based("HC", head_outcome, spacing, include_diameters=True))
                layer = rgba_ellipse_overlay(gray.shape, head_outcome["ellipse"], COLORS["head"], head_outcome["mask"])
                overlay_layers.append(layer)
                segmentations.append(self._save_segmentation(head_outcome, layer, output_dir, "seg_head.png", artifacts, "Head segmentation", flags))
                if head_outcome["quality_tier"] == "poor":
                    flags.append({"code": "hc_low_quality", "severity": "warning", "message": "Head segmentation quality is poor; verify HC manually"})
                if head_outcome["method"] == "heuristic":
                    flags.append({"code": "hc_heuristic", "severity": "info", "message": "HC measured with the classical ellipse method"})
        progress(65, "segmentation")
        if "LVW" in planned:
            ventricle = self.registry.ventricle.run(gray, self._cv_ellipse(head_outcome))
            if ventricle is None:
                flags.append({"code": "lvw_not_found", "severity": "warning", "message": "Lateral ventricle could not be delineated"})
            else:
                measurements.extend(ventricle_based(ventricle, spacing))
                layer = rgba_caliper_overlay(gray.shape, ventricle["width"]["caliper"], COLORS["ventricle"], ventricle["mask"])
                overlay_layers.append(layer)
                segmentations.append(self._save_segmentation(ventricle, layer, output_dir, "seg_ventricle.png", artifacts, "Ventricle segmentation", flags))
                if ventricle["method"] == "heuristic":
                    flags.append({"code": "lvw_heuristic", "severity": "warning", "message": "LVW estimated with a low-reliability heuristic; manual caliper measurement is recommended"})
        if "AC" in planned:
            abdomen = self.registry.abdomen.run(gray, prior=plane_cam if plane["label"] == "abdomen" else None)
            if abdomen is None:
                flags.append({"code": "ac_not_found", "severity": "warning", "message": "Fetal abdomen boundary could not be detected"})
            else:
                measurements.extend(ellipse_based("AC", abdomen, spacing))
                layer = rgba_ellipse_overlay(gray.shape, abdomen["ellipse"], COLORS["abdomen"], abdomen["mask"])
                overlay_layers.append(layer)
                segmentations.append(self._save_segmentation(abdomen, layer, output_dir, "seg_abdomen.png", artifacts, "Abdomen segmentation", flags))
                if abdomen["method"] == "heuristic":
                    flags.append({"code": "ac_heuristic", "severity": "info", "message": "AC measured with the classical ellipse method"})
                if abdomen["quality_tier"] == "poor":
                    flags.append({"code": "ac_low_quality", "severity": "warning", "message": "Abdomen segmentation quality is poor; verify AC manually"})
        timings["segmentation"] = round(time.perf_counter() - t0, 3)

        if measurements and not spacing:
            flags.append({"code": "uncalibrated", "severity": "warning", "message": "Pixel spacing is unknown; measurements are reported in pixels only until the scan is calibrated"})

        progress(80, "risk_assessment")
        findings, risk_summary = risk_engine.evaluate(measurements, ga_weeks)
        measurements = risk_engine.annotate(measurements, ga_weeks)

        progress(86, "fusion_model")
        learned = None
        if self.registry.fusion.available and embedding is not None:
            try:
                learned = self.registry.fusion.predict(embedding, measurement_map(measurements, findings), ga_weeks)
            except Exception as exc:
                flags.append({"code": "fusion_failed", "severity": "info", "message": f"Fusion model failed: {exc}"})
        if embedding is not None:
            np.save(output_dir / "embedding.npy", embedding.numpy())

        progress(92, "explainability")
        explanations = []
        if plane_cam is not None:
            layer = rgba_heatmap(plane_cam, gray.shape)
            save_png(layer, output_dir / "cam_plane.png")
            artifacts.append({"name": "cam_plane.png", "kind": "gradcam", "label": f"Grad-CAM++ plane: {plane['display_label']}"})
            explanations.append({"model": "plane_classifier", "target": plane["label"], "method": "Grad-CAM++", "artifact": "cam_plane.png", "focus": self._cam_focus(plane_cam)})
        if subplane_cam is not None and subplane is not None:
            layer = rgba_heatmap(subplane_cam, gray.shape)
            save_png(layer, output_dir / "cam_subplane.png")
            artifacts.append({"name": "cam_subplane.png", "kind": "gradcam", "label": f"Grad-CAM++ subplane: {subplane['display_label']}"})
            explanations.append({"model": "brain_subplane", "target": subplane["label"], "method": "Grad-CAM++", "artifact": "cam_subplane.png", "focus": self._cam_focus(subplane_cam)})

        base = rgb if rgb is not None else np.stack([gray] * 3, axis=-1)
        if override_plane:
            lines = [f"Plane: {routing['plane_display']} (manual)"]
        else:
            lines = [f"Plane: {plane['display_label']} ({plane['confidence'] * 100:.1f}%)"]
        if subplane_label and (override_subplane or not subplane):
            lines.append(f"Subplane: {routing['subplane_display']} (manual)")
        elif subplane and plane_label == "head":
            lines.append(f"Subplane: {subplane['display_label']} ({subplane['confidence'] * 100:.1f}%)")
        for m in measurements:
            if m["name"] in ("HC", "AC", "LVW"):
                value = f"{m['value_mm']:.1f} mm" if m["value_mm"] is not None else f"{m['value_px']:.0f} px"
                lines.append(f"{m['name']}: {value}")
        annotated = annotate_text(composite(base, overlay_layers), lines)
        save_png(annotated, output_dir / "annotated.png")
        artifacts.append({"name": "annotated.png", "kind": "annotated", "label": "Annotated scan"})

        progress(98, "finalizing")
        return {
            "pipeline_version": pipeline_version(),
            "preprocessing_version": preprocessing_version(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "image": {
                "width": image.width,
                "height": image.height,
                "format": image.file_format,
                "pixel_spacing_mm": spacing,
                "spacing_source": spacing_source,
                "metadata": image.metadata,
            },
            "gestational_age_weeks": ga_weeks,
            "quality": quality,
            "plane": _clean(plane),
            "subplane": _clean(subplane) if subplane else None,
            "routing": routing,
            "segmentations": segmentations,
            "measurements": measurements,
            "findings": findings,
            "risk_summary": risk_summary,
            "learned_findings": learned,
            "explanations": explanations,
            "artifacts": artifacts,
            "flags": flags,
            "requires_review": True,
            "timings": dict(timings, total=round(time.perf_counter() - started, 3)),
        }

    @staticmethod
    def _cv_ellipse(outcome):
        if not outcome:
            return None
        e = outcome["ellipse"]
        return (e["cx"], e["cy"]), tuple(e["cv_size"]), e["cv_angle"]

    @staticmethod
    def _cam_focus(cam):
        flat = cam.ravel()
        threshold = np.percentile(flat, 90)
        ys, xs = np.nonzero(cam >= threshold)
        if len(xs) == 0:
            return None
        return {
            "center_x": round(float(xs.mean() / cam.shape[1]), 3),
            "center_y": round(float(ys.mean() / cam.shape[0]), 3),
            "coverage": round(float((cam >= 0.5).mean()), 3),
        }

    @staticmethod
    def _routing_reason(plane_label, subplane_label, planned):
        if plane_label == "other":
            return "Image classified as a non-target plane; no supported biometry for this view"
        if plane_label == "abdomen":
            return "Abdominal plane routed to abdominal circumference measurement"
        if subplane_label == "transventricular":
            return "Trans-ventricular plane routed to head circumference and lateral ventricle width"
        if subplane_label == "transthalamic":
            return "Trans-thalamic plane routed to head circumference, BPD and OFD (standard biometry plane)"
        if subplane_label == "transcerebellar":
            return "Trans-cerebellar plane routed to head circumference (non-standard plane for HC)"
        return f"Routed to {', '.join(planned) if planned else 'no measurements'}"

    @staticmethod
    def _save_segmentation(outcome, layer, output_dir, filename, artifacts, label, flags=None):
        for note in outcome.get("notes", []) if flags is not None else []:
            flags.append({"code": f"{outcome['target']}_model_fallback", "severity": "warning", "message": note})
        save_png(layer, output_dir / filename)
        artifacts.append({"name": filename, "kind": "segmentation", "label": label})
        entry = {
            "target": outcome["target"],
            "method": outcome["method"],
            "model": outcome["model"],
            "quality": outcome["quality"],
            "quality_tier": outcome["quality_tier"],
            "artifact": filename,
            "area_px": int(outcome["mask"].sum()) if outcome.get("mask") is not None else None,
            "notes": outcome.get("notes", []),
        }
        if "ellipse" in outcome:
            entry["ellipse"] = outcome["ellipse"]
        if "width" in outcome:
            entry["width"] = outcome["width"]
        return entry

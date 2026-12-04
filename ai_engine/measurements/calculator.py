import math

import numpy as np

from ai_engine.config import clinical_config
from ai_engine.measurements.geometry import ellipse_measurements

LABELS = {
    "HC": "Head circumference",
    "BPD": "Biparietal diameter (outer-outer)",
    "OFD": "Occipitofrontal diameter",
    "AC": "Abdominal circumference",
    "LVW": "Lateral ventricle atrial width",
}


def _sd(samples, value, relative):
    spread = float(np.std(samples, ddof=1)) if len(samples) > 1 else 0.0
    return math.sqrt(spread ** 2 + (relative * value) ** 2)


def _entry(name, value_px, sd_px, segmentation, spacing, extra=None):
    calibrated = spacing is not None and spacing > 0
    entry = {
        "name": name,
        "label": LABELS[name],
        "value_px": round(float(value_px), 3),
        "sd_px": round(float(sd_px), 3),
        "value_mm": round(float(value_px * spacing), 2) if calibrated else None,
        "sd_mm": round(float(sd_px * spacing), 3) if calibrated else None,
        "unit": "mm",
        "calibrated": bool(calibrated),
        "method": segmentation["method"],
        "model": segmentation["model"],
        "quality": segmentation["quality"],
        "quality_tier": segmentation["quality_tier"],
        "segmentation_target": segmentation["target"],
    }
    if extra:
        entry.update(extra)
    return entry


def ellipse_based(name, segmentation, spacing, include_diameters=False):
    errors = clinical_config()["measurement_error"]
    relative = errors["model_relative_sd"] if segmentation["method"] == "model" else errors["heuristic_relative_sd"]
    geometry = ellipse_measurements(segmentation["ellipse"])
    circumference = geometry["circumference_px"]
    samples = segmentation.get("circumference_samples_px") or [circumference]
    results = [
        _entry(
            name,
            circumference,
            _sd(samples, circumference, relative),
            segmentation,
            spacing,
            {"ellipse": segmentation["ellipse"], "formula": "Ramanujan ellipse perimeter"},
        )
    ]
    if include_diameters:
        for diameter_name, key in (("BPD", "minor_axis_px"), ("OFD", "major_axis_px")):
            value = geometry[key]
            results.append(_entry(diameter_name, value, relative * value, segmentation, spacing, {"derived_from": name}))
    return results


def ventricle_based(segmentation, spacing):
    errors = clinical_config()["measurement_error"]
    width = segmentation["width"]["width_px"]
    samples = segmentation.get("width_samples_px") or [width]
    spread = float(np.std(samples, ddof=1)) if len(samples) > 1 else 0.0
    if spacing:
        floor_mm = errors["lvw_model_sd_mm"] if segmentation["method"] == "model" else errors["lvw_heuristic_sd_mm"]
        sd_px = math.sqrt(spread ** 2 + (floor_mm / spacing) ** 2)
    else:
        sd_px = max(spread, 0.1 * width)
    return [
        _entry(
            "LVW",
            width,
            sd_px,
            segmentation,
            spacing,
            {
                "caliper": segmentation["width"]["caliper"],
                "inscribed_diameter_px": round(segmentation["width"]["inscribed_diameter_px"], 3),
                "spread_px": round(spread, 3),
                "formula": "Maximum width perpendicular to the ventricular long axis",
            },
        )
    ]


def apply_spacing(measurements, spacing):
    updated = []
    for measurement in measurements:
        item = dict(measurement)
        if item.get("source") == "clinician":
            updated.append(item)
            continue
        calibrated = spacing is not None and spacing > 0
        item["calibrated"] = bool(calibrated)
        item["value_mm"] = round(item["value_px"] * spacing, 2) if calibrated else None
        if item["name"] == "LVW" and calibrated and item.get("spread_px") is not None:
            errors = clinical_config()["measurement_error"]
            floor_mm = errors["lvw_model_sd_mm"] if item["method"] == "model" else errors["lvw_heuristic_sd_mm"]
            sd_mm = math.sqrt((item["spread_px"] * spacing) ** 2 + floor_mm ** 2)
            item["sd_mm"] = round(sd_mm, 3)
            item["sd_px"] = round(sd_mm / spacing, 3)
        else:
            item["sd_mm"] = round(item["sd_px"] * spacing, 3) if calibrated else None
        updated.append(item)
    return updated

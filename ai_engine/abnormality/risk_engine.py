from scipy.stats import norm

from ai_engine.config import clinical_config
from ai_engine.measurements.biometry import REFERENCE, format_ga, ga_from_hc, z_score

ENGINE_VERSION = "1.2.0"

CONDITIONS = {
    "microcephaly": "Microcephaly",
    "iugr": "IUGR / fetal growth restriction",
    "hydrocephalus": "Hydrocephalus / ventriculomegaly",
}


def _tier(probability):
    if probability >= 0.7:
        return "high"
    if probability >= 0.3:
        return "moderate"
    return "low"


def _pick(measurements, name):
    candidates = [m for m in measurements if m["name"] == name and m.get("value_mm") is not None]
    if not candidates:
        return None
    rank = {"good": 0, "fair": 1, "poor": 2}
    candidates.sort(key=lambda m: (0 if m.get("source") == "clinician" else 1, 0 if m["method"] == "model" else 1, rank.get(m.get("quality_tier"), 3), -(m.get("quality") or 0)))
    return candidates[0]


def _not_assessable(key, reason, measurement_name):
    return {
        "condition": key,
        "label": CONDITIONS[key],
        "assessable": False,
        "probability": None,
        "risk_tier": "not_assessable",
        "severity": "not_assessable",
        "reason": reason,
        "measurement": measurement_name,
        "source": "clinical_rule_engine",
        "engine_version": ENGINE_VERSION,
    }


def _ga_ok(ga_weeks):
    reference = clinical_config()["reference"]
    return ga_weeks is not None and float(reference["ga_min_weeks"]) <= ga_weeks <= float(reference["ga_max_weeks"])


def _missing_reason(measurements, name, ga_weeks, needs_ga=True):
    present = [m for m in measurements if m["name"] == name]
    if not present:
        return f"No {name} measurement available from the analysed scans"
    if all(m.get("value_mm") is None for m in present):
        return f"{name} could not be converted to millimetres because pixel spacing is not calibrated"
    if needs_ga and ga_weeks is None:
        return "Gestational age is required for reference comparison"
    if needs_ga and not _ga_ok(ga_weeks):
        return "Gestational age is outside the 14-42 week reference range"
    return None


def _quality_penalty(measurement):
    return {"good": 1.0, "fair": 0.85, "poor": 0.6}.get(measurement.get("quality_tier"), 0.6)


def evaluate_microcephaly(measurements, ga_weeks):
    rules = clinical_config()["conditions"]["microcephaly"]
    reason = _missing_reason(measurements, "HC", ga_weeks)
    if reason:
        return _not_assessable("microcephaly", reason, "HC")
    hc = _pick(measurements, "HC")
    reference = z_score("HC", hc["value_mm"], ga_weeks)
    sigma = max(0.05, (hc.get("sd_mm") or 0) / reference["reference_sd_mm"])
    z = reference["z"]
    probability = float(norm.cdf((rules["screening_z"] - z) / sigma))
    if z < rules["severe_z"]:
        severity = "severe"
    elif z < rules["screening_z"]:
        severity = "suspected"
    elif z > 2.0:
        severity = "above_reference"
    else:
        severity = "within_reference"
    return {
        "condition": "microcephaly",
        "label": CONDITIONS["microcephaly"],
        "assessable": True,
        "probability": round(probability, 4),
        "risk_tier": _tier(probability),
        "severity": severity,
        "z_score": z,
        "centile": reference["centile"],
        "measurement": "HC",
        "measured_mm": hc["value_mm"],
        "measurement_sd_mm": hc.get("sd_mm"),
        "expected_mm": reference["expected_mm"],
        "reference_sd_mm": reference["reference_sd_mm"],
        "criteria": f"HC z-score < {rules['screening_z']} (suspected), < {rules['severe_z']} (severe)",
        "reference": REFERENCE,
        "measurement_quality": hc.get("quality_tier"),
        "evidence_weight": _quality_penalty(hc),
        "source": "clinical_rule_engine",
        "engine_version": ENGINE_VERSION,
    }


def evaluate_iugr(measurements, ga_weeks):
    rules = clinical_config()["conditions"]["iugr"]
    reason = _missing_reason(measurements, "AC", ga_weeks)
    if reason:
        return _not_assessable("iugr", reason, "AC")
    ac = _pick(measurements, "AC")
    reference = z_score("AC", ac["value_mm"], ga_weeks)
    sigma = max(0.05, (ac.get("sd_mm") or 0) / reference["reference_sd_mm"])
    z = reference["z"]
    screening_z = float(norm.ppf(rules["screening_centile"] / 100.0))
    severe_z = float(norm.ppf(rules["severe_centile"] / 100.0))
    probability = float(norm.cdf((screening_z - z) / sigma))
    if z < severe_z:
        severity = "severe"
    elif z < screening_z:
        severity = "suspected"
    else:
        severity = "within_reference"
    return {
        "condition": "iugr",
        "label": CONDITIONS["iugr"],
        "assessable": True,
        "probability": round(probability, 4),
        "risk_tier": _tier(probability),
        "severity": severity,
        "z_score": z,
        "centile": reference["centile"],
        "measurement": "AC",
        "measured_mm": ac["value_mm"],
        "measurement_sd_mm": ac.get("sd_mm"),
        "expected_mm": reference["expected_mm"],
        "reference_sd_mm": reference["reference_sd_mm"],
        "criteria": f"AC centile < {rules['screening_centile']:g} (suspected), < {rules['severe_centile']:g} (severe)",
        "reference": REFERENCE,
        "measurement_quality": ac.get("quality_tier"),
        "evidence_weight": _quality_penalty(ac),
        "source": "clinical_rule_engine",
        "engine_version": ENGINE_VERSION,
    }


def evaluate_hydrocephalus(measurements, ga_weeks):
    rules = clinical_config()["conditions"]["hydrocephalus"]
    reason = _missing_reason(measurements, "LVW", ga_weeks, needs_ga=False)
    if reason:
        return _not_assessable("hydrocephalus", reason, "LVW")
    lvw = _pick(measurements, "LVW")
    value = lvw["value_mm"]
    sigma = max(0.2, lvw.get("sd_mm") or 0.2)
    probability = float(norm.cdf((value - rules["mild_mm"]) / sigma))
    if value >= rules["severe_mm"]:
        severity = "severe"
    elif value >= rules["mild_mm"]:
        severity = "mild_moderate"
    else:
        severity = "within_reference"
    return {
        "condition": "hydrocephalus",
        "label": CONDITIONS["hydrocephalus"],
        "assessable": True,
        "probability": round(probability, 4),
        "risk_tier": _tier(probability),
        "severity": severity,
        "z_score": None,
        "centile": None,
        "measurement": "LVW",
        "measured_mm": value,
        "measurement_sd_mm": lvw.get("sd_mm"),
        "criteria": f"Atrial width >= {rules['mild_mm']:g} mm (ventriculomegaly), >= {rules['severe_mm']:g} mm (severe)",
        "reference": "ISUOG practice guidelines: normal atrial width < 10 mm throughout gestation",
        "measurement_quality": lvw.get("quality_tier"),
        "evidence_weight": _quality_penalty(lvw),
        "source": "clinical_rule_engine",
        "engine_version": ENGINE_VERSION,
    }


def evaluate(measurements, ga_weeks):
    findings = [
        evaluate_iugr(measurements, ga_weeks),
        evaluate_microcephaly(measurements, ga_weeks),
        evaluate_hydrocephalus(measurements, ga_weeks),
    ]
    hc = _pick(measurements, "HC")
    biometric_ga = ga_from_hc(hc["value_mm"]) if hc else None
    summary = {
        "engine_version": ENGINE_VERSION,
        "gestational_age_weeks": ga_weeks,
        "gestational_age_label": format_ga(ga_weeks),
        "biometric_ga": biometric_ga,
        "biometric_ga_label": format_ga(biometric_ga["weeks"]) if biometric_ga else None,
        "any_high_risk": any(f.get("risk_tier") == "high" for f in findings),
        "assessable_count": sum(1 for f in findings if f["assessable"]),
    }
    if biometric_ga and ga_weeks:
        summary["ga_discrepancy_weeks"] = round(biometric_ga["weeks"] - ga_weeks, 2)
    return findings, summary


def annotate(measurements, ga_weeks):
    annotated = []
    for item in measurements:
        entry = {k: v for k, v in item.items() if k not in ("z_score", "centile", "expected_mm")}
        if entry.get("name") in ("HC", "AC") and entry.get("value_mm") is not None and _ga_ok(ga_weeks):
            reference = z_score(entry["name"], entry["value_mm"], ga_weeks)
            if reference:
                entry.update(z_score=reference["z"], centile=reference["centile"], expected_mm=reference["expected_mm"])
        annotated.append(entry)
    return annotated

from datetime import date

from sqlalchemy import delete, func, select

from ai_engine.abnormality import risk_engine
from ai_engine.config import pipeline_version
from ai_engine.measurements.biometry import format_ga, z_score
from backend.app.db.models import AnalysisResult, Finding, Report, Scan, Study, utcnow
from backend.app.db.session import SessionLocal
from backend.app.services.analysis import _finding_rows

DISCLAIMER = (
    "MAACS is a clinical decision-support tool. All automated plane classifications, measurements and risk "
    "estimates are preliminary and must be reviewed, corrected where necessary and approved by a qualified "
    "clinician. This report does not constitute a diagnosis."
)

PRIMARY = ("HC", "AC", "LVW", "BPD", "OFD")


def _age_years(dob, on):
    if not dob:
        return None
    on = on or date.today()
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def current_results(db, study_id):
    rows = db.execute(
        select(AnalysisResult, Scan)
        .join(Scan, Scan.id == AnalysisResult.scan_id)
        .where(Scan.study_id == study_id, AnalysisResult.is_current.is_(True))
        .order_by(Scan.created_at)
    ).all()
    return rows


def _measurement_view(item, scan_id, ga_weeks):
    view = {
        "name": item["name"],
        "label": item["label"],
        "value_mm": item.get("value_mm"),
        "sd_mm": item.get("sd_mm"),
        "value_px": item.get("value_px"),
        "method": item.get("method"),
        "quality_tier": item.get("quality_tier"),
        "quality": item.get("quality"),
        "calibrated": item.get("calibrated"),
        "model": item.get("model"),
        "scan_id": scan_id,
        "source": item.get("source", "ai"),
    }
    if item.get("value_mm") is not None and ga_weeks and item["name"] in ("HC", "AC"):
        reference = z_score(item["name"], item["value_mm"], ga_weeks)
        if reference:
            view.update(z_score=reference["z"], centile=reference["centile"], expected_mm=reference["expected_mm"])
    return view


def select_measurements(all_measurements):
    chosen = []
    for name in PRIMARY:
        candidates = [m for m in all_measurements if m["name"] == name]
        if not candidates:
            continue
        calibrated = [m for m in candidates if m.get("value_mm") is not None]
        pool = calibrated or candidates
        rank = {"good": 0, "fair": 1, "poor": 2}
        pool.sort(key=lambda m: (0 if m.get("source") == "clinician" else 1, 0 if m.get("method") == "model" else 1, rank.get(m.get("quality_tier"), 3), -(m.get("quality") or 0)))
        chosen.append(pool[0])
    return chosen


def apply_overrides(measurements, overrides):
    if not overrides:
        return measurements
    adjusted = [m for m in measurements if m["name"] not in overrides]
    for name, value in overrides.items():
        adjusted.append(
            {
                "name": name,
                "label": {"HC": "Head circumference", "AC": "Abdominal circumference", "LVW": "Lateral ventricle atrial width", "BPD": "Biparietal diameter", "OFD": "Occipitofrontal diameter"}[name],
                "value_mm": float(value),
                "sd_mm": 0.0,
                "value_px": None,
                "method": "manual",
                "quality_tier": "good",
                "quality": 1.0,
                "calibrated": True,
                "model": {"name": "clinician", "version": "manual"},
                "source": "clinician",
            }
        )
    return adjusted


def build_content(db, study):
    patient = study.patient
    ga = study.gestational_age_weeks
    rows = current_results(db, study.id)
    scans = []
    measurements = []
    flags = []
    models = {}
    learned = []
    for result, scan in rows:
        raw = result.raw
        plane = raw.get("plane") or {}
        subplane = raw.get("subplane") if raw.get("routing", {}).get("plane") == "head" else None
        artifacts = {a["kind"]: a["name"] for a in raw.get("artifacts", [])}
        scan_measurements = [_measurement_view(m, scan.id, ga) for m in raw.get("measurements", [])]
        measurements.extend(scan_measurements)
        for flag in raw.get("flags", []):
            flags.append(dict(flag, scan_id=scan.id, filename=scan.original_filename))
        for prediction in (plane, subplane):
            if prediction and prediction.get("model"):
                models[prediction["model"]["name"]] = prediction["model"]["version"]
        for item in raw.get("segmentations", []):
            models[item["model"]["name"]] = item["model"]["version"]
        if raw.get("learned_findings"):
            learned.append(raw["learned_findings"])
        scans.append(
            {
                "scan_id": scan.id,
                "result_id": result.id,
                "filename": scan.original_filename,
                "plane": raw.get("routing", {}).get("plane"),
                "plane_display": raw.get("routing", {}).get("plane_display") or plane.get("display_label"),
                "plane_confidence": plane.get("confidence"),
                "plane_uncertainty_std": (plane.get("uncertainty") or {}).get("predicted_class_std"),
                "plane_flagged": (plane.get("uncertainty") or {}).get("flagged"),
                "plane_overridden": bool(raw.get("routing", {}).get("overridden")),
                "subplane": raw.get("routing", {}).get("subplane"),
                "subplane_display": raw.get("routing", {}).get("subplane_display") or (subplane.get("display_label") if subplane else None),
                "subplane_confidence": subplane.get("confidence") if subplane else None,
                "subplane_uncertainty_std": (subplane.get("uncertainty") or {}).get("predicted_class_std") if subplane else None,
                "quality_score": (raw.get("quality") or {}).get("score"),
                "pixel_spacing_mm": scan.pixel_spacing_mm,
                "measurements": [m["name"] for m in scan_measurements],
                "routing_reason": raw.get("routing", {}).get("reason"),
                "annotated_artifact": artifacts.get("annotated"),
                "gradcam_artifact": next((a["name"] for a in raw.get("artifacts", []) if a["kind"] == "gradcam"), None),
                "artifact_dir": result.artifact_dir,
                "pipeline_version": raw.get("pipeline_version"),
                "analyzed_at": raw.get("created_at"),
            }
        )
    selected = select_measurements(measurements)
    findings, summary = risk_engine.evaluate(selected, ga)
    learned_summary = None
    if learned:
        labels = learned[0].keys()
        learned_summary = {
            label: {
                "probability": round(sum(item[label]["probability"] for item in learned) / len(learned), 4),
                "mc_std": round(max(item[label]["mc_std"] for item in learned), 4),
            }
            for label in labels
        }
    pending = db.execute(select(func.count(Scan.id)).where(Scan.study_id == study.id, Scan.status != "analyzed")).scalar_one()
    return {
        "generated_at": utcnow().isoformat(),
        "pipeline_version": pipeline_version(),
        "patient": {
            "id": patient.id,
            "mrn": patient.mrn,
            "full_name": patient.full_name,
            "date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else None,
            "age_years": _age_years(patient.date_of_birth, study.study_date),
            "gravida": patient.gravida,
            "para": patient.para,
        },
        "study": {
            "id": study.id,
            "study_date": study.study_date.isoformat(),
            "gestational_age_weeks": ga,
            "gestational_age_label": format_ga(ga),
            "lmp_date": study.lmp_date.isoformat() if study.lmp_date else None,
            "indication": study.indication,
            "referring_clinician": study.referring_clinician,
        },
        "scans": scans,
        "measurements": selected,
        "all_measurements": measurements,
        "findings": findings,
        "risk_summary": summary,
        "learned_findings": learned_summary,
        "flags": flags,
        "models": [{"name": k, "version": v} for k, v in sorted(models.items())],
        "pending_scans": int(pending),
        "disclaimer": DISCLAIMER,
    }


def _write_study_findings(db, study_id, findings):
    db.execute(delete(Finding).where(Finding.study_id == study_id, Finding.scope == "study"))
    db.add_all(_finding_rows(study_id, None, findings, "study"))


def refresh_study_report(study_id, db=None):
    owns = db is None
    db = db or SessionLocal()
    try:
        study = db.get(Study, study_id)
        if study is None:
            return None
        if not current_results(db, study_id):
            return None
        content = build_content(db, study)
        _write_study_findings(db, study_id, content["findings"])
        latest = db.execute(select(Report).where(Report.study_id == study_id).order_by(Report.version.desc()).limit(1)).scalar_one_or_none()
        if latest is not None and latest.status == "draft":
            if latest.measurement_overrides:
                adjusted = apply_overrides(content["measurements"], latest.measurement_overrides)
                content["adjusted_findings"], _ = risk_engine.evaluate(adjusted, study.gestational_age_weeks)
            latest.content = content
            latest.generated_at = utcnow()
            report = latest
        else:
            report = Report(study_id=study_id, version=(latest.version + 1) if latest else 1, status="draft", content=content)
            db.add(report)
        study.status = "in_review"
        if owns:
            db.commit()
        else:
            db.flush()
        return report.id
    finally:
        if owns:
            db.close()


def apply_review(db, report, reviewer, payload):
    study = db.get(Study, report.study_id)
    report.clinician_impression = payload.impression
    report.clinician_notes = payload.notes
    report.clinician_findings = [f.model_dump() for f in payload.clinician_findings]
    report.measurement_overrides = dict(payload.measurement_overrides)
    content = dict(report.content)
    adjusted = apply_overrides(content.get("measurements", []), report.measurement_overrides)
    adjusted_findings, adjusted_summary = risk_engine.evaluate(adjusted, study.gestational_age_weeks)
    content["adjusted_measurements"] = adjusted
    content["adjusted_findings"] = adjusted_findings
    content["adjusted_summary"] = adjusted_summary
    report.content = content
    report.reviewed_by_id = reviewer.id
    report.reviewed_at = utcnow()
    report.review_decision = payload.decision
    if payload.decision == "approve":
        report.status = "approved"
        report.approved_findings = report.clinician_findings
        study.status = "reported"
    elif payload.decision == "reject":
        report.status = "rejected"
        study.status = "open"
    else:
        report.status = "rescan_requested"
        study.status = "rescan_requested"
    return report

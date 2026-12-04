import logging
import traceback
from pathlib import Path

from sqlalchemy import delete, select, update

from ai_engine.abnormality import risk_engine
from ai_engine.measurements.calculator import apply_spacing
from backend.app.db.models import (
    AnalysisJob,
    AnalysisResult,
    Artifact,
    Finding,
    Measurement,
    ModelPrediction,
    Scan,
    utcnow,
)
from backend.app.db.session import SessionLocal
from backend.app.services import storage

logger = logging.getLogger("maacs.analysis")

RETRY = "retry"
DONE = "done"
FAILED = "failed"


def _progress_writer(job_id):
    state = {"progress": -1, "stage": None}

    def write(progress, stage):
        if stage == state["stage"] and progress - state["progress"] < 5:
            return
        state["progress"], state["stage"] = progress, stage
        try:
            with SessionLocal() as db:
                db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(progress=int(progress), stage=stage))
                db.commit()
        except Exception:
            logger.exception("Could not update progress for job %s", job_id)

    return write


def _measurement_rows(result, raw):
    rows = []
    for item in raw.get("measurements", []):
        details = {k: v for k, v in item.items() if k not in {"name", "value_px", "sd_px", "value_mm", "sd_mm", "calibrated", "method", "quality", "quality_tier"}}
        rows.append(
            Measurement(
                result_id=result.id,
                scan_id=result.scan_id,
                name=item["name"],
                value_px=item["value_px"],
                sd_px=item.get("sd_px"),
                value_mm=item.get("value_mm"),
                sd_mm=item.get("sd_mm"),
                calibrated=bool(item.get("calibrated")),
                method=item["method"],
                model_name=item["model"]["name"],
                model_version=str(item["model"].get("version", "")),
                quality=item.get("quality"),
                quality_tier=item.get("quality_tier"),
                details=details,
            )
        )
    return rows


def _finding_rows(study_id, result_id, findings, scope):
    rows = []
    for item in findings:
        rows.append(
            Finding(
                study_id=study_id,
                result_id=result_id,
                scope=scope,
                condition=item["condition"],
                assessable=bool(item.get("assessable")),
                probability=item.get("probability"),
                risk_tier=item.get("risk_tier", "not_assessable"),
                severity=item.get("severity", "not_assessable"),
                z_score=item.get("z_score"),
                centile=item.get("centile"),
                source=item.get("source", "clinical_rule_engine"),
                details=item,
            )
        )
    return rows


def persist_result(db, job, scan, raw, output_dir):
    db.execute(update(AnalysisResult).where(AnalysisResult.scan_id == scan.id).values(is_current=False))
    subplane = raw.get("subplane") if raw.get("routing", {}).get("plane") == "head" else None
    result = AnalysisResult(
        scan_id=scan.id,
        job_id=job.id,
        is_current=True,
        pipeline_version=raw["pipeline_version"],
        preprocessing_version=raw["preprocessing_version"],
        plane_label=raw["routing"]["plane"],
        plane_confidence=raw["plane"]["confidence"],
        subplane_label=raw["routing"].get("subplane"),
        subplane_confidence=subplane["confidence"] if subplane else None,
        quality_score=raw["quality"]["score"],
        requires_review=True,
        artifact_dir=str(output_dir),
        raw=raw,
    )
    db.add(result)
    db.flush()
    for task, prediction in (("plane", raw.get("plane")), ("subplane", raw.get("subplane"))):
        if not prediction:
            continue
        db.add(
            ModelPrediction(
                result_id=result.id,
                scan_id=scan.id,
                task=task,
                model_name=prediction["model"]["name"],
                model_version=str(prediction["model"]["version"]),
                label=prediction["label"],
                confidence=prediction["confidence"],
                probabilities=prediction["probabilities"],
                uncertainty=prediction.get("uncertainty", {}),
            )
        )
    db.add_all(_measurement_rows(result, raw))
    db.add_all(_finding_rows(scan.study_id, result.id, raw.get("findings", []), "scan"))
    for artifact in raw.get("artifacts", []):
        db.add(
            Artifact(
                result_id=result.id,
                scan_id=scan.id,
                name=artifact["name"],
                kind=artifact["kind"],
                label=artifact["label"],
                path=str(Path(output_dir) / artifact["name"]),
            )
        )
    return result


def run_job(job_id):
    from ai_engine.pipeline import AnalysisPipeline
    from backend.app.services.reporting import refresh_study_report

    with SessionLocal() as db:
        job = db.get(AnalysisJob, job_id)
        if job is None:
            logger.warning("Job %s no longer exists", job_id)
            return FAILED
        if job.status in ("completed", "cancelled"):
            return DONE
        scan = db.get(Scan, job.scan_id)
        job.status = "running"
        job.attempts += 1
        job.started_at = utcnow()
        job.error = None
        job.progress = 2
        job.stage = "loading"
        scan.status = "processing"
        db.commit()
        scan_id = scan.id
        study_id = scan.study_id
        ga_weeks = scan.study.gestational_age_weeks
        spacing = scan.pixel_spacing_mm
        source_path = storage.original_path(scan)
        options = dict(job.options or {})
        attempts, max_attempts = job.attempts, job.max_attempts

    output_dir = storage.result_dir(scan_id, job_id)
    try:
        raw = AnalysisPipeline().analyze(
            source_path,
            output_dir,
            pixel_spacing_mm=spacing,
            ga_weeks=ga_weeks,
            progress=_progress_writer(job_id),
            override_plane=options.get("override_plane"),
            override_subplane=options.get("override_subplane"),
        )
        raw["job_id"] = job_id
        raw["scan_id"] = scan_id
        with SessionLocal() as db:
            job = db.get(AnalysisJob, job_id)
            scan = db.get(Scan, scan_id)
            result = persist_result(db, job, scan, raw, output_dir)
            job.status = "completed"
            job.progress = 100
            job.stage = "completed"
            job.result_id = result.id
            job.finished_at = utcnow()
            scan.status = "analyzed"
            db.commit()
        try:
            refresh_study_report(study_id)
        except Exception:
            logger.exception("Report refresh failed for study %s", study_id)
        logger.info("Job %s completed for scan %s", job_id, scan_id)
        return DONE
    except Exception as exc:
        logger.error("Job %s failed on attempt %s: %s", job_id, attempts, exc)
        detail = f"{type(exc).__name__}: {exc}"
        retry = attempts < max_attempts and not isinstance(exc, (FileNotFoundError, ValueError))
        with SessionLocal() as db:
            job = db.get(AnalysisJob, job_id)
            scan = db.get(Scan, scan_id)
            if job is not None:
                job.error = detail
                job.stage = "error"
                if retry:
                    job.status = "retrying"
                else:
                    job.status = "failed"
                    job.finished_at = utcnow()
                    job.options = dict(job.options or {}, traceback=traceback.format_exc()[-4000:])
                    if scan is not None:
                        scan.status = "failed"
                db.commit()
        return RETRY if retry else FAILED


def recompute_scan_findings(db, scan):
    result = db.execute(
        select(AnalysisResult).where(AnalysisResult.scan_id == scan.id, AnalysisResult.is_current.is_(True))
    ).scalar_one_or_none()
    if result is None:
        return None
    raw = dict(result.raw)
    raw["measurements"] = apply_spacing(raw.get("measurements", []), scan.pixel_spacing_mm)
    raw["image"] = dict(raw.get("image", {}), pixel_spacing_mm=scan.pixel_spacing_mm, spacing_source=scan.spacing_source)
    ga = scan.study.gestational_age_weeks
    raw["gestational_age_weeks"] = ga
    findings, summary = risk_engine.evaluate(raw["measurements"], ga)
    raw["measurements"] = risk_engine.annotate(raw["measurements"], ga)
    raw["findings"] = findings
    raw["risk_summary"] = summary
    flags = [f for f in raw.get("flags", []) if f["code"] != "uncalibrated"]
    if raw["measurements"] and not scan.pixel_spacing_mm:
        flags.append({"code": "uncalibrated", "severity": "warning", "message": "Pixel spacing is unknown; measurements are reported in pixels only until the scan is calibrated"})
    raw["flags"] = flags
    result.raw = raw
    db.execute(delete(Measurement).where(Measurement.result_id == result.id))
    db.execute(delete(Finding).where(Finding.result_id == result.id))
    db.add_all(_measurement_rows(result, raw))
    db.add_all(_finding_rows(scan.study_id, result.id, findings, "scan"))
    return result

from datetime import timedelta

import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ai_engine.config import pipeline_version, preprocessing_version
from ai_engine.registry import ModelRegistry
from backend.app.api.deps import ALL_ROLES, require_roles
from backend.app.db.models import (
    AnalysisJob,
    AnalysisResult,
    AuditEvent,
    Finding,
    Patient,
    Report,
    Scan,
    Study,
    User,
    utcnow,
)
from backend.app.db.session import get_db
from backend.app.services import audit, queue

router = APIRouter(tags=["system"])


@router.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:
        database = f"error: {exc}"
    registry = ModelRegistry.get()
    return {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "task_backend": queue.backend_name(),
        "pipeline_version": pipeline_version(),
        "models": {"plane_classifier": registry.plane.available, "brain_subplane": registry.subplane.available},
    }


@router.get("/api/models/")
def models(_: User = Depends(require_roles(*ALL_ROLES))):
    registry = ModelRegistry.get()
    return {
        "pipeline_version": pipeline_version(),
        "preprocessing_version": preprocessing_version(),
        "task_backend": queue.backend_name(),
        "models": registry.describe(),
    }


@router.get("/api/dashboard/summary")
def dashboard(db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    count = lambda model: db.execute(select(func.count()).select_from(model)).scalar_one()
    week_ago = utcnow() - timedelta(days=7)
    jobs_by_status = dict(db.execute(select(AnalysisJob.status, func.count()).group_by(AnalysisJob.status)).all())
    planes = dict(
        db.execute(
            select(AnalysisResult.plane_label, func.count()).where(AnalysisResult.is_current.is_(True)).group_by(AnalysisResult.plane_label)
        ).all()
    )
    subplanes = dict(
        db.execute(
            select(AnalysisResult.subplane_label, func.count())
            .where(AnalysisResult.is_current.is_(True), AnalysisResult.subplane_label.is_not(None))
            .group_by(AnalysisResult.subplane_label)
        ).all()
    )
    latest_reports = (
        select(Report.study_id, func.max(Report.version).label("version")).group_by(Report.study_id).subquery()
    )
    report_status = dict(
        db.execute(
            select(Report.status, func.count())
            .join(latest_reports, (Report.study_id == latest_reports.c.study_id) & (Report.version == latest_reports.c.version))
            .group_by(Report.status)
        ).all()
    )
    alerts = db.execute(
        select(Finding, Study, Patient)
        .join(Study, Study.id == Finding.study_id)
        .join(Patient, Patient.id == Study.patient_id)
        .where(Finding.scope == "study", Finding.risk_tier.in_(["high", "moderate"]), Study.status != "reported")
        .order_by(Finding.probability.desc())
        .limit(10)
    ).all()
    recent = db.execute(
        select(Scan, Study, Patient)
        .join(Study, Study.id == Scan.study_id)
        .join(Patient, Patient.id == Study.patient_id)
        .order_by(Scan.created_at.desc())
        .limit(8)
    ).all()
    recent_items = []
    for scan, study, patient in recent:
        result = db.execute(select(AnalysisResult).where(AnalysisResult.scan_id == scan.id, AnalysisResult.is_current.is_(True))).scalar_one_or_none()
        recent_items.append(
            {
                "scan_id": scan.id,
                "filename": scan.original_filename,
                "status": scan.status,
                "created_at": scan.created_at.isoformat(),
                "study_id": study.id,
                "patient_mrn": patient.mrn,
                "patient_name": patient.full_name,
                "plane_label": result.plane_label if result else None,
                "subplane_label": result.subplane_label if result else None,
                "plane_confidence": result.plane_confidence if result else None,
            }
        )
    durations = db.execute(
        select(AnalysisJob.started_at, AnalysisJob.finished_at).where(AnalysisJob.status == "completed").order_by(AnalysisJob.finished_at.desc()).limit(50)
    ).all()
    seconds = [(f - s).total_seconds() for s, f in durations if s and f]
    return {
        "counts": {
            "patients": count(Patient),
            "studies": count(Study),
            "scans": count(Scan),
            "analyses": count(AnalysisResult),
            "scans_last_7_days": db.execute(select(func.count(Scan.id)).where(Scan.created_at >= week_ago)).scalar_one(),
        },
        "jobs": jobs_by_status,
        "planes": planes,
        "subplanes": subplanes,
        "reports": report_status,
        "average_analysis_seconds": round(sum(seconds) / len(seconds), 2) if seconds else None,
        "alerts": [
            {
                "study_id": study.id,
                "patient_id": patient.id,
                "patient_mrn": patient.mrn,
                "patient_name": patient.full_name,
                "condition": finding.condition,
                "label": finding.details.get("label"),
                "probability": finding.probability,
                "risk_tier": finding.risk_tier,
                "severity": finding.severity,
            }
            for finding, study, patient in alerts
        ],
        "recent_scans": recent_items,
    }


@router.get("/api/audit/")
def audit_log(
    action: str | None = None,
    user_id: int | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    stmt = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)
    if action:
        stmt = stmt.where(AuditEvent.action.like(f"{action}%"))
    if user_id:
        stmt = stmt.where(AuditEvent.user_id == user_id)
    return [
        {
            "id": e.id,
            "created_at": e.created_at.isoformat(),
            "user_id": e.user_id,
            "user_email": e.user_email,
            "action": e.action,
            "entity_type": e.entity_type,
            "entity_id": e.entity_id,
            "ip_address": e.ip_address,
            "details": e.details,
        }
        for e in db.execute(stmt).scalars().all()
    ]


SLOTS = {
    "plane_classifier": ("plane", True),
    "brain_subplane": ("subplane", False),
    "head_hc": ("head", False),
    "ventricular_lvw": ("ventricle", False),
    "abdomen_ac": ("abdomen", False),
    "abnormality_fusion": ("fusion", False),
}


def _validate_checkpoint(slot, path):
    from ai_engine.abnormality.fusion_model import FusionPredictor
    from ai_engine.classification.base import ImageClassifier
    from ai_engine.segmentation.base import SegmentationModel

    if slot in ("plane_classifier", "brain_subplane"):
        probe = ImageClassifier(slot)
    elif slot == "abnormality_fusion":
        probe = FusionPredictor()
    else:
        probe = SegmentationModel(slot)
    probe.weights_path = Path(path)
    _ = probe.model
    info = probe.describe()
    return {"arch": info.get("arch"), "version": info.get("version")}


def _slot_path(slot):
    from ai_engine.config import model_spec, project_path

    if slot not in SLOTS:
        raise HTTPException(status_code=404, detail="Unknown model slot")
    return project_path(model_spec(slot)["weights"])


@router.post("/api/models/{slot}/weights")
def upload_weights(slot: str, request: Request, file: UploadFile = File(...), user: User = Depends(require_roles("admin"))):
    target = _slot_path(slot)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(dir=target.parent, suffix=".upload", delete=False)
    try:
        with handle:
            shutil.copyfileobj(file.file, handle)
        try:
            detected = _validate_checkpoint(slot, handle.name)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Checkpoint could not be loaded for {slot}: {exc}")
        if target.exists():
            shutil.copy2(target, target.with_name(target.stem + ".previous" + target.suffix))
        os.replace(handle.name, target)
    finally:
        if os.path.exists(handle.name):
            os.unlink(handle.name)
    audit.record("model.weights_uploaded", user=user, entity_type="model", entity_id=slot, details={"filename": file.filename, **detected}, request=request)
    return {"slot": slot, "weights": target.name, "detected": detected, "models": ModelRegistry.get().describe()}


@router.delete("/api/models/{slot}/weights")
def remove_weights(slot: str, request: Request, user: User = Depends(require_roles("admin"))):
    target = _slot_path(slot)
    if SLOTS[slot][1]:
        raise HTTPException(status_code=409, detail="The plane classifier is required and cannot be removed; upload a replacement instead")
    if target.exists():
        target.replace(target.with_name(target.stem + ".previous" + target.suffix))
    audit.record("model.weights_removed", user=user, entity_type="model", entity_id=slot, request=request)
    return {"slot": slot, "models": ModelRegistry.get().describe()}

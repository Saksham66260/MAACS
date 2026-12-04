from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.ingestion.loader import IngestionError, load_image_bytes
from backend.app.api.deps import ALL_ROLES, require_roles, require_roles_flexible
from backend.app.core.config import get_settings
from backend.app.db.models import AnalysisJob, AnalysisResult, Artifact, Scan, Study, User
from backend.app.db.session import get_db
from backend.app.schemas.common import AnalyzeRequest, CalibrationUpdate, JobOut, ScanOut
from backend.app.services import audit, queue, storage
from backend.app.services.analysis import recompute_scan_findings
from backend.app.services.reporting import refresh_study_report

router = APIRouter(tags=["scans"])

EXTENSIONS = {"png": "png", "jpeg": "jpg", "bmp": "bmp", "tiff": "tif", "dicom": "dcm"}


def scan_out(db, scan):
    data = ScanOut.model_validate(scan)
    result = db.execute(select(AnalysisResult).where(AnalysisResult.scan_id == scan.id, AnalysisResult.is_current.is_(True))).scalar_one_or_none()
    if result:
        data.plane_label = result.plane_label
        data.plane_confidence = result.plane_confidence
        data.subplane_label = result.subplane_label
    job = db.execute(select(AnalysisJob).where(AnalysisJob.scan_id == scan.id).order_by(AnalysisJob.created_at.desc()).limit(1)).scalar_one_or_none()
    if job:
        data.latest_job_id = job.id
        data.latest_job_status = job.status
        data.latest_job_progress = job.progress
    return data


def _get_scan(db, scan_id):
    scan = db.get(Scan, scan_id)
    if scan is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    return scan


def create_job(db, scan, user, options=None):
    active = db.execute(
        select(AnalysisJob).where(AnalysisJob.scan_id == scan.id, AnalysisJob.status.in_(["queued", "running", "retrying"]))
    ).scalar_one_or_none()
    if active is not None:
        return active, False
    job = AnalysisJob(
        scan_id=scan.id,
        status="queued",
        progress=0,
        stage="queued",
        backend=queue.backend_name(),
        max_attempts=get_settings().job_max_attempts,
        options={k: v for k, v in (options or {}).items() if v},
        created_by_id=user.id if user else None,
    )
    db.add(job)
    scan.status = "queued"
    db.flush()
    return job, True


@router.get("/api/studies/{study_id}/scans/", response_model=list[ScanOut])
def list_scans(study_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    if db.get(Study, study_id) is None:
        raise HTTPException(status_code=404, detail="Study not found")
    scans = db.execute(select(Scan).where(Scan.study_id == study_id).order_by(Scan.created_at)).scalars().all()
    return [scan_out(db, s) for s in scans]


@router.post("/api/studies/{study_id}/scans/", status_code=201)
async def upload_scans(
    study_id: int,
    request: Request,
    files: list[UploadFile] = File(...),
    pixel_spacing_mm: float | None = Form(default=None),
    auto_analyze: bool = Form(default=True),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ALL_ROLES)),
):
    study = db.get(Study, study_id)
    if study is None:
        raise HTTPException(status_code=404, detail="Study not found")
    if pixel_spacing_mm is not None and not (0.001 < pixel_spacing_mm < 5):
        raise HTTPException(status_code=422, detail="Pixel spacing must be between 0.001 and 5 mm/pixel")
    if len(files) > 50:
        raise HTTPException(status_code=422, detail="At most 50 files can be uploaded at once")
    limit = get_settings().max_upload_mb * 1024 * 1024
    outcomes = []
    dispatch = []
    for upload in files:
        name = storage.safe_filename(upload.filename)
        data = await upload.read(limit + 1)
        if len(data) > limit:
            outcomes.append({"filename": name, "error": f"File exceeds {get_settings().max_upload_mb} MB"})
            continue
        try:
            loaded = load_image_bytes(data)
        except IngestionError as exc:
            outcomes.append({"filename": name, "error": str(exc)})
            continue
        digest = storage.sha256_bytes(data)
        duplicate = db.execute(select(Scan.id).where(Scan.study_id == study_id, Scan.sha256 == digest)).scalar_one_or_none()
        if duplicate:
            outcomes.append({"filename": name, "error": f"Duplicate of scan #{duplicate} in this study", "duplicate_of": duplicate})
            continue
        spacing = pixel_spacing_mm or loaded.pixel_spacing_mm
        source = "manual" if pixel_spacing_mm else loaded.spacing_source
        scan = Scan(
            study_id=study_id,
            original_filename=name,
            stored_filename="pending",
            content_type=upload.content_type,
            file_format=loaded.file_format,
            sha256=digest,
            size_bytes=len(data),
            width=loaded.width,
            height=loaded.height,
            pixel_spacing_mm=spacing,
            spacing_source=source,
            status="uploaded",
            metadata_json=loaded.metadata,
            uploaded_by_id=user.id,
        )
        db.add(scan)
        db.flush()
        scan.stored_filename = storage.write_original(scan.id, EXTENSIONS.get(loaded.file_format, "bin"), data)
        storage.write_display(scan.id, loaded.rgb)
        job_id = None
        if auto_analyze:
            job, created = create_job(db, scan, user)
            job_id = job.id
            if created:
                dispatch.append(job.id)
        audit.record("scan.uploaded", user=user, entity_type="scan", entity_id=scan.id, details={"filename": name, "format": loaded.file_format, "sha256": digest}, request=request, db=db)
        outcomes.append({"filename": name, "scan": scan_out(db, scan).model_dump(mode="json"), "job_id": job_id})
    db.commit()
    for job_id in dispatch:
        queue.dispatch(job_id)
    return {"results": outcomes, "uploaded": sum(1 for o in outcomes if "scan" in o), "failed": sum(1 for o in outcomes if "error" in o)}


@router.get("/api/scans/{scan_id}", response_model=ScanOut)
def get_scan(scan_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    return scan_out(db, _get_scan(db, scan_id))


@router.get("/api/scans/{scan_id}/image")
def scan_image(scan_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles_flexible(*ALL_ROLES))):
    _get_scan(db, scan_id)
    path = storage.display_path(scan_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Image not available")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/scans/{scan_id}/thumbnail")
def scan_thumbnail(scan_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles_flexible(*ALL_ROLES))):
    _get_scan(db, scan_id)
    path = storage.thumbnail_path(scan_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Thumbnail not available")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/scans/{scan_id}/original")
def scan_original(scan_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles_flexible(*ALL_ROLES))):
    scan = _get_scan(db, scan_id)
    path = storage.original_path(scan)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original file missing")
    audit.record("scan.downloaded", user=user, entity_type="scan", entity_id=scan.id, request=request)
    return FileResponse(path, filename=scan.original_filename)


@router.get("/api/scans/{scan_id}/artifacts/{result_id}/{name}")
def scan_artifact(scan_id: int, result_id: int, name: str, db: Session = Depends(get_db), _: User = Depends(require_roles_flexible(*ALL_ROLES))):
    artifact = db.execute(select(Artifact).where(Artifact.scan_id == scan_id, Artifact.result_id == result_id, Artifact.name == name)).scalar_one_or_none()
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    path = Path(artifact.path)
    if not path.exists() or not storage.is_within(get_settings().scans_dir, path):
        raise HTTPException(status_code=404, detail="Artifact file missing")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.patch("/api/scans/{scan_id}/calibration", response_model=ScanOut)
def calibrate(scan_id: int, payload: CalibrationUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    scan = _get_scan(db, scan_id)
    previous = scan.pixel_spacing_mm
    scan.pixel_spacing_mm = payload.pixel_spacing_mm
    scan.spacing_source = "manual_calibration" if payload.pixel_spacing_mm else None
    db.flush()
    recompute_scan_findings(db, scan)
    refresh_study_report(scan.study_id, db=db)
    audit.record("scan.calibrated", user=user, entity_type="scan", entity_id=scan.id, details={"previous": previous, "pixel_spacing_mm": payload.pixel_spacing_mm}, request=request, db=db)
    db.commit()
    return scan_out(db, scan)


@router.post("/api/scans/{scan_id}/analyze/", response_model=JobOut, status_code=202)
def analyze(scan_id: int, request: Request, payload: AnalyzeRequest | None = None, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    scan = _get_scan(db, scan_id)
    job, created = create_job(db, scan, user, (payload or AnalyzeRequest()).model_dump())
    audit.record("scan.analysis_requested", user=user, entity_type="scan", entity_id=scan.id, details={"job_id": job.id, "options": job.options}, request=request, db=db)
    db.commit()
    if created:
        queue.dispatch(job.id)
    return job


@router.get("/api/scans/{scan_id}/jobs", response_model=list[JobOut])
def scan_jobs(scan_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    _get_scan(db, scan_id)
    return db.execute(select(AnalysisJob).where(AnalysisJob.scan_id == scan_id).order_by(AnalysisJob.created_at.desc())).scalars().all()


@router.get("/api/scans/{scan_id}/results/")
def scan_results(scan_id: int, request: Request, result_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    scan = _get_scan(db, scan_id)
    history = db.execute(select(AnalysisResult).where(AnalysisResult.scan_id == scan_id).order_by(AnalysisResult.created_at.desc())).scalars().all()
    if result_id is not None:
        result = next((r for r in history if r.id == result_id), None)
        if result is None:
            raise HTTPException(status_code=404, detail="Result not found")
    else:
        result = next((r for r in history if r.is_current), None)
    job = db.execute(select(AnalysisJob).where(AnalysisJob.scan_id == scan_id).order_by(AnalysisJob.created_at.desc()).limit(1)).scalar_one_or_none()
    payload = {
        "scan": scan_out(db, scan).model_dump(mode="json"),
        "study_id": scan.study_id,
        "patient_id": scan.study.patient_id,
        "gestational_age_weeks": scan.study.gestational_age_weeks,
        "job": JobOut.model_validate(job).model_dump(mode="json") if job else None,
        "history": [
            {"result_id": r.id, "created_at": r.created_at.isoformat(), "plane_label": r.plane_label, "subplane_label": r.subplane_label, "is_current": r.is_current, "job_id": r.job_id}
            for r in history
        ],
        "result": None,
    }
    if result is not None:
        artifacts = db.execute(select(Artifact).where(Artifact.result_id == result.id)).scalars().all()
        payload["result"] = {
            "id": result.id,
            "created_at": result.created_at.isoformat(),
            "is_current": result.is_current,
            "pipeline_version": result.pipeline_version,
            "preprocessing_version": result.preprocessing_version,
            "requires_review": result.requires_review,
            "data": result.raw,
            "artifacts": [
                {"name": a.name, "kind": a.kind, "label": a.label, "url": f"/api/scans/{scan_id}/artifacts/{result.id}/{a.name}"}
                for a in artifacts
            ],
        }
    audit.record("scan.results_viewed", user=user, entity_type="scan", entity_id=scan_id, request=request)
    return payload


@router.delete("/api/scans/{scan_id}", status_code=204)
def delete_scan(scan_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles("admin", "clinician"))):
    scan = _get_scan(db, scan_id)
    study_id = scan.study_id
    db.delete(scan)
    db.flush()
    refresh_study_report(study_id, db=db)
    audit.record("scan.deleted", user=user, entity_type="scan", entity_id=scan_id, request=request, db=db)
    db.commit()
    storage.remove_scan_files(scan_id)


@router.get("/api/jobs/{job_id}/", response_model=JobOut)
def get_job(job_id: str, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    job = db.get(AnalysisJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/api/jobs/", response_model=list[JobOut])
def list_jobs(status: str | None = None, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    stmt = select(AnalysisJob).order_by(AnalysisJob.created_at.desc()).limit(100)
    if status:
        stmt = stmt.where(AnalysisJob.status == status)
    return db.execute(stmt).scalars().all()

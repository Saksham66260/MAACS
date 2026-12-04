from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api.deps import ALL_ROLES, require_roles
from backend.app.db.models import Patient, Report, Scan, Study, User
from backend.app.db.session import get_db
from backend.app.schemas.common import StudyCreate, StudyOut, StudyUpdate
from backend.app.services import audit
from backend.app.services.analysis import recompute_scan_findings
from backend.app.services.reporting import refresh_study_report

router = APIRouter(prefix="/api/studies", tags=["studies"])


def ga_from_lmp(lmp, on):
    if not lmp:
        return None
    days = (on - lmp).days
    if days <= 0:
        return None
    return round(days / 7.0, 2)


def study_out(db, study):
    data = StudyOut.model_validate(study)
    data.scan_count = db.execute(select(func.count(Scan.id)).where(Scan.study_id == study.id)).scalar_one()
    data.patient_mrn = study.patient.mrn
    data.patient_name = study.patient.full_name
    report = db.execute(select(Report).where(Report.study_id == study.id).order_by(Report.version.desc()).limit(1)).scalar_one_or_none()
    if report:
        data.report_status = report.status
        data.report_id = report.id
    return data


def _resolve_ga(values, study_date):
    ga = values.get("gestational_age_weeks")
    if ga is None and values.get("lmp_date"):
        ga = ga_from_lmp(values["lmp_date"], study_date)
    if ga is not None and not (8 <= ga <= 44):
        raise HTTPException(status_code=422, detail="Gestational age must be between 8 and 44 weeks")
    return ga


@router.get("/", response_model=list[StudyOut])
def list_studies(
    patient_id: int | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*ALL_ROLES)),
):
    stmt = select(Study).order_by(Study.study_date.desc(), Study.id.desc())
    if patient_id is not None:
        stmt = stmt.where(Study.patient_id == patient_id)
    if status:
        stmt = stmt.where(Study.status == status)
    return [study_out(db, s) for s in db.execute(stmt.limit(limit)).scalars().all()]


@router.post("/", response_model=StudyOut, status_code=201)
def create_study(payload: StudyCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    if db.get(Patient, payload.patient_id) is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    values = payload.model_dump()
    values["study_date"] = values.get("study_date") or date.today()
    values["gestational_age_weeks"] = _resolve_ga(values, values["study_date"])
    study = Study(**values, created_by_id=user.id)
    db.add(study)
    db.flush()
    audit.record("study.created", user=user, entity_type="study", entity_id=study.id, request=request, db=db)
    db.commit()
    return study_out(db, study)


@router.get("/{study_id}", response_model=StudyOut)
def get_study(study_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    study = db.get(Study, study_id)
    if study is None:
        raise HTTPException(status_code=404, detail="Study not found")
    return study_out(db, study)


@router.patch("/{study_id}", response_model=StudyOut)
def update_study(study_id: int, payload: StudyUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    study = db.get(Study, study_id)
    if study is None:
        raise HTTPException(status_code=404, detail="Study not found")
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(study, key, value)
    if "gestational_age_weeks" not in changes and "lmp_date" in changes:
        study.gestational_age_weeks = _resolve_ga({"lmp_date": study.lmp_date}, study.study_date)
    elif changes.get("gestational_age_weeks") is not None:
        _resolve_ga({"gestational_age_weeks": study.gestational_age_weeks}, study.study_date)
    db.flush()
    if {"gestational_age_weeks", "lmp_date", "study_date"} & set(changes):
        for scan in study.scans:
            recompute_scan_findings(db, scan)
        refresh_study_report(study.id, db=db)
    audit.record("study.updated", user=user, entity_type="study", entity_id=study.id, details={"fields": sorted(changes)}, request=request, db=db)
    db.commit()
    return study_out(db, study)

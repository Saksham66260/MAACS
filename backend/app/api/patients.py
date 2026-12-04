from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.api.deps import ALL_ROLES, require_roles
from backend.app.db.models import Patient, Scan, Study, User
from backend.app.db.session import get_db
from backend.app.schemas.common import PatientCreate, PatientOut, PatientUpdate
from backend.app.services import audit, storage

router = APIRouter(prefix="/api/patients", tags=["patients"])


def _out(db, patient):
    stats = db.execute(select(func.count(Study.id), func.max(Study.study_date)).where(Study.patient_id == patient.id)).one()
    data = PatientOut.model_validate(patient)
    data.study_count = stats[0] or 0
    data.last_study_date = stats[1]
    return data


@router.get("/", response_model=list[PatientOut])
def list_patients(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*ALL_ROLES)),
):
    stmt = select(Patient).order_by(Patient.updated_at.desc())
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Patient.mrn).like(like), func.lower(Patient.full_name).like(like)))
    patients = db.execute(stmt.offset(offset).limit(limit)).scalars().all()
    return [_out(db, p) for p in patients]


@router.post("/", response_model=PatientOut, status_code=201)
def create_patient(payload: PatientCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    if db.execute(select(Patient.id).where(Patient.mrn == payload.mrn)).first():
        raise HTTPException(status_code=409, detail="A patient with this MRN already exists")
    patient = Patient(**payload.model_dump(), created_by_id=user.id)
    db.add(patient)
    db.flush()
    audit.record("patient.created", user=user, entity_type="patient", entity_id=patient.id, request=request, db=db)
    db.commit()
    return _out(db, patient)


@router.get("/{patient_id}", response_model=PatientOut)
def get_patient(patient_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    audit.record("patient.viewed", user=user, entity_type="patient", entity_id=patient.id, request=request, db=db)
    db.commit()
    return _out(db, patient)


@router.patch("/{patient_id}", response_model=PatientOut)
def update_patient(patient_id: int, payload: PatientUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    changes = payload.model_dump(exclude_unset=True)
    if "mrn" in changes and changes["mrn"] != patient.mrn:
        if db.execute(select(Patient.id).where(Patient.mrn == changes["mrn"])).first():
            raise HTTPException(status_code=409, detail="A patient with this MRN already exists")
    for key, value in changes.items():
        setattr(patient, key, value)
    audit.record("patient.updated", user=user, entity_type="patient", entity_id=patient.id, details={"fields": sorted(changes)}, request=request, db=db)
    db.commit()
    return _out(db, patient)


@router.delete("/{patient_id}", status_code=204)
def delete_patient(patient_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles("admin"))):
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    scan_ids = db.execute(select(Scan.id).join(Study).where(Study.patient_id == patient_id)).scalars().all()
    db.delete(patient)
    audit.record("patient.deleted", user=user, entity_type="patient", entity_id=patient_id, details={"mrn": patient.mrn, "scans": len(scan_ids)}, request=request, db=db)
    db.commit()
    for scan_id in scan_ids:
        storage.remove_scan_files(scan_id)

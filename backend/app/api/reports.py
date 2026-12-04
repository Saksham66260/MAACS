from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.abnormality import risk_engine
from backend.app.api.deps import ALL_ROLES, CLINICAL_REVIEWERS, require_roles, require_roles_flexible
from backend.app.core.config import get_settings
from backend.app.db.models import Report, Study, User
from backend.app.db.session import get_db
from backend.app.schemas.common import DraftUpdate, ReviewRequest
from backend.app.services import audit
from backend.app.services.reporting import apply_overrides, apply_review, refresh_study_report
from backend.app.services.exports.docx_report import render_docx
from backend.app.services.exports.pdf_report import render_pdf

router = APIRouter(tags=["reports"])


def report_out(db, report):
    reviewer = db.get(User, report.reviewed_by_id) if report.reviewed_by_id else None
    versions = db.execute(select(Report.id, Report.version, Report.status, Report.generated_at).where(Report.study_id == report.study_id).order_by(Report.version.desc())).all()
    return {
        "id": report.id,
        "study_id": report.study_id,
        "version": report.version,
        "status": report.status,
        "content": report.content,
        "generated_at": report.generated_at.isoformat(),
        "reviewed_at": report.reviewed_at.isoformat() if report.reviewed_at else None,
        "reviewed_by": {"id": reviewer.id, "full_name": reviewer.full_name, "email": reviewer.email} if reviewer else None,
        "review_decision": report.review_decision,
        "clinician_impression": report.clinician_impression,
        "clinician_notes": report.clinician_notes,
        "clinician_findings": report.clinician_findings or [],
        "measurement_overrides": report.measurement_overrides or {},
        "approved_findings": report.approved_findings or [],
        "versions": [{"id": v.id, "version": v.version, "status": v.status, "generated_at": v.generated_at.isoformat()} for v in versions],
    }


def _get_report(db, report_id):
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.get("/api/studies/{study_id}/report")
def study_report(study_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    if db.get(Study, study_id) is None:
        raise HTTPException(status_code=404, detail="Study not found")
    report = db.execute(select(Report).where(Report.study_id == study_id).order_by(Report.version.desc()).limit(1)).scalar_one_or_none()
    if report is None:
        report_id = refresh_study_report(study_id)
        if report_id is None:
            raise HTTPException(status_code=404, detail="No analysed scans in this study yet")
        report = db.get(Report, report_id)
    return report_out(db, report)


@router.post("/api/studies/{study_id}/report/generate")
def regenerate(study_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ALL_ROLES))):
    if db.get(Study, study_id) is None:
        raise HTTPException(status_code=404, detail="Study not found")
    report_id = refresh_study_report(study_id, db=db)
    if report_id is None:
        raise HTTPException(status_code=409, detail="No analysed scans in this study yet")
    audit.record("report.generated", user=user, entity_type="report", entity_id=report_id, request=request, db=db)
    db.commit()
    return report_out(db, db.get(Report, report_id))


@router.get("/api/reports/{report_id}/")
def get_report(report_id: int, db: Session = Depends(get_db), _: User = Depends(require_roles(*ALL_ROLES))):
    return report_out(db, _get_report(db, report_id))


@router.patch("/api/reports/{report_id}/draft")
def update_draft(report_id: int, payload: DraftUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_REVIEWERS))):
    report = _get_report(db, report_id)
    if report.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft reports can be edited")
    changes = payload.model_dump(exclude_unset=True)
    if "impression" in changes:
        report.clinician_impression = changes["impression"]
    if "notes" in changes:
        report.clinician_notes = changes["notes"]
    if changes.get("clinician_findings") is not None:
        report.clinician_findings = [dict(f) for f in changes["clinician_findings"]]
    if changes.get("measurement_overrides") is not None:
        report.measurement_overrides = dict(changes["measurement_overrides"])
        content = dict(report.content)
        adjusted = apply_overrides(content.get("measurements", []), report.measurement_overrides)
        study = db.get(Study, report.study_id)
        content["adjusted_findings"], content["adjusted_summary"] = risk_engine.evaluate(adjusted, study.gestational_age_weeks)
        content["adjusted_measurements"] = adjusted
        report.content = content
    audit.record("report.draft_saved", user=user, entity_type="report", entity_id=report.id, request=request, db=db)
    db.commit()
    return report_out(db, report)


@router.post("/api/reports/{report_id}/review/")
def review(report_id: int, payload: ReviewRequest, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_REVIEWERS))):
    report = _get_report(db, report_id)
    if report.status != "draft":
        raise HTTPException(status_code=409, detail="This report version has already been reviewed. Regenerate a new draft to review again.")
    apply_review(db, report, user, payload)
    audit.record("report.reviewed", user=user, entity_type="report", entity_id=report.id, details={"decision": payload.decision, "overrides": payload.measurement_overrides}, request=request, db=db)
    db.commit()
    return report_out(db, report)


def _export(report, db, user, request, kind):
    reviewer = db.get(User, report.reviewed_by_id) if report.reviewed_by_id else None
    directory = get_settings().reports_dir
    directory.mkdir(parents=True, exist_ok=True)
    mrn = "".join(c for c in report.content["patient"]["mrn"] if c.isalnum() or c in "-_") or "patient"
    filename = f"MAACS_{mrn}_study{report.study_id}_v{report.version}_{report.status}.{kind}"
    path = directory / f"report_{report.id}_{report.status}.{kind}"
    if kind == "pdf":
        render_pdf(report, reviewer.full_name if reviewer else None, path)
        media = "application/pdf"
    else:
        render_docx(report, reviewer.full_name if reviewer else None, path)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    audit.record(f"report.exported_{kind}", user=user, entity_type="report", entity_id=report.id, request=request)
    return FileResponse(path, media_type=media, filename=filename)


@router.get("/api/reports/{report_id}/pdf")
def report_pdf(report_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles_flexible(*ALL_ROLES))):
    return _export(_get_report(db, report_id), db, user, request, "pdf")


@router.get("/api/reports/{report_id}/docx")
def report_docx(report_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles_flexible(*ALL_ROLES))):
    return _export(_get_report(db, report_id), db, user, request, "docx")

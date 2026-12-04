import logging

from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.db.models import AnalysisJob
from backend.app.db.session import SessionLocal

logger = logging.getLogger("maacs.queue")


def backend_name():
    return "celery" if get_settings().task_backend.lower() == "celery" else "thread"


def dispatch(job_id):
    if backend_name() == "celery":
        from backend.app.workers.tasks import analyze_scan

        analyze_scan.apply_async(args=[job_id], queue="analysis")
    else:
        from backend.app.workers.thread_runner import submit

        submit(job_id)


def resume_pending_jobs():
    if backend_name() != "thread":
        return 0
    with SessionLocal() as db:
        jobs = db.execute(select(AnalysisJob).where(AnalysisJob.status.in_(["queued", "running", "retrying"]))).scalars().all()
        ids = []
        for job in jobs:
            job.status = "queued"
            job.stage = "requeued"
            ids.append(job.id)
        db.commit()
    for job_id in ids:
        dispatch(job_id)
    if ids:
        logger.info("Re-queued %d unfinished jobs", len(ids))
    return len(ids)

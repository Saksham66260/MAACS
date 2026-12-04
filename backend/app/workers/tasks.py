from backend.app.services.analysis import RETRY, run_job
from backend.app.workers.celery_app import celery_app


@celery_app.task(name="maacs.analyze_scan", bind=True, max_retries=5)
def analyze_scan(self, job_id):
    outcome = run_job(job_id)
    if outcome == RETRY:
        raise self.retry(countdown=min(60, 5 * (self.request.retries + 1)))
    return {"job_id": job_id, "outcome": outcome}

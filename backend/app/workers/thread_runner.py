import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from backend.app.core.config import get_settings

logger = logging.getLogger("maacs.worker")

_executor = None
_lock = threading.Lock()


def executor():
    global _executor
    if _executor is None:
        with _lock:
            if _executor is None:
                _executor = ThreadPoolExecutor(max_workers=max(1, get_settings().worker_threads), thread_name_prefix="maacs-worker")
    return _executor


def _run(job_id):
    from backend.app.services.analysis import RETRY, run_job

    delay = 2.0
    while True:
        try:
            outcome = run_job(job_id)
        except Exception:
            logger.exception("Unhandled worker error for job %s", job_id)
            return
        if outcome != RETRY:
            return
        time.sleep(delay)
        delay = min(delay * 2, 30.0)


def submit(job_id):
    executor().submit(_run, job_id)


def shutdown():
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api import auth, patients, reports, scans, studies, system, users
from backend.app.core.config import get_settings
from backend.app.core.logging import configure_logging
from backend.app.db.init_db import init_database
from backend.app.services.queue import backend_name, resume_pending_jobs

configure_logging()
logger = logging.getLogger("maacs")


def _warmup():
    try:
        from ai_engine.registry import ModelRegistry

        loaded = ModelRegistry.get().warmup()
        logger.info("Models ready: %s", ", ".join(loaded) or "none")
    except Exception:
        logger.exception("Model warm-up failed")


@asynccontextmanager
async def lifespan(app):
    settings = get_settings()
    init_database()
    if settings.preload_models and backend_name() == "thread":
        threading.Thread(target=_warmup, daemon=True).start()
    resume_pending_jobs()
    logger.info("MAACS API started (task backend: %s)", backend_name())
    yield
    if backend_name() == "thread":
        from backend.app.workers.thread_runner import shutdown

        shutdown()


def create_app():
    settings = get_settings()
    app = FastAPI(title="MAACS API", version="2.0.0", description="Maternal Assistive AI Care System", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    for module in (auth, users, patients, studies, scans, reports, system):
        app.include_router(module.router)

    dist = settings.frontend_dist
    if dist.exists() and (dist / "index.html").exists():
        assets = dist / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(dist.resolve())):
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app


app = create_app()

import logging

from backend.app.db.models import AuditEvent
from backend.app.db.session import SessionLocal

logger = logging.getLogger("maacs.audit")


def client_ip(request):
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def record(action, user=None, entity_type=None, entity_id=None, details=None, request=None, db=None):
    event = AuditEvent(
        action=action,
        user_id=getattr(user, "id", None),
        user_email=getattr(user, "email", None),
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        ip_address=client_ip(request),
        details=details or {},
    )
    if db is not None:
        db.add(event)
        return event
    try:
        with SessionLocal() as session:
            session.add(event)
            session.commit()
    except Exception:
        logger.exception("Failed to write audit event %s", action)
    return event

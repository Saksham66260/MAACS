import logging

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.security import hash_password
from backend.app.db import models
from backend.app.db.session import Base, engine

logger = logging.getLogger("maacs.db")

LOCK_ID = 7262026


def _seed(connection):
    settings = get_settings()
    with Session(bind=connection) as db:
        if db.execute(select(models.User.id).limit(1)).first():
            return
        db.add(
            models.User(
                email=settings.admin_email.lower(),
                full_name=settings.admin_name,
                role="admin",
                hashed_password=hash_password(settings.admin_password),
                is_active=True,
            )
        )
        try:
            db.commit()
            logger.info("Created initial administrator %s", settings.admin_email)
        except IntegrityError:
            db.rollback()


def init_database():
    postgres = engine.dialect.name == "postgresql"
    with engine.connect() as connection:
        if postgres:
            connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
            connection.commit()
        try:
            Base.metadata.create_all(bind=connection)
            connection.commit()
            _seed(connection)
        finally:
            if postgres:
                connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
                connection.commit()

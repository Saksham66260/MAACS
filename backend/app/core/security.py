import threading
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from backend.app.core.config import get_settings

ALGORITHM = "HS256"


def hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password, hashed):
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(subject, role, extra=None):
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_minutes)).timestamp()),
        "iss": settings.app_name,
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_token(token):
    settings = get_settings()
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM], issuer=settings.app_name)


def password_problems(password):
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if not any(c.isupper() for c in password):
        problems.append("an uppercase letter")
    if not any(c.islower() for c in password):
        problems.append("a lowercase letter")
    if not any(c.isdigit() for c in password):
        problems.append("a digit")
    return problems


class LoginThrottle:
    def __init__(self):
        self._failures = {}
        self._lock = threading.Lock()

    def _key(self, email, ip):
        return f"{email.lower()}|{ip}"

    def locked_for(self, email, ip):
        settings = get_settings()
        with self._lock:
            entry = self._failures.get(self._key(email, ip))
            if not entry:
                return 0
            count, first, locked_until = entry
            remaining = locked_until - time.time()
            if remaining > 0:
                return int(remaining)
            if time.time() - first > settings.login_lock_minutes * 60:
                self._failures.pop(self._key(email, ip), None)
            return 0

    def failure(self, email, ip):
        settings = get_settings()
        now = time.time()
        with self._lock:
            key = self._key(email, ip)
            count, first, locked_until = self._failures.get(key, (0, now, 0))
            count += 1
            if count >= settings.login_max_failures:
                locked_until = now + settings.login_lock_minutes * 60
                count = 0
                first = now
            self._failures[key] = (count, first, locked_until)

    def success(self, email, ip):
        with self._lock:
            self._failures.pop(self._key(email, ip), None)


login_throttle = LoginThrottle()

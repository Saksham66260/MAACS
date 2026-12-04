from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api.deps import current_user
from backend.app.core.config import get_settings
from backend.app.core.security import (
    create_access_token,
    hash_password,
    login_throttle,
    password_problems,
    verify_password,
)
from backend.app.db.models import User, utcnow
from backend.app.db.session import get_db
from backend.app.schemas.common import LoginRequest, PasswordChange, TokenResponse, UserCreate, UserOut
from backend.app.services import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _token_response(user):
    settings = get_settings()
    return TokenResponse(
        access_token=create_access_token(user.id, user.role, {"email": user.email}),
        expires_in=settings.access_token_minutes * 60,
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = audit.client_ip(request) or "unknown"
    wait = login_throttle.locked_for(payload.email, ip)
    if wait:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=f"Too many failed attempts. Try again in {wait // 60 + 1} minute(s).")
    user = db.execute(select(User).where(func.lower(User.email) == payload.email.lower())).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.hashed_password):
        login_throttle.failure(payload.email, ip)
        audit.record("auth.login_failed", details={"email": payload.email}, request=request)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")
    login_throttle.success(payload.email, ip)
    user.last_login_at = utcnow()
    audit.record("auth.login", user=user, entity_type="user", entity_id=user.id, request=request, db=db)
    db.commit()
    return _token_response(user)


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(payload: UserCreate, request: Request, db: Session = Depends(get_db)):
    if not get_settings().allow_registration:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Self-registration is disabled. Ask an administrator to create your account.")
    problems = password_problems(payload.password)
    if problems:
        raise HTTPException(status_code=422, detail="Password must contain " + ", ".join(problems))
    exists = db.execute(select(User.id).where(func.lower(User.email) == payload.email.lower())).first()
    if exists:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(email=payload.email.lower(), full_name=payload.full_name, role="sonographer", hashed_password=hash_password(payload.password))
    db.add(user)
    db.flush()
    audit.record("auth.register", user=user, entity_type="user", entity_id=user.id, request=request, db=db)
    db.commit()
    return _token_response(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.post("/change-password", status_code=204)
def change_password(payload: PasswordChange, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    problems = password_problems(payload.new_password)
    if problems:
        raise HTTPException(status_code=422, detail="Password must contain " + ", ".join(problems))
    user.hashed_password = hash_password(payload.new_password)
    audit.record("auth.password_changed", user=user, entity_type="user", entity_id=user.id, request=request, db=db)
    db.commit()


@router.get("/config")
def auth_config():
    return {"allow_registration": get_settings().allow_registration}

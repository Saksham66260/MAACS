from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api.deps import require_roles
from backend.app.core.security import hash_password, password_problems
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.schemas.common import UserCreate, UserOut, UserUpdate
from backend.app.services import audit

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("/", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_roles("admin"))):
    return db.execute(select(User).order_by(User.created_at)).scalars().all()


@router.post("/", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_roles("admin"))):
    problems = password_problems(payload.password)
    if problems:
        raise HTTPException(status_code=422, detail="Password must contain " + ", ".join(problems))
    if db.execute(select(User.id).where(func.lower(User.email) == payload.email.lower())).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(email=payload.email.lower(), full_name=payload.full_name, role=payload.role, hashed_password=hash_password(payload.password))
    db.add(user)
    db.flush()
    audit.record("user.created", user=admin, entity_type="user", entity_id=user.id, details={"email": user.email, "role": user.role}, request=request, db=db)
    db.commit()
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdate, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_roles("admin"))):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    changes = payload.model_dump(exclude_unset=True)
    if user.id == admin.id and (changes.get("is_active") is False or changes.get("role", "admin") != "admin"):
        raise HTTPException(status_code=400, detail="You cannot deactivate or demote your own account")
    if "password" in changes and changes["password"]:
        problems = password_problems(changes["password"])
        if problems:
            raise HTTPException(status_code=422, detail="Password must contain " + ", ".join(problems))
        user.hashed_password = hash_password(changes.pop("password"))
    changes.pop("password", None)
    for key, value in changes.items():
        setattr(user, key, value)
    audit.record("user.updated", user=admin, entity_type="user", entity_id=user.id, details={k: v for k, v in changes.items()}, request=request, db=db)
    db.commit()
    return user

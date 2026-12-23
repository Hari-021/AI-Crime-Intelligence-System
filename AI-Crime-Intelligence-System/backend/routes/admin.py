"""Admin user management, audit logs and notifications."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import AuditLog, Notification, User
from backend.schemas import UserOut
from backend.security import get_current_user, hash_password, require_roles
from backend.services.complaint_service import audit

router = APIRouter(tags=["Administration"])


class OfficerCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    password: str = Field(min_length=8, max_length=128)


class ActiveUpdate(BaseModel):
    is_active: bool


class RoleUpdate(BaseModel):
    role: str = Field(pattern=r"^(citizen|officer|admin)$")


@router.get("/api/admin/users", response_model=list[UserOut], summary="List all users")
def list_users(
    role: str | None = Query(default=None, pattern=r"^(citizen|officer|admin)$"),
    search: str | None = Query(default=None, max_length=100),
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    query = select(User).order_by(User.created_at.desc())
    if role:
        query = query.where(User.role == role)
    if search:
        like = f"%{search.strip()}%"
        query = query.where(User.full_name.like(like) | User.email.like(like))
    return db.scalars(query).all()


@router.get("/api/admin/officers", response_model=list[UserOut], summary="List active police officers for assignment")
def list_officers(user: User = Depends(require_roles("admin", "officer")), db: Session = Depends(get_db)):
    return db.scalars(select(User).where(User.role == "officer", User.is_active.is_(True))).all()


@router.post("/api/admin/officers", response_model=UserOut, status_code=201, summary="Create a police officer account")
def create_officer(payload: OfficerCreate, admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    officer = User(
        full_name=payload.full_name.strip(),
        email=payload.email.lower(),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role="officer",
    )
    db.add(officer)
    db.flush()
    audit(db, admin.id, f"Created officer account {officer.id}")
    db.commit()
    return officer


@router.patch("/api/admin/users/{user_id}/active", response_model=UserOut, summary="Enable or disable a user")
def set_active(
    user_id: int,
    payload: ActiveUpdate,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="You cannot disable your own account")
    target.is_active = payload.is_active
    audit(db, admin.id, f"Set user {user_id} active={payload.is_active}")
    db.commit()
    return target


@router.patch("/api/admin/users/{user_id}/role", response_model=UserOut, summary="Change a user's role")
def set_role(
    user_id: int,
    payload: RoleUpdate,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=400, detail="You cannot remove your own admin role")
    previous = target.role
    target.role = payload.role
    audit(db, admin.id, f"Changed user {user_id} role {previous} -> {payload.role}")
    db.commit()
    return target


@router.get("/api/admin/audit-logs", summary="Recent audit log entries")
def audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(limit)).all()
    return [
        {"id": r.id, "user_id": r.user_id, "action": r.action, "timestamp": r.timestamp.isoformat()}
        for r in rows
    ]


@router.get("/api/notifications", summary="Current user's notifications")
def notifications(
    unread_only: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc())
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    rows = db.scalars(query.limit(50)).all()
    unread = db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.is_read.is_(False))
    )
    return {
        "unread_count": unread or 0,
        "items": [
            {"id": n.id, "message": n.message, "is_read": n.is_read, "created_at": n.created_at.isoformat()}
            for n in rows
        ],
    }


@router.patch("/api/notifications/{notification_id}/read", summary="Mark a notification as read")
def mark_read(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    note = db.get(Notification, notification_id)
    if note is None or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    note.is_read = True
    db.commit()
    return {"id": note.id, "is_read": True}

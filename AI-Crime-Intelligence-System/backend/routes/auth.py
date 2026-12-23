"""Authentication endpoints."""
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import User
from backend.schemas import LoginIn, PasswordChange, ProfileUpdate, RegisterIn, TokenOut, UserOut
from backend.security import create_access_token, get_current_user, hash_password, verify_password
from backend.services.complaint_service import audit

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

_request_log: dict[str, deque] = defaultdict(deque)


def enforce_rate_limit(request: Request) -> None:
    """Sliding-window limiter: CIS_RATE_LIMIT_PER_MINUTE requests per client IP."""
    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = _request_log[key]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= settings.rate_limit_per_minute:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many requests, slow down")
    window.append(now)


@router.post("/register", response_model=TokenOut, status_code=201, summary="Register a citizen account")
def register(payload: RegisterIn, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request)
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(
        full_name=payload.full_name.strip(),
        email=payload.email.lower(),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role="citizen",
    )
    db.add(user)
    db.flush()
    audit(db, user.id, "Registered citizen account")
    db.commit()
    return TokenOut(access_token=create_access_token(user), role=user.role)


@router.post("/login", response_model=TokenOut, summary="Log in and receive a JWT")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request)
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account is disabled")
    audit(db, user.id, "Logged in")
    db.commit()
    return TokenOut(access_token=create_access_token(user), role=user.role)


@router.post("/logout", summary="Log out (records the event; the client discards its token)")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit(db, user.id, "Logged out")
    db.commit()
    return {"detail": "Logged out"}


@router.get("/profile", response_model=UserOut, summary="Get the current user's profile")
def profile(user: User = Depends(get_current_user)):
    return user


@router.patch("/profile", response_model=UserOut, summary="Update your name or phone number")
def update_profile(payload: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        user.phone = payload.phone.strip() or None
    audit(db, user.id, "Updated profile")
    db.commit()
    return user


@router.post("/change-password", summary="Change your password")
def change_password(payload: PasswordChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="New password must be different")
    user.password_hash = hash_password(payload.new_password)
    audit(db, user.id, "Changed password")
    db.commit()
    return {"detail": "Password updated"}

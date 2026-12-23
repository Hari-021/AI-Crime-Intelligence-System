"""Dashboard statistics. Every number is computed from the database."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Complaint, User
from backend.security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

OPEN_STATUSES = ("Submitted", "AI Analysis", "Pending Review", "Assigned")
INVESTIGATING = ("Under Investigation",)
RESOLVED = ("Resolved", "Closed")


def _scoped(query, user: User):
    """Officers only see their assigned complaints; citizens only their own."""
    if user.role == "citizen":
        return query.where(Complaint.user_id == user.id)
    if user.role == "officer":
        return query.where(Complaint.assigned_officer_id == user.id)
    return query


def _area(address: str | None) -> str:
    if not address:
        return "Unspecified"
    return address.split(",")[0].strip().title() or "Unspecified"


@router.get("/statistics", summary="Headline counts for the dashboard cards")
def statistics(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base = _scoped(select(Complaint), user).subquery()

    def count(*conditions) -> int:
        query = select(func.count()).select_from(base)
        if conditions:
            query = query.where(*[base.c.status.in_(c) if isinstance(c, tuple) else c for c in conditions])
        return db.scalar(query) or 0

    total = count()
    result = {
        "total_complaints": total,
        "pending_complaints": count(OPEN_STATUSES),
        "critical_complaints": db.scalar(
            select(func.count()).select_from(base).where(base.c.priority == "Critical")
        ) or 0,
        "under_investigation": count(INVESTIGATING),
        "resolved_complaints": count(RESOLVED),
        "registered_users": db.scalar(select(func.count(User.id))) or 0 if user.role == "admin" else None,
    }
    return result


@router.get("/trends", summary="Monthly complaint counts for the last 12 months")
def trends(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    start = (now.replace(day=1) - timedelta(days=365)).replace(day=1)
    rows = db.scalars(_scoped(select(Complaint), user).where(Complaint.created_at >= start)).all()
    buckets: dict[str, int] = defaultdict(int)
    for complaint in rows:
        buckets[complaint.created_at.strftime("%Y-%m")] += 1
    months = []
    cursor = start
    for _ in range(13):
        key = cursor.strftime("%Y-%m")
        months.append({"month": key, "count": buckets.get(key, 0)})
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    return {"months": months[-12:]}


@router.get("/categories", summary="Category and priority distribution")
def categories(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(_scoped(select(Complaint), user)).all()
    by_category = Counter(c.category for c in rows)
    by_priority = Counter(c.priority for c in rows)
    by_status = Counter(c.status for c in rows)
    return {
        "by_category": [{"category": k, "count": v} for k, v in by_category.most_common()],
        "by_priority": [{"priority": p, "count": by_priority.get(p, 0)} for p in ("Critical", "High", "Medium", "Low")],
        "by_status": [{"status": k, "count": v} for k, v in by_status.most_common()],
        "resolution": {
            "resolved": sum(by_status.get(s, 0) for s in RESOLVED),
            "open": sum(by_status.get(s, 0) for s in OPEN_STATUSES + INVESTIGATING),
        },
    }


@router.get("/map", summary="Map data: exact markers for officers/admins, aggregated areas for others")
def crime_map(
    priority: str | None = Query(default=None),
    category: str | None = Query(default=None),
    days: int | None = Query(default=None, ge=1, le=3650),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _scoped(select(Complaint), user).where(Complaint.latitude.is_not(None))
    if priority:
        query = query.where(Complaint.priority == priority)
    if category:
        query = query.where(Complaint.category == category)
    if days:
        query = query.where(Complaint.created_at >= datetime.now(timezone.utc) - timedelta(days=days))
    rows = db.scalars(query).all()

    if user.role in ("officer", "admin"):
        return {
            "privacy": "exact",
            "markers": [
                {
                    "id": c.id,
                    "complaint_id": c.complaint_id,
                    "latitude": c.latitude,
                    "longitude": c.longitude,
                    "priority": c.priority,
                    "category": c.category,
                    "status": c.status,
                    "area": _area(c.address),
                }
                for c in rows
            ],
        }

    # Citizens and other users receive only aggregated, anonymised area counts.
    areas: dict[str, dict] = {}
    for c in rows:
        key = _area(c.address)
        entry = areas.setdefault(key, {"area": key, "count": 0, "lat_sum": 0.0, "lon_sum": 0.0})
        entry["count"] += 1
        entry["lat_sum"] += c.latitude
        entry["lon_sum"] += c.longitude
    aggregated = [
        {
            "area": e["area"],
            "count": e["count"],
            "latitude": round(e["lat_sum"] / e["count"], 3),
            "longitude": round(e["lon_sum"] / e["count"], 3),
        }
        for e in areas.values()
    ]
    return {"privacy": "aggregated", "areas": sorted(aggregated, key=lambda a: -a["count"])}

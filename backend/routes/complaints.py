"""Complaint endpoints with role-based access and ownership checks."""
import json
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.database import get_db
from backend.models import AIAnalysis, AuditLog, Complaint, Evidence, User
from backend.schemas import (
    AssignIn, ComplaintCreate, ComplaintDetailOut, ComplaintOut, EvidenceOut, HistoryOut, PriorityUpdate, StatusUpdate,
)
from backend.security import get_current_user, require_roles
from backend.services.complaint_service import audit, create_complaint, notify, transition_status
from backend.services.image_processing import save_upload, validate_upload

router = APIRouter(prefix="/api/complaints", tags=["Complaints"])


class ComplaintUpdate(BaseModel):
    description: str | None = Field(default=None, min_length=10, max_length=5000)
    address: str | None = Field(default=None, max_length=300)
    incident_datetime: datetime | None = None


def load_complaint(db: Session, complaint_id: int) -> Complaint:
    complaint = db.scalar(
        select(Complaint)
        .where(Complaint.id == complaint_id)
        .options(
            selectinload(Complaint.analyses),
            selectinload(Complaint.history),
            selectinload(Complaint.evidence),
        )
    )
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")
    return complaint


def check_access(user: User, complaint: Complaint) -> None:
    """Citizens see their own complaints, officers see complaints assigned to them, admins see all."""
    if user.role == "admin":
        return
    if user.role == "citizen" and complaint.user_id == user.id:
        return
    if user.role == "officer" and complaint.assigned_officer_id == user.id:
        return
    # Hide existence from users who are not allowed to see the record.
    raise HTTPException(status_code=404, detail="Complaint not found")


def _decode_list(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
        return value if isinstance(value, list) else []
    except ValueError:
        return []


def to_detail(complaint: Complaint) -> dict:
    """Serialise a complaint with its analyses, history and evidence, decoding JSON-stored lists."""
    base = ComplaintOut.model_validate(complaint).model_dump()
    base["analyses"] = [
        {
            "summary": a.summary,
            "category": a.category,
            "priority": a.priority,
            "priority_reason": a.priority_reason,
            "keywords": _decode_list(a.keywords),
            "recommended_department": a.recommended_department,
            "missing_information": _decode_list(a.missing_information),
            "engine": a.engine,
            "created_at": a.created_at,
        }
        for a in complaint.analyses
    ]
    base["history"] = [HistoryOut.model_validate(h).model_dump() for h in complaint.history]
    base["evidence"] = [EvidenceOut.model_validate(e).model_dump() for e in complaint.evidence]
    return ComplaintDetailOut.model_validate(base).model_dump()


@router.post("", response_model=ComplaintDetailOut, status_code=201, summary="Submit a new complaint")
def submit_complaint(
    payload: ComplaintCreate,
    user: User = Depends(require_roles("citizen")),
    db: Session = Depends(get_db),
):
    complaint = create_complaint(db, user, payload)
    return to_detail(load_complaint(db, complaint.id))


@router.get("", response_model=list[ComplaintOut], summary="List complaints visible to the current user")
def list_complaints(
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Complaint).order_by(Complaint.created_at.desc())
    if user.role == "citizen":
        query = query.where(Complaint.user_id == user.id)
    elif user.role == "officer":
        query = query.where(Complaint.assigned_officer_id == user.id)
    if status:
        query = query.where(Complaint.status == status)
    if priority:
        query = query.where(Complaint.priority == priority)
    if category:
        query = query.where(Complaint.category == category)
    if search:
        like = f"%{search.strip()}%"
        query = query.where(Complaint.complaint_id.like(like) | Complaint.description.like(like))
    return db.scalars(query.offset(offset).limit(limit)).all()


@router.get("/{complaint_id}", response_model=ComplaintDetailOut, summary="Get complaint details with history and analysis")
def get_complaint(complaint_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    complaint = load_complaint(db, complaint_id)
    check_access(user, complaint)
    return to_detail(complaint)


@router.put("/{complaint_id}", response_model=ComplaintDetailOut, summary="Update complaint details (owner, while still pending)")
def update_complaint(
    complaint_id: int,
    payload: ComplaintUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = load_complaint(db, complaint_id)
    check_access(user, complaint)
    if user.role != "citizen" or complaint.user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the citizen who filed this complaint can edit its details")
    if complaint.status not in ("Submitted", "AI Analysis", "Pending Review"):
        raise HTTPException(status_code=409, detail="Details can no longer be changed after assignment")
    if payload.description is not None:
        complaint.description = payload.description.strip()
    if payload.address is not None:
        complaint.address = payload.address.strip() or None
    if payload.incident_datetime is not None:
        complaint.incident_datetime = payload.incident_datetime
    audit(db, user.id, f"Edited complaint {complaint.complaint_id}")
    db.commit()
    return to_detail(load_complaint(db, complaint_id))


@router.patch("/{complaint_id}/status", response_model=ComplaintDetailOut, summary="Move complaint through the workflow")
def update_status(
    complaint_id: int,
    payload: StatusUpdate,
    user: User = Depends(require_roles("officer", "admin")),
    db: Session = Depends(get_db),
):
    complaint = load_complaint(db, complaint_id)
    check_access(user, complaint)
    if payload.status == "Assigned":
        raise HTTPException(status_code=400, detail="Use the assign endpoint to assign a complaint to an officer")
    transition_status(db, complaint, user, payload.status, payload.remarks)
    return to_detail(load_complaint(db, complaint_id))


@router.patch("/{complaint_id}/assign", response_model=ComplaintDetailOut, summary="Assign complaint to an officer (admin)")
def assign_complaint(
    complaint_id: int,
    payload: AssignIn,
    user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    complaint = load_complaint(db, complaint_id)
    officer = db.get(User, payload.officer_id)
    if officer is None or officer.role != "officer" or not officer.is_active:
        raise HTTPException(status_code=400, detail="Target user is not an active police officer")
    previous = complaint.assigned_officer_id
    complaint.assigned_officer_id = officer.id
    audit(db, user.id, f"Assigned {complaint.complaint_id} to officer {officer.id} (was {previous})")
    notify(db, officer.id, f"Complaint {complaint.complaint_id} has been assigned to you.")
    if complaint.status in ("Pending Review", "Submitted", "AI Analysis"):
        transition_status(db, complaint, user, "Assigned", f"Assigned to {officer.full_name}")
    else:
        db.commit()
    return to_detail(load_complaint(db, complaint_id))


@router.patch("/{complaint_id}/priority", response_model=ComplaintDetailOut, summary="Officer confirms or modifies priority")
def update_priority(
    complaint_id: int,
    payload: PriorityUpdate,
    user: User = Depends(require_roles("officer", "admin")),
    db: Session = Depends(get_db),
):
    complaint = load_complaint(db, complaint_id)
    check_access(user, complaint)
    previous = complaint.priority
    complaint.priority = payload.priority
    audit(db, user.id, f"Priority {complaint.complaint_id}: {previous} -> {payload.priority}")
    db.add(
        AIAnalysis(
            complaint_id=complaint.id,
            summary=None,
            category=complaint.category,
            priority=payload.priority,
            priority_reason=f"Reviewed by {user.full_name}: {payload.reason}",
            keywords="[]",
            recommended_department=None,
            missing_information="[]",
            engine="human_review",
        )
    )
    db.commit()
    return to_detail(load_complaint(db, complaint_id))


@router.post("/{complaint_id}/evidence", response_model=EvidenceOut, status_code=201, summary="Upload an evidence image")
async def upload_evidence(
    complaint_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    complaint = load_complaint(db, complaint_id)
    check_access(user, complaint)
    if user.role != "citizen" or complaint.user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the filing citizen can add evidence")
    data, content_type = await validate_upload(file)
    path = save_upload(data, content_type, complaint.complaint_id)
    evidence = Evidence(complaint_id=complaint.id, file_path=str(path), file_type="image", extracted_text=None)
    db.add(evidence)
    audit(db, user.id, f"Uploaded evidence to {complaint.complaint_id}")
    db.commit()
    db.refresh(evidence)
    return evidence

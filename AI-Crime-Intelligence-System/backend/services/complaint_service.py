"""Complaint business logic: IDs, creation, workflow transitions, audit trail and notifications."""
import json
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import AIAnalysis, AuditLog, Complaint, Evidence, Notification, StatusHistory, User
from backend.services.analysis_pipeline import run_analysis
from backend.services.location_service import geocode_address

# Allowed forward transitions in the workflow (section 9).
WORKFLOW = {
    "Submitted": {"AI Analysis", "Pending Review"},
    "AI Analysis": {"Pending Review"},
    "Pending Review": {"Assigned", "Closed"},
    "Assigned": {"Under Investigation", "Pending Review", "Closed"},
    "Under Investigation": {"Resolved", "Assigned"},
    "Resolved": {"Closed", "Under Investigation"},
    "Closed": set(),
}


def next_complaint_id(db: Session, year: int | None = None) -> str:
    year = year or datetime.now(timezone.utc).year
    prefix = f"CIS-{year}-"
    count = db.scalar(select(func.count(Complaint.id)).where(Complaint.complaint_id.like(f"{prefix}%")))
    return f"{prefix}{(count or 0) + 1:04d}"


def audit(db: Session, user_id: int | None, action: str) -> None:
    db.add(AuditLog(user_id=user_id, action=action[:200]))


def notify(db: Session, user_id: int, message: str) -> None:
    db.add(Notification(user_id=user_id, message=message[:500]))


def create_complaint(db: Session, citizen: User, payload) -> Complaint:
    latitude, longitude = payload.latitude, payload.longitude
    if latitude is None and longitude is None and payload.address:
        coords = geocode_address(payload.address)
        if coords:
            latitude, longitude = coords

    analysis = run_analysis(
        description=payload.description,
        address=payload.address,
        incident_datetime=payload.incident_datetime,
        extra_info=payload.extra_info,
    )

    complaint = Complaint(
        complaint_id=next_complaint_id(db),
        user_id=citizen.id,
        contact_name=payload.contact_name or citizen.full_name,
        contact_phone=payload.contact_phone or citizen.phone,
        description=payload.description,
        category=analysis["category"],
        priority=analysis["priority"],
        address=payload.address,
        latitude=latitude,
        longitude=longitude,
        incident_datetime=payload.incident_datetime,
        status="Pending Review",
    )
    db.add(complaint)
    db.flush()

    db.add(Evidence(complaint_id=complaint.id, file_type=payload.source, extracted_text=payload.description))
    db.add(
        AIAnalysis(
            complaint_id=complaint.id,
            summary=analysis["incident_summary"],
            category=analysis["category"],
            priority=analysis["priority"],
            priority_reason=analysis["priority_reason"],
            keywords=json.dumps(analysis["extracted_keywords"]),
            recommended_department=analysis["recommended_department"],
            missing_information=json.dumps(analysis["missing_information"]),
            engine=analysis["engine"],
        )
    )
    db.add(StatusHistory(complaint_id=complaint.id, previous_status=None, new_status="Submitted",
                         updated_by=citizen.id, remarks="Complaint submitted"))
    db.add(StatusHistory(complaint_id=complaint.id, previous_status="Submitted", new_status="Pending Review",
                         updated_by=None, remarks="AI analysis completed; awaiting officer review"))

    audit(db, citizen.id, f"Submitted complaint {complaint.complaint_id}")
    notify(db, citizen.id, f"Your complaint {complaint.complaint_id} has been received.")
    db.commit()
    db.refresh(complaint)
    return complaint


def transition_status(db: Session, complaint: Complaint, actor: User, new_status: str, remarks: str | None) -> None:
    if new_status == complaint.status:
        raise HTTPException(status_code=400, detail=f"Complaint is already '{new_status}'")
    if new_status not in WORKFLOW.get(complaint.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot move from '{complaint.status}' to '{new_status}'",
        )
    previous = complaint.status
    complaint.status = new_status
    db.add(StatusHistory(complaint_id=complaint.id, previous_status=previous, new_status=new_status,
                         updated_by=actor.id, remarks=remarks))
    audit(db, actor.id, f"Status {complaint.complaint_id}: {previous} -> {new_status}")
    notify(db, complaint.user_id, f"Complaint {complaint.complaint_id} is now '{new_status}'.")
    db.commit()

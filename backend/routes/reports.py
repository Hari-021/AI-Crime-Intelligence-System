"""Report endpoints: per-complaint PDF and CSV export."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.database import get_db
from backend.models import Complaint, User
from backend.routes.complaints import check_access
from backend.security import get_current_user, require_roles
from backend.services.complaint_service import audit
from backend.services.pdf_generator import build_complaint_pdf

router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.get("/{complaint_id}/pdf", summary="Download a PDF report for one complaint")
def complaint_pdf(complaint_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    complaint = db.scalar(
        select(Complaint).where(Complaint.id == complaint_id)
        .options(selectinload(Complaint.analyses), selectinload(Complaint.history))
    )
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")
    check_access(user, complaint)
    pdf = build_complaint_pdf(complaint)
    audit(db, user.id, f"Downloaded PDF report {complaint.complaint_id}")
    db.commit()
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{complaint.complaint_id}.pdf"'},
    )


@router.get("/export", summary="Export complaints as CSV (officers see assigned cases, admins see all)")
def export_csv(
    status: str | None = Query(default=None),
    user: User = Depends(require_roles("officer", "admin")),
    db: Session = Depends(get_db),
):
    query = select(Complaint).order_by(Complaint.created_at)
    if user.role == "officer":
        query = query.where(Complaint.assigned_officer_id == user.id)
    if status:
        query = query.where(Complaint.status == status)
    rows = db.scalars(query).all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["complaint_id", "category", "priority", "status", "address", "created_at"])
    for c in rows:
        writer.writerow([c.complaint_id, c.category, c.priority, c.status, c.address or "", c.created_at.isoformat()])
    audit(db, user.id, f"Exported {len(rows)} complaints to CSV")
    db.commit()
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="complaints_export.csv"'},
    )

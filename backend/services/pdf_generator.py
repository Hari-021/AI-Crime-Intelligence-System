"""Generates a PDF report for one complaint."""
import io
import json
from datetime import datetime, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.models import Complaint

PRIORITY_COLOURS = {
    "Critical": colors.HexColor("#EF4444"),
    "High": colors.HexColor("#F97316"),
    "Medium": colors.HexColor("#EAB308"),
    "Low": colors.HexColor("#22C55E"),
}
DISCLAIMER = (
    "Academic prototype output. AI-generated analysis is advisory and subject to human review. "
    "This report does not determine guilt. For emergencies, contact official emergency services directly."
)


def _para(text, style):
    from xml.sax.saxutils import escape
    return Paragraph(escape(str(text or "Not provided")), style)


def build_complaint_pdf(complaint: Complaint) -> bytes:
    styles = getSampleStyleSheet()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"Complaint {complaint.complaint_id}")
    story = [
        Paragraph("AI Crime Intelligence System - Complaint Report", styles["Title"]),
        Paragraph(f"<b>Complaint ID:</b> {complaint.complaint_id}", styles["Normal"]),
        Paragraph(f"Generated: {datetime.now(timezone.utc):%d %b %Y %H:%M} UTC", styles["Normal"]),
        Spacer(1, 8),
    ]

    priority_color = PRIORITY_COLOURS.get(complaint.priority, colors.grey)
    details = [
        ["Category", _para(complaint.category, styles["Normal"])],
        ["Priority", _para(complaint.priority, styles["Normal"])],
        ["Status", _para(complaint.status, styles["Normal"])],
        ["Incident date/time", _para(complaint.incident_datetime, styles["Normal"])],
        ["Location", _para(complaint.address, styles["Normal"])],
        ["Coordinates", _para(
            f"{complaint.latitude}, {complaint.longitude}" if complaint.latitude is not None else None,
            styles["Normal"])],
        ["Filed by", _para(complaint.contact_name, styles["Normal"])],
        ["Contact number", _para(complaint.contact_phone, styles["Normal"])],
    ]
    table = Table(details, colWidths=[45 * mm, 120 * mm])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
        ("TEXTCOLOR", (1, 1), (1, 1), priority_color),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [table, Spacer(1, 10), Paragraph("<b>Description</b>", styles["Heading3"]),
              _para(complaint.description, styles["Normal"]), Spacer(1, 8)]

    if complaint.analyses:
        latest = complaint.analyses[-1]
        keywords = json.loads(latest.keywords or "[]")
        missing = json.loads(latest.missing_information or "[]")
        story += [
            Paragraph("<b>AI Analysis</b> (engine: %s)" % latest.engine, styles["Heading3"]),
            Paragraph(f"<b>Summary:</b> {_escape(latest.summary)}", styles["Normal"]),
            Paragraph(f"<b>Priority reason:</b> {_escape(latest.priority_reason)}", styles["Normal"]),
            Paragraph(f"<b>Recommended department:</b> {_escape(latest.recommended_department)}", styles["Normal"]),
            Paragraph(f"<b>Keywords:</b> {_escape(', '.join(keywords) or 'None')}", styles["Normal"]),
            Paragraph("<b>Missing information:</b> " + _escape(", ".join(missing) or "None identified"),
                      styles["Normal"]),
            Spacer(1, 8),
        ]

    if complaint.history:
        rows = [["Date", "From", "To", "Remarks"]]
        for h in complaint.history:
            rows.append([
                h.updated_at.strftime("%d %b %Y %H:%M"),
                h.previous_status or "-",
                h.new_status,
                _escape(h.remarks or ""),
            ])
        history_table = Table(rows, colWidths=[35 * mm, 35 * mm, 35 * mm, 60 * mm])
        history_table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
        ]))
        story += [Paragraph("<b>Status history</b>", styles["Heading3"]), history_table, Spacer(1, 10)]

    story.append(Paragraph(DISCLAIMER, styles["Italic"]))
    doc.build(story)
    return buffer.getvalue()


def _escape(value) -> str:
    from xml.sax.saxutils import escape
    return escape(str(value or "None"))

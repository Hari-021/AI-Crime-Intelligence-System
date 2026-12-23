"""Single entry point for complaint analysis: Gemini when available, rule-based otherwise."""
import logging

from backend.services.ai_analysis import analyse_complaint
from backend.services.gemini_service import GeminiError, analyse_with_gemini

logger = logging.getLogger(__name__)


def run_analysis(
    description: str,
    address: str | None = None,
    incident_datetime=None,
    extra_info: str | None = None,
) -> dict:
    """Return the structured analysis (section 6 format) plus engine metadata."""
    combined = " ".join(part for part in [description, extra_info or ""] if part)

    try:
        ai = analyse_with_gemini(combined)
        missing = ai.get("missing_information") or []
        if incident_datetime is None and "Date and time of the incident" not in missing:
            missing.append("Date and time of the incident")
        if not address and "Exact location of the incident" not in missing:
            missing.append("Exact location of the incident")
        return {
            "category": ai["category"],
            "priority": ai["priority"],
            "urgency": ai.get("urgency") or "Non-urgent",
            "location": address,
            "incident_summary": ai.get("incident_summary") or description[:300],
            "extracted_keywords": ai.get("extracted_keywords") or [],
            "recommended_department": ai.get("recommended_department") or "Duty Officer / Station Desk",
            "priority_reason": ai.get("priority_reason") or "Assessed by AI; officer review required.",
            "missing_information": missing,
            "status": "Pending Review",
            "human_review_required": True,
            "engine": "gemini",
            "fallback_active": False,
        }
    except GeminiError as exc:
        logger.info("Gemini unavailable, using rule-based fallback: %s", exc)

    result = analyse_complaint(description, address, incident_datetime, extra_info)
    return {
        "category": result.category,
        "priority": result.priority,
        "urgency": result.urgency,
        "location": result.location,
        "incident_summary": result.incident_summary,
        "extracted_keywords": result.extracted_keywords,
        "recommended_department": result.recommended_department,
        "priority_reason": result.priority_reason,
        "missing_information": result.missing_information,
        "status": result.status,
        "human_review_required": result.human_review_required,
        "engine": result.engine,
        "fallback_active": result.fallback_active,
    }

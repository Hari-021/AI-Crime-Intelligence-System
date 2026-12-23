"""Optional Gemini-based analysis.

- Runs only when CIS_GEMINI_API_KEY is set.
- Personal identifiers (phone numbers, emails, long ID-like numbers) are redacted
  before anything is sent to the external API.
- The response must be valid JSON matching the expected fields. Anything else
  raises GeminiError, and the caller falls back to the offline engine.
"""
import json
import re

import httpx

from backend.config import settings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
ALLOWED_CATEGORIES = {
    "Theft", "Cybercrime", "Financial Fraud", "Harassment", "Assault", "Missing Person",
    "Domestic Violence", "Vehicle Theft", "Robbery", "Traffic Incident", "Property Damage", "Other",
}
ALLOWED_PRIORITIES = {"Critical", "High", "Medium", "Low"}

PROMPT = """You are assisting a police complaint triage team in India.
Return ONLY a JSON object with these keys:
category (one of: {categories}),
priority (one of: Critical, High, Medium, Low),
urgency (Emergency, Urgent, Non-urgent or Non-emergency),
incident_summary (max 2 sentences, based only on the text),
extracted_keywords (list of strings),
recommended_department (string),
priority_reason (string explaining the priority from the circumstances),
missing_information (list of strings naming details that are absent).
Rules: do not invent facts, do not determine guilt, do not use the category alone to set priority,
and use null or an empty list when information is unavailable.

Complaint text:
{text}
"""


class GeminiError(Exception):
    pass


PHONE_RE = re.compile(r"(?:\+?\d[\d\s-]{8,}\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
ID_RE = re.compile(r"\b\d{9,}\b")


def redact(text: str) -> str:
    """Remove contact details before external processing."""
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = PHONE_RE.sub("[PHONE]", text)
    text = ID_RE.sub("[NUMBER]", text)
    return text


def _validate(data: dict) -> dict:
    if data.get("category") not in ALLOWED_CATEGORIES:
        raise GeminiError("category outside allowed list")
    if data.get("priority") not in ALLOWED_PRIORITIES:
        raise GeminiError("priority outside allowed list")
    for key in ("extracted_keywords", "missing_information"):
        if not isinstance(data.get(key, []), list):
            raise GeminiError(f"{key} must be a list")
    return data


def analyse_with_gemini(text: str) -> dict:
    """Call Gemini and return validated fields. Raises GeminiError on any problem."""
    if not settings.gemini_api_key:
        raise GeminiError("Gemini API key not configured")

    prompt = PROMPT.format(categories=", ".join(sorted(ALLOWED_CATEGORIES)), text=redact(text))
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    try:
        response = httpx.post(
            GEMINI_URL.format(model=settings.gemini_model),
            params={"key": settings.gemini_api_key},
            json=body,
            timeout=15.0,
        )
        response.raise_for_status()
        raw = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        data = json.loads(raw)
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise GeminiError(f"Gemini request failed: {exc}") from exc

    if not isinstance(data, dict):
        raise GeminiError("Gemini returned non-object JSON")
    return _validate(data)

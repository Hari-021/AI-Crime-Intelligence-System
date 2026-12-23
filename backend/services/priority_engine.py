"""Explainable, rule-based priority classification.

Priority depends on circumstances in the text (immediate danger, ongoing violence,
time sensitivity, severity of harm), not only on the crime category. Each decision
returns a human-readable reason. Results are advisory and subject to officer review.
"""
import re

CRITICAL_SIGNALS = {
    "immediate danger to life": [
        "going to kill", "will kill", "trying to kill", "life threat", "threatening to kill",
        "dying", "bleeding heavily", "unconscious", "not breathing", "can't breathe", "cannot breathe",
    ],
    "ongoing violent incident": [
        "right now", "currently attacking", "being attacked", "still attacking", "happening now",
        "they are inside", "armed men", "gunshot", "gunfire", "shots fired", "knife attack",
        "attacking me", "holding a knife", "holding a gun",
    ],
    "active emergency": ["emergency", "help please", "send help", "fire", "trapped"],
}

HIGH_SIGNALS = {
    "serious physical harm": [
        "stabbed", "fractured", "broken bone", "severely injured", "hospitalised", "hospitalized",
        "beaten badly", "hit me with", "burns", "head injury",
    ],
    "serious threats": ["threatened to", "threatening", "will harm", "will hurt", "death threat", "acid"],
    "urgent missing person": ["missing since", "went missing", "not come back", "last seen", "child is missing", "minor is missing"],
}

MEDIUM_CATEGORIES = {"Theft", "Vehicle Theft", "Financial Fraud", "Property Damage", "Cybercrime"}
HIGH_CATEGORIES = {"Assault", "Domestic Violence", "Harassment", "Robbery", "Missing Person"}

TIME_SENSITIVE = ["today", "tonight", "just now", "minutes ago", "an hour ago", "this morning", "this evening"]
EVIDENCE_PRESENT = ["cctv", "video", "photo", "witness", "recording", "screenshot", "receipt", "medical report"]
NO_DANGER = ["parked", "no one was hurt", "nobody was hurt", "no injuries", "not hurt", "no danger", "lost my"]


def _find(text: str, phrases: list[str]) -> list[str]:
    return [p for p in phrases if re.search(r"\b" + re.escape(p) + r"\b", text)]


def determine_priority(text: str, category: str) -> tuple[str, str, str]:
    """Return (priority, urgency, reason). Priority is Critical | High | Medium | Low."""
    normalised = re.sub(r"\s+", " ", text.lower())

    critical_hits = {label: _find(normalised, phrases) for label, phrases in CRITICAL_SIGNALS.items()}
    critical_hits = {k: v for k, v in critical_hits.items() if v}
    if critical_hits:
        labels = ", ".join(critical_hits)
        return "Critical", "Emergency", f"Indicates {labels}. Requires immediate response."

    high_hits = {label: _find(normalised, phrases) for label, phrases in HIGH_SIGNALS.items()}
    high_hits = {k: v for k, v in high_hits.items() if v}
    if high_hits:
        labels = ", ".join(high_hits)
        return "High", "Urgent", f"Indicates {labels}. Prompt police attention needed."

    time_sensitive = _find(normalised, TIME_SENSITIVE)
    no_danger = _find(normalised, NO_DANGER)
    has_evidence = _find(normalised, EVIDENCE_PRESENT)

    if category in MEDIUM_CATEGORIES:
        parts = [f"{category} reported"]
        if no_danger:
            parts.append("no immediate danger described")
        if time_sensitive:
            parts.append("recent event, time-sensitive evidence may matter")
        if has_evidence:
            parts.append("supporting evidence mentioned")
        return "Medium", "Non-emergency", ". ".join(parts) + "."

    if category in HIGH_CATEGORIES and not no_danger:
        return "High", "Urgent", f"{category} reported without confirmed safety. Prompt review advised."

    reason_parts = ["General complaint with no immediate danger indicated"]
    if has_evidence:
        reason_parts.append("supporting evidence mentioned")
    return "Low", "Non-urgent", ". ".join(reason_parts) + "."

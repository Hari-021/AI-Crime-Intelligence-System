"""Complaint analysis.

Offline (rule-based) pipeline used when no Gemini key is configured or the
Gemini call fails. Every output includes `engine` and `fallback_active` so the
UI can show when fallback processing is in use. No output is final: all
results are flagged `human_review_required`.
"""
import re
from dataclasses import dataclass, field

from backend.services.priority_engine import determine_priority

# keyword -> category. Order matters: first match with the highest score wins.
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Vehicle Theft": ["motorcycle", "scooter", "bike stolen", "car stolen", "vehicle stolen", "bike theft", "car theft", "two-wheeler", "bike was stolen", "vehicle theft", "stolen bike", "stolen car", "stolen vehicle"],
    "Cybercrime": ["hacked", "phishing", "otp", "online fraud", "cyber", "fake website", "social media account", "malware", "ransomware", "hacker", "email account", "online scam"],
    "Financial Fraud": ["fraud", "cheated", "scam", "upi", "bank account", "loan app", "investment scheme", "money transferred", "fake job", "withdrawn from my account", "debited"],
    "Harassment": ["harass", "stalking", "stalked", "threatening messages", "eve teasing", "eve-teasing", "blackmail", "obscene messages", "following me"],
    "Assault": ["assault", "attacked", "beaten", "hit me", "stabbed", "injured", "punched", "kicked", "knife"],
    "Missing Person": ["missing", "not returned home", "has disappeared", "went missing", "last seen", "untraceable"],
    "Domestic Violence": ["husband", "wife", "in-laws", "domestic", "dowry", "spouse", "household violence", "beats my"],
    "Robbery": ["robbed", "robbery", "snatched", "snatching", "chain snatch", "mugged", "mugging", "gunpoint", "at knifepoint", "looted"],
    "Traffic Incident": ["accident", "hit-and-run", "hit and run", "collision", "rash driving", "drunk driving", "crashed", "road accident"],
    "Property Damage": ["vandalised", "vandalized", "damaged", "broken windows", "graffiti", "arson", "property damage", "smashed", "destroyed"],
    "Theft": ["theft", "stole", "stolen", "pickpocket", "burglary", "burgled", "broke into", "house break-in", "wallet", "phone was taken", "shoplifting", "lost my bag"],
}

DEPARTMENT_BY_CATEGORY: dict[str, str] = {
    "Theft": "General Crime Unit",
    "Cybercrime": "Cyber Crime Cell",
    "Financial Fraud": "Economic Offences Wing",
    "Harassment": "Women and Child Safety Cell",
    "Assault": "Crime Investigation Department",
    "Missing Person": "Missing Persons Bureau",
    "Domestic Violence": "Women and Child Safety Cell",
    "Vehicle Theft": "Property Crime Unit",
    "Robbery": "Crime Investigation Department",
    "Traffic Incident": "Traffic Police",
    "Property Damage": "Property Crime Unit",
    "Other": "Duty Officer / Station Desk",
}

KEYWORD_VOCAB = sorted({kw for kws in CATEGORY_KEYWORDS.values() for kw in kws} | {"parking", "weapon", "evidence", "witness", "cctv"})

SUMMARY_MAX_SENTENCES = 2


@dataclass
class AnalysisResult:
    category: str
    priority: str
    urgency: str
    location: str | None
    incident_summary: str
    extracted_keywords: list[str]
    recommended_department: str
    priority_reason: str
    missing_information: list[str]
    status: str = "Pending Review"
    human_review_required: bool = True
    engine: str = "rule_based"
    fallback_active: bool = True
    matched_signals: list[str] = field(default_factory=list)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _contains(text: str, phrase: str) -> bool:
    """Whole-word match so that 'stole' does not match inside 'stolen'."""
    return re.search(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", text) is not None


def classify_category(text: str) -> tuple[str, list[str]]:
    """Return (category, matched keywords). Falls back to 'Other' when nothing matches.

    Each matched phrase scores its word count, so specific phrases such as
    'stolen motorcycle' outweigh generic single words such as 'stolen'.
    """
    normalised = _normalise(text)
    best_category, best_hits, best_score = "Other", [], 0
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = [kw for kw in keywords if _contains(normalised, kw)]
        score = sum(len(kw.split()) for kw in hits)
        if score > best_score:
            best_category, best_hits, best_score = category, hits, score
    return best_category, best_hits


def extract_keywords(text: str, limit: int = 8) -> list[str]:
    normalised = _normalise(text)
    found = [kw for kw in KEYWORD_VOCAB if _contains(normalised, kw)]
    return found[:limit]


def summarise(text: str) -> str:
    """Extractive summary: the first sentences of the description, trimmed to a fixed length."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    if not sentences:
        return "No description provided."
    summary = " ".join(sentences[:SUMMARY_MAX_SENTENCES])
    return summary if len(summary) <= 300 else summary[:297].rstrip() + "..."


def missing_information(text: str, category: str, has_address: bool, has_datetime: bool) -> list[str]:
    """List details an officer would need that the complaint does not contain. Never invents facts."""
    normalised = _normalise(text)
    missing: list[str] = []
    if not has_datetime:
        missing.append("Date and time of the incident")
    if not has_address:
        missing.append("Exact location of the incident")
    if category in ("Theft", "Vehicle Theft", "Robbery") and not re.search(r"\b(value|worth|rs\.?|₹|\d{4,})\b", normalised):
        missing.append("Estimated value of the stolen property")
    if category == "Vehicle Theft" and not re.search(r"[a-z]{2}\s?\d{1,2}\s?[a-z]{0,3}\s?\d{3,4}", normalised):
        missing.append("Vehicle registration number")
    if category in ("Cybercrime", "Financial Fraud") and not re.search(r"\b(transaction|upi|account|reference|utr)\b", normalised):
        missing.append("Transaction or account reference details")
    if category == "Missing Person" and "age" not in normalised:
        missing.append("Age and physical description of the missing person")
    if not re.search(r"\b(witness|cctv|evidence|photo|video|receipt)\b", normalised):
        missing.append("Any supporting evidence or witnesses")
    return missing


def analyse_complaint(
    description: str,
    address: str | None = None,
    incident_datetime=None,
    extra_info: str | None = None,
) -> AnalysisResult:
    """Run the full offline pipeline on one complaint."""
    combined = " ".join(part for part in [description, extra_info or ""] if part)
    category, hits = classify_category(combined)
    priority, urgency, reason = determine_priority(combined, category)
    missing = missing_information(
        combined, category, has_address=bool(address), has_datetime=incident_datetime is not None
    )
    return AnalysisResult(
        category=category,
        priority=priority,
        urgency=urgency,
        location=address,
        incident_summary=summarise(description),
        extracted_keywords=extract_keywords(combined),
        recommended_department=DEPARTMENT_BY_CATEGORY[category],
        priority_reason=reason,
        missing_information=missing,
        matched_signals=hits,
    )

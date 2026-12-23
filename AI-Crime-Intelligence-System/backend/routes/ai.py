"""AI service endpoints. All outputs are advisory and require officer review."""
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool

from backend.config import settings
from backend.models import User
from backend.schemas import AnalyzeIn, AnalyzeOut
from backend.security import get_current_user
from backend.services.ai_analysis import classify_category, extract_keywords
from backend.services.analysis_pipeline import run_analysis
from backend.services.image_processing import extract_text_from_image, transcribe_audio, validate_upload
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/ai", tags=["AI Services"])


class ClassifyIn(BaseModel):
    text: str = Field(min_length=3, max_length=5000)


class ClassifyOut(BaseModel):
    category: str
    matched_keywords: list[str]
    keywords: list[str]
    engine: str = "keyword_nlp"
    fallback_active: bool = True


@router.post("/analyze", response_model=AnalyzeOut, summary="Full analysis of a complaint (Gemini or rule-based fallback)")
def analyze(payload: AnalyzeIn, user: User = Depends(get_current_user)):
    return run_analysis(
        description=payload.description,
        address=payload.address,
        incident_datetime=payload.incident_datetime,
        extra_info=payload.extra_info,
    )


@router.post("/classify", response_model=ClassifyOut, summary="Keyword-based category classification")
def classify(payload: ClassifyIn, user: User = Depends(get_current_user)):
    category, hits = classify_category(payload.text)
    return ClassifyOut(
        category=category,
        matched_keywords=hits,
        keywords=extract_keywords(payload.text),
    )


@router.post("/extract-image", summary="Extract visible text from an evidence image using EasyOCR")
async def extract_image(file: UploadFile = File(...), user: User = Depends(get_current_user)):
    data, mime = await validate_upload(file, kind="image")
    suffix = ".jpg" if mime == "image/jpeg" else ".png"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        text = await run_in_threadpool(extract_text_from_image, tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return {"extracted_text": text, "needs_citizen_verification": True}


@router.post("/transcribe", summary="Transcribe a voice complaint with Whisper (en, te, hi)")
async def transcribe(
    file: UploadFile = File(...),
    language: str | None = Form(default=None, pattern=r"^(en|te|hi)$"),
    user: User = Depends(get_current_user),
):
    data, mime = await validate_upload(file, kind="audio")
    with tempfile.NamedTemporaryFile(suffix=".audio", delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        text = await run_in_threadpool(transcribe_audio, tmp_path, language)
    finally:
        tmp_path.unlink(missing_ok=True)
    return {"transcript": text, "language": language or "auto", "needs_citizen_verification": True}

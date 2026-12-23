"""Evidence upload handling and optional OCR / speech-to-text.

- Uploads are checked by magic bytes and size, not only the declared MIME type.
- Files are stored under random names in a private directory, never served statically.
- EasyOCR, OpenCV and Whisper are optional. When they are not installed the
  endpoints return a clear message instead of failing.
"""
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from backend.config import settings

MAGIC = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}
AUDIO_MAGIC = {
    b"RIFF": "audio/wav",
    b"ID3": "audio/mpeg",
    b"\xff\xfb": "audio/mpeg",
    b"OggS": "audio/ogg",
    b"\x1a\x45\xdf\xa3": "audio/webm",
}


def _sniff(data: bytes, table: dict[bytes, str]) -> str | None:
    for signature, mime in table.items():
        if data.startswith(signature):
            return mime
    return None


async def validate_upload(file: UploadFile, kind: str = "image") -> tuple[bytes, str]:
    """Read the upload, enforce size and verify the file signature. Returns (bytes, detected MIME)."""
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB limit")
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    if kind == "image":
        detected = _sniff(data, MAGIC)
        allowed = settings.allowed_image_types
        message = "Only JPG, JPEG and PNG images are allowed"
    else:
        detected = _sniff(data, AUDIO_MAGIC)
        allowed = settings.allowed_audio_types
        message = "Unsupported audio format"

    if detected is None or detected not in allowed:
        raise HTTPException(status_code=415, detail=message)
    return data, detected


def save_upload(data: bytes, mime: str, complaint_ref: str) -> Path:
    """Store the file privately under a random name."""
    extension = {"image/jpeg": ".jpg", "image/png": ".png"}.get(mime, ".bin")
    folder = settings.upload_dir / complaint_ref
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}{extension}"
    path.write_bytes(data)
    return path


def extract_text_from_image(path: Path) -> str:
    """Run EasyOCR with OpenCV preprocessing if installed; otherwise raise a clear error."""
    try:
        import cv2  # type: ignore
        import easyocr  # type: ignore
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail="OCR is not installed. Install easyocr and opencv-python-headless to enable image text extraction.",
        ) from exc

    image = cv2.imread(str(path))
    if image is None:
        raise HTTPException(status_code=422, detail="Image could not be decoded")
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    reader = easyocr.Reader(["en"], gpu=False, verbose=False)
    return " ".join(text for _, text, conf in reader.readtext(gray) if conf >= 0.3)


def transcribe_audio(path: Path, language: str | None = None) -> str:
    """Run Whisper if installed. Supports English, Telugu and Hindi via language hints."""
    try:
        import whisper  # type: ignore
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail="Speech-to-text is not installed. Install openai-whisper to enable transcription.",
        ) from exc

    lang_code = {"en": "en", "te": "te", "hi": "hi"}.get(language or "", None)
    model = whisper.load_model("base")
    result = model.transcribe(str(path), language=lang_code)
    return result.get("text", "").strip()

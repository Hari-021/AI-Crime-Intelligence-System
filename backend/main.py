"""FastAPI application entry point.

Run with:  python -m uvicorn backend.main:app --reload
Docs:      http://127.0.0.1:8000/docs
"""
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from backend import models  # noqa: F401  (register ORM models before create_all)
from backend.config import BASE_DIR, settings
from backend.database import Base, SessionLocal, engine
from backend.routes import admin, ai, auth, complaints, dashboard, reports
from backend.services.seed_data import seed_if_empty

FRONTEND_DIR = BASE_DIR / "frontend"

# Register types explicitly: some Windows systems map .woff2 or .svg incorrectly.
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/javascript", ".js")

DESCRIPTION = """
AI-assisted police complaint management for an **academic prototype**.

* AI output is advisory and always requires human review.
* The system never determines guilt or rejects complaints automatically.
* **For emergencies, contact official emergency services directly.**
* All data in this demo is fictional.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_if_empty(db)
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=DESCRIPTION,
    lifespan=lifespan,
)

for router in (auth.router, complaints.router, ai.router, dashboard.router, reports.router, admin.router):
    app.include_router(router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: https://*.tile.openstreetmap.org; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
        "font-src 'self' https://cdnjs.cloudflare.com; connect-src 'self'"
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "Validation failed", "errors": errors})


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError):
    return JSONResponse(status_code=500, content={"detail": "A database error occurred. Please try again."})


@app.get("/api/health", tags=["System"], summary="Health check and AI engine status")
def health():
    return {
        "status": "ok",
        "gemini_configured": bool(settings.gemini_api_key),
        "fallback_engine": "rule_based",
        "disclaimer": "Academic prototype. For emergencies contact official emergency services directly.",
    }


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")

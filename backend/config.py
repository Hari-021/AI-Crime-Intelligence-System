"""Application configuration. Values come from environment variables or a .env file."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "AI Crime Intelligence System"
    secret_key: str = "dev-only-change-me-please-use-a-long-random-string"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 120

    database_url: str = f"sqlite:///{BASE_DIR / 'backend' / 'cis.db'}"

    upload_dir: Path = BASE_DIR / "backend" / "uploads"
    max_upload_mb: int = 10
    allowed_image_types: tuple[str, ...] = ("image/jpeg", "image/png")
    allowed_audio_types: tuple[str, ...] = ("audio/wav", "audio/x-wav", "audio/mpeg", "audio/webm", "audio/ogg")

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-1.5-flash"

    rate_limit_per_minute: int = 60

    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_prefix="CIS_", extra="ignore")


settings = Settings()

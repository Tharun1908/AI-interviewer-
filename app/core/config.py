from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AI Interviewer"
    APP_ENV: str = "development"
    SECRET_KEY: str = "replace_with_a_random_secret"
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'ai_interviewer.db').as_posix()}"

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_TIMEOUT_SECONDS: int = 45

    BEYOND_PRESENCE_API_KEY: str = ""
    BEYOND_PRESENCE_MODE: str = "managed_agent"
    BEYOND_PRESENCE_API_BASE_URL: str = "https://api.bey.dev"
    BEYOND_PRESENCE_AVATAR_ID: str = ""
    BEYOND_PRESENCE_EXTERNAL_API_ID: str = ""

    MAX_UPLOAD_MB: int = 5
    UPLOAD_DIR: str = str(BASE_DIR / "uploads")
    RETENTION_HOURS: int = 24
    PROMPT_VERSION: str = "v1.0"
    CORS_ORIGINS: str = "http://127.0.0.1:8000,http://localhost:8000"

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        path = Path(self.UPLOAD_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()

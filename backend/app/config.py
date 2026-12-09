from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg://app:app@localhost:5432/app"
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRES_MINUTES: int = 1440
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    # AI provider switch. "mock" (default) never touches the network.
    AI_PROVIDER: Literal["mock", "claude", "google", "openai"] = "mock"
    AI_HISTORY_LIMIT: int = 20  # previous chat messages sent as context
    AI_MOCK_DELAY_SCALE: float = 1.0  # 0 = instant mock (tests)
    # Keys: optional here; when unset each SDK falls back to its own env var.
    ANTHROPIC_API_KEY: str | None = None
    ANTHROPIC_MODEL: str = "claude-opus-5-5"
    ANTHROPIC_EFFORT: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    ANTHROPIC_MAX_TOKENS: int = 64000
    ANTHROPIC_SERVER_FALLBACK: bool = True
    GEMINI_API_KEY: str | None = None
    # ponytail: verify current model id before going live
    GOOGLE_MODEL: str = "gemini-2.5-pro"
    OPENAI_API_KEY: str | None = None
    # Model fixed by the thesis hypothesis (H1); every run records the id the API reports.
    OPENAI_MODEL: str = "gpt-6.1-terra"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _psycopg_driver(cls, v):
        # Render/Heroku dan postgres:// o postgresql://; usamos psycopg 3.
        if isinstance(v, str):
            for prefix in ("postgres://", "postgresql://"):
                if v.startswith(prefix):
                    return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _split_origins(cls, v):
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v


settings = Settings()  # type: ignore[call-arg]

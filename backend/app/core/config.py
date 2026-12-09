"""Centralized application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "AgentHub"
    APP_VERSION: str = "1.0.0"
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    APP_DEBUG: bool = False
    APP_SECRET_KEY: str = Field(
        default="dev-only-ephemeral-key-change-in-production-min-32-chars",
        min_length=16,
    )
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # URLs & CORS
    FRONTEND_URL: str = "http://localhost:5173"
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Local Data Directory & SQLite Database
    DATA_DIR: str = str(ROOT_DIR / "data")
    DATABASE_URL: str | None = None
    SQLITE_BUSY_TIMEOUT_MS: int = Field(default=10000, ge=1000, le=60000)

    # In-Process Cache & Asyncio Task Queue
    CACHE_MAX_ITEMS: int = Field(default=2048, ge=64, le=100_000)
    CACHE_DEFAULT_TTL_SECONDS: int = Field(default=300, ge=1, le=86400)
    QUEUE_WORKERS: int = Field(default=4, ge=1, le=32)
    QUEUE_MAX_SIZE: int = Field(default=256, ge=8, le=10_000)

    # Security & JWT
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=5, le=1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    RATE_LIMIT_REQUESTS: int = Field(default=100, ge=1)
    RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1)
    MAX_REQUEST_BODY_BYTES: int = Field(default=10_485_760, ge=1024, le=104_857_600)

    # Cloud AI Providers (keys never hardcoded)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = ""
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    GEMINI_TIMEOUT_SECONDS: float = Field(default=30.0, gt=1.0, le=300.0)
    GEMINI_MAX_RETRIES: int = Field(default=2, ge=0, le=5)

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = ""
    GROQ_TIMEOUT_SECONDS: float = Field(default=30.0, gt=1.0, le=300.0)
    GROQ_MAX_RETRIES: int = Field(default=2, ge=0, le=5)

    # Tool Ecosystem & External Integrations
    TOOL_WORKSPACE_DIR: str = ""
    TOOL_MAX_FILE_SIZE_BYTES: int = Field(default=5_000_000, ge=1024, le=50_000_000)
    TOOL_DEFAULT_TIMEOUT_SECONDS: float = Field(default=15.0, gt=0.5, le=120.0)
    TOOL_BROWSER_ALLOWED_DOMAINS: str = (
        "example.com,docs.python.org,fastapi.tiangolo.com,developer.mozilla.org,"
        "en.wikipedia.org,api.github.com,github.com"
    )
    GITHUB_TOKEN: str = ""
    BRAVE_SEARCH_API_KEY: str = ""
    SERPER_API_KEY: str = ""
    MCP_SERVERS_JSON: str = ""

    @field_validator("GEMINI_MODEL", "GROQ_MODEL", mode="before")
    @classmethod
    def strip_model_names(cls, value: str | None) -> str:
        """Strip accidental whitespace around configured model identifiers."""
        return (value or "").strip()

    @field_validator("APP_SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        """Ensure secret key is not an unreplaced placeholder."""
        if "replace-with" in value.lower():
            raise ValueError("APP_SECRET_KEY must not use the example placeholder value.")
        return value

    @model_validator(mode="after")
    def validate_production_constraints(self) -> "Settings":
        """Enforce stricter configuration rules in production."""
        if self.APP_ENV == "production":
            if self.APP_SECRET_KEY.startswith("dev-only-"):
                raise ValueError("Production requires an explicit, secure APP_SECRET_KEY.")
            if len(self.APP_SECRET_KEY) < 32:
                raise ValueError("Production requires APP_SECRET_KEY of at least 32 characters.")
            if self.APP_DEBUG:
                raise ValueError("APP_DEBUG must be false in production.")
            if not self.resolved_database_url:
                raise ValueError("DATABASE_URL must be configured in production.")
            if "*" in self.cors_origins_list:
                raise ValueError("Production requires explicit CORS_ORIGINS; wildcard '*' is not allowed.")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        if self.FRONTEND_URL and self.FRONTEND_URL not in origins:
            origins.append(self.FRONTEND_URL)
        return origins

    @property
    def resolved_data_dir(self) -> Path:
        """Return and ensure the local data directory exists."""
        path = Path(self.DATA_DIR).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def sqlite_db_path(self) -> Path:
        """Return the default SQLite database file path inside DATA_DIR."""
        return self.resolved_data_dir / "agenthub.db"

    @property
    def resolved_database_url(self) -> str:
        """Return explicit DATABASE_URL or default to persistent local SQLite."""
        if self.DATABASE_URL:
            url = self.DATABASE_URL.strip()
            if url.startswith("sqlite:///") and not url.startswith("sqlite+aiosqlite:///"):
                return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
            return url
        return f"sqlite+aiosqlite:///{self.sqlite_db_path.as_posix()}"

    @property
    def is_production(self) -> bool:
        """True when running in production environment."""
        return self.APP_ENV == "production"


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

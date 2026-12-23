from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime configuration. Every value can be overridden by environment variables or the root .env file."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Product identity (white-label defaults; each workspace can override its own branding)
    product_name: str = "Growth Intelligence"
    environment: str = "development"

    # Network
    api_base_url: str = "http://localhost:8000"
    web_base_url: str = "http://localhost:3000"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"])

    # Storage
    database_url: str = "postgresql+asyncpg://growth:growth@127.0.0.1:5442/growth"
    redis_url: str = "redis://127.0.0.1:6392/0"
    data_dir: Path = BACKEND_DIR / "data"

    # Security
    secret_key: str = "dev-only-change-me-0f9b1f5f2b6a4a8c9d7e"
    access_token_ttl_minutes: int = 60 * 12
    cookie_name: str = "gi_session"
    cookie_secure: bool = False
    platform_admin_emails: list[str] = Field(default_factory=list)

    # LLM providers
    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    # Ordered fallback chains, "provider:model". Model names live in config only.
    llm_fast_chain: str = "gemini:gemini-3.5-flash-lite,gemini:gemini-3.1-flash-lite,groq:openai/gpt-oss-20b,groq:qwen/qwen3.8-27b,gemini:gemini-2.5-flash"
    llm_smart_chain: str = "gemini:gemini-flash-latest,groq:openai/gpt-oss-120b,gemini:gemini-2.5-flash,gemini:gemini-3.5-flash-lite,gemini:gemini-3.1-flash-lite"
    llm_grounded_chain: str = "gemini:gemini-3.5-flash-lite,gemini:gemini-flash-latest,gemini:gemini-2.5-flash,gemini:gemini-3.1-flash-lite"
    llm_timeout_seconds: float = 90.0
    llm_wait_budget_seconds: float = 150.0  # how long a call may wait for rate-limit cooldowns before giving up

    # Optional third-party integrations (absent = shown as "pending credentials")
    pagespeed_api_key: str | None = None
    google_places_api_key: str | None = None
    serpapi_api_key: str | None = None
    dataforseo_login: str | None = None
    dataforseo_password: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None

    # Crawler limits
    crawl_max_pages_quick: int = 8
    crawl_max_pages_standard: int = 25
    crawl_max_pages_deep: int = 60
    crawl_max_depth: int = 3
    crawl_max_bytes: int = 4 * 1024 * 1024
    crawl_connect_timeout: float = 8.0
    crawl_read_timeout: float = 15.0
    crawl_concurrency: int = 4
    crawl_max_redirects: int = 5
    crawl_user_agent: str = "GrowthIntelligenceBot/1.0 (+site audit; respectful crawler)"

    # Browser worker
    browser_enabled: bool = True
    browser_headless: bool = True
    browser_js_enabled: bool = True
    browser_max_pages: int = 6
    browser_nav_timeout_ms: int = 25000
    browser_recording_enabled: bool = True
    browser_recording_max_mb: int = 150
    browser_screencast_quality: int = 55

    # Worker
    worker_poll_seconds: float = 2.0
    worker_concurrency: int = 2

    # Testing hook: allow loopback targets ONLY in the automated test-suite
    allow_private_targets_for_tests: bool = False

    @property
    def recordings_dir(self) -> Path:
        return self.data_dir / "recordings"

    @property
    def screenshots_dir(self) -> Path:
        return self.data_dir / "screenshots"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.environment == "production":
        if s.secret_key.startswith("dev-only") or len(s.secret_key) < 32:
            raise RuntimeError("SECRET_KEY must be set to a random value of at least 32 characters in production")
        if not s.cookie_secure:
            raise RuntimeError("COOKIE_SECURE must be true in production (serve the app over HTTPS)")
    for d in (s.data_dir, s.recordings_dir, s.screenshots_dir, s.uploads_dir, s.reports_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s


settings = get_settings()

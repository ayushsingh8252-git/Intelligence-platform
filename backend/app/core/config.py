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
    # Ordered fallback chains, "provider:model". Model names live in config only. Within a tier the router moves the
    # chosen provider's models to the front (see llm_provider_affinity); the relative order per provider is kept.
    llm_fast_chain: str = "gemini:gemini-3.5-flash-lite,gemini:gemini-3.1-flash-lite,groq:openai/gpt-oss-20b,groq:qwen/qwen3.8-27b,gemini:gemini-2.5-flash"
    llm_smart_chain: str = "gemini:gemini-flash-latest,groq:openai/gpt-oss-120b,groq:qwen/qwen3.8-27b,gemini:gemini-2.5-flash,gemini:gemini-3.5-flash-lite,gemini:gemini-3.1-flash-lite"
    llm_grounded_chain: str = "gemini:gemini-3.5-flash-lite,gemini:gemini-flash-latest,gemini:gemini-2.5-flash,gemini:gemini-3.1-flash-lite"
    llm_timeout_seconds: float = 90.0
    llm_wait_budget_seconds: float = 150.0  # how long a call may wait for rate-limit cooldowns before giving up
    # Load balancing. "auto" = built-in map that splits audit agents ~50/50 between Groq and Gemini by expected call
    # volume; or explicit overrides "agent:provider,..." (merged over the built-in map); "off" = round-robin for all.
    llm_provider_affinity: str = "auto"
    # Agents whose calls merge the others' work: they go to the provider with the lowest recent rate-limit pressure.
    llm_merge_agents: str = "strategist,orchestrator"
    # Client-side pacing: requests per minute per provider, optionally per model ("provider:model=rpm").
    llm_rpm_limits: str = "groq=30,gemini=10,gemini:gemini-3.5-flash-lite=15,gemini:gemini-3.1-flash-lite=15"
    llm_pacing_burst: int = 3               # requests a model may take back-to-back before pacing kicks in
    llm_concurrency: str = "groq=2,gemini=3"  # in-flight requests per provider
    llm_queue_wait_seconds: float = 20.0    # how long a call queues for its primary provider before falling over
    llm_daily_quota_cooldown_seconds: float = 900.0  # minimum cooldown after a per-day quota 429
    llm_stats_window_seconds: float = 300.0  # window for router_stats() / merge-provider choice

    # Optional third-party integrations (absent = shown as "pending credentials")
    pagespeed_api_key: str | None = None
    google_places_api_key: str | None = None
    serpapi_api_key: str | None = None
    # SerpApi (Google results). Free plans have very few searches a month: every live call is cached and budgeted.
    serpapi_enabled: bool = True
    serpapi_default_country: str = "in"       # Google `gl`
    serpapi_default_language: str = "en"      # Google `hl`
    serpapi_default_location: str | None = None
    serpapi_timeout_s: float = 25.0
    serpapi_retries: int = 2                  # extra attempts after the first, on 429 / 5xx / timeouts
    serpapi_cache_ttl_s: int = 86400          # identical searches within this window are served from cache (free)
    serpapi_daily_budget: int = 40            # live searches per UTC day, across all workspaces
    serpapi_audit_cap_quick: int = 3          # live searches per audit, by depth
    serpapi_audit_cap_standard: int = 8
    serpapi_audit_cap_deep: int = 14
    serpapi_monthly_reserve: int = 20         # stop live calls when the account has this many searches left (or fewer)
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

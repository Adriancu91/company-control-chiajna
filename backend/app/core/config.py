"""Application settings loaded from environment variables (never hardcoded)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "change-me-development-only-secret-key-0000000000"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CCC_", extra="ignore")

    env: Literal["development", "testing", "staging", "production"] = "development"
    debug: bool = False

    database_url: str = "postgresql+psycopg://ccc:ccc@localhost:5432/ccc"

    jwt_secret: str = INSECURE_DEFAULT_SECRET
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    mfa_token_minutes: int = 5
    # the administrator's Claude app: signs in again after this many days without use
    connector_days: int = 90
    connector_token_minutes: int = 60

    cookie_secure: bool = True
    cookie_domain: str | None = None
    cors_origins: list[str] = Field(default_factory=list)

    login_max_failures: int = 5
    login_lock_minutes: int = 15
    login_rate_per_ip: int = 30  # attempts per window
    login_rate_window_seconds: int = 300

    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: str = "/var/lib/ccc/files"
    storage_s3_bucket: str | None = None
    storage_s3_endpoint: str | None = None
    storage_s3_region: str | None = None
    storage_s3_access_key: str | None = None
    storage_s3_secret_key: str | None = None
    upload_max_bytes: int = 25 * 1024 * 1024

    api_docs_enabled: bool = True
    timezone_display: str = "Europe/Bucharest"
    # Weight discrepancy at destination: alert when the difference exceeds EITHER limit
    # (decided with the company: 0.5% or 50 kg, whichever is reached first).
    weight_tolerance_pct: float = 0.5
    weight_tolerance_kg: float = 50.0
    price_expiry_warning_days: int = 14
    # Phase 4: gate and guard shifts (decided with the client: 90 days, 15 minutes)
    visitor_retention_days: int = 90
    shift_missed_after_minutes: int = 15
    shift_start_early_minutes: int = 30
    visit_purposes_without_authorization: list[str] = ["delivery"]
    # PDF documents: DejaVu fonts (all Romanian letters); the image installs fonts-dejavu-core
    pdf_font_dir: str = "/usr/share/fonts/truetype/dejavu"
    # contact sent to push services with every notification: mailto:… or https://host (no path)
    push_subject: str = "https://adriancu91.github.io"
    push_enabled: bool = True

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if self.env in ("staging", "production"):
            problems = []
            if self.jwt_secret == INSECURE_DEFAULT_SECRET or len(self.jwt_secret) < 32:
                problems.append("CCC_JWT_SECRET must be set to a random value (>= 32 chars)")
            if self.debug:
                problems.append("CCC_DEBUG must be false")
            if not self.cookie_secure:
                problems.append("CCC_COOKIE_SECURE must be true")
            if self.storage_backend == "s3" and not self.storage_s3_bucket:
                problems.append("CCC_STORAGE_S3_BUCKET is required for s3 storage")
            if problems:
                raise ValueError("Unsafe configuration: " + "; ".join(problems))
        if self.env == "production":
            self.api_docs_enabled = False
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

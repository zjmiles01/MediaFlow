from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "MediaFlow"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False

    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://mediaflow:mediaflow@localhost:5432/mediaflow"
    database_echo: bool = False
    database_pool_size: int = 5
    database_max_overflow: int = 10

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    storage_backend: Literal["local", "s3"] = "local"
    storage_root: Path = Path("var/media")
    local_scratch_root: Path = Path("var/scratch")
    local_scratch_max_bytes: int = 8 * 1024 * 1024 * 1024

    s3_endpoint_url: str | None = None
    s3_public_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket: str = "mediaflow"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_use_path_style: bool = True
    s3_presign_expiry_seconds: int = Field(default=900, gt=0)

    upload_direct_threshold_bytes: int = 64 * 1024 * 1024
    download_direct_threshold_bytes: int = 16 * 1024 * 1024
    upload_reservation_ttl_minutes: int = Field(default=60, gt=0)

    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    imagemagick_path: str = "magick"
    libreoffice_path: str = "soffice"
    pandoc_path: str = "pandoc"
    sevenzip_path: str = "7z"
    archive_max_entries: int = Field(default=5000, gt=0)
    archive_max_extracted_bytes: int = Field(default=2 * 1024 * 1024 * 1024, gt=0)
    max_upload_bytes: int = 512 * 1024 * 1024
    conversion_timeout_seconds: float = 600.0
    probe_timeout_seconds: float = 30.0
    quick_workspace_ttl_minutes: int = 60

    worker_poll_interval_seconds: float = Field(default=1.0, gt=0)
    worker_concurrency: int = Field(default=2, gt=0)
    worker_id_prefix: str = Field(default="mediaflow", min_length=1, max_length=40)
    job_heartbeat_interval_seconds: float = Field(default=2.0, gt=0)
    stale_job_timeout_seconds: float = Field(default=30.0, gt=0)
    job_max_attempts: int = Field(default=3, gt=0)
    job_retry_delay_seconds: float = Field(default=5.0, gt=0)
    progress_update_interval_seconds: float = Field(default=1.0, gt=0)
    worker_shutdown_grace_seconds: float = Field(default=15.0, gt=0)
    ffmpeg_cancel_grace_seconds: float = Field(default=3.0, gt=0)
    cleanup_interval_seconds: float = Field(default=300.0, ge=0)

    anonymous_session_ttl_hours: int = 24
    temporary_workspace_ttl_hours: int = 24
    max_files_per_workspace: int = 100
    max_files_per_upload: int = 20
    max_workspace_bytes: int = 2 * 1024 * 1024 * 1024
    max_persistent_workspaces_per_user: int = 20

    session_cookie_name: str = "mediaflow_session"
    session_cookie_secure: bool = False
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_cookie_domain: str | None = None

    account_session_ttl_hours: int = 168
    account_cookie_name: str = "mediaflow_account"
    account_cookie_secure: bool = False
    account_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    account_cookie_domain: str | None = None
    csrf_cookie_name: str = "mediaflow_csrf"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator(
        "session_cookie_domain",
        "account_cookie_domain",
        "s3_endpoint_url",
        "s3_public_endpoint_url",
        "s3_access_key_id",
        "s3_secret_access_key",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def _validate_storage_backend(self) -> "Settings":
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise ValueError("S3_BUCKET is required when STORAGE_BACKEND=s3")
        return self

    @model_validator(mode="after")
    def _validate_cookie_names(self) -> "Settings":
        names = {
            self.session_cookie_name,
            self.account_cookie_name,
            self.csrf_cookie_name,
        }
        if len(names) != 3:
            raise ValueError("session, account and CSRF cookie names must be different")
        return self

    @model_validator(mode="after")
    def _validate_cookie_security(self) -> "Settings":
        cookies = (
            ("SESSION", self.session_cookie_samesite, self.session_cookie_secure),
            ("ACCOUNT", self.account_cookie_samesite, self.account_cookie_secure),
        )
        for name, samesite, secure in cookies:
            # browsers drop SameSite=None cookies that are not also Secure
            if samesite == "none" and not secure:
                raise ValueError(f"{name}_COOKIE_SECURE must be true when SameSite is none")
            if self.environment == "production" and not secure:
                raise ValueError(f"{name}_COOKIE_SECURE must be true in production")
        if self.environment == "production" and self.debug:
            raise ValueError("DEBUG must be false in production")
        return self

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def direct_upload_enabled(self) -> bool:
        return self.storage_backend == "s3"


@lru_cache
def get_settings() -> Settings:
    return Settings()

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_cors_origins_accept_comma_separated_values() -> None:
    settings = Settings(cors_origins="http://a.test, http://b.test ,")

    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_cors_origins_accept_a_list() -> None:
    assert Settings(cors_origins=["http://a.test"]).cors_origins == ["http://a.test"]


def test_environment_is_restricted() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="staging")


def test_storage_root_is_a_path() -> None:
    assert Settings(storage_root="/srv/media").storage_root == Path("/srv/media")


@pytest.mark.parametrize(
    ("url", "expected"),
    [("sqlite+aiosqlite:///:memory:", True), ("postgresql+psycopg://u:p@db/mediaflow", False)],
)
def test_is_sqlite_detects_driver(url: str, expected: bool) -> None:
    assert Settings(database_url=url).is_sqlite is expected


def test_settings_read_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "MediaFlow Test")
    monkeypatch.setenv("CORS_ORIGINS", "http://from-env.test")

    settings = Settings()

    assert settings.app_name == "MediaFlow Test"
    assert settings.cors_origins == ["http://from-env.test"]


@pytest.mark.parametrize(
    "field",
    [
        "worker_poll_interval_seconds",
        "worker_concurrency",
        "job_heartbeat_interval_seconds",
        "stale_job_timeout_seconds",
        "job_max_attempts",
        "job_retry_delay_seconds",
        "progress_update_interval_seconds",
        "worker_shutdown_grace_seconds",
        "ffmpeg_cancel_grace_seconds",
    ],
)
def test_worker_settings_must_be_positive(field: str) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: 0})


@pytest.mark.parametrize("prefix", ["session", "account"])
def test_samesite_none_requires_a_secure_cookie(prefix: str) -> None:
    with pytest.raises(ValidationError):
        Settings(**{f"{prefix}_cookie_samesite": "none", f"{prefix}_cookie_secure": False})

    accepted = Settings(**{f"{prefix}_cookie_samesite": "none", f"{prefix}_cookie_secure": True})

    assert getattr(accepted, f"{prefix}_cookie_samesite") == "none"


@pytest.mark.parametrize("prefix", ["session", "account"])
def test_production_requires_secure_cookies(prefix: str) -> None:
    secure = {"session_cookie_secure": True, "account_cookie_secure": True, "debug": False}

    with pytest.raises(ValidationError):
        Settings(environment="production", **{**secure, f"{prefix}_cookie_secure": False})

    assert Settings(environment="production", **secure).environment == "production"


def test_production_rejects_debug() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            debug=True,
            session_cookie_secure=True,
            account_cookie_secure=True,
        )


def test_cleanup_interval_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        Settings(cleanup_interval_seconds=-1)

    assert Settings(cleanup_interval_seconds=0).cleanup_interval_seconds == 0

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import func, select

from app.api.deps import provide_storage
from app.converters import media as media_converter
from app.core.config import Settings, get_settings
from app.core.errors import ConversionFailedError
from app.models import ConversionJob, ConversionOutput, ConversionStatus, MediaFile, Workspace
from app.models.enums import WorkspaceType
from app.storage import get_storage
from tests.conftest import requires_ffmpeg
from tests.storage_helpers import RemoteLikeStorage

CONVERSIONS = "/api/v1/conversions"


def override_settings(app: FastAPI, **updates: object) -> Settings:
    updated = get_settings().model_copy(update=updates)
    app.dependency_overrides[get_settings] = lambda: updated
    app.state.worker_settings = updated
    return updated


async def post_conversion(
    client: AsyncClient, path: Path, target: str, filename: str | None = None
) -> Response:
    return await client.post(
        CONVERSIONS,
        files={"file": (filename or path.name, path.read_bytes(), "application/octet-stream")},
        data={"target_format": target},
    )


async def session_scalar(app: FastAPI, statement):
    async with app.state.session_factory() as session:
        return await session.scalar(statement)


@requires_ffmpeg
async def test_wav_to_mp3_conversion_completes(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    created = await post_conversion(client, sample_wav, "mp3")

    assert created.status_code == 202
    assert created.json()["status"] == ConversionStatus.PENDING
    assert created.json()["source"]["format"] == "wav"
    assert created.json()["source"]["media_type"] == "audio"
    assert created.json()["download_url"] is None

    job_id = created.json()["id"]
    status_response = await client.get(f"{CONVERSIONS}/{job_id}")
    body = status_response.json()

    assert status_response.status_code == 200
    assert body["status"] == ConversionStatus.COMPLETED
    assert body["output"]["filename"] == "tone_sample.mp3"
    assert body["output"]["format"] == "mp3"
    assert body["output"]["size_bytes"] > 0
    assert body["download_url"] == f"/api/v1/conversions/{job_id}/download"
    assert body["error_message"] is None
    assert body["started_at"] is not None and body["completed_at"] is not None


@requires_ffmpeg
async def test_download_returns_the_converted_file(client: AsyncClient, sample_wav: Path) -> None:
    created = await post_conversion(client, sample_wav, "mp3")
    job_id = created.json()["id"]

    response = await client.get(f"{CONVERSIONS}/{job_id}/download")

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert 'filename="tone_sample.mp3"' in response.headers["content-disposition"]
    assert response.content[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")


@requires_ffmpeg
async def test_download_never_exposes_the_storage_path(
    client: AsyncClient, sample_wav: Path
) -> None:
    created = await post_conversion(client, sample_wav, "mp3")
    job_id = created.json()["id"]

    body = (await client.get(f"{CONVERSIONS}/{job_id}")).json()
    headers = (await client.get(f"{CONVERSIONS}/{job_id}/download")).headers

    assert "outputs/" not in str(body)
    assert str(get_storage().root) not in str(body)
    assert str(get_storage().root) not in headers["content-disposition"]


@requires_ffmpeg
async def test_mp4_to_mp3_extracts_audio(client: AsyncClient, sample_mp4: Path) -> None:
    created = await post_conversion(client, sample_mp4, "mp3")
    body = (await client.get(f"{CONVERSIONS}/{created.json()['id']}")).json()

    assert body["status"] == ConversionStatus.COMPLETED
    assert body["output"]["media_type"] == "audio"


@requires_ffmpeg
async def test_conversion_creates_a_hidden_quick_workspace(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    body = (await post_conversion(client, sample_wav, "mp3")).json()

    workspace = await session_scalar(app, select(Workspace))
    file_count = await session_scalar(app, select(func.count()).select_from(MediaFile))

    assert workspace.workspace_type is WorkspaceType.QUICK
    assert workspace.owner_id is None
    assert workspace.anonymous_session_id is None
    assert workspace.expires_at is not None
    assert file_count == 2
    assert "workspace" not in body


@requires_ffmpeg
async def test_source_and_output_are_stored_outside_the_database(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    await post_conversion(client, sample_wav, "mp3")

    async with app.state.session_factory() as session:
        keys = (await session.scalars(select(MediaFile.storage_key))).all()

    storage = get_storage()
    assert len(keys) == 2
    assert all([await storage.exists(key) for key in keys])
    assert any(key.startswith("sources/") for key in keys)
    assert any(key.startswith("outputs/") for key in keys)


@requires_ffmpeg
async def test_unsupported_conversion_pair_is_rejected(
    client: AsyncClient, sample_wav: Path
) -> None:
    created = await post_conversion(client, sample_wav, "mp4")

    assert created.status_code == 422
    assert created.json()["error"]["code"] == "unsupported_conversion_pair"


async def test_unknown_output_format_is_rejected(client: AsyncClient, tmp_path: Path) -> None:
    source = tmp_path / "clip.wav"
    source.write_bytes(b"placeholder")

    created = await post_conversion(client, source, "exe")

    assert created.status_code == 422
    assert created.json()["error"]["code"] == "unsupported_output_format"


@requires_ffmpeg
async def test_non_media_upload_is_rejected(client: AsyncClient, tmp_path: Path) -> None:
    source = tmp_path / "notes.wav"
    source.write_text("just text pretending to be audio")

    created = await post_conversion(client, source, "mp3")

    assert created.status_code == 415
    assert created.json()["error"]["code"] == "unsupported_input_format"


async def test_empty_upload_is_rejected(client: AsyncClient, tmp_path: Path) -> None:
    source = tmp_path / "empty.wav"
    source.write_bytes(b"")

    created = await post_conversion(client, source, "mp3")

    assert created.status_code == 400
    assert created.json()["error"]["code"] == "empty_upload"


async def test_upload_over_the_size_limit_is_rejected(
    client: AsyncClient, app: FastAPI, tmp_path: Path
) -> None:
    override_settings(app, max_upload_bytes=64)
    source = tmp_path / "big.wav"
    source.write_bytes(b"0" * 2048)

    created = await post_conversion(client, source, "mp3")

    assert created.status_code == 413
    assert created.json()["error"]["code"] == "file_too_large"


async def test_oversized_upload_leaves_no_records(
    client: AsyncClient, app: FastAPI, tmp_path: Path
) -> None:
    override_settings(app, max_upload_bytes=64)
    source = tmp_path / "big.wav"
    source.write_bytes(b"0" * 2048)

    await post_conversion(client, source, "mp3")

    assert await session_scalar(app, select(func.count()).select_from(Workspace)) == 0


async def test_missing_job_returns_404(client: AsyncClient) -> None:
    response = await client.get(f"{CONVERSIONS}/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "job_not_found"


async def test_missing_job_download_returns_404(client: AsyncClient) -> None:
    response = await client.get(f"{CONVERSIONS}/{uuid.uuid4()}/download")

    assert response.status_code == 404


async def test_malformed_job_id_returns_422(client: AsyncClient) -> None:
    assert (await client.get(f"{CONVERSIONS}/not-a-uuid")).status_code == 422


@requires_ffmpeg
async def test_download_is_blocked_before_completion(
    no_worker_client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    created = await post_conversion(no_worker_client, sample_wav, "mp3")
    job_id = created.json()["id"]

    response = await no_worker_client.get(f"{CONVERSIONS}/{job_id}/download")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "output_not_ready"


@requires_ffmpeg
async def test_pending_quick_conversion_can_be_cancelled_idempotently(
    no_worker_client: AsyncClient, sample_wav: Path
) -> None:
    created = await post_conversion(no_worker_client, sample_wav, "mp3")
    job_id = created.json()["id"]

    first = await no_worker_client.post(f"{CONVERSIONS}/{job_id}/cancel")
    second = await no_worker_client.post(f"{CONVERSIONS}/{job_id}/cancel")

    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == second.json()["status"] == "cancelled"
    assert first.json()["completed_at"] == second.json()["completed_at"]
    assert second.json()["can_cancel"] is False


@requires_ffmpeg
async def test_expired_conversion_is_gone(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    created = await post_conversion(client, sample_wav, "mp3")
    job_id = created.json()["id"]

    async with app.state.session_factory() as session:
        workspace = await session.scalar(select(Workspace))
        workspace.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    status_response = await client.get(f"{CONVERSIONS}/{job_id}")
    download_response = await client.get(f"{CONVERSIONS}/{job_id}/download")

    assert status_response.status_code == 410
    assert status_response.json()["error"]["code"] == "conversion_expired"
    assert download_response.status_code == 410


@requires_ffmpeg
async def test_failed_conversion_records_an_error_and_leaves_no_output(
    client: AsyncClient, app: FastAPI, sample_wav: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def explode(*args: object, **kwargs: object) -> None:
        raise ConversionFailedError("The file could not be converted to MP3.")

    monkeypatch.setattr(media_converter, "convert_media_with_progress", explode)

    created = await post_conversion(client, sample_wav, "mp3")
    body = (await client.get(f"{CONVERSIONS}/{created.json()['id']}")).json()

    assert body["status"] == ConversionStatus.FAILED
    assert body["error_message"] == "The file could not be converted to MP3."
    assert body["output"] is None
    assert body["download_url"] is None
    assert body["completed_at"] is not None
    assert await session_scalar(app, select(func.count()).select_from(ConversionOutput)) == 0


@requires_ffmpeg
async def test_failed_conversion_leaves_no_partial_files(
    client: AsyncClient, app: FastAPI, sample_wav: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def explode(*args: object, **kwargs: object) -> None:
        raise ConversionFailedError

    monkeypatch.setattr(media_converter, "convert_media_with_progress", explode)
    await post_conversion(client, sample_wav, "mp3")

    root = get_storage().root
    assert list((root / "outputs").rglob("*")) == []
    assert list((root / "staging").glob("*")) == []


@requires_ffmpeg
async def test_conversion_timeout_marks_the_job_failed(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    override_settings(app, conversion_timeout_seconds=0.001)

    created = await post_conversion(client, sample_wav, "mp3")
    body = (await client.get(f"{CONVERSIONS}/{created.json()['id']}")).json()

    assert body["status"] == ConversionStatus.FAILED
    assert "too long" in body["error_message"]
    assert body["output"] is None


@requires_ffmpeg
async def test_a_job_id_only_unlocks_its_own_output(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    first = (await post_conversion(client, sample_wav, "mp3")).json()["id"]
    second = (await post_conversion(client, sample_wav, "flac")).json()["id"]

    first_download = await client.get(f"{CONVERSIONS}/{first}/download")
    second_download = await client.get(f"{CONVERSIONS}/{second}/download")

    assert first_download.headers["content-type"] == "audio/mpeg"
    assert second_download.headers["content-type"] == "audio/flac"
    assert first_download.content != second_download.content


@requires_ffmpeg
async def test_original_filename_is_sanitized_for_the_output(
    client: AsyncClient, sample_wav: Path
) -> None:
    created = await post_conversion(client, sample_wav, "mp3", filename="../../../etc/pa ss wd.wav")
    body = (await client.get(f"{CONVERSIONS}/{created.json()['id']}")).json()

    assert body["output"]["filename"] == "pa_ss_wd.mp3"


@requires_ffmpeg
async def test_job_records_satisfy_the_terminal_state_constraints(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    await post_conversion(client, sample_wav, "mp3")

    async with app.state.session_factory() as session:
        job = await session.scalar(select(ConversionJob))

    assert job.status is ConversionStatus.COMPLETED
    assert job.completed_at is not None
    assert job.error_message is None


@requires_ffmpeg
async def test_download_reports_gone_when_the_stored_file_disappeared(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    created = await post_conversion(client, sample_wav, "mp3")
    job_id = created.json()["id"]
    storage = get_storage()
    async with app.state.session_factory() as session:
        keys = (await session.scalars(select(MediaFile.storage_key))).all()
    for key in keys:
        await storage.delete(key)

    response = await client.get(f"{CONVERSIONS}/{job_id}/download")

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "conversion_expired"


@requires_ffmpeg
async def test_download_streams_when_storage_has_no_local_path(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    created = await post_conversion(client, sample_wav, "mp3")
    job_id = created.json()["id"]
    app.dependency_overrides[provide_storage] = lambda: RemoteLikeStorage(get_storage())

    response = await client.get(f"{CONVERSIONS}/{job_id}/download")

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert len(response.content) > 0

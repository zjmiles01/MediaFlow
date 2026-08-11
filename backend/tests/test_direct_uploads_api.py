import asyncio
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import InvalidMediaError
from app.media.identify import SourceIdentity
from app.media.registry import INPUT_FORMATS
from app.models import MediaFile, MediaType, UploadReservation
from app.models.mixins import utcnow
from app.services import direct_upload as direct_upload_service
from app.services.cleanup import cleanup_expired
from tests.auth_helpers import csrf_headers, sign_up
from tests.conftest import requires_ffmpeg

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"


async def workspace_id(client: AsyncClient) -> str:
    await client.post(SESSIONS)
    return (await client.post(BASE, json={"name": "Clips"})).json()["id"]


async def begin(client: AsyncClient, ws: str, filename: str, size: int):
    return await client.post(
        f"{BASE}/{ws}/uploads", json={"filename": filename, "size_bytes": size}
    )


async def complete(client: AsyncClient, ws: str, upload_id: str, folder_id: str | None = None):
    return await client.post(
        f"{BASE}/{ws}/uploads/{upload_id}/complete", json={"folder_id": folder_id}
    )


async def reservation_key(app: FastAPI, upload_id: str) -> str:
    async with app.state.session_factory() as session:
        reservation = await session.get(UploadReservation, uuid.UUID(upload_id))
    return reservation.storage_key


async def put_object(app: FastAPI, upload_id: str, payload: bytes) -> None:
    await app.state.storage.save(await reservation_key(app, upload_id), payload)


@pytest.fixture
async def remote_client(remote_app, client: AsyncClient) -> AsyncClient:
    return client


@pytest.fixture
def stub_probe(monkeypatch: pytest.MonkeyPatch):
    def install(result: SourceIdentity | Exception) -> None:
        async def fake_identify(*args, **kwargs):
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(direct_upload_service, "identify_source", fake_identify)

    return install


def wav_probe() -> SourceIdentity:
    return SourceIdentity(INPUT_FORMATS["wav"], MediaType.AUDIO, 0.4)


async def test_direct_upload_is_unavailable_on_local_storage(client: AsyncClient) -> None:
    ws = await workspace_id(client)

    response = await begin(client, ws, "tone.wav", 1024)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "direct_upload_unavailable"


async def test_begin_returns_signed_instructions_without_creating_a_file(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)

    response = await begin(remote_client, ws, "tone.wav", 2048)

    body = response.json()
    assert response.status_code == 201
    assert body["method"] == "PUT"
    assert body["url"].startswith("https://s3.test/")
    assert body["complete_url"].endswith(f"/uploads/{body['upload_id']}/complete")
    async with remote_app.state.session_factory() as session:
        assert (await session.scalars(select(MediaFile))).all() == []
        reservation = await session.get(UploadReservation, uuid.UUID(body["upload_id"]))
    assert reservation.completed_at is None
    assert reservation.storage_key.startswith(f"uploads/{ws}/")


async def test_begin_rejects_an_empty_or_oversized_file(remote_client: AsyncClient) -> None:
    ws = await workspace_id(remote_client)

    assert (await begin(remote_client, ws, "tone.wav", 0)).status_code == 400
    oversized = await begin(remote_client, ws, "tone.wav", 10 * 1024 * 1024 * 1024)
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "file_too_large"


async def test_pending_reservations_count_against_the_byte_quota(
    remote_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = await workspace_id(remote_client)
    monkeypatch.setattr(get_settings(), "max_workspace_bytes", 1500)

    assert (await begin(remote_client, ws, "one.wav", 1024)).status_code == 201
    response = await begin(remote_client, ws, "two.wav", 1024)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "workspace_storage_limit"


async def test_pending_reservations_count_against_the_file_quota(
    remote_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = await workspace_id(remote_client)
    monkeypatch.setattr(get_settings(), "max_files_per_workspace", 1)

    assert (await begin(remote_client, ws, "one.wav", 8)).status_code == 201
    response = await begin(remote_client, ws, "two.wav", 8)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "workspace_file_limit"


async def test_finalize_creates_the_media_file_from_the_verified_object(
    remote_client: AsyncClient, remote_app: FastAPI, stub_probe
) -> None:
    stub_probe(wav_probe())
    ws = await workspace_id(remote_client)
    payload = b"audio-bytes" * 8
    started = (await begin(remote_client, ws, "tone sample.wav", len(payload))).json()
    await put_object(remote_app, started["upload_id"], payload)

    response = await complete(remote_client, ws, started["upload_id"])

    body = response.json()
    assert response.status_code == 201
    assert body["format"] == "wav"
    assert body["size_bytes"] == len(payload)
    assert body["display_name"] == "tone_sample.wav"
    assert "uploads/" not in str(body)
    async with remote_app.state.session_factory() as session:
        reservation = await session.get(UploadReservation, uuid.UUID(started["upload_id"]))
    assert reservation.completed_at is not None


async def test_finalized_file_is_listed_in_the_workspace(
    remote_client: AsyncClient, remote_app: FastAPI, stub_probe
) -> None:
    stub_probe(wav_probe())
    ws = await workspace_id(remote_client)
    payload = b"audio-bytes"
    started = (await begin(remote_client, ws, "tone.wav", len(payload))).json()
    await put_object(remote_app, started["upload_id"], payload)
    await complete(remote_client, ws, started["upload_id"])

    detail = (await remote_client.get(f"{BASE}/{ws}")).json()

    assert [item["display_name"] for item in detail["files"]] == ["tone.wav"]
    assert detail["usage"]["total_bytes"] == len(payload)


async def test_finalize_without_an_uploaded_object_is_rejected(
    remote_client: AsyncClient,
) -> None:
    ws = await workspace_id(remote_client)
    started = (await begin(remote_client, ws, "tone.wav", 64)).json()

    response = await complete(remote_client, ws, started["upload_id"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "upload_incomplete"


async def test_finalize_rejects_a_size_mismatch_and_removes_the_object(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    started = (await begin(remote_client, ws, "tone.wav", 64)).json()
    key = await reservation_key(remote_app, started["upload_id"])
    await remote_app.state.storage.save(key, b"short")

    response = await complete(remote_client, ws, started["upload_id"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "upload_size_mismatch"
    assert await remote_app.state.storage.head(key) is None
    async with remote_app.state.session_factory() as session:
        assert (await session.scalars(select(UploadReservation))).all() == []


async def test_finalize_rejects_invalid_media_and_leaves_nothing_behind(
    remote_client: AsyncClient, remote_app: FastAPI, stub_probe
) -> None:
    stub_probe(InvalidMediaError())
    ws = await workspace_id(remote_client)
    payload = b"not media at all"
    started = (await begin(remote_client, ws, "tone.wav", len(payload))).json()
    key = await reservation_key(remote_app, started["upload_id"])
    await put_object(remote_app, started["upload_id"], payload)

    response = await complete(remote_client, ws, started["upload_id"])

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_media"
    assert await remote_app.state.storage.head(key) is None
    async with remote_app.state.session_factory() as session:
        assert (await session.scalars(select(MediaFile))).all() == []
        assert (await session.scalars(select(UploadReservation))).all() == []


@requires_ffmpeg
async def test_finalize_rejects_a_corrupt_object_with_real_ffprobe(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    payload = b"this is not media at all" * 4
    started = (await begin(remote_client, ws, "tone.wav", len(payload))).json()
    await put_object(remote_app, started["upload_id"], payload)

    response = await complete(remote_client, ws, started["upload_id"])

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_input_format"
    async with remote_app.state.session_factory() as session:
        assert (await session.scalars(select(MediaFile))).all() == []


@requires_ffmpeg
async def test_direct_upload_round_trip_converts_with_real_ffmpeg(
    remote_client: AsyncClient, remote_app: FastAPI, sample_wav: Path
) -> None:
    ws = await workspace_id(remote_client)
    payload = sample_wav.read_bytes()
    started = (await begin(remote_client, ws, "tone.wav", len(payload))).json()
    await put_object(remote_app, started["upload_id"], payload)
    file_id = (await complete(remote_client, ws, started["upload_id"])).json()["id"]

    response = await remote_client.post(
        f"{BASE}/{ws}/conversions", json={"items": [{"file_id": file_id, "target_format": "mp3"}]}
    )

    assert response.status_code == 202
    detail = (await remote_client.get(f"{BASE}/{ws}")).json()
    assert [job["status"] for job in detail["jobs"]] == ["completed"]


async def test_duplicate_finalize_is_rejected(
    remote_client: AsyncClient, remote_app: FastAPI, stub_probe
) -> None:
    stub_probe(wav_probe())
    ws = await workspace_id(remote_client)
    payload = b"audio-bytes"
    started = (await begin(remote_client, ws, "tone.wav", len(payload))).json()
    await put_object(remote_app, started["upload_id"], payload)
    assert (await complete(remote_client, ws, started["upload_id"])).status_code == 201

    response = await complete(remote_client, ws, started["upload_id"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "upload_already_completed"


async def test_concurrent_finalize_creates_one_file(
    remote_client: AsyncClient, remote_app: FastAPI, stub_probe
) -> None:
    stub_probe(wav_probe())
    ws = await workspace_id(remote_client)
    payload = b"audio-bytes"
    started = (await begin(remote_client, ws, "tone.wav", len(payload))).json()
    await put_object(remote_app, started["upload_id"], payload)

    responses = await asyncio.gather(
        complete(remote_client, ws, started["upload_id"]),
        complete(remote_client, ws, started["upload_id"]),
        return_exceptions=True,
    )

    codes = sorted(r.status_code for r in responses if not isinstance(r, BaseException))
    assert codes == [201, 409]
    async with remote_app.state.session_factory() as session:
        assert len((await session.scalars(select(MediaFile))).all()) == 1


async def test_expired_reservation_cannot_be_finalized(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    started = (await begin(remote_client, ws, "tone.wav", 64)).json()
    async with remote_app.state.session_factory() as session:
        reservation = await session.get(UploadReservation, uuid.UUID(started["upload_id"]))
        reservation.expires_at = utcnow() - timedelta(minutes=1)
        await session.commit()

    response = await complete(remote_client, ws, started["upload_id"])

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "upload_expired"


async def test_another_session_cannot_finalize_someone_elses_upload(
    remote_client: AsyncClient,
) -> None:
    ws = await workspace_id(remote_client)
    started = (await begin(remote_client, ws, "tone.wav", 64)).json()
    remote_client.cookies.clear()
    await remote_client.post(SESSIONS)

    response = await complete(remote_client, ws, started["upload_id"])

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "workspace_not_found"


async def test_upload_of_another_workspace_is_not_visible(remote_client: AsyncClient) -> None:
    first = await workspace_id(remote_client)
    second = (await remote_client.post(BASE, json={"name": "Other"})).json()["id"]
    started = (await begin(remote_client, first, "tone.wav", 64)).json()

    response = await complete(remote_client, second, started["upload_id"])

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "upload_not_found"


async def test_persistent_workspaces_support_direct_upload(
    remote_client: AsyncClient, remote_app: FastAPI, stub_probe
) -> None:
    stub_probe(wav_probe())
    await sign_up(remote_client)
    ws = (
        await remote_client.post(
            "/api/v1/workspaces", json={"name": "Saved"}, headers=csrf_headers(remote_client)
        )
    ).json()["id"]
    payload = b"audio-bytes"
    started = (
        await remote_client.post(
            f"/api/v1/workspaces/{ws}/uploads",
            json={"filename": "tone.wav", "size_bytes": len(payload)},
            headers=csrf_headers(remote_client),
        )
    ).json()
    await put_object(remote_app, started["upload_id"], payload)

    response = await remote_client.post(
        f"/api/v1/workspaces/{ws}/uploads/{started['upload_id']}/complete",
        json={"folder_id": None},
        headers=csrf_headers(remote_client),
    )

    assert response.status_code == 201
    assert response.json()["format"] == "wav"


async def test_cleanup_discards_abandoned_uploads_and_their_objects(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    started = (await begin(remote_client, ws, "tone.wav", 5)).json()
    storage = remote_app.state.storage
    key = await reservation_key(remote_app, started["upload_id"])
    await storage.save(key, b"bytes")
    async with remote_app.state.session_factory() as session:
        reservation = await session.get(UploadReservation, uuid.UUID(started["upload_id"]))
        reservation.expires_at = utcnow() - timedelta(minutes=1)
        await session.commit()

    async with remote_app.state.session_factory() as session:
        report = await cleanup_expired(session, storage)

    assert report.uploads_discarded == 1
    assert await storage.head(key) is None
    async with remote_app.state.session_factory() as session:
        assert (await session.scalars(select(UploadReservation))).all() == []

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.models import MediaFile, User, Workspace
from app.services.uploads import staged_upload
from app.storage import ScratchSpace, source_key
from tests.auth_helpers import csrf_headers, sign_up

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"
CONVERSIONS = "/api/v1/conversions"


async def workspace_id(client: AsyncClient) -> str:
    await client.post(SESSIONS)
    return (await client.post(BASE, json={"name": "Clips"})).json()["id"]


@pytest.fixture
async def remote_client(remote_app, client: AsyncClient) -> AsyncClient:
    return client


async def test_content_length_is_rejected_before_the_body_is_read(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 32)

    response = await client.post(
        CONVERSIONS,
        files={"file": ("tone.wav", b"x" * 4096, "application/octet-stream")},
        data={"target_format": "mp3"},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


async def test_an_oversized_file_inside_a_batch_is_rejected_per_file(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = await workspace_id(client)
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 32)

    response = await client.post(
        f"{BASE}/{ws}/files",
        files=[("files", ("tone.wav", b"y" * 4096, "application/octet-stream"))],
    )

    assert response.status_code == 201
    assert response.json()["rejected"][0]["code"] == "file_too_large"


async def test_streaming_enforcement_stops_a_lying_content_length(
    scratch: ScratchSpace,
) -> None:
    chunks = [b"a" * 64, b"b" * 64, b""]

    async def read(_size: int) -> bytes:
        return chunks.pop(0)

    with pytest.raises(Exception) as caught:
        async with staged_upload(read, "tone.wav", max_bytes=100, scratch=scratch):
            pass

    assert caught.value.code == "file_too_large"
    assert list(scratch.root.iterdir()) == []


async def test_staged_upload_removes_its_scratch_file(scratch: ScratchSpace) -> None:
    chunks = [b"audio", b""]

    async def read(_size: int) -> bytes:
        return chunks.pop(0)

    async with staged_upload(read, "tone.wav", max_bytes=1024, scratch=scratch) as staged:
        assert staged.path.is_file()
        assert scratch.root in staged.path.parents
        kept = staged.path

    assert not kept.exists()
    assert list(scratch.root.iterdir()) == []


async def test_an_empty_upload_is_rejected(scratch: ScratchSpace) -> None:
    async def read(_size: int) -> bytes:
        return b""

    with pytest.raises(Exception) as caught:
        async with staged_upload(read, "tone.wav", max_bytes=1024, scratch=scratch):
            pass

    assert caught.value.code == "empty_upload"


async def test_account_deletion_removes_remote_objects(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    await sign_up(remote_client)
    ws = (
        await remote_client.post(
            "/api/v1/workspaces", json={"name": "Saved"}, headers=csrf_headers(remote_client)
        )
    ).json()["id"]
    storage = remote_app.state.storage
    key = source_key(uuid.UUID(ws), "tone.wav")
    await storage.save(key, b"audio bytes")
    async with remote_app.state.session_factory() as session:
        workspace = await session.get(Workspace, uuid.UUID(ws))
        session.add(
            MediaFile(
                workspace_id=workspace.id,
                original_name="tone.wav",
                display_name="tone.wav",
                storage_key=key,
                media_type="audio",
                detected_format="wav",
                size_bytes=11,
                status="ready",
            )
        )
        await session.commit()

    response = await remote_client.request(
        "DELETE",
        "/api/v1/account",
        json={"password": "correct horse"},
        headers=csrf_headers(remote_client),
    )

    assert response.status_code == 204
    assert await storage.head(key) is None
    async with remote_app.state.session_factory() as session:
        assert (await session.scalars(select(User))).all() == []

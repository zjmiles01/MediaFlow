import io
import uuid
import zipfile

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.core.config import get_settings
from app.models import MediaFile, MediaFileKind, MediaFileStatus, MediaType, Workspace
from app.storage import source_key

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"


async def workspace_id(client: AsyncClient) -> str:
    await client.post(SESSIONS)
    return (await client.post(BASE, json={"name": "Clips"})).json()["id"]


async def add_file(app: FastAPI, ws: str, name: str, payload: bytes) -> str:
    async with app.state.session_factory() as session:
        workspace = await session.get(Workspace, uuid.UUID(ws))
        key = source_key(workspace.id, name)
        await app.state.storage.save(key, payload)
        media_file = MediaFile(
            workspace_id=workspace.id,
            original_name=name,
            display_name=name,
            kind=MediaFileKind.SOURCE,
            storage_key=key,
            media_type=MediaType.AUDIO,
            detected_format="wav",
            size_bytes=len(payload),
            status=MediaFileStatus.READY,
            expires_at=workspace.expires_at,
        )
        session.add(media_file)
        await session.commit()
        return str(media_file.id)


@pytest.fixture
async def remote_client(remote_app, client: AsyncClient) -> AsyncClient:
    return client


async def test_local_storage_streams_the_file(client: AsyncClient, app: FastAPI) -> None:
    ws = await workspace_id(client)
    file_id = await add_file(app, ws, "tone.wav", b"audio bytes")

    response = await client.get(f"{BASE}/{ws}/files/{file_id}/download")

    assert response.status_code == 200
    assert response.content == b"audio bytes"
    assert 'filename="tone.wav"' in response.headers["content-disposition"]


async def test_a_large_remote_object_redirects_to_a_presigned_url(
    remote_client: AsyncClient, remote_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "download_direct_threshold_bytes", 8)
    ws = await workspace_id(remote_client)
    file_id = await add_file(remote_app, ws, "tone.wav", b"audio bytes are long enough")

    response = await remote_client.get(
        f"{BASE}/{ws}/files/{file_id}/download", follow_redirects=False
    )

    assert response.status_code == 307
    assert response.headers["location"].startswith("https://s3.test/bucket/sources/")
    assert remote_app.state.storage.signed[-1][0] == "get"


async def test_a_small_remote_object_is_streamed_instead_of_signed(
    remote_client: AsyncClient, remote_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "download_direct_threshold_bytes", 1024)
    ws = await workspace_id(remote_client)
    file_id = await add_file(remote_app, ws, "tone.wav", b"tiny")

    response = await remote_client.get(
        f"{BASE}/{ws}/files/{file_id}/download", follow_redirects=False
    )

    assert response.status_code == 200
    assert response.content == b"tiny"
    assert remote_app.state.storage.signed == []


async def test_another_session_is_denied_before_a_url_is_signed(
    remote_client: AsyncClient, remote_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "download_direct_threshold_bytes", 1)
    ws = await workspace_id(remote_client)
    file_id = await add_file(remote_app, ws, "tone.wav", b"audio bytes")
    remote_client.cookies.clear()
    await remote_client.post(SESSIONS)

    response = await remote_client.get(
        f"{BASE}/{ws}/files/{file_id}/download", follow_redirects=False
    )

    assert response.status_code == 404
    assert remote_app.state.storage.signed == []


async def test_a_missing_remote_object_is_reported_as_gone(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    file_id = await add_file(remote_app, ws, "tone.wav", b"audio bytes")
    async with remote_app.state.session_factory() as session:
        media_file = await session.get(MediaFile, uuid.UUID(file_id))
        await remote_app.state.storage.delete(media_file.storage_key)

    response = await remote_client.get(f"{BASE}/{ws}/files/{file_id}/download")

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "stored_file_missing"


async def test_presign_expiry_follows_configuration(
    remote_client: AsyncClient, remote_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "download_direct_threshold_bytes", 1)
    ws = await workspace_id(remote_client)
    file_id = await add_file(remote_app, ws, "tone.wav", b"audio bytes")

    await remote_client.get(f"{BASE}/{ws}/files/{file_id}/download", follow_redirects=False)

    instructions = await remote_app.state.storage.presign_upload("sources/x.wav", content_length=1)
    assert instructions.expires_in == 900


async def test_workspace_zip_streams_remote_objects(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    await add_file(remote_app, ws, "one.wav", b"first payload")
    await add_file(remote_app, ws, "two.wav", b"second payload")

    response = await remote_client.get(f"{BASE}/{ws}/download")

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.namelist()) == ["Clips/one.wav", "Clips/two.wav"]
        assert archive.read("Clips/one.wav") == b"first payload"


async def test_workspace_zip_skips_objects_that_disappeared(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    await add_file(remote_app, ws, "kept.wav", b"kept payload")
    gone_id = await add_file(remote_app, ws, "gone.wav", b"gone payload")
    async with remote_app.state.session_factory() as session:
        media_file = await session.get(MediaFile, uuid.UUID(gone_id))
        await remote_app.state.storage.delete(media_file.storage_key)

    response = await remote_client.get(f"{BASE}/{ws}/download")

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.namelist() == ["Clips/kept.wav"]


async def test_remote_file_deletion_removes_the_object(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    file_id = await add_file(remote_app, ws, "tone.wav", b"audio bytes")
    async with remote_app.state.session_factory() as session:
        key = (await session.get(MediaFile, uuid.UUID(file_id))).storage_key

    response = await remote_client.delete(f"{BASE}/{ws}/files/{file_id}")

    assert response.status_code == 204
    assert await remote_app.state.storage.head(key) is None


async def test_remote_workspace_deletion_removes_every_object(
    remote_client: AsyncClient, remote_app: FastAPI
) -> None:
    ws = await workspace_id(remote_client)
    first = await add_file(remote_app, ws, "one.wav", b"first")
    second = await add_file(remote_app, ws, "two.wav", b"second")
    async with remote_app.state.session_factory() as session:
        keys = [
            (await session.get(MediaFile, uuid.UUID(item))).storage_key for item in (first, second)
        ]

    response = await remote_client.delete(f"{BASE}/{ws}")

    assert response.status_code == 204
    for key in keys:
        assert await remote_app.state.storage.head(key) is None

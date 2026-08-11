import uuid
from pathlib import Path

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.models import MediaFile
from app.storage import get_storage
from tests.conftest import requires_ffmpeg

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"


async def workspace_id(client: AsyncClient) -> str:
    await client.post(SESSIONS)
    return (await client.post(BASE, json={"name": "Clips"})).json()["id"]


def part(path: Path, name: str | None = None) -> tuple[str, bytes, str]:
    return (name or path.name, path.read_bytes(), "application/octet-stream")


async def upload(
    client: AsyncClient, ws: str, files: list[tuple[str, bytes, str]], folder_id: str | None = None
):
    return await client.post(
        f"{BASE}/{ws}/files",
        files=[("files", item) for item in files],
        data={"folder_id": folder_id} if folder_id else {},
    )


@requires_ffmpeg
async def test_upload_multiple_files(client: AsyncClient, sample_wav: Path, sample_mp4: Path):
    ws = await workspace_id(client)

    response = await upload(client, ws, [part(sample_wav), part(sample_mp4)])
    body = response.json()

    assert response.status_code == 201
    assert len(body["files"]) == 2
    assert body["rejected"] == []
    assert {item["format"] for item in body["files"]} == {"wav", "mp4"}
    assert all(item["kind"] == "source" for item in body["files"])
    assert all(item["size_bytes"] > 0 for item in body["files"])


@requires_ffmpeg
async def test_uploaded_bytes_live_in_storage_not_the_database(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    ws = await workspace_id(client)
    await upload(client, ws, [part(sample_wav)])

    async with app.state.session_factory() as db:
        keys = list(await db.scalars(select(MediaFile.storage_key)))

    assert len(keys) == 1
    assert keys[0].startswith("sources/")
    assert await get_storage().exists(keys[0])


@requires_ffmpeg
async def test_upload_into_a_folder(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    folder = (await client.post(f"{BASE}/{ws}/folders", json={"name": "Raw"})).json()

    response = await upload(client, ws, [part(sample_wav)], folder_id=folder["id"])

    assert response.json()["files"][0]["folder_id"] == folder["id"]


@requires_ffmpeg
async def test_display_name_is_sanitized_but_original_is_kept(
    client: AsyncClient, sample_wav: Path
):
    ws = await workspace_id(client)

    response = await upload(client, ws, [part(sample_wav, "../../etc/pa ss wd.wav")])
    item = response.json()["files"][0]

    assert item["display_name"] == "pa_ss_wd.wav"
    assert item["original_name"] == "../../etc/pa ss wd.wav"


@requires_ffmpeg
async def test_non_media_files_are_rejected_without_blocking_the_batch(
    client: AsyncClient, sample_wav: Path, tmp_path: Path
):
    ws = await workspace_id(client)
    junk = tmp_path / "notes.wav"
    junk.write_text("not audio at all")

    body = (await upload(client, ws, [part(sample_wav), part(junk)])).json()

    assert len(body["files"]) == 1
    assert [item["code"] for item in body["rejected"]] == ["unsupported_input_format"]
    assert body["rejected"][0]["filename"] == "notes.wav"


async def test_too_many_files_in_one_request(client: AsyncClient, app: FastAPI, tmp_path: Path):
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"max_files_per_upload": 2}
    )
    ws = await workspace_id(client)
    blob = tmp_path / "a.wav"
    blob.write_bytes(b"x")

    response = await upload(client, ws, [part(blob, f"{i}.wav") for i in range(3)])

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_many_files"


@requires_ffmpeg
async def test_workspace_file_limit_rejects_extra_files(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"max_files_per_workspace": 1}
    )
    ws = await workspace_id(client)

    first = await upload(client, ws, [part(sample_wav, "one.wav"), part(sample_wav, "two.wav")])
    body = first.json()

    assert len(body["files"]) == 1
    assert body["rejected"][0]["code"] == "workspace_file_limit"

    blocked = await upload(client, ws, [part(sample_wav, "three.wav")])
    assert blocked.status_code == 409


@requires_ffmpeg
async def test_workspace_byte_limit_rejects_oversized_uploads(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"max_workspace_bytes": 64}
    )
    ws = await workspace_id(client)

    body = (await upload(client, ws, [part(sample_wav)])).json()

    assert body["files"] == []
    assert body["rejected"][0]["code"] == "workspace_storage_limit"


@requires_ffmpeg
async def test_per_file_size_limit(client: AsyncClient, app: FastAPI, sample_wav: Path):
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"max_upload_bytes": 32}
    )
    ws = await workspace_id(client)

    body = (await upload(client, ws, [part(sample_wav)])).json()

    assert body["rejected"][0]["code"] == "file_too_large"


@requires_ffmpeg
async def test_usage_tracks_files_and_bytes(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    await upload(client, ws, [part(sample_wav, "one.wav"), part(sample_wav, "two.wav")])

    usage = (await client.get(f"{BASE}/{ws}")).json()["usage"]

    assert usage["file_count"] == 2
    assert usage["total_bytes"] == sample_wav.stat().st_size * 2


@requires_ffmpeg
async def test_rename_and_move_a_file(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    folder = (await client.post(f"{BASE}/{ws}/folders", json={"name": "Raw"})).json()
    media_file = (await upload(client, ws, [part(sample_wav)])).json()["files"][0]

    renamed = await client.patch(
        f"{BASE}/{ws}/files/{media_file['id']}",
        json={"display_name": "my track.wav", "folder_id": folder["id"], "move": True},
    )

    assert renamed.status_code == 200
    assert renamed.json()["display_name"] == "my_track.wav"
    assert renamed.json()["folder_id"] == folder["id"]


@requires_ffmpeg
async def test_move_a_file_back_to_the_root(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    folder = (await client.post(f"{BASE}/{ws}/folders", json={"name": "Raw"})).json()
    media_file = (await upload(client, ws, [part(sample_wav)], folder_id=folder["id"])).json()[
        "files"
    ][0]

    moved = await client.patch(
        f"{BASE}/{ws}/files/{media_file['id']}", json={"folder_id": None, "move": True}
    )

    assert moved.json()["folder_id"] is None


@requires_ffmpeg
async def test_moving_a_file_into_a_foreign_folder_is_denied(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    other = (await client.post(BASE, json={"name": "Other"})).json()["id"]
    foreign = (await client.post(f"{BASE}/{other}/folders", json={"name": "Foreign"})).json()
    media_file = (await upload(client, ws, [part(sample_wav)])).json()["files"][0]

    response = await client.patch(
        f"{BASE}/{ws}/files/{media_file['id']}",
        json={"folder_id": foreign["id"], "move": True},
    )

    assert response.status_code == 404


@requires_ffmpeg
async def test_download_a_source_file(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    media_file = (await upload(client, ws, [part(sample_wav)])).json()["files"][0]

    response = await client.get(f"{BASE}/{ws}/files/{media_file['id']}/download")

    assert response.status_code == 200
    assert response.content == sample_wav.read_bytes()
    assert 'filename="tone_sample.wav"' in response.headers["content-disposition"]
    assert "sources/" not in response.headers["content-disposition"]


@requires_ffmpeg
async def test_delete_a_file_removes_its_stored_object(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    ws = await workspace_id(client)
    media_file = (await upload(client, ws, [part(sample_wav)])).json()["files"][0]
    async with app.state.session_factory() as db:
        key = await db.scalar(select(MediaFile.storage_key))

    response = await client.delete(f"{BASE}/{ws}/files/{media_file['id']}")

    assert response.status_code == 204
    assert not await get_storage().exists(key)
    async with app.state.session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(MediaFile)) == 0


async def test_unknown_file_returns_404(client: AsyncClient):
    ws = await workspace_id(client)

    assert (await client.get(f"{BASE}/{ws}/files/{uuid.uuid4()}/download")).status_code == 404


@requires_ffmpeg
async def test_a_file_cannot_be_reached_from_another_workspace(
    client: AsyncClient, sample_wav: Path
):
    ws = await workspace_id(client)
    other = (await client.post(BASE, json={"name": "Other"})).json()["id"]
    media_file = (await upload(client, ws, [part(sample_wav)])).json()["files"][0]

    response = await client.get(f"{BASE}/{other}/files/{media_file['id']}/download")

    assert response.status_code == 404

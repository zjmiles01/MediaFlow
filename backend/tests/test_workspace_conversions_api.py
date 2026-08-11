import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.converters import media as media_converter
from app.core.config import get_settings
from app.models import MediaFile, MediaFileKind
from app.storage import get_storage
from tests.conftest import BASE_URL, BROWSER_HEADERS, requires_ffmpeg

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"


async def workspace_id(client: AsyncClient) -> str:
    await client.post(SESSIONS)
    return (await client.post(BASE, json={"name": "Clips"})).json()["id"]


async def upload(client: AsyncClient, ws: str, path: Path, name: str, folder_id: str | None = None):
    response = await client.post(
        f"{BASE}/{ws}/files",
        files=[("files", (name, path.read_bytes(), "application/octet-stream"))],
        data={"folder_id": folder_id} if folder_id else {},
    )
    return response.json()["files"][0]


async def convert(client: AsyncClient, ws: str, items: list[dict]):
    return await client.post(f"{BASE}/{ws}/conversions", json={"items": items})


@requires_ffmpeg
async def test_convert_one_file(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")

    response = await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])

    assert response.status_code == 202
    assert len(response.json()["jobs"]) == 1

    detail = (await client.get(f"{BASE}/{ws}")).json()
    job = detail["jobs"][0]
    assert job["status"] == "completed"
    assert job["output_file_id"] is not None
    outputs = [item for item in detail["files"] if item["kind"] == "output"]
    assert len(outputs) == 1
    assert outputs[0]["display_name"] == "tone.mp3"
    assert outputs[0]["format"] == "mp3"


@requires_ffmpeg
async def test_convert_several_files_in_one_request(
    client: AsyncClient, sample_wav: Path, sample_mp4: Path
):
    ws = await workspace_id(client)
    first = await upload(client, ws, sample_wav, "tone.wav")
    second = await upload(client, ws, sample_mp4, "clip.mp4")

    response = await convert(
        client,
        ws,
        [
            {"file_id": first["id"], "target_format": "mp3"},
            {"file_id": second["id"], "target_format": "mp3"},
        ],
    )

    assert response.status_code == 202
    detail = (await client.get(f"{BASE}/{ws}")).json()
    assert [job["status"] for job in detail["jobs"]] == ["completed", "completed"]
    assert len([item for item in detail["files"] if item["kind"] == "output"]) == 2


@requires_ffmpeg
async def test_outputs_land_in_the_source_folder(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    folder = (await client.post(f"{BASE}/{ws}/folders", json={"name": "Raw"})).json()
    source = await upload(client, ws, sample_wav, "tone.wav", folder_id=folder["id"])

    await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])

    detail = (await client.get(f"{BASE}/{ws}")).json()
    output = next(item for item in detail["files"] if item["kind"] == "output")
    assert output["folder_id"] == folder["id"]


@requires_ffmpeg
async def test_outputs_belong_to_the_same_workspace(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")

    await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])

    async with app.state.session_factory() as db:
        files = list(await db.scalars(select(MediaFile)))
    assert {str(item.workspace_id) for item in files} == {ws}
    assert {item.kind for item in files} == {MediaFileKind.SOURCE, MediaFileKind.OUTPUT}


@requires_ffmpeg
async def test_unsupported_pair_rejects_the_whole_batch(
    client: AsyncClient, sample_wav: Path, sample_mp4: Path
):
    ws = await workspace_id(client)
    good = await upload(client, ws, sample_mp4, "clip.mp4")
    bad = await upload(client, ws, sample_wav, "tone.wav")

    response = await convert(
        client,
        ws,
        [
            {"file_id": good["id"], "target_format": "mp3"},
            {"file_id": bad["id"], "target_format": "mp4"},
        ],
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unsupported_conversion_pair"
    assert (await client.get(f"{BASE}/{ws}")).json()["jobs"] == []


@requires_ffmpeg
async def test_outputs_cannot_be_converted_again(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")
    await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])
    detail = (await client.get(f"{BASE}/{ws}")).json()
    output = next(item for item in detail["files"] if item["kind"] == "output")

    response = await convert(client, ws, [{"file_id": output["id"], "target_format": "flac"}])

    assert response.status_code == 422


@requires_ffmpeg
async def test_a_failing_job_does_not_stop_the_others(
    client: AsyncClient, sample_wav: Path, monkeypatch: pytest.MonkeyPatch
):
    ws = await workspace_id(client)
    first = await upload(client, ws, sample_wav, "one.wav")
    second = await upload(client, ws, sample_wav, "two.wav")

    original = media_converter.convert_media_with_progress
    calls = {"n": 0}

    async def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("ffmpeg exploded")
        return await original(*args, **kwargs)

    monkeypatch.setattr(media_converter, "convert_media_with_progress", flaky)

    await convert(
        client,
        ws,
        [
            {"file_id": first["id"], "target_format": "mp3"},
            {"file_id": second["id"], "target_format": "mp3"},
        ],
    )

    detail = (await client.get(f"{BASE}/{ws}")).json()
    statuses = sorted(job["status"] for job in detail["jobs"])
    assert statuses == ["completed", "failed"]
    failed = next(job for job in detail["jobs"] if job["status"] == "failed")
    assert failed["error_message"] == "The conversion failed."
    assert "ffmpeg exploded" not in str(detail)
    assert len([item for item in detail["files"] if item["kind"] == "output"]) == 1


@requires_ffmpeg
async def test_conversion_concurrency_is_capped(
    client: AsyncClient, app: FastAPI, sample_wav: Path, monkeypatch: pytest.MonkeyPatch
):
    app.state.worker_settings = get_settings().model_copy(update={"worker_concurrency": 1})
    ws = await workspace_id(client)
    sources = [await upload(client, ws, sample_wav, f"{i}.wav") for i in range(4)]

    original = media_converter.convert_media_with_progress
    state = {"running": 0, "peak": 0}

    async def tracked(*args, **kwargs):
        state["running"] += 1
        state["peak"] = max(state["peak"], state["running"])
        try:
            return await original(*args, **kwargs)
        finally:
            state["running"] -= 1

    monkeypatch.setattr(media_converter, "convert_media_with_progress", tracked)

    await convert(client, ws, [{"file_id": item["id"], "target_format": "mp3"} for item in sources])

    detail = (await client.get(f"{BASE}/{ws}")).json()
    assert state["peak"] == 1
    assert [job["status"] for job in detail["jobs"]] == ["completed"] * 4


@requires_ffmpeg
async def test_duplicate_active_conversion_is_rejected(
    no_worker_client: AsyncClient, sample_wav: Path
):
    ws = await workspace_id(no_worker_client)
    source = await upload(no_worker_client, ws, sample_wav, "tone.wav")

    first = await convert(no_worker_client, ws, [{"file_id": source["id"], "target_format": "mp3"}])
    second = await convert(
        no_worker_client, ws, [{"file_id": source["id"], "target_format": "mp3"}]
    )

    assert first.status_code == 202
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conversion_conflict"


@requires_ffmpeg
async def test_cancel_pending_job_is_idempotent_and_cross_session_is_hidden(
    no_worker_client: AsyncClient, app: FastAPI, sample_wav: Path
):
    ws = await workspace_id(no_worker_client)
    source = await upload(no_worker_client, ws, sample_wav, "tone.wav")
    created = await convert(
        no_worker_client, ws, [{"file_id": source["id"], "target_format": "mp3"}]
    )
    job_id = created.json()["jobs"][0]["id"]

    other = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    await other.post(SESSIONS)
    hidden = await other.post(f"{BASE}/{ws}/conversions/{job_id}/cancel")
    first = await no_worker_client.post(f"{BASE}/{ws}/conversions/{job_id}/cancel")
    second = await no_worker_client.post(f"{BASE}/{ws}/conversions/{job_id}/cancel")
    await other.aclose()

    assert hidden.status_code == 404
    assert first.json()["status"] == "cancelled"
    assert second.json()["status"] == "cancelled"
    assert first.json()["completed_at"] == second.json()["completed_at"]


@requires_ffmpeg
async def test_download_a_converted_output(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")
    await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])
    detail = (await client.get(f"{BASE}/{ws}")).json()
    output = next(item for item in detail["files"] if item["kind"] == "output")

    response = await client.get(output["download_url"])

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert 'filename="tone.mp3"' in response.headers["content-disposition"]


@requires_ffmpeg
async def test_listing_and_reading_one_job(client: AsyncClient, sample_wav: Path):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")
    created = await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])
    job_id = created.json()["jobs"][0]["id"]

    listed = await client.get(f"{BASE}/{ws}/conversions")
    single = await client.get(f"{BASE}/{ws}/conversions/{job_id}")

    assert [job["id"] for job in listed.json()] == [job_id]
    assert single.json()["status"] == "completed"


async def test_unknown_job_returns_404(client: AsyncClient):
    ws = await workspace_id(client)

    response = await client.get(f"{BASE}/{ws}/conversions/{uuid.uuid4()}")

    assert response.status_code == 404


@requires_ffmpeg
async def test_deleting_a_source_with_outputs_needs_confirmation(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")
    await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])

    blocked = await client.delete(f"{BASE}/{ws}/files/{source['id']}")

    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "file_has_outputs"
    assert len((await client.get(f"{BASE}/{ws}")).json()["files"]) == 2


@requires_ffmpeg
async def test_cascading_delete_removes_source_and_outputs(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")
    await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])
    async with app.state.session_factory() as db:
        keys = list(await db.scalars(select(MediaFile.storage_key)))

    response = await client.delete(f"{BASE}/{ws}/files/{source['id']}?cascade=true")

    assert response.status_code == 204
    detail = (await client.get(f"{BASE}/{ws}")).json()
    assert detail["files"] == []
    assert detail["jobs"] == []
    assert not any([await get_storage().exists(key) for key in keys])


@requires_ffmpeg
async def test_deleting_an_output_keeps_the_source(
    client: AsyncClient, app: FastAPI, sample_wav: Path
):
    ws = await workspace_id(client)
    source = await upload(client, ws, sample_wav, "tone.wav")
    await convert(client, ws, [{"file_id": source["id"], "target_format": "mp3"}])
    output = next(
        item
        for item in (await client.get(f"{BASE}/{ws}")).json()["files"]
        if item["kind"] == "output"
    )

    response = await client.delete(f"{BASE}/{ws}/files/{output['id']}")

    assert response.status_code == 204
    detail = (await client.get(f"{BASE}/{ws}")).json()
    assert [item["id"] for item in detail["files"]] == [source["id"]]
    assert detail["jobs"][0]["output_file_id"] is None
    assert detail["jobs"][0]["status"] == "completed"


async def _noop(*args, **kwargs) -> None:
    return None

import io
import subprocess
import uuid
import zipfile
from pathlib import Path

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.api.deps import provide_storage
from app.core.config import get_settings
from app.models import AccountSession, MediaFile, User, Workspace, WorkspaceType
from app.storage import StorageError, get_storage
from app.worker import ConversionWorker
from tests.auth_helpers import ORIGIN, csrf_headers, sign_up
from tests.conftest import BASE_URL, BROWSER_HEADERS, requires_ffmpeg
from tests.storage_helpers import DelegatingStorage

BASE = "/api/v1/workspaces"


async def create_workspace(client: AsyncClient, name: str = "Saved clips") -> dict:
    response = await client.post(BASE, json={"name": name}, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    return response.json()


async def upload(client: AsyncClient, workspace_id: str, path: Path, name: str = "tone.wav"):
    return await client.post(
        f"{BASE}/{workspace_id}/files",
        files=[("files", (name, path.read_bytes(), "application/octet-stream"))],
        headers=csrf_headers(client),
    )


async def test_persistent_workspace_creation_listing_and_limits(
    client: AsyncClient, app: FastAPI
) -> None:
    from app.core.config import get_settings

    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"max_persistent_workspaces_per_user": 1}
    )
    await sign_up(client)
    workspace = await create_workspace(client)

    listed = await client.get(BASE)

    assert listed.status_code == 200
    assert listed.json()[0]["id"] == workspace["id"]
    assert listed.json()[0]["file_count"] == 0
    async with app.state.session_factory() as db:
        stored = await db.scalar(select(Workspace))
    assert stored.workspace_type is WorkspaceType.PERSISTENT
    assert stored.owner_id is not None
    assert stored.anonymous_session_id is None
    assert stored.expires_at is None
    blocked = await client.post(BASE, json={"name": "Too many"}, headers=csrf_headers(client))
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "workspace_limit_exceeded"


async def test_persistent_workspace_requires_authentication(client: AsyncClient) -> None:
    assert (await client.get(BASE)).status_code == 401
    assert (await client.post(BASE, json={"name": "Mine"})).status_code == 401


async def test_cross_user_workspace_and_nested_resources_are_hidden(app: FastAPI) -> None:
    owner = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    other = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    await sign_up(owner, "owner@example.com")
    await sign_up(other, "other@example.com")
    workspace = await create_workspace(owner)
    folder = await owner.post(
        f"{BASE}/{workspace['id']}/folders",
        json={"name": "Raw"},
        headers=csrf_headers(owner),
    )

    assert (await other.get(f"{BASE}/{workspace['id']}")).status_code == 404
    assert (await other.get(f"{BASE}/{workspace['id']}/download")).status_code == 404
    denied = await other.patch(
        f"{BASE}/{workspace['id']}/folders/{folder.json()['id']}",
        json={"name": "Stolen"},
        headers=csrf_headers(other),
    )
    assert denied.status_code == 404
    assert (await other.get(BASE)).json() == []
    await owner.aclose()
    await other.aclose()


@requires_ffmpeg
async def test_cross_user_files_outputs_and_jobs_are_hidden(app: FastAPI, sample_wav: Path) -> None:
    owner = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    other = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    await sign_up(owner, "owner@example.com")
    await sign_up(other, "other@example.com")
    workspace = await create_workspace(owner)
    source = (await upload(owner, workspace["id"], sample_wav)).json()["files"][0]
    created = await owner.post(
        f"{BASE}/{workspace['id']}/conversions",
        json={"items": [{"file_id": source["id"], "target_format": "mp3"}]},
        headers=csrf_headers(owner),
    )
    job_id = created.json()["jobs"][0]["id"]
    await ConversionWorker(
        app.state.session_factory, get_storage(), get_settings(), worker_id="persistent-test"
    ).run(once=True)
    detail = (await owner.get(f"{BASE}/{workspace['id']}")).json()
    output = next(item for item in detail["files"] if item["kind"] == "output")

    assert (await other.get(source["download_url"])).status_code == 404
    assert (await other.get(output["download_url"])).status_code == 404
    assert (await other.get(f"{BASE}/{workspace['id']}/conversions/{job_id}")).status_code == 404
    denied_cancel = await other.post(
        f"{BASE}/{workspace['id']}/conversions/{job_id}/cancel",
        headers=csrf_headers(other),
    )
    assert denied_cancel.status_code == 404
    await owner.aclose()
    await other.aclose()


@requires_ffmpeg
async def test_persistent_workspace_full_media_flow(
    client: AsyncClient, sample_wav: Path, tmp_path: Path
) -> None:
    await sign_up(client)
    workspace = await create_workspace(client)
    folder = (
        await client.post(
            f"{BASE}/{workspace['id']}/folders",
            json={"name": "Raw"},
            headers=csrf_headers(client),
        )
    ).json()
    uploaded = await client.post(
        f"{BASE}/{workspace['id']}/files",
        files=[("files", ("tone.wav", sample_wav.read_bytes(), "application/octet-stream"))],
        data={"folder_id": folder["id"]},
        headers=csrf_headers(client),
    )
    source = uploaded.json()["files"][0]

    converted = await client.post(
        f"{BASE}/{workspace['id']}/conversions",
        json={"items": [{"file_id": source["id"], "target_format": "mp3"}]},
        headers=csrf_headers(client),
    )
    detail = (await client.get(f"{BASE}/{workspace['id']}")).json()
    output = next(item for item in detail["files"] if item["kind"] == "output")
    source_download = await client.get(source["download_url"])
    output_download = await client.get(output["download_url"])
    archive = await client.get(detail["download_url"])

    assert converted.status_code == 202
    assert detail["expires_at"] is None
    assert detail["jobs"][0]["status"] == "completed"
    assert source_download.content == sample_wav.read_bytes()
    assert output_download.headers["content-type"] == "audio/mpeg"
    output_path = tmp_path / "persistent-output.mp3"
    output_path.write_bytes(output_download.content)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=format_name",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(output_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "mp3" in probe.stdout
    with zipfile.ZipFile(io.BytesIO(archive.content)) as zipped:
        assert sorted(zipped.namelist()) == [
            "Saved_clips/Raw/converted/tone.mp3",
            "Saved_clips/Raw/tone.wav",
        ]


@requires_ffmpeg
async def test_output_quota_is_enforced(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    from app.core.config import get_settings

    await sign_up(client)
    workspace = await create_workspace(client)
    source = (await upload(client, workspace["id"], sample_wav)).json()["files"][0]
    limited = get_settings().model_copy(update={"max_files_per_workspace": 1})
    app.dependency_overrides[get_settings] = lambda: limited
    app.state.worker_settings = limited

    await client.post(
        f"{BASE}/{workspace['id']}/conversions",
        json={"items": [{"file_id": source["id"], "target_format": "mp3"}]},
        headers=csrf_headers(client),
    )
    detail = (await client.get(f"{BASE}/{workspace['id']}")).json()

    assert detail["jobs"][0]["status"] == "failed"
    assert detail["files"] == [source]


@requires_ffmpeg
async def test_claim_preserves_workspace_graph_and_storage(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    await sign_up(client)
    await client.post("/api/v1/sessions/anonymous")
    temporary = (await client.post("/api/v1/workspaces/temporary", json={"name": "Keep me"})).json()
    folder = (
        await client.post(
            f"/api/v1/workspaces/temporary/{temporary['id']}/folders", json={"name": "Raw"}
        )
    ).json()
    source = (
        await client.post(
            f"/api/v1/workspaces/temporary/{temporary['id']}/files",
            files=[("files", ("tone.wav", sample_wav.read_bytes(), "application/octet-stream"))],
            data={"folder_id": folder["id"]},
        )
    ).json()["files"][0]
    await client.post(
        f"/api/v1/workspaces/temporary/{temporary['id']}/conversions",
        json={"items": [{"file_id": source["id"], "target_format": "mp3"}]},
    )
    async with app.state.session_factory() as db:
        keys_before = set(await db.scalars(select(MediaFile.storage_key)))
        ids_before = set(await db.scalars(select(MediaFile.id)))

    claimed = await client.post(
        f"/api/v1/workspaces/temporary/{temporary['id']}/claim",
        headers=csrf_headers(client),
    )

    assert claimed.status_code == 200
    detail = (await client.get(f"{BASE}/{temporary['id']}")).json()
    assert detail["expires_at"] is None
    assert len(detail["folders"]) == 1
    assert len(detail["files"]) == 2
    assert len(detail["jobs"]) == 1
    async with app.state.session_factory() as db:
        stored = await db.get(Workspace, uuid.UUID(temporary["id"]))
        assert set(await db.scalars(select(MediaFile.storage_key))) == keys_before
        assert set(await db.scalars(select(MediaFile.id))) == ids_before
        assert all(item is None for item in await db.scalars(select(MediaFile.expires_at)))
    assert stored.workspace_type is WorkspaceType.PERSISTENT
    assert stored.anonymous_session_id is None

    repeated = await client.post(
        f"/api/v1/workspaces/temporary/{temporary['id']}/claim",
        headers=csrf_headers(client),
    )
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "workspace_already_claimed"


async def test_claim_requires_the_owning_anonymous_session(app: FastAPI) -> None:
    owner = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    claimant = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    await owner.post("/api/v1/sessions/anonymous")
    temporary = (await owner.post("/api/v1/workspaces/temporary", json={"name": "Private"})).json()
    await sign_up(claimant)

    response = await claimant.post(
        f"/api/v1/workspaces/temporary/{temporary['id']}/claim",
        headers=csrf_headers(claimant),
    )

    assert response.status_code == 401
    await claimant.post("/api/v1/sessions/anonymous")
    wrong = await claimant.post(
        f"/api/v1/workspaces/temporary/{temporary['id']}/claim",
        headers=csrf_headers(claimant),
    )
    assert wrong.status_code == 404
    await owner.aclose()
    await claimant.aclose()


async def test_claimed_workspace_cannot_be_claimed_by_another_account(app: FastAPI) -> None:
    owner = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    other = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    await sign_up(owner, "owner@example.com")
    await owner.post("/api/v1/sessions/anonymous")
    temporary = (await owner.post("/api/v1/workspaces/temporary", json={"name": "Private"})).json()
    await owner.post(
        f"/api/v1/workspaces/temporary/{temporary['id']}/claim",
        headers=csrf_headers(owner),
    )
    await sign_up(other, "other@example.com")
    other.cookies.set("mediaflow_session", owner.cookies["mediaflow_session"])

    response = await other.post(
        f"/api/v1/workspaces/temporary/{temporary['id']}/claim",
        headers=csrf_headers(other),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_workspace_claim"
    await owner.aclose()
    await other.aclose()


@requires_ffmpeg
async def test_workspace_deletion_removes_storage_and_metadata(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    await sign_up(client)
    workspace = await create_workspace(client)
    await upload(client, workspace["id"], sample_wav)
    async with app.state.session_factory() as db:
        key = await db.scalar(select(MediaFile.storage_key))

    response = await client.delete(f"{BASE}/{workspace['id']}", headers=csrf_headers(client))

    assert response.status_code == 204
    assert not await get_storage().exists(key)
    async with app.state.session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(Workspace)) == 0


async def test_account_deletion_requires_password_and_removes_sessions(
    client: AsyncClient, app: FastAPI
) -> None:
    await sign_up(client)
    await create_workspace(client)
    second = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    signed_in = await second.post(
        "/api/v1/auth/sign-in",
        json={"email": "person@example.com", "password": "correct horse"},
        headers={"Origin": ORIGIN},
    )
    assert signed_in.status_code == 200

    wrong = await client.request(
        "DELETE", "/api/v1/account", json={"password": "wrong"}, headers=csrf_headers(client)
    )
    deleted = await client.request(
        "DELETE",
        "/api/v1/account",
        json={"password": "correct horse"},
        headers=csrf_headers(client),
    )

    assert wrong.status_code == 403
    assert deleted.status_code == 204
    async with app.state.session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(User)) == 0
        assert await db.scalar(select(func.count()).select_from(AccountSession)) == 0
        assert await db.scalar(select(func.count()).select_from(Workspace)) == 0
    assert (await second.get("/api/v1/auth/me")).status_code == 401
    await second.aclose()


class FailingDeleteStorage(DelegatingStorage):
    async def delete(self, key: str) -> bool:
        raise StorageError("unavailable")


@requires_ffmpeg
async def test_storage_failure_keeps_workspace_retryable(
    client: AsyncClient, app: FastAPI, sample_wav: Path
) -> None:
    await sign_up(client)
    workspace = await create_workspace(client)
    await upload(client, workspace["id"], sample_wav)
    app.dependency_overrides[provide_storage] = lambda: FailingDeleteStorage(get_storage())

    failed = await client.delete(f"{BASE}/{workspace['id']}", headers=csrf_headers(client))

    assert failed.status_code == 503
    async with app.state.session_factory() as db:
        assert await db.get(Workspace, uuid.UUID(workspace["id"])) is not None
        assert await db.scalar(select(func.count()).select_from(MediaFile)) == 1

    app.dependency_overrides[provide_storage] = get_storage
    retried = await client.delete(f"{BASE}/{workspace['id']}", headers=csrf_headers(client))
    assert retried.status_code == 204

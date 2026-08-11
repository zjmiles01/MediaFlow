import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.models import Workspace, WorkspaceType
from tests.conftest import BASE_URL, BROWSER_HEADERS

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"


async def start_session(app: FastAPI) -> AsyncClient:
    client = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    await client.post(SESSIONS)
    return client


async def make_workspace(client: AsyncClient, name: str | None = "Holiday clips") -> dict:
    response = await client.post(BASE, json={"name": name})
    assert response.status_code == 201
    return response.json()


async def test_creating_a_workspace_requires_a_session(client: AsyncClient) -> None:
    response = await client.post(BASE, json={"name": "No session"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "session_required"


async def test_create_workspace_is_anonymous_and_expiring(
    client: AsyncClient, app: FastAPI
) -> None:
    await client.post(SESSIONS)

    body = await make_workspace(client)

    assert body["name"] == "Holiday clips"
    assert body["expires_at"] is not None
    async with app.state.session_factory() as db:
        workspace = await db.scalar(select(Workspace))
    assert workspace.workspace_type is WorkspaceType.TEMPORARY
    assert workspace.owner_id is None
    assert workspace.anonymous_session_id is not None


async def test_blank_name_falls_back_to_a_default(client: AsyncClient) -> None:
    await client.post(SESSIONS)

    body = await make_workspace(client, name="   ")

    assert body["name"] == "Untitled workspace"


async def test_one_session_can_hold_several_workspaces(client: AsyncClient) -> None:
    await client.post(SESSIONS)
    first = await make_workspace(client, "First")
    second = await make_workspace(client, "Second")

    listed = await client.get(BASE)

    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [second["id"], first["id"]]


async def test_another_session_cannot_see_or_reach_a_workspace(app: FastAPI) -> None:
    owner = await start_session(app)
    intruder = await start_session(app)
    workspace = await make_workspace(owner)

    listed = await intruder.get(BASE)
    detail = await intruder.get(f"{BASE}/{workspace['id']}")

    assert listed.json() == []
    assert detail.status_code == 404
    assert detail.json()["error"]["code"] == "workspace_not_found"
    await owner.aclose()
    await intruder.aclose()


@pytest.mark.parametrize(
    ("method", "suffix"),
    [
        ("get", ""),
        ("patch", ""),
        ("delete", ""),
        ("post", "/folders"),
        ("get", "/download"),
        ("post", "/conversions"),
        ("get", "/conversions"),
    ],
)
async def test_cross_session_access_is_denied_on_every_route(
    app: FastAPI, method: str, suffix: str
) -> None:
    owner = await start_session(app)
    intruder = await start_session(app)
    workspace = await make_workspace(owner)

    call = getattr(intruder, method)
    url = f"{BASE}/{workspace['id']}{suffix}"
    response = await (call(url, json={}) if method in {"post", "patch"} else call(url))

    assert response.status_code == 404
    await owner.aclose()
    await intruder.aclose()


async def test_unknown_workspace_returns_404(client: AsyncClient) -> None:
    await client.post(SESSIONS)

    response = await client.get(f"{BASE}/{uuid.uuid4()}")

    assert response.status_code == 404


async def test_expired_workspace_reports_gone(client: AsyncClient, app: FastAPI) -> None:
    await client.post(SESSIONS)
    workspace = await make_workspace(client)
    async with app.state.session_factory() as db:
        stored = await db.scalar(select(Workspace))
        stored.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.commit()

    response = await client.get(f"{BASE}/{workspace['id']}")

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "workspace_expired"


async def test_workspace_detail_has_everything_the_page_needs(client: AsyncClient) -> None:
    await client.post(SESSIONS)
    workspace = await make_workspace(client)

    body = (await client.get(f"{BASE}/{workspace['id']}")).json()

    assert body["usage"] == {"file_count": 0, "total_bytes": 0}
    assert body["limits"]["max_files_per_workspace"] > 0
    assert body["folders"] == []
    assert body["files"] == []
    assert body["jobs"] == []
    assert body["download_url"].endswith("/download")
    assert "anonymous_session_id" not in body


async def test_rename_workspace(client: AsyncClient) -> None:
    await client.post(SESSIONS)
    workspace = await make_workspace(client)

    response = await client.patch(f"{BASE}/{workspace['id']}", json={"name": "Renamed"})

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"


async def test_delete_workspace(client: AsyncClient, app: FastAPI) -> None:
    await client.post(SESSIONS)
    workspace = await make_workspace(client)

    response = await client.delete(f"{BASE}/{workspace['id']}")

    assert response.status_code == 204
    assert (await client.get(f"{BASE}/{workspace['id']}")).status_code == 404


async def test_expired_session_cannot_reach_workspaces(client: AsyncClient, app: FastAPI) -> None:
    await client.post(SESSIONS)
    workspace = await make_workspace(client)
    async with app.state.session_factory() as db:
        from app.models import AnonymousSession

        stored = await db.scalar(select(AnonymousSession))
        stored.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.commit()

    response = await client.get(f"{BASE}/{workspace['id']}")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "session_expired"


async def test_cross_origin_writes_are_rejected(app: FastAPI) -> None:
    client = await start_session(app)
    workspace = await make_workspace(client)

    forged = await client.post(
        BASE, json={"name": "Forged"}, headers={"Origin": "http://evil.test"}
    )
    forged_delete = await client.delete(
        f"{BASE}/{workspace['id']}", headers={"Origin": "http://evil.test"}
    )

    assert forged.status_code == 403
    assert forged.json()["error"]["code"] == "csrf_rejected"
    assert forged_delete.status_code == 403
    assert (await client.get(f"{BASE}/{workspace['id']}")).status_code == 200


async def test_writes_without_an_origin_header_are_rejected(app: FastAPI) -> None:
    client = await start_session(app)
    bare = AsyncClient(transport=ASGITransport(app=app), base_url=BASE_URL, cookies=client.cookies)

    response = await bare.post(BASE, json={"name": "No origin"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_rejected"


async def test_reads_do_not_require_an_origin_header(app: FastAPI) -> None:
    client = await start_session(app)
    workspace = await make_workspace(client)
    bare = AsyncClient(transport=ASGITransport(app=app), base_url=BASE_URL, cookies=client.cookies)

    response = await bare.get(f"{BASE}/{workspace['id']}")

    assert response.status_code == 200

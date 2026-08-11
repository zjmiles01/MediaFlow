from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.models import AnonymousSession
from app.services.anonymous_session import hash_token

SESSIONS = "/api/v1/sessions/anonymous"
COOKIE = "mediaflow_session"


async def test_creating_a_session_sets_an_httponly_cookie(client: AsyncClient) -> None:
    response = await client.post(SESSIONS)

    assert response.status_code == 200
    assert response.json()["active"] is True
    header = response.headers["set-cookie"]
    assert header.startswith(f"{COOKIE}=")
    assert "HttpOnly" in header
    assert "SameSite=lax" in header
    assert "Expires=" not in header
    assert "Max-Age=" not in header


async def test_session_creation_is_idempotent(client: AsyncClient, app: FastAPI) -> None:
    first = await client.post(SESSIONS)
    token = client.cookies[COOKIE]

    second = await client.post(SESSIONS)

    assert second.status_code == 200
    assert client.cookies[COOKIE] == token
    assert second.json()["expires_at"] == first.json()["expires_at"]
    async with app.state.session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(AnonymousSession)) == 1


async def test_raw_token_is_never_stored_or_returned(client: AsyncClient, app: FastAPI) -> None:
    response = await client.post(SESSIONS)
    token = client.cookies[COOKIE]

    assert token not in response.text
    async with app.state.session_factory() as db:
        stored = await db.scalar(select(AnonymousSession))
    assert stored.token_hash != token
    assert stored.token_hash == hash_token(token)
    assert len(stored.token_hash) == 64


async def test_reading_a_session_without_a_cookie_reports_inactive(client: AsyncClient) -> None:
    response = await client.get(SESSIONS)

    assert response.status_code == 404
    assert response.json()["active"] is False


async def test_reading_an_active_session(client: AsyncClient) -> None:
    await client.post(SESSIONS)

    response = await client.get(SESSIONS)

    assert response.status_code == 200
    assert response.json()["active"] is True


async def test_expired_session_is_not_active(client: AsyncClient, app: FastAPI) -> None:
    await client.post(SESSIONS)
    async with app.state.session_factory() as db:
        stored = await db.scalar(select(AnonymousSession))
        stored.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.commit()

    response = await client.get(SESSIONS)

    assert response.status_code == 404
    assert response.json()["active"] is False


async def test_an_unknown_cookie_creates_a_fresh_session(client: AsyncClient) -> None:
    response = await client.post(SESSIONS, headers={"Cookie": f"{COOKIE}=not-a-real-token"})

    assert response.status_code == 200
    assert "not-a-real-token" not in response.headers["set-cookie"]


async def test_secure_cookie_is_configurable(app: FastAPI) -> None:
    updated = get_settings().model_copy(
        update={"session_cookie_secure": True, "session_cookie_samesite": "none"}
    )
    app.dependency_overrides[get_settings] = lambda: updated

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://mediaflow.test"
    ) as secure_client:
        response = await secure_client.post(SESSIONS)

    header = response.headers["set-cookie"]
    assert "Secure" in header
    assert "SameSite=none" in header
    assert "HttpOnly" in header

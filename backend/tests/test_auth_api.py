import uuid
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.models import AccountSession, User
from app.services.account_auth import hash_token, verify_password
from tests.auth_helpers import ORIGIN, csrf_headers, sign_up
from tests.conftest import BASE_URL, BROWSER_HEADERS

AUTH = "/api/v1/auth"


async def test_sign_up_normalizes_email_and_hashes_password(
    client: AsyncClient, app: FastAPI
) -> None:
    response = await client.post(
        f"{AUTH}/sign-up",
        json={"email": "  Person@Example.COM ", "password": "correct horse"},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 201
    assert response.json() == {"email": "person@example.com"}
    assert "password" not in response.text
    async with app.state.session_factory() as db:
        user = await db.scalar(select(User))
    assert user.password_hash != "correct horse"
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(user.password_hash, "correct horse")


async def test_sign_up_sets_separate_session_and_csrf_cookies(client: AsyncClient) -> None:
    response = await client.post(
        f"{AUTH}/sign-up",
        json={"email": "person@example.com", "password": "correct horse"},
        headers={"Origin": ORIGIN},
    )

    headers = response.headers.get_list("set-cookie")
    account = next(item for item in headers if item.startswith("mediaflow_account="))
    csrf = next(item for item in headers if item.startswith("mediaflow_csrf="))
    assert "HttpOnly" in account
    assert "HttpOnly" not in csrf
    assert "Max-Age" not in account and "Expires" not in account
    assert "mediaflow_session" not in str(headers)


async def test_only_the_account_token_hash_is_stored(client: AsyncClient, app: FastAPI) -> None:
    await sign_up(client)
    token = client.cookies["mediaflow_account"]

    async with app.state.session_factory() as db:
        account_session = await db.scalar(select(AccountSession))

    assert account_session.token_hash == hash_token(token)
    assert token != account_session.token_hash
    assert token not in (await client.get(f"{AUTH}/me")).text


async def test_duplicate_email_is_case_insensitive(client: AsyncClient) -> None:
    await sign_up(client, "person@example.com")

    response = await client.post(
        f"{AUTH}/sign-up",
        json={"email": "PERSON@example.com", "password": "another password"},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_account"


async def test_sign_in_succeeds_and_failures_are_generic(client: AsyncClient) -> None:
    await sign_up(client)
    client.cookies.clear()

    signed_in = await client.post(
        f"{AUTH}/sign-in",
        json={"email": "PERSON@EXAMPLE.COM", "password": "correct horse"},
        headers={"Origin": ORIGIN},
    )
    wrong_password = await client.post(
        f"{AUTH}/sign-in",
        json={"email": "person@example.com", "password": "wrong"},
        headers={"Origin": ORIGIN},
    )
    missing_user = await client.post(
        f"{AUTH}/sign-in",
        json={"email": "missing@example.com", "password": "wrong"},
        headers={"Origin": ORIGIN},
    )

    assert signed_in.status_code == 200
    assert wrong_password.status_code == missing_user.status_code == 401
    assert wrong_password.json() == missing_user.json()


async def test_current_user_and_sign_out(client: AsyncClient, app: FastAPI) -> None:
    await sign_up(client)
    assert (await client.get(f"{AUTH}/me")).json() == {"email": "person@example.com"}

    response = await client.post(f"{AUTH}/sign-out", headers=csrf_headers(client))

    assert response.status_code == 204
    assert (await client.get(f"{AUTH}/me")).status_code == 401
    async with app.state.session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(AccountSession)) == 0


async def test_expired_and_inactive_sessions_are_rejected(
    client: AsyncClient, app: FastAPI
) -> None:
    await sign_up(client)
    async with app.state.session_factory() as db:
        account_session = await db.scalar(select(AccountSession))
        account_session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await db.commit()

    expired = await client.get(f"{AUTH}/me")
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "account_session_expired"

    client.cookies.clear()
    await client.post(
        f"{AUTH}/sign-up",
        json={"email": "second@example.com", "password": "correct horse"},
        headers={"Origin": ORIGIN},
    )
    async with app.state.session_factory() as db:
        user = await db.scalar(select(User).where(User.email == "second@example.com"))
        user.is_active = False
        await db.commit()
    assert (await client.get(f"{AUTH}/me")).status_code == 401


async def test_multiple_browser_sessions_are_supported(app: FastAPI) -> None:
    first = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    second = AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    )
    await sign_up(first)
    signed_in = await second.post(
        f"{AUTH}/sign-in",
        json={"email": "person@example.com", "password": "correct horse"},
        headers={"Origin": ORIGIN},
    )

    assert signed_in.status_code == 200
    assert first.cookies["mediaflow_account"] != second.cookies["mediaflow_account"]
    async with app.state.session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(AccountSession)) == 2
    await first.aclose()
    await second.aclose()


async def test_cookie_security_is_configurable(app: FastAPI) -> None:
    settings = get_settings().model_copy(
        update={"account_cookie_secure": True, "account_cookie_samesite": "none"}
    )
    app.dependency_overrides[get_settings] = lambda: settings
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://mediaflow.test"
    ) as client:
        response = await client.post(
            f"{AUTH}/sign-up",
            json={"email": "person@example.com", "password": "correct horse"},
            headers={"Origin": ORIGIN},
        )

    account = next(
        item
        for item in response.headers.get_list("set-cookie")
        if item.startswith("mediaflow_account=")
    )
    assert "Secure" in account and "SameSite=none" in account


async def test_authenticated_mutations_require_origin_and_csrf(client: AsyncClient) -> None:
    await sign_up(client)

    missing = await client.post("/api/v1/workspaces", json={"name": "Mine"})
    bad_origin = await client.post(
        "/api/v1/workspaces",
        json={"name": "Mine"},
        headers={
            "Origin": "https://attacker.test",
            "X-CSRF-Token": client.cookies["mediaflow_csrf"],
        },
    )
    valid = await client.post(
        "/api/v1/workspaces", json={"name": "Mine"}, headers=csrf_headers(client)
    )

    assert missing.status_code == bad_origin.status_code == 403
    assert missing.json()["error"]["code"] == "csrf_rejected"
    assert valid.status_code == 201


async def test_unknown_account_token_is_rejected(client: AsyncClient) -> None:
    client.cookies.set("mediaflow_account", uuid.uuid4().hex)
    assert (await client.get(f"{AUTH}/me")).status_code == 401

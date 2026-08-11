import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import SessionExpiredError, SessionRequiredError
from app.models import AnonymousSession
from app.models.mixins import as_utc
from app.services.account_auth import UNSAFE_METHODS, validate_request_origin

TOKEN_BYTES = 32


@dataclass(frozen=True, slots=True)
class IssuedSession:
    session: AnonymousSession
    token: str | None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def read_token(request: Request, settings: Settings) -> str | None:
    return request.cookies.get(settings.session_cookie_name)


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        domain=settings.session_cookie_domain,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        settings.session_cookie_name,
        domain=settings.session_cookie_domain,
        path="/",
    )


async def find_session(db: AsyncSession, token: str) -> AnonymousSession | None:
    return await db.scalar(
        select(AnonymousSession).where(AnonymousSession.token_hash == hash_token(token))
    )


async def create_session(db: AsyncSession, settings: Settings) -> IssuedSession:
    token = secrets.token_urlsafe(TOKEN_BYTES)
    session = AnonymousSession(
        token_hash=hash_token(token),
        expires_at=datetime.now(UTC) + timedelta(hours=settings.anonymous_session_ttl_hours),
    )
    db.add(session)
    await db.commit()
    return IssuedSession(session=session, token=token)


async def ensure_session(request: Request, db: AsyncSession, settings: Settings) -> IssuedSession:
    token = read_token(request, settings)
    if token:
        existing = await find_session(db, token)
        if existing and as_utc(existing.expires_at) > datetime.now(UTC):
            await refresh_expiry(db, existing, settings)
            return IssuedSession(session=existing, token=None)
    return await create_session(db, settings)


async def require_session(
    request: Request, db: AsyncSession, settings: Settings
) -> AnonymousSession:
    # anonymous sessions carry no CSRF token, so the origin is the cross-site write defence
    if request.method in UNSAFE_METHODS:
        validate_request_origin(request, settings)
    token = read_token(request, settings)
    if not token:
        raise SessionRequiredError
    session = await find_session(db, token)
    if session is None:
        raise SessionRequiredError
    if as_utc(session.expires_at) <= datetime.now(UTC):
        raise SessionExpiredError
    await refresh_expiry(db, session, settings)
    return session


async def refresh_expiry(db: AsyncSession, session: AnonymousSession, settings: Settings) -> None:
    ttl = timedelta(hours=settings.anonymous_session_ttl_hours)
    remaining = as_utc(session.expires_at) - datetime.now(UTC)
    if remaining > ttl / 2:
        return
    session.expires_at = datetime.now(UTC) + ttl
    await db.commit()

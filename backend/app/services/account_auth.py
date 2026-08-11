import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from argon2.low_level import Type
from fastapi import Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    AccountSessionExpiredError,
    AuthenticationRequiredError,
    CsrfRejectedError,
    DuplicateAccountError,
    InvalidCredentialsError,
)
from app.models import AccountSession, User
from app.models.mixins import as_utc

TOKEN_BYTES = 32
CSRF_BYTES = 32
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
password_hasher = PasswordHasher(type=Type.ID)


@dataclass(frozen=True, slots=True)
class AccountPrincipal:
    user: User
    session: AccountSession


@dataclass(frozen=True, slots=True)
class IssuedAccountSession:
    principal: AccountPrincipal
    token: str
    csrf_token: str


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (InvalidHashError, VerifyMismatchError):
        return False


def set_account_cookies(
    response: Response, issued: IssuedAccountSession, settings: Settings
) -> None:
    common = {
        "secure": settings.account_cookie_secure,
        "samesite": settings.account_cookie_samesite,
        "domain": settings.account_cookie_domain,
        "path": "/",
    }
    response.set_cookie(settings.account_cookie_name, issued.token, httponly=True, **common)
    response.set_cookie(settings.csrf_cookie_name, issued.csrf_token, httponly=False, **common)


def clear_account_cookies(response: Response, settings: Settings) -> None:
    for name in (settings.account_cookie_name, settings.csrf_cookie_name):
        response.delete_cookie(name, domain=settings.account_cookie_domain, path="/")


def validate_request_origin(request: Request, settings: Settings) -> None:
    origin = request.headers.get("origin")
    if origin is None and (referer := request.headers.get("referer")):
        parsed = urlsplit(referer)
        origin = f"{parsed.scheme}://{parsed.netloc}"
    allowed = {item.rstrip("/") for item in settings.cors_origins}
    allowed.add(f"{request.url.scheme}://{request.url.netloc}")
    if origin is None or origin.rstrip("/") not in allowed:
        raise CsrfRejectedError


def validate_csrf(request: Request, settings: Settings) -> None:
    if request.method not in UNSAFE_METHODS:
        return
    validate_request_origin(request, settings)
    cookie = request.cookies.get(settings.csrf_cookie_name)
    header = request.headers.get("x-csrf-token")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise CsrfRejectedError


async def issue_session(db: AsyncSession, user: User, settings: Settings) -> IssuedAccountSession:
    token = secrets.token_urlsafe(TOKEN_BYTES)
    account_session = AccountSession(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=datetime.now(UTC) + timedelta(hours=settings.account_session_ttl_hours),
    )
    db.add(account_session)
    await db.commit()
    return IssuedAccountSession(
        principal=AccountPrincipal(user=user, session=account_session),
        token=token,
        csrf_token=secrets.token_urlsafe(CSRF_BYTES),
    )


async def sign_up(
    db: AsyncSession, settings: Settings, email: str, password: str
) -> IssuedAccountSession:
    user = User(email=email.strip().casefold(), password_hash=hash_password(password))
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise DuplicateAccountError from None
    return await issue_session(db, user, settings)


async def sign_in(
    db: AsyncSession, settings: Settings, email: str, password: str
) -> IssuedAccountSession:
    normalized = email.strip().casefold()
    user = await db.scalar(select(User).where(func.lower(User.email) == normalized))
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        raise InvalidCredentialsError
    return await issue_session(db, user, settings)


async def require_account(
    request: Request, db: AsyncSession, settings: Settings
) -> AccountPrincipal:
    raw_token = request.cookies.get(settings.account_cookie_name)
    if not raw_token:
        raise AuthenticationRequiredError
    account_session = await db.scalar(
        select(AccountSession).where(AccountSession.token_hash == hash_token(raw_token))
    )
    if account_session is None:
        raise AuthenticationRequiredError
    if as_utc(account_session.expires_at) <= datetime.now(UTC):
        await db.delete(account_session)
        await db.commit()
        raise AccountSessionExpiredError
    user = await db.get(User, account_session.user_id)
    if user is None or not user.is_active:
        raise AuthenticationRequiredError
    validate_csrf(request, settings)
    return AccountPrincipal(user=user, session=account_session)

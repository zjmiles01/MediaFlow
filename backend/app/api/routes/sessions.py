from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response, status

from app.api.deps import SessionDep, SettingsDep
from app.models.mixins import as_utc
from app.schemas.workspace import SessionResponse
from app.services.anonymous_session import (
    ensure_session,
    find_session,
    read_token,
    set_session_cookie,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("/anonymous", response_model=SessionResponse, status_code=status.HTTP_200_OK)
async def create_anonymous_session(
    request: Request, response: Response, db: SessionDep, settings: SettingsDep
) -> SessionResponse:
    issued = await ensure_session(request, db, settings)
    if issued.token is not None:
        set_session_cookie(response, issued.token, settings)
    return SessionResponse(active=True, expires_at=issued.session.expires_at)


@router.get("/anonymous", response_model=SessionResponse)
async def read_anonymous_session(
    request: Request, response: Response, db: SessionDep, settings: SettingsDep
) -> SessionResponse:
    token = read_token(request, settings)
    session = await find_session(db, token) if token else None
    if session is None or as_utc(session.expires_at) <= datetime.now(UTC):
        response.status_code = status.HTTP_404_NOT_FOUND
        return SessionResponse(active=False)
    return SessionResponse(active=True, expires_at=session.expires_at)

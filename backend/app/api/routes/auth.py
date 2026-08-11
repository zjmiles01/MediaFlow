from fastapi import APIRouter, Request, Response, status

from app.api.deps import AccountPrincipalDep, SessionDep, SettingsDep
from app.schemas.auth import AuthUserResponse, SignInRequest, SignUpRequest
from app.services.account_auth import (
    clear_account_cookies,
    set_account_cookies,
    sign_in,
    sign_up,
    validate_request_origin,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/sign-up", response_model=AuthUserResponse, status_code=status.HTTP_201_CREATED)
async def create_account(
    payload: SignUpRequest,
    request: Request,
    response: Response,
    db: SessionDep,
    settings: SettingsDep,
) -> AuthUserResponse:
    validate_request_origin(request, settings)
    issued = await sign_up(db, settings, payload.email, payload.password)
    set_account_cookies(response, issued, settings)
    return AuthUserResponse(email=issued.principal.user.email)


@router.post("/sign-in", response_model=AuthUserResponse)
async def create_account_session(
    payload: SignInRequest,
    request: Request,
    response: Response,
    db: SessionDep,
    settings: SettingsDep,
) -> AuthUserResponse:
    validate_request_origin(request, settings)
    issued = await sign_in(db, settings, payload.email, payload.password)
    set_account_cookies(response, issued, settings)
    return AuthUserResponse(email=issued.principal.user.email)


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account_session(
    response: Response,
    principal: AccountPrincipalDep,
    db: SessionDep,
    settings: SettingsDep,
) -> None:
    await db.delete(principal.session)
    await db.commit()
    clear_account_cookies(response, settings)


@router.get("/me", response_model=AuthUserResponse)
async def read_current_user(principal: AccountPrincipalDep) -> AuthUserResponse:
    return AuthUserResponse(email=principal.user.email)

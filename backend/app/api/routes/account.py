from fastapi import APIRouter, Response, status

from app.api.deps import AccountPrincipalDep, SessionDep, SettingsDep, StorageDep
from app.schemas.auth import AccountDeleteRequest
from app.services.account import delete_account
from app.services.account_auth import clear_account_cookies

router = APIRouter(prefix="/account", tags=["account"])


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def remove_account(
    payload: AccountDeleteRequest,
    response: Response,
    principal: AccountPrincipalDep,
    db: SessionDep,
    storage: StorageDep,
    settings: SettingsDep,
) -> None:
    await delete_account(db, storage, principal.user, payload.password)
    clear_account_cookies(response, settings)

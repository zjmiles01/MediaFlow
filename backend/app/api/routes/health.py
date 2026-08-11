from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.version import API_VERSION
from app.db.session import get_session
from app.schemas.health import DatabaseHealthResponse, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        environment=settings.environment,
        version=API_VERSION,
    )


@router.get("/health/db", response_model=DatabaseHealthResponse)
async def database_health(
    response: Response, session: Annotated[AsyncSession, Depends(get_session)]
) -> DatabaseHealthResponse:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return DatabaseHealthResponse(
            status="unavailable", database=False, detail=type(exc).__name__
        )
    return DatabaseHealthResponse(status="ok", database=True)

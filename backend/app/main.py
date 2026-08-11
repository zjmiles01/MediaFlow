import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_router_v1
from app.core.config import get_settings
from app.core.errors import MediaFlowError
from app.core.version import API_VERSION
from app.db.session import dispose_engine, session_factory
from app.schemas.conversion import ErrorBody, ErrorResponse
from app.storage import get_scratch, get_storage, prepare_storage

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await prepare_storage(app.state.storage, app.state.scratch)
    yield
    await dispose_engine()


async def handle_mediaflow_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, MediaFlowError)
    if exc.status_code >= 500:
        logger.error("%s on %s: %s", exc.code, request.url.path, exc.detail or exc.message)
    else:
        logger.info("%s on %s", exc.code, request.url.path)
    body = ErrorResponse(error=ErrorBody(code=exc.code, message=exc.message))
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=API_VERSION,
        debug=settings.debug,
        lifespan=lifespan,
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
    )
    app.state.session_factory = session_factory
    app.state.storage = get_storage()
    app.state.scratch = get_scratch()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )
    app.add_exception_handler(MediaFlowError, handle_mediaflow_error)
    app.include_router(api_router_v1, prefix=settings.api_v1_prefix)
    return app


app = create_app()

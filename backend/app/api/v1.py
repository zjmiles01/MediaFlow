from fastapi import APIRouter

from app.api.routes import (
    account,
    auth,
    conversions,
    formats,
    health,
    persistent,
    sessions,
    temporary,
)

api_router_v1 = APIRouter()
api_router_v1.include_router(health.router)
api_router_v1.include_router(formats.router)
api_router_v1.include_router(conversions.router)
api_router_v1.include_router(auth.router)
api_router_v1.include_router(account.router)
api_router_v1.include_router(sessions.router)
api_router_v1.include_router(temporary.router)
api_router_v1.include_router(persistent.router)

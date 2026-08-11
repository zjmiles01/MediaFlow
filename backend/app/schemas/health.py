from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app: str
    environment: str
    version: str


class DatabaseHealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database: bool
    detail: str | None = None

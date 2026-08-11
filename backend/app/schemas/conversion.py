import uuid

from pydantic import BaseModel, ConfigDict

from app.models.enums import ConversionStatus, MediaType
from app.schemas.common import UtcDatetime


class ConversionSource(BaseModel):
    filename: str
    format: str
    media_type: MediaType
    size_bytes: int


class ConversionOutputInfo(BaseModel):
    filename: str
    format: str
    media_type: MediaType
    size_bytes: int


class ConversionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: ConversionStatus
    target_format: str
    source: ConversionSource
    output: ConversionOutputInfo | None = None
    download_url: str | None = None
    error_message: str | None = None
    progress_percent: float | None = None
    progress_stage: str
    attempt_count: int
    queued_at: UtcDatetime
    can_cancel: bool
    expires_at: UtcDatetime | None = None
    created_at: UtcDatetime
    started_at: UtcDatetime | None = None
    completed_at: UtcDatetime | None = None


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody

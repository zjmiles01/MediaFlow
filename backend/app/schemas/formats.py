from pydantic import BaseModel

from app.models.enums import MediaType


class InputFormatInfo(BaseModel):
    name: str
    label: str
    media_type: MediaType
    extensions: list[str]
    targets: list[str]


class OutputFormatInfo(BaseModel):
    name: str
    label: str
    media_type: MediaType
    extension: str
    content_type: str


class ConversionLimits(BaseModel):
    max_upload_bytes: int
    conversion_timeout_seconds: float
    quick_workspace_ttl_minutes: int


class UploadCapabilities(BaseModel):
    direct_upload_enabled: bool
    direct_upload_threshold_bytes: int
    direct_download_threshold_bytes: int
    max_upload_bytes: int


class FormatsResponse(BaseModel):
    inputs: list[InputFormatInfo]
    outputs: list[OutputFormatInfo]
    limits: ConversionLimits
    uploads: UploadCapabilities

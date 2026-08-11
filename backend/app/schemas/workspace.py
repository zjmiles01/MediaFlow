import uuid

from pydantic import BaseModel, Field

from app.models.enums import ConversionStatus, MediaFileKind, MediaType
from app.schemas.common import UtcDatetime


class SessionResponse(BaseModel):
    active: bool
    expires_at: UtcDatetime | None = None


class WorkspaceCreateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)


class WorkspaceUpdateRequest(BaseModel):
    name: str = Field(max_length=200)


class WorkspaceSummary(BaseModel):
    id: uuid.UUID
    name: str
    expires_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    file_count: int = 0


class WorkspaceUsageInfo(BaseModel):
    file_count: int
    total_bytes: int


class WorkspaceLimits(BaseModel):
    max_files_per_workspace: int
    max_files_per_upload: int
    max_upload_bytes: int
    max_workspace_bytes: int


class FolderInfo(BaseModel):
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    created_at: UtcDatetime


class FileInfo(BaseModel):
    id: uuid.UUID
    display_name: str
    original_name: str
    folder_id: uuid.UUID | None
    kind: MediaFileKind
    media_type: MediaType
    format: str
    size_bytes: int
    created_at: UtcDatetime
    download_url: str


class JobInfo(BaseModel):
    id: uuid.UUID
    status: ConversionStatus
    target_format: str
    source_file_id: uuid.UUID
    output_file_id: uuid.UUID | None
    error_message: str | None
    progress_percent: float | None
    progress_stage: str
    attempt_count: int
    queued_at: UtcDatetime
    can_cancel: bool
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None


class WorkspaceDetail(WorkspaceSummary):
    usage: WorkspaceUsageInfo
    limits: WorkspaceLimits
    folders: list[FolderInfo]
    files: list[FileInfo]
    jobs: list[JobInfo]
    download_url: str


class FolderCreateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    parent_id: uuid.UUID | None = None


class FolderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    parent_id: uuid.UUID | None = None
    move: bool = False


class FileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=200)
    folder_id: uuid.UUID | None = None
    move: bool = False


class RejectedUploadInfo(BaseModel):
    filename: str
    code: str
    message: str


class UploadResponse(BaseModel):
    files: list[FileInfo]
    rejected: list[RejectedUploadInfo]


class DirectUploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=512)
    size_bytes: int = Field(ge=0)


class DirectUploadInstructions(BaseModel):
    upload_id: uuid.UUID
    url: str
    method: str
    headers: dict[str, str]
    expires_at: UtcDatetime
    complete_url: str


class DirectUploadCompleteRequest(BaseModel):
    folder_id: uuid.UUID | None = None


class ConversionRequestItem(BaseModel):
    file_id: uuid.UUID
    target_format: str


class ConversionBatchRequest(BaseModel):
    items: list[ConversionRequestItem] = Field(min_length=1, max_length=50)


class ConversionBatchResponse(BaseModel):
    jobs: list[JobInfo]

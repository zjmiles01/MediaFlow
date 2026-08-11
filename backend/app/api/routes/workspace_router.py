import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import StreamingResponse

from app.api.deps import (
    ScratchDep,
    SessionDep,
    SettingsDep,
    StorageDep,
)
from app.api.downloads import DownloadResponse, build_download_response, content_disposition
from app.core.config import Settings
from app.core.errors import JobNotFoundError, StoredFileMissingError
from app.media.registry import OUTPUT_FORMATS
from app.models import ConversionJob, Folder, MediaFile, Workspace
from app.schemas.workspace import (
    ConversionBatchRequest,
    ConversionBatchResponse,
    DirectUploadCompleteRequest,
    DirectUploadInstructions,
    DirectUploadRequest,
    FileInfo,
    FileUpdateRequest,
    FolderCreateRequest,
    FolderInfo,
    FolderUpdateRequest,
    JobInfo,
    RejectedUploadInfo,
    UploadResponse,
    WorkspaceCreateRequest,
    WorkspaceDetail,
    WorkspaceLimits,
    WorkspaceSummary,
    WorkspaceUpdateRequest,
    WorkspaceUsageInfo,
)
from app.services import direct_upload as direct_upload_service
from app.services import folders as folder_service
from app.services import temporary_workspace as workspace_service
from app.services import workspace_files as file_service
from app.services.archive import archive_filename, build_entries, stream_archive
from app.services.batch_convert import ConversionRequest, create_jobs
from app.services.job_queue import request_cancellation
from app.services.workspace_deletion import delete_workspace

CreateWorkspace = Callable[[Any, Any, Settings, str | None], Awaitable[Workspace]]
ListWorkspaces = Callable[[Any, Any], Awaitable[list[Any]]]


def file_info(media_file: MediaFile, settings: Settings, prefix: str) -> FileInfo:
    base = f"{settings.api_v1_prefix}{prefix}/{media_file.workspace_id}"
    return FileInfo(
        id=media_file.id,
        display_name=media_file.display_name,
        original_name=media_file.original_name,
        folder_id=media_file.folder_id,
        kind=media_file.kind,
        media_type=media_file.media_type,
        format=media_file.detected_format,
        size_bytes=media_file.size_bytes,
        created_at=media_file.created_at,
        download_url=f"{base}/files/{media_file.id}/download",
    )


def folder_info(folder: Folder) -> FolderInfo:
    return FolderInfo(
        id=folder.id, name=folder.name, parent_id=folder.parent_id, created_at=folder.created_at
    )


def job_info(job: ConversionJob, output_file_id: uuid.UUID | None) -> JobInfo:
    return JobInfo(
        id=job.id,
        status=job.status,
        target_format=job.target_format,
        source_file_id=job.source_file_id,
        output_file_id=output_file_id,
        error_message=job.error_message,
        progress_percent=job.progress_percent,
        progress_stage=job.progress_stage,
        attempt_count=job.attempt_count,
        queued_at=job.queued_at,
        can_cancel=job.status.value in ("pending", "processing"),
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


def workspace_summary(workspace: Workspace, file_count: int = 0) -> WorkspaceSummary:
    return WorkspaceSummary(
        id=workspace.id,
        name=workspace.name,
        expires_at=workspace.expires_at,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
        file_count=file_count,
    )


def build_workspace_router(
    *,
    prefix: str,
    tags: list[str],
    actor_dependency: Callable,
    workspace_dependency: Callable,
    create_workspace: CreateWorkspace,
    list_workspaces: ListWorkspaces,
) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=tags)
    actor_dep = Annotated[Any, Depends(actor_dependency)]
    workspace_dep = Annotated[Workspace, Depends(workspace_dependency)]

    @router.post("", response_model=WorkspaceSummary, status_code=status.HTTP_201_CREATED)
    async def create(
        payload: WorkspaceCreateRequest,
        db: SessionDep,
        actor: actor_dep,
        settings: SettingsDep,
    ) -> WorkspaceSummary:
        workspace = await create_workspace(db, actor, settings, payload.name)
        return workspace_summary(workspace)

    @router.get("", response_model=list[WorkspaceSummary])
    async def list_all(db: SessionDep, actor: actor_dep) -> list[WorkspaceSummary]:
        items = await list_workspaces(db, actor)
        summaries = []
        for item in items:
            workspace, count = item if isinstance(item, tuple) else (item, 0)
            summaries.append(workspace_summary(workspace, count))
        return summaries

    @router.get("/{workspace_id}", response_model=WorkspaceDetail)
    async def read(
        workspace: workspace_dep, db: SessionDep, settings: SettingsDep
    ) -> WorkspaceDetail:
        usage = await workspace_service.usage(db, workspace.id)
        folders = await workspace_service.list_folders(db, workspace.id)
        files = await workspace_service.list_files(db, workspace.id)
        jobs = await workspace_service.list_jobs(db, workspace.id)
        base = f"{settings.api_v1_prefix}{prefix}/{workspace.id}"
        return WorkspaceDetail(
            **workspace_summary(workspace, usage.file_count).model_dump(),
            usage=WorkspaceUsageInfo(file_count=usage.file_count, total_bytes=usage.total_bytes),
            limits=WorkspaceLimits(
                max_files_per_workspace=settings.max_files_per_workspace,
                max_files_per_upload=settings.max_files_per_upload,
                max_upload_bytes=settings.max_upload_bytes,
                max_workspace_bytes=settings.max_workspace_bytes,
            ),
            folders=[folder_info(folder) for folder in folders],
            files=[file_info(media_file, settings, prefix) for media_file in files],
            jobs=[job_info(job, output_file_id) for job, output_file_id in jobs],
            download_url=f"{base}/download",
        )

    @router.patch("/{workspace_id}", response_model=WorkspaceSummary)
    async def rename(
        payload: WorkspaceUpdateRequest, workspace: workspace_dep, db: SessionDep
    ) -> WorkspaceSummary:
        workspace.name = workspace_service.clean_name(payload.name, workspace.name)
        await db.commit()
        return workspace_summary(workspace)

    @router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete(workspace: workspace_dep, db: SessionDep, storage: StorageDep) -> None:
        await delete_workspace(db, storage, workspace)

    @router.post(
        "/{workspace_id}/folders", response_model=FolderInfo, status_code=status.HTTP_201_CREATED
    )
    async def create_folder(
        payload: FolderCreateRequest, workspace: workspace_dep, db: SessionDep
    ) -> FolderInfo:
        folder = await folder_service.create_folder(db, workspace, payload.name, payload.parent_id)
        return folder_info(folder)

    @router.patch("/{workspace_id}/folders/{folder_id}", response_model=FolderInfo)
    async def update_folder(
        folder_id: uuid.UUID,
        payload: FolderUpdateRequest,
        workspace: workspace_dep,
        db: SessionDep,
    ) -> FolderInfo:
        folder = await workspace_service.get_folder(db, workspace, folder_id)
        updated = await folder_service.update_folder(
            db, workspace, folder, name=payload.name, parent_id=payload.parent_id, move=payload.move
        )
        return folder_info(updated)

    @router.delete("/{workspace_id}/folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_folder(
        folder_id: uuid.UUID,
        workspace: workspace_dep,
        db: SessionDep,
        storage: StorageDep,
        recursive: bool = Query(default=False),
    ) -> None:
        folder = await workspace_service.get_folder(db, workspace, folder_id)
        await folder_service.delete_folder(db, storage, workspace, folder, recursive=recursive)

    @router.post(
        "/{workspace_id}/files", response_model=UploadResponse, status_code=status.HTTP_201_CREATED
    )
    async def upload_files(
        workspace: workspace_dep,
        db: SessionDep,
        storage: StorageDep,
        scratch: ScratchDep,
        settings: SettingsDep,
        files: list[UploadFile] = File(),
        folder_id: uuid.UUID | None = Form(default=None),
    ) -> UploadResponse:
        result = await file_service.upload_files(
            db, storage, scratch, settings, workspace, files, folder_id
        )
        return UploadResponse(
            files=[file_info(media_file, settings, prefix) for media_file in result.accepted],
            rejected=[
                RejectedUploadInfo(filename=item.filename, code=item.code, message=item.message)
                for item in result.rejected
            ],
        )

    @router.patch("/{workspace_id}/files/{file_id}", response_model=FileInfo)
    async def update_file(
        file_id: uuid.UUID,
        payload: FileUpdateRequest,
        workspace: workspace_dep,
        db: SessionDep,
        settings: SettingsDep,
    ) -> FileInfo:
        media_file = await workspace_service.get_file(db, workspace, file_id)
        updated = await file_service.update_file(
            db,
            workspace,
            media_file,
            display_name=payload.display_name,
            folder_id=payload.folder_id,
            move=payload.move,
        )
        return file_info(updated, settings, prefix)

    @router.delete("/{workspace_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_file(
        file_id: uuid.UUID,
        workspace: workspace_dep,
        db: SessionDep,
        storage: StorageDep,
        cascade: bool = Query(default=False),
    ) -> None:
        media_file = await workspace_service.get_file(db, workspace, file_id)
        await file_service.delete_file(db, storage, media_file, cascade=cascade)

    @router.get("/{workspace_id}/files/{file_id}/download", response_model=None)
    async def download_file(
        file_id: uuid.UUID,
        workspace: workspace_dep,
        db: SessionDep,
        storage: StorageDep,
        settings: SettingsDep,
    ) -> DownloadResponse:
        media_file = await workspace_service.get_file(db, workspace, file_id)
        output_format = OUTPUT_FORMATS.get(media_file.detected_format)
        return await build_download_response(
            storage,
            settings,
            key=media_file.storage_key,
            filename=media_file.display_name,
            content_type=output_format.content_type
            if output_format
            else "application/octet-stream",
            missing_error=StoredFileMissingError,
        )

    @router.post(
        "/{workspace_id}/uploads",
        response_model=DirectUploadInstructions,
        status_code=status.HTTP_201_CREATED,
    )
    async def begin_direct_upload(
        payload: DirectUploadRequest,
        workspace: workspace_dep,
        db: SessionDep,
        storage: StorageDep,
        settings: SettingsDep,
    ) -> DirectUploadInstructions:
        reservation, instructions = await direct_upload_service.begin_upload(
            db,
            storage,
            settings,
            workspace,
            original_name=payload.filename,
            declared_size=payload.size_bytes,
        )
        return DirectUploadInstructions(
            upload_id=reservation.id,
            url=instructions.url,
            method=instructions.method,
            headers=instructions.headers,
            expires_at=reservation.expires_at,
            complete_url=(
                f"{settings.api_v1_prefix}{prefix}/{workspace.id}/uploads/{reservation.id}/complete"
            ),
        )

    @router.post(
        "/{workspace_id}/uploads/{upload_id}/complete",
        response_model=FileInfo,
        status_code=status.HTTP_201_CREATED,
    )
    async def complete_direct_upload(
        upload_id: uuid.UUID,
        payload: DirectUploadCompleteRequest,
        workspace: workspace_dep,
        db: SessionDep,
        storage: StorageDep,
        scratch: ScratchDep,
        settings: SettingsDep,
    ) -> FileInfo:
        media_file = await direct_upload_service.complete_upload(
            db, storage, scratch, settings, workspace, upload_id, payload.folder_id
        )
        return file_info(media_file, settings, prefix)

    @router.post(
        "/{workspace_id}/conversions",
        response_model=ConversionBatchResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def create_conversions(
        payload: ConversionBatchRequest,
        workspace: workspace_dep,
        db: SessionDep,
        settings: SettingsDep,
    ) -> ConversionBatchResponse:
        requests = [
            ConversionRequest(file_id=item.file_id, target_format=item.target_format)
            for item in payload.items
        ]
        jobs = await create_jobs(db, workspace, requests, settings)
        return ConversionBatchResponse(jobs=[job_info(job, None) for job in jobs])

    @router.get("/{workspace_id}/conversions", response_model=list[JobInfo])
    async def list_conversions(workspace: workspace_dep, db: SessionDep) -> list[JobInfo]:
        jobs = await workspace_service.list_jobs(db, workspace.id)
        return [job_info(job, output_file_id) for job, output_file_id in jobs]

    @router.get("/{workspace_id}/conversions/{job_id}", response_model=JobInfo)
    async def read_conversion(
        job_id: uuid.UUID, workspace: workspace_dep, db: SessionDep
    ) -> JobInfo:
        jobs = await workspace_service.list_jobs(db, workspace.id)
        for job, output_file_id in jobs:
            if job.id == job_id:
                return job_info(job, output_file_id)
        raise JobNotFoundError

    @router.post("/{workspace_id}/conversions/{job_id}/cancel", response_model=JobInfo)
    async def cancel_conversion(
        job_id: uuid.UUID, workspace: workspace_dep, db: SessionDep
    ) -> JobInfo:
        jobs = await workspace_service.list_jobs(db, workspace.id)
        for job, output_file_id in jobs:
            if job.id == job_id:
                await request_cancellation(db, job)
                return job_info(job, output_file_id)
        raise JobNotFoundError

    @router.get("/{workspace_id}/download", response_model=None)
    async def download_archive(
        workspace: workspace_dep, db: SessionDep, storage: StorageDep
    ) -> StreamingResponse:
        folders = await workspace_service.list_folders(db, workspace.id)
        files = await workspace_service.list_files(db, workspace.id)
        entries = build_entries(workspace.name, folders, files)
        return StreamingResponse(
            stream_archive(storage, entries),
            media_type="application/zip",
            headers={"Content-Disposition": content_disposition(archive_filename(workspace.name))},
        )

    return router

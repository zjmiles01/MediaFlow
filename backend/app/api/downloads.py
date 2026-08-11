from urllib.parse import quote

from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse

from app.core.config import Settings
from app.core.errors import MediaFlowError
from app.storage import ObjectInfo, Storage

DownloadResponse = FileResponse | RedirectResponse | StreamingResponse


def content_disposition(filename: str) -> str:
    ascii_name = filename.encode("ascii", "ignore").decode("ascii") or "download"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


async def build_download_response(
    storage: Storage,
    settings: Settings,
    *,
    key: str,
    filename: str,
    content_type: str,
    missing_error: type[MediaFlowError],
) -> DownloadResponse:
    info = await storage.head(key)
    if info is None:
        raise missing_error
    disposition = content_disposition(filename)

    if _should_presign(storage, settings, info):
        url = await storage.presign_download(
            key, content_type=content_type, content_disposition=disposition
        )
        if url is not None:
            return RedirectResponse(url, status_code=307)

    headers = {"Content-Disposition": disposition}
    local_path = storage.local_path(key)
    if local_path is not None:
        return FileResponse(local_path, media_type=content_type, headers=headers)
    return StreamingResponse(storage.stream(key), media_type=content_type, headers=headers)


def _should_presign(storage: Storage, settings: Settings, info: ObjectInfo) -> bool:
    return (
        storage.supports_presigned_download
        and info.size_bytes >= settings.download_direct_threshold_bytes
    )

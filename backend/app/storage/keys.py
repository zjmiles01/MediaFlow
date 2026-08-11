import uuid
from pathlib import PurePosixPath

from app.storage.base import SAFE_EXTENSION, validate_storage_key

SOURCE_PREFIX = "sources"
OUTPUT_PREFIX = "outputs"
UPLOAD_PREFIX = "uploads"


def safe_extension(filename: str) -> str:
    suffix = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
    return suffix if SAFE_EXTENSION.match(suffix) else ""


def source_key(workspace_id: uuid.UUID, filename: str) -> str:
    return validate_storage_key(
        f"{SOURCE_PREFIX}/{workspace_id}/{uuid.uuid4().hex}{safe_extension(filename)}"
    )


def output_key(workspace_id: uuid.UUID, job_id: uuid.UUID, extension: str) -> str:
    return validate_storage_key(f"{OUTPUT_PREFIX}/{workspace_id}/{job_id}.{extension}")


def upload_key(workspace_id: uuid.UUID, upload_id: uuid.UUID, filename: str) -> str:
    return validate_storage_key(
        f"{UPLOAD_PREFIX}/{workspace_id}/{upload_id}{safe_extension(filename)}"
    )

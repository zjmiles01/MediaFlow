from enum import StrEnum

import sqlalchemy as sa


class WorkspaceType(StrEnum):
    QUICK = "quick"
    TEMPORARY = "temporary"
    PERSISTENT = "persistent"


class MediaType(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"
    IMAGE = "image"
    DOCUMENT = "document"
    SPREADSHEET = "spreadsheet"
    PRESENTATION = "presentation"
    ARCHIVE = "archive"
    OTHER = "other"


class MediaFileKind(StrEnum):
    SOURCE = "source"
    OUTPUT = "output"


class MediaFileStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"
    DELETED = "deleted"


class ConversionStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def pg_enum(enum_cls: type[StrEnum], name: str) -> sa.Enum:
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=True,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


workspace_type_enum = pg_enum(WorkspaceType, "workspace_type")
media_type_enum = pg_enum(MediaType, "media_type")
media_file_kind_enum = pg_enum(MediaFileKind, "media_file_kind")
media_file_status_enum = pg_enum(MediaFileStatus, "media_file_status")
conversion_status_enum = pg_enum(ConversionStatus, "conversion_status")

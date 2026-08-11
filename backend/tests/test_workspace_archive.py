import io
import uuid
import zipfile
from pathlib import Path

from httpx import AsyncClient

from app.models import Folder, MediaFile, MediaFileKind, MediaType
from app.services.archive import build_entries, folder_paths, stream_archive
from app.storage import LocalStorage
from tests.conftest import requires_ffmpeg

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"


def make_folder(name: str, folder_id: uuid.UUID, parent_id: uuid.UUID | None = None) -> Folder:
    return Folder(id=folder_id, workspace_id=uuid.uuid4(), name=name, parent_id=parent_id)


def make_file(name: str, kind: MediaFileKind, folder_id: uuid.UUID | None, key: str) -> MediaFile:
    return MediaFile(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        folder_id=folder_id,
        original_name=name,
        display_name=name,
        kind=kind,
        storage_key=key,
        media_type=MediaType.AUDIO,
        detected_format="wav",
        size_bytes=1,
    )


def test_folder_paths_follow_the_hierarchy() -> None:
    root = uuid.uuid4()
    child = uuid.uuid4()
    folders = [make_folder("Raw", root), make_folder("2026", child, root)]

    paths = folder_paths(folders)

    assert paths[root] == "Raw"
    assert paths[child] == "Raw/2026"


def test_entries_separate_sources_from_outputs() -> None:
    folder_id = uuid.uuid4()
    folders = [make_folder("Raw", folder_id)]
    files = [
        make_file("tone.wav", MediaFileKind.SOURCE, folder_id, "sources/a"),
        make_file("tone.mp3", MediaFileKind.OUTPUT, folder_id, "outputs/b"),
        make_file("loose.wav", MediaFileKind.SOURCE, None, "sources/c"),
    ]

    entries = build_entries("Holiday clips", folders, files)

    assert [entry.path for entry in entries] == [
        "Holiday_clips/Raw/tone.wav",
        "Holiday_clips/Raw/converted/tone.mp3",
        "Holiday_clips/loose.wav",
    ]


def test_entry_paths_cannot_escape_the_archive_root() -> None:
    folder_id = uuid.uuid4()
    folders = [make_folder("../../etc", folder_id)]
    files = [
        make_file("../../../passwd", MediaFileKind.SOURCE, folder_id, "sources/a"),
        make_file("/absolute.wav", MediaFileKind.SOURCE, None, "sources/b"),
        make_file("..", MediaFileKind.SOURCE, None, "sources/c"),
    ]

    entries = build_entries("../../root", folders, files)

    for entry in entries:
        assert not entry.path.startswith("/")
        assert ".." not in entry.path.split("/")
        assert "\\" not in entry.path


def test_duplicate_names_are_made_unique() -> None:
    files = [
        make_file("tone.wav", MediaFileKind.SOURCE, None, "sources/a"),
        make_file("tone.wav", MediaFileKind.SOURCE, None, "sources/b"),
        make_file("tone.wav", MediaFileKind.SOURCE, None, "sources/c"),
    ]

    entries = build_entries("Clips", [], files)

    assert [entry.path for entry in entries] == [
        "Clips/tone.wav",
        "Clips/tone (2).wav",
        "Clips/tone (3).wav",
    ]


async def test_stream_archive_skips_missing_objects(storage: LocalStorage) -> None:
    await storage.save("sources/present.wav", b"audio bytes")
    entries = build_entries(
        "Clips",
        [],
        [
            make_file("present.wav", MediaFileKind.SOURCE, None, "sources/present.wav"),
            make_file("gone.wav", MediaFileKind.SOURCE, None, "sources/gone.wav"),
        ],
    )

    payload = b"".join([chunk async for chunk in stream_archive(storage, entries)])

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert archive.namelist() == ["Clips/present.wav"]
        assert archive.read("Clips/present.wav") == b"audio bytes"


async def test_stream_archive_of_an_empty_workspace_is_still_valid(storage: LocalStorage) -> None:
    payload = b"".join([chunk async for chunk in stream_archive(storage, [])])

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert archive.namelist() == []


@requires_ffmpeg
async def test_workspace_zip_preserves_folders_and_outputs(
    client: AsyncClient, sample_wav: Path
) -> None:
    await client.post(SESSIONS)
    ws = (await client.post(BASE, json={"name": "Holiday clips"})).json()["id"]
    folder = (await client.post(f"{BASE}/{ws}/folders", json={"name": "Raw"})).json()
    nested = (
        await client.post(f"{BASE}/{ws}/folders", json={"name": "2026", "parent_id": folder["id"]})
    ).json()
    await client.post(
        f"{BASE}/{ws}/files",
        files=[("files", ("tone.wav", sample_wav.read_bytes(), "application/octet-stream"))],
        data={"folder_id": nested["id"]},
    )
    detail = (await client.get(f"{BASE}/{ws}")).json()
    source_id = detail["files"][0]["id"]
    await client.post(
        f"{BASE}/{ws}/conversions", json={"items": [{"file_id": source_id, "target_format": "mp3"}]}
    )

    response = await client.get(f"{BASE}/{ws}/download")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="Holiday_clips.zip"' in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.namelist()) == [
            "Holiday_clips/Raw/2026/converted/tone.mp3",
            "Holiday_clips/Raw/2026/tone.wav",
        ]
        assert archive.read("Holiday_clips/Raw/2026/tone.wav") == sample_wav.read_bytes()
        assert archive.testzip() is None


@requires_ffmpeg
async def test_workspace_zip_never_exposes_storage_keys(
    client: AsyncClient, sample_wav: Path
) -> None:
    await client.post(SESSIONS)
    ws = (await client.post(BASE, json={"name": "Clips"})).json()["id"]
    await client.post(
        f"{BASE}/{ws}/files",
        files=[("files", ("tone.wav", sample_wav.read_bytes(), "application/octet-stream"))],
    )

    response = await client.get(f"{BASE}/{ws}/download")

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        for name in archive.namelist():
            assert not name.startswith("sources/")
            assert not name.startswith("outputs/")


async def test_zip_requires_workspace_ownership(client: AsyncClient) -> None:
    await client.post(SESSIONS)

    response = await client.get(f"{BASE}/{uuid.uuid4()}/download")

    assert response.status_code == 404

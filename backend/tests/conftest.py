import os
import shutil
import subprocess
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# set before importing app, which builds the engine from settings at import time
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.core.config import Settings, get_settings
from app.main import create_app
from app.models import Base
from app.storage import LocalStorage, ScratchSpace, get_scratch, get_storage
from app.worker import ConversionWorker
from tests.storage_helpers import PresigningStorage

BASE_URL = "http://mediaflow.test"
# unsafe requests are origin-checked, exactly as a browser would send them
BROWSER_HEADERS = {"Origin": BASE_URL}

FFMPEG_AVAILABLE = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
requires_ffmpeg = pytest.mark.skipif(FFMPEG_AVAILABLE is False, reason="ffmpeg is not installed")


def requires_tool(*names: str):
    missing = [name for name in names if shutil.which(name) is None]
    return pytest.mark.skipif(bool(missing), reason=f"{', '.join(missing)} is not installed")


requires_imagemagick = requires_tool("magick")
requires_libreoffice = requires_tool("soffice")
requires_pandoc = requires_tool("pandoc")
requires_sevenzip = requires_tool("7z")


def _make_engine(database_path: Path):
    # a real file with WAL lets concurrent conversions use separate connections
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{database_path}", connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _configure(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    return engine


async def _create_schema(engine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    # the suite drives remote behaviour through storage doubles, never the ambient backend setting
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path / "media"))
    monkeypatch.setenv("LOCAL_SCRATCH_ROOT", str(tmp_path / "scratch"))
    get_settings.cache_clear()
    get_storage.cache_clear()
    get_scratch.cache_clear()
    yield get_settings()
    get_settings.cache_clear()
    get_storage.cache_clear()
    get_scratch.cache_clear()


@pytest.fixture
def scratch(settings: Settings) -> ScratchSpace:
    space = get_scratch()
    space.prepare()
    return space


@pytest.fixture
async def app(settings: Settings, tmp_path: Path):
    engine = _make_engine(tmp_path / "test.db")
    await _create_schema(engine)
    application = create_app()
    application.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    yield application
    await engine.dispose()


@pytest.fixture
def remote_app(app):
    app.state.storage = PresigningStorage(app.state.storage)
    return app


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    class WorkerClient(AsyncClient):
        async def request(self, method, url, **kwargs):
            response = await super().request(method, url, **kwargs)
            if (
                method.upper() == "POST"
                and "/conversions" in str(url)
                and response.status_code == 202
            ):
                worker = ConversionWorker(
                    app.state.session_factory,
                    app.state.storage,
                    getattr(app.state, "worker_settings", get_settings()),
                    worker_id="test-worker",
                    scratch=app.state.scratch,
                )
                await worker.run(once=True)
            return response

    app.state.worker_settings = get_settings()
    async with WorkerClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    ) as async_client:
        yield async_client


@pytest.fixture
async def no_worker_client(app) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, headers=BROWSER_HEADERS
    ) as async_client:
        yield async_client


@pytest.fixture
async def db_session(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = _make_engine(tmp_path / "unit.db")
    await _create_schema(engine)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    local = LocalStorage(tmp_path / "media")
    local.ensure_root()
    return local


def _generate(path: Path, args: list[str]) -> Path:
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, str(path)],
        check=True,
        capture_output=True,
    )
    return path


@pytest.fixture(scope="session")
def sample_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("media") / "tone sample.wav"
    return _generate(
        target,
        ["-f", "lavfi", "-i", "sine=frequency=440:duration=0.4", "-ac", "1", "-ar", "8000"],
    )


@pytest.fixture(scope="session")
def sample_mp4(tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("media") / "clip.mp4"
    return _generate(
        target,
        [
            "-f", "lavfi", "-i", "testsrc=size=64x48:rate=5:duration=0.4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=0.4",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest",
        ],
    )  # fmt: skip

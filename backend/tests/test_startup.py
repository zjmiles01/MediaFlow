import os
import time

from fastapi import FastAPI

from app.storage import get_scratch, get_storage


async def test_lifespan_prepares_storage_and_scratch_roots(app: FastAPI) -> None:
    root = get_storage().root
    scratch_root = get_scratch().root

    assert not root.exists()
    assert not scratch_root.exists()
    async with app.router.lifespan_context(app):
        assert root.is_dir()
        assert scratch_root.is_dir()


async def test_lifespan_removes_stale_scratch_entries(app: FastAPI) -> None:
    scratch_root = get_scratch().root
    scratch_root.mkdir(parents=True)
    stale = scratch_root / "abandoned"
    stale.mkdir()
    os.utime(stale, (time.time() - 86400, time.time() - 86400))

    async with app.router.lifespan_context(app):
        assert not stale.exists()


def test_cors_middleware_is_configured(app: FastAPI) -> None:
    middleware = {entry.cls.__name__ for entry in app.user_middleware}

    assert "CORSMiddleware" in middleware

import asyncio
import sys

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings

TIMEOUT_SECONDS = 60
RETRY_DELAY_SECONDS = 1.0


async def wait_for_database() -> int:
    engine = create_async_engine(get_settings().database_url)
    deadline = asyncio.get_running_loop().time() + TIMEOUT_SECONDS
    last_error: Exception | None = None
    try:
        while asyncio.get_running_loop().time() < deadline:
            try:
                async with engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                return 0
            except (SQLAlchemyError, OSError) as exc:
                last_error = exc
                await asyncio.sleep(RETRY_DELAY_SECONDS)
    finally:
        await engine.dispose()
    print(f"database not reachable after {TIMEOUT_SECONDS}s: {last_error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(wait_for_database()))

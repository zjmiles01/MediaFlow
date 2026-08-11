import asyncio
import logging
import os
import shutil
import signal
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings
from app.core.errors import ConversionFailedError, ConversionTimeoutError
from app.media.ffmpeg import ConversionCancelledError
from app.media.registry import ConversionSpec

logger = logging.getLogger(__name__)

ERROR_TAIL_CHARS = 2000
MAX_STDOUT_CHARS = 1024 * 1024
CANCEL_POLL_SECONDS = 0.5

ProgressCallback = Callable[[float | None], Awaitable[None]]
CancelCallback = Callable[[], Awaitable[bool]]


@dataclass(frozen=True, slots=True)
class ConversionContext:
    settings: Settings
    spec: ConversionSpec
    source: Path
    target: Path
    workdir: Path
    duration_seconds: float | None
    on_progress: ProgressCallback
    is_cancel_requested: CancelCallback


Converter = Callable[[ConversionContext], Awaitable[None]]


async def run_tool(
    args: list[str],
    context: ConversionContext,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> str:
    """Run one converter process, honouring cancellation and the timeout, and return its stdout."""
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            env={**os.environ, **env} if env else None,
            # converters such as LibreOffice fork helpers, so the whole group is stopped together
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        raise ConversionFailedError(detail=f"executable not found: {args[0]}") from exc

    grace = context.settings.ffmpeg_cancel_grace_seconds
    output = asyncio.create_task(process.communicate())
    deadline = asyncio.get_running_loop().time() + context.settings.conversion_timeout_seconds
    try:
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                await terminate_group(process, grace)
                raise ConversionTimeoutError
            if await context.is_cancel_requested():
                await terminate_group(process, grace)
                raise ConversionCancelledError
            done, _ = await asyncio.wait({output}, timeout=min(CANCEL_POLL_SECONDS, remaining))
            if done:
                break
    except BaseException:
        await terminate_group(process, grace)
        output.cancel()
        raise

    stdout, stderr = await output
    if process.returncode != 0:
        details = stderr.decode("utf-8", "replace")[-ERROR_TAIL_CHARS:]
        logger.warning("%s exited with %s: %s", args[0], process.returncode, details)
        raise ConversionFailedError(
            f"The file could not be converted to {context.spec.target.label}.", detail=details
        )
    return stdout.decode("utf-8", "replace")[:MAX_STDOUT_CHARS]


def source_with_extension(context: ConversionContext) -> Path:
    """Present the source under a name matching its detected format.

    LibreOffice and Pandoc pick importers from the file name, and a stored object is named after
    a storage key rather than the upload, so give them a scratch alias when the suffix differs.
    """
    extension = context.spec.source.extensions[0]
    if context.source.name.lower().endswith(extension):
        return context.source
    alias = context.workdir / f"source{extension}"
    if not alias.exists():
        try:
            alias.symlink_to(context.source)
        except OSError:
            shutil.copyfile(context.source, alias)
    return alias


async def terminate_group(process: asyncio.subprocess.Process, grace_seconds: float) -> None:
    if process.returncode is not None:
        return
    _signal_group(process, signal.SIGTERM)
    try:
        await asyncio.wait_for(process.wait(), timeout=grace_seconds)
    except TimeoutError:
        _signal_group(process, signal.SIGKILL)
        await process.wait()


def _signal_group(process: asyncio.subprocess.Process, number: int) -> None:
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(os.getpgid(process.pid), number)


def require_output(context: ConversionContext, produced: Path | None = None) -> None:
    path = produced or context.target
    if not path.is_file() or path.stat().st_size == 0:
        raise ConversionFailedError(
            f"The file could not be converted to {context.spec.target.label}.",
            detail=f"{context.spec.engine} produced no output",
        )
    if produced is not None and produced != context.target:
        produced.replace(context.target)

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings
from app.core.errors import (
    ConversionFailedError,
    ConversionTimeoutError,
    InvalidMediaError,
    ProbeFailedError,
    UnsupportedInputFormatError,
)
from app.media.registry import FfmpegOptions, InputFormat, find_input_formats
from app.models.enums import MediaType

logger = logging.getLogger(__name__)

ERROR_TAIL_CHARS = 2000


@dataclass(frozen=True, slots=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


@dataclass(frozen=True, slots=True)
class ProbeResult:
    input_format: InputFormat
    media_type: MediaType
    duration_seconds: float | None


async def run_command(args: list[str], timeout: float) -> CommandResult:
    try:
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except FileNotFoundError as exc:
        raise ConversionFailedError(detail=f"executable not found: {args[0]}") from exc

    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.CancelledError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    except TimeoutError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise ConversionTimeoutError(detail=f"{args[0]} exceeded {timeout}s") from None

    return CommandResult(
        returncode=process.returncode or 0,
        stdout=stdout.decode("utf-8", "replace"),
        stderr=stderr.decode("utf-8", "replace"),
    )


def build_probe_args(settings: Settings, source: Path) -> list[str]:
    return [
        settings.ffprobe_path,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-i",
        str(source),
    ]


def build_convert_args(
    settings: Settings, source: Path, target: Path, options: FfmpegOptions
) -> list[str]:
    return [
        settings.ffmpeg_path,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        *options.args,
        "-f",
        options.muxer,
        "-progress",
        "pipe:1",
        "-nostats",
        str(target),
    ]


def _media_type_from_streams(streams: list[dict]) -> MediaType | None:
    has_audio = False
    for stream in streams:
        codec_type = stream.get("codec_type")
        if codec_type == "video" and not stream.get("disposition", {}).get("attached_pic"):
            return MediaType.VIDEO
        has_audio = has_audio or codec_type == "audio"
    return MediaType.AUDIO if has_audio else None


def _select_input_format(
    probe_names: set[str], media_type: MediaType, extension: str
) -> InputFormat:
    candidates = find_input_formats(probe_names=probe_names, media_type=media_type)
    if not candidates:
        raise UnsupportedInputFormatError(
            f"Files of type {'/'.join(sorted(probe_names))} are not supported."
        )
    for candidate in candidates:
        if extension in candidate.extensions:
            return candidate
    return candidates[0]


async def probe_media(settings: Settings, source: Path, *, original_name: str) -> ProbeResult:
    result = await run_command(
        build_probe_args(settings, source), timeout=settings.probe_timeout_seconds
    )
    if not result.ok:
        logger.warning("ffprobe failed for %s: %s", source.name, result.stderr[-ERROR_TAIL_CHARS:])
        raise ProbeFailedError

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ProbeFailedError from exc

    probe_names = {
        name.strip() for name in payload.get("format", {}).get("format_name", "").split(",")
    }
    media_type = _media_type_from_streams(payload.get("streams", []))
    if not probe_names or media_type is None:
        raise InvalidMediaError("The file does not contain any audio or video.")

    duration = payload.get("format", {}).get("duration")
    return ProbeResult(
        input_format=_select_input_format(
            probe_names, media_type, Path(original_name).suffix.lower()
        ),
        media_type=media_type,
        duration_seconds=float(duration) if duration else None,
    )


ProgressCallback = Callable[[float | None], Awaitable[None]]
CancelCallback = Callable[[], Awaitable[bool]]


class ConversionCancelledError(Exception):
    pass


async def convert_media_with_progress(
    settings: Settings,
    source: Path,
    target: Path,
    options: FfmpegOptions,
    *,
    label: str,
    duration_seconds: float | None,
    on_progress: ProgressCallback,
    is_cancel_requested: CancelCallback,
) -> None:
    args = build_convert_args(settings, source, target, options)
    try:
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except FileNotFoundError as exc:
        raise ConversionFailedError(detail=f"executable not found: {args[0]}") from exc

    assert process.stdout is not None
    assert process.stderr is not None
    stderr_task = asyncio.create_task(process.stderr.read())
    stderr = ""
    try:
        deadline = asyncio.get_running_loop().time() + settings.conversion_timeout_seconds
        while process.returncode is None:
            if await is_cancel_requested():
                await terminate_process(process, settings.ffmpeg_cancel_grace_seconds)
                raise ConversionCancelledError
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                await terminate_process(process, settings.ffmpeg_cancel_grace_seconds)
                raise ConversionTimeoutError
            try:
                line = await asyncio.wait_for(
                    process.stdout.readline(), timeout=min(0.5, remaining)
                )
            except TimeoutError:
                continue
            if not line:
                break
            key, separator, value = line.decode("utf-8", "replace").strip().partition("=")
            if separator and key in {"out_time_us", "out_time_ms"}:
                await on_progress(_progress_percent(value, duration_seconds))
        returncode = await process.wait()
    except BaseException:
        await terminate_process(process, settings.ffmpeg_cancel_grace_seconds)
        raise
    finally:
        stderr = (await stderr_task).decode("utf-8", "replace")

    if returncode != 0:
        logger.warning("ffmpeg failed converting to %s: %s", label, stderr[-ERROR_TAIL_CHARS:])
        raise ConversionFailedError(
            f"The file could not be converted to {label}.", detail=stderr[-ERROR_TAIL_CHARS:]
        )
    if not target.is_file() or target.stat().st_size == 0:
        raise ConversionFailedError(detail="ffmpeg produced no output")


def _progress_percent(value: str, duration_seconds: float | None) -> float | None:
    if not duration_seconds or duration_seconds <= 0:
        return None
    try:
        processed_seconds = int(value) / 1_000_000
    except ValueError:
        return None
    return min(99.0, max(0.0, processed_seconds / duration_seconds * 100))


async def terminate_process(process: asyncio.subprocess.Process, grace_seconds: float) -> None:
    if process.returncode is not None:
        return
    with suppress(ProcessLookupError):
        process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=grace_seconds)
    except TimeoutError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()

import time
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.errors import ConversionFailedError, ConversionTimeoutError, ProbeFailedError
from app.media.ffmpeg import build_convert_args, build_probe_args, probe_media, run_command
from app.media.filenames import build_output_filename, sanitize_stem
from app.media.registry import resolve_conversion
from app.models.enums import MediaType
from tests.conftest import requires_ffmpeg


@pytest.mark.parametrize(
    ("original", "expected"),
    [
        ("holiday clip.MOV", "holiday_clip"),
        ("../../etc/passwd", "passwd"),
        ("/absolute/path/movie.mp4", "movie"),
        ("C:\\Users\\me\\video.avi", "video"),
        ("réservé.mp3", "reserve"),
        ("...", "media"),
        ("", "media"),
        ("....hidden.mp3", "hidden"),
        ("a" * 200 + ".wav", "a" * 80),
        ("my$$$file!!!.wav", "my_file"),
        ("emoji-🎬-clip.mkv", "emoji_clip"),
    ],
)
def test_sanitize_stem(original: str, expected: str) -> None:
    assert sanitize_stem(original) == expected


def test_build_output_filename_uses_target_extension() -> None:
    assert build_output_filename("holiday clip.mov", "mp4") == "holiday_clip.mp4"


def test_probe_args_do_not_use_a_shell_string() -> None:
    args = build_probe_args(Settings(), Path("/tmp/in put.mov"))

    assert args[0] == "ffprobe"
    assert "/tmp/in put.mov" in args
    assert all(isinstance(arg, str) for arg in args)


def test_convert_args_come_from_the_registry() -> None:
    options = resolve_conversion("wav", "mp3").options

    args = build_convert_args(Settings(), Path("/tmp/a.wav"), Path("/tmp/b.mp3"), options)

    assert args[0] == "ffmpeg"
    assert args[-1] == "/tmp/b.mp3"
    assert args[args.index("-i") + 1] == "/tmp/a.wav"
    assert args[args.index("-f") + 1] == "mp3"
    assert set(options.args).issubset(args)


def test_convert_args_use_the_registry_muxer_not_the_extension() -> None:
    options = resolve_conversion("wav", "m4a").options

    args = build_convert_args(Settings(), Path("a.wav"), Path("b.m4a"), options)

    assert args[args.index("-f") + 1] == "ipod"


async def test_run_command_reports_failure() -> None:
    result = await run_command(["sh", "-c", "exit 3"], timeout=10)

    assert result.ok is False
    assert result.returncode == 3


async def test_run_command_enforces_the_timeout() -> None:
    started = time.monotonic()

    with pytest.raises(ConversionTimeoutError):
        await run_command(["sleep", "10"], timeout=0.2)

    assert time.monotonic() - started < 5


@requires_ffmpeg
async def test_probe_detects_audio(settings: Settings, sample_wav: Path) -> None:
    result = await probe_media(settings, sample_wav, original_name=sample_wav.name)

    assert result.input_format.name == "wav"
    assert result.media_type is MediaType.AUDIO
    assert result.duration_seconds is not None


@requires_ffmpeg
async def test_probe_detects_video(settings: Settings, sample_mp4: Path) -> None:
    result = await probe_media(settings, sample_mp4, original_name=sample_mp4.name)

    assert result.input_format.name == "mp4"
    assert result.media_type is MediaType.VIDEO


@requires_ffmpeg
async def test_probe_rejects_non_media(settings: Settings, tmp_path: Path) -> None:
    fake = tmp_path / "not-media.mp4"
    fake.write_text("this is definitely not a video")

    with pytest.raises(ProbeFailedError):
        await probe_media(settings, fake, original_name=fake.name)


@requires_ffmpeg
async def test_probe_ignores_the_claimed_extension(settings: Settings, sample_wav: Path) -> None:
    disguised = sample_wav.parent / "pretending.mp4"
    disguised.write_bytes(sample_wav.read_bytes())

    result = await probe_media(settings, disguised, original_name=disguised.name)

    assert result.input_format.name == "wav"
    assert result.media_type is MediaType.AUDIO


async def test_missing_ffprobe_is_a_server_error(settings: Settings, tmp_path: Path) -> None:
    broken = settings.model_copy(update={"ffprobe_path": "ffprobe-does-not-exist"})
    source = tmp_path / "a.wav"
    source.write_bytes(b"0")

    with pytest.raises(ConversionFailedError):
        await probe_media(broken, source, original_name="a.wav")

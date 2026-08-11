"""Small generated fixtures, so the suite never carries binary files."""

import gzip
import io
import struct
import tarfile
import zipfile
import zlib

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def png_bytes(
    width: int = 8, height: int = 8, colour: tuple[int, int, int] = (200, 40, 90)
) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        payload = tag + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload))

    scanlines = b"".join(b"\x00" + bytes(colour) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(scanlines))
        + chunk(b"IEND", b"")
    )


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


def ooxml_bytes(prefix: str) -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<Types/>", f"{prefix}/document.xml": b"<x/>"})


def opendocument_bytes(mimetype: bytes) -> bytes:
    return zip_bytes({"mimetype": mimetype, "content.xml": b"<x/>"})


def ole2_bytes(stream: str) -> bytes:
    return OLE2_MAGIC + b"\x00" * 48 + stream.encode("utf-16-le") + b"\x00" * 64


def tar_bytes(entries: dict[str, bytes], *, compressed: bool = False) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz" if compressed else "w") as archive:
        for name, payload in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def tar_with_member(info: tarfile.TarInfo, payload: bytes = b"") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        if info.isreg():
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
        else:
            archive.addfile(info)
    return buffer.getvalue()


def gzip_bytes(payload: bytes, *, filename: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(filename=filename or "", fileobj=buffer, mode="wb", mtime=0) as handle:
        handle.write(payload)
    return buffer.getvalue()


MARKDOWN = "# MediaFlow\n\nA paragraph with *emphasis*.\n\n- one\n- two\n"
PLAIN_TEXT = "MediaFlow keeps this document simple.\nSecond line.\n"
CSV = "name,qty,price\nwidget,3,4.50\ngizmo,7,1.25\n"
HTML = "<html><head><title>t</title></head><body><h1>Heading</h1><p>Body</p></body></html>\n"

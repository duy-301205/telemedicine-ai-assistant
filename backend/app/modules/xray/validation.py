import hashlib
import re
from dataclasses import dataclass
from io import BytesIO
from typing import BinaryIO

from PIL import Image, ImageFile, ImageOps, PngImagePlugin, UnidentifiedImageError
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from app.modules.xray.config import (
    MAX_IMAGE_EDGE,
    MAX_IMAGE_PIXELS,
    MAX_PNG_METADATA_BYTES,
    MAX_PNG_METADATA_CHUNK_BYTES,
    MAX_SOURCE_BYTES,
    MAX_STORED_BYTES,
)

PngImagePlugin.MAX_TEXT_CHUNK = MAX_PNG_METADATA_CHUNK_BYTES
PngImagePlugin.MAX_TEXT_MEMORY = MAX_PNG_METADATA_BYTES
ImageFile.LOAD_TRUNCATED_IMAGES = False

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def upload_headers(headers: Headers) -> None:
    if headers.getlist("x-xray-pa") != ["true"]:
        raise HTTPException(400, "XRAY_PA_CONFIRMATION_REQUIRED")
    types = headers.getlist("content-type")
    encoding = headers.getlist("content-encoding")
    if len(types) != 1 or types[0].strip().lower() != "application/octet-stream":
        raise HTTPException(415, "UNSUPPORTED_MEDIA_TYPE")
    if encoding and (len(encoding) != 1 or encoding[0].strip().lower() != "identity"):
        raise HTTPException(415, "UNSUPPORTED_MEDIA_TYPE")
    lengths = headers.getlist("content-length")
    if lengths:
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0]):
            raise HTTPException(400, "INVALID_XRAY_UPLOAD_REQUEST")
        length = lengths[0].lstrip("0") or "0"
        if len(length) > len(str(MAX_SOURCE_BYTES)) or int(length) > MAX_SOURCE_BYTES:
            raise HTTPException(413, "XRAY_BODY_TOO_LARGE")


@dataclass(frozen=True, slots=True)
class NormalizedImage:
    source_media_type: str
    source_size_bytes: int
    source_sha256: str
    source_orientation: int
    width: int
    height: int
    stored_size_bytes: int
    stored_sha256: str


class _BoundedPngWriter:
    def __init__(self, target: BinaryIO):
        self.target = target
        self.size = 0
        self.digest = hashlib.sha256()

    def write(self, data: bytes) -> int:
        if self.size + len(data) > MAX_STORED_BYTES:
            raise HTTPException(422, "INVALID_XRAY_IMAGE")
        written = self.target.write(data)
        if written != len(data):
            raise OSError("Incomplete staging write")
        self.size += written
        self.digest.update(data)
        return written

    def flush(self) -> None:
        self.target.flush()


def _check_png(data: bytes) -> None:
    offset = len(PNG_SIGNATURE)
    if len(data) < 33 or data[8:16] != b"\0\0\0\x0dIHDR":
        raise HTTPException(422, "INVALID_XRAY_IMAGE")
    # Pillow would reduce 16-bit color PNG to 8-bit in its RGB modes.
    if data[24] == 16 and data[25] != 0:
        raise HTTPException(415, "UNSUPPORTED_XRAY_FORMAT")
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        tag = data[offset + 4 : offset + 8]
        offset += length + 12
        if offset > len(data):
            break
        if tag == b"acTL":
            raise HTTPException(415, "UNSUPPORTED_XRAY_FORMAT")
        if tag == b"IEND" and length == 0:
            return
    raise HTTPException(422, "INVALID_XRAY_IMAGE")


def _check_image(image: Image.Image) -> None:
    width, height = image.size
    if max(width, height) > MAX_IMAGE_EDGE or width * height > MAX_IMAGE_PIXELS:
        raise HTTPException(422, "XRAY_PIXEL_LIMIT")
    if getattr(image, "n_frames", 1) != 1:
        raise HTTPException(415, "UNSUPPORTED_XRAY_FORMAT")


def normalize(data: bytes, source_hash: str, target: BinaryIO) -> NormalizedImage:
    if len(data) > MAX_SOURCE_BYTES:
        raise HTTPException(413, "XRAY_BODY_TOO_LARGE")
    if not data:
        raise HTTPException(422, "INVALID_XRAY_IMAGE")
    if data.startswith(PNG_SIGNATURE):
        _check_png(data)
        format_name, mime = "PNG", "image/png"
    elif data.startswith(b"\xff\xd8"):
        format_name, mime = "JPEG", "image/jpeg"
    else:
        raise HTTPException(415, "UNSUPPORTED_XRAY_FORMAT")

    try:
        with Image.open(BytesIO(data), formats=[format_name]) as probe:
            _check_image(probe)
            probe.verify()
        with Image.open(BytesIO(data), formats=[format_name]) as image:
            _check_image(image)
            orientation = image.getexif().get(274, 1)
            if type(orientation) is not int or not 1 <= orientation <= 8:
                raise HTTPException(422, "INVALID_XRAY_IMAGE")
            image.load()
            ImageOps.exif_transpose(image, in_place=True)
            if image.mode in {"P", "1", "LA"}:
                with image.convert("RGBA") as converted:
                    return _encode(
                        converted, target, mime, data, source_hash, orientation
                    )
            if image.mode not in {"L", "I;16", "RGB", "RGBA"}:
                raise HTTPException(415, "UNSUPPORTED_XRAY_FORMAT")
            return _encode(image, target, mime, data, source_hash, orientation)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, "XRAY_PIXEL_LIMIT") from None
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        EOFError,
        OverflowError,
    ):
        raise HTTPException(422, "INVALID_XRAY_IMAGE") from None


def _encode(image, target, mime, data, source_hash, orientation) -> NormalizedImage:
    # A transparent color key affects rendering and contains no source metadata.
    transparency = (
        image.info.get("transparency") if image.mode in {"L", "I;16", "RGB"} else None
    )
    image.info.clear()
    options = {} if transparency is None else {"transparency": transparency}
    output = _BoundedPngWriter(target)
    try:
        image.save(output, "PNG", **options)
    except OSError:
        raise HTTPException(503, "STORAGE_UNAVAILABLE") from None
    return NormalizedImage(
        mime,
        len(data),
        source_hash,
        orientation,
        image.width,
        image.height,
        output.size,
        output.digest.hexdigest(),
    )

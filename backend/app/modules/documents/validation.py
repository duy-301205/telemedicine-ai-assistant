import hashlib
import io
import logging
import math
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import unquote

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from app.modules.documents.storage import MAX_PDF_BYTES

_BAD_ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")
# Parser diagnostics can contain document bytes. The HTTP layer reports safe codes.
_parser_logger = logging.getLogger("pypdf")
_parser_logger.addHandler(logging.NullHandler())
_parser_logger.propagate = False


@dataclass(frozen=True, slots=True)
class ValidatedPdf:
    size_bytes: int
    page_count: int
    content_sha256: str


def upload_headers(headers: Headers) -> str:
    content_types = headers.getlist("content-type")
    encoding = headers.getlist("content-encoding")
    if (
        len(content_types) != 1
        or content_types[0].split(";", 1)[0].strip().lower() != "application/pdf"
        or (encoding and [item.strip().lower() for item in encoding] != ["identity"])
    ):
        raise HTTPException(415, detail="UNSUPPORTED_MEDIA_TYPE")
    lengths = headers.getlist("content-length")
    if lengths:
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0]):
            raise HTTPException(400, detail="VALIDATION_ERROR")
        digits = lengths[0].lstrip("0") or "0"
        if len(digits) > len(str(MAX_PDF_BYTES)) or int(digits) > MAX_PDF_BYTES:
            raise HTTPException(413, detail="PDF_TOO_LARGE")
    names = headers.getlist("x-original-filename")
    if (
        len(names) != 1
        or not 1 <= len(names[0]) <= 3060
        or _BAD_ESCAPE.search(names[0])
    ):
        raise HTTPException(400, detail="INVALID_FILENAME")
    try:
        names[0].encode("ascii")
        name = unquote(names[0], encoding="utf-8", errors="strict")
    except UnicodeError:
        raise HTTPException(400, detail="INVALID_FILENAME") from None
    if (
        not 1 <= len(name) <= 255
        or not name.strip()
        or name in {".", ".."}
        or any(
            char in "/\\" or unicodedata.category(char) in {"Cc", "Cf"} for char in name
        )
    ):
        raise HTTPException(400, detail="INVALID_FILENAME")
    return name


def validate_pdf(content: bytes) -> ValidatedPdf:
    if len(content) > MAX_PDF_BYTES:
        raise HTTPException(413, detail="PDF_TOO_LARGE")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(422, detail="INVALID_PDF")
    try:
        with PdfReader(io.BytesIO(content), strict=True) as reader:
            if reader.is_encrypted:
                raise HTTPException(422, detail="ENCRYPTED_PDF")
            page_count = len(reader.pages)
            if not 1 <= page_count <= 2:
                raise HTTPException(422, detail="INVALID_PAGE_COUNT")
            for page in reader.pages:
                for box in (page.mediabox, page.cropbox):
                    if (
                        not all(math.isfinite(float(value)) for value in box)
                        or not math.isfinite(float(box.width))
                        or not math.isfinite(float(box.height))
                        or box.width <= 0
                        or box.height <= 0
                    ):
                        raise ValueError("Invalid page dimensions")
                if page.rotation % 90 != 0:
                    raise ValueError("Invalid page rotation")
                stream = page.get_contents()
                if stream is not None:
                    stream.get_data()
    except (
        PyPdfError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        ArithmeticError,
    ):
        raise HTTPException(422, detail="INVALID_PDF") from None
    return ValidatedPdf(len(content), page_count, hashlib.sha256(content).hexdigest())

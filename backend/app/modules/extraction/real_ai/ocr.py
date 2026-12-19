"""Bounded printed Vietnamese OCR, opt-in on a host with Tesseract vie."""

import csv
import io
import os
import subprocess
import unicodedata
from itertools import groupby
from threading import BoundedSemaphore

from .document_schema import DocumentBlock, SourceSpan

_SLOT = BoundedSemaphore(1)
DPI = 200


def recognize(image):
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "vie", "--psm", "6", "tsv"],
        input=buf.getvalue(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={
            k: v
            for k, v in os.environ.items()
            if k
            in {"PATH", "TESSDATA_PREFIX", "SystemRoot", "SYSTEMROOT", "TEMP", "TMP"}
        }
        | {"OMP_THREAD_LIMIT": "1"},
        timeout=10,
        check=True,
    )
    return result.stdout.decode("utf8")


def scan_page(page, rotation, crop, remaining, rect):
    if os.environ.get("MT1_OCR") != "tesseract-vie" or not _SLOT.acquire(
        blocking=False
    ):
        raise ValueError("OCR unavailable")
    try:
        if (
            max(page.width, page.height) * DPI / 72 > 4000
            or page.width * page.height * (DPI / 72) ** 2 > 5_000_000
            or tuple(page.mediabox) != crop
        ):
            raise ValueError("Unsupported raster viewport")
        pixels = 0
        for im in page.images:
            w, h = im["srcsize"]
            pixels += w * h
            if min(w, h) <= 0 or pixels > 12_000_000:
                raise ValueError("Image limit")
        image = page.to_image(resolution=DPI, antialias=True).original
        try:
            # pdfplumber renders the original PDF rotation even for the unrotated layout copy.
            if rotation:
                original = image
                image = original.rotate(rotation, expand=True)
                original.close()
            width, height = image.size
            if (
                abs(width - page.width * DPI / 72) > 2
                or abs(height - page.height * DPI / 72) > 2
            ):
                raise ValueError("Raster scale mismatch")
            result = recognize(image)
        finally:
            image.close()
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        raise ValueError("OCR failed") from exc
    finally:
        _SLOT.release()
    return parse_words(
        result, width, height, rotation, page.page_number, remaining, rect
    )


def parse_words(result, width, height, rotation, number, remaining, rect):
    words = (
        w
        for w in csv.DictReader(
            io.StringIO(result), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        if w["level"] == "5"
    )
    blocks = []
    for _, line in groupby(
        words, key=lambda w: (w["block_num"], w["par_num"], w["line_num"])
    ):
        text = ""
        spans = []
        origins = []
        previous = 0
        for w in line:
            word = unicodedata.normalize("NFC", w["text"].strip())
            if not word or not 0 <= float(w["conf"]) <= 100:
                raise ValueError("Unreadable OCR")
            x, y, dx, dy = (int(w[k]) for k in ("left", "top", "width", "height"))
            if x < previous:
                raise ValueError("Ambiguous reading order")
            previous = x
            box = rect(
                {"x0": x, "top": y, "x1": x + dx, "bottom": y + dy},
                (0, 0, width, height),
                rotation,
            )
            i = len(spans)
            if i:
                text += " "
                origins.append((i, i))
            spans.append(SourceSpan(len(text), len(text) + len(word), box))
            text += word
            origins.extend([(i, i + 1)] * len(word))
            remaining -= len(word) + 1
            if remaining < 0:
                raise ValueError("OCR text limit")
        blocks.append(
            DocumentBlock(
                f"P{number}-B{len(blocks) + 1:03}",
                number,
                "line",
                text,
                text,
                tuple(spans),
                tuple(origins),
                None,
                len(blocks) + 1,
                source_type="ocr",
            )
        )
    if not blocks or not any(ch.isalpha() for b in blocks for ch in b.text):
        raise ValueError("No OCR text")
    return tuple(blocks)

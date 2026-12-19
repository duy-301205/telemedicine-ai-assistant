"""Rebuild pinned synthetic OCR samples or assess the local Tesseract TSV files."""

import argparse
import csv
import io
import json
from math import ceil
from pathlib import Path

import pdfplumber
from PIL import Image, ImageChops, ImageDraw
from prepare_dev import CASES, build

FOLDER = Path(__file__).resolve().parents[1] / "experiments/ocr-fr14"
LANG_SAMPLES = (1, 5, 8, 13, 14, 16, 18, 20, 21, 22, 23, 24)


def render():
    FOLDER.mkdir(exist_ok=True)
    for n in LANG_SAMPLES:
        case = CASES[n - 1]
        raw = build(n, *case)[0]
        if (
            raw
            != (
                FOLDER.parents[1] / f"datasets/development/mt1-24/DEV{n:03}.pdf"
            ).read_bytes()
        ):
            raise ValueError("Synthetic mismatch")
        with pdfplumber.open(io.BytesIO(raw)) as doc:
            for dpi in (200, 300):
                path = FOLDER / f"{n}-{dpi}.txt"
                path.write_text(
                    case[1][-1] if case[0] == "hybrid" else " ".join(case[1]),
                    encoding="utf8",
                )
                doc.pages[-1].to_image(resolution=dpi, antialias=True).original.save(
                    path.with_suffix(".png")
                )


def check():
    src = (FOLDER / "results.jsonl").read_bytes()
    results = [
        json.loads(line)
        for line in src.decode(
            "utf16" if src.startswith(b"\xff\xfe") else "utf8"
        ).splitlines()
    ]
    for dpi in ("200", "300"):
        rows = [row for row in results if row[0].endswith("-" + dpi)]
        if {row[0] for row in rows} != {f"{n}-{dpi}" for n in LANG_SAMPLES} or len(
            rows
        ) != 12:
            raise ValueError("Incomplete run")
        hits = count = covered = ink = 0
        for row in rows:
            path = FOLDER / row[0]
            with Image.open(path.with_suffix(".png")) as image:
                black = image.convert("L").point(lambda v: 255 if v < 128 else 0)
                mask = Image.new("L", image.size)
                draw = ImageDraw.Draw(mask)
                with path.with_suffix(".tsv").open(encoding="utf8") as f:
                    for word in csv.DictReader(
                        f, delimiter="\t", quoting=csv.QUOTE_NONE
                    ):
                        if word["level"] != "5":
                            continue
                        x, y, w, h = (
                            int(word[k]) for k in ("left", "top", "width", "height")
                        )
                        count += 1
                        hits += bool(
                            0 <= x < x + w <= image.width
                            and 0 <= y < y + h <= image.height
                            and black.crop((x, y, x + w, y + h)).getbbox()
                        )
                        draw.rectangle((x, y, x + w - 1, y + h - 1), fill=255)
                covered += ImageChops.multiply(mask, black).histogram()[255]
                ink += black.histogram()[255]
        times = sorted(row[6] for row in rows)
        print(
            dpi,
            [sum(row[k] for row in rows) for k in (2, 3, 4, 5)],
            hits,
            count,
            covered / ink,
            [times[ceil(len(times) * p) - 1] for p in (0.5, 0.95)],
            max(row[7] for row in rows),
            sum(row[9] for row in rows),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--render", action="store_true")
    if parser.parse_args().render:
        render()
    else:
        check()

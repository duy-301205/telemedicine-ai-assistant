"""Synthetic CPU spike. Run inside the isolated mt1-vie image with a read-only input mount."""

import csv
import io
import json
import re
import subprocess
import time
import unicodedata
from pathlib import Path


def distance(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j - 1] + (x != y)))
        prev = row
    return prev[-1]


for file in sorted(Path("/data").glob("*.txt")):
    expected = file.read_text(encoding="utf8").strip()
    start = time.perf_counter()
    p = subprocess.run(
        [
            "/usr/bin/time",
            "-f",
            "%M",
            "tesseract",
            str(file.with_suffix(".png")),
            "stdout",
            "-l",
            "vie",
            "--psm",
            "6",
            "tsv",
        ],
        capture_output=True,
        text=True,
        timeout=12,
        check=True,
    )
    file.with_suffix(".tsv").write_text(p.stdout, encoding="utf8")
    rows = [
        r
        for r in csv.DictReader(
            io.StringIO(p.stdout), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        if r["level"] == "5"
    ]
    got = unicodedata.normalize("NFC", " ".join(r["text"] for r in rows))
    print(
        json.dumps(
            [
                file.stem,
                got,
                distance(expected, got),
                len(expected),
                distance(expected.split(), got.split()),
                len(expected.split()),
                round((time.perf_counter() - start) * 1000),
                int(p.stderr.splitlines()[-1]),
                len(rows),
                re.findall(r"\d+|mg", expected) == re.findall(r"\d+|mg", got),
            ],
            ensure_ascii=False,
        )
    )

"""Optional FreeType origin sweep on the actual OTCs, including the autohinter."""

from __future__ import annotations

import csv
import re
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from duo_otc import require

from .gothic_sweep import compile_checker

MODES = ("unhinted", "auto", "light", "native")
CUTS = (0, 96, 128, 160)
HEADER = ("face", "gid1", "gid2", "px", "dx", "dy", "cut", "before", "after")


def jobs(pair_lists, edits):
    selected = {}
    for face, (pairs, changed) in enumerate(zip(pair_lists, edits, strict=True)):
        for a, b in pairs:
            bits = int(a in changed) + 2 * int(b in changed)
            if bits:
                selected[face, a, b] = bits
    require(selected, "No pairs affected by Gothic edits")
    return dict(sorted(selected.items()))


def summarize(stream, selected, step, writer):
    version = stream.readline().strip()
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), "Missing native FreeType version")
    previous = ()
    counts = Counter()
    for record in stream:
        if record.strip() == f"complete {len(selected)}":
            require(not stream.read(), "Trailing origin data")
            break
        face, a, b, size, x, y, cut, was, now = map(int, record.split())
        key = (face, a, b, size, x, y, cut)
        require(
            (face, a, b) in selected
            and 9 <= size <= 24
            and all(-32 < t <= 32 and t % step == 0 for t in (x, y))
            and cut in CUTS
            and (was, now) in ((0, 1), (1, 0), (1, 1))
            and key > previous,
            "Unexpected or duplicate origin record",
        )
        previous = key
        band = "text" if size >= 12 else "small"
        if x == y == 0:
            counts[band, cut, "integer_before"] += was
            counts[band, cut, "integer_after"] += now
        counts[band, cut, "before"] += was
        counts[band, cut, "after"] += now
        if now and not was:
            counts[band, cut, "new"] += 1
            writer.writerow((*key, was, now))
    else:
        raise ValueError("Incomplete Gothic origin scan")

    result = {}
    for name, n in (("small", 3), ("text", 13)):
        result[name] = {
            "per_cut": n * len(selected) * (64 // step) ** 2,
            **{
                metric: [counts[name, cut, metric] for cut in CUTS]
                for metric in (
                    "before",
                    "after",
                    "new",
                    "integer_before",
                    "integer_after",
                )
            },
        }
    return version, result


def run(before, after, pair_lists, edits, out, sampling):
    step = {"full": 1, "sample": 4}[sampling]
    selected = jobs(pair_lists, edits)
    data = "".join(f"{i} {a} {b} {bits}\n" for (i, a, b), bits in selected.items())
    result = {
        "cuts": CUTS,
        "positions": (64 // step) ** 2,
        "affected": [sum(k[0] == face for k in selected) for face in (0, 1)],
    }
    with TemporaryDirectory() as tmp:
        binary = Path(tmp) / "positions"
        compile_checker(binary, source="gothic_positions.cc")
        for mode, label in enumerate(MODES):
            path = out / f"new-{label}.tsv"
            with (Path(tmp) / "ties").open("w+", encoding="ascii") as raw:
                subprocess.run(
                    [binary, before, after, str(mode), str(step)],
                    input=data,
                    text=True,
                    stdout=raw,
                    check=True,
                )
                raw.seek(0)
                with path.open("w", encoding="ascii", newline="") as log:
                    writer = csv.writer(log, delimiter="\t", lineterminator="\n")
                    writer.writerow(HEADER)
                    version, scores = summarize(raw, selected, step, writer)
            require(
                result.setdefault("freetype", version) == version, "Mixed rasterizers"
            )
            result[label] = scores
            require(
                not any(row["new"][0] for row in scores.values()),
                f"New grayscale ties in {label}",
            )
            require(not any(scores["text"]["after"]), f"Tie at 12–24 px in {label}")
            require(
                not any(scores["small"]["integer_after"]),
                f"Integer-origin tie at 9–11 px in {label}",
            )
    return result

"""Re-measure edited terminals on 512 px FreeType images of the saved OTCs.

This audit does not feed the fitter. Compare transverse ink widths at matching
depths relative to each end, excluding ambiguous cuts or missing crossings.
"""

from __future__ import annotations

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from bunsen_gothic.gothic_quality import render
from noto_parts import check, sha

from ..plates import STUDY, tsv
from .build import FILENAME
from .curves import points
from .measure import pen_width, profiles
from .verify import FONT_SHA, LEDGER_SHA

SIZE = 512
PAD = 32
BASELINE = round(0.88 * SIZE)


def new_origin(glyph, end):
    """Identify the straight cut independently of the fitting code."""
    ring = points(glyph, end.ring)
    match = []
    for j, (b, on) in enumerate(ring):
        a, previous = ring[j - 1]
        if not on or not previous:
            continue
        delta = (b - a) / end.inward
        mid = ((a + b) * 0.5 - end.tip) / end.inward
        if (
            0.47 < -delta.imag / end.unit < 1.26
            and abs(delta.real) <= 0.82 * end.unit
            and abs(mid) <= 1.22 * end.unit
            and abs(mid.imag) <= 0.4 * end.unit
        ):
            match.append(mid.real - abs(delta.real) / 2)
    return match[0] if len(match) == 1 else None


def ratio(ink, end, retreat):
    # Sample both widths normal to the original stroke, every 1/4000 em.
    # Stop at the nearest white pixels so nearby strokes do not count.
    radius = round(4.4 * end.unit)
    across = np.arange(-radius, radius + 1) * 0.25
    depths = np.array([0.75, 1.4])[:, None] * end.unit + retreat
    z = end.tip + end.inward * (depths + 1j * across)
    coords = np.stack(
        [
            z.real * SIZE / 1000 + PAD - 0.5,
            (z.imag - 880) * SIZE / 1000 + BASELINE + PAD - 0.5,
        ],
        axis=-1,
    )
    filled = cv2.remap(ink, coords.astype(np.float32), None, cv2.INTER_LINEAR) >= 128
    if not filled[:, radius].all():
        return None
    left = np.argmax(~filled[:, : radius + 1][:, ::-1], axis=1)
    right = np.argmax(~filled[:, radius:], axis=1)
    if not left.all() or not right.all():
        return None
    near, body = left + right - 1
    return near / body


def measure_face(before, after, index, rows):
    old, new = (ft.Face(str(p), index=index) for p in (before, after))
    with ExitStack() as stack:
        fonts = [
            stack.enter_context(TTFont(p, fontNumber=index, lazy=True))
            for p in (before, after)
        ]
        for row in rows:
            if not row["tips"]:
                continue
            gid = int(row["gid"])
            a, b = (f["glyf"][f.getGlyphName(gid)] for f in fonts)
            inks = [
                render(f, gid, SIZE, pad=PAD, baseline=BASELINE) for f in (old, new)
            ]
            ends = profiles(a, pen_width(old, gid))
            for xy in row["tips"].split():
                tip = complex(*map(int, xy.split(",")))
                end = min(ends, key=lambda e: abs(e.tip - tip))
                check(abs(end.tip - tip) < 1, "Misplaced terminal")
                shift = new_origin(b, end)
                if shift is not None:
                    initial, final = ratio(inks[0], end, 0), ratio(inks[1], end, shift)
                    if initial is not None and final is not None:
                        yield initial, final


def audit(folder, out):
    before, after = folder / FILENAME, out / FILENAME
    ledger = out / "DATA/sweeps.tsv"
    check(sha(before) == STUDY["Sans"] and sha(after) == FONT_SHA, "Unexpected OTC")
    check(sha(ledger) == LEDGER_SHA, "Unexpected manifest")
    pairs = []
    for i, face in enumerate(("MJ", "GJ")):
        rows = [r for r in tsv(ledger) if r["face"] == face]
        pairs.extend(measure_face(before, after, i, rows))
    a, b = np.array(pairs).T
    return {
        "tips": sum(len(r["tips"].split()) for r in tsv(ledger)),
        "matched": len(pairs),
        "increased": int((b > a).sum()),
        "before_median": float(np.median(a)),
        "after_median": float(np.median(b)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.folder, args.out), indent=2))

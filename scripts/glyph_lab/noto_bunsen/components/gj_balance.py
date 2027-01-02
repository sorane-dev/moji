"""Revisit a rejected GJ pair by changing the inter-part spacing only.

The first pass has a short list of standard translations. At this point
the donor identity, Noto coordinates, width, height and topology are fixed.
Try a finer grid and reject every placement which fails a local reread.
The serialized proposals still go through the whole-dictionary test.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import cv2
import freetype as ft
import pathops
from fontTools.ttLib import TTFont
from noto_parts import check

from .. import geometry
from ..mincho import posts
from ..mincho.quickproof.run import impression
from . import gj_adjust, gj_archive, gj_eval, gj_fit, gj_marks, gj_patch

SKIP = {"confusion", "duplicate", "margin"}
MAX_CHOICES = 4


def movement(row):
    if row["axis"] == "⿰":
        return int(row["recipe"][1]["x"])
    return int(row["recipe"][0]["y"])


def shifts(row):
    """Try solutions near the centre of the accepted interval first."""
    start = movement(row)
    return sorted(
        gj_fit.FINE, key=lambda d: (abs(row["gap"] - 14 + d - start), abs(d), d)
    )


def translate(row, d):
    return [
        dict(p, x=str(x), y=str(y))
        for p, (x, y) in zip(row["recipe"], gj_fit.moves(row["axis"], d), strict=True)
    ]


def trial(entry, row, d, read, bank, tip):
    # Imported here since this is the same reader as the final inspection.
    from .gj_refine import rescan

    candidate = dict(row, recipe=translate(row, d))
    glyph, gap = gj_fit.replay(entry, candidate["axis"], candidate["recipe"], bank)
    if not gj_eval.spaced(gap):
        return None
    post = gj_marks.repair(row["id"], glyph, tip, read(160))
    if post:
        glyph = post[0]
    f = geometry.tiny_face([glyph])
    rescan(candidate, read, lambda size: impression(f, 1, size))
    if candidate["warnings"] or max(candidate["scores"]) > gj_eval.LOW:
        return None
    return max(candidate["scores"]) + candidate["whole"] + 200 * abs(gap - 15)


def decide(entry, row, ref, bank, tip):
    @lru_cache(maxsize=4)
    def read(size):
        return impression(ref, row["gid"], size)

    start = movement(row)
    if trial(entry, row, start, read, bank, tip) is not None:
        return None
    choices = []
    for d in shifts(row):
        if d == start:
            continue
        try:
            cost = trial(entry, row, d, read, bank, tip)
        except (ValueError, pathops.PathOpsError):
            continue
        if cost is not None:
            choices.append((cost, d))
        if len(choices) >= MAX_CHOICES:
            break
    return min(choices)[1] if choices else None


def batch(packet):
    args, items = packet
    cv2.setNumThreads(1)
    ref = ft.Face(str(args.reference))
    with TTFont(args.font, fontNumber=0, lazy=True) as noto:
        bank = gj_archive.catalog(noto, args.font)
        tip = posts.terminal(noto)
        return {
            row["id"]: d
            for entry, row in items
            if (d := decide(entry, row, ref, bank, tip)) is not None
        }


def fit(args, rows, entries):
    todo = [
        (entries[k], r)
        for k, r in rows.items()
        if r["state"] == "flag"
        and not SKIP.intersection(r["warnings"])
        and k not in gj_adjust.PLANS
        and k not in gj_patch.PLANS
        and k not in gj_marks.INNER
    ]
    check(args.jobs > 0, "Expected a positive number of jobs")
    if not todo:
        return {}
    if args.jobs == 1:
        return batch((args, todo))
    n = min(args.jobs, len(todo))
    with ProcessPoolExecutor(max_workers=n) as pool:
        parts = pool.map(batch, [(args, todo[i::n]) for i in range(n)])
        return {k: d for part in parts for k, d in part.items()}

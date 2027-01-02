"""Compare the two searches on other radicals, with independent IDS labels.

This experiment is separate from identification. IDS selects the test set
and scores both output lists. It is never passed to the matcher or used
to choose a cut. Agreement here does not certify a particular MJ drawing.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from ..mincho.quickproof.run import impression
from . import boundaries, profiles, records
from .identify import FIT, MARGIN, alphabet
from .named import ideograph


def labels(path):
    with path.open(encoding="utf-8-sig") as stream:
        for raw in stream:
            if not raw.startswith("U+"):
                continue
            code, char, *entries = raw.rstrip().split("\t")
            check(int(code.removeprefix("U+"), 16) == ord(char), "Mismatched IDS row")
            pairs = set()
            for entry in entries:
                ids = entry.partition("$")[0].removeprefix("^")
                if len(ids) == 3 and ids[0] == "⿰" and ideograph(ids[2]):
                    pairs.add((ids[1], ids[2]))
            if pairs:
                yield char, pairs


def isolated(image):
    """Take only unambiguous splits into two tall, disconnected islands.

    An island may itself contain several strokes. A conservative restriction
    here is intentional. This test measures ranking, not segmentation.
    """
    options = []
    for left in boundaries.islands(image, 64):
        right = np.where(left, 0, image)
        x, _, w, h = cv2.boundingRect((left >= 64).astype(np.uint8))
        a, _, u, v = cv2.boundingRect((right >= 64).astype(np.uint8))
        if not (
            x < 38
            and 24 <= w <= 80
            and h >= 88
            and 27 <= a <= 92
            and u >= 48
            and a + u > 125
            and v >= 84
            and a - x - w >= -23
        ):
            continue
        options.append(right)
    return profiles.crop(options[0]) if len(options) == 1 else None


def compare(index, tiles):
    for direction in (False, True):
        yield list(index.search(tiles, direction=direction))


def run(args):
    cv2.setNumThreads(1)
    check(
        sha(args.font) == HASHES["Serif"],
        "Run the study on pinned Noto Serif CJK Regular",
    )
    face = ft.Face(str(args.font))
    with TTFont(args.font, fontNumber=0, lazy=True) as font:
        entries = alphabet(font)
    table = dict(entries)

    def render(gid):
        return impression(face, gid)

    wanted = set(args.groups)
    cases, tiles = [], []
    excluded = Counter()
    for ch, pairs in labels(args.ids):
        if len(pairs) != 1 or ch not in table:
            continue
        radical, right = next(iter(pairs))
        if radical not in wanted:
            continue
        if right not in table or ch == right:
            excluded["template"] += 1
            continue
        tile = isolated(render(table[ch]))
        if tile is None:
            excluded["boundary"] += 1
            continue
        cases.append((ch, radical, right))
        tiles.append(tile)
    check(cases, "No test cases")
    print("Comparable", len(cases), "excluded", dict(excluded), flush=True)
    index = profiles.Index.create(entries, render)
    baseline, enhanced = compare(index, tiles)
    scores = {k: Counter() for k in sorted(wanted | {"total"})}
    rows = []
    for (ch, radical, right), old, new in zip(cases, baseline, enhanced, strict=True):
        x, y = old[0].char, new[0].char
        ratio = profiles.ratio(new[0].score, new[1].score) if len(new) > 1 else 1000
        suggest = ratio <= MARGIN and new[0].score <= FIT
        state = (
            "both"
            if x == y == right
            else "gain"
            if y == right
            else "loss"
            if x == right
            else "neither"
        )
        rows.append(
            (ch, radical, right, x, y, new[0].score, ratio, state, int(suggest))
        )
        for k in ("total", radical):
            count = scores[k]
            count["examined"] += 1
            count[state] += 1
            count["before"] += int(x == right)
            count["after"] += int(y == right)
            count["suggested"] += int(suggest)
            count["agreements"] += int(suggest and y == right)
    with records.destination(args.dest, "trial") as (out, meta):
        records.table(
            out / "comparison.tsv",
            [
                "glyph",
                "group",
                "reference",
                "base",
                "directional",
                "distance",
                "ratio",
                "change",
                "suggest",
            ],
            rows,
        )
        meta.update(
            font=sha(args.font),
            ids=sha(args.ids),
            groups=args.groups,
            methods={m.__name__: sha(Path(m.__file__)) for m in (boundaries, profiles)},
            script=sha(Path(__file__)),
            templates=len(entries),
            excluded=dict(excluded),
            counts=scores,
        )
    for k, v in scores.items():
        print(k, dict(v))

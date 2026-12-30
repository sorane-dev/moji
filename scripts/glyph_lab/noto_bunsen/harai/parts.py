"""Reviewed GJ components. Keep the target's existing identity and advance."""

from __future__ import annotations

import csv
from functools import cache
from pathlib import Path

from bunsen_gothic.proof_metrics import verify_geometry
from bunsen_gothic.static_proof import outline
from noto_parts import check

from ..static import to_tt
from .curves import encode, points

# Left-hand contours of the JP face of Noto Sans CJK Regular.
LEFT = {"働": 6, "伽": 0, "側": 8, "儀": 3, "仲": 0, "仮": 2, "休": 1}
RIGHT = {"GJ000012": "仪", "GJ000018": "否 俖", "GJ001038": "切"}


@cache
def recipes():
    with Path(__file__).with_name("ninben.tsv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    by_id = {r["id"]: r for r in rows}
    check(
        len(by_id) == len(rows) == 174 and RIGHT.keys() <= by_id.keys(),
        "GJ component set",
    )
    return by_id


def donors(noto):
    glyphs = noto.getGlyphSet()
    cmap = noto.getBestCmap()
    return {
        k: to_tt(glyphs[cmap[ord(k)]].draw) for k in (*LEFT, "仪", "否", "俖", "切")
    }


def ninben(source, recipe):
    k = recipe["donor"]
    sx, dx, sy, dy, bottom = (
        float(recipe[key])
        for key in ("x_scale", "x_offset", "y_scale", "y_offset", "bottom")
    )
    # Stretch only down to the branching point. Land the two corners
    # of the upright on the individual target's original bottom line.
    return encode(
        (complex(z.real * sx + dx, z.imag * sy + dy if z.imag < 800 else bottom), on)
        for z, on in points(source[k], LEFT[k])
    )


def top_bar(g):
    # The first wedge of GJ000089 runs straight into a dot. There
    # isn't enough free length to measure both sides of this one.
    parts = list(range(g.numberOfContours))
    path = points(g, 4)
    check(
        abs(path[14][0] - (153 + 148j)) < 1 and abs(path[20][0] - (504 + 76j)) < 1,
        "GJ000089 changed",
    )
    parts[4] = encode(
        path[:15]
        + [(156 + 138j, True), (107 + 139j, True), (92 + 91j, True), (258 + 88j, False)]
        + path[20:]
    )
    return outline(g, parts)


def separated_no(source):
    # 俖 joins the right stroke to the central stem. GJ000018 keeps
    # them separate. Fit 否 instead, compensating the vertical weight.
    def move(z):
        x, y = z.real, z.imag
        xx = x * 0.706 + 292
        if x < 70 and y < 200:
            xx = 377
        if 450 < x < 490:
            xx -= 7
        if 533 < x < 545:
            xx += 7
        return complex(xx, y + 1 - 10 * (y > 530))

    return encode((move(z), on) for z, on in points(source["否"], 3))


def rebuild(g, label, source):
    def part(k, j, sx, dx, sy, dy):
        return encode(
            (complex(z.real * sx + dx, z.imag * sy + dy), on)
            for z, on in points(source[k], j)
        )

    row = recipes()[label]
    pieces = list(range(g.numberOfContours))
    ring = int(row["ring"])
    pieces[ring] = ninben(source, row)
    if label == "GJ000012":
        pieces[0] = part("仪", 0, 0.99, -24, 0.9, 39)
        pieces[1] = part("仪", 1, 0.965, 36, 0.96, 9)
    elif label == "GJ001038":
        pieces[0] = part("切", 0, 0.946, 34, 0.97, 16)
    elif label == "GJ000018":
        pieces[1] = part("否", 0, 0.673, 312, 1.0, -7)
        pieces[2] = separated_no(source)
        for i in (3, 4):
            pieces[i] = part("俖", i - 1, 1.0, 8, 0.98, 14)
    h = outline(g, pieces)
    verify_geometry(h)
    return h, ring, row["donor"]

"""Revisions of six reviewed GJ proposals in the 2.003 CFF design space.

Resolve the actual CID in each region, including JP 隹 and SC 懭. Instructions
are tied to the original component pair and cannot apply by PUA range.
"""

from __future__ import annotations

from noto_parts import check, rings

from ..donors import cut
from ..mincho import regional
from ..mincho.names import line
from . import gj_adjust, gj_fit, recipes
from .gj_parts import render

# Left CID, initial right CID, symmetric shift, horizontal inset.
PLANS = {
    "GJ007866": (38863, 61436, 0, 70),
    "GJ007617": (37007, 61436, 12, 80),
    "GJ003549": (17610, 61436, 18, 0),
    "GJ007765": (38319, 61436, 12, 40),
    "GJ003735": (19168, 13950, 18, 0),
    "GJ003530": (18377, 36503, -6, 0),
}


def tip(source, x, y, width, height):
    """Left-falling short stroke, from the top of the stem in JP 隹."""
    path = source[1]
    check(
        len(path) == 40 and path[36] == line(526, 621) and path[0][1] == ((555, 824),),
        "Unexpected 隹 terminal",
    )

    def move(u, v):
        return x + round((u - 497) * width / 164), y + round((v - 621) * height / 203)

    return [
        (op, tuple(move(*point) for point in pts))
        for op, pts in [*path[36:39], line(555, 824), path[1]]
    ]


def stem(paths, origin, donor):
    if donor == "壦":
        check(
            paths[1][2] == line(700, 359) and paths[1][6] == line(492, 359),
            "Unexpected 壦 dot",
        )
        paths[1] = paths[1][:2] + tip(origin, 634, 359, 95, 77) + paths[1][6:]
    else:
        check(
            donor == "蠖"
            and paths[3][30] == line(808, 578)
            and paths[3][31] == line(511, 578),
            "Unexpected 蠖 bar",
        )
        # The old detached dot, contour zero, is absent from the new recipe.
        paths[3] = paths[3][:31] + tip(origin, 615, 578, 89, 107) + paths[3][31:]


def joined(paths, inset):
    """Extend the lower crossbar of 黄 to the straight inside edge of 广."""
    roof, body = paths[5], paths[6]
    check(
        roof[4][1][-1] == (429, 457)
        and roof[5] == line(429, 716)
        and body[7] == line(442, 488)
        and body[9] == line(661, 460)
        and body[-2][1][-1] == body[0][1][0],
        "Unexpected 懭 join",
    )
    paths[5] = (
        roof[:5]
        + [line(429, 460)]
        + body[9:-1]
        + body[1:7]
        + [line(429, 488)]
        + roof[5:]
    )
    # Contour 6 has been merged into contour 5. Keep all five counters.
    return [
        [
            (op, tuple((x + round((965 - x) * inset / 700), y) for x, y in pts))
            for op, pts in path
        ]
        for path in paths
    ]


def instructions(k, initial):
    a, b, shift, inset = PLANS[k]
    left, right = [dict(r) for r in initial]
    check(
        [left["cid"], right["cid"]] == [f"cid{n:05}" for n in (a, b)],
        "Changed donors " + k,
    )
    left["x"], right["x"] = str(-shift), str(shift)
    if b == 61436:
        right.update(donor="懭", region="SC", cid="cid18471", rings="0,1,5,7,8,9,10,11")
        info = {"label": "懭の黄の下の横画を广につなぐ", "inset": inset}
    else:
        if b == 36503:
            right["rings"] = "1,2,3,4,5,6,7"
        info = {
            "label": "隹の短い画を左払いに",
            "donor": "隹",
            "region": "JP",
            "cid": "cid43176",
        }
    return [left, right], info


def revise(row):
    if row["id"] in gj_adjust.PLANS:
        return gj_adjust.revise(row)
    k = row["id"]
    row["initial"]["recipe"] = row["recipe"]
    row["recipe"], row["patch"] = instructions(k, row["recipe"])


def draw(row, entry, bank):
    if "patch" not in row:
        return gj_fit.replay(entry, row["axis"], row["recipe"], bank)
    label = row["id"]
    if label in gj_adjust.PLANS:
        return gj_adjust.draw(row, entry, bank)
    check(
        (row["recipe"], row["patch"]) == instructions(label, row["initial"]["recipe"])
        and row["axis"] == "⿰"
        and all(
            r["keys"] == recipes.key(entry["inputs"][0])
            and r["version"] == regional.CURRENT
            and r["axis"] == r["knots"] == "-"
            and r["dx"] == r["dy"] == r["y"] == "0"
            for r in row["recipe"]
        ),
        "Stale GJ adjustment " + label,
    )
    left, right = row["recipe"]
    maps, glyphs = bank[regional.CURRENT]

    def paths(data):
        return rings(
            glyphs[regional.resolve(maps, data["donor"], data["region"], data["cid"])]
        )

    ins = row["patch"]
    selected = paths(right)
    if "inset" in ins:
        selected = joined(selected, ins["inset"])
    else:
        stem(selected, paths(ins), right["donor"])
    final = cut(
        selected, tuple(map(int, right["rings"].split(","))), int(right["x"]), 0
    )
    glyph, parts, gap = gj_fit.geometry_of([regional.piece(left, bank)[1], final])
    proof, *actual = render([glyph, *parts])
    check(gj_fit.reread(row["axis"], proof, actual), "Inseparable revision " + label)
    return glyph, gap

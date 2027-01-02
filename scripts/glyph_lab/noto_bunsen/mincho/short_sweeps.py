"""The slant of the small stroke under 卝 is specified per MJ figure.

Retain the widths and country-specific forms of the chosen Noto donors.
Apply the change to the original contour before fitting a component.
"""

import itertools

from noto_parts import check

from .alternates import END, line, remap, start
from .herb_heads import lean

DESCRIPTION = "草冠の横画を分け、隹の短い画は左払い"
DIRECT = {
    "64ED+E0102|101A7F": "cid19744",
    "6FE9+E0102|101E49": "cid24458",
    "7372+E0102|101F53": "cid26168",
    "77F1+E0102|1020BC": "cid28966",
    "7A6B+E0102|1021FA": "cid30109",
    "820A+E0102|1024C1": "cid33212",
    "8816+E0102|102B2C": "cid36504",
    "96D8+E0102": "cid43240",
    "97C4+E0102|10315A": "cid43729",
}
PART = {
    "3B26+E0101|1010B0": "cid33097",
    "4A3C+E0101|101219": "cid44860",
    "5684+E0102|101595": "cid33097",
    "5F60+E0102|101884": "cid24458",
    "6AB4+E0102": "cid19744",
    "8267+E0102": "cid44860",
    "8B77+E0102|102C8D": "cid20201",
    "96D8+E0103|1030E4": "cid19744",
    "4A9D|4A9D+E0101": "cid33097",
}
# Ring, first and following operator. Zero length denotes a free mark.
STROKE = {
    33097: (2, 32, 36, 613, 578),
    44860: (5, 0, 0, 647, 591),
    24458: (0, 0, 0, 588, 596),
    19744: (0, 0, 0, 601, 598),
    20201: (5, 0, 0, 607, 598),
    26168: (0, 49, 64, 608, 587),
    28966: (5, 0, 0, 622, 600),
    30109: (5, 0, 0, 622, 600),
    33212: (2, 3, 7, 493, 602),
    36504: (2, 44, 48, 620, 578),
    43240: (0, 0, 0, 641, 593),
    43729: (2, 78, 81, 649, 576),
}
# Where the original point was free, land the new stroke on the top
# horizontal instead. Fit first so the junction survives component scaling.
LANDING = {
    44860: 578,
    24458: 586,
    19744: 581,
    20201: 578,
    28966: 578,
    30109: 578,
    43240: 582,
}


def adjust(row, contours):
    paths = list(contours)
    cid = int(row["cid"][3:])
    year = "1.001" if cid in (44860, 20201, 28966, 30109) else "2.003"
    check((row["version"], row["region"]) == (year, "TC"), "Changed sweep donor")
    n, a, b, x, y = STROKE[cid]
    if row.get("slot"):
        check(str(n) in row["rings"].split(","), "Missing stroke")
    p = paths[n]
    if cid == 26168:
        # A contour shared by 犭, 隹 and the left branch of the crown.
        paths[n] = (
            p[: a - 1]
            + [line(x, y), *lean(x, y)]
            + p[b:-1]
            + [END, start(584, 676)]
            + p[51:61]
            + [END]
        )
    elif a == b:
        bottom = LANDING[cid]
        check(
            any(
                v[0] == "lineTo"
                and u[1][-1][1] == v[1][-1][1] == bottom
                and min(u[1][-1][0], v[1][-1][0]) < x < max(u[1][-1][0], v[1][-1][0])
                for path in contours
                for u, v in itertools.pairwise(path)
            ),
            "Missing horizontal below the left sweep",
        )
        paths[n] = remap(
            [start(x, y), *lean(x, y), END],
            lambda px, py: (px, py - round((y + 79 - py) * (y - bottom + 3) / 79)),
        )
    else:
        check(p[a - 1][1][-1][1] == y, "Different shoulder")
        paths[n] = p[: a - 1] + [line(x, y), *lean(x, y)] + p[b:]
    return paths

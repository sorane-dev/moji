"""Additional MJ variants drawn exclusively with Noto Serif CJK JP outlines.

Keep separate destinations for coincident registered designs. In particular
a style change by itself should not count as a newly resolved IVS pair.
"""

from __future__ import annotations

from bisect import bisect
from itertools import pairwise

from noto_parts import check, rings

from ..donors import cut, join
from ..static import assembled


def remap(path, transform):
    return [(op, tuple(transform(x, y) for x, y in points)) for op, points in path]


def spacing(axis, knots):
    """Fit a standalone design into the open side of a two-part ideograph.

    Each knot is (original, fitted), measured from the left or top of the
    Japanese em. The map stays strictly increasing. Long stems get a gentler
    slope change than the spaces around them. Do not shear the other axis.
    """
    source, target = zip(
        *(map(int, pair.split(",")) for pair in knots.split()), strict=True
    )
    check(
        axis in ("x", "y")
        and source[0] == 0
        and source[-1] == 1000
        and all(a < b for scale in (source, target) for a, b in pairwise(scale)),
        "Non-monotone component fit",
    )

    def move(x, y):
        u = x if axis == "x" else 880 - y
        i = min(max(1, bisect(source, u)), len(source) - 1)
        a, b = source[i - 1 : i + 1]
        c, d = target[i - 1 : i + 1]
        value = c + round((u - a) * (d - c) / (b - a))
        return (value, y) if axis == "x" else (x, 880 - value)

    return move


def fit_component(noto, row):
    donor, whole = row["donor"], row["whole"]
    check(
        len({donor, whole, row["cp"]}) == 3 and row["donor_side"] in ("0", "1"),
        "Invalid fit",
    )
    cmap, glyphs = noto.getBestCmap(), noto.getGlyphSet()
    indices = tuple(map(int, row["rings"].split(",")))
    first = cut(
        rings(glyphs[cmap[ord(donor)]]), indices, int(row["dx"]), int(row["dy"])
    )
    move = spacing(row["axis"], row["knots"])
    other = [op for path in rings(glyphs[cmap[ord(whole)]]) for op in remap(path, move)]
    label = f"{donor} [{row['rings']}] ({row['dx']},{row['dy']}) + {whole} / fit {row['axis']}"
    return label, join([first, other])


def special(noto):
    cmap = noto.getBestCmap()
    glyphs = noto.getGlyphSet()

    def take(char, indices, x=0, y=0):
        return cut(rings(glyphs[cmap[ord(char)]]), tuple(indices), x, y)

    # These registered pairs also coincide in the earlier Japanese edition.
    # Keep two records and distinct glyph IDs even when the ink is identical.
    same = {
        0x43D9: ("䏙", [take("䏙", range(5))]),
        0x43E2: ("䏢", [take("䏢", range(6))]),
        0x2314D: ("回 + 間", [take("回", (0, 1)), take("間", (0, 1, 2), -3, 184)]),
        0x28119: (
            "躍 + 鴨",
            [take("躍", (6, 7), -6), take("鴨", (0, 1, 2, 3, 9, 10, 11), 7)],
        ),
    }
    for cp, (src, pieces) in same.items():
        for vs in (0xE0100, 0xE0101):
            yield (cp, vs), src, assembled(pieces) if len(pieces) == 1 else join(pieces)

    # The left dot of 心 is longer on MJ003833. Keep its sweep clear of 月.
    dot = remap(take("䐋", (4,)), lambda x, y: (x - 5, round(1.14 * y - 16)))
    yield (
        (0x440B, 0xE0100),
        "䐋 / 心",
        join([take("䐋", (0, 1, 2, 3, 5, 6, 7, 8, 9)), dot]),
    )
    yield (0x440B, 0xE0101), "䐋", assembled([take("䐋", range(10))])

    # 切. The two 土+刀 records have different bar lengths and proportions.
    # Keep the 力 of MJ007460 distinct from both.
    knife = remap(
        take("叨", (0,), 10), lambda x, y: (x - 55 if y >= 714 and x < 450 else x, y)
    )
    yield (0x5207, 0xE0102), "坷 + 叨", join([take("坷", (0,)), knife])
    yield (0x5207, 0xE0103), "塊 + 功", join([take("塊", (0,)), take("功", (0,), 8)])
    yield (0x5207, 0xE0104), "地 + 切", join([take("地", (1,)), take("切", (0,))])

    # The upper pair of crossing strokes is wide and low or narrow and steep.
    frame = remap(take("罓", (0,), 0, 56), lambda x, y: (x, y + 26 if y < 425 else y))
    for vs, width, height in [(0xE0100, 1, 0.83), (0xE0101, 0.84, 0.925)]:
        cross = remap(
            take("罓", (1,)),
            lambda x, y, w=width, h=height: (
                round(500 + w * (x - 500)),
                round(588 + h * (y - 530)),
            ),
        )
        yield (0x2628B, vs), "罓 + 架", join([frame + cross, take("架", (3,))])

    # Fit the right side of 棉 to the left by reducing only the horizontal
    # space between the uprights of 帛. The two 舌 designs have different
    # heights of 口 and different terminal positions.
    def stem(x, y):
        return (x - 389 - (122 if x >= 770 else 61 if x >= 603 else 0), y)

    cloth = remap(take("棉", (1, 2, 3)), stem)
    yield (0x269E0, 0xE0100), "棉 + 話", join([cloth, take("話", (4, 5), 15)])
    yield (0x269E0, 0xE0101), "棉 + 蛞", join([cloth, take("蛞", (0, 1), 9)])


# Seven long-tail variants. Use the approved CID as the design authority.
# Values here are in the original 1000-em. Final placements are in 4096-em.
FITTED = {
    "cid62022": "具 + 冥",
    "cid62163": "巨 height +2.4%",
    "cid62198": "忙 right +9",
    "cid62313": "枦 right -13",
    "cid62596": "脈 right -9",
    "cid61939": "誹 width -1.8% height -1% right -10",
    "cid63006": "﨑 width +1.3%",
}


def fitted(noto, cid):
    src = noto.getGlyphSet()
    contours = rings(src[cid])
    if cid == "cid62022":
        top = cut(contours, (2, 3, 4, 5, 6), 0, 0)
        legs = cut(rings(src[noto.getBestCmap()[ord("冥")]]), (0, 1), 0, 0)
        return join([top, legs])
    gaps = {"cid62198": ((3,), 9), "cid62313": ((1, 2), -13), "cid62596": ((3, 4), -9)}
    if cid in gaps:
        right, dx = gaps[cid]
        left = tuple(i for i in range(len(contours)) if i not in right)
        return join([cut(contours, right, dx, 0), cut(contours, left, 0, 0)])
    dw, dh = {"cid62163": (0, 24), "cid61939": (-18, -10), "cid63006": (13, 0)}[cid]

    def scale(x, y):
        x = round(x + (x - 500) * (dw / 1000))
        if cid == "cid61939" and x > 680:
            # The last upright and its three bars move together.
            x -= 10
        return x, round(y + (y - 380) * (dh / 1000))

    return assembled([remap(r, scale) for r in contours])

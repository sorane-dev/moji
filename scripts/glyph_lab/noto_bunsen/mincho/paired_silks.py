"""Resolve shapes with a 丷 or 兹-like head before replacing short dots."""

from .alternates import line, shift
from .cavities import crown
from .chambers import paired
from .fragments import fit
from .narrow_tiles import tile_side
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    for ch, cid, keep, x in (
        ("㘂", 2997, (8, 9), 374),
        ("䗹", 7426, (8, 9, 10), 396),
    ):
        yield finish(
            s,
            ch,
            "慈の上はつながった草冠、幺は二つ",
            s.part(ch, cid, 47, 88, 340, 765, keep=keep)
            if ch == "㘂"
            else s.part(ch, cid, 44, -8, 401, 823, keep=keep),
            s.part("茲", 33862, x, 645, 958, 835, keep=(0,)),
            ink(s.part("茲", 33862, x - 6, 214, 684, 625, keep=(1, 2)), 7, 5),
            ink(s.part("茲", 33862, 682, 213, 989, 625, keep=(3, 4)), 7, 5),
            ink(
                s.part(
                    "慈", 61749, x - 57, -77, 991, 208, keep=(0, 1, 2, 3), variant=1
                ),
                7,
                2,
            ),
        )
    for ch, base, cid, keep, x, box in (
        ("㽧", "㽧", 5596, (3, 4, 5, 6, 7), 412, (50, 12, 382, 755)),
        ("𦖺", "聤", 32318, (0, 1, 2, 3), 432, (32, -79, 400, 821)),
    ):
        yield finish(
            s,
            ch,
            "茲の上を二つの十、下を二つの幺に",
            s.part(base, cid, *box, keep=keep),
            paired(s, x, 956, 589, 838),
            ink(s.part("茲", 33862, x + 5, -62, 962, 560, keep=(1, 2, 3, 4)), 6, 1),
        )
    p = s.glyph("奠", 14146)
    q = s.glyph("㽀", 5557)
    # Use 奠 above the horizontal, the narrower right dot of 㽀 below it.
    p = fit(p, 38, -77, 543, 836)
    p[1] = p[1][:13] + shift(q[3][33:35], -7, 1) + p[1][18:]
    p[1][17] = line(488, 195)
    p[4][4:6] = shift(p[4][4:6], 25, 8)
    p[4][3] = line(230, 537)
    tile = tile_side(s, 509, -78, 969, 794)
    yield finish(
        s,
        "㽀",
        "奠の上は八、瓦は左下の画を右脚につなげ、右脚は斜めに曲げてはねる",
        ink(p, 5, 0),
        tile,
    )
    yield finish(
        s,
        "䬇",
        "風の左は兌。儿の脚は上向き",
        ink(s.part("說", 37860, 27, -46, 391, 835, keep=(6, 7, 8)), 5, 0),
        s.part("䬇", 8778, 404, -83, 980, 814, keep=(1, 2, 3)),
    )
    p = s.glyph("䬈", 8779)
    yield finish(
        s,
        "䬈",
        "風の右は上に八を置く兌",
        p[1][:15] + [line(543, 120)] + p[1][51:],
        fit(p[3:6], 170, -67, 471, 702),
        ink(s.part("說", 37860, 538, 129, 957, 838, keep=(6, 7, 8)), 5, 1),
    )
    yield finish(
        s,
        "蚋",
        "虫の右に内を置く。内側の右払いは点",
        s.part("蚋", 35833, 31, -45, 458, 833, keep=(3, 4, 5)),
        ink(s.part("内", 10949, 473, -76, 942, 837), 4, 0),
        variation=2,
    )
    yield finish(
        s,
        "𩒊",
        "主の頭を離れた縦とし、下の横画は右上がり",
        s.part("殶", 22700, 33, -15, 433, 690, keep=(4,)),
        s.upright(198, 717, 842),
        s.part("頢", 43906, 342, -79, 967, 810, keep=(0, 1, 2, 3, 4, 5)),
    )
    yield finish(
        s,
        "攨",
        "穴冠は縦と曲げのある儿。三つの瓜の点を保つ",
        s.part("攨", 19877, 34, -78, 314, 838, keep=(1,)),
        ink(crown(s, 552, 348, 944), 0, 2),
        ink(s.part("攨", 19877, 250, -78, 967, 573, keep=(0, 2)), 1, 2),
    )
    for ch, left, cid, keep, box, right, num in (
        ("𦏣", "羰", 31934, (1, 5), (31, -80, 367, 838), "箴", 29947),
        ("𧲌", "䝋", 7779, (6,), (27, -78, 392, 803), "箑", 29880),
    ):
        yield finish(
            s,
            ch,
            "竹冠は左右とも短い点の頭を横画につける",
            s.part(left, cid, *box, keep=keep),
            s.part(right, num, 389, -77, 971, 842),
        )

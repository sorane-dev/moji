"""瓦 in supplementary figures and its broad form below other components."""

from .alternates import END, line, remap, start
from .fragments import fit, solid
from .narrow_tiles import tile_side
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    for ch, c, cid, keep, box, left in (
        ("𤬪", "圩", 13245, (0,), (34, 67, 394, 818), 351),
        ("𤬬", "爙", 25591, (0, 9), (27, -78, 370, 829), 375),
        ("𤭁", "同", 11947, None, (64, -78, 457, 804), 484),
        ("𤮦", "曇", 20539, None, (31, -78, 539, 820), 563),
        ("𤮧", "盧", 27735, None, (31, -70, 529, 835), 561),
        ("𤮱", "顳", 62931, tuple(range(2, 13)), (27, -79, 504, 829), 532),
    ):
        side = s.part(c, cid, *box, keep=keep, variant=1 if c == "顳" else None)
        if c == "曇":
            side = ink(side, 4, 1)

        if c == "顳":
            side = ink(side, 5, 0)
        if c == "盧":
            p = side[8]
            side[8] = [
                p[0],
                line(115, -37),
                line(73, -41),
                line(90, -83),
                line(532, -14),
                line(530, 11),
                line(503, 8),
                *p[8:],
            ]
            for i in (5, 6, 7):
                side[i] = remap(
                    side[i],
                    lambda x, y: (x, y + round((x - 230) * 0.116) if y < 45 else y),
                )
        yield finish(
            s,
            ch,
            "右の瓦は左下の画を右脚につなげ、右脚は斜めに曲げてはねる",
            side,
            tile_side(s, left, -76, 969, 807),
        )
    p = s.glyph("靈", 43510)
    yield finish(
        s,
        "𤮹",
        "左の下の巫の横画は右上がり。右の瓦は右脚を斜めに曲げてはねる",
        fit([*p[:4], p[12]], 41, 467, 539, 834),
        *[fit(p[8:10], x, 232, x + 149, 443) for x in (51, 221, 391)],
        s.cross(56, 542, 166, 0.49),
        solid(260, -21, 320, 187),
        [start(39, -23), line(53, -78), line(552, -10), line(550, 8), END],
        ink(fit([p[5]], 53, 1, 235, 148), 3, 1),
        ink(fit([p[11]], 341, 19, 518, 148), 3, 1),
        tile_side(s, 582, -76, 969, 807),
    )
    d, _, _, p = s.glyph("㼤", 5529)
    yield finish(
        s,
        "𤭦",
        "其の下の左右の払いの間に瓦の上側の横画を通す",
        s.part("惎", 17943, 34, 183, 967, 837, keep=(4, 5, 6, 7)),
        d,
        [
            start(217, 311),
            line(216, 281),
            line(312, 281),
            ("curveTo", ((293, 210), (225, 73), (212, 41))),
            *p[6:12],
            ("curveTo", ((277, 43), (309, 131), (343, 207))),
            *p[13:29],
            line(352, 236),
            line(377, 281),
            line(794, 281),
            line(767, 311),
            END,
        ],
    )
    yield finish(
        s,
        "㼤",
        "左上の三つの横画を右上がりに。下は瓦",
        remap(
            s.glyph("㼤", 5529)[1],
            lambda x, y: (
                x - round((y - 575) * 0.115),
                y + round((x - 240) * 0.217) - 7,
            ),
        ),
        s.part("㼤", 5529, 53, -78, 950, 367, keep=(0, 3)),
        s.part("㼤", 5529, 475, 386, 952, 829, keep=(2,)),
    )
    yield finish(
        s,
        "㽋",
        "言の上に短い横画、左右は末尾が小の糸。下は瓦",
        s.part("戀", 18513, 38, 321, 962, 835, keep=tuple(range(4, 18))),
        s.part("㽋", 5568, 53, -79, 951, 322, keep=(9, 14)),
    )

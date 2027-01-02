"""Stroke shapes whose position matters even without an IVS sibling."""

from .alternates import END, curve, line, remap, shift
from .fragments import solid
from .registered_forms import finish
from .shimesu import cap
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    # MJ010976 puts the dot above 土's crossbar. It is not the dot on 玉.
    yield finish(
        s,
        "庒",
        "广の頭は縦。土の点は短い横画の右上",
        s.part("庒", 16934, keep=(2, 3)),
        cap(s, 490, 666, 847),
        s.part("庒", 16934, 694, 445, 897, 584, keep=(0,)),
    )
    yield finish(
        s,
        "腘",
        "月の右は囗の中に点のない王",
        s.part("腘", 32820, keep=(1, 2, 3, 4, 5, 6)),
    )
    # MJ030414. Let the left stroke continue past the junction; do not
    # turn it into a hook or the long oblique of the unified default.
    p = s.glyph("𠃋", 59421)[0]
    yield finish(
        s,
        "𠃋",
        "左の縦画を少し傾け、横画の下に出す",
        p[:2]
        + [
            line(194, 35),
            curve((257, 243), (317, 567), (343, 752)),
            curve((371, 755), (389, 766), (394, 780)),
            line(278, 810),
            curve((246, 529), (192, 214), (114, -25)),
            line(173, -39),
            line(187, 7),
        ]
        + p[10:],
    )
    p = s.glyph("𡿨", 59942)[0]
    yield finish(
        s,
        "𡿨",
        "折れを中央に置き、左右の端をほぼ縦に揃える",
        shift(
            p[:2]
            + [
                curve((383, 145), (459, 33), (491, -40)),
                curve((552, -126), (657, 18), (330, 261)),
                curve((414, 383), (536, 597), (594, 739)),
                curve((623, 738), (638, 752), (642, 769)),
                line(536, 815),
                curve((501, 680), (391, 433), (291, 263)),
                END,
            ],
            43,
            0,
        ),
    )
    p = s.glyph("𠃑", 59424)[0]
    yield finish(
        s,
        "𠃑",
        "左の縦画を横画の下に出す。右端から左下に折れる",
        shift(p[:2], -157, -21)
        + [
            line(170, 315),
            line(236, 315),
            line(236, 378),
            line(742, 378),
            curve((716, 228), (659, 36), (625, -62)),
            line(691, -79),
            curve((736, 57), (777, 209), (812, 369)),
            curve((834, 373), (850, 384), (858, 397)),
            line(772, 458),
            line(733, 407),
            line(236, 407),
        ]
        + shift(p[15:], -157, -21),
    )

    fences = []
    for x in (54, 532):
        fences.extend(
            (
                s.post(x, -75, 420, 59, True),
                s.bend(x + 29, x + 340, -68, 418, 59),
                solid(x + 111, 14, x + 166, 400),
                solid(x + 223, 14, x + 278, 400),
                solid(x + 25, -1, x + 368, 27),
            )
        )
    yield finish(
        s,
        "𦋹",
        "罒の下には、内側に縦画が二本ある囲みを二つ並べる",
        s.part("罰", 31818, 88, 502, 938, 825, keep=(8, 9, 10, 11)),
        fences,
    )

    yield finish(
        s,
        "𧜮",
        "衣偏の右に㝡。宀の頭を縦にする",
        s.part("𧜣", 61044, 26, -77, 391, 838, keep=(4,)),
        s.part("㝡", 3397, 409, -78, 975, 839),
    )
    gate = s.part("間", 42721, keep=(3, 4, 5, 6, 7, 8))

    def adjust(x, y):
        if y >= 431:
            y += round((828 - y) * 0.20)
        if 683 <= x <= 833 and y < 42:
            x = 835 - round((835 - x) * 0.57)
        return x, y

    yield finish(
        s,
        "𨵩",
        "門の中は畐。上に横画、下は口と田",
        [remap(r, adjust) for r in gate],
        s.cross(245, 748, 437, 0.40),
        s.part("富", 15569, 310, 221, 697, 382, keep=(1, 2)),
        s.part("富", 15569, 252, -19, 756, 193, keep=(3, 4, 5, 6, 7)),
    )

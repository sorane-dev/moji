"""食 in less frequent positions, including three narrow forms of 飠."""

from .alternates import END, line, remap, start
from .banquets import dish
from .fragments import fit
from .singles import Drawing, ink


def standing(s, box):
    # Replace the short bar of 饗 with the upright of 食.
    _, roof, *counters = s.glyph("饗", 44527)[:6]
    stem = s.glyph("食", 44203)[2][36:41]
    roof = (
        roof[:6]
        + remap(stem, lambda x, y: (x, 271 + round((y - 543) * 0.79)))
        + roof[6:]
    )
    return fit([roof, *counters], *box, keep=False)


def draw(original):
    s = Drawing(original)

    def side(x, y, r, t):
        return s.part("饌", 44494, x, y, r, t, keep=(8, 9, 10, 11))

    yield s.finish(
        "𠍃",
        "亻と飢。食偏は上に横画、下に横画二本",
        s.part("僆", 10613, keep=(7,)),
        side(259, -73, 591, 831),
        s.part("飢", 44212, 575, -77, 966, 804, keep=(0,)),
    )
    yield s.finish(
        "𡼽",
        "山と飲。食偏は上に横画、下に横画二本",
        s.part("㞬", 3477, 187, 607, 831, 839, keep=(0,)),
        side(39, -79, 473, 579),
        ink(s.part("飲", 44255, 426, -77, 969, 566, keep=(0,)), 2, 2),
    )
    yield s.finish(
        "𥽁",
        "米偏と飲。食偏は上に横画、下に横画二本",
        s.part("糊", 30547, 28, -80, 308, 837, keep=(0, 1, 2)),
        side(291, -76, 592, 837),
        s.part("軟", 39708, 585, -77, 976, 836, keep=(0,)),
    )
    yield s.finish(
        "𩚜",
        "今の中も食の頭も横画",
        ink(s.part("今", 9797, 48, 587, 945, 837, keep=(1,)), 3, 8),
        s.cross(370, 616, 652, 0.49),
        ink(s.part("今", 9797, 221, 431, 818, 591, keep=(2,)), 3, 5),
        dish(s, 405),
    )
    yield s.finish(
        "𩚾",
        "食の上に卝。左右に横画を二本ずつ置く",
        s.upright(306, 454, 840, 61),
        s.upright(630, 454, 840, 61),
        [s.cross(652, 951, y, 0.56) for y in (548, 691)],
        [
            [start(62, y), line(70, y - 28), line(350, y - 28), line(350, y), END]
            for y in (579, 719)
        ],
        dish(s, 471),
    )
    yield s.finish(
        "𩛁",
        "卯の下の食は頭に横画を置き、下を払う",
        ink(s.part("卯", 11718, 83, 429, 908, 837), 4, 5),
        dish(s, 407),
    )
    shape = s.glyph("卸", 11734)[1]
    foot = [
        start(55, 30),
        line(63, 1),
        line(577, 1),
        line(579, 17),
        line(504, 86),
        line(455, 30),
        line(365, 30),
        *shape[6:35],
        line(301, 30),
        line(184, 30),
        *shape[37:40],
        line(123, 30),
        END,
    ]
    yield s.finish(
        "𩛒",
        "左下は囲わず止の形にして右を食にする",
        fit([foot], 32, -26, 405, 837),
        ink(s.part("食", 1390, 426, -76, 964, 834, variant=1), 4, 1),
    )
    yield s.finish(
        "𩜒",
        "乃の下に養。食の上を横画に",
        ink(s.part("乃", 9602, 105, 619, 899, 838), 3, 6),
        s.part("養", 62940, 39, -78, 962, 585, variant=1),
    )
    yield s.finish(
        "𩟗",
        "漸の下は横画の食",
        s.part("聻", 32368, 37, 401, 967, 845, keep=(0, 1, 2, 7, 8, 9, 10, 11, 12)),
        dish(s, 392),
    )

    yield s.finish(
        "𤼛",
        "疒と能の下に、頭が縦画の食。能の右は二つとも左に払う",
        s.part("痙", 27229, keep=(3, 5)),
        s.part("螚", 36270, 285, 309, 926, 686, keep=(0, 4, 5, 6, 7)),
        standing(s, (249, -77, 963, 315)),
    )

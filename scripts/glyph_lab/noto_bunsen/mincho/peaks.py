"""Separate the three forms below 隹, keeping the stroke above it distinct."""

from .alternates import remap
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink
from .watchers import horse


def hill(s, x, b, r, t, roof=True):
    foot = fit(s.glyph("冏", 10961), 348, -78, 963, 279)
    foot[1:] = fit(foot[1:], 520, -25, 803, 124)
    p = foot[0]
    p[5:9] = remap(p[5:9], lambda a, b: (a + 7 if a < 500 else a, b))
    p[9:23] = remap(p[9:23], lambda a, b: (a - 16, b + 4 if b < 222 else b))
    p[15:17] = remap(p[15:17], lambda a, b: (a, b + 6))
    if roof:
        units = [
            *s.part("攜", 19848, 301, 300, 939, 654, keep=(1, 2, 3, 4)),
            *s.part("攜", 19848, 376, 665, 935, 838, keep=(5,)),
            *foot,
        ]
    else:
        units = foot
    paths = fit(units, x, b, r, t)
    upper = paths[:-3]
    return [
        *(ink(upper, 2, 1) if upper and t - b > 770 and r - x <= 661 else upper),
        *ink(paths[-3:], 4 if 538 <= r - x <= 683 else 2, 3 if t - b > 700 else 1),
    ]


def draw(original):
    s = Drawing(original)

    def use(edge=306, roof=True, top=838, r=960):
        return hill(s, edge, -78, r, top, roof)

    desc = "巂の隹を左払いに、冏の右を縦から横に折る"
    yield finish(s, "驨", desc + "。馬の四点を分ける", horse(s), use(374))
    yield finish(s, "㔒", desc, use(30, r=653), s.part("㔒", 2737, keep=(1, 2)))
    yield finish(
        s,
        "㩦",
        "山のない隹、冏の右を縦から横に折る",
        s.part("攜", 19848, keep=(0,)),
        s.part("隻", 43180, 354, 354, 953, 840, keep=(2, 3, 4, 5)),
        use(362, False, 334),
    )
    yield finish(
        s,
        "𡂗",
        "山のない隹、下の口の上は左右に開く",
        s.part("咰", 12192, 62, 68, 329, 729, keep=(0, 1)),
        s.part("隻", 43180, 371, 412, 951, 840, keep=(2, 3, 4, 5)),
        s.part("駉", 44699, 363, -78, 951, 351, keep=(4,)),
        ink(s.part("合", 11943, 463, 133, 798, 383, keep=(1,)), 7, 4),
        s.part("合", 11943, 503, -21, 768, 139, keep=(2, 3)),
    )
    for ch, c, cid, keep, box, edge in (
        ("㽯", "㽯", 5604, (2, 3, 4, 5, 6), (66, 14, 354, 783), 345),
        ("䪎", "韃", 43724, (6, 7, 8, 9), (33, -77, 388, 843), 395),
        ("𢥘", "怑", 17638, (2, 3, 4), (33, -78, 333, 838), 314),
        ("𥍋", "睊", 27884, (0, 1, 2, 3), (62, -11, 350, 805), 331),
        ("𧲚", "豟", 38670, (3,), (42, -78, 432, 824), 374),
        ("𩽨", "鮔", 45576, tuple(range(10)), (26, -86, 422, 840), 390),
    ):
        yield finish(s, ch, desc, s.part(c, cid, *box, keep=keep), use(edge))
    yield finish(s, "巂", desc, hill(s, 52, -78, 943, 840))
    for ch, c, cid, keep, box, edge in (
        ("孈", "㜹", 3356, (0, 12), (32, -78, 392, 840), 354),
        ("欈", "㯓", 4608, (7,), (29, -78, 377, 837), 343),
        ("瓗", "瓗", 26755, (8,), (33, 19, 376, 795), 354),
        ("纗", "給", 30880, (0, 1, 4, 5), (31, -78, 381, 836), 334),
        ("蠵", "蠵", 36568, (0, 1, 2), (29, -31, 387, 837), 358),
        ("觿", "觿", 37500, (9, 10, 11, 12, 13, 14), (30, -78, 389, 835), 391),
        ("鑴", "鑴", 42407, (0, 1, 2), (29, -58, 406, 834), 372),
        ("攜", "攜", 19848, (0,), (36, -78, 358, 838), 315),
        ("𡄴", "㗣", 2962, (4, 5), (70, 75, 333, 768), 339),
        ("𤣑", "獟", 26138, (4,), (34, -74, 357, 838), 314),
        ("𦢿", "脈", 32655, (0, 1, 2), (35, -77, 354, 822), 355),
        ("𧟃", "褫", 37074, (2,), (32, -78, 354, 836), 372),
        ("𨏳", "輁", 39756, (2, 3, 4, 5, 6), (39, -76, 395, 843), 382),
    ):
        side = s.part(c, cid, *box, keep=keep)
        if ch == "𧟃":
            side = ink(side, 4, 2)
        yield finish(s, ch, desc, side, use(edge))
    yield finish(
        s,
        "讗",
        "言偏の頭は横画。" + desc,
        s.part("諱", 38018, 34, -77, 363, 825, keep=(0, 1, 2, 3, 8, 9)),
        use(357),
    )
    yield finish(
        s,
        "𪋸",
        "鹿の頭は縦画。" + desc,
        s.upright(218, 735, 839, 56),
        s.part("䴣", 9349, 31, -72, 431, 748, keep=(3, 4, 5, 6, 7, 8)),
        use(424),
    )
    yield finish(
        s,
        "䭨",
        "食偏の頭は縦画、下は右上がりと右払い。" + desc,
        s.part("飼", 44277, 28, -78, 412, 839, keep=(4, 5, 6)),
        use(370),
        variation=1,
    )
    yield finish(
        s,
        "䭨",
        "食偏の頭は横画、下は横画二本。" + desc,
        s.part("餌", 44317, 28, -78, 412, 839, keep=(4, 5, 6, 7)),
        use(370),
        variation=0,
    )
    yield finish(
        s,
        "酅",
        desc,
        use(34, r=633),
        s.part("酅", 40950, 663, -76, 966, 820, keep=(2,)),
        variation=1,
    )
    yield finish(
        s,
        "𧢧",
        desc,
        use(30, r=502),
        s.part("覦", 37338, 532, -78, 963, 818, keep=(5, 6, 7, 8)),
    )
    yield finish(
        s,
        "𪈥",
        desc,
        use(30, r=499),
        ink(
            s.part("鵑", 46235, 524, -78, 977, 833, keep=(0, 1, 2, 3, 9, 10, 11)), 4, 1
        ),
    )
    yield finish(
        s,
        "𤳬",
        "田、山のない隹、冏の右を縦から横に折る",
        s.part("甿", 26976, 59, -22, 361, 763, keep=(1, 2, 3, 4, 5)),
        s.part("隻", 43180, 374, 363, 953, 840, keep=(2, 3, 4, 5)),
        use(384, False, 341),
    )
    yield finish(
        s,
        "𤼒",
        "疒の中の" + desc,
        s.part("痙", 27229, keep=(3, 5)),
        hill(s, 283, -78, 951, 678),
    )
    yield finish(
        s,
        "雟",
        "屮の下は隹の左払い。冏の右を縦から横に折る",
        s.part("雟", 43257, keep=(0, 1, 2, 3)),
        use(124, False, 266, 915),
    )

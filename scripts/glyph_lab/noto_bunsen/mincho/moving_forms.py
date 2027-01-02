"""The upper frame, the initial diagonal and the final turn of 䙴.

Select the three features separately for an MJ figure. The components are
drawn in Noto's CFF coordinates, before conversion to quadratic curves.
"""

from .alternates import END, curve, line, remap, start, window
from .registered_forms import finish
from .singles import Drawing, ink


def lid(s, full):
    if full:
        p = s.glyph("遷", 62816, variant=2)
        return [[start(385, 523), *p[3][41:65], END], *p[4:8]]
    p = s.glyph("遷", 62817, variant=3)
    return [[start(541, 515), *p[2][41:75], END], p[4], p[5]]


def shoulder(s, turn, joined=False, clear=False):
    data = s.glyph("遷", 62817, variant=3)
    p = data[2]
    parts = []
    if turn == "hook":
        stem = p[:28]
    else:
        if turn == "closed":
            stem = p[:18]
            parts.append(window(484, 231, 697, 320))
        else:
            stem = [
                *p[:6],
                line(423, 320),
                line(697, 320),
                line(697, 231),
                line(487, 231),
                line(423, 259),
                *p[6:18],
            ]
        stem.extend(
            [
                line(484, 202),
                line(697, 202),
                line(697, 169),
                line(708, 169),
                curve((730, 169), (755, 182), (755, 190)),
                line(755, 308),
            ]
        )
    if not clear:
        stem.extend(p[28:37])
        parts.append(data[3])
    else:
        stem.extend(
            [
                curve((766, 311), (769, 314), (773, 319)),
                line(710, 371),
                line(681, 349),
                line(458, 349),
                curve((481, 371), (501, 392), (518, 417)),
                line(708, 417),
                curve((763, 334), (842, 273), (917, 229)),
                *p[30:37],
            ]
        )
    if joined:
        stem.extend(
            [line(534, 446), line(585, 535), line(517, 535), line(471, 446), END]
        )
    else:
        stem.extend(
            [
                line(534, 446),
                line(551, 464),
                curve((576, 461), (585, 467), (592, 479)),
                line(493, 487),
                line(470, 446),
                END,
            ]
        )
    return [stem, *parts]


def core(s, box, full=False, turn="hook", *, joined=False, clear=False):
    x, b, r, t = box
    top = lid(s, full)
    base = shoulder(s, turn, joined, clear)

    # The left diagonal touches the upper frame only in the joined form.
    def point(i, j):
        return x + round((i - 251) * (r - x) / 715), b + round((j - 65) * (t - b) / 769)

    def cap(i, j):
        if j > 724 and i < 315 and x >= 218:
            i += 61
        return point(i, j)

    def lower(i, j):
        if j > 461 and i >= 850:
            j -= 16
        if t - b < 600 and 442 <= i < 605 and j > 465:
            j -= 10
        return point(i, j)

    paths = [remap(p, cap) for p in top] + [remap(p, lower) for p in base]
    return ink(
        paths, max(-4, round((715 - r + x) * 0.034)), round((769 - t + b) * 0.014)
    )


def draw(original):
    s = Drawing(original)
    for v, name, flat, turn in (
        (0, "上は襾、下は右をはねる", False, "hook"),
        (2, "上は覀、下は右をはねる", True, "hook"),
        (1, "上は覀、下の左を開く", True, "open"),
    ):
        yield finish(
            s,
            "䙴",
            name + "。上と中央の左払いを離す",
            core(s, (40, -60, 964, 840), flat, turn),
            variation=v,
        )

    yield finish(
        s,
        "僊",
        "人偏に襾。左払いを離し、内側の右をはねる",
        s.part("僊", 10621, keep=(3,)),
        core(s, (245, -56, 969, 834)),
        variation=4,
    )
    yield finish(
        s,
        "僊",
        "人偏に覀。左払いをつなげ、下の左を開く",
        s.part("僊", 10621, keep=(3,)),
        core(s, (250, -56, 969, 833), True, "open", joined=True),
        variation=6,
    )

    for v, full, turn, title in (
        (2, True, "hook", "覀、内側の右をはねる"),
        (0, False, "closed", "襾、内側を閉じる"),
        (1, False, "hook", "襾、内側の右をはねる"),
    ):
        yield finish(
            s,
            "蹮",
            "足偏、上は" + title + "。中央の左払いは離す",
            s.part("蹮", 39500, keep=(7, 8)),
            core(s, (322, -62, 972, 832), full, turn),
            variation=v,
        )
    for v, turn, top, dots in (
        (8, "closed", "巳", 1),
        (5, "hook", "左へはねる", 2),
        (7, "closed", "巳", 2),
    ):
        walk = (
            s.part("遷", 40574, keep=(0, 7))
            if dots == 1
            else s.part("遷", 62817, variant=3, keep=(0, 1, 6))
        )
        yield finish(
            s,
            "遷",
            ("一" if dots == 1 else "二")
            + "点のしんにょう。襾から払いを離す。下は"
            + top,
            walk,
            core(s, (251, 66, 966, 835), False, turn, clear=True),
            variation=v,
        )
    yield finish(
        s,
        "遷",
        "二点のしんにょう。覀から払う。下は巳、右払いを長く",
        s.part("遷", 62817, variant=3, keep=(0, 1, 6)),
        core(s, (251, 66, 966, 835), True, "closed", joined=True, clear=True),
        variation=6,
    )

    yield finish(
        s,
        "𢳍",
        "手偏に襾。上から離して払い、下は鉤",
        s.part("捍", 19012, 27, -77, 330, 837, keep=(4,)),
        core(s, (305, -52, 967, 837)),
    )
    yield finish(
        s,
        "𣘝",
        "木偏に襾。上から離して払い、下は鉤",
        s.part("朴", 20734, 32, -76, 342, 836, keep=(1,)),
        core(s, (305, -56, 966, 837)),
    )
    yield finish(
        s,
        "𣻝",
        "さんずいに襾。上から離して払い、下は鉤",
        s.part("湄", 23722, 36, -66, 305, 822, keep=(0, 1, 2)),
        core(s, (278, -56, 968, 836)),
    )
    yield finish(
        s,
        "𨝍",
        "おおざとの左に襾。上から離して払い、下は鉤",
        core(s, (30, -53, 659, 833)),
        s.part("都", 40811, 683, -77, 958, 814, keep=(4,)),
    )
    yield finish(
        s,
        "𪄷",
        "鳥の左に襾。上から離して払い、下は鉤",
        core(s, (31, -55, 490, 826)),
        ink(s.part("鳥", 46081, 477, -71, 967, 836), 7, 2),
    )
    yield finish(
        s,
        "𮂗",
        "示偏に襾。上から離して払い、下は巳",
        ink(s.part("礼", 28690, 33, -74, 368, 833, keep=(1,)), 6, 0),
        core(s, (308, -56, 962, 835), turn="closed"),
    )

    for v, full in ((0, False), (1, True)):
        yield finish(
            s,
            "褼",
            "衣偏に" + ("覀" if full else "襾") + "。中央の左払いを離して、下は鉤",
            s.part("裐", 36856, 33, -75, 366, 837, keep=(0,)),
            core(s, (327, -60, 967, 835), full),
            variation=v,
        )

    yield from travel(s)
    yield from bamboo(s)


def slim(s, full, turn):
    """Narrow forms for foot, leather and cloud. Keep the dot count independent."""
    p = s.glyph("躚", 39585)
    cap = s.part("韆", 43732, keep=(2, 3, 6, 7, 8)) if full else [p[4], p[5], p[8]]
    head = p[7]
    if full:
        head = [start(684, 545), line(647, 437), *head[2:40], line(748, 545), END]
    else:
        head = [
            start(675, 501),
            line(646, 437),
            *head[2:40],
            line(734, 472),
            curve((753, 472), (767, 476), (771, 486)),
            END,
        ]
    head = remap(
        head,
        lambda i, j: (max(509, i), min(532, j - 8 if i >= 850 and j >= 462 else j)),
    )
    if turn == "hook":
        return [*cap, head, p[6]]
    left = head[:8]
    if turn == "open":
        left.extend(
            [
                line(597, 293),
                line(786, 293),
                line(786, 225),
                line(660, 225),
                line(597, 253),
            ]
        )
    else:
        cap.append(window(653, 225, 786, 293))
    return [
        *cap,
        [
            *left,
            *head[8:20],
            line(653, 197),
            line(786, 197),
            line(786, 167),
            line(794, 167),
            curve((819, 167), (837, 178), (837, 183)),
            line(837, 290),
            *head[30:],
        ],
        p[6],
    ]


def travel(s):
    yield finish(
        s,
        "躚",
        "足偏に二点のしんにょう。襾から払いを離し、下は巳",
        s.part("躚", 39585, keep=(0, 1, 2, 3, 9)),
        slim(s, False, "closed"),
        variation=3,
    )
    yield finish(
        s,
        "櫏",
        "木偏に二点のしんにょう。襾から払いを離し、下は鉤",
        s.part("朴", 20734, 26, -78, 346, 833, keep=(1,)),
        s.part("躚", 39585, keep=(0, 1, 9)),
        slim(s, False, "hook"),
    )
    pieces = list(s.glyph("韆", 43732))
    q = pieces[5]
    # Keep the Japanese donor intact apart from the left shoulder.
    pieces[5] = [
        start(680, 532),
        line(644, 442),
        *q[2:5],
        curve((592, 354), (552, 307), (507, 274)),
        line(517, 262),
        *q[7:40],
        line(744, 532),
        END,
    ]
    yield finish(
        s, "韆", "二点のしんにょう。中央の左払いを覀につなぐ", pieces, variation=1
    )
    for v, turn, label in (
        (4, "hook", "一点、下は鉤"),
        (2, "open", "一点、下の左を開く"),
    ):
        outer = s.part("韆", 43732, keep=(9, 10, 11, 12))
        dots = ink(s.part("遷", 40574, 412, 565, 535, 799, keep=(0,)), 3, 1)
        yield finish(
            s,
            "韆",
            "革に覀、左払いをつなぐ。しんにょうは" + label,
            outer,
            dots,
            slim(s, True, turn),
            variation=v,
        )
    for v, turn, label in ((0, "hook", "一点、覀に鉤"), (1, "open", "二点、襾に己")):
        cloud = s.part("靉", 43513, 24, -41, 365, 840, keep=(7, 8, 9, 10, 14, 15, 16))
        for k in (1, 6):
            cloud[k] = remap(cloud[k], lambda i, j: (i, j - 25))
        cloud[4] = remap(cloud[4], lambda i, j: (35 + round((i - 40) * 0.87), j))
        dots = (
            s.part("躚", 39585, keep=(0, 1))
            if v
            else ink(s.part("遷", 40574, 403, 565, 536, 799, keep=(0,)), 3, 1)
        )
        yield finish(
            s,
            "𮧀",
            "雲にしんにょう" + label,
            cloud,
            dots,
            s.part("躚", 39585, keep=(9,)),
            slim(s, not v, turn),
            variation=v,
        )


def bamboo_top(s, b):
    return [
        ink(s.part("笆", 29600, x, b, r, 839, keep=(k,)), 3, 4)
        for k, x, r in ((3, 41, 505), (4, 486, 958))
    ]


def bamboo(s):
    yield finish(
        s,
        "𥱺",
        "竹の下の襾から払いを離し、下は鉤",
        *bamboo_top(s, 614),
        core(s, (41, -62, 957, 598), clear=True),
    )
    yield finish(
        s,
        "𦸊",
        "草冠の横画は左右に分ける。襾から払いを離し、下は鉤",
        *[
            p
            for a, r in ((53, 483), (509, 946))
            for p in (
                s.upright((a + r) // 2 - 31, 650, 835, 62),
                s.cross(a, r, 715, 0.56),
            )
        ],
        core(s, (41, -58, 958, 637), clear=True),
    )
    p, q = shoulder(s, "hook", joined=True)

    def low(i, j):
        return 42 + round((i - 251) * 1.28), 435 if j == 535 else 134 + round(
            (j - 65) * 0.55
        )

    yield finish(
        s,
        "𥶊",
        "竹冠と目。目の底から左へ払い、下に皿",
        *bamboo_top(s, 660),
        ink(s.part("目", 27746, 185, 412, 815, 640), 1, 7),
        ink([remap(p, low), remap(q, low)], -3, 5),
        ink(s.part("皿", 27671, 42, -48, 957, 99), 3, 9),
    )

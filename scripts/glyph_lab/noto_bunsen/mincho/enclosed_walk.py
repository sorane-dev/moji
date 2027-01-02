"""Nested movement radicals in small boxes and named variants of 遂."""

from .alternates import curve, line, remap
from .fragments import fit
from .inner_walk import lhs, rhs
from .paired_dots import walk
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㦁",
        "上を二点のしんにょうの連に。下は心",
        ink(s.part("連", 58799, 39, 258, 961, 839, variant=0), 0, 4),
        s.part("㦁", 3971, 55, -71, 956, 233, keep=(1, 2, 3, 4)),
    )
    for ch, left, r, v in (
        ("㰐", "木", 288, None),
        ("瓍", "玉", 260, None),
        ("𨯝", "金", 317, None),
        ("𦢪", "月", 281, 1),
        ("瀡", "氵", 274, 0),
        ("𤢩", "犭", 297, None),
        ("𩪷", "骨", 347, 1),
    ):
        mound = ink(s.part("隨", 43138, r + 36, -73, r + 194, 806, keep=(7,)), 5, 0)
        if left == "骨":
            mound[0][10:12] = [line(456, 211), line(456, 196)]
        yield finish(
            s,
            ch,
            f"{left}の右は隨。こざと偏のすぐ右に二点を並べる",
            lhs(s, left, r, 1 if left == "骨" else 5),
            mound,
            ink(
                s.part("隨", 43138, r + 180, -70, 970, 840, keep=(0, 1, 2, 3, 4, 5, 6)),
                6,
                0,
            ),
            variation=v,
        )
    for ch, word, cid, v in (("䭀", "迅", 62757, 0), ("䭤", "遣", 62809, None)):
        right = s.glyph(word, cid, 1)
        if ch == "䭀":
            right = list(right)
            right[3] = remap(right[3], lambda x, y: (x, y - 45 if y > 572 else y))
        yield finish(
            s,
            ch,
            "食偏の小さい横画を下の囲みから離す。右は二点しんにょうの" + word,
            ink(s.part("𩙿", 61408, 29, -76, 385, 839, keep=(1, 2, 3, 4)), 9, 1),
            s.cross(145, 276, 584, 0.465),
            ink(fit(right, 384, -72, 967, 827), 6, 0),
            variation=v,
        )
    yield finish(
        s,
        "䮱",
        "馬偏の下は四点。右は二点しんにょうの逐",
        ink(
            s.part("驛", 44958, 23, -69, 360, 820, keep=(0, 1, 2, 3, 10, 11, 12, 13)),
            4,
            1,
        ),
        rhs(s, "逐", 400, 6),
    )
    yield finish(
        s,
        "菦",
        "草冠は二つの十。近のしんにょうは二点",
        s.part("𨭬", 61293, 41, 633, 954, 838, keep=(3, 4)),
        ink(s.part("近", 62761, 46, -71, 960, 613, variant=1), 0, 4),
    )
    yield finish(
        s,
        "櫣",
        "木偏。右上の草冠は二つの十。下に二点しんにょうの連",
        lhs(s, "木", 326, 4),
        s.part("𨭬", 61293, 344, 654, 962, 839, keep=(3, 4)),
        ink(s.part("連", 58799, 346, -72, 968, 618, variant=0), 6, 3),
    )
    dots1, dots2, opening, top, lower, stroke = s.glyph("逢", 40342)
    lower = (
        lower[:7]
        + remap(lower[7:10], lambda x, y: (x, y + 15))
        + lower[10:23]
        + remap(lower[23:27], lambda x, y: (x - 19, y - 10 if y >= 394 else y))
        + lower[27:28]
        + remap(lower[28:31], lambda x, y: (x, y - 14))
        + lower[31:]
    )
    yield finish(
        s,
        "鬔",
        "髟の下の逢は二点しんにょう",
        ink(s.part("鬞", 45345, 47, 513, 948, 836, keep=(0, 1, 2, 11)), 1, 2),
        ink(fit([dots1, dots2, opening, top, lower, stroke], 49, -73, 966, 486), 0, 3),
    )
    yield finish(
        s,
        "𧖆",
        "虫偏。門の中の達は二点しんにょう",
        lhs(s, "虫", 340, 4),
        ink(s.part("闥", 42861, 369, -79, 950, 821), 6, 0),
    )
    a, b, p, u, v, w, q = s.glyph("邊", 40631)
    p = (
        p[:22]
        + remap(
            p[22:33], lambda x, y: (x + 8 if x < 747 else x, y + 17 if y <= 355 else y)
        )
        + p[33:]
    )
    q = q[:38] + remap(q[38:41], lambda x, y: (x - 14, y - 20)) + q[41:]
    yield finish(
        s,
        "𨇱",
        "足偏。邊の中は儿、その下に方。しんにょうは二点",
        lhs(s, "足", 343, 4),
        ink(fit([a, b, p, u, v, w, q], 369, -75, 973, 839), 4, 0),
    )
    yield finish(
        s,
        "𫋢",
        "虫偏。しんにょうは二点。尸の下は羊",
        lhs(s, "虫", 365, 3),
        ink(walk(s, 354, -71, 969, 822), 5, 0),
        ink(s.part("遅", 40432, 538, 64, 962, 832, keep=(1, 2, 3)), 9, 0),
    )
    for ch, v, x in (("燧", 3, 320), ("隧", 5, 299), ("鐩", 2, 361)):
        if ch == "隧":
            left = ink(s.part("院", 43014, 68, -76, 308, 818, keep=(3,)), 4, 0)
        else:
            left = lhs(s, "火" if ch == "燧" else "金", x + 12, 4)
        top = "八" if ch != "鐩" else "丷"
        if ch == "鐩":
            head = ink(
                s.part("逆", 62778, 563, 526, 906, 836, keep=(0, 1), variant=1), 7, 0
            )
        else:
            head = ink(s.part("分", 11147, x + 174, 556, 962, 832, keep=(0, 1)), 7, 1)
        p = s.glyph("遂", 62796, 2)[3]
        if ch == "隧":
            p = (
                p[:30]
                + [
                    curve((777, 256), (859, 155), (915, 85)),
                    curve((927, 110), (949, 127), (982, 132)),
                    line(985, 144),
                    curve((889, 200), (809, 279), (708, 354)),
                ]
                + p[32:]
            )
        if ch == "鐩":
            p = (
                p[:4]
                + [
                    line(944, 564),
                    curve((958, 564), (968, 568), (971, 579)),
                    line(887, 650),
                    line(841, 592),
                    line(326, 592),
                    line(334, 564),
                ]
                + p[10:]
            )
        body = ink(fit([p], x + 186, 43, 963, 670 if ch == "鐩" else 638), 6, 0)
        yield finish(
            s,
            ch,
            "豕の上は"
            + top
            + "。しんにょうは二点。最後の画は"
            + ("右払い" if ch == "隧" else "点"),
            left,
            ink(walk(s, x, -77, 964, 818), 5, 0),
            head,
            body,
            variation=v,
        )
    yield finish(
        s,
        "䙜",
        "衣偏の最初の画は縦。右の逢は一点しんにょう",
        lhs(s, "衤", 350, 4),
        ink(s.part("逢", 62788, 341, -68, 966, 837, variant=2), 5, 0),
        variation=1,
    )

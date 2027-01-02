"""A sloping top on 戶 and selected old-style forms of 麻 and 罒."""

from .alternates import END, curve, line, remap, start
from .fragments import fit
from .registered_forms import finish
from .shimesu import cap
from .singles import Drawing, ink


def door(s, ch, cid, mark, corner):
    paths = s.glyph(ch, cid)
    top = paths[corner]
    left = top[0][1][-1][0]
    x = left + 64
    # Use a single sloping top and an inner junction as in 戾,
    # shortened for the forms in the right half of a character.
    right = top[12][1][-1][0] - 21
    paths[corner] = [
        start(right, 837),
        curve((right - 121, 802), (x + 167, 763), (x, 746)),
        line(left, 775),
        *top[1:14],
        line(x, top[14][1][-1][1]),
        line(x, 724),
        curve((x + 172, 729), (right - 115, 748), (right + 10, 770)),
        curve((right + 42, 758), (right + 59, 759), (right + 66, 766)),
        END,
    ]
    return [r for j, r in enumerate(paths) if j != mark]


def thread(s, right=383):
    return s.part("縞", 31265, 32, -78, right, 837, keep=(0, 1, 8, 9))


def hemp(s, left, bottom=-78):
    paths = s.part("靡", 43566, left, bottom, 967, 838, keep=(0, 1, 2, 3, 4, 6, 7))

    def stretch(x, y):
        return x, y if y > 633 else round(y - (633 - y) * 1.29)

    return [remap(p, stretch) if i != 4 else p for i, p in enumerate(paths)]


def draw(original):
    s = Drawing(original)
    for c, cid, t, b in (
        ("㦿", 4038, 0, 3),
        ("㧀", 4039, 0, 4),
        ("㧁", 4040, 0, 3),
        ("㧂", 4041, 0, 7),
        ("㴜", 4950, 3, 7),
    ):
        yield finish(s, c, "戶の上を左に払う", door(s, c, cid, t, b))
    yield finish(
        s,
        "嬤",
        "麻の中を二つの十と四つの短い縦画に",
        s.part("嬤", 15239, keep=(1, 2)),
        s.part("麼", 46892, 307, -79, 972, 839),
    )
    yield finish(s, "䌕", "糸偏の小と麻の縦画", thread(s, 351), hemp(s, 297))
    yield finish(
        s,
        "䲈",
        "魚偏と麻の縦画",
        s.part("䲈", 9190, keep=(1, 2, 3, 4, 8, 9, 10, 11, 12, 13)),
        hemp(s, 346),
    )
    yield finish(
        s,
        "䍕",
        "罓の中を乂とし、氐の下を横画に",
        s.part("罓", 31773, 121, 528, 892, 827, keep=(0,)),
        ink(s.part("罓", 31773, 254, 570, 741, 758, keep=(1,)), 6, 6),
        s.part("氐", 22869, 91, -79, 962, 544),
    )
    a = s.glyph("䍚", 6667)
    yield finish(
        s,
        "䍚",
        "良の頭は短い縦画。罒との間は空ける",
        cap(s, 469, 459, 543),
        a[1:4],
        fit(a[4:], 135, 589, 910, 832),
    )
    a = s.glyph("䍗", 6664)
    yield finish(
        s,
        "䍗",
        "玄の頭を縦画に、下は二つの払い",
        s.part("玄", 26205, 49, -101, 959, 558),
        a[1:],
    )
    yield finish(
        s,
        "㼔",
        "上は日の中に人",
        s.part("㼔", 5513, keep=(0, 1, 2, 3, 7)),
        s.part("囚", 13119, 91, 386, 490, 808, keep=(1, 2)),
        ink(s.part("囚", 13119, 167, 474, 406, 703, keep=(0,)), 9, 6),
    )
    a = s.glyph("𭕄", 1366)
    yield finish(
        s,
        "𭕄",
        "三つの点を中央に揃える",
        fit([a[0]], 93, 249, 325, 626),
        fit([a[1]], 351, 294, 570, 677),
        fit([a[2]], 599, 201, 910, 696),
    )

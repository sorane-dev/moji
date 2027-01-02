"""兪, 俞 and their components. Keep the roof, lower dots and bent
strokes as independent choices, including both MJ forms of 緰.
"""

from .alternates import END, start
from .narrow_tiles import tile_side
from .registered_forms import finish
from .singles import Drawing, ink


def crown(s):
    return s.part("艹", 58886, 45, 623, 961, 835)


def draw(original):
    s = Drawing(original)
    for ch, cid, keep, left in (
        ("㡏", 3655, (7,), 369),
        ("㺄", 5351, (7,), 329),
        ("䃋", 5975, (7, 8), 354),
        ("䜽", 7765, (3, 4, 9, 10, 11), 366),
        ("䠼", 8028, (), 417),
        ("䤅", 8240, (3, 4, 5, 6, 7), 398),
        ("䩱", 8622, (7, 8, 9, 10), 403),
        ("𣈥", 60119, (6, 7, 8), 342),
        ("𧱬", 61094, (6,), 375),
    ):
        yield finish(
            s,
            ch,
            "右に兪、月に二点と折れ二つ",
            s.part("躬", 39621, 29, -77, 452, 843, keep=(1, 2, 3, 4))
            if ch == "䠼"
            else s.part(ch, cid, 32, -72, 402, 825, keep=keep)
            if ch == "䤅"
            else s.part(ch, cid, keep=keep),
            s.part("諭", 61772, left, -105, 996, 838, keep=(4, 5, 6, 7, 8, 11, 12)),
        )
    yield finish(
        s,
        "緰",
        "糸偏と人の屋根、月に二横と折れ二つ",
        s.part("縞", 31265, 35, -79, 382, 838, keep=(0, 1, 8, 9)),
        s.part("緰", 31172, 333, 470, 975, 842, keep=(1, 7)),
        s.part("緰", 31172, 397, -78, 675, 473, keep=(8, 9, 10)),
        s.part("諭", 61772, 672, -104, 999, 465, keep=(7, 8)),
        variation=1,
    )
    p = s.glyph("㢏", 3721)[3]
    yield finish(
        s,
        "㢏",
        "广の頭を縦にし下に兪",
        p[:2] + p[7:14] + p[24:],
        s.upright(480, 690, 843),
        s.part("瘉", 27327, 237, -107, 969, 645, keep=(0, 1, 2, 3, 4, 6, 7)),
    )
    yield finish(
        s,
        "㼶",
        "左に兪、瓦を右に",
        tile_side(s, 554, -78, 970, 822),
        ink(s.part("兪", 10907, 28, 491, 545, 834, keep=(0, 6)), 6, 0),
        s.part("諭", 61772, 64, -106, 524, 502, keep=(5, 6, 7, 8, 11)),
    )
    _, p, a, b, *_ = s.glyph("䬔", 8792)
    yield finish(
        s,
        "䬔",
        "風の脚の上に兪",
        [start(516, 134), *p[24:80], END],
        a,
        b,
        s.part("諭", 61772, 481, 74, 977, 835, keep=(4, 5, 6, 7, 8, 11, 12)),
    )
    yield finish(
        s,
        "䵉",
        "麻を二つの縦と払いに分け、下に兪",
        s.part("靡", 43566, 27, -80, 966, 846, keep=(4,)),
        s.part("靡", 43566, 224, 430, 949, 682, keep=(0, 1, 2, 3, 6, 7)),
        s.part("兪", 10907, 175, -110, 968, 417),
    )
    yield finish(
        s, "䕆", "離れた草冠の下に楡", crown(s), s.part("楡", 21617, 28, -99, 984, 598)
    )
    yield finish(
        s, "萮", "離れた草冠の下に兪", crown(s), s.part("兪", 10907, 50, -105, 972, 598)
    )
    yield finish(
        s,
        "𨵦",
        "門の中は兪",
        s.part("誾", 37902, keep=(6, 7, 8, 9, 10, 11)),
        s.part("兪", 10907, 187, -69, 809, 482),
    )

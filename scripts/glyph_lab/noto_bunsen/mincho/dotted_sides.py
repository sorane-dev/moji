"""Distinguish dot count in small 辶 components from the same shape in isolation."""

from .moving_forms import bamboo_top, core
from .paired_dots import walk
from .registered_forms import finish
from .singles import Drawing, ink


def rain(s):
    return s.part("霖", 43383, 40, 497, 963, 835, keep=(0, 1, 2, 3, 6))


def draw(original):
    s = Drawing(original)
    for c, word, cid, variant, dx, x, b in (
        ("㗓", "追", 62773, 1, 5, 310, -66),
        ("䊚", "追", 62773, 1, 5, 337, -68),
        ("韼", "逢", 40342, None, 6, 358, -70),
        ("㡝", "逢", 40342, None, 6, 342, -71),
        ("䗦", "逢", 40342, None, 6, 349, -68),
        ("䙜", "逢", 40342, None, 6, 347, -69),
        ("䃛", "連", 58799, 0, 6, 330, -69),
        ("䗢", "造", 62787, 1, 5, 356, -69),
        ("䑊", "遺", 62819, 1, 6, 326, -70),
        ("䪋", "遺", 62819, 1, 5, 386, -69),
        ("𡠙", "通", 62783, 1, 5, 371, -68),
    ):
        if c == "㗓":
            lhs = s.part(c, 2945, 60, 96, 326, 786, keep=(5, 6))
        elif c == "㡝":
            lhs = s.part(c, 3670, 53, -78, 347, 835, keep=(5,))
        elif c == "䊚":
            lhs = s.part("粒", 30436, 36, -80, 384, 837, keep=(1, 2, 5))
        elif c == "䃛":
            lhs = s.part("破", 28266, 36, -38, 362, 811, keep=(3, 4))
        elif c in "䗦䗢":
            lhs = s.part("𧒄", 61018, 34, -28, 388, 830, keep=(0, 1, 2))
        elif c == "韼":
            lhs = ink(s.part("音", 43826, 42, 3, 356, 836), 13, 0)
        elif c == "䙜":
            lhs = s.part("複", 36980, 32, -76, 349, 835, keep=(0,))
        elif c == "䪋":
            lhs = ink(s.part("革", 43580, 29, -74, 359, 826), 9, 0)
        elif c == "䑊":
            lhs = s.part("䐯", 6900, 34, -77, 313, 817, keep=(7, 8, 9))
        else:
            lhs = s.part("㛬", 3264, 34, -77, 348, 840, keep=(2, 5))
        yield finish(
            s,
            c,
            "右側を二点のしんにょうの" + word + "に",
            lhs,
            ink(s.part(word, cid, x, b, 969, 833, variant=variant), dx, 0),
            variation=0 if c in "䙜䗦" else None,
        )
    yield finish(
        s,
        "㵦",
        "氵の右のしんにょうは二点",
        s.part("㵦", 5034, 43, -81, 285, 830, keep=(0, 1, 2)),
        s.part("隨", 43138, 249, -73, 964, 835, keep=(0, 1, 2, 3, 4, 5, 6)),
    )
    yield finish(
        s,
        "㯾",
        "木偏と曹の間に二点",
        ink(s.part("㯾", 4655, 36, -80, 318, 836, keep=(12,)), 6, 0),
        ink(walk(s, 330, -79, 964, 792), 6, 0),
        ink(s.part("㯾", 4655, 524, 51, 959, 842, keep=range(1, 11)), 3, 0),
        variation=0,
    )
    yield finish(
        s,
        "𨓽",
        "二点のしんにょう、靑の下は円",
        walk(s),
        ink(s.part("靑", 43531, 332, 44, 959, 836), 6, 2),
    )
    yield finish(
        s,
        "𨖠",
        "二点のしんにょうの内側、先頭は左払い",
        walk(s),
        ink(s.part("𠂆", 59411, 305, 73, 941, 824), 4, 1),
        s.cross(486, 945, 651, 0.72),
        ink(s.part("甂", 26862, 435, 49, 955, 618, keep=(3, 4, 5, 6, 7, 8, 9)), 2, 3),
    )
    yield finish(
        s,
        "䨤",
        "雨の中を四つの横画に、迪は二点",
        rain(s),
        ink(s.part("迪", 62765, 53, -81, 956, 462, variant=1), 1, 5),
        variation=0,
    )
    yield finish(
        s,
        "䨨",
        "雨の中を四つの横画に、追は二点",
        rain(s),
        ink(s.part("追", 62773, 49, -71, 957, 469, variant=1), 1, 5),
        variation=0,
    )
    for ch, cid, keep, low in (("㷭", 5189, (0, 2), 319), ("䗬", 7413, (1, 2, 3), 316)):
        yield finish(
            s,
            ch,
            "上の逢を二点のしんにょうに",
            s.part(ch, cid, keep=keep),
            ink(s.part("逢", 40342, 47, low, 956, 840), 1, 5),
            variation=0 if ch == "㷭" else None,
        )
    yield finish(
        s,
        "𥳿",
        "上に竹、下の逸は二点のしんにょうに免",
        s.part("笙", 29638, 36, 567, 958, 837, keep=(1, 2)),
        ink(walk(s, 38, -75, 957, 534), 0, 6),
        ink(s.part("免", 10861, 338, 50, 932, 573), 5, 5),
    )
    yield finish(
        s,
        "䉦",
        "竹冠と二点のしんにょう。襾から払いを離し、下は鉤",
        *bamboo_top(s, 642),
        ink(s.part("遷", 62817, 42, -74, 957, 609, keep=(0, 1, 6), variant=3), 1, 4),
        core(s, (262, 61, 967, 621), clear=True),
    )
    yield finish(
        s,
        "䟍",
        "走の右、臱の中に儿",
        s.part("䟍", 7912, keep=(6,)),
        ink(s.part("臱", 33162, 449, 41, 968, 843), 6, 1),
    )
    yield finish(
        s,
        "𬮖",
        "門の中の漣は二点のしんにょう",
        s.part("闖", 42837, keep=(8, 9, 10, 11, 12, 13)),
        ink(s.part("㵦", 5034, 185, -30, 357, 494, keep=(0, 1, 2)), 4, 2),
        ink(s.part("連", 58799, 375, 24, 800, 465, variant=0), 3, 2),
    )

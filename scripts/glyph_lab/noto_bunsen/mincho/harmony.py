"""The short paired diagonals at the left of 雍."""

from .alternates import remap, shift
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    for ch, cid, keep, box, left, name in [
        ("㒕", 2604, (8,), (32, -78, 328, 834), 302, "人偏"),
        ("㙲", 3117, (7,), (36, 81, 303, 814), 314, "土偏"),
        ("噰", 12926, (7, 8), (53, 97, 289, 757), 306, "口偏"),
        ("澭", 24348, (0, 1, 2), (35, -69, 283, 834), 295, "さんずい"),
    ]:
        yield finish(
            s,
            ch,
            name + "の右は雍。亠は縦画で始め、左下は点と払い、隹の短い画は左払い",
            s.part(ch, cid, *box, keep=keep),
            ink(s.part("雍", 43217, left, -78, 971, 837), 6, 0),
        )

    for ch, under, cid, b, t, name in [
        ("㻾", "玉", 26216, 317, 271, "玉"),
        ("㽫", "田", 26957, 311, 293, "田"),
        ("䗸", "虫", 35789, 341, 322, "虫"),
        ("𢶜", "手", 18640, 337, 316, "手"),
    ]:
        body = s.part("雍", 43217, 40, b, 952, 840)
        body[:4] = ink(body[:4], 2, 1)
        body[4:6] = ink(body[4:6], 2, 6)
        body[4][7:9] = shift(body[4][7:9], -14, 0)
        body[:6] = [
            remap(p, lambda x, y, b=b: (x, y - round(26 * max(0, y - b) / (748 - b))))
            for p in body[:6]
        ]
        body[6] = fit(s.part("雍", 43217, keep=(6,)), 44, 742, 956, 845)
        body[6][6:7] = shift(body[6][6:7], 0, 13)
        base = ink(
            s.part(
                under,
                cid,
                51 if ch != "㽫" else 166,
                -75,
                956 if ch != "㽫" else 857,
                t,
            ),
            2,
            4,
        )
        if ch == "㻾":
            base[0] = ink(s.part("玉", 26216, 601, -26, 792, 68, keep=(0,)), 4, 3)[0]
            for j in (12, 18, 24):
                base[1][j : j + 1] = shift(base[1][j : j + 1], 0, 21)
        if ch == "𢶜":
            base[0][22:23] = shift(base[0][22:23], 0, 22)
            base[0][28:29] = shift(base[0][28:29], 0, 21)
        if ch == "䗸":
            base[1][:3] = remap(base[1][:3], lambda x, y: (x, y + 19 if y > 30 else y))
            base[1][30:32] = remap(
                base[1][30:32], lambda x, y: (x, y + 19 if y > 30 else y)
            )
        yield finish(
            s,
            ch,
            "縦画で始まる雍の左下は点と払い。隹の短い画は左払い。その下に" + name,
            *body,
            base,
        )

    # Here both pairs begin with a dot. The last long stroke is separate.
    roof = s.part("霋", 43358, 53, 529, 960, 841, keep=(5,))
    roof.extend(
        s.cross(l, r, y, 0.34) for l, r in [(199, 421), (577, 779)] for y in (529, 598)
    )
    yield finish(
        s,
        "𩆄",
        "雨冠の下は縦画で始め、左に点と払いを二組。右は隹で、短い画は左払い",
        roof,
        s.part("雍", 43217, 53, 414, 956, 514, keep=(6,)),
        ink(s.part("雍", 43217, 69, 172, 302, 393, keep=(5,)), 3, 3),
        ink(s.part("雍", 43217, 101, 4, 405, 304, keep=(5,)), 3, 3),
        ink(s.part("彡", 17356, 44, -78, 448, 155, keep=(2,)), 3, 4),
        ink(s.part("雍", 43217, 415, -77, 972, 400, keep=(0, 1, 2, 3)), 0, 3),
    )

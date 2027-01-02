"""舟 on the left, with a rising bar and a separate short upright below it."""

from .alternates import END, line, remap, start
from .boats import boat
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def post(s, x, y, t=842):
    p = s.upright(x, y, t, 61)
    return [line(x + 61, y), *p[5:7], p[1], line(x, y)]


def draw(original):
    s = Drawing(original)
    label = "舟偏の中は上に点、下に縦画"
    for c, cid, keep, r in (
        ("䑠", 6952, (2,), 490),
        ("䑡", 6953, (0, 3, 4), 410),
        ("䑢", 6954, (2,), 460),
        ("䑣", 6955, (0, 1, 2), 487),
        ("䑦", 6958, (2, 3, 4), 383),
        ("䑫", 6963, (2, 5, 6), 394),
        ("䑬", 6964, (0, 3, 4), 367),
        ("䑯", 6967, (0, 3, 4, 5), 390),
        ("䑲", 6970, (2, 3, 4), 426),
        ("䑼", 6983, (2,), 405),
        ("䒂", 6989, (0, 3, 4), 360),
        ("䒈", 6995, (0, 1, 4, 5, 6, 7, 8, 9), 424),
        ("䚀", 7566, (4, 5, 6, 7), 478),
    ):
        rhs = s.part(c, cid, keep=keep)
        if c == "䑯":
            rhs[0] = remap(rhs[0], lambda u, v: (u, v + 14))
            rhs[1][35:40] = [line(431, 269), line(492, 276), line(498, 301)]
        if c == "䒂":
            p = rhs[1]
            rhs[1] = [*p[:2], line(418, 476), line(470, 484), line(470, 500), *p[6:]]
        if c == "䒈":
            bar = rhs[6]
            left = remap(bar[7:19], lambda x, y: (x - 18 if x > 490 else x, y))
            rhs[6] = [
                start(611, 629),
                line(575, 579),
                *left,
                line(650, 549),
                line(659, 563),
                END,
            ]
            rhs.append([*bar[:7], line(701, 579), line(709, 549), *bar[19:]])
            rhs[1] = remap(rhs[1], lambda u, v: (u, v - 13))
            rhs[0] = remap(rhs[0], lambda u, v: (u + 9, v - 11))
        yield finish(
            s,
            c,
            label + ("。賁の十の下は二つの十" if c == "䒈" else ""),
            boat(s, r),
            rhs,
            variation=0 if c == "䑫" else None,
        )
    for c, source, cid, keep, x, r, w in (
        ("䑤", "仱", 9854, (0, 1, 3), 417, 399, 4),
        ("䑪", "拾", 18891, (0, 1, 2, 3), 406, 394, 3),
        ("䑳", "倫", 10328, range(6), 403, 389, 2),
        ("䑴", "其", 10929, None, 407, 381, 6),
        ("䒀", "符", 29663, None, 385, 364, 0),
        ("䒉", "舞", 33250, None, 363, 358, 4),
        ("𦨴", "同", 11947, None, 446, 414, 7),
    ):
        rhs = ink(s.part(source, cid, x, -77, 969, 836, keep=keep), w, 0)
        if c == "䒉":
            # The two strokes of 舛 leave a gap above the lower diagonal.
            a, inner, other = fit(rhs[7:], 358, -80, 969, 370)
            rhs[7:] = [
                [*a[:9], line(647, 260), *a[36:]],
                other,
                [start(673, 288), *a[12:35], line(711, 266), END],
                inner,
            ]
        if c == "䒀":
            rhs[:3] = ink(fit(rhs[:3], 389, -79, 963, 512), 8, 2)
            rhs[3] = ink(fit([rhs[3]], 375, 533, 651, 843), 6, 1)[0]
            rhs[4] = ink(fit([rhs[4]], 658, 532, 960, 844), 7, 1)[0]
        yield finish(
            s,
            c,
            label
            + "。右に"
            + (
                "今"
                if c == "䑤"
                else "合"
                if c == "䑪"
                else "侖"
                if c == "䑳"
                else source
            ),
            boat(s, r),
            rhs,
        )
    counter, j = s.part("䑥", 6957, keep=(2, 3))
    # Leave 及 a plain horizontal at the bend.
    upper = [start(601, 494), line(601, 748), line(784, 748), line(692, 494), END]
    lower = [start(620, 464), *counter[4:6], line(664, 321), END]
    yield finish(
        s,
        "䑥",
        label + "。及の二本目の横画を左の縦画につなぐ",
        boat(s, 425),
        upper,
        lower,
        j,
    )
    yield finish(
        s,
        "䑰",
        label + "。步の中央の縦画をはねる",
        boat(s, 408),
        s.part("䑰", 6968, keep=(3, 4, 7)),
        s.part("步", 22576, 554, 130, 757, 433, keep=(1,)),
    )
    yield finish(
        s,
        "䒄",
        label + "。冖の下は畐",
        boat(s, 411),
        s.part("冖", 10973, 435, 681, 969, 834),
        s.part("䒄", 6991, keep=(5, 6, 7, 8, 9, 10, 11)),
        s.cross(468, 919, 605, 0.71),
    )
    head = "。宀の頭は縦画"
    p, k = s.part("䑱", 6969, keep=(3, 4))
    p[13:13] = post(s, 635, 695)
    yield finish(s, "䑱", label + head, boat(s, 369), p, fit([k], 370, -76, 961, 601))
    parts = s.part("䑿", 6986, keep=(3, 4, 5, 6, 7))
    parts[1][16:18] = [line(576, 556), line(584, 527)]
    parts[-1][13:13] = post(s, 636, 700)
    yield finish(
        s,
        "䑿",
        label + head,
        boat(s, 389),
        fit(parts[:4], 374, -78, 951, 611),
        parts[-1],
    )
    flag, child = s.part("䑻", 6982, keep=(5, 6))
    child[21] = line(637, 9)
    child[22] = remap([child[22]], lambda u, v: (u, v - 4))[0]
    flag[0] = start(559, 703)
    flag[34:37] = [line(586, 622), line(610, 638), line(559, 703)]
    flag[18:20] = [line(604, 496)]
    flag[2:2] = post(s, 449, 651)
    yield finish(
        s,
        "䑻",
        label + "。方の頭は縦画",
        boat(s, 356),
        flag,
        fit([child], 634, -77, 962, 577),
    )
    bottom, counter, cap = s.part("䑹", 6978, keep=(5, 6, 7))
    cap[12:12] = post(s, 635, 720)
    yield finish(
        s,
        "䑹",
        label + head + "。火の下は又",
        boat(s, 371),
        bottom,
        counter,
        cap,
        ink(s.part("火", 24711, 407, 330, 958, 662), 7, 5),
    )
    band = s.glyph("䒆", 6993)[4]
    band = [*band[:2], *post(s, 481, 704), band[2], *band[30:]]
    band[14:19] = remap(band[14:19], lambda u, v: (u - 21, v + 9))
    ribs = s.part("䒆", 6993, keep=(5, 6, 7, 8, 9))
    band[11:14] = remap(band[11:14], lambda u, v: (u - 3, v + 8))
    band[21:23] = remap(band[21:23], lambda u, v: (u - 12, v))
    ribs[3][5] = line(521, 35)
    ribs[3][6] = line(518, 9)
    ribs[3][11] = remap([ribs[3][11]], lambda u, v: (u - 14, v - 3))[0]
    yield finish(s, "䒆", label + "。育の頭は縦画", boat(s, 335), ribs, band)

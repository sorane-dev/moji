"""Use separate choices for 自, the middle strokes and the walking radical."""

from .alternates import END, curve, line, remap, shift, start, window
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def low_end(path):
    """Keep the return stroke horizontal, without the small rising hook."""
    return (
        path[:24]
        + [
            line(867, 310),
            curve((922, 310), (939, 315), (939, 330)),
            curve((939, 349), (918, 356), (896, 353)),
        ]
        + path[30:]
    )


def falling():
    return [
        start(695, 391),
        line(679, 383),
        curve((717, 334), (782, 300), (847, 301)),
        curve((854, 319), (879, 333), (897, 339)),
        line(899, 349),
        curve((820, 349), (752, 361), (695, 391)),
        END,
    ]


def one_dot(s):
    dot, walk = s.glyph("違", 40479)[:2]
    return dot, remap(
        walk, lambda x, y: (round(0.846 * x) + 5 if y > 150 or x < 255 else x, y)
    )


def foot(s, one, *, hook=False):
    d = s.glyph("邊", 40631)[6]
    d[35] = curve((923, 273), (884, 293), (876, 295))
    if hook:
        d[38:41] = shift(d[38:41], -15, -17)
    return (
        one[:7]
        + [line(154, 77)]
        + d[8:45]
        + [
            curve((498, 163), (414, 88), (341, 55)),
            line(345, 43),
            curve((280, 53), (231, 77), (207, 101)),
            END,
        ]
    )


def joined(p, inner=2, legs=False):
    # The lower ends of the two uprights reach the horizontal of 冖.
    band = p[11:41] if legs else p[11:17] + p[34:41]
    outer = p[:4] + [line(395, 440), line(384, 440)] + band + [line(841, 440)] + p[48:]
    spaces = (
        [(469, 512), (541, 585), (614, 657), (686, 730)]
        if inner == 2
        else [(469, 540), (569, 634), (663, 730)]
    )
    return [outer, *(window(455, b, 780, t) for b, t in spaces)]


def separated(p, lines=2):
    boxes = (
        [(523, 574), (603, 652), (681, 730)] if lines == 2 else [(523, 611), (640, 730)]
    )
    return [p[:8] + p[44:], *(window(455, b, 780, t) for b, t in boxes)]


def short_strokes(s):
    a, b = s.glyph("邊", 62839, 1)[2:4]
    return shift(a, -13, -28), fit([b], 653, 288, 866, 385)[0]


def draw(original):
    s = Drawing(original)
    dot, one = one_dot(s)
    _, _, p, a, b, c, _d = s.glyph("邊", 40631)
    yield finish(
        s,
        "邊",
        "自と冖を中央で接続、下は儿と方。一点しんにょう",
        dot,
        p,
        a,
        b,
        c,
        foot(s, one, hook=True),
        variation=15,
    )
    dot, one = one_dot(s)
    p = s.glyph("邊", 40631)[2]
    yield finish(
        s,
        "邊",
        "自と冖を離し、儿の右を止めて方。一点しんにょう",
        dot,
        separated(p),
        [start(384, 440)] + low_end(p)[11:38] + [END],
        foot(s, one, hook=True),
        variation=11,
    )
    for variation in (14, 13, 16):
        a, b, left, right, f, b1, b2, m, b3 = s.glyph("邊", 62839, 1)
        if variation == 14:
            walk = [a, b, f]
            label = "二点しんにょう"
        else:
            dot, one = one_dot(s)
            base = (
                f[:4]
                + [curve((259, 51), (225, 71), (207, 101)), line(207, 372)]
                + one[1:7]
                + [line(154, 80)]
                + f[13:]
            )
            walk = [dot, base]
            label = "一点しんにょう"
        if variation == 16:
            top = [m]
            note = "自と冖を中央で接続"
        else:
            top = [m[:8] + m[26:], [start(371, 454)] + m[11:24] + [END]]
            note = "自と冖を離し"
        yield finish(
            s,
            "邊",
            note + "、下は八の右を点にして方。" + label,
            *walk,
            shift(left, -10, -10),
            fit([right], 651, 304, 861, 409),
            b1,
            b2,
            b3,
            top,
            variation=variation,
        )
    for variant, n in ((12, 2), (18, 1)):
        dot, one = one_dot(s)
        p = s.glyph("邊", 40631)[2]
        left, _ = short_strokes(s)
        yield finish(
            s,
            "邊",
            ("自" if n == 2 else "白")
            + "の左右を冖につなぎ、下は右払いの八と方。一点しんにょう",
            dot,
            joined(p, n),
            left,
            shift(falling(), -25, -8),
            foot(s, one),
            variation=variant,
        )
    for variant in (9, 10, 17):
        dot, one = one_dot(s)
        p = s.glyph("邊", 40631)[2]
        left, right = short_strokes(s)
        if variant == 9:
            top = joined(p, 1)
            caption = "白の左右を冖につなぎ"
        else:
            opening = [start(384, 440)] + p[11:17] + p[34:41] + [END]
            top = [*separated(p, 2 if variant == 10 else 1), opening]
            caption = ("自" if variant == 10 else "白") + "と冖を離し"
        if variant == 10:
            right = shift(falling(), -25, -8)
            caption += "、下は右払いの八と方"
        else:
            caption += "、下は八の右を点にして方"
        yield finish(
            s,
            "邊",
            caption + "。一点しんにょう",
            dot,
            top,
            left,
            right,
            foot(s, one),
            variation=variant,
        )

    yield from mouths(s)
    yield from neighbours(s)


def mouths(s):
    a, b, walk, h, j, k, l, r, u, roof = s.glyph("邉", 40629)
    # Keep the right sweep of 八 distinct from the short bar in 谷.
    lower = (
        r[:17]
        + [
            curve((805, 264), (740, 322), (692, 389)),
            line(673, 385),
            curve((697, 344), (722, 301), (767, 275)),
        ]
        + r[25:]
    )
    yield finish(
        s,
        "邉",
        "自と冖を離し、下は右払いの八と口。二点しんにょう",
        a,
        b,
        walk,
        h,
        j,
        k,
        l,
        lower,
        u,
        roof,
        variation=25,
    )
    for variant, n, connection in [
        (31, 2, "gap"),
        (29, 2, "middle"),
        (20, 1, "sides"),
        (22, 1, "gap"),
    ]:
        dot, one = one_dot(s)
        _, _, p, a, b, c, _ = s.glyph("邊", 40631)
        opening = [start(384, 440)] + p[11:17] + p[34:41] + [END]
        if connection == "sides":
            cap = joined(p, n)
            location = "の左右を冖につなぎ"
        elif connection == "middle":
            cap = [p[:17] + p[34:], a, b, c]
            location = "と冖を中央でつなぎ"
        else:
            cap = [*separated(p, n), opening]
            location = "と冖を離し"
        left, box = s.part("邉", 62829, 283, 49, 810, 392, keep=(1, 2), variant=5)
        right = ink(s.part("邊", 62839, 679, 229, 958, 367, keep=(3,), variant=1), 0, 3)
        yield finish(
            s,
            "邉",
            ("自" if n == 2 else "白")
            + location
            + "、下は八の右を点にして口。一点しんにょう",
            dot,
            one,
            cap,
            left,
            box,
            right,
            variation=variant,
        )
    for variant in (24, 17, 16):
        a, b, p, *_ = s.glyph("邊", 40631)
        if variant == 24:
            cap = joined(p, 1, legs=True)
            walk = one_dot(s)
            label = "白の左右を冖につなぎ、下は儿と口。一点しんにょう"
        elif variant == 16:
            outer = (
                p[:4] + [line(395, 440)] + low_end(p)[10:38] + [line(841, 440)] + p[48:]
            )
            cap = [
                outer,
                window(455, 469, 581, 512),
                window(641, 469, 780, 512),
                window(455, 541, 780, 584),
                window(455, 613, 780, 657),
                window(455, 686, 780, 730),
            ]
            walk = [a, b, s.glyph("邉", 40629)[2]]
            label = (
                "自の左右と中央を冖に通し、下は儿と口。儿の右端は止める。二点しんにょう"
            )
        else:
            cap = [*separated(p, 1), [start(384, 440)] + low_end(p)[11:38] + [END]]
            walk = [a, b, s.glyph("邉", 40629)[2]]
            label = "白と冖を離し、下は儿と口。儿の右端は止める。二点しんにょう"
        yield finish(
            s,
            "邉",
            label,
            *walk,
            cap,
            s.part("口", 11898, 412, 45, 844, 282),
            variation=variant,
        )


def neighbours(s):
    for ch, x, radical in (("𠑟", 245, "人偏"), ("𤄺", 260, "さんずい")):
        a, b, p, j, k, l, d = s.glyph("邊", 40631)
        p[22:33] = remap(
            p[22:33], lambda x, y: (x + 8 if x < 747 else x, y + 4 if y <= 355 else y)
        )
        p[35:37] = shift(p[35:37], -8, 14)
        d[35] = curve((923, 273), (884, 293), (876, 295))
        d[38:41] = remap(d[38:41], lambda x, y: (x - 14, y - 20))
        side = (
            ink(s.part("伍", 9894, 24, -76, 242, 834, keep=(2,)), 6, 0)
            if ch == "𠑟"
            else ink(s.part("沦", 23093, 27, -74, 258, 827, keep=(0, 1, 2)), 4, 0)
        )
        yield finish(
            s,
            ch,
            radical + "の右に邊。自と冖を中央で接続、下は儿と方。二点しんにょう",
            side,
            ink(fit([a, b, p, j, k, l, d], x, -75, 975, 839), 3, 0),
        )
    dot, one = one_dot(s)
    _, _, p, j, k, l, _ = s.glyph("邊", 40631)
    p[22:33] = remap(p[22:33], lambda x, y: (x, y + 5 if y <= 355 else y))
    p[35:37] = shift(p[35:37], -8, 3)
    body = [shift(dot, 0, -69), p, j, k, l, foot(s, one, hook=True)]
    yield finish(
        s,
        "籩",
        "竹冠の下に邊。自と冖を中央で接続、下は儿と方。一点しんにょう",
        s.part("籩", 30344, 41, 617, 957, 838, keep=(3,)),
        ink(fit(body, 42, -80, 971, 672), 0, 1),
        variation=3,
    )
    dot, one = one_dot(s)
    p = s.glyph("邊", 40631)[2]
    left, _ = short_strokes(s)
    outer, *openings = fit(joined(p, 1), 276, 347, 949, 762)
    cross = s.cross(318, 957, 760, 0.79)
    outer = cross[:4] + [line(581, 760)] + outer[1:-3] + [line(644, 760)] + cross[4:]
    yield finish(
        s,
        "𮟚",
        "一の下に白。左右を冖につなぎ、右払いの八と方。一点しんにょう",
        dot,
        foot(s, one),
        left,
        shift(falling(), -25, -8),
        outer,
        openings,
    )

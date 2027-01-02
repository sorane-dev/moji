"""Monthly radical variants. The right side and the marks in 月 vary independently."""

from .alternates import line, remap
from .chambers import paired
from .registered_forms import finish
from .singles import Drawing, ink


def moon(s, right=356):
    return s.part("膊", 32931, 32, -77, right, 817, keep=(7, 8, 9))


def dotted(s):
    return s.part("倗", 10291, 34, -77, 349, 820, keep=(2, 3, 5))


def draw(original):
    s = Drawing(original)
    bars = "月偏の中を二本の横画にする"
    for ch, cid, keep, r in (
        ("䏓", 6792, (0, 2), 394),
        ("𦛚", 60827, (0, 1, 2), 399),
        ("𦜖", 60830, (0, 1), 354),
        ("𦞙", 60834, (0, 4, 5, 6, 7, 8), 359),
        ("𦠜", 60839, (3, 4, 5, 6, 7), 354),
        ("𦢈", 60843, (0, 4, 5, 6), 351),
    ):
        yield finish(s, ch, bars, moon(s, r), s.part(ch, cid, keep=keep))
    yield finish(
        s,
        "䑃",
        bars + "。蒙は草冠を左右に分ける",
        moon(s, 348),
        *paired(s, 380, 953, 640, 835),
        s.part("䑃", 6920, keep=(2, 5, 6)),
    )
    yield finish(
        s,
        "膠",
        bars + "。羽の中は点と右上がりの横画",
        moon(s, 341),
        s.part("㬔", 4400, 338, -76, 975, 812, keep=range(7)),
        variation=2,
    )
    yield finish(
        s,
        "膧",
        bars + "。童の頭は縦画",
        moon(s, 374),
        ink(s.part("童", 29539, 374, -60, 965, 834), 3, 0),
        variation=0,
    )
    yield finish(
        s,
        "膵",
        bars + "。割れた草冠の下は縦画で始まる卒",
        moon(s, 354),
        *paired(s, 370, 969, 625, 841),
        s.part("膵", 33021, 374, -77, 965, 639, keep=(4, 5, 6)),
        variation=3,
    )
    yield finish(
        s,
        "𣎤",
        "月偏の中は二点。冖と又の下に革",
        dotted(s),
        s.part("冖", 10973, 366, 666, 965, 822),
        ink(s.part("矍", 28099, 401, 503, 921, 708, keep=(10, 11)), 2, 2),
        s.part("鞷", 43703, 352, -80, 974, 458, keep=(0, 1, 2, 3)),
    )
    yield finish(
        s,
        "𦝲",
        bars + "。右は曷",
        moon(s, 363),
        s.part("蝎", 36125, 354, -77, 971, 826, keep=range(4)),
    )
    yield finish(
        s,
        "𦠈",
        bars + "。右は矛の下に冏",
        moon(s, 339),
        ink(s.part("矛", 28125, 340, 448, 973, 824), 5, 8),
        ink(s.part("冏", 10961, 396, -79, 944, 437), 1, 3),
    )
    p = s.glyph("𦡆", 60840)
    a = p[0]
    aligned = [
        *a[:12],
        line(498, 142),
        line(553, 149),
        line(553, 176),
        *a[16:22],
        line(462, -70),
        line(517, -65),
        line(517, -18),
        *a[26:],
    ]
    yield finish(
        s,
        "𦡆",
        bars + "。穴の頭に縦画を立てる",
        moon(s, 333),
        aligned,
        p[4][:27] + [line(438, 735), *p[4][33:]],
        p[5],
        s.upright(602, 721, 843, 60),
    )
    _, _, outside, *rest = s.glyph("𦢊", 60844)
    sun = [*outside[:40], line(334, 139), *outside[61:]]
    yield finish(s, "𦢊", bars + "。右は暴", moon(s, 339), sun, rest)
    yield finish(
        s,
        "𦢫",
        bars + "。右は立で始まる龍。左下は二横",
        moon(s, 344),
        s.part("龍", 47367, 333, -77, 970, 835),
        variation=0,
    )
    a, b, c, d = s.part("龍", 63002, 248, 452, 683, 844, keep=(0, 1, 2, 3), variant=2)
    yield finish(
        s,
        "𦢫",
        bars + "。龍の左上は横画を二本。二本目を左右の縦画につなぐ",
        s.part("朧", 20715, keep=(1, 2, 3, 4, 5, 6, 9)),
        a,
        remap(b, lambda x, y: (x + 72 if x < 350 else x, y)),
        c,
        d,
        variation=1,
    )
    yield finish(
        s,
        "朓",
        "月の中の二横は右の縦画から離す。兆の左下の一画を縦画で止める",
        s.part("倗", 10291, 36, -78, 369, 824, keep=(5,)),
        s.cross(126, 262, 526, 0.49),
        s.cross(124, 262, 293, 0.49),
        s.part("脁", 32641, 352, -76, 968, 825, keep=(0, 1, 2)),
        variation=2,
    )

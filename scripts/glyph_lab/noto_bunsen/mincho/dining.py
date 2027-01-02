"""食 at the foot of a square, under a roof or after a radical."""

from .alternates import line, shift
from .chambers import paired
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)

    def dish(t=452, x=34, r=969, b=-76):
        return fit(s.glyph("饗", 44527)[:6], x, b, r, t, keep=False)

    def feast(x, b, r, t):
        return ink(s.part("食", 1390, x, b, r, t, variant=1), 3, 1)

    def nourish(l):
        return ink(s.part("養", 62940, l, -79, 970, 842, variant=1), 4, 0)

    dot, p, power, a, b = s.glyph("㔦", 2757)
    stem = (
        p[:2]
        + [line(353, 619), line(353, 680)]
        + p[4:16]
        + [line(293, 619)]
        + p[17:20]
        + [line(293, 526)]
        + p[21:56]
        + p[58:66]
        + [line(353, 526), line(353, 590)]
        + p[68:]
    )
    yield finish(
        s,
        "㔦",
        "羊の中を縦に通し、食の頭に横画を置く",
        shift(dot, -11, 12),
        stem,
        a,
        b,
        shift(power, 18, 0),
        s.cross(263, 378, 397, 0.32),
    )
    yield finish(
        s,
        "䑆",
        "月と養。羊の中央を立て、食の上に横画を置く",
        s.part("䑆", 6923, keep=(7, 8, 9)),
        nourish(373),
    )
    yield finish(
        s,
        "攁",
        "手偏と養。羊の中央を立て、食の上に横画を置く",
        s.part("攁", 19789, keep=(0,)),
        nourish(322),
    )
    yield finish(
        s,
        "䓹",
        "二つの十の下に食。頭に横画を置く",
        paired(s, 42, 956, 641, 838),
        feast(35, -79, 968, 633),
    )
    yield finish(
        s,
        "薞",
        "二つの十の下に歹と食。食の頭は横画",
        paired(s, 42, 956, 678, 838),
        s.part("殆", 22628, 35, -76, 424, 650, keep=(3,)),
        feast(378, -79, 969, 670),
    )
    yield finish(
        s,
        "䬤",
        "尸の下に食。頭に横画を置く",
        s.part("尿", 15787, keep=(2, 3)),
        feast(227, -78, 966, 539),
    )
    yield finish(
        s,
        "䬥",
        "弋の下に食。頭に横画を置く",
        s.part("䬥", 8811, keep=(0, 6)),
        dish(552),
    )
    arm, _, _, top, _, _ = s.glyph("䬩", 8815)
    yield finish(
        s,
        "䬩",
        "不の下に食。頭に横画を置く",
        arm,
        top[:10] + [line(533, 515)] + top[35:],
        dish(477),
    )
    yield finish(
        s,
        "䬭",
        "口と刀の下に食。頭に横画を置く",
        s.part("䬭", 8820, keep=(2, 3)),
        ink(s.part("刀", 11138, 461, 521, 929, 814), 2, 4),
        dish(499),
    )
    yield finish(
        s,
        "䭁",
        "折の下に食。頭に横画を置く",
        ink(s.part("折", 18754, 47, 419, 955, 838), 2, 4),
        dish(450),
    )
    yield finish(
        s,
        "䭆",
        "臣と人の下に食。頭に横画を置く",
        ink(s.part("臥", 33141, 87, 457, 966, 837), 2, 4),
        dish(431),
    )
    yield finish(
        s,
        "䭌",
        "胡の下に食。頭に横画を置く",
        ink(s.part("胡", 32574, 53, 437, 938, 839), 0, 3),
        dish(430),
    )
    yield finish(
        s,
        "䭕",
        "斬の下に食。頭に横画を置く",
        ink(s.part("斬", 20078, 47, 412, 966, 835), 0, 3),
        dish(390),
    )

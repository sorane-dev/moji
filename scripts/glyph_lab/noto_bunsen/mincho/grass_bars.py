"""Forms with a continuous bar above the main component."""

from .alternates import curve, line
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "藡",
        "草冠をつなぎ、適のしんにょうは一点",
        s.part("草", 33916, 43, 681, 956, 839, keep=(0,)),
        s.part("適", 40534, 37, -75, 964, 651),
        variation=3,
    )
    top, d, p, *rest = s.glyph("甍", 26888)
    foot = [
        *p[:7],
        curve((380, -20), (525, 4), (591, 26)),
        line(589, 44),
        *p[9:12],
        line(640, 18),
        curve((640, -49), (658, -66), (752, -66)),
        line(834, -66),
        curve((922, -66), (941, -57), (941, -32)),
        curve((941, -18), (934, -9), (916, 0)),
        line(913, 94),
        line(901, 95),
        curve((888, 30), (877, 0), (870, -2)),
        curve((865, -8), (847, -9), (822, -9)),
        line(744, -9),
        curve((713, -9), (706, -4), (706, 26)),
        line(706, 180),
        *p[20:],
    ]
    yield finish(
        s,
        "𣞑",
        "木の右に、草冠をつなぎ、瓦の右脚を水平に折ってはねる甍",
        s.part("𣖜", 60180, 35, -80, 382, 842, keep=(0,)),
        ink(fit([top, d, foot, *rest], 366, -81, 972, 840), 5, 0),
    )
    yield finish(
        s,
        "𦲸",
        "草冠をつないで下の横画に接し、雨の中に横画を左右二本ずつ",
        s.cross(105, 910, 701, 0.68),
        s.upright(308, 552, 837),
        s.upright(606, 552, 837),
        s.part("𦲸", 60908, keep=(6,)),
        *[s.cross(x, x + 184, y, 0.42) for x in [240, 568] for y in [120, 265]],
    )
    yield finish(
        s,
        "𨭬",
        "金偏に萬。草冠をつなぎ、田の左下を突き出さない",
        s.part("𨭬", 61293, keep=(0, 1, 2)),
        s.part("蠇", 36472, 406, -78, 971, 835, keep=(0, 4, 5, 6, 7, 8)),
    )

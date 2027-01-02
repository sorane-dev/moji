"""Variants with a central vertical or a gap above 冖."""

from .alternates import END, line, shift, start, window
from .borders import foot, one_dot, separated
from .compact import cell
from .fragments import fit, solid
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    p, q, *_ = s.glyph("臱", 33162)
    p[42:46] = [line(527, 409), line(527, 471)]
    q[22:23] = shift(q[22:23], 0, -13)
    white = [p, q, window(276, 502, 737, 598), window(276, 626, 737, 722)]
    yield finish(
        s,
        "𢣔",
        "忄の右は白の中央から冖へ縦画を通し、下は儿と方",
        s.part("㦬", 4019, 28, -76, 267, 838, keep=(5, 6)),
        s.part("㦬", 4019, 252, 456, 365, 665, keep=(4,)),
        ink(fit(white, 334, -77, 975, 842), 2, 0),
    )
    dot, one = one_dot(s)
    p = s.glyph("邊", 40631)[2]
    roof = [start(384, 440)] + p[11:17] + p[34:41] + [END]
    base = foot(s, one)
    base[38:41] = shift(base[38:41], 0, 28)
    yield finish(
        s,
        "𮞾",
        "一点しんにょう。白と冖を離し、すぐ下は縦画から始まる方",
        dot,
        base,
        fit(separated(p, 1), 406, 456, 871, 839),
        fit([roof], 272, 339, 958, 469),
    )
    a, b, _, _, _, _, d = s.glyph("邊", 40631)
    d[32:45] = [
        line(597, 254),
        line(919, 254),
        *shift(d[34:37], 0, 13),
        *shift(d[37:42], 0, 13),
        line(296, 283),
        line(305, 254),
        line(524, 254),
    ]
    yield finish(
        s,
        "𨗌",
        "二点しんにょう。人の下の短い横画から中央に縦画を下ろし、左右を十に。下は方",
        shift(a, -11, 0),
        shift(b, -17, 0),
        d,
        s.part("𠆢", 59434, 278, 548, 974, 839),
        s.cross(488, 757, 602, 0.47),
        solid(583, 395, 643, 621),
        s.upright(367, 335, 550, 58),
        s.cross(286, 545, 430, 0.48),
        s.upright(793, 335, 550, 58),
        s.cross(688, 954, 430, 0.48),
    )
    # In this form the right stroke of the top component bends to a hook.
    roof = s.glyph("宀", 15418)[0]
    legs = s.glyph("臱", 33162)[0]
    top = legs[10:42] + shift(roof[13:18], -4, -103) + [line(169, 409), END]
    top[0] = start(169, 409)
    top[26:28] = shift(top[26:28], -10, 12)
    yield finish(
        s,
        "噾",
        "口の右は宀に儿。右脚の先をはねて下に音。宀も音も縦画で始める",
        s.part("噾", 12951, 58, 59, 288, 757, keep=(3, 4)),
        ink(fit([top], 287, 529, 971, 843), 4, 3),
        s.upright(597, 463, 552, 60),
        s.cross(364, 910, 448, 0.64),
        s.part("噾", 12951, 333, -78, 963, 434, keep=(5, 6, 7, 8)),
    )
    yield finish(
        s,
        "𧬒",
        "言偏は横画で始める。右上は中に短い横画が二本、その下に罒と方",
        s.part("詞", 37701, 34, -76, 342, 828, keep=(0, 2, 3, 4, 5, 6)),
        cell(s, 463, 575, 843, 783, base=False),
        s.cross(537, 764, 692, 0.45),
        s.cross(537, 764, 594, 0.45),
        s.part("罒", 31772, 353, 298, 959, 549),
        s.part("臱", 33162, 322, -74, 973, 287, keep=(1,)),
    )

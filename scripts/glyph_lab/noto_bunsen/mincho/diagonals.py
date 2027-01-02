"""Differentiate the lower parts of 萬 and its variants."""

from .alternates import line, remap
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    *head, last = s.glyph("萬", 34381)
    bottom = (
        last[:3]
        + [line(417, 120), line(535, 240)]
        + last[5:41]
        + [line(472, 240), line(382, 118)]
        + last[43:]
    )
    yield finish(
        s,
        "萬",
        "草冠はつなげ、田の下を左斜めに下ろす。冂の横画を左に出さない",
        head,
        bottom,
        variation=2,
    )

    left, *right = s.glyph("藕", 35421)
    left = (
        left[:4]
        + left[30:53]
        + remap(left[53:57], lambda x, y: (x - 26, y))
        + left[57:]
    )
    yield finish(
        s,
        "藕",
        "草冠は二つの十。耒の最初の横画を右上がりにし、禺の横画は左に出さない",
        s.part("𨭬", 61293, 47, 673, 949, 844, keep=(3, 4)),
        left,
        right,
        variation=3,
    )

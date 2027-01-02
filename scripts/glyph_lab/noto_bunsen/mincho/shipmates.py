"""Keep independent MJ forms of 舸, 艕, 艝, 艥 and 艨."""

from .alternates import END, line, shift, start
from .boats import boat
from .chambers import paired
from .fragments import fit
from .registered_forms import finish
from .sailing import post
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    label = "舟偏は右上がりの横画の下に縦画。"
    frame = s.glyph("司", 11925)[1]
    frame[0:2] = [start(425, 779), line(433, 750)]
    yield finish(
        s,
        "舸",
        label + "可の右上を折る",
        boat(s, 459),
        s.part("舸", 33313, keep=(2, 3)),
        fit([frame], 446, -77, 963, 803),
        variation=2,
    )
    for v in (0, 1):
        dot, head, cover = s.part("艕", 33383, keep=(0, 4, 5))
        dot = fit([dot], 532, 520, 682, 655)[0]
        cover[1] = line(771, 656)
        roof = (
            s.part("狺", 25961, 429, 673, 943, 834, keep=(0, 1))
            if v
            else [[*head[:2], *post(s, 645, 702), *head[7:]]]
        )
        yield finish(
            s,
            "艕",
            label + "旁の最上部は" + ("二本の横画" if v else "縦画") + "。方の頭は縦画",
            boat(s, 399),
            dot,
            cover,
            roof,
            s.part("鎊", 41964, keep=(4,)),
            variation=v,
        )
    rain = s.part("艝", 33408, keep=(0, 1, 2, 3, 6))
    rain[2] = fit(rain[2:3], 724, 496, 897, 552)[0]
    yield finish(
        s,
        "艝",
        label + "雪の下の中央の横画は右の縦画で止める",
        boat(s, 418),
        rain,
        s.part("雪", 43277, 440, -77, 930, 315, keep=(4,)),
        variation=2,
    )
    rhs = s.part("擑", 19680, keep=(0, 2, 3, 4, 5, 6, 7, 8))
    del rhs[2][7:11]
    rhs[-1][0:2] = [start(640, 486), line(647, 458)]
    rhs[2][10:12] = shift(rhs[2][10:12], 0, -8)
    yield finish(
        s,
        "艥",
        label + "耳と戈の上の横画を二画に分ける。耳の下の横画は縦画で止める",
        boat(s, 381),
        fit(rhs, 371, -78, 970, 837),
        variation=0,
    )
    rhs = s.part("艥", 33429, keep=(0, 3, 4, 5, 6, 7, 8))
    del rhs[1][18:22]
    rhs[1][11] = line(351, 101)
    yield finish(
        s,
        "艥",
        label + "耳と戈の上の横画をつなぐ。耳の下の横画は縦画で止める",
        boat(s, 381),
        rhs,
        variation=1,
    )
    yield finish(
        s,
        "艨",
        label + "蒙の草冠を左右に分ける",
        boat(s, 395),
        *paired(s, 399, 958, 643, 835),
        s.part("艨", 33436, 486, 473, 812, 550, keep=(1,)),
        s.part("艨", 33436, keep=(4, 5)),
        variation=2,
    )
    p = s.glyph("艬", 33447)[5]
    top = [*p[:7], line(479, 546), *p[89:]]
    left = [
        start(445, 548),
        line(445, 405),
        line(377, 395),
        line(393, 329),
        line(657, 410),
        *p[78:88],
        END,
    ]
    right = [start(755, 368), *p[52:72], END]
    lower = [start(544, 376), *p[13:51], *p[72:76], END]
    dot = s.part("艬", 33447, 751, 1, 883, 87, keep=(2,))
    pairs = s.part("艬", 33447, keep=(6, 7))
    yield finish(
        s,
        "艬",
        label + "比の左下は右上がり。兔の点をはねの内側に置く",
        boat(s, 384),
        fit([top, *pairs], 377, 586, 924, 841),
        fit([left], 374, 351, 670, 577),
        fit([right], 690, 377, 962, 568),
        fit([lower, *s.part("艬", 33447, keep=(8, 9, 10))], 372, -80, 961, 345),
        dot,
    )

"""Small differences within a pair, with the same basic construction."""

from .alternates import line, shift, start
from .chambers import paired
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    bushes = ink(s.part("靡", 43566, 208, 519, 945, 682, keep=(0, 1, 2, 3, 6, 7)), 2, 1)
    bushes[1] = fit([bushes[1]], 192, 447, 332, 605)[0]
    bushes[2] = fit([bushes[2]], 553, 484, 678, 606)[0]
    bushes[3] = fit([bushes[3]], 794, 516, 954, 606)[0]
    bushes[4][9:13] = shift(bushes[4][9:13], -23, 0)
    yield finish(
        s,
        "黂",
        "麻の内側は𣏟、賁の草冠を二つの十に分ける",
        s.part("靡", 43566, keep=(4,)),
        bushes,
        s.part("黂", 46909, 288, 423, 845, 504, keep=(8,)),
        paired(s, 204, 929, 316, 409),
        ink(s.part("黂", 46909, 171, -79, 974, 299, keep=(0, 3, 4, 5, 6)), 1, 0),
        variation=1,
    )
    for n in (0, 1):
        a = s.glyph("辧", 40023)
        left = a[1:4]
        if n:
            v = a[2]
            left[1] = (
                v[:3]
                + [
                    line(177, 194),
                    line(177, -76),
                    line(189, -76),
                    *shift(a[5][11:12], -570, 1),
                    line(238, 217),
                ]
                + v[7:]
            )
        left = fit(left, 33, -76, 344 if n else 351, 830)
        right = fit([a[0], a[4], a[5]], 653 if n else 640, -77, 972, 834)
        m = s.glyph("㪱", 4294)[5]
        cut = [
            start(90, 503),
            *m[1:9],
            line(330, 574),
            line(347, 587),
            line(240, 610),
            line(240, 576),
            *m[16:],
        ]
        yield finish(
            s,
            "辬",
            "左右の辛と中央の文の頭はすべて縦画、左の辛の下を"
            + ("縦に通す" if n else "左に払う"),
            left,
            right,
            s.upright(464, 607, 823, 60),
            s.cross(355, 633, 597, 0.57),
            ink(fit([cut], 294, -67, 622, 556), -2, 0),
            variation=n,
        )

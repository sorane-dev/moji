"""Short straight stems and turned feet below the two 十 strokes."""

from .alternates import shift
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    p = s.glyph("𣏟", 60150)
    p[3] = shift(p[0], 430, 0)
    yield finish(
        s,
        "𨝵",
        "𣏟の右端は短い縦画。下の月の左端も縦画",
        fit(p, 39, 391, 601, 840),
        s.part("育", 32478, 117, -79, 577, 373, keep=(0, 1, 2)),
        s.part("鄫", 40893, 633, -78, 956, 809, keep=(1,)),
    )
    yield finish(
        s,
        "𩆤",
        "雨冠の下はさんずいと𣏟、下の月は左を払わず縦に",
        s.part("霅", 43341, 37, 514, 959, 838, keep=(0, 1, 2, 3, 8)),
        s.part("潸", 24257, 40, -72, 280, 457, keep=(0, 1, 2)),
        ink(s.part("潸", 24257, 269, 196, 949, 491, keep=(3, 4, 5, 6, 10)), 0, 1),
        ink(s.part("育", 32478, 355, -79, 899, 170, keep=(0, 1, 2)), 0, 1),
    )
    yield finish(
        s,
        "𤹴",
        "疒の内側は𣏟と女",
        s.part("痳", 27285, keep=(0, 2)),
        s.part("靡", 43566, 276, 329, 953, 673, keep=(0, 1, 2, 3, 6, 7)),
        s.part("侫", 10114, 250, -79, 965, 314, keep=(0, 1)),
    )
    for v in (0, 1):
        a = s.part("麻", 62990, variant=1)
        if v:
            a[3] = shift(a[0], 347, 0)
        b = (
            [
                s.upright(651, 463, 592, 54),
                s.cross(591, 768, 509, 0.35),
                s.upright(840, 463, 592, 54),
                s.cross(796, 964, 509, 0.36),
            ]
            if v
            else [
                s.upright(651, 463, 592, 54),
                s.upright(840, 463, 592, 54),
                s.cross(593, 960, 509, 0.56),
            ]
        )
        yield finish(
            s,
            "𪎰",
            "麻の中は𣏟。右端を"
            + ("縦で止め、賁の横画を分ける" if v else "曲げ、賁の横画をつなぐ"),
            fit(a, 27, -76, 581, 833),
            s.upright(741, 616, 839, 60),
            s.cross(619, 941, 685, 0.6),
            b,
            s.part("歕", 22546, 550, -76, 972, 431, keep=(0, 1, 4, 5, 6, 7)),
            variation=v,
        )

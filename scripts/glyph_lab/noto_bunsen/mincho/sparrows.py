"""Carry the leftward mark of 雀 into the narrow forms with 戈."""

from .alternates import END, curve, line, start
from .fragments import fit
from .herons import grass
from .registered_forms import finish
from .singles import Drawing, ink


def guard(s, x=40, y=-78, r=965, t=584):
    v = s.glyph("巀", 16591)
    # Use a hooked centre under 山. Keep the hook separate from the diagonal.
    (v[1],) = s.part("𨫠", 61268, 220, 419, 365, 598, keep=(2,))
    v[6] = [
        start(318, 309),
        line(221, 309),
        line(211, 313),
        curve((257, 328), (309, 350), (361, 377)),
        curve((355, 357), (337, 326), (318, 309)),
        END,
    ]
    p = v[7]
    v[7] = p[:2] + [
        line(348, 309),
        curve((374, 324), (414, 350), (435, 369)),
        curve((453, 369), (463, 373), (467, 383)),
        line(403, 400),
        curve((421, 411), (438, 422), (454, 435)),
        *p[5:],
    ]
    (v[3],) = fit([v[3]], 49, 379, 257, 552)
    (v[5],) = fit([v[5]], 522, -88, 958, 595)
    (v[0],) = fit([v[0]], 729, 414, 902, 582)
    return fit(v[:4] + v[5:], x, y, r, t)


def draw(original):
    s = Drawing(original)
    text = "雀の上を小とし、隹の短い画を左払いに"

    def mouth(x):
        return s.part("喝", 12550, 58, 69, x, 751, keep=(3, 4))

    def narrow(x):
        return ink(s.part("雀", 43188, x, -76, 970, 832), 5, 2)

    yield finish(
        s, "熦", text, s.part("熦", 25340, 33, -75, 375, 834, keep=(2, 8)), narrow(360)
    )
    yield finish(s, "𠻘", text, mouth(332), narrow(340))
    yield finish(
        s,
        "𪾻",
        text + "。下は目",
        ink(s.part("雀", 43188, 42, 283, 952, 838), 2, 4),
        s.part("䁿", 5896, 217, -77, 831, 255, keep=(6, 7, 8, 9)),
    )
    yield finish(s, "㘍", text, mouth(275), guard(s, 276, -76, 957, 836))
    yield finish(
        s,
        "𩟦",
        "食偏の頭は横画、下は横画二本。" + text,
        s.part("餌", 44317, 22, -78, 383, 839, keep=(4, 5, 6, 7)),
        guard(s, 361, -78, 967, 832),
    )
    yield finish(
        s,
        "巀",
        "山の下は雀と戈。" + text,
        s.part("巀", 16591, keep=(4,)),
        guard(s, 44, -79, 956, 575),
    )
    yield finish(
        s,
        "𡾃",
        "山と雀の右に戈。" + text,
        s.part("山", 15875, 50, 636, 576, 838),
        ink(s.part("雀", 43188, 32, -78, 561, 613), 5, 3),
        ink(s.part("戈", 18525, 564, -76, 971, 838), 7, 2),
    )
    yield finish(
        s, "𦿐", "草冠は二つの十。" + text, grass(s), guard(s, 34, -77, 957, 640)
    )
    yield finish(
        s,
        "𤻵",
        "病垂の頭は縦画。" + text,
        s.part("痙", 27229, keep=(3, 5)),
        guard(s, 278, -77, 964, 674),
    )
    yield finish(
        s,
        "蠽",
        text + "。下は虫二つ",
        guard(s, 37, 307, 954, 844),
        s.part("蠽", 36586, 46, -78, 962, 287, keep=(9, 10, 11, 12, 13, 14)),
    )
    yield finish(
        s,
        "𩯰",
        "髟の下は雀と戈。" + text,
        s.part("䭮", 8888, 41, 452, 967, 845, keep=(1, 2, 3, 8)),
        guard(s, 37, -78, 965, 424),
    )

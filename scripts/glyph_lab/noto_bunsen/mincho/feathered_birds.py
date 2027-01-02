"""The two sweeps of 羽 are independent of the short stroke on 隹."""

from .alternates import curve, line, remap
from .chambers import paired
from .fragments import fit
from .learning import upper
from .lintels import thread
from .lower_feathers import pair
from .registered_forms import finish
from .singles import Drawing
from .split_days import salt_radical


def pheasant(s, x, y, r, t, dx):
    h = round((t - y) * 0.42)
    return [
        *upper(s, x + dx, t - h, r - 23, t),
        *s.part("翟", 32035, x, y, r, t - h - 6, keep=(2, 3, 4, 5)),
    ]


def draw(original):
    s = Drawing(original)
    label = "翟は羽の左右とも二本の左払い。隹の短い画も左払い"
    yield finish(
        s,
        "㪬",
        label,
        pheasant(s, 27, -58, 552, 828, 6),
        s.part("㪬", 4289, keep=(3, 4)),
    )
    yield finish(
        s,
        "㺟",
        label,
        s.part("獟", 26138, 31, -79, 372, 835, keep=(4,)),
        pheasant(s, 349, -78, 965, 819, 26),
    )
    yield finish(
        s,
        "䌦",
        "糸偏の下は小。" + label,
        thread(s, 383),
        pheasant(s, 349, -78, 965, 819, 52),
    )
    yield finish(s, "䴞", label, salt_radical(s), pheasant(s, 424, -77, 957, 817, 31))
    for c, mark, with_grass in (
        ("䊮", "米", False),
        ("𥣞", "禾", False),
        ("𧅈", "禾", True),
        ("𧅛", "米", True),
    ):
        top = 633 if with_grass else 834
        left = (
            s.part("粹", 30510, 31, -79, 399, top, keep=(0, 1, 4))
            if mark == "米"
            else s.part("移", 29041, 29, -79, 413, top, keep=(1,))
        )
        crown = paired(s, 40, 961, 659, 841) if with_grass else []
        yield finish(
            s,
            c,
            ("草冠を十と十に分ける。" if with_grass else "")
            + mark
            + "の右は翟。"
            + label[2:],
            *crown,
            left,
            pheasant(s, 317, -78, 964, top - 8, 102),
        )
    p = s.glyph("翷", 32098)
    a = p[5]
    low = [
        *a[:37],
        curve((295, 234), (272, 118), (267, 80)),
        curve((286, 72), (302, 75), (313, 82)),
        line(319, 112),
        *a[41:],
    ]
    sweeps = pair(s, 535, -77, 956, 811)
    sweeps[1] = remap(sweeps[1], lambda x, y: (x + 18, y))
    sweeps[0][0:4] = remap(sweeps[0][0:4], lambda x, y: (x + 21 if x < 565 else x, y))
    yield finish(
        s,
        "翷",
        "米の下に舛。右の縦画の左に短い縦を下へ出す。羽は左右とも二本の左払い",
        remap(p[2], lambda x, y: (x + 11 if x <= 381 else x, y)),
        p[3:5],
        p[8],
        fit([low, p[9]], 37, -79, 531, 433),
        sweeps,
    )

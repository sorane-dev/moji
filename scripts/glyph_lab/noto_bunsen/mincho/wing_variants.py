"""Retain the neighbouring distinguishing features when changing 羽."""

from .alternates import END, remap
from .chambers import paired
from .lower_feathers import pair
from .registered_forms import finish
from .side_wings import upright_wings
from .singles import Drawing
from .split_days import cover


def draw(original):
    s = Drawing(original)
    step = s.part("蹋", 39430, keep=(3, 4, 5, 6))
    step[1][1:3] = remap(step[1][1:3], lambda u, v: (u + 10, v))
    step[1][15:17] = remap(step[1][15:17], lambda u, v: (u + 10, v))
    yield finish(
        s,
        "蹋",
        "冃の横画を左右の縦から離す。羽は左右それぞれ二本の左払い",
        step,
        cover(s, 438, 469, 921, 825),
        variation=2,
    )
    p = s.glyph("𧄍", 60990)
    soil = remap([*p[0][:21], END], lambda x, y: (x, y + 6))
    bridge, foot = p[1:]
    foot[20:22] = remap(foot[20:22], lambda x, y: (x - 38, y))
    foot[22:24] = remap(foot[22:24], lambda x, y: (x - 25, y - 16 if y > 235 else y))
    yield finish(
        s,
        "𧄍",
        "草冠は左右に分ける。羽は左右それぞれ二本の左払い",
        bridge,
        foot,
        soil,
        *paired(s, 43, 960, 699, 843),
        variation=2,
    )
    yield s.finish(
        "𮝞",
        "車の右に口と羽。羽は左右それぞれ二本の左払い",
        s.part("輥", 39817, 32, -78, 420, 839, keep=(0, 1, 2, 3, 4)),
        s.part("吴", 12011, 493, 479, 917, 818, keep=(0, 1)),
        upright_wings(s, 448, 968, -79, 453),
    )
    yield finish(
        s,
        "槢",
        "白の上は羽の中の短い横画をそれぞれ縦から離す",
        s.part("棟", 21387, 30, -79, 351, 840, keep=(0,)),
        s.part("槢", 21855, keep=(2, 3, 4)),
        s.bend(374, 559, 436, 778),
        s.bend(689, 864, 436, 778),
        *[
            s.cross(x, end, y, 0.61)
            for x, end in ((357, 535), (676, 841))
            for y in (482, 616)
        ],
        variation=3,
    )
    lower = s.part("穋", 29191, keep=(2, 3, 4))
    lower[0] = remap(lower[0], lambda u, v: (u, v - 12))
    yield finish(
        s,
        "穋",
        "羽は二本ずつの左払い。左右の縦画の下端をはねる",
        s.part("秵", 29033, 25, -78, 395, 835, keep=(0,)),
        lower,
        pair(s, 388, 476, 936, 814),
        s.part("会", 9909, 363, 236, 971, 464, keep=(1,)),
        variation=1,
    )

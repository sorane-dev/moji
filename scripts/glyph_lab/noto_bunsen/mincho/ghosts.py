"""Doubled bows, tripods and ghosts."""

from .alternates import shift
from .cauldrons import pot, twin_bows
from .platters import surround
from .post_lengths import standing
from .singles import Drawing, ink
from .soils import cap
from .strides import veil
from .wagons import split


def doubled(s):
    for ch, c, cid in (
        ("𩱡", "侃", 10057),
        ("𩱣", "沸", 23118),
        ("𩱤", "建", 17150),
        ("𩱧", "羔", 31882),
        ("𩱨", "辱", 40041),
        ("𩱮", "渠", 23658),
        ("𩱱", "毓", 22764),
        ("𩱲", "翟", 32035),
        ("𩱶", "霍", 43361),
    ):
        yield s.finish(
            ch,
            f"鬲と弓二つ、中に{c}",
            *twin_bows(s, 269, 747),
            s.part(c, cid, 281, 459, 737, 843),
            pot(s, 444),
        )
    yield s.finish(
        "𩱫",
        "弓二つの間に、二点のしんにょうの速。下は鬲",
        *twin_bows(s, 269, 747),
        ink(s.part("速", 62786, 293, 461, 725, 843, variant=1), 6, 1),
        pot(s, 444),
    )
    yield s.finish(
        "𩱥",
        "二つの弓、厽の下に三と鬲",
        *twin_bows(s, 275, 735),
        s.part("厽", 11839, 282, 637, 716, 843),
        *[
            s.cross(x, r, y, 0.42)
            for x, y, r in ((304, 590, 702), (337, 522, 684), (280, 449, 734))
        ],
        pot(s, 434),
    )
    yield s.finish(
        "𩱪",
        "二つの弓、且の下に丙と鬲",
        *twin_bows(s, 273, 733),
        s.part("且", 9541, 285, 637, 715, 843),
        s.part("丙", 9549, 305, 432, 695, 628),
        pot(s, 436),
    )
    yield s.finish(
        "𩱬",
        "臼の中に林、冖の中に鬲",
        *split(s, 133, 465, 882, 819),
        s.part("林", 20875, 264, 484, 744, 840),
        veil(s, 52, 332, 956, 512),
        pot(s, 400, 128, 876),
    )
    yield s.finish(
        "𩱰",
        "弓の間に者と水、下に鬲",
        *twin_bows(s, 265, 748),
        s.part("者", 32129, 273, 597, 734, 842),
        s.part("水", 22927, 278, 432, 737, 585),
        pot(s, 437),
    )


def ghost(s):
    p, *counters = s.part("魍", 45452, keep=(4, 5, 6, 7, 8))
    # Bring the upturned tip below the foot of the adjoining character.
    return [p[:18] + shift(p[18:20], 0, -24) + p[20:], *counters]


def spirit(s, t=489):
    return s.part("嵬", 16402, 44, -79, 953, t, keep=(1, 2, 3, 4, 5, 6))


def souls(s):
    yield s.finish(
        "𩱻",
        "鬼と卜の下を水平に",
        s.part("魁", 45421, keep=(3, 4, 5, 6, 7)),
        s.part("魁", 45421, 377, 75, 590, 313, keep=(2,)),
        s.upright(622, 54, 833),
        s.cross(654, 952, 443, 0.73),
    )
    yield s.finish(
        "𩲔",
        "鬼の中に払いと十のある厂",
        ghost(s),
        cap(s, 518, 914, 840),
        s.stroke("㇓", 455, 80, 632, 763),
        s.cross(565, 964, 469, 0.62),
        s.upright(737, 45, 684),
    )
    yield s.finish(
        "𩲘", "耂と鬼", s.part("耂", 32124, 44, 347, 962, 840), spirit(s, 533)
    )
    yield s.finish(
        "𩲛",
        "冂の中に横と交差を置き、下に鬼",
        *surround(s, 544, 835, 113, 907),
        s.cross(258, 736, 706, 0.54),
        ink(s.part("㐅", 2451, 237, 543, 767, 752), 5, 5),
        spirit(s, 539),
    )
    yield s.finish(
        "𩲬",
        "鬼の中に横と勿",
        ghost(s),
        s.cross(471, 967, 754, 0.7),
        s.part("勿", 11533, 475, 92, 954, 776),
    )
    yield s.finish(
        "𩳂",
        "鬼の中に壬と儿。壬の下の横画を長くして儿につける",
        ghost(s),
        standing(s, 474, 91, 946, 828, 451),
    )
    yield s.finish(
        "𩳘",
        "鬼の中に交差と朮",
        ghost(s),
        ink(s.part("㐅", 2451, 473, 566, 923, 838), 8, 4),
        s.part("术", 20727, 500, 96, 969, 576),
    )
    for ch, c, cid in (
        ("𩲠", "方", 20103),
        ("𩲵", "生", 26931),
        ("𩲷", "禾", 28945),
        ("𩳀", "至", 33166),
        ("𩳉", "舟", 33254),
        ("𩳍", "巠", 16659),
        ("𩳓", "里", 41263),
    ):
        yield s.finish(ch, f"鬼の中に{c}", ghost(s), s.part(c, cid, 492, 95, 953, 831))


def draw(original):
    s = Drawing(original)
    yield from doubled(s)
    yield from souls(s)

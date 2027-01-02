"""The extra bar below 山 and the inclination of the two ends of 壬."""

from .blades import weapon
from .fragments import fit
from .leaves import leaf
from .post_forms import narrow
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "澂",
        "山の下に横画を足さず、すぐ下を王にして最後を上げる",
        s.part("澂", 24275, keep=(0, 1, 2)),
        ink(s.part("岩", 15991, 316, 500, 636, 828, keep=(0,)), 11, 1),
        s.part("徴", 17493, keep=(1, 3)),
        variation=2,
    )
    yield finish(
        s,
        "癥",
        "山の下の一に続けて壬。頭は左払い、下の横画は水平",
        s.part("癥", 27527, keep=(0, 1, 2, 4, 5)),
        narrow(s, 392, -15, 703, 313, True, True),
        variation=2,
    )
    yield finish(
        s,
        "懲",
        "山の下の一に続けて壬。頭は左払い、下の横画は右上がり",
        s.part("懲", 18481, keep=(1, 2, 3, 4)),
        ink(s.part("徵", 17494, 36, 215, 966, 839), 0, 4),
        variation=6,
    )
    yield finish(
        s,
        "𢷸",
        "手偏に徵。山の下に一と壬があり、下の横画は水平",
        ink(s.part("攏", 19821, 34, -76, 261, 838, keep=(1,)), 6, 1),
        s.part("瀓", 24538, keep=(3, 6)),
        ink(s.part("徵", 17494, 218, -78, 698, 831, keep=(0, 2)), 5, 0),
        narrow(s, 394, -2, 693, 384, True, True),
    )
    yield finish(
        s,
        "𦼺",
        "左右に分けた草冠に十と戈。口の下は王にして下の横画は右上がり",
        *leaf(s, 647),
        ink(fit(weapon(s, 545), 55, -78, 951, 616), 0, 3),
        s.upright(272, 396, 614, 68),
        s.cross(92, 505, 490, 0.64),
        ink(s.part("口", 11898, 107, 201, 477, 340), 3, 7),
        ink(narrow(s, 58, -47, 479, 167, False), 0, 3),
    )

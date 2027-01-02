"""Closely stacked bamboo and speech forms at the regular master."""

from .alternates import remap
from .fragments import solid
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𥱅",
        "竹冠の下に人を二つ囲み、下に廾",
        s.part("箟", 29910, 36, 587, 961, 836, keep=(5, 6)),
        s.post(183, 224, 546, 60, True),
        s.bend(211, 790, 224, 546, 60),
        solid(204, 249, 818, 277),
        *[
            ink(s.part("巫", 16676, x, 304, x + 231, 494, keep=(1,)), 10, 6)
            for x in (280, 524)
        ],
        ink(
            [
                remap(
                    s.glyph("廾", 17158)[0],
                    lambda x, y: (
                        x,
                        round(95 + (y - 438) * 0.34)
                        if y < 440
                        else round(95 + (y - 438) * 0.31),
                    ),
                )
            ],
            0,
            5,
        ),
    )
    yield s.finish(
        "𥵶",
        "竹冠の下に典。八の両側の払いは上の横画とつなげる。最下段は舌",
        ink(s.part("笤", 29659, 36, 624, 958, 836, keep=(3, 4)), 0, 4),
        ink(s.part("典", 10931, 40, 332, 957, 621, keep=(2, 3, 4, 5, 6, 7, 8)), 0, 6),
        ink(s.stroke("㇒", 47, 145, 434, 349), 9, 6),
        ink(s.stroke("㇏", 609, 174, 945, 346), 7, 8),
        ink(s.part("乊", 9612, 312, 201, 663, 258, keep=(2,)), 4, 11),
        solid(463, 70, 527, 223),
        s.cross(192, 806, 129, 0.34),
        ink(s.part("口", 11898, 190, -73, 848, 94), 0, 7),
    )
    yield s.finish(
        "𨑂",
        "辛の下に口を置く形を上に一つ、下に二つ並べる",
        ink(s.part("辛", 39999, 58, 542, 941, 837), 0, 5),
        ink(s.part("口", 11898, 190, 377, 830, 510), 0, 8),
        *[
            unit
            for x in (53, 528)
            for unit in [
                ink(s.part("辛", 39999, x, 78, x + 423, 346), 5, 5),
                ink(s.part("口", 11898, x + 48, -69, x + 395, 84), 6, 7),
            ]
        ],
    )

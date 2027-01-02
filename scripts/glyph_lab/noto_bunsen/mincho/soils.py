"""Boxed fields and compounds with the earth radical."""

from .alternates import curve, line, remap, shift
from .corners import fence
from .crossed_hands import again, mu
from .crosses import upper
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .paired_months import friends
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from fields(s)
    yield from early(s)
    yield from villages(s)
    yield from sites(s)
    yield from walls(s)
    yield from heights(s)


def ground(s, r=366):
    return s.part("圦", 13241, 26, 75, r, 821, keep=(0,))


def floor(s, t=236, b=-48):
    return [
        s.cross(234, 760, round(b + (t - b) * 0.47), 0.64),
        s.cross(56, 950, b, 0.75),
        s.upright(465, b + 14, t),
    ]


def cap(s, x=331, r=903, t=836):
    return s.part("乊", 9612, x, t - 114, r, t, keep=(2,))


def fields(s):
    yield s.finish("𡈭", "囲いに獄", fence(s), s.part("獄", 26089, 177, 80, 825, 710))
    yield s.finish(
        "𡈱",
        "囲いの中に厶と出を置き、右に系",
        fence(s),
        mu(s, 199, 446, 487, 711),
        s.part("出", 11127, 207, 101, 479, 453),
        s.part("系", 30666, 497, 80, 814, 699),
    )
    yield s.finish(
        "𡈲",
        "上に因、下に因を二つ",
        s.part("因", 13129, 230, 407, 779, 829),
        *[s.part("因", 13129, x, -75, x + 435, 394) for x in (56, 516)],
    )
    yield s.finish(
        "𡈹",
        "田の四隅に木",
        fence(s),
        solid(466, 2, 528, 777),
        solid(134, 376, 850, 405),
        *[
            ink(s.part("木", 20718, x, y, x + 253, y + 279), 7, 5)
            for x in (188, 548)
            for y in (65, 427)
        ],
    )
    p = s.glyph("左", 16668)[0]
    yield s.finish(
        "𡉄",
        "左の工を土に替える",
        p[:8] + p[23:],
        s.cross(255, 901, 305),
        s.upright(533, -34, 532),
        s.cross(151, 956, -44, 0.9),
    )
    yield s.finish(
        "𡉉",
        "上に土、冂に横画を置く",
        s.part("土", 13234, 59, 457, 949, 834),
        s.part("冂", 10946, 211, -73, 832, 395),
        s.cross(311, 709, 175, 0.74),
    )


def early(s):
    p = s.glyph("延", 17140)[1]
    a = s.glyph("反", 11864)[0]
    yield s.finish(
        "𡊃",
        "左の反の払いを土の下へ延ばす",
        fit([a[:5] + a[18:]], 46, -74, 549, 817),
        ink(s.stroke("㇇", 144, -66, 539, 580), 5, 2),
        ink(
            fit(
                [[*p[:3], line(225, 91), *p[6:12], line(208, 167), *p[29:]]],
                189,
                -59,
                969,
                492,
                keep=False,
            ),
            6,
            1,
        ),
        s.part("土", 13234, 572, 105, 961, 832),
    )
    yield s.finish(
        "𡊊",
        "右上の左肩を開き、縦を下の口へ通す",
        ground(s, 392),
        s.part("叚", 11881, 462, 449, 925, 816, keep=(2,)),
        s.post(464, -75, 581, 64, True),
        s.bend(489, 858, -73, 278),
        solid(502, -9, 902, 21),
    )
    yield s.finish(
        "𡊬",
        "右の冖の下に几を置き、横を通す",
        ground(s, 302),
        s.part("冖", 10973, 324, 604, 961, 814),
        s.part("几", 11093, 236, -67, 967, 608),
        s.cross(327, 950, 283, 0.7),
    )
    p = s.glyph("袋", 36725)[1]
    yield s.finish(
        "𡊮",
        "土の下に二つの払いと衣の裾",
        s.part("土", 13234, 74, 491, 929, 835),
        ink(s.stroke("㇒", 67, 288, 489, 500), 6, 7),
        fit(
            [p[:3] + [line(592, 340), line(506, 384), line(412, 297)] + p[15:]],
            37,
            -76,
            954,
            438,
        ),
    )
    yield s.finish(
        "𡊽",
        "左に山と撇、才の形に添えて右に土",
        s.part("山", 15875, 80, 503, 497, 827),
        cap(s, 74, 449, 466),
        s.cross(49, 517, 236, 0.56),
        s.part("川", 16653, 68, -77, 352, 503, keep=(0,)),
        s.part("土", 13234, 468, -26, 964, 824),
    )


def villages(s):
    yield s.finish(
        "𡋨",
        "右に撇と横画、止の中の縦を上に通す",
        ground(s, 313),
        cap(s, 352, 911),
        s.cross(337, 959, 547, 0.68),
        s.cross(246, 963, -37, 0.74),
        solid(590, -27, 654, 756),
        s.cross(625, 903, 272, 0.63),
        s.upright(406, -25, 388),
    )
    yield s.finish(
        "𡋪",
        "卜と囲いに又、下に土",
        *upper(s, 454, 634, 876, 841),
        s.post(154, 166, 684, 64, True),
        s.bend(166, 790, 170, 650),
        again(s, 284, 216, 722, 590),
        floor(s, 186),
    )
    p, a, b = s.glyph("丣", 9562)
    yield s.finish(
        "𡋲",
        "二本の縦は真直ぐに下ろし、下を土とする",
        fit(
            [
                p[:10]
                + [
                    line(357, 238),
                    line(357, 83),
                    line(369, 83),
                    curve((398, 83), (420, 95), (422, 102)),
                ]
                + p[14:16]
                + shift(p[16:19], 0, 161)
                + p[19:],
                a,
                b,
            ],
            46,
            277,
            953,
            825,
        ),
        floor(s, 249),
    )
    yield s.finish(
        "𡋶",
        "聿の右下に点",
        ground(s, 295),
        s.part("聿", 32380, 319, -81, 964, 838),
        drop(s, 627, -31, 896, 77),
    )
    yield s.finish(
        "𡋸",
        "右に撇と从を置き、下を鉤で払う",
        ground(s, 295),
        cap(s),
        s.cross(323, 965, 273, 0.69),
        s.stroke("㇟", 559, -59, 955, 770),
        *[
            ink(s.part("巫", 16676, x, 337, x + 236, 694, keep=(1,)), 8, 3)
            for x in (317, 683)
        ],
    )
    yield s.finish(
        "𡌖",
        "撇と横の下に曲がり、中央に縦、横を二本通す",
        ground(s, 290),
        s.part("𠂉", 59413, 274, 446, 958, 846),
        s.part("風", 44099, 295, -78, 961, 588, keep=(3,)),
        *[s.cross(298, 961, y, 0.55) for y in (185, 372)],
        solid(582, -74, 641, 556),
    )
    yield s.finish(
        "𡌙",
        "上を左右に開き、下は二つの口を左の縦で結ぶ",
        ground(s, 269),
        ink(s.stroke("㇒", 264, 483, 461, 762), 8, 2),
        s.cross(517, 778, 765, 0.59),
        ink(s.stroke("㇏", 694, 523, 981, 790), 5, 2),
        s.post(389, -81, 510, 62, True),
        *[s.bend(430, 801, y - 45, y + 169) for y in (-10, 316)],
        *[solid(422, y, 831, y + 28) for y in (-12, 316)],
    )


def sites(s):
    yield s.finish(
        "𡌞",
        "尸の下に鉤と土",
        ground(s, 293),
        s.part("居", 15796, 232, -72, 919, 825, keep=(2, 3)),
        s.stroke("㇆", 372, -77, 941, 512),
        s.part("土", 13234, 432, 52, 802, 399),
    )
    yield s.finish(
        "𡌱",
        "右上に撇と从、その下に横画と鉤",
        ground(s, 313),
        cap(s),
        solid(586, 368, 649, 752),
        *[
            ink(s.part("巫", 16676, x, 425, x + 224, 699, keep=(1,)), 7, 3)
            for x in (331, 686)
        ],
        s.part("甹", 26966, 308, -74, 958, 452, keep=(0,)),
    )
    yield s.finish(
        "𡍐",
        "土の下に外を囲う",
        s.part("土", 13234, 67, 540, 933, 841),
        s.part("囗", 13116, 134, -77, 903, 500),
        s.part("外", 14030, 216, 46, 779, 409),
    )
    p = s.glyph("㢴", 3760)[0]
    yield s.finish(
        "𡍯",
        "上の折れと鉤の中に二つの交差を囲い、下に土",
        p[:1]
        + [line(210, 686), line(210, 435), line(272, 435), line(272, 478)]
        + p[5:18]
        + [line(272, 507), line(272, 619)]
        + p[20:],
        mouth(s, 203, 180, 719, 414),
        *[ink(s.part("㐅", 2451, x, 250, x + 179, 351), 7, 6) for x in (274, 425)],
        s.part("土", 13234, 117, -57, 603, 182),
    )


def wings(s, x=392, y=179, r=613, t=412):
    return [
        ink(s.stroke("㇒", 53, y, x + 58, t), 6, 6),
        ink(s.stroke("㇏", r - 66, y + 6, 953, t), 6, 10),
    ]


def upper_grid(s):
    return [
        cap(s, 115, 836),
        s.cross(57, 946, 626, 0.66),
        s.part("日", 20195, 211, 272, 839, 587),
        solid(461, 316, 525, 761),
    ]


def walls(s):
    yield s.finish(
        "𡍴",
        "上の縦は日で止め、左右に開き土を置く",
        *upper_grid(s),
        *wings(s, 389, 136, 613, 317),
        floor(s, 236),
    )
    yield s.finish(
        "𡍺",
        "撇の下の東の縦を土へ通す",
        *upper_grid(s),
        *wings(s, 451, 145, 556, 311),
        solid(461, -36, 525, 343),
        s.cross(279, 700, 75, 0.64),
        s.cross(55, 949, -49, 0.76),
    )
    yield s.finish(
        "𡎫",
        "右は撇と横、中央の縦を凵の底へ通し、人を二つ添える",
        ground(s, 329),
        cap(s),
        s.cross(337, 970, 585, 0.64),
        s.post(355, -78, 516),
        s.post(851, -78, 518),
        solid(377, -13, 873, 16),
        solid(601, -5, 662, 753),
        *[
            ink(s.part("巫", 16676, x, 64, x + 139, 498, keep=(1,)), 8, 2)
            for x in (438, 691)
        ],
    )
    yield s.finish(
        "𡎱",
        "卜の下で二つの交差を囲い、左右に開き土を置く",
        *upper(s, 454, 639, 885),
        mouth(s, 158, 262, 877, 678),
        *[ink(s.part("㐅", 2451, x, 347, x + 278, 573), 8, 4) for x in (259, 471)],
        *wings(s, 384, 135, 614, 320),
        floor(s, 243),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡎸",
        "廿と口の中央を縦に貫き、横を引き大の裾と土を置く",
        s.part("廿", 17159, 74, 596, 930, 837),
        mouth(s, 181, 356, 864, 573),
        solid(467, 478, 532, 662),
        s.cross(46, 966, 293, 0.64),
        ink(fit([p[:3] + p[5:13] + p[17:]], 40, 148, 961, 489), 3, 7),
        floor(s, 231),
    )


def heights(s):
    yield s.finish(
        "𡎾",
        "勹の中の月二つはどちらも中を二点にする",
        ground(s, 290),
        fit(
            [
                remap(
                    s.glyph("勹", 11526)[0],
                    lambda x, y: (x - 83 if x < 400 and y > 560 else x, y),
                )
            ],
            271,
            -79,
            977,
            839,
        ),
        friends(s, 328, 47, 815, 590),
    )

    yield s.finish(
        "𡎿",
        "左に立を添え右に尼、下に土",
        s.part("立", 29488, 46, 633, 392, 838, keep=(1,)),
        drop(s, 86, 312, 194, 591),
        ink(s.stroke("㇓", 187, 283, 328, 595), 8, 3),
        s.stroke("㇀", 49, 184, 387, 330),
        s.part("尼", 15783, 385, 207, 965, 812),
        floor(s, 251),
    )
    yield s.finish(
        "𡏫",
        "右に歹と刂、下に木",
        ground(s, 250),
        s.part("歹", 22610, 281, 345, 674, 805),
        s.part("列", 11170, 696, 373, 944, 833, keep=(0, 1)),
        s.part("木", 20718, 287, -78, 967, 426),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡏳",
        "廿と中の下、左右の点の間に人を置き下を土とする",
        s.part("廿", 17159, 61, 598, 944, 840),
        mouth(s, 191, 342, 855, 574),
        ink(fit([p[:3] + p[5:13] + p[17:]], 42, 144, 966, 413), 5, 8),
        solid(464, 307, 530, 641),
        drop(s, 197, 218, 352, 331),
        ink(s.stroke("㇒", 653, 221, 832, 338), 7, 3),
        floor(s, 212),
    )

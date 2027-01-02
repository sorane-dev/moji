"""Variants of the short-tailed bird and rain."""

from .alternates import line
from .fragments import fit, solid
from .groves import grass
from .jade import bar
from .lips import drop
from .outstretched import branches, broad
from .pinnacles import bird
from .pits import pit
from .rank_strokes import shoulders
from .singles import Drawing, ink
from .sprouts import shelter
from .towns import slope
from .tracks import month
from .trails import move
from .walking import high, tight


def rain(s, b=454):
    return s.part("靈", 43510, 38, b, 961, 834, keep=(0, 1, 2, 3, 12))


def tails(s, x, b, r, t):
    w = (r - x) // 2
    return [
        ink(s.stroke("㇒", x, b, x + w - 55, t), 9, 6),
        drop(s, x + w + 52, b + 7, r, t - 6),
    ]


def first(s):
    yield s.finish(
        "𩁛",
        "亠と二口、羊、右に隹",
        bar(s, 42, 727, 506, 838),
        *tight(s, 98, 570, 462, 724),
        *tight(s, 87, 386, 474, 553),
        s.part("羊", 31866, 43, -76, 519, 362),
        bird(s, 488),
    )
    yield s.finish(
        "𩁩",
        "草冠、囲みの木と用、右に隹",
        *grass(s, 39, 673, 508, 837)[:3],
        s.part("困", 13154, 77, 319, 491, 673),
        *month(s, 92, -75, 489, 290),
        s.upright(252, -54, 236),
        bird(s, 496),
    )
    yield s.finish(
        "𩁰",
        "上は人と廿の組を二つ。下に隹と囧",
        ink(s.part("莝", 34080, 36, 701, 490, 837, keep=(2,)), 1, 7),
        ink(s.part("侖", 10086, 505, 700, 955, 841, keep=(1,)), 5, 6),
        *[
            g
            for x in (61, 538)
            for g in (
                s.upright(x + 66, 526, 708, 54),
                s.upright(x + 259, 526, 708, 54),
                s.cross(x, x + 410, 620, 0.45),
                solid(x + 79, 557, x + 280, 582),
            )
        ],
        s.part("隻", 43180, 45, 201, 915, 511, keep=(2, 3, 4, 5)),
        ink(s.part("囧", 13142, 103, -74, 941, 180), 2, 6),
    )


def lightning(s, b=-53, t=387):
    return [
        s.part("𦥑", 60853, 103, b + 51, 424, t - 18, keep=(0,)),
        s.part("𦥑", 60853, 566, b + 60, 886, t - 37, keep=(1,)),
        ink(s.stroke("㇟", 454, b, 957, t + 9), 5, 4),
    ]


def shower(s):
    for k, ch in enumerate("𩂒𩂵"):
        yield s.finish(
            ch,
            "雨冠の下で巳を尸で囲む" if k else "雨冠の下で巳を厂で囲む",
            rain(s, 444),
            s.part("尸", 15778, 40, -69, 932, 432)
            if k
            else s.part("厂", 11750, 40, -69, 932, 431),
            ink(s.part("巳", 16686, 266, -54, 959, 189 if k else 335), 2, 4),
        )
    frame, hook, *_ = month(s, 244, -76, 753, 305)
    frame[0:] = s.post(244, -76, 266)
    hook[10:14] = [line(753, 218), line(694, 262)]
    yield s.finish(
        "𩂪",
        "雨冠。八の間に短い横画を置き、内側の月は縦で止める",
        rain(s, 457),
        ink(s.stroke("㇒", 44, 113, 400, 395), 10, 6),
        ink(s.stroke("㇏", 588, 113, 951, 402), 10, 6),
        s.cross(441, 663, 379, 0.42),
        frame,
        hook,
        solid(278, 147, 731, 172),
        solid(278, 47, 731, 72),
    )

    yield s.finish(
        "𩂬",
        "雨冠、電の下寄りに横画",
        rain(s, 493),
        *high(s, 143, 142, 808, 424),
        ink(s.stroke("㇟", 443, -61, 936, 483), 4, 4),
        s.cross(48, 833, 58, 0.52),
    )
    yield s.finish(
        "𩃓", "雨冠、臼の中に縦曲げ鉤", rain(s, 428), *lightning(s, -61, 394)
    )
    yield s.finish(
        "𩃿",
        "雨冠、横を三本ずつ左右に向ける",
        rain(s, 511),
        s.post(204, 283, 501),
        *[s.cross(227, 755, y, 0.39) for y in (445, 375, 306)],
        s.upright(819, 211, 500),
        s.part("厂", 11750, 60, -72, 892, 257),
        s.bend(253, 778, -75, 135),
        *[solid(269, y, 802, y + 22) for y in (32, -43)],
    )
    yield s.finish(
        "𩄉",
        "雨冠、夕と右の払いの下に日",
        rain(s, 530),
        s.part("夕", 14028, 39, 91, 501, 534),
        s.cross(613, 872, 430, 0.57),
        s.stroke("㇏", 542, 90, 972, 528),
        s.stroke("㇒", 703, 284, 877, 465),
        *high(s, 254, -69, 794, 269),
    )
    yield s.finish(
        "𩄥",
        "雨冠に己、凵の内側に縦と四本の短い横",
        rain(s, 476),
        ink(s.part("己", 16684, 121, 201, 952, 454), 2, 4),
        pit(s, 103, 940, 165, -71),
        s.upright(458, -22, 168),
        *[s.cross(x, x + 231, y, 0.4) for x in (192, 552) for y in (103, 46)],
    )
    yield s.finish(
        "𩄫",
        "雨冠、缶に二点のしんにょう",
        rain(s, 471),
        ink(fit(move(s), 36, -72, 976, 450), 2, 5),
        ink(s.part("缶", 31707, 318, 48, 932, 442), 6, 6),
    )
    yield s.finish(
        "𩅌",
        "雨冠、左右に開いた点と小さい同の下に大",
        rain(s, 500),
        s.stroke("㇒", 40, 344, 364, 506),
        s.upright(453, 367, 526),
        drop(s, 678, 351, 953, 493),
        s.part("冂", 10946, 169, 155, 892, 422),
        *tight(s, 325, 201, 706, 337),
        branches(s, t=146),
    )
    for k, ch in enumerate("𩅎𩅏"):
        yield s.finish(
            ch,
            "雷の下に横向きの二つの枠と縦、左を払う"
            if not k
            else "雷の下、二つの小さな厶で火を挟む",
            rain(s, 542),
            s.part("田", 26957, 171, 248, 852, 535),
            *(
                [
                    s.post(78, 18, 208),
                    ink(s.stroke("㇓", 196, -79, 435, 256), 8, 5),
                    s.upright(586, -75, 259),
                    s.bend(627, 860, 24, 209),
                    *[solid(110, y, 392, y + 27) for y in (154, 45)],
                    solid(623, 51, 887, 78),
                ]
                if not k
                else [
                    s.stroke("㇒", 86, 101, 245, 238),
                    slope(s, 39, 51, 372, 130),
                    drop(s, 250, 64, 383, 191),
                    s.stroke("㇒", 638, 107, 778, 239),
                    slope(s, 617, 56, 918, 137),
                    drop(s, 777, 59, 945, 195),
                    ink(s.stroke("㇒", 61, -76, 554, 239), 8, 6),
                    ink(s.stroke("㇏", 455, -71, 946, 151), 8, 4),
                ]
            ),
        )
    yield s.finish(
        "𩅒",
        "雨冠、臼の中に文",
        rain(s, 494),
        s.part("𦥑", 60853, 107, -68, 382, 473, keep=(0,)),
        s.part("𦥑", 60853, 687, -68, 936, 455, keep=(1,)),
        s.part("文", 20020, 319, -61, 698, 490),
    )
    yield s.finish(
        "𩅫",
        "雨冠に忄と豕。豕の上は八",
        rain(s, 504),
        s.part("㥞", 3933, 45, -77, 379, 473, keep=(1, 2, 3)),
        shoulders(s.glyph("隊", 62891, 1), 390, -77, 961, 475, 4, 4),
    )
    yield s.finish(
        "𩅱",
        "雨冠、左に大と羊、右に二横と反りのある囲み",
        rain(s, 515),
        broad(s, 292, 44, 492, 511),
        s.part("羊", 31866, 48, -76, 514, 260),
        s.stroke("㇓", 439, -75, 697, 339),
        *[s.cross(521, 816, y, 0.53) for y in (267, 126)],
        s.part("卂", 11662, 517, -71, 970, 461, keep=(0,)),
    )
    yield s.finish(
        "𩅶",
        "雨冠に三つの戶",
        rain(s, 439),
        *[ink(s.part("戶", 18594, x, -75, x + 310, 416), 5, 3) for x in (25, 325, 627)],
    )
    for k, ch in enumerate("𩆇𩆈"):
        yield s.finish(
            ch,
            "雨冠に丷と横、臼の間に縦曲げ鉤"
            if not k
            else "雨冠に人と丷、臼の間に縦曲げ鉤",
            rain(s, 583 if k else 549),
            *(
                [shelter(s, 358, 563, 36, 969)]
                if k
                else [s.cross(154, 854, 471, 0.65), s.cross(38, 961, 350, 0.75)]
            ),
            drop(s, 350, 316, 441, 417) if k else drop(s, 262, 358, 398, 452),
            ink(s.stroke("㇒", 529, 314, 654, 416), 6, 4)
            if k
            else ink(s.stroke("㇒", 566, 350, 704, 451), 7, 4),
            *([s.cross(178, 806, 292, 0.57)] if k else []),
            *lightning(s, -65, 296 if k else 327),
        )
    yield s.finish(
        "𩆘",
        "雨冠の下に横と口、囲みの中に缶",
        rain(s, 563),
        s.cross(48, 951, 497, 0.58),
        *tight(s, 193, 304, 843, 457),
        s.upright(462, 277, 581),
        *tight(s, 117, -69, 936, 303),
        ink(s.part("缶", 31707, 247, 8, 810, 249), 2, 2),
    )
    yield s.finish(
        "𩆫",
        "雨冠、交差する左右の下に田、二つの枠から左右に払う",
        rain(s, 554),
        drop(s, 76, 356, 244, 485),
        s.cross(247, 489, 479, 0.46),
        s.stroke("㇒", 33, 294, 493, 529),
        s.cross(561, 871, 483, 0.48),
        s.stroke("㇒", 669, 367, 869, 508),
        s.stroke("㇏", 513, 279, 968, 538),
        s.part("田", 26957, 237, 163, 794, 401),
        s.post(95, 30, 174),
        s.bend(646, 845, 29, 175),
        *[solid(x, y, x + 244, y + 25) for x in (119, 651) for y in (120, 42)],
        ink(s.stroke("㇒", 47, -75, 495, 209), 8, 6),
        ink(s.stroke("㇏", 531, -71, 960, 213), 8, 6),
    )


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from shower(s)

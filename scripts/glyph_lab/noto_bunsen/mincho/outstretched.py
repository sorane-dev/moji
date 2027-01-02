"""Radiating strokes in the compounds of U+5927."""

from .alternates import END, line, remap, start
from .bends import flick
from .crossed_hands import again
from .crosses import upper
from .effort import horn
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import pit
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from first(s)
    yield from bowed(s)
    yield from ties(s)
    yield from around(s)
    yield from eyes(s)
    yield from evening(s)


def broad(s, b=531, x=36, r=965, t=840):
    return s.part("㚝", 3162, x, b, r, t, keep=(0,))


def branches(s, x=48, b=-69, r=961, t=244):
    return ink(s.part("大", 14054, x, b, r, t), 2, 7)


def side(s, x, b, r, t):
    return [
        s.upright(x, b, t, 55),
        *[s.cross(x + 30, r, y, 0.44) for y in (b + 29, (b + t) // 2, t - 42)],
    ]


def first(s):
    yield s.finish(
        "𡗃",
        "夕と勿の下、左に三点を置き右に縦と三横を二組並べる",
        ink(s.part("夕", 14028, 35, 225, 477, 837), 5, 1),
        s.part("勿", 11533, 482, 382, 969, 824),
        *[
            ink(s.part("灬", 24714, x, b, x + 111, b + 241, keep=(k,)), 5, 3)
            for x, b, k in ((53, -51, 3), (214, -32, 2), (361, 4, 1))
        ],
        *side(s, 489, -73, 707, 322),
        *side(s, 742, -59, 958, 315),
    )
    p = s.glyph("大", 14054)[0]
    stem = p[:3] + p[5:13] + [line(521, 543)] + p[18:]
    yield s.finish(
        "𡗕",
        "大の横を高くし、内に八を置く",
        stem,
        s.cross(82, 917, 632, 0.79),
        ink(s.stroke("㇒", 57, 225, 335, 537), 9, 2),
        s.part("丶", 9586, 640, 199, 919, 548),
    )
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡗜",
        "大の横を高くし、内に丷を置く",
        p[:3] + p[5:13] + [line(521, 543)] + p[18:],
        s.cross(70, 930, 629, 0.81),
        drop(s, 117, 217, 335, 520),
        ink(s.stroke("㇒", 610, 238, 911, 523), 5, 3),
    )
    p = s.glyph("弓", 17194)[0]
    yield s.finish(
        "𡗝",
        "大の下で弓の横を両方の払いにつなぐ",
        broad(s, 352),
        fit(
            [[start(100, 762), line(108, 732)] + p[2:28] + [line(821, 762), END]],
            226,
            -75,
            861,
            478,
        ),
    )
    a, p = s.glyph("互", 9709)
    yield s.finish(
        "𡗨",
        "大の下に互を通し、上の横を左右の払いに付ける",
        broad(s, 391),
        fit(
            [
                [start(185, 745), line(198, 716)]
                + p[2:21]
                + [line(770, 716), line(770, 745), END],
                a,
            ],
            58,
            -39,
            940,
            512,
        ),
    )


def bowed(s):
    p = s.glyph("大", 14054)[0]
    yield s.finish(
        "𡗾",
        "左に凵、右を高くした大の下に丿と縦",
        fit([p[:3] + p[5:13] + [line(521, 543)] + p[18:]], 43, 271, 968, 829),
        s.cross(36, 948, 658, 0.76),
        pit(s, 111, 351, 830, 462),
        s.part("夰", 14068, 74, -77, 775, 258, keep=(0, 1)),
    )
    yield s.finish(
        "𡗿",
        "三本の縦に横を二本通し、下に大を置く",
        *[s.upright(x, 421, 834) for x in (195, 467, 728)],
        s.cross(42, 962, 650, 0.76),
        s.cross(79, 917, 420, 0.68),
        branches(s, t=387),
    )
    yield s.finish(
        "𡘎",
        "大の下に乑、その縦の足に右上がりの横",
        broad(s, 463),
        ink(s.part("乑", 9621, 70, 9, 900, 525), 3, 3),
        s.stroke("㇀", 304, -73, 717, 81),
    )
    yield s.finish(
        "𡘟",
        "大の下に横と折れを重ね、最後に一",
        branches(s, b=515, t=842),
        s.cross(211, 832, 452, 0.58),
        s.post(162, 19, 410, 60, True),
        s.bend(198, 784, 153, 379),
        s.post(336, 109, 315, 57, True),
        s.bend(353, 656, 225, 291, 53),
        solid(350, 146, 811, 174),
        s.cross(197, 896, 72, 0.61),
        s.cross(61, 953, -30, 0.73),
    )
    a, b, c = s.glyph("丣", 9562)
    yield s.finish(
        "𡘣",
        "大の下の丣は頭の横画を短くする",
        broad(s, 491),
        fit(
            [
                [start(279, 763), line(286, 733)]
                + a[2:30]
                + [line(697, 733), line(697, 763), END],
                b,
                c,
            ],
            107,
            -76,
            933,
            513,
        ),
    )
    yield s.finish(
        "𡘤",
        "大の下に丷、縦に曲がりを通した日",
        broad(s, 390),
        drop(s, 94, 501, 199, 630),
        ink(s.stroke("㇒", 704, 495, 895, 628), 6, 5),
        s.part("日", 20195, 211, 56, 782, 410),
        s.stroke("㇟", 445, -61, 953, 598),
    )


def halves(s, b=229, t=832):
    return [
        s.part("叟", 11889, 96, b, 399, t, keep=(3,)),
        s.part("叟", 11889, 618, b, 920, t - 14, keep=(0,)),
    ]


def vertical(s, split=283):
    p = s.glyph("大", 14054)[0]
    q = (
        p[:3]
        + p[5:9]
        + [line(518, 505)]
        + p[9:13]
        + [line(522, 543), line(516, 794)]
        + p[19:]
    )

    def low(x, y):
        return x, round((y + 80) * (split + 80) / 594) - 80 if y < 600 else y

    return ink([remap(q, low)], 0, 4)


def ties(s):
    yield s.finish(
        "𡘩",
        "臼を左右に分け、その間から大の縦を下ろす",
        *halves(s, 249),
        vertical(s, 222),
        s.cross(71, 925, 197, 0.76),
    )
    yield s.finish(
        "𡘲",
        "大の左右に廿を置く",
        vertical(s),
        s.cross(77, 937, 643, 0.79),
        *[
            u
            for x in (51, 563)
            for u in (
                s.cross(x, x + 367, 449, 0.56),
                s.upright(x + 60, 219, 591, 55),
                s.upright(x + 260, 231, 584, 55),
                solid(x + 82, 258, x + 279, 286),
            )
        ],
    )
    yield s.finish(
        "𡘵",
        "大と四つ目の罒、下に丷と一",
        broad(s, 411),
        s.part("罒", 31772, 196, 184, 832, 439),
        s.part("䒑", 7005, 69, -34, 950, 156),
    )
    yield s.finish(
        "𡘹",
        "大の下の臼の間を曲がりが通る",
        broad(s, 474),
        *halves(s, 63, 498),
        s.stroke("㇟", 455, -54, 968, 584),
    )
    yield s.finish(
        "𡘻",
        "一撇の下で交差二つを囲み、下を大とする",
        flick(s, 483, 697),
        s.part("囗", 13116, 162, 263, 871, 767),
        *[ink(s.part("㐅", 2451, 285, y, 720, y + 139), 5, 6) for y in (358, 509)],
        branches(s, t=275),
    )
    yield s.finish(
        "𡘼",
        "大の横の下で縦と三横が向かい合う",
        vertical(s),
        s.cross(52, 950, 632, 0.79),
        *side(s, 627, 202, 930, 585),
        s.upright(299, 199, 592, 58),
        *[solid(72, y, 319, y + 29) for y in (253, 370, 503)],
    )
    yield s.finish(
        "𡙁",
        "大の中に左右二対の人を置く",
        vertical(s),
        s.cross(39, 954, 629, 0.8),
        *[
            ink(s.part("巫", 16676, x, y, x + 283, y + 178, keep=(1,)), 9, 5)
            for x in (66, 647)
            for y in (197, 410)
        ],
    )


def around(s):
    yield s.finish(
        "𡙄",
        "大の下に三横、目の二横を右の縦から離す",
        broad(s, 523),
        s.cross(319, 685, 556, 0.56),
        s.cross(199, 847, 461, 0.66),
        s.cross(63, 962, 359, 0.64),
        mouth(s, 179, -76, 852, 320),
        s.cross(210, 682, 191, 0.48),
        s.cross(215, 715, 104, 0.48),
    )
    yield s.finish(
        "𡙌",
        "大の下に二つの縦と又、下に点と曲がりと左右の払い",
        broad(s, 524),
        s.upright(176, 346, 541, 54),
        s.stroke("㇀", 53, 312, 335, 411),
        s.part("川", 16653, 82, 262, 404, 539, keep=(0,)),
        again(s, 436, 251, 919, 530),
        s.stroke("㇚", 281, -79, 596, 222),
        drop(s, 128, 109, 286, 207),
        s.stroke("㇀", 73, 5, 441, 156),
        ink(s.stroke("㇒", 640, 104, 829, 208), 6, 4),
        drop(s, 529, 11, 908, 146),
    )
    yield s.finish(
        "𡙏",
        "卜の下で二つの交差を囲み、下を大とする",
        *upper(s, 447, 673, 911),
        mouth(s, 126, 262, 910, 711),
        *[ink(s.part("㐅", 2451, x, 363, x + 328, 568), 8, 8) for x in (218, 415)],
        branches(s, t=268),
    )
    yield s.finish(
        "𡙐",
        "大の下に目、攵の横を長く張る",
        broad(s, 483),
        s.part("目", 27746, 209, 201, 836, 604),
        ink(s.part("攵", 19897, 57, -71, 961, 246), 3, 8),
    )
    yield s.finish(
        "𡙒",
        "太の下に太を二つ並べる",
        s.part("太", 14059, 76, 385, 934, 830),
        *[s.part("太", 14059, x, -77, x + 420, 352) for x in (54, 517)],
    )


def eyes(s):
    yield s.finish(
        "𡙕",
        "左に㚔、右は曲がりの中に丿と二横",
        s.part("㚔", 3152, 35, 409, 476, 838, keep=(0,)),
        s.part("㚔", 3152, 52, -78, 469, 401, keep=(1,)),
        s.part("丮", 9574, 483, -63, 965, 807, keep=(0,)),
        s.part("川", 16653, 466, -74, 715, 714, keep=(0,)),
        *[s.cross(464, 747, y, 0.45) for y in (270, 484)],
    )
    yield s.finish(
        "𡙚",
        "木の下に曲がりを置き、中に尖",
        s.part("木", 20718, 53, 551, 946, 837),
        s.part("風", 44099, 63, -69, 953, 538, keep=(3,)),
        ink(s.part("小", 15709, 272, 207, 699, 408), 7, 7),
        branches(s, 226, -68, 739, 173),
    )
    yield s.finish(
        "𡙝",
        "撇と折れの下に二横と縦、尸の中に天",
        horn(s, 55, 569, 637, 834),
        s.bend(213, 784, 509, 670),
        solid(226, 539, 803, 568),
        solid(495, 553, 555, 660),
        s.part("尸", 15778, 36, -75, 911, 477),
        solid(487, 303, 549, 446),
        s.part("天", 14057, 225, -73, 932, 222),
    )
    yield s.finish(
        "𡙤",
        "大の両払いの内側に戸と衣を収める",
        broad(s, 465),
        s.part("扆", 18623, 70, -76, 933, 535),
    )
    yield s.finish(
        "𡙨",
        "大の下に丷と厂、左に冫、右に交差と刂",
        broad(s, 541),
        ink(s.part("丷", 9587, 324, 474, 740, 586), 7, 4),
        s.part("厂", 11750, 82, -76, 943, 519),
        drop(s, 52, 261, 140, 430),
        s.stroke("㇀", 36, 70, 156, 185),
        ink(s.stroke("㇇", 247, -46, 611, 403), 6, 4),
        drop(s, 309, 2, 617, 282),
        s.part("列", 11170, 641, -73, 907, 450, keep=(0, 1)),
    )


def evening(s):
    yield s.finish(
        "𡙪",
        "上に開いた二つの払い、冂と縦に丷、下に夬",
        ink(s.stroke("㇒", 38, 640, 344, 826), 5, 4),
        drop(s, 689, 633, 938, 838),
        s.upright(465, 369, 836),
        s.part("冂", 10946, 129, 324, 883, 701),
        drop(s, 247, 514, 371, 615),
        ink(s.stroke("㇒", 582, 519, 712, 621), 9, 7),
        s.stroke("㇀", 215, 373, 483, 500),
        drop(s, 518, 409, 714, 491),
        ink(s.part("夬", 14062, 44, -75, 955, 289), 3, 5),
    )
    yield s.finish(
        "𡙫",
        "人の下に縦を置き、左右二対の人の下を大とする",
        ink(s.part("𠆢", 59434, 41, 589, 959, 843), 3, 5),
        s.upright(467, 319, 678),
        *[
            ink(s.part("巫", 16676, x, y, x + 308, y + 140, keep=(1,)), 7, 4)
            for x in (103, 596)
            for y in (302, 454)
        ],
        branches(s, t=281),
    )

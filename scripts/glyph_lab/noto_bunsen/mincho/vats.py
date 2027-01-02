"""Wine, metal, gates and layered radicals."""

from .alternates import END, curve, line, shift, start, window
from .boars import curved_hook, parade
from .crossed_hands import again
from .doors import door, hill, stack
from .filaments import thread
from .fragments import fit, solid
from .gales import page, wind
from .heights import hair, skeleton
from .hems import hem
from .horses import horse
from .jugs import jug, metal, wine
from .knots import book
from .lips import drop
from .outstretched import branches
from .partners import net, people
from .pinnacles import flight
from .pits import pit
from .platters import surround
from .singles import Drawing, collect, ink
from .soils import cap
from .sprouts import shelter
from .strides import beard, veil
from .tiers import stepped
from .towns import slope
from .tracks import month
from .trails import move


def brewing(s, lowered=False):
    z = 51 if lowered else 0
    return [
        surround(s, -74, 596 - z, 116, 919),
        *[solid(x, 358 - z, x + 63, 750) for x in (376, 562)],
        s.cross(220, 764, 345 - z, 0.52),
        s.cross(237, 795, 203 - z // 2, 0.52),
        s.cross(246, 785, 65, 0.51),
    ]


def jars(s):
    yield s.finish(
        "𮠕",
        "酉の上の二縦を下げ、中に三本の横",
        *brewing(s),
        s.cross(50, 948, 740, 0.67),
    )
    yield s.finish(
        "𮠚",
        "𠂉に横を加えて酉の二縦と三横",
        *brewing(s, True),
        s.cross(57, 954, 599, 0.56),
        s.part("𠂉", 59413, 82, 648, 893, 841),
    )
    yield s.finish(
        "𮡄",
        "酉とヨ二つ、人の下に小と点",
        wine(s, 404),
        *book(s, 449, 501, 702, 773),
        *book(s, 733, 501, 964, 775),
        shelter(s, 215, 532, 387, 966),
        s.part("小", 15709, 429, -78, 886, 312),
        drop(s, 827, 16, 970, 236),
    )
    yield s.finish(
        "𮡉",
        "人の下に悲と酉",
        shelter(s, 645, 841, 50, 953),
        s.part("悲", 17890, 95, 296, 926, 676),
        jug(s, 272),
    )
    p = s.glyph("㐧", 2485)[1]
    yield s.finish(
        "𮡪",
        "金偏と㐧、点に代えて撇",
        metal(s, 413),
        fit([p], 409, -78, 967, 836),
        ink(s.stroke("㇒", 423, 462, 577, 773), 9, 5),
    )
    yield s.finish(
        "𮣕",
        "金偏と禾、右の尤、下に日",
        metal(s, 405),
        s.part("禾", 28945, 393, 342, 634, 815),
        ink(s.part("尤", 15740, 638, 345, 956, 813), 4, 2),
        s.part("日", 20195, 440, -72, 904, 313),
    )
    yield s.finish(
        "𮣟",
        "金偏の右に正を三つ",
        metal(s, 392),
        s.part("正", 22573, 372, 387, 948, 801),
        s.part("正", 22573, 340, -44, 610, 348),
        s.part("正", 22573, 620, -44, 967, 341),
        solid(571, -44, 708, -22),
    )


def insides(s):
    for ch, parts, note in (
        (
            "𮤚",
            lambda: [
                *[thread(s, x, 200, x + 281, 490) for x in (191, 515)],
                branches(s, 182, -63, 758, 183),
            ],
            "二つの幺と大",
        ),
        (
            "𮤧",
            lambda: [
                *[
                    shift(v, 0, 14 if i == 5 else 0)
                    for i, v in enumerate(s.part("鈴", 41413, 198, -25, 799, 475))
                ]
            ],
            "鈴",
        ),
        (
            "𮤨",
            lambda: [
                ink(fit(move(s), 193, 22, 754, 478), 6, 3),
                ink(s.part("㚝", 3162, 362, 334, 790, 525, keep=(0,)), 10, 4),
                s.upright(464, 215, 337, 48),
                s.upright(640, 215, 337, 48),
                solid(372, 281, 487, 311),
                s.cross(657, 766, 281, 0.38),
                s.cross(392, 754, 209, 0.37),
                s.cross(366, 775, 135, 0.44),
                s.post(545, 89, 224, 49),
            ],
            "しんにょうは二点。大の下は卝と干。上の横画は縦二本の間を空ける",
        ),
        (
            "𮤩",
            lambda: [
                s.part("兀", 10840, 215, 306, 782, 496),
                s.cross(215, 780, 394, 0.45),
                s.part("貴", 38808, 209, -43, 750, 306),
            ],
            "兀と横、下に貴",
        ),
    ):
        yield s.finish(ch, "門の中に" + note, door(s), *parts())


def special(s):
    a, p, b, c = flight(s, 566)
    p = (
        [start(561, 506), curve((544, 479), (519, 444), (498, 420))]
        + p[2:37]
        + [
            curve((566, 432), (605, 456), (623, 470)),
            curve((643, 469), (656, 474), (661, 486)),
            END,
        ]
    )
    return [a, p[:4] + shift(p[4:7], 40, 147) + p[7:], b, c]


def hillsides(s):
    yield s.finish(
        "𮥃",
        "阜を三段とし、夅の左下を払う",
        stack(s, 88, -78, 339, 835),
        s.part("夅", 13991, 344, 344, 961, 844, keep=(0, 1)),
        s.cross(389, 916, 243, 0.54),
        s.cross(443, 959, 77, 0.58),
        s.upright(651, -78, 364),
        ink(s.stroke("㇓", 422, 28, 529, 218), 10, 5),
    )
    yield s.finish(
        "𮥏",
        "こざとへんと乍、縦の下を二本の払いで結ぶ",
        hill(s, 338),
        s.part("𠂉", 59413, 322, 420, 928, 841),
        s.post(536, 206, 652),
        s.cross(574, 880, 467, 0.46),
        s.cross(579, 886, 337, 0.48),
        s.cross(367, 961, 201, 0.57),
        ink(s.stroke("㇒", 424, -36, 599, 221), 10, 4),
        slope(s, 289, -72, 846, 37),
        drop(s, 701, -57, 944, 136),
    )
    yield s.finish(
        "𮥙",
        "こざとへんに撇、中と衣の下部",
        hill(s, 306),
        cap(s, 364, 955, 838),
        s.part("中", 9573, 415, 252, 914, 769),
        s.cross(277, 956, 257, 0.59),
        fit(hem(s, 256), 278, -78, 967, 287),
    )
    yield s.finish(
        "𮥶",
        "𠂉と一に隹を通す",
        s.part("𠂉", 59413, 76, 582, 908, 839),
        s.cross(44, 960, 523, 0.59),
        *special(s),
    )
    p = s.stroke("㇟")
    yield s.finish(
        "𮥹",
        "亠の下、左右二点の中から隹",
        s.upright(479, 714, 839),
        s.cross(50, 948, 689, 0.62),
        fit(
            [
                p[:2]
                + [
                    line(240, 202),
                    curve((240, 93), (296, 42), (359, 43)),
                    curve((406, 43), (426, 65), (399, 118)),
                    line(449, 225),
                    line(432, 234),
                    curve((343, 155), (333, 136), (312, 216)),
                    line(306, 695),
                ]
                + p[15:]
            ],
            122,
            528,
            213,
            650,
        ),
        drop(s, 736, 549, 913, 652),
        flight(s, 636),
    )
    yield s.finish(
        "𮦆",
        "丅を冂の中へ延ばし左右に人を二つずつ",
        s.cross(43, 963, 739, 0.68),
        s.post(149, -79, 635),
        curved_hook(s, 171, -76, 910, 636),
        s.post(477, -48, 753, 62),
        *parade(s, 249, 53, 758, 516, 68),
    )
    yield s.finish(
        "𮧇",
        "裁の衣を非に代え、左の縦を止める",
        s.part("栽", 21119, keep=(0, 2)),
        *[s.upright(x, -79, 502, 56) for x in (191, 329)],
        *[solid(70, y, 245, y + 28) for y in (360, 218)],
        slope(s, 50, 31, 232, 131),
        *[s.cross(371, 549, y, 0.42) for y in (347, 206, 56)],
    )
    yield s.finish(
        "𮧌",
        "十の両脇に人、下に面",
        s.upright(463, 325, 838),
        s.cross(105, 911, 658, 0.61),
        people(s, 112, 396, 397, 614),
        people(s, 566, 399, 877, 617),
        s.part("面", 43571, 56, -78, 948, 417),
    )


def footwear(s):
    yield s.finish(
        "𮧗",
        "冫と几と点、その下は革",
        drop(s, 74, 681, 222, 828),
        slope(s, 76, 528, 338, 750),
        s.upright(126, 474, 608, 55),
        ink(s.stroke("㇓", 308, 523, 514, 781), 11, 4),
        s.stroke("㇈", 436, 522, 948, 807),
        drop(s, 532, 571, 674, 717),
        s.part("革", 43580, 39, -78, 965, 486),
    )
    yield s.finish(
        "𮧟",
        "龷の下を中と横にして攵と用を添える",
        s.part("龷", 47436, 35, 535, 470, 837),
        s.part("中", 9573, 84, -73, 435, 552),
        s.cross(42, 481, 56, 0.46),
        s.part("攵", 19897, 461, 380, 964, 833),
        *month(s, 536, -73, 923, 345),
        s.post(700, -74, 340, 58),
    )
    p, *rest = s.glyph("音", 43826)
    yield s.finish(
        "𮧻",
        "音の首を横二本とし、尤の中に三",
        fit([p, *rest[:3], rest[3][:14] + rest[3][19:]], 45, -72, 438, 717),
        s.cross(104, 414, 759, 0.5),
        s.part("尤", 15740, 422, -78, 962, 834),
        *[s.cross(697, r, y, 0.42) for r, y in ((882, 384), (891, 249), (911, 118))],
    )
    yield s.finish(
        "𮨈",
        "左に払いと三段、右に頁",
        ink(s.stroke("㇓", 52, -74, 175, 810), 10, 4),
        fit(collect(stepped(s)), 195, -64, 460, 788),
        page(s, 465),
    )
    yield s.finish(
        "𮨦",
        "風に入を入れる",
        wind(s),
        ink(s.part("入", 10898, 547, 146, 955, 796), 10, 7),
    )
    p, *q = s.glyph("養", 44313)
    yield s.finish(
        "𮨽",
        "養の上を业と土とする",
        [start(83, 709)] + p[8:65] + [END],
        [start(330, 369)] + q[0][3:8] + [END],
        *q[1:],
        s.cross(410, 600, 398, 0.32),
        drop(s, 166, 731, 319, 824),
        ink(s.stroke("㇒", 688, 735, 824, 834), 11, 6),
        s.upright(362, 698, 838),
        s.upright(570, 700, 833),
    )
    yield s.finish(
        "𮪇",
        "馬偏とヨ、縦横の外側にもう一つの折れ",
        horse(s, 465),
        *book(s, 534, 514, 806, 661),
        s.bend(501, 853, 390, 764),
        solid(534, 420, 889, 449),
        s.upright(519, -79, 462),
        s.cross(536, 941, -9, 0.53),
        s.upright(684, 89, 345, 51),
        s.cross(705, 938, 274, 0.46),
        s.cross(705, 935, 117, 0.5),
    )
    yield s.finish(
        "𮪬",
        "骨の右に点を置いてから死",
        skeleton(s, 397),
        s.upright(616, 611, 835),
        s.part("死", 22612, 389, -76, 957, 688),
    )


def fine(s):
    p = s.glyph("兀", 10840)[0]
    yield s.finish(
        "𮫎",
        "髟の下、元の曲げの中は犮",
        hair(s, 438),
        s.cross(61, 420, 352, 0.44),
        fit([p[:11] + shift(p[11:19], 736, 0) + p[19:]], 63, -78, 947, 299),
        s.part("犮", 25857, 463, 12, 910, 394),
    )
    yield s.finish(
        "𮫏",
        "髟と罒、横の下に衣の脚",
        hair(s, 471),
        *net(s, 176, 267, 846, 451),
        s.cross(40, 962, 196, 0.62),
        hem(s, 230),
    )
    yield s.finish(
        "𮫖",
        "凵に又、下に縦曲げと二",
        pit(s, 98, 925, 829, 313),
        ink(s.stroke("㇇", 203, 445, 777, 798), 11, 4),
        drop(s, 230, 455, 764, 681),
        s.stroke("㇄", 132, -64, 926, 283),
        s.cross(145, 948, 192, 0.6),
        s.cross(147, 830, 92, 0.54),
    )
    p = s.glyph("声", 13965)[0]
    yield s.finish(
        "𮫗",
        "木の下に横と縦、鬯と又",
        s.part("木", 20718, 50, 533, 957, 834),
        fit(
            [
                p[:4]
                + [
                    curve((192, 84), (235, 231), (236, 341)),
                    line(750, 341),
                    line(750, 322),
                    line(758, 322),
                    curve((796, 322), (821, 337), (821, 350)),
                ]
                + p[9:],
                window(236, 367, 755, 437),
            ],
            38,
            -78,
            910,
            571,
        ),
        *[s.post(x, 390, 624, 54) for x in (359, 583)],
        fit(s.glyph("鬯", 45379), 239, -73, 585, 353, keep=False),
        again(s, 598, -76, 962, 331),
    )
    p = s.glyph("與", 33203)[2]
    yield s.finish(
        "𮫘",
        "兩翼の間に折れ、冖の下に鬯と彡",
        fit(
            [[start(132, 208), line(138, 178), line(855, 178), line(852, 208)] + p[6:]],
            132,
            447,
            854,
            832,
        ),
        veil(s, 47, 324, 954, 477),
        s.part("鬯", 45379, 125, -72, 571, 380),
        beard(s, 590, 399),
    )
    yield s.finish(
        "𮫙",
        "二縦に横三本、その下に冂と半",
        s.cross(95, 930, 688, 0.58),
        *[s.upright(x, 373, 839) for x in (305, 657)],
        solid(331, 574, 680, 604),
        solid(331, 465, 688, 495),
        s.post(126, -75, 404),
        curved_hook(s, 155, -74, 917, 429),
        s.part("半", 11670, 228, -68, 770, 351),
    )
    yield s.finish(
        "𮫯",
        "𠂉に田、下を四つの点にする",
        s.part("𠂉", 59413, 52, 492, 887, 841),
        s.part("田", 26957, 190, 161, 850, 577),
        s.part("黒", 46945, 58, -76, 947, 131, keep=(0, 1, 2, 3)),
    )


def draw(original):
    s = Drawing(original)
    yield from jars(s)
    yield from insides(s)
    yield from hillsides(s)
    yield from footwear(s)
    yield from fine(s)

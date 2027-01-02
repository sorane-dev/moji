"""Wrapping hooks, spoons, open boxes, and compartmented frames."""

from .alternates import END, curve, line, remap, shift, start
from .chambers import paired
from .compact import cell
from .first_strokes import twins_part
from .fragments import fit, solid
from .roots import wrap
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from hooked(s)
    yield from spoons(s)
    yield from open_cases(s)
    yield from rails(s)
    yield from final(s)


def hood(s, dy=37, dx=0):
    p = s.glyph("勹", 11526)[0]
    upper = shift(p[:2], dx, 0)
    end = 371 + dy * 2
    tip = [
        curve((227 + dx, 681), (128 + dx // 3, end + 99), (36, end + 12)),
        line(47, end),
        curve((120, end + 38), (201 + dx, 534 + dy), (269 + dx, 627 + dy)),
    ]
    h = (
        p[5:7]
        + [
            curve((731, 10), (725, 4), (703, 4)),
            curve((681, 4), (644, 7), (616, 9)),
            line(616, -8),
            curve((658, -14), (674, -28), (683, -36)),
            curve((695, -49), (698, -63), (700, -77)),
        ]
        + p[12:17]
    )
    return (
        upper
        + tip
        + remap(h, lambda x, y: (x, y + dy if y > 568 else y))
        + remap(p[17:], lambda x, y: (x + dx, y + dy if y < 720 else y))
    )


def hooked(s):
    yield s.finish(
        "𠣐",
        "勹の内は縦、横、左下に曲がる縦",
        hood(s, 0),
        s.upright(451, 402, 596),
        s.cross(199, 720, 379, 0.68),
        s.part("㐬", 2490, 223, -69, 536, 357, keep=(1,)),
    )
    yield s.finish(
        "𠣑",
        "元の右脚を勹の外まで延ばす",
        fit([hood(s, 0)], 37, 111, 935, 838),
        s.cross(183, 618, 486, 0.66),
        s.cross(69, 747, 299, 0.71),
        s.part("㐬", 2490, 44, -76, 325, 316, keep=(1,)),
        wrap(s, 432, 314),
    )
    yield s.finish(
        "𠣧",
        "勹の内に小を置き、二段に分ける",
        *[
            p
            for y in (393, -76)
            for p in (
                ink(s.part("勹", 11526, 49, y, 938, y + 449), 2, 4),
                ink(s.part("小", 15709, 125, y + 6, 712, y + 265), 5, 7),
            )
        ],
    )
    yield s.finish(
        "𠣰",
        "勹の中は者、短い点を入れる",
        hood(s, 57, -53),
        s.part("者", 58883, 94, 23, 749, 633),
    )
    yield s.finish(
        "𠣱",
        "卜の横画と囬を勹で囲む",
        hood(s, 32),
        s.upright(405, 392, 604),
        s.cross(441, 741, 476, 0.61),
        s.part("囬", 13149, 185, 34, 732, 437),
    )
    yield s.finish(
        "𠣴", "复を勹で囲む", hood(s, 52, -19), s.part("复", 14008, 112, 21, 707, 653)
    )
    yield s.finish(
        "𠣸",
        "亠に大小二つの口と夊を重ねる",
        hood(s, 46, -25),
        s.part("亭", 9754, 210, 544, 727, 647, keep=(0,)),
        s.part("口", 11898, 202, 379, 686, 542),
        s.part("口", 11898, 161, 218, 722, 368),
        ink(s.part("夂", 13988, 115, -42, 591, 220), 6, 6),
    )
    yield s.finish(
        "𠣺",
        "木の上は冫と匕、右に包",
        ink(s.part("冷", 11021, 47, 436, 232, 797, keep=(1, 2)), 5, 2),
        ink(s.part("匕", 11567, 239, 443, 432, 813), 12, 5),
        ink(s.part("木", 20718, 44, -74, 474, 406), 11, 6),
        s.part("㚿", 3204, 448, -46, 966, 836, keep=(2, 3)),
    )
    for ch, cid, c in [("𠣽", 19959, "敢"), ("𠣾", 17469, "復")]:
        yield s.finish(
            ch,
            "勹の中の" + c + "は鉤から離す",
            hood(s, 60, -73),
            s.part(c, cid, 120, 28, 758, 632),
        )
    yield s.finish(
        "𠣿",
        "勹に㲃、左の匕は末を上に返す",
        hood(s, 61, -63),
        s.part("㲃", 4793, 158, 270, 433, 651, keep=(1, 2, 3)),
        ink(s.part("匕", 11567, 153, 31, 397, 231), 6, 5),
        s.part("殳", 22694, 419, 36, 740, 641),
    )
    yield s.finish(
        "𠤇",
        "勹の中で彳と亠、二つの口と夊",
        hood(s, 57, -56),
        s.part("彳", 17387, 49, -76, 314, 641),
        s.part("亭", 9754, 295, 554, 784, 662, keep=(0,)),
        *[
            s.part("口", 11898, x, y, r, y + 135)
            for x, y, r in ((355, 400, 728), (307, 245, 754))
        ],
        ink(s.part("夂", 13988, 277, 24, 714, 259), 6, 5),
    )
    yield s.finish(
        "𠤈",
        "人と个を三列、勹でくくる",
        hood(s, 66, -59),
        *[
            ink(fit(twins_part(s.glyph), x, y, x + 191, y + 166), 4, 3)
            for x in (147, 372, 597)
            for y in (484, 292)
        ],
        *[s.upright(x, 45, 270, 57) for x in (203, 423, 641)],
    )
    yield s.finish(
        "𠤊",
        "窮を勹で囲み、弓を鉤から離す",
        hood(s, 67, -89),
        s.part("窮", 29404, 131, 28, 761, 639),
    )


def spoons(s):
    yield s.finish(
        "𠤛",
        "匕の下に二本の足と二本の縦",
        s.part("旨", 20198, 175, 596, 897, 834, keep=(0,)),
        *[solid(x, 409, x + 60, 627) for x in (354, 554)],
        s.post(159, 63, 430, 59, True),
        s.bend(185, 812, 66, 427, 59),
        s.cross(275, 758, 264, 0.6),
        solid(193, 113, 397, 142),
        s.bend(325, 359, -76, 143),
        s.post(576, -78, 121, 59, True),
        solid(592, 112, 837, 141),
    )
    p = s.glyph("肄", 32386)[1]
    yield s.finish(
        "𠤜",
        "反転した匕の下は二横と払いに点、右は匕",
        s.part("肄", 32386, keep=(0,)),
        fit([remap(p, lambda x, y: (-x, y))], 78, 491, 467, 835),
        s.part("匕", 11567, 538, -39, 946, 824),
    )
    yield s.finish(
        "𠤞",
        "旨の中央を縦画で下に連ね、下は円の左右二横",
        s.part("旨", 20198, 157, 231, 900, 838),
        solid(466, 119, 530, 286),
        s.post(108, -8, 169, 61, True),
        s.bend(142, 822, -9, 169, 62),
        s.upright(466, -78, 152),
        s.cross(133, 394, 40, 0.49),
        solid(620, 43, 864, 72),
    )
    yield s.finish(
        "𠤪",
        "匕の下は二横と払いに点、右に圣、下に囗と日",
        s.part("旨", 20198, 63, 647, 484, 836, keep=(0,)),
        s.cross(86, 464, 555, 0.55),
        s.cross(53, 483, 459, 0.5),
        s.part("㐬", 2490, 78, 295, 312, 581, keep=(1,)),
        ink(s.part("丶", 9586, 284, 318, 468, 436), 5, 6),
        s.part("圣", 13238, 509, 316, 939, 805),
        s.part("囗", 13116, 131, -72, 911, 278),
        s.part("日", 20195, 295, 12, 700, 215),
    )
    yield s.finish(
        "𠤬",
        "匚の上を折れと乚にする",
        s.post(141, -78, 770, 64, True),
        solid(169, 740, 516, 770),
        s.part("乳", 9665, 470, 346, 893, 800, keep=(2,)),
        s.cross(167, 897, 11),
    )


def case(s):
    return s.part("匚", 11577, 74, -74, 964, 824)


def folded(s):
    p = s.stroke("㇄")
    p = remap(p, lambda x, y: (x - 208 if x < 486 else x + 156, y - 104))
    return [start(123, 768), *p[2:14], line(189, 768), END]


def open_cases(s):
    yield s.finish(
        "𠤺",
        "匚の内側に二つの払いと縦、斜めの長い捺し",
        case(s),
        *[s.stroke("㇒", x, y, x + 287, y + 238) for x, y in ((211, 466), (185, 293))],
        s.post(346, 138, 426),
        s.stroke("㇀", 227, 86, 658, 194),
        ink(s.stroke("㇏", 521, 112, 915, 683), 5, 3),
        *[
            ink(s.stroke("㇒", x, y, x + 219, y + 181), 6, 4)
            for x, y in ((591, 467), (667, 302))
        ],
    )
    yield s.finish(
        "𠥃",
        "上の一と外の折れ、内側の払いに巾と縦",
        s.cross(49, 943, 747),
        folded(s),
        s.part("川", 16653, 246, 63, 410, 629, keep=(0,)),
        s.part("乊", 9612, 366, 553, 896, 693, keep=(2,)),
        s.cross(365, 959, 444, 0.57),
        s.part("𠃌", 59422, 362, 92, 933, 411),
        s.post(445, 83, 285, 52, True),
        s.part("𠃌", 59422, 471, 130, 775, 300),
        solid(589, 50, 648, 617),
    )
    yield s.finish(
        "𠥄",
        "上の囲みの中は横画一本。右端は縦画から離す。下は匹",
        s.upright(228, 416, 839),
        s.upright(672, 421, 835),
        *[solid(272, y, 696, y + 29) for y in (720, 467)],
        s.cross(253, 640, 593, 0.56),
        s.part("匹", 11638, 52, -75, 959, 397),
    )
    yield s.finish(
        "𠥚",
        "匚の内の彀と殳の交点を分ける",
        case(s),
        s.part("彀", 17287, 188, 124, 918, 692),
    )
    base = ink(s.part("大", 14054, 241, 93, 823, 248), 1, 10)[0]
    base[0] = start(541, 220)
    base[1] = line(489, 220)
    base[2:6] = [line(483, 200), line(241, 200), line(241, 173), line(479, 173)]
    base[12:20] = [
        line(551, 173),
        line(863, 173),
        line(883, 184),
        line(807, 230),
        line(769, 200),
        line(547, 200),
        line(548, 219),
    ]
    yield s.finish(
        "𠥛",
        "匚の中は丷に横二本、口の下に横二本と左右の払い",
        case(s),
        ink(s.part("丷", 9587, 339, 570, 730, 702), 8, 5),
        s.bend(197, 797, 477, 587, 55),
        solid(194, 484, 834, 510),
        solid(497, 407, 555, 575),
        cell(s, 262, 330, 777, 436, stem=56),
        s.post(219, 157, 262, 56, True),
        s.cross(243, 789, 248, 0.42),
        solid(489, 193, 546, 345),
        base,
    )

    yield s.finish(
        "𠥜", "匚の内は歇、下を短く", case(s), s.part("歇", 22515, 194, 102, 920, 704)
    )


def rail(s, bare=False):
    x = 330 if bare else 277
    return [
        s.post(94, -72, 767, 61, True),
        s.bend(123, 842, 527 if bare else 625, 768),
        solid(x, 541 if bare else 638, 877, 570 if bare else 667),
        solid(565, 541 if bare else 648, 626, 757),
        s.bend(x, 841, -64, 243 if bare else 151),
        solid(121, -3, 877, 26),
        solid(565, 12, 627, 229 if bare else 140),
        solid(x - 38, 210 if bare else 123, x + 20, 561 if bare else 650),
        solid(123, 351, x, 380),
        [
            start(123, 738),
            line(x - 18, 547 if bare else 637),
            line(x + 33, 547 if bare else 637),
            line(139, 767),
            END,
        ],
        [
            start(120, 5),
            line(155, 10),
            line(x + 41, 241 if bare else 150),
            line(x + 5, 246 if bare else 150),
            END,
        ],
    ]


def rails(s):
    yield s.finish("𠥓", "匚の中を区切り、上下に二室ずつ", *rail(s, True))
    for ch, k, c in [
        ("𠥩", "其", 10929),
        ("𠥪", "舀", 33193),
    ]:
        yield s.finish(
            ch, "上下二室ずつの枠に" + k, *rail(s), s.part(k, c, 322, 197, 920, 604)
        )

    def long_cell():
        # Leave a taller space for 自 and 隹 without losing the small
        # upper and lower compartments in the outside frame.
        parts = rail(s)
        parts[1][3:6] = shift(parts[1][3:6], 0, 38)
        parts[1][7] = line(942, 744)
        parts[2] = solid(230, 675, 875, 703)
        parts[3] = solid(565, 682, 626, 752)
        parts[4] = [
            start(220, 111),
            line(229, 83),
            line(841, 83),
            line(841, -64),
            line(850, -64),
            curve((877, -64), (903, -54), (903, -43)),
            line(903, 70),
            curve((921, 73), (936, 80), (944, 89)),
            line(875, 145),
            line(840, 111),
            END,
        ]
        parts[6] = solid(565, 15, 627, 105)
        parts[7] = solid(196, 84, 253, 699)
        parts[8] = solid(120, 350, 224, 379)
        parts[9] = [
            start(123, 738),
            line(200, 672),
            line(246, 676),
            line(139, 767),
            END,
        ]
        parts[10] = [start(120, 5), line(151, 8), line(267, 96), line(199, 111), END]
        return parts

    p, q, j, k, l = s.glyph("臱", 33162)
    r = s.glyph("邉", 40629)[7]
    bar = (
        [start(743, 336), curve((779, 263), (831, 214), (907, 176))] + r[15:24] + [END]
    )
    lower = ink(fit([q], 384, 128, 798, 323), 2, 1)[0]
    lower[:2] = shift(lower[:2], 67, 0)
    lower[20:24] = shift(lower[20:24], -61, 0)
    yield s.finish(
        "𠥫",
        "上下二室ずつの枠内に自と冖。下は短い横画から右に払い、方を置く",
        *long_cell(),
        fit([p[:17] + p[35:], j, k, l], 284, 377, 934, 660, keep=False),
        ink(s.part("邊", 62839, 284, 216, 493, 402, keep=(2,), variant=1), 4, 2),
        fit([bar], 536, 246, 959, 397),
        lower,
    )
    body = ink(s.part("隹", 43176, 275, 323, 938, 535), 0, 3)
    body[1][1:10] = [
        line(594, 494),
        line(452, 494),
        line(514, 528),
        line(430, 551),
        curve((397, 510), (324, 458), (270, 405)),
        line(282, 395),
        curve((318, 406), (350, 422), (383, 440)),
    ]
    body[1][0] = start(647, 551)
    body[1][-4:-1] = [line(636, 494), line(704, 528), line(736, 532)]
    yield s.finish(
        "𠥬",
        "上下二室ずつの枠内に舊。草冠を左右の十に分け、隹の短い画は左払い",
        *long_cell(),
        *paired(s, 317, 939, 564, 657),
        body,
        ink(s.part("臼", 33186, 336, 130, 874, 316), 4, 4),
    )


def final(s):
    yield s.finish("𠥶", "匚の中に虎", case(s), s.part("虎", 35723, 196, 111, 892, 675))
    yield s.finish(
        "𠥻",
        "上の二縦に一、左下は斜めの横",
        s.upright(242, 68, 836),
        s.upright(665, -79, 824),
        s.cross(45, 961, 573),
        s.stroke("㇀", 88, 7, 586, 177),
    )
    yield s.finish(
        "𠥽",
        "大と縦を交差させ、下に短い横",
        s.cross(51, 952, 575),
        ink(s.stroke("㇒", 45, 80, 403, 520), 7, 5),
        s.stroke("㇏", 571, 88, 964, 535),
        s.upright(466, -78, 835),
        s.cross(277, 717, 139, 0.64),
    )
    yield s.finish(
        "𠦂",
        "四つの点と払いの下に横、中央に縦",
        s.upright(472, -79, 838),
        ink(s.part("丶", 9586, 148, 457, 370, 708)),
        s.stroke("㇀", 75, 278, 442, 434),
        s.part("乊", 9612, 596, 474, 841, 718, keep=(0,)),
        s.part("丶", 9586, 516, 245, 924, 521),
        s.cross(54, 942, 136, 0.69),
    )

"""Knife and force forms with extended legs, shared crowns, and inner frames."""

from .alternates import curve, line, remap
from .first_strokes import twins_part
from .fragments import fit, solid
from .initial_lines import small_cross
from .pits import knife
from .roots import wrap
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from cuts(s)
    yield from nests(s)
    yield from arms(s)
    yield from long_legs(s)
    yield from others(s)


def bamboo(s, x=53, r=641, y=559):
    return ink(s.part("笑", 29624, x, y, r, 839, keep=(1, 2)), 4, 3)


def curly(s, r=615, y=552):
    return ink(s.part("巛", 16651, 84, y, r, 837), 7, 5)


def horn(s, x, y, r, t):
    # Follow the short diagonal on the right of ⺈ to the frame below.
    p = s.glyph("⺈", 1362)[0]
    p = (
        p[:6]
        + [
            curve((737, 641), (690, 573), (652, 548)),
            line(679, 548),
            curve((756, 589), (812, 639), (843, 666)),
        ]
        + p[9:]
    )
    return ink(fit([p], x, y, r, t), 3, 5)


def cuts(s):
    yield s.finish(
        "𠝅",
        "刀の左に日と卜、下の横を縦の左へ延ばす",
        s.part("日", 20195, 82, 131, 401, 615),
        s.upright(233, 578, 835),
        s.cross(270, 450, 701, 0.5),
        s.upright(423, -20, 553),
        solid(44, 26, 457, 54),
        s.part("刀", 11138, 510, -78, 954, 788),
    )
    yield s.finish(
        "𠝦",
        "山の下に人偏と三つの払いを置き、右に刂",
        s.part("山", 15875, 102, 525, 654, 836),
        s.part("亻", 9780, 37, -78, 331, 518),
        ink(s.part("彡", 17356, 261, 121, 643, 532), 4, 8),
        s.cross(177, 636, 14, 0.71),
        knife(s, 677),
    )
    yield s.finish(
        "𠝾",
        "冂の内に二つの交差と山",
        s.part("剛", 11266, keep=(1, 2, 4)),
        *[fit([small_cross(s)], x, 435, x + 183, 704) for x in (151, 350)],
        s.part("山", 15875, 163, 99, 521, 404),
    )
    for ch, inn in [("𠞜", "禾"), ("𠞤", "縦と四点")]:
        inner = (
            [s.part("禾", 28945, 161, 64, 498, 457)]
            if inn == "禾"
            else [
                s.upright(297, 47, 436, 51),
                ink(s.part("丶", 9586, 155, 251, 272, 404)),
                s.part("乊", 9612, 375, 251, 514, 406, keep=(0,)),
                s.stroke("㇀", 147, 91, 320, 256),
                s.part("丶", 9586, 341, 96, 507, 252),
            ]
        )
        yield s.finish(
            ch,
            "巛の下は冂に" + inn,
            curly(s),
            s.part("剛", 11266, 72, -78, 637, 550, keep=(4,)),
            *inner,
            knife(s, 662),
        )
    yield s.finish(
        "𠞭",
        "婁の上は二つの口に縦、中間に横、その下を女に",
        s.part("口", 11898, 113, 533, 609, 753),
        s.cross(39, 653, 458, 0.62),
        s.part("口", 11898, 104, 197, 621, 420),
        s.upright(298, 245, 837, 58),
        ink(s.part("女", 14180, 52, -72, 642, 233), 5, 8),
        knife(s, 673),
    )
    yield s.finish(
        "𠞲",
        "未と攴、厂の中は刀",
        s.part("未", 20720, 50, 380, 504, 841),
        ink(s.part("攴", 19896, 510, 403, 961, 834), 4, 4),
        s.part("漦", 24122, 54, -79, 947, 359, keep=(2,)),
        s.part("刀", 11138, 236, -75, 832, 293),
    )
    yield s.finish(
        "𠟗",
        "冖を卄の下に置き、工と口と刂",
        *[s.upright(x, 562, 835, 58) for x in (240, 392)],
        s.cross(85, 641, 677, 0.6),
        s.part("冖", 10973, 51, 473, 664, 616),
        s.part("工", 16667, 65, 261, 619, 467),
        s.part("口", 11898, 130, -75, 608, 220),
        knife(s, 685),
    )
    yield s.finish(
        "𠟮",
        "角の頭の下、口に人を二つ、下は火",
        horn(s, 46, 516, 528, 834),
        s.part("口", 11898, 119, 187, 626, 668),
        *[
            ink(fit(twins_part(s.glyph), 195, y, 508, y + 134), 6, 8)
            for y in (295, 463)
        ],
        ink(s.part("火", 24711, 51, -74, 646, 176), 4, 6),
        knife(s, 668),
    )
    yield s.finish(
        "𠟵",
        "厂に縦、短い横二本、豕",
        s.part("川", 16653, 26, -80, 197, 730, keep=(0,)),
        s.cross(157, 654, 659, 0.5),
        s.cross(83, 632, 770, 0.66),
        s.upright(353, 530, 791, 55),
        s.cross(238, 562, 554, 0.49),
        remap(
            s.part("豕", 38651, 196, -76, 648, 526)[0],
            lambda x, y: (x - 73 if x < 269 and y > 450 else x, y),
        ),
        knife(s, 679),
    )
    p = s.glyph("衣", 36646)[0]
    leg = p[:3] + [line(435, 610)] + p[15:]
    yield s.finish(
        "𠟼",
        "亠と罒の下に一、短い厶と衣の裾",
        s.part("亭", 9754, 42, 702, 647, 838, keep=(0,)),
        s.part("罒", 31772, 91, 454, 644, 682),
        s.cross(41, 627, 382, 0.56),
        ink(s.part("厶", 11826, 66, 223, 630, 387), 9, 11),
        ink(fit([leg], 45, -72, 641, 260), 3, 6),
        knife(s, 682),
    )


def nest(s, r):
    p = s.glyph("木", 20718)[0]
    p = remap(p, lambda x, y: (x, y + 382 if y > 780 else y))
    return [
        curly(s, r - 27, 598),
        s.part("臾", 33189, 99, 302, r - 29, 566, keep=(1, 2)),
        fit([p], 42, -77, r, 556),
    ]


def strong(s, x=509, y=-79, r=961, t=837):
    return s.part("勛", 11474, x, y, r, t, keep=(8,))


def nests(s):
    for ch, r, name in [("𠟾", 666, "刂"), ("𠟿", 593, "刀"), ("𠢶", 574, "力")]:
        right = (
            knife(s, 679)
            if name == "刂"
            else s.part("刀", 11138, 577, -78, 959, 779)
            if name == "刀"
            else strong(s, 534)
        )
        yield s.finish(
            ch, "臼の両側と巛の下に木を通し、右に" + name, *nest(s, r), right
        )
    yield s.finish(
        "𠠌",
        "巛、囗と交差、冂の脚の中に水の五画",
        curly(s, 613, 662),
        s.part("囗", 13116, 112, 392, 626, 630),
        fit([small_cross(s)], 196, 436, 495, 596),
        s.part("凬", 11106, 29, -80, 687, 378, keep=(1,)),
        s.part("氺", 22934, 173, -74, 533, 306),
        knife(s, 699),
    )


def foot(s, ch, cid, ring, x, left, top):
    p = s.glyph(ch, cid)
    f = fit([p[ring], p[1 - ring]], x, -77, left, top)
    q = f[0]
    i = 8 if ring else 9
    a, b = q[i][1][-1]
    c, d = q[i + 4][1][-1]
    q[i + 1 : i + 5] = [
        curve((a + 132, b - 84), (654, -62), (910, -67)),
        curve((918, -35), (943, -9), (968, -4)),
        line(970, 7),
        curve((682, 12), (c + 122, d - 74), (c, d)),
    ]
    return f


def arms(s):
    yield s.finish(
        "𠠲",
        "撇を力の左上に添える",
        s.part("力", 11384, 147, -76, 950, 836),
        ink(
            remap(
                s.stroke("㇓", 103, 291, 220, 800),
                lambda x, y: (x + round((y - 415) * 0.30), y),
            ),
            14,
            4,
        ),
    )
    yield s.finish(
        "𠠷",
        "折れた縦を左払いが横切り、力の下を巻く",
        s.part("川", 16653, 42, -77, 341, 841, keep=(0,)),
        remap(s.upright(65, 282, 786), lambda x, y: (x + round((y - 438) * 0.10), y)),
        s.stroke("㇀", 32, 217, 297, 363),
        wrap(s, 366, 474),
        strong(s, 454, 113, 928, 832),
    )
    yield s.finish(
        "𠠻",
        "反の払いを力の下まで伸ばす",
        *foot(s, "反", 11864, 0, 32, 528, 802),
        strong(s, 469, 77, 944, 827),
    )
    yield s.finish(
        "𠡅",
        "丁を二横で挟み、短い縦と右上がりの横を通す",
        s.part("刂", 11140, 217, -78, 497, 730, keep=(0,)),
        s.cross(61, 514, 721, 0.59),
        solid(154, 388, 212, 739),
        s.cross(48, 550, 368, 0.54),
        s.stroke("㇀", 37, 108, 552, 290),
        strong(s, 478),
    )
    yield s.finish(
        "𠡦",
        "長い縦の両側に力を一つずつ、下に二横",
        s.part("乊", 9612, 112, 697, 874, 836, keep=(2,)),
        s.cross(69, 939, 610),
        solid(468, -78, 534, 752),
        *[ink(s.part("力", 11384, x, 277, x + 311, 573), 10, 7) for x in (90, 591)],
        s.cross(56, 950, 176, 0.69),
        s.cross(102, 918, 61),
    )
    yield s.finish(
        "𠡱",
        "旦に小の頭、力を右へ",
        s.part("削", 11241, 84, 550, 564, 783, keep=(0, 1)),
        s.upright(305, 504, 834),
        s.part("日", 20195, 102, 90, 551, 544),
        s.cross(55, 531, 7, 0.59),
        strong(s, 541),
    )
    yield s.finish(
        "𠡹",
        "上と夕の隣に又、下に力",
        s.part("上", 9523, 61, 597, 495, 840),
        s.part("夕", 14028, 55, 272, 502, 591),
        ink(s.part("又", 11858, 517, 368, 963, 800), 4, 5),
        s.part("力", 11384, 54, -77, 909, 309),
    )


def long_legs(s):
    yield s.finish(
        "𠡞",
        "白の下を左右に割り、右の脚を力の下へ",
        s.part("白", 27572, 93, 302, 474, 838),
        s.part("川", 16653, 43, -76, 236, 364, keep=(0,)),
        wrap(s, 315, 363),
        strong(s, 513, 99, 953, 835),
    )
    yield s.finish(
        "𠡤",
        "㐬の右下の乚を力の下に延ばす",
        s.part("㐬", 2490, 37, 364, 568, 837, keep=(3,)),
        s.part("㐬", 2490, 50, -79, 319, 393, keep=(0, 1)),
        wrap(s, 371, 390),
        strong(s, 484, 104, 937, 821),
    )
    yield s.finish(
        "𠢅",
        "虍と攵に力、最後の払いを下へ延ばす",
        s.part("䖍", 7311, 47, -72, 585, 840, keep=(2, 3)),
        *foot(s, "䖍", 7311, 1, 161, 594, 336),
        strong(s, 602, 101, 959, 817),
    )
    yield s.finish(
        "𠢖",
        "六の下に免、右の脚に力を載せる",
        ink(s.part("六", 10916, 45, 580, 570, 838), 5, 5),
        horn(s, 45, 311, 469, 580),
        s.part("口", 11898, 109, 129, 554, 437),
        solid(242, 174, 299, 397),
        s.part("川", 16653, 40, -76, 296, 183, keep=(0,)),
        wrap(s, 352, 185),
        strong(s, 573, 95, 961, 838),
    )


def stripes(s, a, b, lo, top):
    h = (top - lo) // 4
    return [
        *(
            [s.upright(x, lo, top, 55) for x in (232, 369)]
            if top > 770
            else [solid(232, lo, 287, top), solid(369, lo, 424, top)]
        ),
        *[solid(a, y, 260, y + 24) for y in range(lo + h, lo + 4 * h, h)],
        *[s.cross(404, b, y, 0.45) for y in range(lo + h, lo + 4 * h, h)],
    ]


def others(s):
    yield s.finish(
        "𠢴",
        "黒に短い角の頭を添え、右に力",
        horn(s, 33, 489, 491, 841),
        s.part("黒", 46945, 60, -79, 580, 663),
        strong(s, 584),
    )
    yield s.finish(
        "𠢻",
        "亠と非の縦を目につなぎ、底を右へ払う",
        s.part("亭", 9754, 56, 712, 600, 836, keep=(0,)),
        *stripes(s, 75, 597, 325, 741),
        s.post(126, -35, 343, 57, True),
        s.bend(158, 463, 33, 343, 58),
        solid(171, 217, 496, 242),
        solid(171, 122, 496, 147),
        ink(s.stroke("㇀", 47, -74, 586, 98), 4, 4),
        strong(s, 593),
    )
    yield s.finish(
        "𠢾",
        "日と横に縦を通し、韭と力を下に",
        s.cross(48, 611, 720, 0.66),
        s.part("日", 20195, 99, 352, 585, 690),
        s.upright(294, 322, 838),
        s.part("韭", 43817, 52, -37, 568, 290),
        strong(s, 604),
    )
    yield s.finish(
        "𠣋",
        "非の下に靈、右に力",
        *stripes(s, 66, 588, 548, 835),
        s.part("靈", 43510, 45, -66, 580, 606),
        strong(s, 597),
    )
    yield s.finish(
        "𠣏",
        "勹の中に止を置く",
        s.part("勹", 11526),
        s.upright(211, 78, 444),
        s.upright(444, 143, 594),
        s.cross(468, 711, 356, 0.62),
        s.cross(249, 734, 132, 0.66),
    )

"""Wind compounds, flying strokes and the food radical."""

from .alternates import END, curve, line, remap, shift, start
from .bends import flick
from .brine import column
from .chambers import paired
from .crossed_hands import again
from .fragments import fit, solid
from .gales import wind
from .granaries import cross_piece
from .lips import drop
from .pits import knife
from .rank_strokes import dotted, shoulders
from .singles import Drawing, ink
from .sprouts import shelter
from .strides import veil
from .towns import slope
from .walking import high, tight


def hooks(s, x):
    post = ink(s.stroke("㇆", x, -78, x + 152, 340), 7, 3)[0]
    post[1:3] = remap(post[1:3], lambda a, b: (a - 16, b))
    post[6:8] = remap(post[6:8], lambda a, b: (a - 28, b + 8))
    p = s.glyph("蘙", 35596)[5]
    blade = [*p[:4], END]
    out = [post]
    for y in (110, 5):
        (stroke,) = ink(fit([blade], x - 9, y, x + 120, y + 151), 7, 5)
        out.append(stroke)
    return out


def breeze(s, x=404):
    return s.part("䑺", 6979, x, -80, 970, 830, keep=(4, 5, 6, 7))


def meal(s, r=425):
    return [
        s.part("銀", 41517, 23, 468, r + 17, 841, keep=(5,)),
        s.cross(164, r - 110, 589, 0.4),
        s.upright(112, -76, 559),
        s.bend(148, r - 118, 220, 521),
        solid(139, 388, r - 87, 416),
        solid(140, 251, r - 87, 282),
        s.cross(156, r - 15, 146, 0.49),
        s.cross(149, r, 31, 0.56),
    ]


def small(s):
    for k, ch, cid, x, y in [
        ("𩗭", "戾", 18606, 534, 171),
        ("𩘈", "幽", 16895, 542, 146),
        ("𩘓", "斿", 20115, 537, 142),
        ("𩘖", "奓", 14118, 531, 133),
        ("𩘧", "射", 15688, 540, 123),
        ("𩘭", "羞", 31900, 516, 123),
        ("𩘹", "肅", 32388, 555, 152),
        ("𩘺", "貴", 38808, 558, 146),
        ("𩙆", "棠", 21388, 545, 130),
        ("𩙇", "隋", 43088, 545, 141),
        ("𩙑", "巤", 16665, 545, 146),
        ("𩙖", "歷", 22606, 535, 142),
        ("𩙘", "龍", 47367, 544, 119),
        ("𩙛", "薨", 35314, 554, 152),
    ]:
        part = (
            fit(s.glyph(ch, cid), x, y, 969, 833, keep=False)
            if ch in "幽棠隋薨"
            else ink(s.part(ch, cid, x, y, 966, 836), 2, 1)
        )
        note = ch
        if ch == "巤":
            part = (
                ink(s.part("腦", 32849, 559, 689, 912, 833, keep=(0, 1, 2)), 3, 1)
                + part[3:]
            )
        elif ch == "戾":
            part[0] = shift(part[0], 17, -1)
        elif ch == "貴":
            part[:2] = ink(fit(part[:2], 547, 134, 954, 267), 6, 6)
        elif ch == "隋":
            part[3][23:25] = shift(part[3][23:25], 30, 0)
            part[4][17:19] = shift(part[4][17:19], -9, -6)
            part = ink(part, 3, 1)
        elif ch == "棠":
            part[0] = shift(part[0], 5, 12)
            part[3][15:17] = shift(part[3][15:17], 13, 9)
            part = ink(part, 5, 1)
            part[1][9:11] = [line(776, 357)]
        elif ch == "薨":
            part = ink(part, 4, 2)
            part[1][10:12] = shift(part[1][10:12], 18, 0)
            part[1][0] = start(599, 550)
            part[1][1] = line(589, 550)
            part[1][-2] = line(599, 550)
            cap = part[0]
            part[:1] = [cap[:8] + cap[22:], [start(811, 743), *cap[9:22], END]]
            note = "薨。草冠は左右の縦画で止め、中央を空ける"
        elif ch == "奓":
            # Two instances of 夕, both dots contained in the lower arm.
            upper, lower = ink(s.part("多", 14035, 558, 129, 936, 610), 6, 3)
            lower = shift(lower, 0, -9)
            part = [*part[3:], upper, lower]
            note = "大と多。二つの夕の点は左払いから出さない"
        elif ch == "龍":
            part[0] = fit(part[:1], 581, 615, 637, 717)[0]
            part[1][7:12] = [
                line(544, 573),
                line(754, 573),
                curve((762, 573), (768, 577), (769, 584)),
                line(738, 626),
                line(719, 601),
            ]
            part[2] = remap(part[2], lambda u, v: (u + 10 if u == 784 else u, v))
        elif ch == "羞":
            part[1][13:16] = [
                curve((622, 339), (604, 224), (545, 136)),
                line(556, 126),
                curve((625, 207), (644, 325), (655, 415)),
            ]
            part[1][19:21] = shift(part[1][19:21], 25, 0)
            part[0] = fit(part[:1], 606, 737, 680, 831)[0]
        elif ch == "射":
            part[5] = shift(part[5], 8, 0)
        elif ch == "肅":
            part = fit(s.glyph(ch, cid), 550, 131, 965, 835, keep=False)
            part = ink(part, 4, 1)
        elif ch == "歷":
            part[0][2:4] = shift(part[0][2:4], 11, 0)
            part[2][18:20] = shift(part[2][18:20], 11, 0)
            part[1][13:16] = shift(part[1][13:16], 0, -14)
        yield s.finish(k, "風の中に" + note, wind(s), part)
    yield s.finish(
        "𩗸",
        "風と虍に十",
        wind(s),
        s.part("虍", 35721, 527, 180, 966, 840, keep=(1,)),
        ink(s.part("虍", 35721, 649, 438, 927, 605, keep=(0,)), 6, 7),
        s.cross(648, 957, 300, 0.51),
        s.upright(772, 110, 419),
    )
    yield s.finish(
        "𩘃",
        "風の中、巛と月、刂",
        wind(s),
        ink(s.part("腦", 32849, 549, 586, 809, 836, keep=(0, 1, 2)), 6, 3),
        s.post(543, 147, 517, 54, True),
        ink(s.part("司", 11925, 559, 130, 769, 557, keep=(1,)), 8, 1),
        solid(567, 267, 731, 292),
        solid(567, 384, 731, 409),
        knife(s, 799, 127, 966, 810),
    )
    yield s.finish(
        "𩘎", "風の中、宮を縦に重ねる", wind(s), s.part("宮", 15510, 526, 125, 953, 836)
    )
    yield s.finish(
        "𩘙",
        "風と囟、下は廾",
        wind(s),
        flick(s, 674, 723),
        *tight(s, 544, 383, 956, 764),
        *[ink(p, 6, 8) for p in cross_piece(s, 632, 480, 858, 661)],
        s.cross(524, 969, 262, 0.55),
        ink(s.stroke("㇓", 558, 126, 703, 371), 8, 3),
        s.upright(802, 85, 377),
    )
    yield s.finish(
        "𩘠",
        "夕と日を交互に置いて右に風",
        s.part("夕", 14028, 35, 572, 458, 846),
        *high(s, 100, 256, 422, 563),
        s.part("夕", 14028, 30, -75, 438, 260),
        breeze(s, 412),
    )
    yield s.finish(
        "𩘡",
        "風の中を分けた草冠と三つの刀にする",
        wind(s),
        *paired(s, 539, 960, 652, 840),
        ink(s.part("刀", 11138, 560, 410, 936, 632), 8, 4),
        *[ink(s.part("刀", 11138, x, 147, x + 181, 382), 7, 3) for x in (557, 772)],
    )
    yield s.finish(
        "𩘦",
        "風に臼と方",
        wind(s),
        s.part("臼", 33186, 558, 480, 946, 835),
        s.part("方", 20103, 551, 126, 960, 486),
    )
    yield s.finish(
        "𩘿",
        "風の内側、横折れを二つ、工と口を挟む",
        wind(s),
        s.bend(541, 849, 550, 790),
        s.cross(596, 826, 694, 0.38),
        solid(683, 592, 741, 702),
        s.post(552, 380, 615),
        solid(567, 574, 878, 601),
        s.cross(622, 855, 495, 0.39),
        solid(703, 394, 761, 506),
        s.cross(627, 903, 412, 0.39),
        s.stroke("㇆", 623, 107, 961, 387),
        *tight(s, 562, 155, 816, 309),
    )
    yield s.finish(
        "𩙊",
        "風の右は囲いに交差と四点、下に月",
        wind(s),
        *column(s, 546, 470, 975, 841, 107),
    )
    yield s.finish(
        "𩙎",
        "風の中に二口、里に横を一つ加える",
        wind(s),
        *tight(s, 541, 635, 733, 827),
        *tight(s, 761, 635, 965, 827),
        *high(s, 566, 351, 926, 622),
        s.upright(709, 124, 602),
        *[s.cross(558, 944, y, 0.4) for y in (123, 204, 289)],
    )


def herd(s, x):
    return [
        ink(s.stroke("㇒", x, 181, x + 112, 318), 10, 5),
        ink(s.stroke("㇁", x + 34, -70, x + 126, 241), 8, 6),
        ink(s.stroke("㇒", x + 2, 94, x + 94, 205), 8, 5),
        ink(s.stroke("㇒", x + 1, 15, x + 115, 137), 8, 6),
    ]


def fan(s):
    yield s.finish(
        "𩙏",
        "鼓の右上を山にして風を添える",
        s.part("鼓", 47086, 37, 38, 259, 836, keep=(0, 1, 2, 3, 4)),
        s.part("山", 15875, 279, 410, 477, 820),
        again(s, 239, -42, 479, 375),
        breeze(s, 492),
    )
    yield s.finish(
        "𩙐",
        "林と風の折れに虫を入れる",
        ink(s.part("林", 20875, 44, 582, 541, 831), 1, 6),
        fit(wind(s), 33, -78, 955, 552),
        ink(s.part("虫", 35789, 548, 103, 961, 825), 4, 1),
    )
    yield s.finish(
        "𩙓",
        "風の中に分けた草冠と罒、冖の下に元",
        wind(s),
        *paired(s, 539, 968, 735, 839),
        s.part("罒", 31772, 567, 578, 940, 707),
        ink(veil(s, 535, 437, 955, 558), 9, 2),
        ink(s.part("元", 10845, 559, 115, 956, 426), 6, 2),
    )
    upper = s.part("風", 44099, 46, 454, 958, 835)
    outer = fit(wind(s), 30, -74, 971, 442, keep=False)
    inner = fit(s.glyph("龜", 47400), 519, 38, 933, 452, keep=False)
    cross = fit([inner[0]], 784, 138, 855, 218)
    yield s.finish(
        "𩙠",
        "風の下にもう一つの風を置き、内側に龜。中央を横画二本で貫く",
        ink(upper, 0, 2),
        ink(outer, 1, 3),
        ink(cross, 1, 1),
        ink(inner[1:6], 3, 2),
        inner[6],
        ink([inner[7]], 3, 2),
    )
    yield s.finish(
        "𩙢",
        "風で鬼を受けて、その下に二組の八と豕。右下は左が点、右が払い",
        ink(fit(wind(s), 31, 363, 951, 835, keep=False), 2, 2),
        ink(s.part("鬼", 45410, 531, 498, 935, 839), 4, 2),
        dotted(s, 39, -77, 483, 334, 4, 2),
        shoulders(s.glyph("隊", 62891, 1), 511, -77, 961, 334, 4, 2),
    )
    crown = s.part("飌", 44182, 28, 373, 960, 839)
    p = crown[3]
    p[4:7] = remap(p[4:7], lambda u, v: (u, v - 7))
    p[0] = start(303, 625)
    p[56] = curve((316, 604), (340, 606), (351, 614))
    p[57] = curve((365, 615), (377, 618), (382, 621))
    for j in (5, 11):
        crown[j][1:9] = remap(crown[j][1:9], lambda u, v: (u, v + 7))
    for j in (4, 10):
        crown[j] = remap(crown[j], lambda u, v: (u, v + 4))
    p[34:37] = remap(p[34:37], lambda u, v: (u + 8 if u > 460 else u - 5, v))
    crown[1][14:17] = remap(crown[1][14:17], lambda u, v: (u - 11 if u > 790 else u, v))
    for j in (7, 12):
        crown[j] = remap(crown[j], lambda u, v: (min(u, 488), v + 11))
    crown[5][10:13] = remap(crown[5][10:13], lambda u, v: (u - 8, v))
    crown[11][10:13] = remap(crown[11][10:13], lambda u, v: (u - 12, v))
    crown[1][20:25] = remap(
        crown[1][20:25], lambda u, v: (u + 10 if u < 717 else u - 10, v)
    )
    water = ink(s.part("流", 23312, 528, -74, 974, 358, keep=(2, 3, 4, 5, 6)), 2, 1)
    water[0][9:11] = remap(water[0][9:11], lambda u, v: (u - 8, v - 21))
    water[4][0:3] = remap(water[4][0:3], lambda u, v: (u + 9, v + 3))
    water[4][-2] = line(*water[4][0][1][0])
    water[2][2:4] = remap(water[2][2:4], lambda u, v: (u + 5, v))
    water[4][4:7] = remap(water[4][4:7], lambda u, v: (u, v + 6))
    water[4][19:21] = remap(water[4][19:21], lambda u, v: (u + 29, v))
    yield s.finish(
        "𩙣",
        "飌の下は三つの鉤に左払いを二本ずつ。右下に流",
        crown,
        *[hooks(s, x) for x in (42, 197, 352)],
        water,
        ink(s.part("流", 23312, 539, 251, 630, 349, keep=(0,)), 11, 3),
        ink(s.part("流", 23312, 530, 152, 611, 241, keep=(1,)), 11, 3),
    )

    yield s.finish(
        "𩙤",
        "雚の下に三つの豕、右に風",
        s.part("雚", 43244, 32, 359, 507, 839),
        s.cross(50, 526, 302, 0.52),
        *[g for x in (33, 183, 333) for g in herd(s, x)],
        ink(s.stroke("㇏", 439, 47, 507, 179), 5, 4),
        breeze(s, 501),
    )


def soar(s):
    a, p = s.glyph("飛", 44199)
    yield s.finish(
        "𩙱",
        "二つの飛ぶ羽に長い縦、左に冫",
        a,
        p[:15] + [line(228, 595)] + p[25:29] + [line(442, 361)] + p[30:],
        drop(s, 65, 405, 177, 577),
        slope(s, 49, 95, 258, 251),
    )
    yield s.finish(
        "𩚃",
        "人の下で短い上の縦に横を出し、下を旦にする",
        shelter(s, 467, 842, 29, 973),
        s.upright(453, 406, 677),
        s.cross(494, 776, 477, 0.52),
        s.part("日", 20195, 194, 29, 861, 447),
        s.cross(58, 944, -49, 0.7),
    )
    yield s.finish(
        "𩚋",
        "横の下に二つの横画を出す食偏と卜に乙",
        *meal(s, 419),
        s.upright(602, 464, 835),
        s.cross(615, 933, 651, 0.6),
        s.part("乙", 9633, 434, -49, 959, 511),
    )


def draw(original):
    s = Drawing(original)
    yield from small(s)
    yield from fan(s)
    yield from soar(s)

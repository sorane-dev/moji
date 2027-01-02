"""Horizontal hands, stakes and bows, with distinct hooked terminals."""

from .alternates import END, curve, line, remap, start
from .bends import flick
from .fragments import fit, solid
from .lips import drop
from .mansions import beam, linked_beam
from .mouths import mouth
from .partners import people
from .pits import pit
from .singles import Drawing, ink
from .soils import cap


def draw(original):
    s = Drawing(original)
    yield from gates(s)
    yield from flanks(s)
    yield from stakes(s)
    yield from hooks(s)
    yield from bows(s)
    yield from arrows(s)


def gates(s):
    yield s.finish(
        "𢍖",
        "縦二本の内に一、田と廾",
        s.part("川", 16653, 29, -77, 193, 837, keep=(0,)),
        s.upright(843, -77, 836),
        s.cross(224, 791, 697, 0.53),
        s.part("田", 26957, 289, 330, 761, 633),
        solid(490, 610, 546, 834),
        s.part("弄", 17168, 199, -79, 818, 319, keep=(1,)),
    )
    yield s.finish(
        "𢍗",
        "一の下に夕と攵、下に廾",
        s.cross(60, 951, 772, 0.67),
        ink(s.part("夕", 14028, 38, 311, 514, 787), 5, 4),
        ink(s.part("攵", 19897, 473, 310, 964, 764), 4, 3),
        beam(s, 322),
    )
    yield s.finish(
        "𢍘",
        "囲に払いを足し廾の上に置く",
        flick(s, 455, 721),
        s.part("囲", 13158, 166, 281, 850, 752),
        beam(s, 265),
    )
    yield s.finish(
        "𢍙",
        "囲いの中の交差を二つにし下に廾",
        flick(s, 465, 728),
        mouth(s, 147, 285, 871, 756),
        *[ink(s.part("㐅", 2451, x, 373, x + 228, 663), 7, 7) for x in (239, 501)],
        beam(s, 265),
    )
    yield s.finish(
        "𢍨",
        "米と去、下に廾",
        s.part("米", 30372, 62, 522, 932, 835),
        s.part("弆", 17171, 41, -78, 962, 526),
    )
    tree = s.glyph("朿", 20750)[0]
    spread = (
        [start(464, 410)]
        + tree[7:14]
        + [
            curve((637, 318), (698, 245), (768, 131)),
            curve((848, 73), (877, 255), (529, 394)),
            END,
        ]
    )
    yield s.finish(
        "𢍫",
        "木に折れた口を二つ重ね开を添える",
        s.cross(35, 475, 715, 0.47),
        s.upright(228, -76, 837, 57),
        *[
            k
            for b in (287, 521)
            for k in (
                s.part("川", 16653, 35, b - 82, 159, b + 114, keep=(0,)),
                s.bend(114, 390, b - 43, b + 128, 49),
                solid(122, b, 403, b + 26),
            )
        ],
        fit([spread], 36, -66, 461, 327),
        s.part("开", 17160, 491, -73, 967, 810),
    )
    yield s.finish(
        "𢍬",
        "凵の中に日、口と日を重ねて廾",
        pit(s, 167, 870, 807, 572),
        s.part("日", 20195, 342, 646, 676, 847),
        mouth(s, 282, 426, 722, 567),
        s.part("日", 20195, 192, 229, 807, 409),
        linked_beam(s),
    )
    yield s.finish(
        "𢍭",
        "凹の下に弁を二つ",
        s.part("凹", 11125, 158, 480, 851, 799),
        *[s.part("弁", 17161, x, -76, x + 427, 463) for x in (59, 518)],
    )


def grip(s, x=42, r=963, b=273, t=833):
    a, p = s.glyph("𦥑", 60853)
    return [fit([a], x, b, x + 201, t), fit([p], r - 198, b, r, t - 8)]


def flanks(s):
    yield s.finish(
        "𢍮",
        "工の左右に人と口、下に廾",
        s.cross(57, 952, 767, 0.61),
        s.cross(57, 952, 315, 0.61),
        solid(461, 335, 529, 772),
        *[
            q
            for x in (97, 562)
            for q in (
                people(s, x, 554, x + 333, 753),
                mouth(s, x + 53, 382, x + 289, 557),
            )
        ],
        beam(s, 265),
    )
    yield s.finish(
        "𢍯",
        "臼の左右で同を囲み廾を支える",
        *grip(s),
        s.part("同", 11947, 282, 282, 723, 842),
        beam(s, 255),
    )
    yield s.finish(
        "𢍲",
        "臼の左右と酉、下に廾",
        *grip(s),
        s.part("酉", 40961, 269, 286, 724, 827),
        beam(s, 255),
    )
    yield s.finish(
        "𢍷",
        "止二つと厂、内に秝と日、下は廾",
        *[
            q
            for x in (62, 516)
            for q in (
                s.upright(x + 81, 701, 817, 52),
                s.upright(x + 204, 700, 845, 53),
                s.cross(x + 208, x + 362, 760, 0.36),
                s.cross(x, x + 432, 686, 0.44),
            )
        ],
        s.part("厂", 11750, 34, -79, 966, 678),
        *[s.part("禾", 28945, x, 303, x + 333, 581) for x in (233, 603)],
        s.part("日", 20195, 281, 95, 847, 286),
        s.part("弄", 17168, 205, -81, 958, 86, keep=(1,)),
    )
    yield s.finish(
        "𢍹",
        "臼の中央に囟を二つ、下に廾",
        *[
            v
            for b in (285, 580)
            for v in (
                *grip(s, x=66, r=931, b=b, t=b + 251),
                ink(s.part("囟", 13127, 326, b, 686, b + 270), 4, 2),
            )
        ],
        beam(s, 260),
    )


def stakes(s):
    yield s.finish(
        "𢍺", "七の右上に点", s.part("七", 9515), drop(s, 611, 607, 770, 771)
    )
    p = s.glyph("𠂇", 59412)[0]
    yield s.finish(
        "𢍽",
        "左の払いの中に縦提、右に弋",
        fit([p], 36, -71, 468, 838),
        s.upright(299, 25, 476),
        s.stroke("㇀", 223, -66, 542, 133),
        s.part("弋", 17182, 458, -75, 967, 845),
    )
    a, t, p, low = s.glyph("武", 22578)
    yield s.finish(
        "𢎁",
        "弋の左の横画の下に縦と人",
        a,
        t,
        p,
        s.post(118, -63, 421, 61, True),
        s.cross(137, 644, 43, 0.54),
        ink(s.part("人", 9779, 212, 119, 570, 467), 5, 3),
    )
    a, t, p, low = s.glyph("武", 22578)
    yield s.finish(
        "𢎇",
        "弋で十と手を囲う",
        a,
        t,
        p,
        s.upright(289, 575, 841),
        s.part("手", 18640, 41, -77, 584, 495),
    )
    _, t, p, _ = s.glyph("武", 22578)
    yield s.finish(
        "𢎑",
        "弋の下に異",
        fit([p, t], 45, -72, 964, 853),
        s.part("異", 27054, 47, -73, 578, 521),
    )
    a, t, p, low = s.glyph("武", 22578)
    # Lengthen the sweep around the enclosed 曷.
    slant = (
        remap(p[:5], lambda x, y: (round(x * 0.66), y))
        + [curve((420, 66), (539, -45), (827, -27))]
        + p[6:12]
        + [curve((551, 65), (473, 203), (454, 554))]
        + remap(
            p[13:], lambda x, y: (round(x * 0.594) if x > 723 else round(x * 0.692), y)
        )
    )
    yield s.finish(
        "𢎔",
        "武の払いを曷の下まで伸ばす",
        fit([a], 77, 684, 332, 756),
        fit([low], 38, -40, 425, 501),
        slant,
        fit([t], 475, 654, 562, 794),
        s.part("曷", 20621, 566, 123, 953, 837),
    )


def bow(s):
    return s.glyph("弓", 17194)[0]


def lower(s):
    p = bow(s)
    return (
        [start(242, 697), line(174, 475)]
        + p[6:22]
        + [
            curve((249, 442), (290, 558), (301, 658)),
            curve((329, 661), (338, 672), (342, 680)),
            END,
        ]
    )


def bar_hook(s):
    p = bow(s)
    return [start(109, 334), line(117, 304)] + p[9:21] + [END]


def hooks(s):
    p = bow(s)
    yield s.finish(
        "𢎗",
        "弓の左下の折れを広げる",
        fit(
            [remap(p, lambda x, y: (x - 54 if x < 296 and y <= 334 else x, y))],
            91,
            -70,
            896,
            778,
        ),
    )
    yield s.finish(
        "𢎘",
        "横鉤と弓の下半",
        fit([bar_hook(s)], 69, 369, 928, 823),
        fit([lower(s)], 107, -64, 958, 712),
    )
    yield s.finish(
        "𢎙",
        "横鉤の下に左へ傾いた折れを置き、上下二段に重ねる",
        *[
            u
            for y in (-69, 413)
            for u in (
                ink(fit([bar_hook(s)], 86, y + 234, 893, y + 423), 0, 3),
                ink(fit([lower(s)], 143, y + 6, 928, y + 337), 1, 4),
            )
        ],
    )
    yield s.finish("𢎚", "弓の下に点を入れる", bow(s), drop(s, 354, 94, 532, 253))
    p = bow(s)
    yield s.finish(
        "𢎜",
        "弓の初めの横と右上の縦を離す",
        s.cross(117, 664, 746, 0.66),
        [start(754, 832)]
        + p[3:27]
        + [line(821, 797), curve((847, 800), (855, 814), (861, 821)), END],
    )
    yield s.finish(
        "𢎝",
        "彐の最下部から弓の下半",
        s.bend(212, 695, 472, 800),
        solid(212, 626, 721, 655),
        s.cross(47, 953, 462, 0.62),
        fit([lower(s)], 155, -78, 859, 492),
    )


def bows(s):
    p = bow(s)
    yield s.finish(
        "𢎟",
        "弓の上の間に縦、下の鉤を払う",
        p[:10] + [curve((784, 158), (756, 39), (705, -51)), line(766, -69)] + p[17:],
        solid(462, 519, 524, 741),
    )
    yield s.finish("𢎠", "弓の中段に縦", bow(s), solid(462, 325, 524, 526))
    p = bow(s)
    yield s.finish(
        "𢎣",
        "弓に通した縦画を上の払いまで上げる",
        cap(s, 138, 802, 841),
        fit([p], 98, 31, 918, 667),
        s.post(465, -76, 765, 65),
    )
    yield s.finish(
        "𢎥",
        "下の鉤に二を加える",
        bow(s),
        s.cross(133, 571, 168, 0.57),
        s.cross(82, 616, 48, 0.57),
    )
    yield s.finish(
        "𢎧",
        "弓の横折れを三段に繰り返す",
        s.bend(106, 718, 635, 805),
        solid(211, 665, 766, 694),
        s.post(188, 457, 676, 64, True),
        s.bend(203, 757, 380, 526),
        solid(204, 402, 787, 432),
        s.post(183, 162, 425, 64, True),
        fit([bar_hook(s)], 185, -81, 896, 241),
    )
    yield s.finish(
        "𢎨",
        "弔の下に左払い",
        s.part("弔", 17196),
        ink(s.stroke("㇒", 62, 23, 498, 334), 6, 6),
    )


def arrows(s):
    yield s.finish(
        "𢎬",
        "左に弓、右は左右の払いの間に点",
        s.part("彅", 17298, 37, -78, 432, 823, keep=(5,)),
        ink(s.part("乁", 9599, 514, -59, 961, 823), 12, 3),
        s.part("川", 16653, 396, -76, 667, 642, keep=(0,)),
        drop(s, 630, 161, 781, 392),
    )
    h, p, k = s.glyph("弔", 17196)
    top = p[:10] + [line(530, 319)] + p[14:]
    yield s.finish(
        "𢎮",
        "弔の下部を人と一にする",
        fit([h, top, k], 101, 231, 925, 814),
        ink(s.part("人", 9779, 41, 26, 963, 464), 5, 4),
        s.cross(60, 949, -58, 0.68),
    )
    p = s.glyph("武", 22578)[2]
    yield s.finish(
        "𢎯",
        "弓と戈の払いを重ねる",
        fit([bow(s)], 121, 150, 923, 656),
        remap(
            p,
            lambda x, y: (
                x - 163 if 497 < x < 740 else x,
                y + 136 if 540 < y < 683 else y,
            ),
        ),
        ink(s.stroke("㇒", 52, -69, 677, 289), 1, 2),
    )
    p = bow(s)
    yield s.finish(
        "𢎱",
        "上に縦、下に縦と払いを添える",
        fit(
            [remap(p, lambda x, y: (x + 95 if 402 < x < 610 and y < 137 else x, y))],
            108,
            69,
            916,
            806,
        ),
        solid(462, 570, 524, 759),
        s.post(464, -75, 412, 62),
        ink(s.stroke("㇒", 67, 39, 495, 402), 8, 4),
    )

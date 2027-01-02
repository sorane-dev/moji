"""Repeated trees, breath and the individual strokes of stopping."""

from .alternates import line
from .compact import cell
from .forests import foot
from .fragments import fit, solid
from .lips import drop
from .moonlight import wood
from .mouths import mouth
from .palms import robe
from .partners import people
from .pits import knife, pit
from .rails import hood
from .singles import Drawing, ink
from .soils import cap
from .sprouts import shelter
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from perfumes(s)
    yield from forests(s)
    yield from paws(s)
    yield from feet(s)
    yield from upright(s)
    yield from rivers(s)
    yield from steps(s)
    yield from face(s)
    yield from reflect(s)
    yield from final(s)


def field(s, x, b, r, t):
    return s.part("田", 26957, x, b, r, t)


def marked(s, x, b, r, t):
    w = (x + r) // 2
    t0 = t - 104
    origin = b + 156 if t - b > 528 else b + 82
    size = (t0 - origin - (83 if t - b > 528 else 36)) // 2
    return [
        mouth(s, x, b, r, t0 + 24),
        s.upright(w - 25, t0 - (33 if t - b > 528 else 6), t, 56),
        s.cross(w, r, t - 66, 0.35),
        *[
            people(s, x + 88, y, r - 94, y + size - 4)
            for y in (origin, origin + size + 7)
        ],
    ]


def perfumes(s):
    jar = ink(fit(s.glyph("鬯", 45379), 169, -63, 550, 298, keep=False), 4, 3)
    jar[5] = fit([jar[5]], 247, 131, 472, 295)[0]
    jar[2] = fit([jar[2]], 432, 168, 481, 212)[0]
    jar[0] = fit([jar[0]], 327, 126, 374, 165)[0]
    yield s.finish(
        "𣡫",
        "木の下の口を二段に分け、二本の縦画で貫く。下は鬯と寸",
        ink(s.part("森", 21412, 41, 596, 958, 834, keep=(2,)), 0, 4),
        cell(s, 225, 502, 790, 597),
        cell(s, 157, 352, 852, 451),
        *[solid(x, 358, x + 54, 581) for x in (364, 581)],
        jar,
        ink(s.stroke("㇒", 44, 163, 232, 347), 9, 6),
        ink(s.part("寸", 15671, 549, -75, 952, 299), 1, 2),
    )

    yield s.finish(
        "𣡰",
        "人と果、下に二つの果を並べる",
        shelter(s, 612, 842),
        s.part("果", 20881, 75, 308, 932, 648),
        *[s.part("果", 20881, x, -78, x + 437, 297) for x in (43, 517)],
    )
    yield s.finish(
        "𣡴",
        "木と勹の中に轟",
        wood(s, 335),
        fit([hood(s, 44)], 306, -77, 964, 839),
        fit(s.glyph("轟", 39933), 335, 27, 806, 635, keep=False),
    )
    yield s.finish(
        "𣡷",
        "覀と二つの囲みに人を二段、下に木",
        s.part("覃", 37282, 75, 550, 953, 809, keep=(1, 2, 5)),
        *[y for x in (122, 531) for y in marked(s, x, 147, x + 376, 546)],
        foot(s, 119),
    )


def forests(s):
    yield s.finish(
        "𣡺",
        "上下に田二つ、中段に木と回",
        *[field(s, x, y, x + 382, y + 248) for x in (98, 531) for y in (-77, 584)],
        s.part("木", 20718, 49, 176, 474, 560),
        s.part("回", 13126, 511, 186, 950, 560),
    )
    yield s.finish(
        "𣡼",
        "人を二段に置く枠三つの下に木",
        *[y for x in (98, 524) for y in marked(s, x, 215, x + 389, 548)],
        mouth(s, 148, 576, 886, 765),
        s.upright(471, 715, 841),
        s.cross(497, 922, 789, 0.46),
        *[people(s, 254, y, 786, y + 40) for y in (632, 693)],
        foot(s, 193),
    )
    yield s.finish(
        "𣡽",
        "上下二段にそれぞれ四本の木",
        *[
            s.part(
                "楙", 21603, 54 + j, y, 282 + j, y + 451, keep=(1 if j == 654 else 0,)
            )
            for j in (0, 218, 436, 654)
            for y in (-79, 383)
        ],
    )


def gasp(s, x=473, b=-79, t=833):
    return s.part("歌", 22527, x, b, 970, t, keep=(5,))


def upper(s):
    p = s.part("天", 14057, 73, -75, 537, 431)[0]
    p[18:23] = [line(320, 200)]
    return p


def paws(s):
    yield s.finish(
        "𣢑",
        "山の縦を下ろし、下を提とする",
        pit(s, 113, 474, 650, 190),
        s.upright(269, 57, 836, 63),
        s.stroke("㇀", 59, -65, 480, 124),
        gasp(s, 444),
    )
    yield s.finish(
        "𣢭",
        "厂に水、欠",
        s.part("厂", 11750, 32, -71, 506, 825),
        s.part("亅", 9693, 167, -77, 392, 709),
        ink(s.stroke("㇇", 173, 18, 287, 557), 6, 2),
        ink(s.stroke("㇒", 345, 405, 478, 603), 7, 6),
        drop(s, 318, 119, 515, 466),
        gasp(s, 515),
    )
    yield s.finish(
        "𣢸",
        "止を高く置いて天と重ね、右に欠",
        s.part("止", 22572, 69, 474, 514, 838),
        upper(s),
        drop(s, 288, -9, 474, 138),
        gasp(s, 489),
    )
    yield s.finish(
        "𣣦",
        "口、巛を二段に重ねて欠",
        mouth(s, 83, 509, 465, 815),
        *[
            ink(s.part("巛", 16651, x, y, x + 415, y + 255), 6, 4)
            for x, y in ((47, 207), (47, -77))
        ],
        gasp(s, 449),
    )


def poles(s):
    return [
        cap(s, 72, 524),
        s.cross(54, 542, 587, 0.46),
        s.upright(267, 48, 752, 57),
        pit(s, 77, 535, 526, -44),
        *[ink(s.stroke("㇓", x, 109, x + 82, 444), 8, 2) for x in (162, 357)],
    ]


def weave(s):
    a, b, p, c, d = s.part("垂", 13371, 54, 213, 562, 833)
    p[16:24] = [line(278, 2), line(335, 2)]
    return [a, b, p, c, d]


def feet(s):
    yield s.finish("𣣨", "千に凵、内に短い払い二つ、欠", *poles(s), gasp(s, 506))
    yield s.finish(
        "𣣮", "垂の下を山とする", weave(s), pit(s, 110, 506, 271, -55), gasp(s, 513)
    )
    yield s.finish(
        "𣣯",
        "勹に三つの凵を通して欠",
        fit([hood(s, 47)], 42, -76, 583, 841),
        *[pit(s, 137, 437, y + 141, y) for y in (68, 268, 466)],
        s.upright(250, 78, 630, 51),
        gasp(s, 549),
    )
    yield s.finish(
        "𣣸",
        "直の中を人の二段とし欠を置く",
        s.post(85, -71, 737, 59, True),
        s.cross(105, 578, -2, 0.44),
        *marked(s, 194, 89, 584, 822),
        gasp(s, 568),
    )


def basket(s):
    return [
        s.cross(86, 509, 721, 0.48),
        solid(265, 541, 321, 835),
        s.cross(48, 520, 534, 0.46),
        s.cross(78, 524, 360, 0.48),
        *[solid(x, 381, x + 54, 733) for x in (146, 393)],
    ]


def upright(s):
    yield s.finish(
        "𣤀",
        "而の上に縦と二本の横画",
        s.post(123, 488, 788, 60, True),
        s.cross(144, 516, 734, 0.48),
        s.cross(145, 494, 608, 0.45),
        s.part("而", 32140, 44, -76, 518, 557),
        gasp(s, 507),
    )
    yield s.finish(
        "𣤂",
        "卉の下を木にして欠を置く",
        *basket(s),
        s.part("朴", 20734, 48, -79, 516, 320, keep=(1,)),
        gasp(s, 482),
    )
    yield s.finish(
        "𣤎",
        "二点の辶に肖と欠",
        s.part("逍", 40278, 26, -75, 962, 809, keep=(2, 3, 7)),
        s.part("肖", 32421, 308, 86, 580, 797),
        gasp(s, 577, 82, 826),
    )


def rivers(s):
    yield s.finish(
        "𣤏",
        "人と一の下に舟と刂。舟の横画は右上がり。右に欠",
        shelter(s, 548, 835, 44, 580),
        s.cross(122, 353, 785, 0.4),
        s.cross(192, 458, 526, 0.43),
        ink(s.part("舸", 33313, 38, -72, 378, 480, keep=(0, 1, 5, 6)), 4, 2),
        knife(s, 396, -76, 559, 488),
        gasp(s, 554),
    )
    yield s.finish(
        "𣤟",
        "士、冖に儿、下を电に変えて欠",
        s.part("士", 13958, 60, 536, 542, 837),
        veil(s, 49, 350, 532, 521),
        s.part("充", 10847, 64, 311, 512, 483, keep=(0, 1)),
        s.part("电", 26962, 89, -52, 550, 302),
        gasp(s, 536),
    )
    yield s.finish(
        "𣤬",
        "龷に人を四つ、下に二つの縦と欠",
        s.part("共", 10923, 39, 529, 563, 837, keep=(2, 3)),
        *[people(s, x, y, x + 192, y + 174) for x in (65, 327) for y in (121, 318)],
        *[s.upright(x, -78, 183, 51) for x in (148, 401)],
        gasp(s, 513),
    )


def steps(s):
    yield s.finish(
        "𣤳",
        "直の下に彼、右に欠",
        s.part("真", 27818, 56, 389, 589, 838, keep=(0, 3, 4, 5, 6)),
        s.part("彼", 17401, 44, -79, 542, 359),
        gasp(s, 561),
    )
    yield s.finish(
        "𣤷",
        "士に二つの目、下は木",
        s.part("士", 13958, 67, 588, 579, 837),
        *[s.part("目", 27746, x, 213, x + 207, 560) for x in (99, 347)],
        s.part("朴", 20734, 49, -79, 546, 188, keep=(1,)),
        gasp(s, 543),
    )
    yield s.finish(
        "𣤻",
        "右を閉じた二と矢、一と自、止、右に欠",
        s.bend(48, 223, 542, 820, 52),
        solid(58, 570, 254, 597),
        s.part("矢", 28139, 35, -76, 294, 496),
        s.cross(347, 647, 763, 0.43),
        s.part("自", 33151, 345, 382, 623, 789),
        s.part("武", 22578, 318, -48, 645, 336, keep=(3,)),
        gasp(s, 623),
    )


def supports(s):
    return [
        s.cross(40, 554, 562, 0.47),
        s.cross(48, 551, 270, 0.45),
        *[solid(x, 451, x + 54, 578) for x in (203, 341)],
        *[s.post(x, 359, 495, 53, True) for x in (93, 462)],
        solid(112, 468, 232, 495),
        solid(362, 468, 501, 495),
        solid(113, 366, 226, 393),
        solid(361, 366, 498, 393),
        *[s.post(x, 151, 382, 54, True) for x in (201, 341)],
        *[s.post(x, 39, 197, 53, True) for x in (93, 462)],
        solid(117, 176, 232, 202),
        solid(364, 176, 498, 202),
        solid(117, 80, 223, 107),
        solid(364, 80, 499, 107),
        *[solid(x, -3, x + 54, 105) for x in (202, 341)],
        s.stroke("㇀", 47, -72, 559, 42),
    ]


def face(s):
    yield s.finish(
        "𣤼",
        "士の下は左右に出る折れを二列。両列を横画で結び、底を提に",
        s.part("士", 13958, 35, 638, 556, 837),
        *supports(s),
        gasp(s, 545),
    )
    yield s.finish(
        "𣥁",
        "革の縦を払い、点を加えて鳥と欠",
        s.part("鞠", 43664, 37, 96, 337, 829, keep=(4, 5, 6, 7)),
        s.part("川", 16653, 48, -77, 211, 244, keep=(0,)),
        drop(s, 163, -51, 334, 117),
        s.cross(38, 347, 75, 0.41),
        s.part("鳥", 46081, 326, -76, 663, 841),
        gasp(s, 648),
    )
    yield s.finish("𣥂", "少から右上の点を除く", s.part("少", 15713, keep=(1, 2, 3)))
    yield s.finish(
        "𣥄",
        "正の縦と短い横の位置を左右で入れ替える",
        s.cross(87, 930, 725, 0.72),
        solid(451, -15, 515, 748),
        solid(125, 350, 480, 379),
        s.upright(727, -29, 434),
        s.cross(43, 956, -49, 0.7),
    )


def halt(s, x, b, r, t):
    return [
        s.cross(x, r, b, 0.57),
        s.upright(x + 153, b + 5, t - 90, 63),
        s.upright(x + 411, b + 10, t),
        s.cross(x + 432, r - 91, b + (t - b) // 2, 0.55),
    ]


def stop(s, b=437):
    return halt(s, 62, b, 959, 839)


def reflect(s):
    yield s.finish(
        "𣥋",
        "右上がりの払いの下に止と二、右に横画を加える",
        cap(s, 103, 887),
        s.part("止", 22572, 89, 93, 919, 756),
        s.cross(531, 932, 329, 0.51),
        s.cross(53, 967, -50, 0.63),
    )
    yield s.finish(
        "𣥏",
        "止の下を衣の払いと結ぶ",
        stop(s, 479),
        ink(fit(robe(s), 62, -76, 963, 499), 2, 3),
    )
    yield s.finish(
        "𣥑",
        "止の下に冂、点と縦",
        stop(s, 503),
        s.part("冂", 10946, 133, -79, 897, 428),
        drop(s, 351, 176, 576, 361),
        s.upright(441, -67, 147, 63),
    )


def final(s):
    yield s.finish(
        "𣥒",
        "上下を返した止と止",
        s.bend(77, 772, 422, 800, 62),
        solid(483, 407, 545, 781),
        solid(167, 578, 503, 607),
        halt(s, 54, -52, 945, 349),
    )
    yield s.finish(
        "𣥓",
        "止の末尾を気の折れにし、内に止",
        s.part("气", 22880, 75, -61, 970, 644, keep=(2,)),
        s.upright(225, 578, 771),
        s.upright(463, 584, 839),
        s.cross(500, 848, 715, 0.54),
        s.part("止", 22572, 58, 12, 654, 505),
    )
    yield s.finish(
        "𣥗",
        "止の下の字は縦を左に入れ替え、下を横に払う",
        stop(s, 487),
        s.upright(430, -24, 385),
        s.upright(709, -26, 269),
        solid(148, 173, 472, 202),
        s.cross(59, 958, -40, 0.58),
    )

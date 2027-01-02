"""Black, frogs, drums and mice."""

from .alternates import END, curve, line, remap, shift, start, window
from .arches import pair
from .crossed_hands import again
from .effort import horn
from .fragments import fit, solid
from .frog_forms import body, closed
from .hemp import hemp, woven
from .lips import drop
from .outstretched import broad
from .roots import wrap
from .singles import Drawing, ink
from .squares import box
from .strides import veil


def yellow(s):
    yield s.finish(
        "𪎯",
        "麻の下に貴。中と貝の縦画に間を取る",
        *hemp(s, 459),
        ink(s.part("貴", 38808, 207, -74, 956, 441), 1, 3),
    )
    yield s.finish(
        "𪎲",
        "业と殳の下に麻、广の中の縦画を下まで延ばす",
        *woven(s),
        ink(s.part("靡", 43566, 45, -74, 958, 365, keep=(4,)), 1, 6),
        s.part("靡", 43566, 201, -78, 952, 262, keep=(0, 1, 2, 3, 6, 7)),
    )
    yield s.finish(
        "𪏫",
        "黄に出と票",
        s.part("黄", 46914, 34, -69, 483, 820),
        s.part("出", 11127, 518, 534, 938, 831),
        s.part("票", 28775, 477, -78, 970, 518),
    )
    ps = s.glyph("更", 20617)
    p = ps[0]
    base = fit([p[:18] + [line(442, 104)] + p[22:], *ps[1:]], 35, -78, 468, 805)
    base[0] = (
        base[0][:18]
        + [
            curve((451, -4), (709, -72), (923, -70)),
            curve((935, -42), (936, -32), (969, -13)),
            line(969, 2),
            curve((699, 6), (451, 44), base[0][18][1][0]),
        ]
        + base[0][19:]
    )
    yield s.finish(
        "𪏬", "更の払いの上に黌", base, s.part("黌", 46931, 452, 53, 952, 842)
    )
    yield s.finish(
        "𪐕",
        "殸と黍と甘",
        s.part("殸", 22704, 47, 510, 955, 839),
        s.part("黍", 46935, 34, 109, 961, 518),
        s.part("甘", 26920, 42, -75, 948, 126),
    )


def dark(s, r=449):
    return s.part("䵴", 9431, 25, -74, r, 825, keep=range(8))


def dark_cap(s):
    a = s.glyph("黑", 46944)
    p = a[6]
    cap = [start(465, 450), line(529, 450)] + p[14:29] + [END]
    return fit([a[0], a[1], cap, a[7], a[8]], 43, 523, 417, 824)


def black(s):
    yield s.finish(
        "𪒁",
        "來の下に厂と黑",
        s.part("來", 10063, 63, 550, 941, 842),
        s.part("厂", 11750, 40, -76, 965, 514),
        s.part("黑", 46944, 191, -74, 965, 438),
    )
    yield s.finish(
        "𪒕",
        "異の下に黑",
        s.part("異", 27054, 40, 400, 956, 829),
        s.part("黑", 46944, 65, -77, 945, 385),
    )

    yield s.finish(
        "𪑣",
        "黑と尸、下は元と几",
        dark(s, 397),
        s.part("尸", 15778, 368, -82, 951, 825),
        s.part("元", 10845, 536, 253, 965, 437, keep=(1,)),
        s.part("几", 11093, 478, -76, 957, 256),
    )
    yield s.finish(
        "𪑵",
        "大の下に二つの口と黑",
        broad(s, 536),
        *pair(s, 214, 421, 795, 569, 49),
        s.part("黑", 46944, 62, -77, 960, 409),
    )
    yield s.finish(
        "𪒖",
        "黑と大、左右に丷、下に圭",
        dark(s, 433),
        s.part("大", 14054, 404, 355, 955, 834),
        drop(s, 443, 520, 549, 624),
        ink(s.stroke("㇒", 826, 515, 932, 627), 6, 2),
        s.part("圭", 13250, 441, -45, 966, 406),
    )
    yield s.finish(
        "𪒸",
        "左は黑の上部と二つの火、中は业と䒑と古、右に又",
        *dark_cap(s),
        *[ink(s.part("火", 24711, 39, y, 391, y + 270), 7, 6) for y in (-60, 231)],
        s.part("业", 9550, 412, 567, 726, 836),
        s.part("䒑", 7005, 411, 389, 715, 545),
        s.part("古", 11899, 428, -44, 714, 401),
        again(s, 691, -74, 968, 747),
    )


def turtle(s, t=454, x=84, r=965):
    return body(s, x, -63, r, t)


def top_pair(s):
    return [
        s.upright(246, 624, 843),
        s.upright(98, 740, 827, 52),
        s.upright(431, 740, 827, 53),
        s.cross(113, 493, 743, 0.41),
        s.upright(80, 638, 727, 52),
        solid(105, 660, 462, 688),
        s.upright(432, 637, 727, 53),
        ink(s.part("方", 20103, 54, 449, 497, 639), 9, 9),
        s.part("蹩", 39489, 519, 462, 966, 830, keep=(4, 5)),
    ]


def turtles(s):
    yield s.finish(
        "𪓑",
        "黽に左払い",
        turtle(s, 705),
        ink(s.stroke("㇒", 406, 656, 520, 839), 14, 4),
    )
    yield s.finish(
        "𪓓",
        "丩の下に黽",
        turtle(s, 611),
        s.post(212, 664, 807, 60, True),
        solid(243, 706, 486, 736),
        s.upright(448, 569, 837),
    )
    yield s.finish(
        "𪓕",
        "口と二つの又、左は上に払い、右は日",
        s.part("口", 11898, 135, 611, 901, 819),
        s.stroke("㇟", 475, -71, 965, 654),
        *[again(s, x, 371, x + 335, 582) for x in (91, 571)],
        s.post(130, 13, 290, 59, True),
        s.part("乊", 9612, 153, 282, 404, 358, keep=(2,)),
        s.cross(158, 425, 63, 0.46),
        s.cross(151, 392, 192, 0.48),
        s.part("日", 20195, 616, 41, 893, 348),
    )
    a = s.glyph("黽", 47041)
    p = a[0]
    ps = [
        [start(115, 338)]
        + p[1:28]
        + [
            line(882, 308),
            line(915, 324),
            line(842, 373),
            line(806, 338),
            line(610, 338),
        ]
        + p[33:49]
        + [line(382, 338), line(181, 338), line(115, 368), END],
        a[1],
        a[2],
        window(610, 164, 817, 230),
        window(179, 164, 382, 230),
        window(610, 257, 817, 311),
        window(179, 257, 382, 311),
    ]
    ps = fit([*closed(ps[0]), *ps[1:]], 118, -59, 956, 734)
    # Neither upper corner should touch the strokes below it.
    ps[0][27:32] = shift(ps[0][27:32], 0, 30)
    ps[0][38:43] = shift(ps[0][38:43], 0, 30)
    ps[2][0:2] = shift(ps[2][0:2], 0, 30)
    ps[3][0:1] = shift(ps[3][0:1], 0, 30)
    ps[3][3:4] = shift(ps[3][3:4], 0, 30)
    eye, tail = ink(again(s, 641, 324, 926, 460), 4, 6)
    tail[:3] = [start(591, 453), line(591, 425), line(689, 425)]
    tail[11] = line(884, 425)
    tail[12:15] = [line(910, 446), line(866, 491), line(836, 453)]
    eye[0] = start(821, 425)
    eye[1] = curve((806, 410), (797, 405), (784, 395))
    eye[2] = curve((761, 397), (739, 412), (725, 425))
    yield s.finish(
        "𪓝",
        "黽の中に一と左払いと又",
        ps,
        ink(s.stroke("㇒", 416, 685, 519, 840), 19, 5),
        [start(111, 453), line(119, 425), line(389, 425), line(389, 453), END],
        ink(s.stroke("㇒", 97, 269, 307, 424), 17, 10),
        eye,
        tail,
    )
    yield s.finish(
        "𪓞",
        "黽の右下を伸ばし、上に句",
        extend(s),
        ink(s.part("句", 11900, 493, 67, 958, 821, keep=(0,)), 10, 3),
        s.part("口", 11898, 604, 155, 835, 555),
    )
    yield s.finish(
        "𪓤",
        "圭と冖、下に二つの日と曲がり",
        s.part("圭", 13250, 51, 510, 950, 836),
        veil(s, 38, 318, 951, 479),
        wrap(s, 455, 420),
        s.part("日", 20195, 125, 27, 391, 335),
        s.part("日", 20195, 574, 48, 845, 335),
    )
    yield s.finish("𪓹", "麻に黽", *hemp(s, 415), turtle(s, 411, 184))
    yield s.finish(
        "𪓻",
        "魚の上部の下に田を重ね黽を置く",
        horn(s, 55, 558, 673, 839),
        *[
            path
            for y in (310, 516)
            for path in (
                s.post(152, y, y + 144, 55, True),
                s.bend(175, 806, y, y + 146, 55),
                solid(482, y + 38, 537, y + 127),
                solid(175, y + 28, 825, y + 51),
            )
        ],
        solid(191, 383, 830, 405),
        turtle(s, 286),
    )
    yield s.finish("𪓾", "左は草冠と方、右は攵、下に黽", *top_pair(s), turtle(s, 441))
    p, *eyes = s.glyph("䵴", 9431)[8:]
    p = (
        p[:8]
        + [line(603, 501), line(555, 549), curve((544, 526), (532, 506), (514, 492))]
        + p[10:]
    )
    eyes[3] = [
        start(603, 333),
        line(518, 333),
        line(518, 461),
        curve((542, 470), (561, 480), (575, 490)),
        line(603, 486),
        END,
    ]
    yield s.finish(
        "𪔁",
        "禾とヨを二つ、灬、右は黽",
        ink(s.part("秦", 29008, 36, 539, 437, 831, keep=(0,)), 11, 7),
        *[
            u
            for y in (133, 321)
            for u in (
                s.bend(75, 339, y + 5, y + 166, 55),
                s.cross(35, 448, y + 82, 0.5),
                solid(82, y + 27, 380, y + 53),
            )
        ],
        ink(s.part("灬", 24714, 37, -75, 444, 121), 11, 4),
        p,
        eyes,
    )


def extend(s):
    ps = turtle(s, 812, 72, 519)
    p = ps[0]
    return [p[:8] + shift(p[8:16], 426, 0) + p[16:], *ps[1:]]


def drum(s, b=410):
    return s.part("鼞", 47107, 43, b, 961, 836, keep=(4, 5, 6, 7, 8))


def mouse(s, r=457):
    return s.part("鼩", 47131, 27, -68, r, 835, keep=(0, 1, 2, 3, 4, 8, 9, 10))


def long_mouse(s):
    return s.part("鼫", 47136, keep=(0, 3, 4, 5))


def final(s):
    yield s.finish(
        "𪔸",
        "鼠の曲がりの上に刁",
        long_mouse(s),
        s.part("刁", 11139, 551, 71, 960, 782),
    )
    yield s.finish(
        "𪕈",
        "鼠の曲がりの上に日",
        long_mouse(s),
        s.part("日", 20195, 558, 106, 967, 770),
    )

    ps = s.glyph("鼎", 47076)
    d = [
        remap(p, lambda x, y: (x, y - 201 if y > 650 else y)) if i in (0, 3) else p
        for i, p in enumerate(ps)
    ]
    yield s.finish(
        "𪔃",
        "鼎の上を冂で囲う",
        d[0],
        d[3],
        fit([d[i] for i in (1, 2, 4, 5)], 285, 369, 724, 728),
        box(s, 111, 597, 945, 839),
    )
    yield s.finish(
        "𪔤",
        "鼓の下に口と月、左に折れ",
        drum(s, 471),
        s.part("口", 11898, 312, 308, 758, 439),
        s.part("罥", 31801, 189, -82, 870, 227, keep=(6, 7, 8)),
        s.post(122, 249, 384, 65, True),
        s.cross(144, 924, 260, 0.51),
    )
    yield s.finish("𪔬", "鼓と桒", drum(s), s.part("桒", 21157, 39, -74, 960, 431))
    yield s.finish(
        "𪕽",
        "鼠の右に厂と虍と又",
        s.part("鼶", 47168, keep=(1, 2, 3, 4, 5, 6)),
        again(s, 604, -72, 962, 276),
    )
    yield s.finish(
        "𪖃",
        "鼠の右に殻、左下は上向き",
        mouse(s, 434),
        s.part("殻", 22711, 438, -80, 971, 841, keep=(1, 2, 3, 4)),
        ink(s.stroke("㇓", 437, 6, 546, 306), 9, 4),
        ink(s.stroke("㇙", 552, 18, 723, 311), 5, 1),
    )


def draw(original):
    s = Drawing(original)
    yield from yellow(s)
    yield from black(s)
    yield from turtles(s)
    yield from final(s)

"""Split and historic grass radicals."""

from .alternates import END, curve, line, remap, start
from .chambers import paired
from .crossed_hands import again
from .fragments import fit, solid
from .lips import drop
from .mesh import mortar
from .mouths import mouth
from .outstretched import broad
from .pits import pit
from .platters import surround
from .singles import Drawing, ink
from .sprouts import shelter
from .streams import river
from .strides import veil


def draw(original):
    s = Drawing(original)
    yield from pairs(s)
    yield from separate(s)
    yield from arms(s)
    yield from growing(s)
    yield from grounded(s)
    yield from united(s)
    yield from hooks(s)
    yield from coverings(s)
    yield from clusters(s)


def leaf(s, b=624):
    return paired(s, 52, 951, b, 838)


def leaves(s, b=507):
    return s.part("艸", 33467, 56, b, 940, 835)


def three(s, b=319):
    return s.part("芔", 33520, 60, b, 941, 841)


def inner(s, x=61, b=517, r=937, t=838):
    a = x + (r - x) * 29 // 100
    c = x + (r - x) * 63 // 100
    return [
        s.upright(a, b, t),
        s.upright(c, b, t - 5),
        solid(x, (b + t) // 2, a + 29, (b + t) // 2 + 28),
        s.cross(c + 35, r, (b + t) // 2, 0.56),
    ]


def pairs(s):
    yield s.finish(
        "𦬝",
        "草冠の下に十、両側の折れは左右で向きを変える",
        *leaf(s, 596),
        s.cross(66, 918, 469, 0.56),
        s.upright(463, -78, 650),
        s.post(291, 229, 484),
        s.post(621, 221, 481),
        solid(153, 258, 342, 284),
        s.post(116, -32, 276, 64, True),
        s.bend(643, 840, -35, 284, 63),
    )
    p = s.glyph("㸦", 5254)[0]
    yield s.finish(
        "𦬤",
        "草冠と㸦、下で縦に斜画を通す",
        *leaf(s),
        fit(
            [
                p[:15]
                + [line(264, 692), line(187, 353), line(245, 349), line(262, 427)]
                + p[20:21]
                + p[25:32]
                + p[37:]
            ],
            56,
            -77,
            938,
            607,
        ),
        drop(s, 285, 42, 853, 264),
    )
    yield s.finish(
        "𦬥",
        "草冠の下に左右の折れ、左は払い右は縦",
        *leaf(s),
        s.upright(122, 156, 542),
        s.stroke("㇀", 54, 97, 375, 240),
        s.part("丿", 9597, 65, -74, 463, 602),
        s.upright(547, 153, 526),
        s.upright(782, -78, 599),
        s.cross(568, 953, 219, 0.55),
    )


def separate(s):
    yield s.finish(
        "𦬿",
        "草冠に卜、冂の内に一",
        *leaf(s),
        s.upright(456, 401, 653),
        s.cross(484, 905, 500, 0.56),
        s.part("冂", 10946, 126, -77, 871, 449),
        s.cross(255, 731, 202, 0.54),
    )
    yield s.finish(
        "𦭂",
        "草冠と冖、左右に開く斜画に横を通す",
        *leaf(s),
        veil(s, 46, 404, 954, 592),
        s.stroke("㇓", 61, -71, 428, 500),
        s.stroke("㇂", 568, -66, 945, 500),
        s.cross(92, 893, 320, 0.59),
    )
    yield s.finish(
        "𦭄",
        "草冠の下に十、冂の中から左に払う",
        *leaf(s),
        s.cross(61, 961, 511, 0.62),
        s.part("冂", 10946, 181, 167, 833, 423),
        s.part("亅", 9693, 268, -76, 559, 648),
        ink(s.stroke("㇒", 53, 1, 509, 317), 6, 4),
    )
    yield s.finish(
        "𦭇",
        "上の横画をつなぎ、縦画を二本通す。下に一縦、右は八に又",
        s.upright(106, 548, 828, 58),
        s.upright(282, 548, 828, 58),
        s.cross(28, 458, 672, 0.46),
        s.upright(209, -69, 517),
        ink(s.stroke("㇒", 357, 360, 619, 711), 9, 4),
        ink(s.stroke("㇏", 670, 362, 964, 773), 6, 2),
        s.cross(514, 756, 760, 0.57),
        again(s, 361, -73, 935, 363),
    )


def arms(s):
    yield s.finish(
        "𦭊",
        "草冠に升、右下に点",
        *leaf(s),
        s.part("升", 11667, 46, -73, 941, 617),
        drop(s, 767, 90, 890, 250),
    )
    yield s.finish(
        "𦭝",
        "上の横は外に分け下に罒",
        *inner(s),
        s.part("罒", 31772, 114, -76, 884, 455),
    )
    yield s.finish(
        "𦭢",
        "草冠に横、縦の左右に逆向きの上が開く形",
        *leaf(s),
        s.cross(76, 916, 524, 0.56),
        s.post(459, 9, 543),
        s.upright(160, 225, 442),
        solid(191, 267, 494, 295),
        s.upright(805, -76, 441),
        solid(45, -8, 842, 20),
    )
    yield s.finish(
        "𦭺",
        "草冠の下に一対の縦と横、その下に左右の撇と十",
        *leaf(s, 643),
        *[
            v
            for a, b, c, d in ((191, 271, 877, 617), (65, -66, 484, 258))
            for v in branch(s, a, b, c, d)
        ],
        s.upright(565, 54, 255, 56),
        s.upright(736, -75, 307, 57),
        s.cross(586, 948, 98, 0.44),
    )


def branch(s, x, b, r, t):
    return [
        s.upright(x, b + (t - b) * 42 // 100, t - 50, 59),
        s.cross(x + 17, r, (b + t) // 2, 0.49),
        s.part("丿", 9597, x - 14, b, (x + r) // 2 + 42, t),
    ]


def growing(s):
    yield s.finish(
        "𦮃",
        "草冠の下に北、中央に縦一本",
        *leaf(s),
        s.part("北", 11571, 51, 1, 957, 562),
        s.upright(464, -78, 645),
    )
    a, p = s.glyph("四", 13121)
    a = remap(a, lambda x, y: (x, round(682 - (682 - y) * 0.62) if y > 80 else y))
    yield s.finish(
        "𦮄",
        "草冠に四、囲いの中に横を足す",
        *leaf(s),
        fit([a, p], 125, -71, 889, 588),
        s.cross(238, 747, 122, 0.51),
    )
    yield s.finish(
        "𦮅",
        "艸に一と中央の縦、凵と冂",
        leaves(s),
        s.cross(51, 954, 469, 0.57),
        s.post(468, -77, 484),
        pit(s, 186, 828, 407, 218),
        s.part("冂", 10946, 149, -57, 880, 178),
    )
    yield s.finish(
        "𦮈",
        "草冠の下は厂に一と幺",
        *leaf(s),
        s.part("㕄", 2789, 43, -74, 937, 610, keep=(1,)),
        s.cross(211, 874, 444, 0.54),
        s.part("幺", 16889, 209, -69, 917, 431),
    )


def grounded(s):
    yield s.finish(
        "𦮉",
        "草冠に丣、左右の外の横と上の横をつなぐ",
        *leaf(s),
        s.cross(73, 948, 550, 0.57),
        s.upright(582, -78, 578),
        s.part("丿", 9597, 123, -65, 456, 583),
        mouth(s, 133, 180, 892, 439),
    )
    yield s.finish(
        "𦮊",
        "草冠に右の折れ、下に丑",
        *leaf(s, 644),
        s.bend(114, 781, 388, 580),
        solid(140, 423, 811, 451),
        clipped(s),
    )
    yield s.finish(
        "𦮍",
        "草冠に勹、内に十と凵",
        *leaf(s),
        s.part("勹", 11526, 39, -77, 928, 606),
        s.upright(399, 16, 414),
        s.cross(131, 712, 232, 0.54),
        pit(s, 207, 688, 173, -10),
    )
    yield s.finish(
        "𦮏",
        "草冠の下に冂、内に二段の冂、内の二つははねない",
        *leaf(s),
        s.part("冂", 10946, 130, -79, 896, 610),
        surround(s, -4, 489, 269, 741),
        surround(s, -12, 352, 391, 612),
    )


def clipped(s):
    a, p, b = s.glyph("丑", 9536)
    return fit([a, p[:16] + p[20:], b], 74, -37, 940, 368)


def bent(s):
    q = s.stroke("㇟")
    # Join two copies of the rounded corner, then turn the four loops.
    a, b, _ = q[3][1]
    d, e, _ = q[13][1]

    def reflect(point):
        x, y = point
        return 764 - x, y

    p = [
        start(240, 334),
        *q[2:4],
        curve(reflect(b), reflect(a), (524, 133)),
        line(524, 334),
        line(480, 334),
        line(480, 146),
        curve(
            reflect((e[0] - 22, e[1] - 23)), reflect((d[0] - 7, d[1] - 23)), (382, 83)
        ),
        curve((d[0] - 7, d[1] - 23), (e[0] - 22, e[1] - 23), (284, 146)),
        line(284, 334),
        END,
    ]
    return remap(
        p, lambda x, y: (round((x - 382) * 0.70), round((y - 43) * 1.09 + 108))
    )


def knots(s):
    p = bent(s)
    for dx, dy in ((0.79, 0.60), (-0.79, 0.60), (0.79, -0.60), (-0.79, -0.60)):

        def turn(x, y, a=dx, b=dy):
            return round(500 + a * y + b * x), round(273 + b * y - a * x)

        yield remap(p, turn)
        if dx > 0:
            yield remap(solid(-15, -472, 15, 472), turn)


def united(s):
    yield s.finish("𦮙", "草冠に四方へ開く曲線と二本の斜め線", *leaf(s, 660), *knots(s))
    yield s.finish(
        "𦯂",
        "草冠の下に二縦と一横、左上と下に四点",
        *leaf(s),
        s.cross(55, 943, 353, 0.53),
        s.part("丿", 9597, 82, -73, 381, 603),
        s.upright(660, -77, 609),
        drop(s, 75, 412, 213, 578),
        ink(drop(s, 366, 14, 473, 243), 8, 3),
        ink(s.stroke("㇓", 512, 18, 587, 225), 17, 6),
        ink(drop(s, 789, 14, 911, 228), 8, 3),
    )
    a, b = s.glyph("夬", 14062)
    yield s.finish(
        "𦯊",
        "草冠に決、右払いは交点より下から",
        *leaf(s),
        fit(river(s), 45, -71, 326, 611),
        fit([a, b[:12] + b[17:]], 301, -68, 957, 622),
        ink(s.stroke("㇏", 425, -50, 931, 187), 7, 6),
    )
    yield s.finish(
        "𦯞",
        "草冠の下に左払いと横、用の左をまっすぐに",
        *leaf(s),
        s.cross(68, 941, 487, 0.55),
        ink(s.stroke("㇒", 43, 161, 455, 690), 5, 4),
        *use(s),
    )


def use(s):
    a, b, p, c, d = s.glyph("用", 26943)
    return fit(
        [
            a,
            b,
            p[:1]
            + [line(168, -76), line(178, -76), line(222, -49), line(222, 263)]
            + p[5:],
            c,
            d,
        ],
        264,
        -78,
        858,
        407,
    )


def hooks(s):
    yield s.finish(
        "𦯤",
        "艸に大、下は縦と横三本",
        leaves(s, 559),
        broad(s, 191, t=570),
        s.post(426, -73, 297),
        *[
            s.cross(312 if y > 250 else 451, r, y, 0.45)
            for r, y in ((713, 277), (819, 142), (886, 41))
        ],
    )
    yield s.finish(
        "𦯫",
        "草冠に氵と一、下に幺",
        *leaf(s),
        fit(river(s), 40, -77, 335, 595),
        s.cross(327, 945, 486, 0.53),
        s.part("幺", 16889, 296, -48, 901, 481),
    )
    yield s.finish(
        "𦱉",
        "草冠と臼の両側、中央に乚",
        *leaf(s),
        *mortar(s, 114, 889, 112, 595),
        s.part("乚", 9634, 467, -68, 956, 603),
    )
    yield s.finish(
        "𦱡", "芔の下に叩", three(s, 334), s.part("叩", 11904, 143, -79, 885, 298)
    )


def coverings(s):
    yield s.finish(
        "𦱢",
        "芔の下に口と㔾",
        three(s),
        mouth(s, 143, -54, 446, 306),
        s.part("㔾", 2783, 532, -53, 937, 298),
    )
    yield s.finish(
        "𦱪",
        "草冠の下に丑を二段",
        *leaf(s),
        *[s.part("丑", 9536, 54, y, 949, y + 307) for y in (-31, 293)],
    )
    yield s.finish(
        "𦱴",
        "艸に一と二つの短い縦、卅の下を貫く",
        leaves(s, 569),
        s.cross(88, 924, 517, 0.52),
        pit(s, 183, 852, 439, 288),
        s.upright(453, 269, 485),
        s.part("卅", 11665, 59, -78, 953, 247),
    )
    yield s.finish(
        "𦱶",
        "芔と冉",
        three(s, 353),
        s.part("冉", 10954, 46, -75, 959, 414),
        s.cross(42, 187, 195, 0.27),
        s.cross(799, 947, 195, 0.45),
    )


def clusters(s):
    yield s.finish(
        "𦱸",
        "草冠と臼の両側、間に縦",
        *leaf(s),
        *mortar(s, 124, 884, -24, 587),
        s.upright(467, -79, 625),
    )
    yield s.finish(
        "𦱹",
        "上下に艸、その間で左右の払いが交差",
        ink(leaves(s, 502), 1, 6),
        ink(s.part("㐅", 2451, 338, 296, 649, 511), 13, 11),
        ink(s.part("艸", 33467, 58, -77, 948, 260), 1, 6),
    )
    yield s.finish(
        "𦱺",
        "芔の下に人と亡",
        three(s, 373),
        shelter(s, 140, 419),
        s.part("亡", 9732, 172, -65, 856, 231),
    )

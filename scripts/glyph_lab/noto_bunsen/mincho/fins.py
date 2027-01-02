"""Ghosts and fish compounds."""

from .alternates import END, curve, line, remap, shift, start
from .bent_mouths import component
from .boars import curved_hook
from .crossed_hands import mu
from .doors import hill
from .fragments import fit, solid
from .ghosts import ghost
from .horses import tree
from .jade import bar
from .lips import drop
from .outstretched import broad
from .partners import people
from .pits import pit
from .platters import surround
from .quills import prongs
from .shells import parted
from .singles import Drawing, ink
from .soils import cap
from .wagons import split
from .walking import high, tight


def double_thread(s):
    p, *c = s.glyph("幾", 16897)
    q, *others = fit([p[:19] + p[26:], *c], 39, 215, 967, 834)
    # Shorten the leftward terminal and move the crossing clear of 田.
    return [
        [
            start(818, 457),
            curve((787, 401), (769, 367), (743, 339)),
            curve((651, 381), (590, 424), (554, 478)),
        ]
        + q[3:20]
        + [
            curve((556, 378), (633, 330), (726, 289)),
            curve((692, 255), (646, 221), (584, 184)),
            line(591, 171),
            curve((659, 197), (721, 230), (762, 268)),
            curve((784, 248), (807, 235), (839, 225)),
        ]
        + shift(q[25:31], 0, -17)
        + [
            curve((800, 281), (793, 290), (789, 299)),
            curve((824, 332), (859, 374), (881, 420)),
        ]
        + shift(q[33:34], 82, -14)
        + [line(818, 457), END],
        *others,
    ]


def raised_spirit(s):
    ps = list(s.glyph("嵬", 16402))
    p = ps[5]
    # Fit the rectangular part of the ghost to the left of 戈.
    for i in (1, 2, 3, 4):
        ps[i] = remap(ps[i], lambda x, y: (round(x * 0.81) - 68, y))
    ps[5] = (
        remap(p[:9], lambda x, y: (round(x * 0.81) - 68, y))
        + [
            curve((225, 80), (140, 4), (45, -65)),
            line(51, -80),
            curve((197, -29), (252, 101), (264, 249)),
        ]
        + remap(p[12:13], lambda x, y: (round(x * 0.81) - 68, y))
        + shift(p[13:15], -165, 0)
        + p[15:23]
        + shift(p[23:25], -177, 0)
        + remap(p[25:], lambda x, y: (round(x * 0.81) - 68, y))
    )
    ps[6] = shift(ps[6], -67, 0)
    return fit(ps[1:], 41, -79, 966, 449)


def hooded(s):
    p, h = s.glyph("虎", 35723)[2:]
    k = fit([p], 498, 89, 960, 837)[0]
    a = fit([p], 498, 236, 960, 837)[0]
    return [k[:5] + a[5:], fit([h], 572, 410, 920, 629)]


def spirits(s):
    yield s.finish(
        "𩳩",
        "鬼、禾の左を延ばして右に勿の外を置く",
        ghost(s),
        cap(s, 470, 702, 823),
        s.upright(571, 93, 762),
        s.cross(444, 723, 552, 0.48),
        ink(s.stroke("㇓", 456, 232, 589, 574), 7, 4),
        drop(s, 619, 334, 714, 457),
        ink(s.stroke("㇓", 684, 448, 813, 839), 8, 4),
        curved_hook(s, 754, 99, 931, 731),
        s.stroke("㇓", 685, 138, 853, 677),
    )
    yield s.finish(
        "𩳭",
        "鬼の中、覀の下を一部開き厶を置く",
        ghost(s),
        s.cross(448, 965, 764, 0.68),
        *surround(s, 373, 667, 516, 929),
        s.upright(622, 409, 781, 54),
        s.upright(746, 409, 781, 53),
        solid(660, 443, 770, 471),
        mu(s, 499, 105, 936, 392),
    )
    yield s.finish(
        "𩳯",
        "鬼に旡と毛",
        ghost(s),
        s.part("旡", 20184, 460, 403, 972, 802),
        s.part("毛", 22784, 464, 99, 951, 401),
    )
    yield s.finish(
        "𩳰",
        "鬼の中に虍と人",
        ghost(s),
        *hooded(s),
        s.part("人", 9779, 548, 92, 957, 394),
    )
    yield s.finish(
        "𩳱",
        "鬼の右は開いた臼と縦",
        ghost(s),
        *split(s, 494, 211, 948, 798),
        s.upright(687, 89, 838),
    )
    yield s.finish(
        "𩳺",
        "日と叵の右に鬼",
        *high(s, 78, 425, 443, 818),
        s.part("叵", 11920, 72, -31, 476, 382),
        s.part("鬼", 45410, 423, -71, 961, 834),
    )
    yield s.finish(
        "𩴆", "二つの幺に戈を通し鬼の脚を上げる", double_thread(s), *raised_spirit(s)
    )
    yield s.finish("𩴇", "鬼の中の殺", ghost(s), s.part("殺", 22708, 457, 96, 969, 821))
    yield s.finish(
        "𩴋",
        "鬼、左右に彐を向かい合わせる",
        ghost(s),
        s.upright(508, 479, 839),
        *[s.cross(539, 816, y, 0.51) for y in (485, 608, 733)],
        s.post(856, 388, 830, 55, True),
        s.cross(533, 898, 401, 0.58),
        s.stroke("㇓", 475, 91, 582, 448),
        *prongs(s, 591, 88, 919, 336),
    )
    yield s.finish(
        "𩴡",
        "鬼、上を払いにした戸の下に隹",
        ghost(s),
        s.part("𠂆", 59411, 483, 109, 921, 837),
        s.bend(569, 851, 566, 690),
        solid(581, 588, 899, 618),
        s.part("隹", 43176, 586, 84, 965, 553),
    )
    yield s.finish(
        "𩴭",
        "鬼、草冠を下に払い凶と禸を重ねる",
        ghost(s),
        s.part("䶹", 61744, 463, 639, 965, 836),
        s.part("凶", 11119, 499, 430, 943, 646),
        s.part("禸", 28931, 518, 76, 951, 451),
    )
    yield s.finish(
        "𩴸",
        "鬼の中に払い一本の賓",
        ghost(s),
        s.part("賓", 58892, 496, 86, 970, 836, variant=0),
    )
    for ch, c, cid in (
        ("𩴘", "處", 35739),
        ("𩴝", "登", 27569),
        ("𩵄", "雚", 43244),
        ("𩵅", "瞿", 28075),
        ("𩵈", "矍", 28099),
    ):
        yield s.finish(ch, f"鬼の中に{c}", ghost(s), s.part(c, cid, 484, 91, 965, 841))


def fish(s, r=432):
    return s.part("鯛", 45673, 35, -78, r, 837, keep=tuple(range(10)))


def shoal(s, t=447, x=52, r=962):
    return s.part("鱉", 45880, x, -76, r, t, keep=(1, 2, 6, 7, 8, 9, 10, 11))


def flat(s):
    return [
        s.cross(458, 958, 744, 0.68),
        ink(s.part("幺", 16889, 491, 344, 744, 768, keep=(1,)), 6, 4),
        ink(s.part("幺", 16889, 436, -73, 960, 617, keep=(0,)), 6, 4),
    ]


def fishes(s):
    yield s.finish("𩵷", "魚偏と縦を除いた玄", fish(s), *flat(s))
    yield s.finish(
        "𩶚",
        "魚、上部を凵にした木",
        fish(s),
        pit(s, 460, 941, 779, 456),
        s.upright(666, -74, 841),
        ink(s.stroke("㇓", 411, 83, 707, 518), 9, 5),
        ink(s.stroke("㇏", 702, 89, 976, 523), 9, 5),
    )
    yield s.finish(
        "𩶭",
        "魚偏、右の口の下は中央だけに縦画を通す",
        fish(s),
        component(s, 402, False),
    )
    yield s.finish(
        "𩸟",
        "魚と縦画の左右の人に儿",
        fish(s),
        s.upright(677, 401, 836),
        people(s, 409, 435, 630, 774),
        people(s, 769, 456, 968, 778),
        s.cross(458, 958, 387, 0.64),
        *parted(s, 411, -68, 967, 415),
    )
    yield s.finish(
        "𩸠",
        "魚に匚の中を口にし下に月",
        fish(s),
        s.stroke("㇄", 458, 438, 955, 801),
        *tight(s, 615, 535, 913, 838),
        s.part("月", 20657, 413, -79, 896, 413),
    )
    yield s.finish(
        "𩸼",
        "魚と北、上に千を置き下を曲げる",
        fish(s, 391),
        cap(s, 424, 900, 831),
        s.cross(399, 960, 635, 0.58),
        s.stroke("㇟", 605, -64, 963, 771),
        s.part("北", 11571, 410, 103, 569, 585, keep=(0,)),
        s.part("北", 11571, 747, 272, 947, 596, keep=(1,)),
    )
    yield s.finish(
        "𩺄",
        "月と刑の下に魚",
        s.part("月", 20657, 51, 421, 345, 835),
        s.part("刑", 11163, 362, 451, 928, 841),
        shoal(s, 466),
    )
    yield s.finish(
        "𩺚",
        "魚、夾の左右を点にし下に示",
        fish(s),
        broad(s, 411, 388, 972, 836),
        drop(s, 421, 519, 493, 634),
        ink(s.stroke("㇒", 832, 536, 958, 644), 5, 5),
        s.part("示", 28686, 428, -77, 966, 453),
    )
    yield s.finish(
        "𩺸",
        "未と攵の下の厂に魚",
        s.part("漦", 24122, 45, -78, 956, 835, keep=(2, 3, 4, 5)),
        shoal(s, 392, 210, 961),
    )
    yield s.finish(
        "𩺽",
        "魚、亠と二つの口の下に夊",
        fish(s, 389),
        bar(s, 438, 705, 954, 839),
        *tight(s, 530, 485, 878, 698),
        *tight(s, 471, 283, 946, 488),
        ink(s.part("夂", 13988, 401, -79, 972, 341), 5, 4),
    )
    yield s.finish(
        "𩻢",
        "縦画の左右に四つの人、下を厂と魚",
        *tree(s, 89, 468, 911, 837),
        s.part("厂", 11750, 31, -75, 959, 450),
        shoal(s, 367, 220, 969),
    )
    yield s.finish(
        "𩼊",
        "羸の中を魚とする",
        s.part("羸", 31949, keep=(2, 3, 4, 5, 6, 7, 8, 9)),
        s.part("魚", 45488, 323, -77, 586, 392),
    )
    # The lower edge of each 左 supplies the upper bar of the next part.
    (top,) = ink(s.part("左", 16668, 290, 569, 957, 836), 1, 5)
    (lower,) = ink(s.part("左", 16668, 281, 382, 957, 635), 1, 5)
    lower = [lower[0], *lower[5:25], *lower[30:]]
    yield s.finish(
        "𩼏",
        "阜偏、左を二つ重ね、上の工の底と次の左の一を共有。下に魚",
        hill(s, 305),
        top,
        lower,
        shoal(s, 396, 283, 961),
    )


def draw(original):
    s = Drawing(original)
    yield from spirits(s)
    yield from fishes(s)

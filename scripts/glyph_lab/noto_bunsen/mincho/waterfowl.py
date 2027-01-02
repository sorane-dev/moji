"""Fish, birds and enclosed forms."""

from .alternates import END, remap, shift, start
from .boars import parade
from .brine import salt_boxes
from .canes import cane
from .chambers import paired
from .crossed_hands import again
from .crosses import upper
from .doors import stack
from .fins import fish, flat, shoal
from .forests import work
from .fragments import fit, solid
from .horses import tree
from .lips import drop
from .mansions import tiger
from .partners import net
from .rails import hood
from .singles import Drawing, collect, ink
from .torches import coal
from .towns import slope
from .wagons import split
from .walking import tight


def dawn(s, x, t):
    b = t * 53 // 100
    return [
        fit(collect(tiger(s, 145, 952, 831, 392)), x, -68, 971, t),
        s.part("旦", 20196, x + 63, -51, 971, b),
    ]


def netted(s, t):
    return [
        ink(s.part("大", 14054, 46, t - 226, 455, t), 6, 5),
        drop(s, 103, t - 344, 228, t - 243),
        ink(s.stroke("㇒", 292, t - 344, 395, t - 247), 6, 4),
        s.cross(59, 442, t - 386, 0.51),
        s.cross(66, 467, 97, 0.53),
        s.upright(225, -76, t - 360),
        fit([hood(s, 75, -42)], 465, -78, 966, t),
        s.part("魚", 45488, 497, 39, 847, t - 153),
    ]


def folded_stem(s):
    a, p, c = s.glyph("弟", 17219)
    return fit([a, [start(123, 661)] + p[8:46] + [END], c], 426, -77, 954, 365)


def offset_lamb(s):
    a, b = s.part("差", 16679, 35, 389, 487, 836)
    return [shift(a, -8, 16), b]


def river_fish(s):
    yield s.finish(
        "𩼐",
        "阜に三つの囲い、その右に左と魚",
        stack(s, 50, -71, 341, 834),
        s.part("左", 16668, 335, 413, 977, 837),
        shoal(s, 489, 331, 970),
    )
    yield s.finish(
        "𩼜",
        "魚に朿と貝",
        fish(s),
        s.part("朿", 20750, 432, 374, 957, 839),
        s.part("貝", 38774, 434, -77, 972, 417),
    )
    yield s.finish(
        "𩼡",
        "草冠と方の右に攵、下は魚",
        s.upright(246, 624, 843),
        s.post(98, 738, 793, 52, True),
        s.post(431, 740, 799, 53, True),
        s.cross(113, 493, 743, 0.41),
        s.post(80, 631, 706, 50),
        s.cross(103, 495, 663, 0.36),
        s.post(432, 626, 703, 53),
        s.part("方", 20103, 48, 448, 534, 642),
        s.part("攵", 19897, 504, 471, 962, 832),
        shoal(s, 429),
    )
    yield s.finish(
        "𩼥", "草冠の下に㚔と勹の中の魚", *paired(s, 50, 955, 627, 843), *netted(s, 644)
    )
    yield s.finish(
        "𩼮",
        "共と魚の右に又と有",
        s.part("共", 10923, 39, 450, 493, 829),
        s.part("魚", 45488, 36, -82, 492, 563),
        again(s, 511, 522, 954, 797),
        s.part("有", 20658, 435, -74, 968, 582),
    )
    yield s.finish(
        "𩼻",
        "草冠、魚と虍の下の旦",
        *paired(s, 53, 963, 647, 839),
        s.part("魚", 45488, 28, -71, 455, 654),
        *dawn(s, 448, 697),
    )
    yield s.finish(
        "𩼿",
        "魚と縦に貫かれた四人、下に月",
        fish(s, 423),
        *tree(s, 426, 411, 957, 842),
        s.part("月", 20657, 458, -78, 912, 378),
    )
    yield s.finish("𩽘", "竹冠の下に㚔と勹の中の魚", cane(s, 630), *netted(s, 593))
    yield s.finish(
        "𩽞",
        "魚、罒の下に中央の縦と四人、下に弟の下部",
        fish(s, 378),
        *net(s, 453, 637, 936, 833),
        s.upright(654, 379, 656),
        *parade(s, 414, 367, 957, 631, 50),
        drop(s, 499, 281, 617, 415),
        ink(s.stroke("㇒", 755, 286, 872, 412), 6, 4),
        folded_stem(s),
    )
    yield s.finish(
        "𩽟",
        "巾二つと魚、右に虍と旦",
        *[s.part("巾", 16701, x, 478, x + 209, 831) for x in (34, 252)],
        s.part("魚", 45488, 39, -74, 447, 468),
        *dawn(s, 452, 837),
    )
    yield s.finish(
        "𩽫",
        "差と魚を重ねて昔の左に",
        *offset_lamb(s),
        s.part("魚", 45488, 31, -78, 495, 391),
        s.part("昔", 20267, 481, -73, 954, 827),
    )
    yield s.finish(
        "𩽯",
        "魚偏と臼に囟、一と火",
        fish(s, 374),
        *split(s, 409, 365, 966, 826),
        s.part("囟", 13127, 543, 392, 839, 833),
        s.cross(397, 969, 304, 0.6),
        coal(s, 395, -79, 974, 286),
    )
    yield s.finish(
        "𩽱",
        "魚、亶の下に虫",
        fish(s, 391),
        s.part("亶", 9772, 423, 215, 957, 844),
        s.part("虫", 35789, 413, -78, 957, 209),
    )
    yield s.finish(
        "𩽶",
        "魚偏の右に鹵。下の凵の内は日と口。底から縦画を出す",
        fish(s, 379),
        *salt_boxes(s, 420, 950, 420, 838),
    )


def fowl(s, x=441):
    return s.part("鵺", 46300, x, -77, 974, 837, keep=(0, 1, 2, 3, 8, 9, 10))


def tail(s, t=436, x=63, r=949):
    return s.part("鷖", 46470, x, -77, r, t, keep=(0, 1, 2, 7, 8, 9))


def wings(s):
    yield s.finish(
        "𩾤",
        "乙の上に卜、右に鳥",
        *upper(s, 192, 466, 441, 843),
        s.part("乙", 9633, 35, -34, 411, 489),
        fowl(s, 423),
    )
    yield s.finish(
        "𩿒", "横と幺の右に鳥", fit(collect(flat(s)), 47, -36, 443, 782), fowl(s, 447)
    )
    yield s.finish(
        "𩿭",
        "山と横に曲がり、右に鳥",
        s.part("山", 15875, 68, 473, 406, 817),
        s.cross(40, 445, 312, 0.58),
        remap(s.upright(190, 115, 459, 58), lambda x, y: (x + (y - 435) // 4, y)),
        s.stroke("㇆", 109, -64, 402, 209),
        fowl(s, 425),
    )
    yield s.finish(
        "𪃇",
        "士と口、その左に縦を立て下を大にし鳥を置く",
        ink(s.part("士", 13958, 31, 582, 498, 837), 2, 3),
        *tight(s, 209, 364, 468, 574),
        s.post(81, 240, 477),
        s.bend(107, 268, 116, 324),
        s.cross(36, 492, 116, 0.55),
        ink(s.stroke("㇒", 42, -79, 328, 161), 6, 4),
        drop(s, 282, -48, 459, 101),
        fowl(s, 492),
    )
    yield s.finish(
        "𪄐",
        "十と龷の下に木、右に鳥",
        s.upright(212, 548, 834),
        s.cross(34, 481, 707, 0.57),
        s.part("龷", 47436, 50, 376, 465, 611),
        woodpiece(s),
        fowl(s, 467),
    )
    yield s.finish(
        "𪄵", "旧形の既と鳥", s.part("旣", 20190, 62, 460, 976, 842), tail(s, 447)
    )
    yield s.finish(
        "𪅈",
        "中央の縦と四人、下を提にして右に鳥",
        *tree(s, 29, 126, 463, 831),
        solid(209, 30, 272, 180),
        slope(s, 43, -27, 475, 125),
        fowl(s, 453),
    )
    yield s.finish(
        "𪅵",
        "虫と次を鳥に重ねる",
        s.part("虫", 35789, 43, 439, 456, 843),
        s.part("次", 22447, 460, 428, 967, 841),
        tail(s, 476),
    )
    yield s.finish(
        "𪅼",
        "厂の中に二つの禾、下に鳥",
        s.part("厂", 11750, 35, -70, 958, 837),
        *[s.part("禾", 28945, x, 451, x + 348, 730) for x in (224, 595)],
        tail(s, 464, 224, 963),
    )
    yield s.finish(
        "𪆇",
        "二つの工を折れの中に置き、下に口、右に鳥",
        s.bend(56, 352, 532, 773),
        *work(s, 114, 591, 315, 714),
        s.post(77, 191, 569),
        solid(93, 551, 387, 578),
        *work(s, 164, 281, 401, 441),
        s.stroke("㇆", 99, -74, 479, 293),
        *tight(s, 77, -27, 342, 190),
        fowl(s, 469),
    )
    yield s.finish(
        "𪆍",
        "勹に四人と二縦、右に鳥",
        fit([hood(s, 58, 0)], 31, -73, 494, 832),
        *parade(s, 65, 203, 375, 596, 13),
        *[s.upright(x, 43, 210, 55) for x in (109, 270)],
        fowl(s, 488),
    )


def woodpiece(s):
    return s.part("木", 20718, 37, -71, 463, 424)


def draw(original):
    s = Drawing(original)
    yield from river_fish(s)
    yield from wings(s)

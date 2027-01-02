"""Deer, wheat and hemp."""

from .alternates import curve, line, shift, start
from .boars import curved_hook, parade
from .compact import cell
from .crossed_hands import again
from .forests import work
from .fragments import fit, solid
from .ghosts import ghost
from .granaries import rice
from .horses import tree
from .lips import drop
from .partners import net
from .relics import weapon
from .salt import deer
from .singles import Drawing, ink
from .soils import cap
from .towns import slope
from .wagons import split


def antlers(s, b=357):
    ps = deer(s)
    top = fit(ps, 37, b - (222 + 75) * (846 - b) // 607, 959, 836)
    p = top[0]
    p = (
        p[:2]
        + [
            curve((122, 343), (97, 117), (36, -60)),
            line(50, -76),
            curve((173, 97), (185, 257), (185, p[5][1][0][1] - 20)),
        ]
        + p[5:]
    )
    return [p, *top[1:]]


def frame(s):
    yield s.finish(
        "𪋃",
        "鹿の下に冫と兄",
        deer(s),
        drop(s, 244, 128, 412, 218),
        slope(s, 165, -71, 450, 79),
        s.part("兄", 10846, 401, -66, 957, 220),
    )
    yield s.finish("𪋎", "鹿の下に幽", deer(s), s.part("幽", 16895, 192, -76, 927, 238))
    yield s.finish(
        "𪋕",
        "鹿の下、臼に又",
        deer(s),
        *split(s, 207, -41, 910, 243),
        again(s, 324, -70, 813, 206),
    )
    yield s.finish(
        "𪋘",
        "二つの丙の下に鹿",
        *[ink(s.part("丙", 9549, x, 533, x + 424, 830), 7, 5) for x in (47, 508)],
        s.part("鹿", 46714, 48, -67, 959, 514),
    )
    yield s.finish(
        "𪋙",
        "鹿の下、厂の中に巾を二つ",
        deer(s),
        *[
            u
            for x in (179, 570)
            for u in (
                s.part("厂", 11750, x, -77, x + 382, 219),
                s.part("巾", 16701, x + 99, -69, x + 355, 162),
            )
        ],
    )
    yield s.finish(
        "𪋣",
        "鹿に而を重ねる",
        *antlers(s, 331),
        *[s.part("而", 32140, 181, y, 959, y + 184) for y in (-77, 121)],
    )
    _, bar = s.glyph("虍", 35721)
    h = fit([bar], 177, 131, 953, 443)[0]
    h[6:9] = [
        curve((262, 201), (255, 107), (168, 5)),
        line(182, -3),
        curve((299, 81), (321, 216), (321, 300)),
    ]
    h[0:2] = [start(619, 445), line(520, 451)]
    h[9:11] = [line(321, 320), line(857, 320)]
    h[17:19] = [line(585, 349), line(585, 383)]
    h[19:21] = [line(868, 383), curve((883, 383), (888, 388), (890, 394))]
    base = s.glyph("虞", 35755)[4]
    arms = fit([base], 275, 0, 967, 184)[0]
    arms[7:12] = [
        line(819, 53),
        line(846, 59),
        line(811, 79),
        line(784, 67),
        line(412, 67),
    ]
    arms[18:21] = [line(412, 45), line(763, 45), line(763, 25)]
    opening = cell(s, 479, 107, 778, 193, stem=56)
    opening[0][0] = start(479, 210)
    opening[1][8] = line(755, 204)
    yield s.finish(
        "𪋬",
        "鹿の下は虍と吳。下の左右は大の払いを通す",
        *antlers(s, 461),
        h,
        ink(s.stroke("㇟", 526, 228, 898, 333), 1, 6),
        s.cross(359, 785, 264, 0.32),
        opening,
        arms,
        ink(s.stroke("㇒", 200, -80, 611, 24), 15, 7),
        ink(s.stroke("㇏", 556, -71, 969, 24), 17, 7),
    )

    yield s.finish(
        "𪋱",
        "鹿の下に臼と豕",
        *antlers(s, 365),
        s.part("𦥑", 60853, 281, 194, 869, 352),
        s.part("豕", 38651, 206, -75, 959, 192),
    )
    yield s.finish(
        "𪋵",
        "鹿と二つの录",
        *antlers(s, 328),
        *[s.part("录", 17332, x, -77, x + 380, 326) for x in (181, 576)],
    )
    yield s.finish(
        "𪋷",
        "鹿の右に米と罒と舛",
        s.part("鹿", 46714, 36, -74, 450, 826),
        rice(s, 463, 473, 968, 840),
        *net(s, 486, 299, 932, 477),
        s.part("舛", 33241, 477, -76, 956, 284),
    )
    yield s.finish(
        "𪋺",
        "鹿に鬼と需を組み合わせる",
        *antlers(s, 442),
        fit(ghost(s), 168, -80, 952, 418),
        s.part("需", 43327, 541, 22, 955, 408),
    )
    yield s.finish(
        "𪋰",
        "鹿の中に罒と者",
        *antlers(s, 421),
        *net(s, 255, 285, 889, 411),
        s.part("者", 32129, 160, -77, 958, 321),
    )
    for ch, c, cid in (
        ("𪋥", "量", 41266),
        ("𪋧", "䠶", 8021),
        ("𪋪", "零", 43303),
        ("𪋯", "需", 43327),
        ("𪋳", "霊", 43356),
        ("𪋹", "嚴", 13050),
    ):
        yield s.finish(ch, f"鹿の下部に{c}", *antlers(s, 399), fitted(s, c, cid))


def fitted(s, c, cid):
    ps = s.part(c, cid, 184, -75, 960, 390)
    if c == "零":
        ps[5] = shift(ps[5], 0, -11)
        ps[0] = shift(ps[0], 0, -19)
        ps[6] = shift(ps[6], 0, -14)
    if c == "霊":
        ps[1] = s.post(305, -65, 25, 52, False)
        ps[2] = s.post(780, -65, 25, 52, False)
        ps.append(solid(318, -20, 486, 4))
        ps.append(solid(644, -21, 811, 3))
    if c == "嚴":
        ps[1] = shift(ps[1], 10, -5)
        ps[2] = shift(ps[2], 10, -5)
    return ps


def wheat(s, r=457):
    return s.part("䴷", 9370, 34, -77, r, 841, keep=(4, 5, 6, 7))


def ears(s):
    yield s.finish(
        "𪍆",
        "麥と禾、右端に長く折れる勹と払い",
        wheat(s, 416),
        cap(s, 423, 710, 831),
        s.upright(545, -79, 762),
        s.cross(420, 721, 531, 0.44),
        ink(s.stroke("㇓", 399, 123, 560, 568), 6, 4),
        drop(s, 587, 196, 711, 453),
        ink(s.stroke("㇓", 689, 458, 812, 838), 8, 4),
        curved_hook(s, 746, -71, 954, 706),
        s.stroke("㇓", 683, 59, 868, 678),
    )
    yield s.finish(
        "𪍰",
        "麥、千の左右に四人",
        wheat(s, 414),
        cap(s, 436, 926, 838),
        s.cross(424, 974, 585, 0.61),
        s.upright(668, -77, 766),
        *parade(s, 434, 61, 964, 582, 47),
    )
    yield s.finish(
        "𪍾",
        "草冠と方と攵の下に麥",
        s.upright(246, 624, 843),
        s.post(98, 738, 793, 52, True),
        s.post(431, 740, 799, 53, True),
        s.cross(113, 493, 743, 0.41),
        s.post(80, 631, 706, 50),
        s.cross(103, 495, 663, 0.36),
        s.post(432, 626, 703, 53),
        s.part("方", 20103, 48, 448, 534, 642),
        s.part("攵", 19897, 504, 471, 962, 832),
        s.part("麥", 46829, 43, -81, 955, 452),
    )
    yield s.finish(
        "𪎀",
        "麥と縦に挟む四人、下に左",
        wheat(s, 418),
        *tree(s, 434, 418, 963, 830),
        s.cross(431, 972, 374, 0.54),
        ink(s.stroke("㇒", 377, -68, 628, 397), 7, 3),
        *work(s, 554, -34, 929, 269),
    )
    yield s.finish(
        "𪎇",
        "业と四つの横画、右は殳、下に麥",
        *woven(s),
        s.part("麥", 46829, 45, -73, 972, 385),
    )


def woven(s):
    return [
        ink(s.part("业", 9550, 62, 704, 505, 833), 6, 7),
        ink(s.part("䒑", 7005, 73, 616, 497, 711), 5, 6),
        s.cross(64, 501, 552, 0.40),
        s.post(94, 348, 530, 49, True),
        s.post(399, 347, 520, 49, True),
        s.cross(114, 231, 438, 0.32),
        s.cross(109, 236, 494, 0.31),
        solid(239, 368, 291, 633),
        solid(308, 436, 431, 460),
        solid(305, 497, 428, 522),
        s.cross(115, 498, 366, 0.40),
        ink(fit(weapon(s), 527, 410, 957, 828), 5, 3),
    ]


def hemp(s, b=338):
    top = s.part("靡", 43566, keep=(4,))
    inside = fit(s.part("靡", 43566, keep=(0, 1, 2, 3, 6, 7)), 204, b, 952, 679)
    return [top, inside]


def fibre(s):
    yield s.finish(
        "𪎛",
        "广の中は𣏟と夗",
        *hemp(s, 358),
        ink(s.part("夗", 14032, 181, -79, 964, 334), 1, 6),
    )
    for ch, c, cid in (
        ("𪎜", "电", 26962),
        ("𪎝", "本", 20722),
        ("𪎞", "央", 14065),
        ("𪎣", "㐬", 2490),
        ("𪎧", "易", 20266),
        ("𪎪", "芻", 33612),
        ("𪎭", "黍", 46935),
    ):
        yield s.finish(
            ch, f"麻の中に{c}", *hemp(s, 374), s.part(c, cid, 201, -76, 958, 361)
        )
    for ch, c, cid in (("𪎫", "人", 9779), ("𪎮", "手", 18640)):
        yield s.finish(
            ch,
            f"靡の下に{c}",
            *hemp(s, 430),
            s.part("靡", 43566, 192, 111, 945, 403, keep=(5, 8)),
            s.part(c, cid, 193, -79, 960, 120),
        )
    yield s.finish(
        "𪎬",
        "麻の下に比と貝。比の横画を太くし、右端を跳ねる",
        *hemp(s, 447),
        ink(s.part("皆", 27582, 196, 251, 949, 424, keep=(0, 1)), 1, 5),
        ink(s.part("貝", 38774, 192, -78, 967, 222), 1, 5),
    )


def draw(original):
    s = Drawing(original)
    yield from frame(s)
    yield from ears(s)
    yield from fibre(s)

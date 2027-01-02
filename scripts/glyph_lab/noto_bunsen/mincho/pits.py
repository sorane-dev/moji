"""Stools, recessed frames, and the first knife forms."""

from .alternates import END, curve, line, remap, shift, start
from .first_strokes import twins_part
from .fragments import fit, solid
from .roots import wrap
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    yield from stools(s)
    yield from pits(s)
    yield from enclosed(s)
    yield from blades(s)


def stools(s):
    yield s.finish(
        "𠙊",
        "凬の脚を斜めの払いで横断",
        s.part("凬", 11106),
        ink(s.stroke("㇒", 601, -76, 964, 613), 5, 2),
    )
    yield s.finish(
        "𠙐",
        "冗の上に二本の横と二本の縦",
        s.part("冗", 10974, 46, -79, 952, 456),
        s.bend(84, 753, 475, 761, 61),
        solid(94, 604, 782, 634),
        s.cross(89, 910, 485, 0.64),
        *[s.upright(x, 499, 836, 55) for x in (312, 536)],
    )
    yield s.finish(
        "𠙒",
        "風構えの中に横と貝",
        s.part("凬", 11106, keep=(0, 1)),
        s.part("貝", 38774, 166, -68, 738, 536),
    )
    yield s.finish(
        "𠙘",
        "丷と冊に縦横、中央が上下に抜ける",
        s.part("凬", 11106, keep=(1,)),
        ink(s.part("丷", 9587, 291, 479, 721, 662)),
        s.upright(462, -69, 703, 55),
        s.post(265, -63, 416, 50, True),
        s.bend(291, 664, -69, 413, 55),
        *[solid(x, -54, x + 51, 401) for x in (364, 566)],
        *[s.cross(227, 752, y, 0.45) for y in (258, 105)],
    )
    yield s.finish(
        "𠙚",
        "厂の内外に四本の横と縦、下は処",
        s.part("厂", 11750, 37, -74, 938, 752),
        s.cross(146, 920, 779, 0.60),
        s.cross(205, 860, 559, 0.56),
        s.cross(188, 922, 464, 0.57),
        solid(490, 474, 555, 792),
        s.part("處", 35739, 164, -77, 964, 439, keep=(1, 2, 3)),
    )
    yield s.finish(
        "𠙤",
        "几の右の脚を接の下まで延ばす",
        s.part("川", 16653, 44, -75, 237, 794, keep=(0,)),
        solid(154, 735, 346, 765),
        wrap(s, 301, 807),
        s.part("接", 19150, 395, 100, 955, 830),
    )
    yield s.finish(
        "𠙭",
        "巛、一と凶、卄に縦を通して下に冗",
        ink(s.part("巛", 16651, 206, 699, 807, 844), 3, 5),
        s.cross(70, 934, 645, 0.66),
        s.part("凶", 11119, 179, 432, 862, 621, keep=(1,)),
        ink(s.part("凶", 11119, 301, 486, 703, 606, keep=(0,)), 4, 5),
        *[s.upright(x, 290, 441, 53) for x in (302, 474, 644)],
        s.cross(74, 908, 341, 0.59),
        s.part("冗", 10974, 60, -81, 949, 323),
    )


def pit(s, x=99, r=912, top=749, y=-65):
    return s.part("凵", 11117, x, y, r, top)


def pits(s):
    p = s.glyph("凵", 11117)[0]
    yield s.finish(
        "𠙴",
        "凵の左右を少し傾け、下の横画を下げる",
        remap(
            p,
            lambda x, y: (
                x + (round((y - 20) * 0.033) if x < 500 else -round((y - 20) * 0.033)),
                y - 48 if 0 < y < 95 else y,
            ),
        ),
    )
    yield s.finish(
        "𠙵", "二本の縦の上部に一を離す", pit(s, 96, 934, 779), s.cross(219, 777, 686)
    )
    for ch, b in [("𠙹", False), ("𠙾", True)]:
        yield s.finish(
            ch,
            "上は払い、下の横を二本に" if b else "上は払い、下に横を一本",
            pit(s),
            s.upright(467, 116, 833),
            s.part("乊", 9612, 251, 600, 773, 750, keep=(2,)),
            s.cross(217, 771, 453 if b else 416, 0.71),
            *([s.cross(208, 777, 271, 0.71)] if b else []),
        )
    yield s.finish(
        "𠙼", "凵の内の口は上を高く", pit(s), s.part("口", 11898, 313, 138, 725, 795)
    )
    yield s.finish(
        "𠙿",
        "凵の中に短い凹と一",
        pit(s, 107, 924, 666),
        s.bend(53, 359, 372, 761),
        s.post(578, 373, 764, 63, True),
        s.cross(605, 916, 728),
        solid(385, 453, 633, 483),
        solid(153, 172, 874, 201),
    )
    yield s.finish(
        "𠚃",
        "凵の左右より低い横画、内に口",
        pit(s, 103, 915, 804),
        s.cross(224, 789, 652, 0.68),
        s.part("口", 11898, 299, 149, 738, 553),
    )
    yield s.finish(
        "𠚆",
        "凹の中央に長い縦",
        s.part("凹", 11125, 113, 86, 931, 727),
        s.upright(467, -79, 837),
    )
    yield s.finish(
        "𠚎",
        "縦の間に口と井、下に横画",
        pit(s, 102, 929, 830),
        s.part("口", 11898, 281, 554, 748, 813),
        s.part("井", 9713, 204, 117, 806, 538),
    )
    yield s.finish(
        "𠚏",
        "上を長い払いにし、千と左右二人",
        pit(s, 119, 914, 545),
        s.part("乊", 9612, 111, 701, 897, 843, keep=(2,)),
        s.cross(56, 952, 589, 0.63),
        solid(465, 29, 530, 761),
        *[
            ink(fit(twins_part(s.glyph), x, 104, x + 205, 494), 6, 4)
            for x in (221, 587)
        ],
    )
    yield s.finish(
        "𠚑",
        "上の一から短い左払い、凵の内に目",
        pit(s, 86, 942, 681),
        s.cross(46, 952, 767),
        s.stroke("㇒", 397, 638, 551, 778),
        s.part("目", 27746, 309, 105, 729, 677),
    )
    yield s.finish(
        "𠚒",
        "凵の内側で二つの折れと左右の二横を分離",
        pit(s, 123, 914, 782),
        *[s.upright(x, 539, 833, 59) for x in (368, 573)],
        *[solid(x, 568, x + 233, 597) for x in (166, 574)],
        *[s.cross(167, 444, y, 0.6) for y in (373, 207)],
        *[solid(562, y, 841, y + 29) for y in (373, 207)],
    )


def corridor(s):
    return [
        s.post(88, -69, 775, 63, True),
        s.bend(123, 273, 177, 777),
        s.post(663, 176, 776, 62, True),
        s.bend(698, 868, -69, 777),
        solid(116, 21, 881, 50),
        solid(285, 168, 706, 197),
        [start(113, 30), line(150, 30), line(318, 193), line(280, 193), END],
        [start(664, 183), line(858, 29), line(896, 29), line(702, 183), END],
    ]


def soil_pit(s, x, y, w, h):
    return [
        pit(s, x, x + w, y + h - 36, y),
        s.part(
            "土",
            13234,
            x + round(0.18 * w),
            y + round(0.25 * h),
            x + round(0.795 * w),
            y + h,
        ),
    ]


def enclosed(s):
    yield s.finish(
        "𠚖",
        "凵の左右から内側へ斜めに入り、中央に王",
        *corridor(s),
        s.part("王", 26218, 394, 227, 640, 783),
    )
    yield s.finish(
        "𠚙",
        "口と凵の中の又、下は曲がる縦と三本の縦",
        s.part("口", 11898, 219, 579, 796, 830),
        pit(s, 123, 907, 557, 288),
        ink(s.part("又", 11858, 219, 388, 768, 552), 4, 6),
        s.part("川", 16653, 86, -73, 347, 294, keep=(0,)),
        s.upright(653, -72, 286),
        *[
            p
            for x in (117, 556)
            for p in (
                s.post(x, 15, 213, 57, True),
                s.bend(x + 20, x + 265, 17, 213, 59),
            )
        ],
    )
    yield s.finish(
        "𠚛",
        "上に凷、下の二つも土を凵で囲う",
        *soil_pit(s, 208, 363, 614, 474),
        *[p for x in (48, 509) for p in soil_pit(s, x, -71, 435, 421)],
    )
    yield s.finish(
        "𠚝",
        "凵に卜の頭、囗に又と必",
        pit(s, 87, 948, 747),
        s.upright(421, 628, 843),
        s.cross(450, 813, 715, 0.65),
        s.part("囗", 13116, 249, 351, 788, 654),
        ink(s.part("又", 11858, 324, 412, 681, 582), 6, 5),
        ink(s.part("㘠", 3030, 242, 108, 797, 330), 4, 4),
    )
    yield s.finish(
        "𠚞",
        "左右の縦に小さな門、凵の内に爫と貝",
        s.post(81, -69, 798, 65, True),
        s.bend(106, 333, 591, 798),
        solid(106, 622, 367, 650),
        s.post(584, 590, 798, 61, True),
        s.bend(613, 851, -68, 798),
        solid(602, 622, 870, 650),
        solid(110, 16, 870, 45),
        s.part("舀", 33193, 198, 450, 792, 567, keep=(0, 1, 2)),
        s.part("貝", 38774, 210, 87, 788, 417),
    )
    yield s.finish(
        "𠚟",
        "一の上に払い。口の中央を縦画で貫き、冖の下は夕と二つの短い払い、右払い。下は口と凵",
        s.part("乊", 9612, 154, 734, 797, 842, keep=(2,)),
        s.cross(84, 932, 679, 0.65),
        ink(s.part("口", 11898, 174, 514, 841, 642), 6, 10),
        solid(464, 451, 530, 785),
        ink(s.part("帚", 16739, 39, 362, 959, 485, keep=(2,)), 1, 5),
        ink(s.part("夕", 14028, 51, 135, 493, 404), 9, 11),
        ink(s.stroke("㇏", 513, 135, 964, 388), 10, 12),
        ink(s.stroke("㇒", 589, 267, 714, 388), 14, 10),
        ink(s.stroke("㇒", 675, 216, 811, 342), 13, 9),
        ink(pit(s, 123, 884, 108), 3, 9),
        ink(s.part("口", 11898, 306, 20, 714, 148), 11, 10),
    )
    yield s.finish(
        "𠚠",
        "左右に日と短い払い、縦の中は山",
        pit(s, 56, 959, 792),
        *[
            p
            for x in (171, 518)
            for p in (
                s.part("日", 20195, x + 19, 537, x + 276, 823),
                ink(s.stroke("㇒", x - 4, 345, x + 149, 554), 5, 3),
                s.part("𠃌", 59422, x + 32, 111, x + 312, 503),
                s.post(x + 34, 202, 329, 35, True),
                solid(x + 39, 238, x + 221, 259),
                s.upright(x + 106, 244, 414, 39),
                s.cross(x + 122, x + 223, 310, 0.4),
            )
        ],
    )
    yield s.finish(
        "𠚡",
        "舀を入れた内枠に横と縦、下端は斜めに",
        *corridor(s),
        solid(112, 468, 304, 497),
        solid(700, 468, 888, 497),
        solid(467, 30, 532, 185),
        s.part("舀", 33193, 359, 238, 640, 814),
    )


def knife(s, x=628, y=-77, r=944, top=832):
    return s.part("刈", 11152, x, y, r, top, keep=(0, 1))


def blades(s):
    yield s.finish(
        "𠚯",
        "兀の右の脚に刂を載せる",
        s.cross(49, 566, 717, 0.68),
        s.part("川", 16653, 52, -79, 251, 745, keep=(0,)),
        wrap(s, 358, 741),
        knife(s, 577, 92, 910),
    )
    p = s.glyph("乙", 9633)[0]
    p = (
        p[:2]
        + [line(361, 712), curve((207, 558), (77, 326), (91, 99))]
        + p[4:14]
        + [curve((151, 237), (237, 477), (443, 691))]
        + shift(p[15:-1], -317, 0)
        + [END]
    )
    yield s.finish(
        "𠚱",
        "卜と横、刀の下を乙で長く巻く",
        s.upright(231, 449, 842),
        s.cross(267, 451, 675, 0.56),
        fit([p], 42, -48, 962, 523),
        s.part("刀", 11138, 410, 106, 907, 791),
    )
    yield s.finish(
        "𠚻",
        "短い払いの下まで縦を引き、刁と刂",
        s.part("刁", 11139, 74, -79, 595, 563),
        s.cross(128, 590, 660, 0.7),
        remap(s.upright(98, 394, 839), lambda x, y: (x + round((y - 596) * 0.18), y)),
        knife(s),
    )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𠛖",
        "豕の右二画を除き、刂を配す",
        ink(fit([[start(666, 710), *p[3:30], END]], 43, -75, 602, 797), 15, 1),
        knife(s, 656),
    )
    yield s.finish(
        "𠛦",
        "払いの下の尢に小さな点、刂を中に置く",
        s.part("乊", 9612, 52, 696, 540, 832, keep=(2,)),
        s.cross(65, 603, 517, 0.69),
        s.part("川", 16653, 42, -78, 323, 764, keep=(0,)),
        wrap(s, 359, 455),
        s.part("丶", 9586, 435, 279, 594, 493),
        knife(s, 622, 86, 928, 804),
    )
    yield s.finish(
        "𠛧",
        "冂の内外に人を二段、右に刂",
        s.part("冂", 10946, 61, -77, 596, 820),
        *[fit(twins_part(s.glyph), 170, y, 485, y + 308) for y in (467, 118)],
        knife(s, 637),
    )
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
    yield s.finish(
        "𠜌",
        "二つの角の頭を上下に置く",
        *[
            q
            for y in (406, -73)
            for q in (
                ink(fit([p], 38, y + 162, 736, y + 446), 2, 6),
                s.part("冂", 10946, 161, y, 927, y + 284),
            )
        ],
    )
    yield s.finish(
        "𠝀",
        "山に二つの払いと一、下は横を引く匕",
        s.part("山", 15875, 59, 576, 653, 831),
        ink(s.part("人", 9779, 37, 255, 637, 563), 5, 7),
        s.cross(204, 499, 219, 0.52),
        s.post(175, -77, 112, 60, True),
        s.cross(201, 593, 83, 0.63),
        s.cross(205, 594, -23, 0.6),
        knife(s, 663),
    )

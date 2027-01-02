"""The right-hand town radical, mirrored hooks and paired town enclosures."""

from .alternates import line, remap
from .boars import curved_hook, parade
from .brine import panel, salt_boxes
from .forests import crosses
from .fragments import fit, solid
from .lips import drop
from .mouths import mouth
from .pits import pit
from .relics import slant
from .singles import Drawing, collect, ink
from .skeins import out
from .soils import cap
from .squares import box
from .summer import foot as late
from .tracks import wings
from .walking import hooked, low_hanging, tight


def town(s, x=622):
    return s.part("鄰", 40905, x, -78, 963, 802, keep=(4,))


def village(s, x=545, b=-45, r=964, t=817):
    return s.part("邑", 40652, x, b, r, t)


def inbound(s, x, b, r, t):
    return fit(
        [
            *mouth(s, 195, 544, 842, 819),
            s.post(132, 143, 467),
            solid(480, 201, 542, 449),
            solid(165, 191, 792, 221),
            hooked(s),
        ],
        x,
        b,
        r,
        t,
    )


def inclined(s, x, b, r, t):
    p = s.glyph("子", 15340)[0]
    cut = (
        p[:6]
        + [line(48, 359), line(74, 234), line(205, 282), line(471, 328)]
        + p[9:16]
        + [line(538, 342), line(955, 424), line(954, 465), line(538, 406)]
        + p[22:]
    )
    return ink(fit([cut], x, b, r, t), 6, 6)


def slope(s, x, b, r, t):
    return ink(s.stroke("㇀", x, b, r, t), 3, 3)


def topcross(s, x, r):
    return [
        remap(s.cross(x, r, 647, 0.64), lambda a, b: (a, b + (a - 320) // 10)),
        s.cross(x - 21, r + 19, 431, 0.59),
        s.upright((x + r) // 2 - 31, 145, 835),
        slope(s, x - 12, 33, r + 24, 244),
    ]


def ne(s):
    return [
        s.part("厚", 11780, 37, -75, 662, 830, keep=(4,)),
        s.part("白", 27572, 176, 294, 607, 765),
        inclined(s, 151, -79, 645, 287),
    ]


def extended(s, x, b, r, t):
    p = s.glyph("丂", 9513)[0]
    # Let the slanted stroke start above the upper crossbar.
    return [
        ink(fit([p], x, b, r, t), 6, 4),
        ink(
            fit(
                [slant(s)],
                x + (r - x) * 29 // 100,
                t - 68,
                x + (r - x) * 54 // 100,
                t + 106,
            ),
            2,
            2,
        ),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𨙲", "斜めの二横と縦、下に提。右は阝", *topcross(s, 65, 534), town(s, 597)
    )
    yield s.finish(
        "𨙳",
        "叉の二画目を点にした形と阝",
        ink(s.stroke("㇇", 47, -66, 532, 812), 3, 3),
        drop(s, 92, 14, 509, 503),
        drop(s, 173, 420, 319, 659),
        town(s, 591),
    )
    yield s.finish(
        "𨚑",
        "向かい合う鉤二つと提、右に阝",
        s.bend(43, 176, 87, 780),
        s.post(364, 140, 785),
        s.cross(390, 555, 751, 0.55),
        slope(s, 37, -6, 552, 216),
        town(s, 591),
    )
    yield s.finish(
        "𨚾",
        "縦に三画を左から二組添えた形と阝",
        *[
            p
            for x in (52, 337)
            for p in (
                s.bend(x, x + 145, -78, 772, 57),
                s.post(x + 13, 57, 612, 54),
                solid(x + 27, 179, x + 176, 208),
            )
        ],
        town(s, 644),
    )
    yield s.finish(
        "𨛄",
        "二画のヨ、丑と阝",
        s.bend(92, 456, 491, 788),
        solid(102, 536, 481, 566),
        ink(s.part("丑", 9536, 42, -68, 576, 455), 5, 3),
        town(s),
    )
    yield s.finish(
        "𨛜",
        "邑を二つ並べて左だけ反転した脚",
        inbound(s, 36, -49, 491, 812),
        village(s, 510),
    )
    yield s.finish(
        "𨛞",
        "上に三横、下に川とはね、右に阝",
        s.post(116, 421, 835),
        s.cross(139, 556, 766, 0.57),
        s.cross(143, 547, 605, 0.51),
        s.cross(36, 601, 417, 0.55),
        s.part("川", 16653, 29, -79, 357, 359, keep=(0, 1)),
        ink(s.stroke("㇟", 424, -47, 669, 354), 9, 4),
        town(s, 691),
    )
    yield s.finish(
        "𨛷",
        "止の下に縦と左右の払い、右に邑",
        s.upright(113, 524, 746),
        s.upright(261, -77, 844),
        s.cross(294, 493, 672, 0.59),
        s.cross(46, 511, 504, 0.59),
        ink(s.stroke("㇒", 31, 126, 334, 533), 5, 3),
        drop(s, 289, 76, 523, 341),
        ink(s.stroke("㇒", 338, 245, 517, 453), 8, 3),
        village(s, 531),
    )
    yield s.finish(
        "𨜃",
        "三横に右の鉤、中に方、右に阝",
        s.cross(41, 598, 758, 0.53),
        s.cross(235, 529, 620, 0.54),
        s.upright(214, 490, 775),
        curved_hook(s, 47, -78, 609, 545),
        ink(s.part("方", 20103, 34, -53, 485, 445), 6, 3),
        town(s, 669),
    )
    yield s.finish(
        "𨜆",
        "左は友の払いに点二つ、下に丂、右は阝",
        s.cross(53, 588, 707, 0.57),
        ink(s.stroke("㇓", 32, 398, 322, 832), 7, 3),
        drop(s, 54, 509, 191, 671),
        drop(s, 266, 398, 590, 588),
        ink(s.stroke("㇒", 377, 498, 556, 671), 6, 3),
        s.cross(131, 481, 339, 0.43),
        *extended(s, 51, -74, 574, 267),
        town(s),
    )
    yield s.finish(
        "𨜚", "垂の下の横に凵、右に阝", *low_hanging(s, 48, -72, 580, 834), town(s, 620)
    )
    yield s.finish(
        "𨜤",
        "士と冂の中に方、右に阝",
        s.part("士", 13958, 37, 523, 596, 839),
        box(s, 74, -75, 594, 483),
        ink(s.part("方", 20103, 149, -21, 503, 402), 6, 3),
        town(s, 651),
    )
    yield s.finish(
        "𨜲", "垂の下に凵、右に邑", *low_hanging(s, 28, -69, 511, 827), village(s, 532)
    )
    yield s.finish("𨜸", "厂の中に白と提の子、右に阝", *ne(s), town(s, 673))
    yield s.finish(
        "𨝇",
        "匚の中に凵と撇、下に王、右に阝",
        s.post(56, -51, 817),
        s.cross(84, 595, 747, 0.55),
        s.cross(72, 591, 14, 0.55),
        pit(s, 173, 551, 681, 454),
        ink(s.stroke("㇓", 166, 374, 402, 723), 6, 4),
        s.part("王", 26218, 148, 98, 561, 428),
        town(s, 654),
    )
    yield s.finish(
        "𨝜",
        "辛の右に折れと又、内側に阝",
        ink(s.part("辛", 39999, 32, -75, 385, 838), 3, 2),
        ink(s.part("建", 17150, 395, -64, 968, 804, keep=(0,)), 5, 1),
        s.part("鄰", 40905, 668, 73, 960, 806, keep=(4,)),
    )
    yield s.finish(
        "𨝞",
        "竪の撇から毛と丂を囲み、右に邑",
        ink(s.stroke("㇓", 37, -77, 158, 716), 7, 3),
        s.cross(117, 534, 686, 0.52),
        s.upright(278, 581, 844),
        s.cross(313, 512, 765, 0.46),
        s.stroke("㇟", 278, 455, 488, 680),
        s.cross(182, 490, 541, 0.43),
        cap(s, 181, 468, 433),
        drop(s, 169, 249, 250, 352),
        ink(s.stroke("㇒", 359, 249, 499, 356), 5, 2),
        *extended(s, 150, -77, 491, 242),
        village(s, 531),
    )
    yield s.finish(
        "𨝟",
        "禾と夊を載せた厂に邑",
        s.part("禾", 28945, 50, 460, 517, 830),
        late(s, 833, 509, 493, 941),
        s.part("厚", 11780, 53, -78, 937, 503, keep=(4,)),
        village(s, 242, -45, 957, 432),
    )
    yield s.finish(
        "𨞀",
        "酉の上に八、下に大、右は邑",
        *out(s, 37, 605, 506, 822),
        s.part("酉", 40961, 73, 215, 480, 721),
        ink(s.part("大", 14054, 38, -78, 507, 299), 6, 5),
        village(s, 531),
    )
    yield s.finish(
        "𨞄",
        "四つの人の間に縦、下を提にし右に阝",
        cap(s, 53, 613, 833),
        s.upright(309, 22, 752),
        *parade(s, 58, 210, 623, 702, 50),
        s.cross(61, 614, 159, 0.57),
        slope(s, 39, -78, 604, 99),
        town(s, 657),
    )
    yield s.finish(
        "𨞉",
        "二つの折れ、囲いの中の夕と下に土、右に阝",
        s.bend(63, 492, 654, 788, 58),
        solid(95, 686, 508, 716),
        ink(s.stroke("㇆", 110, 521, 592, 646), 6, 6),
        ink(s.stroke("㇓", 81, 526, 191, 721), 9, 4),
        *tight(s, 114, 120, 582, 501),
        ink(s.part("夕", 14028, 185, 211, 517, 462), 5, 3),
        drop(s, 314, 213, 504, 347),
        s.cross(56, 604, 82, 0.57),
        s.upright(283, -4, 204),
        slope(s, 42, -76, 597, 88),
        town(s, 655),
    )
    yield s.finish(
        "𨞔",
        "同じ向きの二つの邑の間に共",
        village(s, 36, -32, 323, 818),
        ink(s.part("共", 10923, 334, -72, 674, 819), 4, 2),
        village(s, 690, -42, 970, 810),
    )
    yield s.finish(
        "𨞠",
        "共の左は逆に折れた邑、右は邑",
        inbound(s, 37, -35, 325, 821),
        ink(s.part("共", 10923, 338, -78, 679, 817), 4, 2),
        village(s, 704, -39, 967, 811),
    )
    yield s.finish(
        "𨞰",
        "二種の邑の間に皀",
        inbound(s, 32, -33, 323, 816),
        s.part("皀", 27575, 348, -41, 653, 843),
        village(s, 690, -41, 972, 815),
    )
    yield s.finish(
        "𨟄",
        "樊の下は邑",
        s.part("木", 20718, 39, 459, 383, 834),
        *crosses(s, 377, 506, 627, 824),
        s.part("木", 20718, 617, 457, 965, 834),
        s.cross(66, 941, 408, 0.64),
        *out(s, 37, 240, 962, 504),
        village(s, 184, -45, 914, 401),
    )
    yield s.finish(
        "𨟌",
        "三つの払いの右にヨと吅、寸、右は阝",
        *[ink(s.stroke("㇒", 41, y, 182, y + 295), 10, 3) for y in (13, 276, 541)],
        s.part("彐", 17321, 197, 528, 580, 794),
        *[mouth(s, x, 268, x + 192, 508) for x in (206, 432)],
        ink(s.part("寸", 15671, 187, -76, 635, 250), 6, 5),
        town(s, 680),
    )
    yield s.finish(
        "𨟛",
        "二つの直と八、右に阝",
        s.upright(321, 199, 838),
        s.cross(47, 638, 694, 0.53),
        s.cross(49, 638, 177, 0.54),
        *[
            p
            for x in (54, 400)
            for p in (
                s.cross(x, x + 211, 597, 0.47),
                s.stroke("㇒", x + 63, 500, x + 178, 615),
                s.part("目", 27746, x + 1, 224, x + 207, 532),
            )
        ],
        s.part("共", 10923, 52, -73, 606, 154, keep=(0, 1)),
        town(s, 675),
    )
    yield s.finish(
        "𨟣",
        "左上は交差と四点を囲んだ鹵。その下に目と子。右は阝",
        panel(s, 66, 457, 632, 837),
        ink(s.part("目", 27746, 114, 215, 592, 430), 3, 5),
        inclined(s, 42, -75, 649, 187),
        town(s, 697),
    )
    yield s.finish(
        "𨟦",
        "興の上半分と囟、下を邑の形にして右に阝",
        fit(collect(wings(s, 349, True)), 36, 419, 620, 838),
        *out(s, 33, 196, 619, 491),
        village(s, 136, -49, 557, 398),
        town(s, 657),
    )
    yield s.finish(
        "𨟪",
        "卝の下に干。干の縦画を二つの言の間に通す。右に阝",
        s.upright(213, 647, 837),
        s.upright(408, 647, 837),
        s.cross(45, 243, 723, 0.46),
        s.cross(431, 645, 723, 0.44),
        s.cross(90, 617, 603, 0.52),
        s.cross(42, 665, 499, 0.54),
        s.upright(316, -77, 628),
        *[
            s.cross(x, x + 222, y, 0.46)
            for x in (49, 417)
            for y in (397, 320, 238, 162)
        ],
        *[mouth(s, x, -70, x + 200, 140) for x in (65, 437)],
        town(s, 686),
    )
    yield s.finish(
        "𨟬",
        "左上は交差と四点を囲んだ鹵。日と口の下から縦画を出す。右は阝",
        *salt_boxes(s, 69, 637, 426, 835),
        town(s, 692),
    )
    yield s.finish(
        "𨟲",
        "式から工を取り酉を入れる",
        s.part("式", 17188, keep=(0, 1)),
        s.part("酉", 40961, 40, -74, 627, 519),
    )

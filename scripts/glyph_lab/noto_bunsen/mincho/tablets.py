"""Tablets, enclosed forms and horizontal strokes."""

from .altars import altar
from .alternates import END, curve, line, remap, shift, start, window
from .boars import curved_hook
from .crossed_hands import again
from .effort import horn
from .fins import fish
from .flutes import wells
from .fragments import fit, solid
from .horns import horn_left, said
from .jugs import metal
from .leaves import leaf
from .lips import drop
from .runners import feet
from .singles import Drawing, ink
from .squares import box
from .towns import slope
from .views import footed
from .waterfowl import fowl


def short_altar(s, r=398):
    ps = altar(s, r)
    ps[0] = shift(ps[0], 0, -18)
    ps[1] = shift(ps[1], 0, -17)
    return ps


def tablets(s):
    yield s.finish("𬑽", "井に石", wells(s), s.part("石", 28171, 334, 232, 646, 569))
    yield s.finish(
        "𬒲", "示に叐", short_altar(s), s.part("叐", 11869, 344, -71, 959, 829)
    )
    yield s.finish(
        "𬓄",
        "示の横に夕と牛",
        short_altar(s, 374),
        ink(s.part("夕", 14028, 392, 458, 945, 832), 6, 6),
        ink(drop(s, 485, 523, 600, 636), 7, 5),
        ink(s.part("牛", 25730, 357, -71, 951, 449), 7, 5),
    )
    yield s.finish(
        "𬔨",
        "立と兼、上に横を加える",
        s.part("立", 29488, 34, 580, 362, 829, keep=(1,)),
        drop(s, 65, 217, 198, 555),
        slope(s, 41, 82, 309, 203),
        ink(s.stroke("㇒", 171, 144, 304, 594), 8, 5),
        *side_by_side(s),
    )
    yield s.finish(
        "𬖻",
        "日と合と土、右に米",
        s.part("日", 20195, 77, 575, 426, 831),
        s.part("合", 11943, 40, 178, 456, 593),
        s.upright(212, -27, 162),
        s.cross(55, 401, 62, 0.47),
        slope(s, 48, -80, 465, 32),
        s.part("米", 30372, 410, -77, 976, 834),
    )
    yield s.finish(
        "𬚩",
        "上は三つの山、二段に六つの石、下に聞",
        *[
            v
            for x in (37, 350, 663)
            for v in (
                s.part("山", 15875, x + 33, 761, x + 263, 846),
                ink(s.part("石", 28171, x, 572, x + 294, 739), 1, 2),
                ink(s.part("石", 28171, x, 380, x + 294, 548), 1, 2),
            )
        ],
        s.part("聞", 32304, 103, -78, 912, 349),
    )
    yield s.finish(
        "𬞹",
        "草冠に亠、日と冂と米",
        *leaf(s, 640),
        s.part("亠", 9730, 53, 550, 938, 654),
        s.part("日", 20195, 245, 305, 792, 559),
        box(s, 129, -75, 947, 357),
        s.part("米", 30372, 215, -21, 721, 271),
    )


def side_by_side(s):
    _a, b, p, c, d, e, f = s.glyph("兼", 10937)
    body = p[2:49] + p[49:53] + [END]
    body = [start(62, 671)] + body[1:]
    clipped = [body, b, c, d, e, f]
    return [
        fit(clipped, 309, -79, 961, 572),
        s.cross(357, 955, 743, 0.58),
        *[solid(x, 508, x + 52, 764) for x in (524, 661)],
        drop(s, 375, 561, 480, 714),
        ink(s.stroke("㇒", 767, 561, 929, 728), 9, 4),
        ink(s.stroke("㇓", 259, -37, 442, 521), 8, 2),
    ]


def right_frame(s):
    return s.part("門", 42696, 351, -76, 962, 818)


def closed(s):
    yield s.finish(
        "𬢄", "見に異", *footed(s, 408), s.part("異", 27054, 387, 42, 939, 829)
    )
    a = s.part("虎", 35723, 57, 360, 469, 831)
    yield s.finish(
        "𬢆",
        "虎と半回転の虎、下に見",
        a,
        [remap(p, lambda x, y: (1001 - x, 1196 - y)) for p in a],
        s.part("見", 37298, 45, -77, 944, 349),
    )
    yield s.finish(
        "𬣖",
        "言に門、内は一と口と田",
        said(s, 335),
        right_frame(s),
        s.cross(463, 803, 361, 0.34),
        s.part("口", 11898, 498, 206, 804, 339),
        s.part("田", 26957, 459, 14, 838, 203),
    )
    yield s.finish(
        "𬦺",
        "足に广と一と巴",
        feet(s, 355),
        s.part("广", 16900, 307, -74, 958, 844),
        s.cross(507, 934, 521, 0.51),
        s.part("巴", 16687, 515, -41, 936, 452),
    )
    yield s.finish(
        "𬫖",
        "金に二と且",
        metal(s, 371),
        s.part("二", 9701, 402, 603, 940, 820),
        s.part("且", 9541, 357, -27, 964, 526),
    )
    yield s.finish(
        "𬬢",
        "金に二つの㠯、右上にコと又、右下に帀",
        metal(s, 351),
        *[
            s.part("㠯", 3622, x, y, x + 206, y + 426)
            for x, y in ((352, -77), (352, 405))
        ],
        s.bend(643, 816, 608, 789, 52),
        solid(631, 650, 837, 676),
        again(s, 595, 378, 962, 590),
        s.part("帀", 16703, 599, -77, 960, 367),
    )
    yield s.finish(
        "𬮦",
        "冂の上に縦、内は关",
        box(s, 105, -76, 939, 734),
        s.upright(452, 514, 845),
        s.part("关", 10925, 207, 42, 756, 555),
    )
    yield s.finish(
        "𬴬",
        "镸と彡と尙",
        s.part("镸", 42685, 35, -66, 402, 816),
        ink(s.part("彡", 17356, 426, 511, 966, 839), 9, 5),
        s.part("尙", 15723, 439, -72, 952, 498),
    )
    p, *h = s.part("魍", 45452, keep=(4, 5, 6, 7, 8))
    yield s.finish(
        "𬴾",
        "鬼から厶を除き上を置く",
        p[:25] + p[39:],
        h,
        s.part("上", 9523, 415, 111, 948, 820),
    )
    yield s.finish(
        "𬵺",
        "魚と旣と耳",
        fish(s, 367),
        s.part("旣", 20190, 389, 419, 941, 837),
        s.part("耳", 32218, 372, -77, 931, 401),
    )
    yield s.finish(
        "𬷳",
        "女と民の下に日、右は鳥",
        ink(s.part("女", 14180, 35, 248, 278, 817), 5, 3),
        s.part("民", 22872, 295, 257, 522, 821),
        s.part("日", 20195, 87, -81, 481, 244),
        fowl(s, 534),
    )
    yield s.finish(
        "𬷺",
        "角に广、隹と鳥",
        horn_left(s, 364),
        s.part("广", 16900, 367, -77, 967, 835),
        s.part("隹", 43176, 516, 323, 958, 631),
        s.part("鳥", 46081, 460, -73, 958, 299),
    )


def across(s):
    yield s.finish(
        "𬺰",
        "十の下が鉤",
        s.cross(69, 951, 519, 0.78),
        s.part("亅", 9693, 275, -73, 563, 840),
    )
    yield s.finish(
        "𬺱",
        "十の交わりから左に払い",
        s.cross(52, 964, 551, 0.72),
        s.upright(478, -77, 839),
        ink(s.stroke("㇒", 48, 15, 529, 578), 9, 3),
    )
    yield s.finish(
        "𬺵", "亐の中に一を足す", s.part("亐", 9706), s.cross(135, 862, 609, 0.53)
    )
    yield s.finish(
        "𬺶",
        "丅と凵に鉤",
        s.cross(86, 936, 716, 0.77),
        s.post(189, 84, 610, 68, True),
        solid(219, 145, 791, 175),
        solid(464, 157, 532, 736),
        ink(s.stroke("㇚", 533, -79, 836, 605), 3, 2),
    )
    for ch in "𬺸𬺺":
        p = s.glyph("与", 9527)[0]
        q = (
            [
                start(443, 839),
                curve((424, 697), (330, 404), (262, 232)),
                curve((284, 222), (318, 220), (334, 227)),
                line(354, 296),
                line(733, 296),
                curve((713, 117), (680, 18), (634, 15)),
            ]
            + p[10:16]
            + [
                curve((739, 49), (783, 237), (794, 282)),
                curve((812, 285), (824, 293), (833, 304)),
                line(760, 364),
                line(719, 326),
                line(362, 326),
                curve((419, 490), (469, 668), (512, 803)),
                curve((534, 803), (547, 815), (550, 827)),
                END,
            ]
        )
        if ch == "𬺸":
            top = [
                drop(s, 149, 524, 338, 781),
                ink(s.stroke("㇒", 664, 517, 865, 792), 12, 3),
            ]
        else:
            top = [s.part("口", 11898, 170, 480, 866, 747)]
        yield s.finish(
            ch,
            "与の横画を延ばし、上に" + ("丷" if ch == "𬺸" else "口"),
            q,
            s.cross(52, 954, 425, 0.7),
            *top,
        )
    p = s.glyph("豕", 38651)[0]
    yield s.finish(
        "𬺻",
        "豕の右端を省く",
        fit([[start(568, 710)] + p[3:30] + [END]], 71, -74, 945, 807),
    )
    yield s.finish(
        "𬻂",
        "横に縦四本、中央二本の間に短い横",
        s.cross(37, 956, 467, 0.73),
        ink(s.stroke("㇓", 44, -70, 288, 832), 7, 0),
        *[
            s.upright(x, b, t)
            for x, b, t in [(390, 21, 794), (581, 48, 806), (814, -75, 839)]
        ],
        solid(422, 109, 609, 137),
    )
    yield s.finish(
        "𬻆",
        "左払いと二、下に折れと一",
        ink(s.stroke("㇇", 58, 292, 496, 829), 6, 4),
        s.post(253, 182, 478, 64),
        s.cross(276, 811, 611, 0.58),
        s.cross(281, 940, 474, 0.68),
        s.cross(283, 793, 344, 0.47),
        curved_hook(s, 269, -73, 946, 266),
        s.cross(79, 692, 88, 0.57),
    )
    yield s.finish(
        "𬻇",
        "一と口、縦の一方を長く",
        s.cross(81, 911, 727, 0.77),
        s.part("口", 11898, 117, 118, 928, 551),
        s.upright(313, 30, 749),
        s.upright(557, -79, 746),
    )


def sections(s):
    p = s.glyph("丑", 9536)[1]
    part = p[:3] + [line(263, 4)] + p[8:15] + [line(759, 718)] + p[22:]
    unit = [part, [start(424, 725), line(692, 725), line(651, 4), line(330, 4), END]]
    yield s.finish(
        "𬻈",
        "丑の真ん中の横を省き二段に重ねる",
        *[fit(unit, 87, y, 945, y + 387) for y in (-28, 428)],
    )
    yield s.finish("𬻉", "一の下に尸と十", s.cross(83, 959, 753, 0.65), cut_frame(s))
    yield s.finish(
        "𬻑",
        "夕の下に右側を囲んだ縦と点",
        horn(s, 57, 418, 773, 841),
        drop(s, 345, 441, 688, 618),
        *slant(s, -55, 425),
    )
    yield s.finish(
        "𬻒",
        "折れと冖の右へ斜めに曲がる鉤",
        s.cross(87, 921, 693, 0.8),
        s.bend(222, 704, 407, 577),
        solid(204, 441, 729, 471),
        s.stroke("㇖", 192, 219, 959, 395),
        [start(187, 408), line(101, 168), line(166, 149), line(242, 390), END],
        s.stroke("㇂", 438, -75, 959, 836),
        curved_hook(s, 215, -72, 496, 247),
    )
    yield s.finish(
        "𬻕",
        "一と丷、下は囲いに二",
        s.cross(67, 951, 751, 0.69),
        drop(s, 229, 508, 412, 711),
        ink(s.stroke("㇒", 616, 499, 791, 770), 11, 5),
        s.part("囗", 13116, 146, -75, 880, 530),
        s.cross(260, 747, 132, 0.46),
        s.cross(260, 749, 312, 0.48),
    )
    yield s.finish(
        "𬻘", "同じ方形に縦と点を重ねる", *slant(s, -72, 355), *slant(s, 411, 807)
    )


def cut_frame(s):
    b = s.glyph("尸", 15778)[1]
    q = (
        b[:4]
        + [curve((178, 55), (212, 159), (225, 282))]
        + shift(b[5:9], 0, -205)
        + b[9:]
    )
    return fit(
        [
            q,
            window(229, 314, 807, 725),
            solid(187, 489, 827, 520),
            solid(502, 299, 563, 743),
        ],
        85,
        -78,
        913,
        659,
    )


def slant(s, b, t):
    return [
        s.bend(128, 761, b, t - 28, 66),
        solid(83, b + 37, 789, b + 65),
        [
            start(461, t - 38),
            line(381, b + 47),
            line(446, b + 47),
            line(528, t - 38),
            END,
        ],
        drop(s, 250, b + 118, 613, t - 88),
    ]


def draw(original):
    s = Drawing(original)
    yield from tablets(s)
    yield from closed(s)
    yield from across(s)
    yield from sections(s)

"""Pages and the wind enclosure."""

from .alternates import curve, line, remap, shift, window
from .chambers import paired
from .chives import crowned, upper
from .clapping import twin
from .crossed_hands import again
from .forests import crosses
from .fragments import fit, solid
from .granaries import cross_piece
from .horns import word
from .lips import drop
from .mouths import mouth
from .outstretched import branches
from .singles import Drawing, collect, ink
from .soils import cap
from .sprouts import shelter
from .torches import coal
from .towns import slope


def page(s, x=417):
    return s.part("頂", 43857, x, -79, 967, 831, keep=(0, 1, 3, 4, 5, 6))


def wind(s):
    a, b, c, p = s.part("颱", 44117, keep=(0, 1, 2, 5))
    q = remap(
        p,
        lambda x, y: (
            x - 37 if 440 < x < 570 else x - 54 if x == 610 else x,
            y - 23 if 57 < y < 190 and x > 560 else y,
        ),
    )
    # At this width a direct fit leaves only 23 units on either side of
    # the middle upright. Move the outer two stems towards the frame.
    body, _, _ = fit([a, b, c], 164, -43, 418, 705)

    def spread(x, y):
        if x == 249:
            return 261, y
        if x == 296:
            return 310, y
        if 205 <= y <= 550:
            if x < 249:
                return x - 19, y
            if x > 296:
                return x + 44, y
        return x, y

    body = remap(body, spread)
    return [body, window(210, 286, 261, 483), window(310, 286, 360, 483), q]


def rising(s, x, b, r, t):
    return [
        s.part("立", 29488, x, b + 49, r, t, keep=(0, 1)),
        ink(s.stroke("㇒", x + 170, b + 45, r - 57, t - 120), 7, 5),
        slope(s, x, b, r + 7, b + 132),
    ]


def open_book(s):
    yield s.finish(
        "𩐓",
        "韲の下部で韭の二縦を横画で結ぶ",
        upper(s, 45, 437, 951, 838),
        s.cross(112, 872, 385, 0.53),
        crowned(s, 51, -55, 954, 372),
    )

    yield s.finish(
        "𩐔",
        "王偏。罒の上に二本の縦画。左右の払い、下は韭",
        s.part("珠", 26327, 35, 74, 293, 796, keep=(1,)),
        *twin(s, 298, 686, 960, 836),
        s.part("罒", 31772, 347, 487, 920, 663),
        ink(drop(s, 323, 289, 501, 421), 5, 3),
        s.cross(395, 626, 414, 0.46),
        ink(s.stroke("㇒", 314, 211, 593, 443), 10, 5),
        s.cross(718, 940, 415, 0.46),
        ink(s.stroke("㇒", 758, 318, 915, 441), 7, 5),
        ink(s.stroke("㇏", 655, 247, 965, 456), 10, 5),
        s.part("韭", 43817, 307, -55, 925, 284),
    )

    yield s.finish(
        "𩐘",
        "元の縦曲げの中に音",
        s.cross(64, 396, 695, 0.62),
        s.cross(42, 427, 474, 0.63),
        s.stroke("㇓", 38, -78, 259, 498),
        ink(s.stroke("㇟", 327, -53, 957, 498), 8, 3),
        s.part("音", 43826, 455, 67, 909, 837),
    )
    yield s.finish(
        "𩑍",
        "頁を左に、二本の縦を提と縦曲げで分ける",
        s.part("頁", 43856, 35, -70, 521, 800),
        s.upright(579, 129, 755),
        slope(s, 496, 64, 753, 214),
        s.stroke("㇟", 741, -56, 963, 837),
    )
    yield s.finish(
        "𩒘",
        "横を交わる厶に左払いと縦のはね、右に頁",
        s.upright(215, 657, 847),
        s.cross(51, 450, 671, 0.52),
        ink(s.stroke("㇒", 74, 422, 276, 706), 9, 4),
        slope(s, 64, 399, 413, 494),
        drop(s, 331, 352, 465, 557),
        s.stroke("㇓", 39, -76, 235, 439),
        s.upright(267, 74, 482),
        slope(s, 215, -20, 449, 164),
        page(s, 417),
    )
    yield s.finish(
        "𩓃",
        "屋根を払った厂に古と頁",
        ink(s.stroke("㇓", 28, -72, 176, 765), 9, 4),
        cap(s, 109, 454, 834),
        s.upright(274, 324, 712),
        s.cross(135, 471, 530, 0.5),
        mouth(s, 197, 4, 440, 367),
        page(s, 437),
    )
    yield s.finish(
        "𩓕",
        "短い払いと二つの横、下の木に縦を通し右に頁",
        cap(s, 51, 454, 819),
        *[s.cross(51, 454, y, 0.5) for y in (559, 449, 323)],
        s.upright(212, -77, 835),
        s.stroke("㇒", 27, 10, 252, 354),
        drop(s, 262, 95, 448, 303),
        page(s, 425),
    )
    for k, ch in enumerate("𩓣𩔻"):
        yield s.finish(
            ch,
            "彡の下に咅、右は頁" if k else "彡の下に立の底を上げて右に頁",
            ink(s.part("彡", 17356, 43, 451 if k else 408, 458, 831), 6, 4),
            *(
                [s.part("咅", 12129, 55, -72, 461, 454)]
                if k
                else rising(s, 61, -40, 461, 426)
            ),
            page(s, 426),
        )
    for k, ch in enumerate("𩔟𩕅"):
        yield s.finish(
            ch,
            "广と金偏に頁" if k else "厂と金偏に頁",
            s.part("厂", 11750, 25, -71, 491, 766 if k else 818),
            *([s.upright(242, 695, 842)] if k else []),
            s.part("銀", 41517, 149, -23, 482, 671 if k else 703, keep=(0, 1, 5, 6)),
            page(s, 463),
        )
    yield s.finish(
        "𩕂",
        "頁に横画、下は彼と又",
        s.part("頁", 43856, 69, 384, 939, 834),
        s.cross(44, 950, 338, 0.57),
        s.part("彼", 17401, 42, -73, 641, 320),
        again(s, 599, -72, 954, 318),
    )
    yield s.finish(
        "𩕒",
        "二本の木の間に交差した画を二組置き、右は頁",
        *[
            ink(s.part("村", 20772, x, -71, x + 176, 826, keep=(2,)), 5, 2)
            for x in (30, 383)
        ],
        *[ink(p, 6, 1) for p in crosses(s, 207, 17, 357, 766)],
        ink(page(s, 567), 4, 0),
    )


def steps(s, x, b, r, t):
    w = r - x
    y = (t - b) // 2 + b
    if t - b < 700:
        return fit(collect(steps(s, x, -76, r, t)), x, b, r, t)
    return [
        s.upright(x + w // 2, y + 160, t),
        s.upright(x + 88, y + 167, t - 51),
        s.cross(x + w // 2 + 21, r - 34, t - 80, 0.45),
        s.cross(x, r, y + 170, 0.48),
        *[
            s.cross(x + v, y2, y1, 0.38)
            for v, y2 in ((0, x + w // 2 - 16), (w // 2 + 42, r))
            for y1 in (y - 48, y + 98)
        ],
        s.cross(x, r, y + 24, 0.39),
        ink(s.stroke("㇒", x, b + 78, x + 135, y - 73), 6, 4),
        s.stroke("㇚", x + 101, b + 187, x + w // 2 + 31, y - 72),
        ink(s.stroke("㇒", x, b, r, y - 80), 5, 5),
    ]


def groups(s):
    yield s.finish(
        "𩕘",
        "止の上部、五本の横に少、右は頁",
        *steps(s, 48, -78, 490, 837),
        page(s, 449),
    )
    yield s.finish(
        "𩕠",
        "咸の下に火、右は頁",
        *[
            remap(p, lambda x, y: (x, y - 313 if x < 130 and y < 515 else y))
            if i == 2
            else p
            for i, p in enumerate(s.part("咸", 12203, 33, 237, 510, 834))
        ],
        coal(s, 103, -59, 464, 211),
        page(s, 477),
    )
    yield s.finish(
        "𩕣",
        "出と放の右に頁",
        s.part("出", 11127, 89, 466, 430, 842),
        s.part("放", 19911, 38, -62, 463, 442),
        page(s, 471),
    )
    yield s.finish(
        "𩕴",
        "六の下、三と三で縦を囲み冋を置き右は頁",
        s.part("六", 10916, 35, 576, 525, 839),
        s.upright(249, 343, 609),
        *[s.cross(x, x + 158, y, 0.4) for x in (53, 343) for y in (381, 483)],
        s.part("冋", 10956, 66, -59, 473, 337),
        page(s, 469),
    )
    for k, ch in enumerate("𩕵𩕸"):
        yield s.finish(
            ch,
            "卝の下に干と横画の言、右は頁" if k else "出と人、横画を重ねた言に頁",
            *(
                [
                    *paired(s, 40, 489, 652, 832),
                    s.cross(81, 455, 547, 0.47),
                    s.cross(54, 477, 434, 0.48),
                    s.upright(231, 380, 577),
                ]
                if k
                else [
                    s.part("出", 11127, 81, 499, 460, 838),
                    shelter(s, 251, 481, 38, 483),
                ]
            ),
            word(s, 337 if k else 297, 55, -74, 456),
            page(s, 451),
        )
    yield s.finish(
        "𩕾",
        "罒の下は厂、内に罒と大、右は頁",
        s.part("罒", 31772, 86, 624, 480, 827),
        s.part("厂", 11750, 29, -75, 506, 612),
        s.part("罒", 31772, 174, 272, 498, 516),
        branches(s, 129, -61, 465, 252),
        page(s, 467),
    )
    yield s.finish(
        "𩖓",
        "少に五本の横、頁の下に卑",
        *steps(s, 38, 290, 484, 837),
        s.part("頁", 43856, 472, 274, 961, 829),
        s.part("卑", 58847, 55, -77, 960, 284, variant=0),
    )


def breezes(s):
    yield s.finish(
        "𩖝",
        "風の中に勿の右だけを残す",
        wind(s),
        ink(s.part("勹", 11526, 525, 156, 942, 832), 8, 3),
        ink(s.stroke("㇒", 537, 223, 807, 681), 11, 5),
    )
    yield s.finish(
        "𩖩",
        "風の中の冂に又の交差",
        wind(s),
        s.part("冂", 10946, 572, 152, 951, 805),
        ink(s.stroke("㇒", 651, 268, 835, 632), 8, 4),
        s.cross(656, 826, 594, 0.4),
        ink(drop(s, 670, 251, 849, 539), 7, 6),
    )
    (inside,) = s.part("內", 10902, 551, 155, 950, 830)
    inside[:3] = [inside[0], line(657, 770), line(713, 770)]
    inside[3] = curve((715, 735), (717, 687), (722, 651))
    inside[10:18] = [
        line(706, 624),
        curve((701, 522), (674, 421), (620, 349)),
        line(632, 338),
        curve((696, 398), (729, 486), (743, 554)),
        curve((762, 468), (799, 391), (843, 340)),
        curve((849, 357), (856, 373), (866, 383)),
        line(866, 395),
        curve((811, 451), (772, 548), (760, 624)),
    ]
    inside[30:32] = [line(758, 651), curve((751, 704), (745, 742), (742, 764))]
    yield s.finish(
        "𩖯",
        "風の中に內。上の横画から右へ払う",
        wind(s),
        inside,
    )
    yield s.finish(
        "𩖴",
        "風の囲みに卯",
        wind(s),
        ink(s.part("卯", 11718, 557, 155, 954, 832), 2, 2),
    )
    yield s.finish(
        "𩖾",
        "風の中に尸と二",
        wind(s),
        s.part("尸", 15778, 551, 250, 958, 833),
        s.cross(652, 934, 396, 0.54),
        s.cross(619, 963, 234, 0.56),
    )
    for key, g, t in (
        ("𩗆", "休", 832),
        ("𩗈", "多", 820),
        ("𩗢", "汞", 812),
        ("𩗨", "知", 827),
    ):
        part = ink(
            s.part(
                g,
                {"休": 9898, "多": 14035, "汞": 22985, "知": 28145}[g],
                555,
                146,
                960,
                t,
            ),
            7 if g == "多" else 4,
            4 if g == "多" else 1,
        )
        if g == "知":
            part[0] = remap(part[0], lambda x, y: (x - round((x - 553) * 0.096), y))
        elif g == "休":
            part[0][5:7] = shift(part[0][5:7], 19, 0)
        elif g == "汞":
            part[2] = shift(part[2], -7, -4)
        yield s.finish(key, "風の中に" + g, wind(s), part)
    low, *top = s.part("卑", 58847, 539, 110, 965, 835, variant=0)
    top[1][9:11] = shift(top[1][9:11], -12, 17)
    yield s.finish(
        "𩗫",
        "風の中に払いの続く卑",
        wind(s),
        low,
        ink(top, 3, 1),
    )
    yield s.finish(
        "𩗉",
        "風の中に乂と木",
        wind(s),
        *cross_piece(s, 556, 540, 938, 827),
        ink(s.part("木", 20718, 548, 142, 952, 558), 5, 2),
    )
    yield s.finish(
        "𩗠",
        "風の中に亜、下の横を除く",
        wind(s),
        s.cross(578, 956, 766, 0.52),
        *[s.upright(x, 556, 795) for x in (678, 815)],
        *[s.upright(x, 149, 364) for x in (678, 815)],
        s.post(568, 316, 615, 49),
        s.bend(831, 898, 321, 620, 49),
        *[solid(606, y, 718, y + 25) for y in (349, 570)],
        solid(842, 350, 929, 376),
    )


def draw(original):
    s = Drawing(original)
    yield from open_book(s)
    yield from groups(s)
    yield from breezes(s)

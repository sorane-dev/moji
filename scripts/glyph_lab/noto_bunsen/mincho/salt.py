"""Bird, salt and deer families."""

from .alternates import END, line, shift, start
from .brine import panel, salt_boxes
from .canes import cane
from .crossed_hands import again, mu
from .farms import plot
from .forests import work
from .fragments import fit, solid
from .hollows import good
from .jade import bar
from .lips import drop
from .partners import people
from .platters import dish
from .rails import hood
from .relics import weapon
from .singles import Drawing, ink
from .skeins import out, paired_people
from .sprouts import shelter
from .strides import veil
from .torches import coal
from .walking import high, tight
from .waterfowl import fowl, tail


def war(s):
    a, p = s.part("戈", 18525)
    # The shorter crossbar just reaches the side of 雀.
    p = p[:13] + [line(213, 549), line(226, 520)] + p[15:]
    return [
        ink(fit([a], 467, 655, 577, 807), 4, 4),
        ink(fit([p], 333, -75, 611, 833), 7, 4),
    ]


def inner(s):
    p, *c = s.glyph("爾", 25662)
    return fit([[start(465, 740)] + p[3:38] + [END], *c], 26, -77, 533, 646)


def wings(s):
    yield s.finish(
        "𪆿",
        "亠と二点、厂の中に三横と口、右は鳥",
        bar(s, 48, 688, 506, 836),
        drop(s, 117, 524, 222, 664),
        ink(s.stroke("㇒", 291, 519, 421, 663), 5, 6),
        s.part("厂", 11750, 32, -75, 532, 577),
        s.cross(146, 481, 395, 0.51),
        s.cross(119, 498, 295, 0.50),
        s.cross(146, 481, 193, 0.49),
        *tight(s, 148, -72, 476, 137),
        fowl(s, 510),
    )
    yield s.finish(
        "𪇂",
        "士と冖、火を殳に並べ下に鳥",
        s.part("士", 13958, 62, 662, 515, 842),
        veil(s, 42, 471, 552, 654),
        coal(s, 83, 389, 474, 533),
        fit(weapon(s), 517, 436, 953, 818),
        tail(s, 435),
    )
    yield s.finish(
        "𪇲",
        "雀の横に戈と鳥",
        s.part("雀", 43188, 37, -66, 339, 819),
        *war(s),
        fowl(s, 625),
    )
    yield s.finish(
        "𪇺",
        "黍の右に刀の払いと鳥",
        s.part("黍", 46935, 31, -78, 484, 832),
        s.part("勹", 11526, 494, 500, 928, 828),
        ink(s.stroke("㇒", 535, 458, 768, 762), 7, 4),
        fit(fowl(s), 471, -77, 963, 487),
    )
    yield s.finish(
        "𪇿",
        "厂の左に短い縦と払い、中に亻と隹、下に鳥",
        s.part("厂", 11750, 150, 323, 954, 836),
        s.post(75, 650, 793, 58, True),
        solid(78, 648, 251, 677),
        solid(29, 539, 269, 569),
        ink(s.stroke("㇓", 42, 328, 173, 554), 8, 4),
        s.part("應", 18403, 311, 429, 942, 752, keep=(4, 5, 6, 7, 8)),
        tail(s, 409, 119, 942),
    )
    yield s.finish(
        "𪈅",
        "竹冠、左は勹と幸、右に鳥",
        cane(s, 592),
        fit([hood(s, 27, -38)], 54, -74, 495, 634),
        good(s, 48, 17, 391, 481),
        fit(fowl(s), 486, -73, 974, 646),
    )
    yield s.finish(
        "𪈍",
        "人と否、酉の右に鳥",
        shelter(s, 600, 838, 28, 537),
        s.part("否", 11984, 49, 368, 518, 637),
        s.part("酉", 40961, 42, -78, 538, 382),
        fowl(s, 519),
    )
    yield s.finish(
        "𪈓",
        "左は竹の下に幸と人、右に鳥",
        fit(cane(s), 38, 562, 498, 838),
        good(s, 34, -79, 353, 577),
        s.part("人", 9779, 307, -44, 540, 631),
        fowl(s, 524),
    )
    yield s.finish(
        "𪈕",
        "人の下に爾、右に鳥",
        shelter(s, 603, 837, 38, 543),
        inner(s),
        fowl(s, 532),
    )
    yield s.finish(
        "𪈵",
        "勹の中に二段の个、右に鳥",
        fit([hood(s, 85, 0)], 31, -78, 569, 824),
        *[
            people(s, x, y, x + 118, y + 133)
            for x in (72, 205, 336)
            for y in (189, 448)
        ],
        *[
            s.upright(x, y, x2, 46)
            for x in (107, 237, 370)
            for y, x2 in ((60, 170), (342, 432))
        ],
        fowl(s, 551),
    )
    yield s.finish(
        "𪈷",
        "亠と口、日と下に続く二縦、右に攴と鳥",
        bar(s, 24, 741, 421, 839),
        *tight(s, 86, 604, 382, 733),
        *high(s, 64, 373, 396, 596),
        *[s.upright(x, 257, 434, 48) for x in (118, 283)],
        s.cross(52, 403, 207, 0.41),
        s.cross(29, 409, 92, 0.48),
        s.upright(198, -70, 230, 54),
        s.upright(453, 454, 835, 50),
        s.cross(483, 586, 658, 0.37),
        again(s, 384, -53, 577, 504),
        fowl(s, 596),
    )
    yield s.finish(
        "𪉀",
        "五つの田を鳥と三段に置く",
        *[plot(s, x, y, x + 362, y + 257) for x in (94, 530) for y in (-68, 581)],
        plot(s, 95, 238, 456, 538),
        fit(fowl(s), 479, 193, 935, 569),
    )


def salt(s, r=479):
    return s.part("䴜", 9342, 60, -71, r, 842, keep=(0, 1, 2, 3, 9, 10, 11))


def formed_salt(s):
    a, p = s.glyph("差", 16679)
    return fit([shift(a, 0, 11), p[:15] + p[32:]], 48, 211, 957, 841)


def brine(s):
    yield s.finish(
        "𪉡",
        "鹵と𠂉、下を横でつなぐ几",
        salt(s, 427),
        s.part("𠂉", 59413, 460, 560, 951, 832),
        s.part("几", 11093, 417, -79, 960, 553),
        s.cross(530, 955, 261, 0.59),
    )
    yield s.finish(
        "𪉤",
        "差の上、工の位置に鹵",
        formed_salt(s),
        s.part("鹵", 46699, 189, -74, 950, 420),
    )
    yield s.finish(
        "𪉲",
        "鹵の下に日と二横、下を十にする",
        panel(s, 153, 465, 879, 842),
        ink(s.part("日", 20195, 218, 238, 819, 441), 2, 6),
        ink(s.part("口", 11898, 248, 72, 784, 207), 2, 7),
        s.cross(87, 946, 17, 0.70),
        solid(457, -74, 521, 94),
    )
    yield s.finish(
        "𪉷",
        "鹵の下に曰と口。曰の中の横画は右端を離す。凵の底から縦画を出す",
        *salt_boxes(s, 110, 908, 417, 837, short_bar=True),
    )
    yield s.finish(
        "𪊁",
        "縦を挟む四人、下の厂に鹵",
        *paired_people(s, 92, 467, 871, 839),
        solid(453, 412, 509, 473),
        s.part("厂", 11750, 33, -71, 962, 459),
        panel(s, 232, -73, 917, 370),
    )
    marks = salt(s, 410)
    yield s.finish(
        "𪊈",
        "鹵の右、縦を挟む四人の下に左",
        marks[5:],
        ink(fit([marks[0]], 129, 246, 187, 354), 4, 2),
        ink(fit([marks[1]], 277, 278, 323, 379), 4, 2),
        ink(fit([marks[2]], 207, 78, 271, 169), 4, 2),
        ink(fit([marks[3]], 160, 447, 227, 540), 4, 2),
        ink(fit([marks[4]], 137, 102, 305, 521), 2, 3),
        *paired_people(s, 439, 448, 929, 837),
        solid(656, 389, 712, 451),
        s.cross(340, 952, 370, 0.63),
        ink(s.stroke("㇒", 376, -69, 622, 401), 7, 4),
        *work(s, 547, -37, 923, 252),
    )


def deer(s):
    return s.part("麈", 46742, 38, -75, 957, 841, keep=(0, 1, 2, 3, 4, 5, 6, 7))


def forest(s):
    for ch, c, cid in (
        ("𪊍", "巳", 16686),
        ("𪊕", "比", 22767),
        ("𪊜", "本", 20722),
        ("𪊫", "而", 32140),
        ("𪊳", "亦", 9742),
        ("𪊹", "助", 11400),
    ):
        yield s.finish(ch, f"鹿の中に{c}", deer(s), s.part(c, cid, 182, -75, 950, 218))
    yield s.finish(
        "𪊩",
        "鹿の下に三横と卄を貫く縦",
        deer(s),
        *[
            s.cross(x, r, y, 0.56)
            for x, r, y in ((192, 922, 189), (215, 945, 91), (194, 964, -17))
        ],
        s.upright(517, -82, 248),
        *[s.upright(x, -4, 136, 54) for x in (353, 725)],
    )
    yield s.finish(
        "𪊱",
        "鹿の下に交差と一に続く厶",
        deer(s),
        ink(s.part("㐅", 2451, 239, 117, 847, 247), 3, 4),
        s.cross(153, 964, 70, 0.63),
        ink(s.stroke("㇒", 132, -68, 428, 99), 5, 4),
        mu(s, 364, -61, 940, 91),
    )
    yield s.finish(
        "𪊻",
        "鹿と皿、下に八",
        deer(s),
        dish(s, 234, 176, 963, 50),
        *out(s, 152, -67, 936, 67),
    )


def draw(original):
    s = Drawing(original)
    yield from wings(s)
    yield from brine(s)
    yield from forest(s)

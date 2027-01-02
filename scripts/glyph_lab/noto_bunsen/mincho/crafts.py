"""Shortened forms, trees, tiles and other crafts."""

from .alternates import END, curve, line, remap, shift, start
from .blood import road
from .cattle import hound
from .crosses import upper
from .figures import man
from .filaments import thread
from .flutes import awning
from .forests import work
from .fragments import fit, solid
from .jugs import metal
from .lips import drop
from .moonlight import wood
from .outstretched import branches
from .partners import net, people
from .platters import eye
from .prods import knock
from .pulses import heart
from .relics import weapon
from .shells import parted
from .singles import Drawing, ink
from .sprouts import shelter
from .streams import river
from .strides import veil, walk
from .tiles import floor_tile
from .wagons import cart


def flora(s):
    a, h, p, m, n = s.glyph("蔵", 35035)
    yield s.finish(
        "𫟖",
        "蔵の左に折れ",
        a,
        h,
        p,
        m,
        n,
        s.post(44, 341, 595, 53, True),
        solid(80, 363, 163, 390),
    )
    yield s.finish(
        "𫟙",
        "行の中に吾と帀",
        *road(s, 284, 710),
        s.part("吾", 12026, 296, 323, 689, 820),
        s.part("帀", 16703, 285, -72, 723, 319),
    )
    yield s.finish(
        "𫟱",
        "金と士、下は日と寸を重ねる",
        metal(s, 392),
        s.part("士", 13958, 428, 550, 940, 835),
        s.part("日", 20195, 492, 167, 875, 512),
        s.stroke("㇚", 533, -79, 733, 498),
        s.cross(409, 964, 117, 0.55),
        drop(s, 414, 7, 509, 88),
    )


def reduced(s):
    ps = s.glyph("馬", 44660)
    yield s.finish("𫠉", "馬の下部を一に", ps[4:], s.cross(73, 742, 114, 0.64))
    yield s.finish(
        "𫠓",
        "鳥の下部を一に",
        s.part("鳥", 46081, keep=(4, 5, 6)),
        s.cross(82, 718, 87, 0.61),
    )
    ps = s.glyph("烏", 24905)
    yield s.finish(
        "𫠕",
        "广と隹の下、烏の横画を省く",
        s.part("㢈", 3714, keep=(5,)),
        s.upright(466, 714, 840),
        s.part("隹", 43176, 213, 381, 959, 674),
        fit([*ps[:4], ps[4][:21] + ps[4][27:], ps[5]], 191, -79, 967, 373),
    )
    ps = s.part("鼡", 47113, 41, -72, 574, 836)
    p = ps[3]
    ps[3] = (
        p[:14]
        + [
            curve((500, 44), (702, -64), (911, -71)),
            curve((950, -74), (977, -41), (953, -3)),
            line(960, 129),
            line(946, 133),
            curve((926, 14), (918, 6), (886, 11)),
            curve((561, 44), (489, 138), p[21][1][-1]),
        ]
        + p[22:]
    )
    yield s.finish("𫠘", "鼡の右側に由", ps, s.part("由", 26958, 622, 151, 949, 831))


def people_group(s):
    a, p = s.glyph("弖", 17200)
    yield s.finish(
        "𫢏",
        "人と弖、下の折れを底まで続ける",
        man(s, 364),
        fit(
            [p[:10] + [line(649, -25), line(725, -25)] + p[17:], a], 309, -53, 965, 804
        ),
    )
    yield s.finish(
        "𫢽",
        "人と一、並ぶ口に攵",
        man(s, 274),
        s.cross(282, 570, 661, 0.49),
        s.part("口", 11898, 296, 78, 607, 529),
        solid(404, 125, 457, 499),
        knock(s, 553),
    )
    yield s.finish(
        "𫤘",
        "払いと罒と儿",
        ink(s.stroke("㇒", 413, 673, 552, 837), 11, 4),
        *net(s, 147, 351, 899, 726),
        *parted(s, 73, -65, 966, 296),
    )
    p, h = s.part("兄", 10846, 31, -72, 499, 803)
    yield s.finish(
        "𫤜",
        "兄の曲がりの上に弟",
        p[:12] + shift(p[12:20], 450, 0) + p[20:],
        h,
        s.part("弟", 17219, 397, 41, 947, 840),
    )
    yield s.finish(
        "𫦫",
        "力と田、下に横と払い",
        s.part("力", 11384, 35, 408, 482, 829),
        s.part("田", 26957, 517, 422, 923, 791),
        s.cross(65, 952, 253, 0.71),
        s.stroke("㇓", 172, -80, 584, 421),
    )
    yield s.finish(
        "𫦿",
        "動を三つ重ねる",
        s.part("動", 11464, 157, 409, 875, 842),
        *[double(s, x) for x in (45, 511)],
    )
    p = s.stroke("㇇", 231, 256, 755, 480)
    p[1:3] = [curve((646, 387), (567, 335), (466, 296)), line(486, 272)]
    p[3] = curve((586, 314), (671, 378), p[3][1][-1])
    yield s.finish(
        "𫩧",
        "人とマの上に点、下に口",
        shelter(s, 415, 837),
        drop(s, 427, 510, 578, 611),
        p,
        drop(s, 340, 171, 563, 353),
        s.part("口", 11898, 205, -71, 824, 216),
    )
    yield s.finish(
        "𫮺",
        "宀と工と口、右に谷、下に土",
        s.part("宀", 15418, 50, 564, 438, 839),
        *work(s, 60, 506, 433, 637),
        s.part("口", 11898, 111, 230, 435, 470),
        s.part("谷", 38595, 487, 236, 961, 811),
        s.part("土", 13234, 59, -34, 966, 268),
    )
    yield s.finish(
        "𫰀",
        "幺に挟んだ車の下に大",
        thread(s, 40, 334, 317, 828),
        thread(s, 696, 334, 961, 828),
        cart(s, 315, 301, 683, 839),
        branches(s, t=263),
    )


def double(s, x):
    ps = s.part("動", 11464, x, -78, x + 451, 397)
    ps[5] = shift(ps[5], 12, 0)
    return ps


def body(s):
    a, b, p = s.glyph("南", 11687)
    yield s.finish(
        "𫵩",
        "尸と彳。目の上下の横画を延ばし、下の横画を冂と共有する",
        awning(s),
        ink(fit(walk(s), 247, -74, 437, 587), 4, 0),
        s.cross(453, 957, 509, 0.55),
        *[solid(x, 297, x + 57, 523) for x in (532, 747)],
        *[solid(546, y, 770, y + 25) for y in (376, 445)],
        ink(fit([a], 528, 183, 667, 273), 9, 2),
        fit([b], 488, -67, 859, 274),
        fit([[start(796, 542)] + p[7:25] + [END]], 410, -78, 960, 345),
    )

    yield s.finish(
        "𫺗",
        "牙に攵、下は心",
        s.part("牙", 25722, 31, 262, 479, 812),
        s.part("攵", 19897, 466, 249, 963, 837),
        heart(s, 299),
    )
    yield s.finish(
        "𫼓",
        "折れの中に手",
        s.bend(75, 833, -76, 764, 67),
        s.part("手", 18640, 47, -70, 749, 710),
    )
    yield s.finish(
        "𬂛",
        "縦を長くした横と縦の交差",
        s.cross(69, 938, 428, 0.77),
        s.upright(465, -75, 828, 70),
    )


def figure(s):
    p, *a = s.part("鬼", 45410)
    return fit([[start(422, 715)] + p[2:34] + [END], *a], 327, -76, 968, 635)


def woodwork(s):
    yield s.finish(
        "𬃺",
        "木に卜と囗、中は㕣",
        wood(s, 341),
        *upper(s, 582, 582, 954, 834),
        s.part("囗", 13116, 374, -72, 939, 637),
        *parted(s, 471, 317, 848, 541),
        s.part("口", 11898, 519, 84, 842, 303),
    )
    yield s.finish(
        "𬄒",
        "木に𠂉と田、儿に厶",
        wood(s, 335),
        ink(s.stroke("㇒", 307, 494, 451, 836), 9, 5),
        s.cross(379, 963, 675, 0.55),
        figure(s),
    )
    yield s.finish(
        "𬅒",
        "木に曲と厂、中は田と皿",
        wood(s, 289),
        s.part("曲", 20615, 337, 500, 925, 839),
        s.part("厂", 11750, 233, -72, 962, 477),
        s.part("田", 26957, 448, 146, 905, 395),
        s.part("皿", 27671, 388, -39, 959, 130),
    )
    yield s.finish(
        "𬆲",
        "左は亠と丷と冖と豕、右は殳",
        s.part("亠", 9730, 48, 703, 498, 840),
        drop(s, 117, 559, 217, 693),
        s.stroke("㇒", 286, 533, 426, 685),
        veil(s, 28, 403, 498, 602),
        s.part("豕", 38651, 82, -71, 505, 441),
        weapon(s, 488),
    )
    yield s.finish(
        "𬈘",
        "水に共と水",
        river(s, 262),
        s.part("共", 10923, 257, 392, 960, 843, keep=(2, 3)),
        s.stroke("㇒", 229, 186, 465, 409),
        s.stroke("㇏", 705, 209, 967, 409),
        s.part("水", 22927, 329, -79, 894, 352),
    )
    yield s.finish(
        "𬉘", "滂の右に攵", s.part("滂", 23930, 31, -79, 597, 834), knock(s, 566)
    )


def last(s):
    p = s.glyph("爪", 25630)[0]
    base = fit([p], 33, -76, 496, 847)[0]
    base = (
        base[:11]
        + [
            curve((318, 733), (345, 743), (369, 748)),
            curve((381, 184), (597, 23), (921, -64)),
            curve((929, -13), (949, -3), (967, 7)),
            line(967, 18),
            curve((518, 101), (420, 290), (407, 762)),
        ]
        + base[16:]
    )
    frame, *inside = s.part("周", 61737, 469, 107, 952, 799, variant=0)
    frame = (
        frame[:2]
        + [
            curve((515, 441), (511, 333), (480, 229)),
            line(498, 213),
            curve((562, 335), (571, 435), (571, 539)),
        ]
        + frame[5:]
    )
    yield s.finish(
        "𬋬",
        "爪の右に周。上の二横を縦画が貫き、口から離れる",
        base,
        frame,
        *inside,
    )
    yield s.finish("𬌩", "犬偏と点", hound(s, 678), drop(s, 702, 170, 922, 571))
    yield s.finish(
        "𬌼",
        "犬偏に刀と男",
        hound(s, 349),
        s.part("刀", 11138, 368, 551, 909, 825),
        s.part("男", 26964, 347, -73, 964, 570),
    )
    for ch, c, cid in (("𬎮", "重", 41264), ("𬎰", "與", 33203)):
        yield s.finish(
            ch,
            f"瓦の曲がりの上に{c}",
            *floor_tile(s),
            ink(s.part(c, cid, 455, 100, 945, 831), 6, 2)
            if c == "與"
            else s.part(c, cid, 449, 102, 944, 828),
        )
    p, a, b = s.glyph("肀", 32381)
    yield s.finish(
        "𬎾",
        "肀の右下に点。下は月の中を縦画が貫く",
        *[
            remap(v, lambda x, y: (x, 366 + round((y - 325) * 0.91) if y >= 325 else y))
            for v in (p, a, b)
        ],
        ink(drop(s, 834, 338, 940, 446), 13, 8),
        s.part("罥", 31801, 172, -77, 850, 335, keep=(6, 7, 8)),
    )
    yield s.finish(
        "𬑨",
        "目に大、縦を挟んで人を四つ",
        eye(s, 48, -36, 301, 753),
        s.part("大", 14054, 323, -76, 964, 398),
        s.cross(318, 973, 692, 0.57),
        s.upright(599, 315, 841),
        *[people(s, x, y, x + 207, y + 157) for x in (349, 698) for y in (309, 495)],
    )


def draw(original):
    s = Drawing(original)
    yield from flora(s)
    yield from reduced(s)
    yield from people_group(s)
    yield from body(s)
    yield from woodwork(s)
    yield from last(s)

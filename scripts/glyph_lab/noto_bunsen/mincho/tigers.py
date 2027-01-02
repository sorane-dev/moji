"""Extended legs of 虎 and 處, insect variants."""

from .alternates import shift
from .chambers import paired
from .effort import horn
from .filaments import thread
from .fragments import solid
from .leaves import leaf
from .linens import cloth_part
from .lips import drop
from .mansions import tiger
from .mouths import mouth
from .partners import net
from .platters import dish
from .silk import cord
from .singles import Drawing, ink
from .strides import beard, veil
from .sunshine import sun


def stride(s, r=530):
    a, *p = s.part("虎", 35723, 41, -72, r, 833)
    return [*p, a[:3] + shift(a[3:11], 961 - r, 0) + a[11:]]


def bug(s, r=456):
    return s.part("蛣", 35959, 34, -61, r, 827, keep=(0, 1, 2))


def left(s, r, drop=False):
    a, h = tiger(s, 35, r, 837, 393)
    return [
        a,
        h,
        ink(s.stroke("㇓", 98, -69, r - 99, 338), 13, 5)
        if drop
        else s.upright(205, -76, 353, 60),
        ink(
            s.stroke("㇔", 213 if drop else 237, -7 if drop else 76, r - 30, 223), 6, 5
        ),
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧆗",
        "草冠の下に鹵二つと皿",
        *leaf(s, 674),
        *[s.part("鹵", 46699, x, 154, x + 395, 655) for x in (82, 534)],
        dish(s, 139),
    )
    yield s.finish(
        "𧆘",
        "草冠の下の囲いに九つの木",
        *leaf(s, 680),
        s.part("囗", 13116, 108, -78, 920, 651),
        *[
            ink(s.part("木", 20718, x, y, x + 181, y + 154), 7, 6)
            for x in (194, 405, 616)
            for y in (43, 231, 419)
        ],
    )
    yield s.finish(
        "𧆙",
        "草冠の下で莫と韭に口と糸を並べる。韭の底は右上がり",
        *leaf(s, 692),
        *paired(s, 66, 536, 593, 673),
        ink(sun(s, 399, 568, 126, 509), 4, 5),
        s.cross(55, 551, 338, 0.43),
        ink(s.stroke("㇒", 42, 207, 315, 382), 10, 4),
        ink(s.stroke("㇏", 345, 231, 552, 355), 7, 5),
        ink(s.part("籤", 30334, 72, -68, 522, 220, keep=(1,)), 2, 0),
        ink(mouth(s, 590, 437, 949, 659), 2, 4),
        ink(cord(s, 571, -59, 968, 406), 6, 4),
    )

    yield s.finish(
        "𧆝",
        "虍の内の縦を左に払いと交差",
        *tiger(s, 42, 955, 837, 373),
        s.upright(298, -11, 335),
        s.stroke("㇀", 179, -54, 622, 65),
        ink(s.stroke("㇒", 647, 125, 911, 325), 11, 6),
        ink(s.stroke("㇏", 502, -57, 958, 326), 7, 4),
    )
    p = s.part("几", 11093, 37, -68, 607, 815)[0]
    yield s.finish(
        "𧆡",
        "几の曲がりの内に虎",
        p[:9] + shift(p[9:17], 351, 0) + p[17:],
        s.part("虎", 35723, 456, 48, 893, 834),
    )
    yield s.finish(
        "𧆪",
        "虍の内の八の下に丂",
        *tiger(s, 38, 956, 839, 483),
        ink(s.part("兀", 10840, 217, 258, 951, 453), 4, 5),
        ink(s.part("丂", 9513, 219, -67, 958, 225), 3, 4),
    )
    yield s.finish(
        "𧆬",
        "虎の脚を延ばし九を入れる",
        *tiger(s, 43, 594, 837, 354),
        s.part("虎", 35723, 110, -77, 353, 323, keep=(1,)),
        s.stroke("㇟", 410, -50, 961, 326),
        s.part("九", 9638, 555, 108, 950, 585),
    )
    yield s.finish(
        "𧆽",
        "虎の脚を延ばし白を入れる",
        *stride(s),
        ink(s.part("白", 27572, 562, 102, 885, 830), 3, 2),
    )
    yield s.finish(
        "𧇅",
        "虎の脚を延ばし冖と日を入れる",
        *stride(s),
        veil(s, 535, 626, 954, 804),
        sun(s, 97, 607, 603, 885),
    )
    yield s.finish(
        "𧇈",
        "䖍の下の払いを延ばして且を入れる",
        s.part("䖍", 7311, 40, -73, 516, 838, keep=(2, 3)),
        s.part("處", 35739, 136, -63, 956, 335, keep=(2, 3)),
        s.part("且", 9541, 522, 52, 962, 797),
    )
    yield s.finish(
        "𧇏",
        "虍の下に三つの曲がりと凷",
        *tiger(s, 47, 962, 832, 442),
        s.cross(237, 939, 299, 0.77),
        *[ink(s.stroke("㇛", x, 213, x + 137, 414), 7, 5) for x in (303, 473, 656)],
        s.part("凷", 11121, 265, -63, 900, 182),
    )
    for ch, label in (("𧇡", "古"), ("𧇤", "白")):
        p = s.part("處", 35739, 37, -70, 613, 838)
        p[3] = p[3][:9] + shift(p[3][9:13], 352, 0) + p[3][13:]
        q = (
            s.part("古", 11899, 633, 64, 957, 835)
            if ch == "𧇡"
            else s.part("白", 27572, 665, 72, 918, 836)
        )
        yield s.finish(ch, "處の脚を延ばし" + label + "を入れる", p, q)
    yield s.finish(
        "𧇰",
        "虎の脚を延ばし忽を入れる",
        *stride(s, 481),
        s.part("忽", 17611, 461, 61, 952, 829),
    )
    yield s.finish(
        "𧈀",
        "虍の内に罒と巫",
        *tiger(s, 38, 951, 833, 496),
        *net(s, 268, 279, 883, 467),
        ink(s.part("巫", 16676, 205, -45, 950, 264), 3, 3),
    )
    yield s.finish(
        "𧈋",
        "虎の脚を延ばし菟を入れる",
        *stride(s, 435),
        *paired(s, 449, 962, 626, 833),
        s.part("兔", 10870, 459, 74, 934, 605),
    )
    yield s.finish(
        "𧈌",
        "叀と殳の下に虎",
        s.part("叀", 11843, 51, 435, 504, 840),
        s.part("殳", 22694, 524, 462, 948, 827),
        ink(s.part("虎", 35723, 55, -64, 955, 424), 2, 4),
    )
    yield s.finish(
        "𧈎",
        "虍の内に人を入れ革と彡を並べる",
        *left(s, 405, True),
        s.part("革", 43580, 416, -76, 713, 827),
        beard(s, 695),
    )
    yield s.finish(
        "𧈒",
        "虍の内に巾を入れ小と兔を並べる",
        *tiger(s, 38, 457, 829, 380),
        cloth_part(s, 347, 159, 412),
        s.part("小", 15709, 467, 550, 956, 840),
        s.part("兔", 10870, 419, -60, 956, 526),
    )
    yield s.finish(
        "𧈓",
        "虍の内に卜を入れ革と攵を並べる",
        *left(s, 402),
        s.part("革", 43580, 414, -78, 681, 833),
        s.part("攵", 19897, 693, -68, 966, 823),
    )
    yield s.finish(
        "𧈘",
        "虍の内に角頭と丷を入れた囲いと灬と日",
        *tiger(s, 39, 958, 837, 531),
        horn(s, 232, 364, 731, 503),
        mouth(s, 304, 239, 843, 415),
        solid(553, 259, 603, 398),
        drop(s, 400, 287, 496, 361),
        ink(s.stroke("㇒", 666, 287, 743, 362), 7, 4),
        s.part("灬", 24714, 221, 109, 949, 223),
        sun(s, -76, 97, 325, 831),
    )
    yield s.finish(
        "𧈠",
        "左の頭の内に虫",
        s.cross(45, 958, 603),
        s.stroke("㇒", 42, 153, 511, 834),
        s.part("虫", 35789, 200, -76, 948, 552),
    )
    yield s.finish(
        "𧉋",
        "虫偏に横画と山",
        bug(s, 418),
        s.cross(422, 966, 718),
        s.part("山", 15875, 462, -65, 930, 603),
    )
    yield s.finish(
        "𧉛",
        "虫偏に横画と幺",
        bug(s, 418),
        s.cross(412, 956, 714),
        thread(s, 427, -64, 955, 719),
    )
    yield s.finish(
        "𧊝",
        "草冠の下の左の頭の内に虫",
        *leaf(s, 601),
        s.cross(47, 956, 423),
        ink(s.stroke("㇒", 42, 180, 493, 607), 4, 3),
        s.part("虫", 35789, 170, -76, 947, 386),
    )
    yield s.finish(
        "𧊨",
        "虫偏に冂の内外にわたる四横画",
        bug(s, 404),
        s.part("冂", 10946, 463, -71, 919, 805),
        *[s.cross(x, x + 225, y, 0.63) for x in (381, 746) for y in (235, 474)],
    )
    yield s.finish(
        "𧋚",
        "二人の横に厂と䖝",
        *[
            ink(s.part("从", 9805, 38, y, 371, y + 442, keep=(1,)), 7, 3)
            for y in (-67, 378)
        ],
        s.part("厂", 11750, 324, -69, 968, 812),
        s.part("䖝", 7330, 469, -63, 951, 690),
    )
    yield s.finish(
        "𧋜",
        "曲がりの下に虫二つ",
        s.part("⺄", 1360, 336, -72, 971, 818),
        bug(s, 394),
        s.part("虫", 35789, 408, -79, 748, 658),
    )
    yield s.finish(
        "𧋳",
        "工と丮の下に虫",
        s.part("巧", 16669, 42, 361, 408, 797, keep=(0,)),
        s.part("⺄", 1360, 378, 368, 961, 833),
        s.cross(366, 739, 644, 0.62),
        s.cross(355, 752, 518, 0.62),
        ink(s.stroke("㇓", 337, 341, 599, 787), 10, 4),
        s.part("虫", 35789, 52, -78, 917, 320),
    )
    yield s.finish(
        "𧌧",
        "虫偏に虍の内に丁",
        bug(s, 409),
        *tiger(s, 366, 951, 834, 331),
        s.part("丁", 9512, 516, -74, 944, 294),
    )

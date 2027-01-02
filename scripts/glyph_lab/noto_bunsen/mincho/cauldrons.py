"""Hair, opposing gates, wine and tripods."""

from .boars import parade
from .chambers import paired
from .crossed_hands import again
from .forests import work
from .fragments import solid
from .heights import hair
from .lips import drop
from .outstretched import broad
from .partners import net
from .singles import Drawing, ink
from .soils import cap
from .strides import beard, veil
from .wagons import split
from .walking import tight


def locks(s):
    yield s.finish(
        "𩯸",
        "髟、四人を縦で分けて下に左",
        hair(s, 540),
        cap(s, 116, 843, 556),
        s.upright(474, 212, 487),
        *parade(s, 138, 214, 872, 437, 43),
        s.cross(77, 950, 161, 0.67),
        ink(s.stroke("㇒", 40, -74, 332, 189), 6, 3),
        *work(s, 238, -44, 944, 91),
    )
    yield s.finish(
        "𩯻",
        "髟と内の下に二つの耳",
        hair(s, 492),
        s.part("𠔿", 59492, 183, 269, 855, 481),
        s.part("聑", 32277, 36, -75, 970, 262),
    )
    yield s.finish(
        "𩯾",
        "髟と二つの日、下に厂と缶",
        hair(s, 518),
        *[s.part("日", 20195, x, 288, x + 313, 510) for x in (158, 555)],
        s.part("厒", 11769, 55, -78, 956, 278),
    )
    yield s.finish(
        "𩰅",
        "髟と二つに分かれた草冠、下に臧",
        hair(s, 561),
        *paired(s, 70, 952, 426, 563),
        s.part("臧", 33145, 42, -71, 968, 458),
    )
    yield s.finish(
        "𩰇",
        "髟、首の右に大と支",
        hair(s, 528),
        s.part("首", 44610, 49, -75, 456, 518),
        broad(s, 181, 482, 978, 518),
        s.part("支", 19889, 443, -74, 958, 251),
    )


def gates(s):
    return s.part("鬧", 45363, 72, -78, 944, 837, keep=(0, 1, 4, 5))


def pin(s):
    return [
        s.part("賓", 58892, 163, -48, 774, 487, keep=(0, 1, 2, 3, 4, 5, 6), variant=0)
    ]


def fronts(s):
    yield s.finish(
        "𩰊",
        "王の右に長い縦",
        s.part("王", 26218, 228, 481, 597, 816),
        s.upright(664, -81, 840),
    )
    yield s.finish(
        "𩰋",
        "長い縦の右に王",
        s.upright(283, -81, 840),
        s.part("王", 26218, 393, 481, 762, 816),
    )
    yield s.finish(
        "𩰎", "鬥の中に戈", gates(s), s.part("戈", 18525, 187, -29, 739, 481)
    )
    yield s.finish("𩰒", "鬥の中に豆", gates(s), s.part("豆", 38628, 180, 16, 799, 473))
    yield s.finish("𩰗", "鬥に賓の下の部分", gates(s), *pin(s))
    yield s.finish(
        "𩰙", "鬥の中に合と羽", gates(s), s.part("翕", 32017, 175, -62, 792, 494)
    )
    yield s.finish(
        "𩰝",
        "鬥に宀と賓の下を組み合わせる",
        gates(s),
        s.part("賓", 58892, 166, -42, 787, 503, variant=0),
    )
    yield s.finish(
        "𩰟", "鬥の中に豕を二つと火", gates(s), s.part("燹", 25522, 163, -45, 753, 480)
    )


def cap_above(s, b):
    return [
        cap(s, 81, 860, 834),
        ink(s.stroke("㇒", 57, b, 225, 778), 19, 8),
        drop(s, 424, b + 10, 568, 768),
        drop(s, 707, b + 17, 923, 775),
    ]


def wine(s, x, b, r, t):
    y = b + (t - b) * 4 // 10
    w = r - x
    h = t - y - 56
    m = x + w // 2
    a = y + 58 + h // 2
    return [
        s.part("鬯", 45379, x, y, r, t, keep=(4,)),
        ink(s.part("鬯", 45379, x + 28, b, r - 4, y - 6, keep=(6,)), 4, 3),
        ink(s.part("鬯", 45379, x + 89, y + 81, r - 100, t - 12, keep=(5,)), 3, 2),
        drop(s, m - 66, t - h * 24 // 100, m + 11, t - 7),
        drop(
            s, m - 24, y + 70 + (15 if h > 320 else 0), m + 50, y + 58 + h * 26 // 100
        ),
        drop(s, x + 87, a - h // 12, x + 145, a + h // 7),
        drop(s, r - 136, a - h // 17, r - 82, a + h // 8),
    ]


def high_roof(s):
    return [
        cap(s, 129, 853, 841),
        ink(s.stroke("㇒", 30, 566, 214, 767), 17, 8),
        drop(s, 411, 642, 548, 769),
        drop(s, 694, 625, 952, 783),
        s.bend(164, 803, 483, 642),
        solid(154, 510, 846, 538),
        ink(s.stroke("㇓", 42, -74, 207, 659), 19, 5),
    ]


def fragrant(s):
    yield s.finish(
        "𩰢",
        "鬯と吏",
        *wine(s, 46, -22, 457, 817),
        s.part("吏", 11951, 470, -74, 965, 836),
    )
    yield s.finish(
        "𩰣",
        "爫に冖、下は鬯と又",
        *cap_above(s, 640),
        veil(s, 50, 489, 951, 657),
        *wine(s, 127, -58, 558, 568),
        again(s, 563, -68, 950, 490),
    )
    yield s.finish(
        "𩰥",
        "爫に罒、下は鬯と又",
        *cap_above(s, 676),
        *net(s, 109, 503, 901, 663),
        *wine(s, 59, -57, 537, 487),
        again(s, 532, -64, 963, 444),
    )
    yield s.finish(
        "𩰦",
        "木と罒の下に鬯と又",
        s.part("木", 20718, 51, 565, 960, 838),
        *net(s, 128, 421, 875, 584),
        *wine(s, 80, -56, 552, 404),
        again(s, 551, -65, 954, 377),
    )
    yield s.finish(
        "𩰧",
        "木と罒の左を下に払い、内に鬯と右の彡",
        s.part("木", 20718, 45, 576, 699, 844),
        *net(s, 107, 398, 676, 577),
        ink(s.stroke("㇓", 19, -76, 169, 454), 7, 4),
        *wine(s, 188, -63, 652, 379),
        beard(s, 653, 802),
    )
    yield s.finish(
        "𩰨",
        "爫の下に尸、その中は口と鬯と寸",
        *high_roof(s),
        *tight(s, 240, 343, 594, 483),
        *wine(s, 207, -52, 588, 338),
        s.part("寸", 15671, 608, -77, 971, 459),
    )
    yield s.finish(
        "𩰪",
        "臼の中に缶、冖の下に鬯と彡",
        *split(s, 129, 455, 891, 836),
        s.part("缶", 31707, 302, 519, 726, 842),
        veil(s, 48, 340, 956, 511),
        *wine(s, 123, -62, 552, 413),
        beard(s, 552, 418),
    )


def pot(s, t=494, x=64, r=947):
    return s.part("鬻", 45407, x, -77, r, t, keep=(1, 4, 5, 6, 7, 8))


def twin_bows(s, x=321, r=708):
    return [
        s.part("鬻", 45407, a, 461, b, 818, keep=(2,)) for a, b in ((55, x), (r, 941))
    ]


def vessels(s):
    yield s.finish(
        "𩰬",
        "鬲の上部に口と㐄",
        s.cross(47, 957, 744, 0.75),
        s.part("口", 11898, 133, 425, 460, 681),
        s.part("㐄", 2450, 482, 404, 958, 726),
        s.part("鬲", 45386, 105, -75, 912, 394, keep=(1, 2)),
    )
    yield s.finish(
        "𩱁",
        "二点の下に三横の大と鬲",
        s.part("䒑", 7005, 89, 660, 933, 842),
        s.upright(470, 497, 693),
        s.cross(191, 815, 572, 0.63),
        s.cross(55, 951, 485, 0.67),
        ink(s.stroke("㇒", 42, 299, 329, 499), 7, 4),
        ink(s.stroke("㇏", 652, 302, 961, 501), 8, 4),
        s.part("鬻", 45407, 115, -74, 911, 406, keep=(4, 5, 6, 7, 8)),
    )
    yield s.finish(
        "𩱚",
        "弓の間に孛、下に鬲",
        *twin_bows(s, 294, 721),
        s.part("孛", 15355, 312, 463, 704, 843),
        pot(s, 443),
    )
    for ch, k, cid in (
        ("𩱆", "女", 14180),
        ("𩱎", "弗", 17202),
        ("𩱓", "耳", 32218),
        ("𩱗", "酉", 40961),
        ("𩱜", "辰", 40038),
        ("𩱞", "孝", 15357),
        ("𩱟", "每", 22755),
    ):
        yield s.finish(
            ch,
            f"二つの弓の間に{k}、下に鬲",
            *twin_bows(s, 302, 717),
            s.part(k, cid, 313, 460, 706, 842),
            pot(s, 446),
        )


def draw(original):
    s = Drawing(original)
    yield from locks(s)
    yield from fronts(s)
    yield from fragrant(s)
    yield from vessels(s)

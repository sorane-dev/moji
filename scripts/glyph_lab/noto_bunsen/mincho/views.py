"""The folded wings, covered frames and extended legs of 見."""

from .alternates import END, curve, line, remap, shift, start, window
from .blood import cloth
from .crosses import upper
from .effort import horn
from .farms import plot
from .felt import feathers
from .folded import cloak
from .fragments import fit, solid
from .hems import cover, hem, skirted
from .linens import cloth_part
from .lips import drop
from .mouths import mouth
from .paired_hundreds import hundreds
from .partners import net, people
from .pits import pit
from .platters import surround
from .singles import Drawing, ink
from .skeins import out
from .squares import box
from .strides import veil
from .sunshine import sun


def black(s, x, b, r, t):
    a, c, d, e, p, _ = s.glyph("烏", 24905)
    p = [start(208, 466)] + p[4:27] + [line(273, 448), line(208, 468), END]
    return fit([a, c, d, e, p], x, b, r, t)


def tall(s, t=829):
    return s.part("襾", 37272, 58, 557, 948, t)


def footed(s, r=472):
    p, *c = s.part("見", 37298, 43, -66, r, 826)
    return [p[:12] + shift(p[12:20], 953 - r, 0) + p[20:], *c]


def right(s, x=464):
    return s.part("覞", 37326, x, -78, 962, 823, keep=(4, 5, 6, 7))


def compact_mortar(s, x):
    return [
        ink(s.part("叟", 11889, x + 11, 337, x + 116, 580, keep=(3,)), 3, 1),
        ink(s.part("叟", 11889, x + 205, 365, x + 284, 580, keep=(0,)), 4, 0),
        s.stroke("㇟", x + 139, 277, x + 316, 583),
    ]


def zipper(s, x, y, r, t):
    mid = (x + r) // 2
    h = y + round((t - y) * 0.62)
    return [
        s.part("立", 29488, x, h + 30, r, t),
        s.part("叟", 11889, x + 13, y + 55, mid - 40, h, keep=(3,)),
        s.part("叟", 11889, mid + 45, y + 76, r - 14, h, keep=(0,)),
        s.stroke("㇟", mid - 22, y, r, h + 5),
    ]


def small_rai(s, x, y):
    # Preserve both detached marks between the two horizontal strokes.
    left, right, tree = s.glyph("来", 20797)
    return [
        *ink(fit([left], x + 41, y + 232, x + 110, y + 310), 9, 2),
        *ink(fit([right], x + 186, y + 237, x + 246, y + 307), 7, 1),
        *ink(fit([tree], x, y, x + 298, y + 431), 3, 2),
    ]


def stacked(s, x, y, r, t):
    return [
        small_rai(s, u, v)
        for u in (x, (x + r) // 2 + 11)
        for v in (y, (y + t) // 2 + 6)
    ]


def draw(original):
    s = Drawing(original)
    yield s.finish(
        "𧞂",
        "亠と羽と臼の下に衣の脚",
        cover(s),
        feathers(s, 104, 435, 895, 679),
        ink(s.part("臼", 33186, 159, 174, 856, 429), 4, 4),
        hem(s, 212),
    )
    yield s.finish(
        "𧞌",
        "衣偏に八と罒と烏の脚",
        cloth(s, 358),
        *out(s, 342, 603, 950, 815),
        s.cross(565, 791, 772, 0.54),
        *net(s, 406, 427, 885, 659),
        black(s, 351, -72, 947, 417),
    )
    a, p, e = s.glyph("斲", 20089)
    q = p[:62] + [
        line(267, 700),
        curve((285, 704), (294, 710), (299, 715)),
        line(235, 765),
        line(206, 728),
        line(140, 728),
        END,
    ]
    yield s.finish(
        "𧞗",
        "亠と上に口二つの斲に衣の脚",
        cover(s),
        fit([a, q, e, window(133, 564, 212, 699)], 64, 161, 953, 684),
        hem(s, 144),
    )
    yield s.finish(
        "𧞜",
        "臼の両側で吉を囲み下に衣",
        s.part("叟", 11889, 92, 349, 328, 823, keep=(3,)),
        s.part("叟", 11889, 691, 361, 927, 798, keep=(0,)),
        s.part("吉", 11944, 341, 323, 658, 834),
        skirted(s, 298),
    )
    yield s.finish(
        "𧞝",
        "衣偏、厂の中に二つの廿と冖と巾",
        cloth(s, 317),
        s.part("厂", 11750, 302, -76, 955, 825),
        *[
            p
            for x in (513, 741)
            for p in (
                s.upright(x, 357, 702, 46),
                s.upright(x + 116, 357, 702, 46),
                solid(x + 17, 401, x + 145, 430),
            )
        ],
        s.cross(456, 962, 541, 0.5),
        ink(veil(s, 423, 196, 968, 332), 6, 2),
        ink(cloth_part(s, 265, 494, 874), 4, 0),
    )
    yield s.finish(
        "𧞟",
        "衣偏に危の上と比と吉",
        cloth(s, 339),
        horn(s, 313, 568, 799, 837),
        s.part("厂", 11750, 303, -76, 951, 732),
        ink(s.part("比", 22767, 467, 379, 941, 624), 5, 4),
        s.part("吉", 11944, 448, -69, 934, 351),
    )
    yield s.finish(
        "𧞢",
        "十と口の下を冖で覆い豕に衣",
        s.part("蟗", 36386, 51, 456, 955, 834, keep=(4, 5, 6)),
        ink(s.part("豕", 38651, 78, 174, 930, 513), 4, 4),
        skirted(s, 229),
    )
    yield s.finish(
        "𧞦",
        "衣偏に角頭と丷を隔てた囲いと烏の脚",
        cloth(s, 335),
        horn(s, 341, 581, 827, 824),
        mouth(s, 428, 393, 917, 677),
        solid(651, 442, 704, 635),
        drop(s, 505, 487, 584, 599),
        ink(s.stroke("㇒", 742, 476, 839, 586), 7, 4),
        black(s, 368, -71, 957, 427),
    )
    p = s.part("麃", 46727, 57, 197, 940, 833)
    q = s.part("麃", 46727, 57, 129, 940, 833)
    p[4] = q[4][:4] + p[4][4:20] + p[4][24:]
    yield s.finish("𧞯", "麃から点を除いた厂の内に衣", p, skirted(s, 216))
    yield s.finish(
        "𧞲",
        "衣偏に𠁗。左右の百の下で左右の払いを分ける",
        cloth(s, 343),
        *hundreds(s, narrow=True),
    )
    yield s.finish(
        "𧞺",
        "車と木に殳を並べ下に衣",
        s.part("車", 39684, 42, 493, 529, 833),
        ink(s.part("木", 20718, 57, 221, 528, 512), 4, 4),
        s.part("殳", 22694, 518, 206, 951, 797),
        skirted(s, 284),
    )
    yield s.finish(
        "𧞻",
        "亠の下に口二つ。左は己に工、右は爻。下に衣の脚",
        *cloak(s, 0),
    )

    shell = ink(s.part("貝", 38774, 331, -74, 965, 277), 1, 4)
    shell[:2] = fit(shell[:2], 339, -75, 952, 1)
    yield s.finish(
        "𧟎",
        "衣偏の右は士、儿、囧、貝。上の儿の二画を入れる",
        cloth(s, 347),
        ink(s.part("士", 13958, 345, 672, 960, 832), 0, 8),
        ink(s.part("売", 13967, 388, 571, 927, 682, keep=(0, 1)), 1, 6),
        ink(s.part("囧", 13142, 385, 300, 908, 549), 1, 3),
        shell,
    )

    yield s.finish(
        "𧟕",
        "衣偏に田三つと冖と折れと一",
        cloth(s, 313),
        plot(s, 518, 595, 823, 824),
        *[plot(s, x, 356, x + 277, 569) for x in (356, 661)],
        veil(s, 334, 147, 947, 349),
        s.cross(330, 958, -35, 0.66),
        ink(s.stroke("㇒", 376, 86, 568, 227), 9, 6),
        ink(s.stroke("㇇", 480, -23, 832, 179), 8, 4),
        drop(s, 486, 45, 631, 149),
    )
    yield s.finish(
        "𧟛",
        "二つの立と臼の下に衣",
        *zipper(s, 62, 243, 464, 837),
        *zipper(s, 530, 237, 940, 833),
        skirted(s, 221),
    )
    yield s.finish(
        "𧟜", "衣偏に四つの来", cloth(s, 318), *stacked(s, 337, -66, 965, 835)
    )
    yield s.finish(
        "𧟞",
        "衣偏の右は立を二つ並べ、それぞれの下に臼と縦の折れを置く。下に衣",
        cloth(s, 302),
        *[
            ink(s.part("龍", 47367, x, 608, x + 303, 834, keep=(0, 1)), 5, 2)
            for x in (324, 656)
        ],
        *[p for x in (315, 652) for p in compact_mortar(s, x)],
        ink(s.part("衣", 36646, 338, -69, 944, 250), 3, 6),
    )
    yield s.finish(
        "𧟢",
        "横からの曲がりの下に西",
        s.part("⺄", 1360, 116, -71, 956, 817),
        s.part("西", 37274, 53, -58, 629, 653),
    )
    yield s.finish(
        "𧟹",
        "襾の下に日と口と十",
        tall(s),
        sun(s, 290, 528, 178, 820),
        mouth(s, 214, 92, 772, 291),
        s.cross(60, 945, 45),
        s.upright(463, -65, 142),
    )
    cap = ink(s.part("壬", 13959, 82, -67, 946, 150), 3, 7)[0]
    cap = remap(cap, lambda x, y: (x, y + round((x - 370) * 0.046) if y > 95 else y))
    frame = ink(box(s, 126, 187, 896, 546), 0, 3)[0]
    frame = (
        frame[:6]
        + [
            line(792, 304),
            curve((792, 285), (786, 280), (764, 280)),
            line(660, 286),
            line(660, 270),
            curve((721, 264), (742, 252), (748, 221)),
            curve((827, 224), (854, 245), (854, 299)),
        ]
        + frame[13:]
    )
    cap = cap[:4] + [line(478, -51), line(549, -51)] + cap[22:]
    yield s.finish(
        "𧟿",
        "襾の下の囲いは儿と土。下の壬は上の一画を傾ける",
        ink(s.part("襾", 37272, 49, 569, 958, 839), 0, 3),
        frame,
        ink(s.part("儿", 10839, 226, 372, 763, 513), 0, 15),
        ink(s.part("土", 13234, 274, 223, 647, 346), 5, 8),
        cap,
        s.cross(159, 876, 25, 0.53),
        s.cross(58, 957, -72, 0.63),
    )
    yield s.finish(
        "𧠂",
        "襾の下の厂に言と攵",
        tall(s),
        s.part("厂", 11750, 35, -73, 953, 524),
        *[s.cross(217, 480, y, 0.54) for y in (379, 280, 189)],
        mouth(s, 239, -72, 469, 154),
        s.part("攵", 19897, 492, -69, 963, 445),
    )
    yield s.finish(
        "𧠇",
        "丄と月の下に儿",
        s.upright(177, 254, 817),
        *surround(s, 244, 807, 364, 889),
        *[solid(389, y, 844, y + 27) for y in (475, 623)],
        s.stroke("㇀", 86, 220, 877, 351),
        ink(s.part("儿", 10839, 45, -69, 944, 210), 8, 6),
    )
    yield s.finish(
        "𧠑",
        "見の曲がりの内に毛",
        *footed(s, 463),
        s.part("毛", 22784, 434, 94, 897, 817),
    )
    yield s.finish(
        "𧡠",
        "凵と十と火の横に見",
        pit(s, 87, 402, 821, 597),
        s.cross(55, 450, 470, 0.68),
        s.upright(204, 235, 556),
        ink(s.part("火", 24711, 50, -65, 411, 301), 8, 7),
        right(s, 440),
    )
    yield s.finish(
        "𧡭",
        "見の曲がりの内に昰",
        *footed(s, 465),
        s.part("昰", 20307, 422, 68, 900, 810),
    )
    yield s.finish(
        "𧡷",
        "見の曲がりの内に䍃",
        *footed(s, 459),
        s.part("䍃", 6643, 428, 74, 907, 827),
    )
    yield s.finish(
        "𧡹",
        "上の縦と二つの人を囲って見を並べる",
        s.upright(66, -5, 650),
        s.cross(83, 472, -8),
        *upper(s, 233, 602, 476, 831),
        s.part("囗", 13116, 165, 83, 458, 632),
        *[people(s, 237, y, 380, y + 193) for y in (171, 384)],
        right(s, 466),
    )
    yield s.finish(
        "𧡻",
        "囗の中に一と自を置き見を並べる",
        s.part("囗", 13116, 85, -48, 503, 803),
        s.cross(156, 416, 616, 0.61),
        s.part("自", 33151, 185, 135, 376, 641),
        right(s, 519),
    )

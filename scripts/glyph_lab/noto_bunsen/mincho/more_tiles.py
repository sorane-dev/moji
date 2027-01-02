"""Supplementary characters with the curved, closed form of 瓦."""

from .alternates import curve, line
from .fragments import fit
from .narrow_tiles import tile_side
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)

    def tile(ch, name, left, x=477, top=804):
        return finish(
            s,
            ch,
            name + "の右に、下を閉じて右脚を曲げた瓦",
            left,
            tile_side(s, x, -77, 969, top),
        )

    p, a, b = s.part("岟", 15965, keep=(1, 2, 3))
    p = (
        p[:5]
        + [
            line(359, 333),
            line(367, 303),
            p[7],
            p[8],
            p[9],
            curve((534, 4), (621, 103), (662, 211)),
            curve((737, 147), (820, 72), (842, 6)),
            curve((927, -57), (1036, 62), (672, 236)),
            line(688, 303),
        ]
        + p[15:]
    )
    yield tile("𤬺", "右下が点の央", fit([p, a, b], 24, -77, 539, 832), 477)
    yield tile(
        "𤭂",
        "横画が右上がりの舟",
        s.part("船", 33316, 39, -75, 472, 838, keep=(2, 3, 6, 7)),
        449,
    )
    yield tile(
        "𤭏", "谷", s.part("䜲", 7753, 25, -65, 489, 829, keep=(7, 8, 13, 14)), 445
    )
    yield tile(
        "𤭑", "吾", s.part("语", 38521, 35, -73, 509, 801, keep=(2, 3, 4, 5)), 466
    )
    yield tile(
        "𤭕",
        "上に縦画のある㐬",
        s.part("䟽", 7961, 32, -75, 508, 835, keep=(0, 1, 2, 5)),
        502,
    )
    yield tile("𤭛", "岡", s.part("剛", 11266, 54, -78, 505, 804, keep=(0, 3, 4)), 493)
    yield tile(
        "𤭣", "其", s.part("期", 20698, 32, -74, 537, 831, keep=(0, 1, 2, 3, 4, 5)), 488
    )
    yield tile(
        "𤭧", "皆", s.part("勓", 11461, 35, -77, 525, 827, keep=(1, 2, 3, 4, 5)), 477
    )
    yield tile(
        "𤭨", "左と月", s.part("毻", 22828, 30, -76, 521, 842, keep=(0, 1, 2, 3)), 489
    )
    yield tile(
        "𤭫", "革", s.part("㮖", 4541, 41, -73, 521, 838, keep=(0, 1, 2, 3)), 478
    )
    frame = s.part("圖", 13219, 43, -75, 555, 809, keep=(6, 7))
    threads = []
    for x in (135, 312):
        threads.extend(
            ink(s.part("兹", 10932, x + 2, 76, x + 165, 485, keep=(0,)), 7, 3)
        )
        threads.extend(
            ink(s.part("兹", 10932, x - 10, 365, x + 107, 704, keep=(1,)), 7, 5)
        )
    yield tile("𤭳", "囗の内に二つの幺", frame + threads, 564)
    a, b, p = s.glyph("冃", 10947)
    frame = [
        *p[:6],
        line(820, -71),
        line(832, -71),
        curve((862, -71), (886, -57), (886, -48)),
        *p[13:],
    ]
    left, right, wing1, wing2 = s.part(
        "榻", 21786, 36, -75, 515, 422, keep=(0, 1, 6, 7)
    )
    yield tile(
        "𤭼",
        "冃と、四つの左払いのある羽",
        fit([frame], 66, 440, 508, 821)
        + fit([a, b], 147, 504, 398, 708)
        + fit([left], 40, 170, 195, 324)
        + fit([right], 277, 171, 418, 324)
        + [wing1, wing2],
        505,
    )
    yield tile("𤮇", "上に縦画のある庸", s.part("庸", 17005, 25, -76, 557, 838), 528)
    p = s.part("累", 30772, 29, -79, 499, 803)
    p[:2] = ink(p[:2], 6, 2)
    yield tile("𤮉", "下が糸の累", p, 500)
    yield tile(
        "𤮓", "斯", s.part("燍", 25429, 31, -79, 575, 835, keep=(0, 1, 3, 4, 5, 6)), 536
    )
    yield tile("𤮚", "雷", s.part("雷", 43306, 36, -79, 523, 813), 492)
    dot, _, _, p, *counters = s.glyph("劖", 11370)
    chars = [dot, *counters]
    p = [
        *p[:97],
        line(420, 452),
        curve((484, 464), (527, 480), (567, 496)),
        curve((580, 489), (591, 494), (597, 504)),
        line(539, 543),
        curve((511, 520), (458, 493), (420, 475)),
        *p[103:],
    ]
    yield tile(
        "𤮭",
        "下の兎の右脚をはねて点を置いた毚",
        fit([p, *chars], 27, -77, 560, 842),
        575,
    )
    yield tile(
        "𤮰",
        "山と隹の下に冏を置いた巂",
        s.part("崔", 16210, 27, 298, 572, 663, keep=(1, 2, 3, 4))
        + s.part("崔", 16210, 85, 671, 541, 843, keep=(0,))
        + s.part("冏", 10961, 77, -76, 537, 291),
        538,
    )
    yield tile(
        "𤮷",
        "雨冠と畱",
        s.part("雯", 43285, 37, 480, 559, 827, keep=(0, 1, 2, 3, 6))
        + s.part("畱", 27055, 38, -76, 554, 454),
        511,
    )
    yield tile("𨀄", "足", s.part("踉", 39319, 34, -60, 467, 803, keep=(3, 4)), 436)
    yield tile("𬎫", "屰", s.part("朔", 20674, 29, -79, 525, 833, keep=(0, 1)), 451)

"""Alternate stroke junctions in Japanese BMP ideographs.

All positions here are in the original CFF em. Coordinates and contour indices
refer to the two pinned Regular fonts. Each recipe identifies its source and
the specific variation sequence which calls for the edit.
"""

from noto_parts import check, rings, unicode_map

from ..static import assembled
from .details import start
from .names import curve, line
from .variants import remap

END = ("closePath", ())


def draw(noto, earlier):
    yield from later_forms(noto, earlier)
    yield from middle_forms(noto, earlier)
    cmap = noto.getBestCmap()
    glyphs = noto.getGlyphSet()

    def original(ch, cid):
        check(cmap[ord(ch)] == cid, f"Unexpected donor for {ch}")
        return rings(glyphs[cid])

    # 㐄 MJ068055. A short vertical fully clear of the upper bar.
    (p,) = original("㐄", "cid02450")

    def move(x, y):
        if 510 <= x <= 614:
            x += -38 + (7 if x >= 578 else 0)
        elif x > 700:
            x += -39 if y > 500 else 28
        if 540 <= y < 730:
            y += 29
        if 200 <= y < 352:
            y += 8
        return x, y

    upright = remap(p[3:7], lambda x, y: (x - 255, y - 331))
    base = (
        remap(p[:11], move)
        + [line(323, 266)]
        + upright
        + [line(257, 266), line(57, 266), line(66, 237)]
        + remap(p[19:], move)
    )
    yield (0x3404, 0xE0102), "cid02450 / 縦画", assembled([base])

    # 㑁 MJ000046. The two right uprights of 出 bend back at the foot.
    p, left = original("㑁", "cid02513")
    body = (
        [start(831, 474)]
        + p[3:13]
        + [
            line(378, 392),
            line(390, 392),
            curve((413, 392), (441, 404), (441, 412)),
            line(441, 445),
        ]
        + p[16:23]
        + [
            line(338, -49),
            line(350, -49),
            curve((371, -49), (401, -38), (401, -28)),
            line(401, 8),
            line(857, 8),
            curve((860, -19), (860, -38), (858, -55)),
            curve((931, -123), (969, 86), (798, 307)),
            line(782, 300),
            curve((814, 228), (842, 123), (854, 38)),
        ]
        + p[34:36]
        + [
            line(834, 445),
            curve((835, 425), (835, 406), (834, 391)),
            curve((906, 321), (948, 510), (782, 722)),
            line(766, 715),
            curve((796, 646), (820, 553), (831, 474)),
            END,
        ]
    )
    yield (0x3441, 0xE0101), "cid02513 / 出", assembled([body, left])

    # 㣇. Reuse the original 巾 and the two oblique strokes under
    # the disconnected horizontal. One form takes an angular 彐.
    p, _, hole = original("㣇", "cid03779")
    header = (
        p[:12] + [line(201, 553), line(265, 553), line(283, 598)] + p[15:19] + p[56:]
    )
    first = [
        start(353, 453),
        line(259, 488),
        curve((220, 393), (133, 284), (42, 216)),
        line(52, 200),
        curve((171, 259), (267, 358), (316, 437)),
        curve((339, 435), (350, 442), (353, 453)),
        END,
    ]
    foot = (
        [
            start(479, 409),
            line(385, 441),
            curve((331, 275), (192, 123), (42, 38)),
            line(52, 21),
            curve((151, 66), (238, 129), (305, 195)),
            line(305, -3),
            line(315, -3),
            curve((342, -3), (369, 11), (369, 18)),
            line(369, 268),
        ]
        + remap(
            p[34:55],
            lambda x, y: (x + 41 if x < 600 else x + 31, y - 8 if y > 365 else y),
        )
        + [
            line(530, 298),
            line(393, 298),
            curve((413, 329), (429, 361), (443, 392)),
            curve((466, 390), (476, 397), (479, 409)),
            END,
        ]
    )
    yield (0x38C7, 0xE0100), "cid03779 / 巾", assembled([header, hole, first, foot])
    other = (
        [
            start(839, 724),
            line(759, 790),
            line(718, 748),
            line(148, 748),
            line(157, 718),
            line(724, 718),
            line(724, 611),
            line(61, 611),
            line(70, 581),
            line(724, 581),
            line(724, 477),
            line(149, 477),
            line(158, 447),
            line(724, 447),
            line(724, 413),
            line(737, 413),
            curve((764, 413), (790, 426), (790, 433)),
            line(790, 581),
            line(932, 581),
        ]
        + remap(p[57:59], lambda x, y: (x + 2, y + 90))
        + [
            line(825, 611),
            line(790, 611),
            line(790, 697),
            curve((816, 702), (831, 711), (839, 724)),
            END,
        ]
    )
    lower = [
        remap(op, lambda x, y: (x, round(-77 + (y + 77) * 0.86)))
        for op in (first, foot)
    ]
    yield (0x38C7, 0xE0101), "cid03779 / 彐", assembled([other, *lower])

    # 㬧. The older Japanese type supplies the 糸 with a straight centre.
    maps, old = earlier
    check(maps["JP"][0x3B27] == "cid04452", "Unexpected earlier 㬧")
    r = rings(old["cid04452"])
    p = r[6]
    short = (
        [start(758, 392)]
        + p[7:46]
        + [
            line(445, 392),
            curve((368, 309), (224, 249), (57, 202)),
            line(65, 185),
            curve((137, 201), (214, 231), (291, 258)),
            curve((319, 240), (343, 197), (364, 173)),
            curve((404, 155), (427, 204), (372, 239)),
            curve((398, 250), (424, 268), (447, 284)),
            curve((463, 278), (484, 279), (490, 289)),
            line(451, 309),
            curve((409, 284), (365, 268), (353, 257)),
            line(327, 274),
            curve((454, 337), (478, 353), (504, 371)),
            curve((623, 275), (747, 205), (917, 139)),
        ]
        + p[65:67]
        + [curve((816, 230), (683, 290), (555, 392)), END]
    )
    yield (
        (0x3B27, 0xE0101),
        "cid04452 [1.001] / 省画",
        assembled(
            [
                *r[:5],
                remap(
                    r[5],
                    lambda x, y: (
                        x,
                        y - round(max(0, y - 141) * 0.40) if x > 500 else y,
                    ),
                ),
                short,
            ]
        ),
    )
    day = r[2]
    # This arm runs into the counter on its left side.
    hole = [
        start(250, 656),
        line(250, 701),
        line(694, 701),
        curve((706, 701), (713, 706), (715, 718)),
        curve((694, 740), (656, 767), (656, 767)),
        line(625, 731),
        line(250, 731),
        line(250, 773),
        line(738, 773),
        line(738, 656),
        END,
    ]
    yield (0x3B27, 0xE0102), "cid04452 [1.001] / 日", assembled([hole, day, *r[3:]])

    # 㿊. A vertical crown, and two distinct ways of joining 兓.
    r = original("㿊", "cid05702")
    p = r[6]
    frame = (
        p[:2]
        + [
            line(617, 732),
            line(617, 798),
            curve((642, 802), (653, 811), (654, 825)),
            line(552, 837),
            line(552, 732),
        ]
        + p[2:]
    )
    p = r[2]
    linked = (
        p[:2]
        + [
            line(601, 641),
            line(601, 495),
            line(579, 495),
            line(540, 536),
            line(507, 495),
        ]
        + p[14:16]
        + [
            curve((584, 611), (589, 616), (590, 627)),
            curve((570, 651), (534, 682), (534, 682)),
        ]
        + p[19:22]
        + [
            line(305, 446),
            line(313, 446),
            curve((336, 446), (359, 455), (359, 462)),
            line(359, 466),
        ]
        + p[32:45]
        + p[49:]
    )
    hole = [
        start(359, 495),
        line(359, 611),
        line(438, 611),
        curve((436, 575), (433, 536), (423, 495)),
        END,
    ]
    second = [
        start(657, 495),
        line(657, 612),
        line(744, 612),
        curve((742, 576), (738, 536), (727, 495)),
        END,
    ]
    yield (
        (0x3FCA, 0xE0100),
        "cid05702 / 疒・兓",
        assembled([r[1], linked, hole, second, *r[3:6], frame]),
    )
    left = (
        [start(558, 466), line(578, 484), line(533, 534)]
        + p[13:45]
        + [line(558, 466), END]
    )
    right = p[:11] + [line(600, 487), line(640, 447)] + p[48:]
    yield (
        (0x3FCA, 0xE0101),
        "cid05702 / 疒",
        assembled([r[1], left, right, *r[3:6], frame]),
    )

    # 䂖. Replace the dot by a vertical between the two bars.
    _, p, box = original("䂖", "cid05919")
    stone = p[:20] + [line(639, 379), line(639, 716)] + p[23:]
    inner = (
        [start(573, 379), line(332, 379), line(300, 395)]
        + p[22:23]
        + [line(573, 716), END]
    )
    yield (0x4096, 0xE0102), "cid05919 / 石", assembled([stone, inner, box])

    # 䈧. The traditional form keeps one central dot and reverses the
    # final oblique below the bamboo crown.
    r = original("䈧", "cid06343")
    p = r[4]
    body = (
        p[:8]
        + [
            curve((580, 586), (377, 560), (222, 552)),
            line(166, 576),
            curve((153, 494), (106, 399), (44, 338)),
            line(56, 328),
            curve((102, 349), (143, 392), (169, 428)),
        ]
        + p[23:49]
        + [line(247, 420), line(190, 450), line(221, 522), line(424, 535)]
        + remap(p[15:18], lambda x, y: (x, y + 7 if y <= 515 else y))
        + [
            curve((551, 544), (646, 552), (712, 560)),
            curve((740, 542), (794, 463), (818, 432)),
            curve((883, 409), (936, 502), (755, 565)),
        ]
        + p[53:]
    )
    yield (0x4227, 0xE0101), "cid06343 / 爲", assembled([*r[:4], body, *r[5:]])
    # 䐌. Stop the lower bar at both uprights of 典, and sweep 月 out.
    r = original("䐌", "cid06858")
    p = r[3]
    p = (
        p[:1]
        + [
            line(164, 442),
            line(177, 442),
            curve((204, 442), (228, 455), (228, 464)),
            line(228, 480),
        ]
        + p[4:8]
        + [
            line(252, 192),
            curve((252, 91), (244, 0), (161, -66)),
            line(173, -80),
            curve((271, -34), (301, 29), (312, 109)),
        ]
        + p[12:26]
        + [
            line(766, 480),
            line(766, 444),
            line(777, 444),
            curve((800, 444), (832, 456), (832, 462)),
        ]
        + p[31:]
    )
    yield (0x440C, 0xE0101), "cid06858 / 典・月", assembled([*r[:3], p, *r[4:]])

    # 䘸. Both crowns use an upright and the lower sweep of 夜 ends
    # at the diagonal. Its companion IVS retains the crossing stroke.
    r = original("䘸", "cid07490")
    upper = (
        r[1][:2]
        + [
            line(692, 697),
            line(692, 800),
            curve((713, 804), (723, 812), (726, 824)),
            line(630, 837),
            line(630, 697),
        ]
        + r[1][2:]
    )
    left = (
        r[7][:14]
        + [
            line(229, 623),
            line(229, 799),
            curve((250, 803), (261, 811), (263, 823)),
            line(169, 835),
            line(169, 623),
        ]
        + r[7][14:]
    )
    p = r[3]
    limb = p[:5] + [curve((671, 196), (760, 16), (917, -75))] + p[10:]
    dot = remap(r[5], lambda x, y: (x + 3, y + 4))
    yield (
        (0x4638, 0xE0100),
        "cid07490 / 夜",
        assembled([left, upper, r[6], limb, r[4], dot]),
    )

    # 䗏. In the second form 宀 has the same upright as the first.
    r = original("䗏", "cid07382")
    p = r[5]
    cover = (
        p[:25]
        + [
            line(710, 720),
            line(710, 807),
            curve((731, 810), (741, 819), (743, 832)),
            line(649, 842),
            line(649, 720),
        ]
        + p[25:]
    )
    yield (0x45CF, 0xE0101), "cid07382 / 宀", assembled([*r[1:5], cover, *r[6:]])


def middle_forms(noto, earlier):
    cmap = noto.getBestCmap()
    glyphs = noto.getGlyphSet()

    def original(ch, cid):
        check(cmap[ord(ch)] == cid, f"Unexpected donor for {ch}")
        return rings(glyphs[cid])

    maps, old = earlier

    def former(ch, cid):
        check(maps["JP"][ord(ch)] == cid, f"Unexpected earlier donor for {ch}")
        return rings(old[cid])

    # 䢉. The upright on each side stops above 厂. Retain 辰 intact.
    r = former("䢉", "cid08103")
    p = r[3]
    high = (
        [start(153, 431), line(163, 431), curve((188, 431), (214, 441), (214, 451))]
        + p[31:49]
        + [END]
    )
    last = (
        [start(774, 426), line(782, 426), curve((807, 426), (832, 438), (833, 447))]
        + p[14:29]
        + [END]
    )
    r[3] = (
        p[:13]
        + [line(864, 441), line(811, 378), line(227, 378), line(149, 412)]
        + p[53:]
    )
    yield (0x4889, 0xE0101), "cid08103 [1.001] / 厂", assembled([*r, high, last])

    # 䯬. The lower horizontal of 回 is independent in the second IVS.
    r = former("䯬", "cid09024")
    p = r[8]
    r[8] = p[:13] + [line(104, 89), line(113, 89)] + p[30:]
    frame = (
        [
            start(66, 583),
            line(66, 336),
            line(78, 336),
            curve((100, 336), (122, 348), (122, 355)),
            line(122, 523),
            line(390, 523),
            line(390, 359),
            line(399, 359),
            curve((425, 359), (448, 374), (448, 378)),
        ]
        + p[19:25]
        + [END]
    )
    r[7] = [
        start(39, 327),
        line(47, 298),
        line(455, 298),
        curve((468, 298), (478, 303), (481, 313)),
        curve((462, 332), (401, 379), (401, 379)),
        line(365, 327),
        END,
    ]
    frame[6:9] = [
        line(390, 397),
        line(399, 397),
        curve((425, 397), (448, 412), (448, 416)),
    ]
    r.append(frame)
    yield (0x4BEC, 0xE0101), "cid09024 [1.001] / 回", assembled(r)

    # 乄. A return at the entry of the long stroke. Keep the terminal flick.
    (p,) = original("乄", "cid09604")
    main = (
        p[:2]
        + [
            curve((326, 535), (419, 482), (500, 430)),
            curve((405, 280), (248, 95), (182, 82)),
            curve((162, 78), (153, 86), (146, 111)),
        ]
        + p[5:8]
        + [
            curve((110, 65), (102, 49), (90, 37)),
            curve((86, 8), (111, -32), (156, -23)),
            curve((285, 4), (452, 197), (552, 386)),
        ]
        + p[13:15]
        + [
            curve((786, 248), (699, 338), (582, 427)),
            curve((654, 522), (694, 651), (723, 751)),
            curve((733, 774), (746, 788), (750, 797)),
            curve((721, 828), (661, 843), (602, 827)),
            line(599, 814),
            curve((644, 806), (663, 793), (651, 752)),
            curve((626, 647), (583, 526), (529, 474)),
        ]
        + p[25:]
    )
    yield (0x4E44, 0xE0102), "cid09604 / 起筆", assembled([main])

    # 亷. With and without the additional dot below the roof.
    r = original("亷", "cid09774")
    top = (
        r[0][:2]
        + [
            line(539, 733),
            line(539, 808),
            curve((561, 811), (574, 819), (576, 834)),
            line(475, 843),
            line(475, 733),
        ]
        + r[0][2:]
    )
    yield (0x4EB7, 0xE0101), "cid09774 / 亠", assembled([top, *r[2:]])
    p = r[3]

    def adjust(x, y):
        return (x + (30 if x in (417, 426, 459, 479) else 0), y)

    bottom = (
        p[:19]
        + [line(357, 542), curve((397, 525), (428, 491), (447, 460))]
        + p[21:23]
        + remap(p[23:41], adjust)
        + p[41:]
    )
    r[6] = [
        start(599, 460),
        line(509, 460),
        curve((522, 490), (489, 529), (409, 542)),
        line(599, 542),
        END,
    ]
    r[7] = remap(r[7], adjust)
    r[4] = remap(r[4], adjust)
    yield (0x4EB7, 0xE0100), "cid09774 / 广・点", assembled([top, r[2], bottom, *r[4:]])

    # 孶 and 幩. Separate the two 十 while keeping both terminals.
    r = original("孶", "cid15398")
    p = r[1]
    a = (
        p[:15]
        + [
            line(459, 713),
            curve((472, 713), (482, 718), (485, 729)),
            curve((457, 758), (427, 785), (427, 785)),
            line(394, 742),
        ]
        + p[37:]
    )
    b = [start(495, 742), line(503, 713)] + p[15:37] + [END]
    yield (0x5B76, 0xE0102), "cid15398 / 艹", assembled([r[0], a, b, *r[2:]])
    r = original("幩", "cid16859")
    p = r[8]
    a = (
        [start(562, 590)]
        + p[8:19]
        + [
            line(630, 560),
            curve((645, 560), (653, 565), (656, 576)),
            curve((641, 591), (612, 617), (612, 617)),
            line(590, 590),
            END,
        ]
    )
    b = p[:7] + [line(668, 590), line(676, 560)] + p[19:]
    yield (0x5E69, 0xE0101), "cid16859 / 賁", assembled([*r[:8], a, b])

    # 旝. Carry the centre upright through the gap to the short bar.
    r = former("旝", "cid20648")
    p, b = r[7:]
    r[7] = (
        p[:43]
        + [line(721, 413), line(721, 458)]
        + b[3:6]
        + [line(715, 487)]
        + b[1:3]
        + [line(664, 458), line(664, 413)]
        + p[43:]
    )
    yield (0x65DD, 0xE0100), "cid20648 [1.001] / 會", assembled(r[:8])

    # 柺. The first horizontal ends at the left-sloping stroke of 力.
    r = original("柺", "cid21020")
    p = r[0]
    r[0] = p[:1] + [curve((605, 235), (567, 44), (354, -66))] + p[6:]
    yield (0x67FA, 0xE0102), "cid21020 / 力", assembled(r)

    # 湒. An enclosed foot. A second form has two shorter inner bars.
    r = original("湒", "cid23745")
    p = r[4]
    r[4] = p[:7] + p[11:]
    yield (0x6E52, 0xE0101), "cid23745 / 耳", assembled(r)

    def inner(y):
        return [
            line(461, y),
            line(715, y),
            curve((729, y), (738, y + 5), (741, y + 16)),
            curve((714, y + 41), (674, y + 74), (674, y + 74)),
            line(638, y + 29),
            line(461, y + 29),
        ]

    box = (
        [start(785, 478), line(785, 119), line(461, 94)]
        + inner(210)
        + inner(346)
        + [line(461, 478), END]
    )
    yield (0x6E52, 0xE0102), "cid23745 / 耳・二画", assembled([*r[:3], box, *r[4:7]])

    # 窙. The bar of 子 stops at the diagonal of 耂 in the second IVS.
    r = former("窙", "cid30227")
    p = r[1]
    r[1] = p[:20] + [curve((381, 253), (211, 173), (38, 118))] + p[25:]
    yield (0x7A99, 0xE0101), "cid30227 [1.001] / 孝", assembled(r)

    # 灕. In the second form the middle stroke of 离 is vertical.
    r = original("灕", "cid24671")
    p = r[8]
    r[8] = (
        p[:21]
        + [line(360, 401), line(360, 311)]
        + p[23:36]
        + [line(415, 143), line(415, 282)]
        + p[38:50]
        + [line(415, 311), line(415, 401)]
        + p[52:]
    )
    r[9] = [start(304, 135), line(304, 282), line(360, 282), line(360, 140), END]
    yield (0x7055, 0xE0102), "cid24671 / 离", assembled(r)

    # 籧. In the last IVS the two strokes on the right meet in a separate sweep.
    r = former("籧", "cid31213")
    p = r[4]
    r[4] = p[:26] + [curve((705, 222), (677, 264), (631, 297))] + p[34:]
    angle = [
        start(677, 310),
        curve((711, 199), (793, 75), (889, 24)),
        curve((902, 48), (923, 66), (955, 69)),
        line(956, 82),
        curve((881, 108), (812, 151), (767, 204)),
        curve((810, 224), (856, 244), (890, 263)),
        curve((905, 257), (914, 259), (922, 267)),
        line(855, 307),
        curve((834, 280), (797, 244), (758, 217)),
        curve((734, 244), (717, 274), (703, 310)),
        END,
    ]
    r[4] = r[4][:-1] + [line(677, 310)] + angle[1:]
    yield (0x7C67, 0xE0103), "cid31213 [1.001] / 豕", assembled(r)

    # 旞. Bring the first dot under the diagonal and attach it there.
    r = former("旞", "cid20650")
    p = r[2]
    low = remap(
        r[1],
        lambda x, y: (390 + round((x - 369) * 0.74), 377 + round((y - 402) * 0.82)),
    )
    high = (
        [
            start(416, 547),
            curve((442, 570), (464, 594), (484, 626)),
            curve((495, 600), (503, 570), (501, 543)),
            curve((549, 492), (591, 565), (495, 642)),
            curve((496, 660), (511, 681), (523, 700)),
        ]
        + p[2:6]
        + [
            line(540, 730),
            curve((550, 748), (558, 768), (566, 788)),
            curve((585, 786), (600, 795), (605, 807)),
            line(528, 838),
            curve((505, 746), (469, 645), (403, 558)),
            END,
        ]
    )
    yield (0x65DE, 0xE0102), "cid20650 [1.001] / 辶", assembled([r[0], low, high, r[4]])


def later_forms(noto, earlier):
    cmap = noto.getBestCmap()
    glyphs = noto.getGlyphSet()

    def original(ch, cid):
        check(cmap[ord(ch)] == cid, f"Unexpected donor for {ch}")
        return rings(glyphs[cid])

    maps, old = earlier

    def former(ch, cid):
        check(maps["JP"][ord(ch)] == cid, f"Unexpected earlier donor for {ch}")
        return rings(old[cid])

    # 舝. The square-footed variant has an unbroken central upright.
    r = original("舝", "cid33247")
    p, q = r[1], r[4]
    foot = (
        [start(524, 301)]
        + p[1:23]
        + [line(591, 310), line(685, 321)]
        + q[4:26]
        + [line(195, 328)]
        + q[1:3]
        + [line(524, 301), END]
    )
    yield (0x821D, 0xE0101), "cid33247 / 舛", assembled([r[0], foot, r[2], r[3]])

    # 虋. Split the grass radical. The right hand of 分 has a bar of its own.
    r = original("虋", "cid35716")
    p = r[1]
    grass = (
        p[53:105]
        + [line(516, 780), line(525, 750), line(606, 750)]
        + r[2][1:9]
        + [
            line(460, 750),
            curve((473, 750), (482, 755), (485, 766)),
            curve((462, 787), (430, 811), (430, 811)),
            line(406, 780),
        ]
        + p[105:]
    )

    def aperture(x, y, a, b):
        return [start(x, b), line(a, b), line(a, y), line(x, y), END]

    centre = [
        aperture(409, 468, 485, 545),
        aperture(529, 468, 607, 545),
        aperture(409, 572, 607, 666),
    ]
    dash = [
        start(428, 621),
        line(436, 596),
        line(572, 596),
        curve((582, 596), (588, 600), (591, 608)),
        curve((575, 626), (549, 646), (549, 646)),
        line(525, 621),
        END,
    ]
    yield (
        (0x864B, 0xE0100),
        "cid35716 / 艹・同",
        assembled([r[0], p[:53] + grass, *r[3:8], *centre, dash]),
    )
    r[1] = p[:30] + grass
    r[2] = [
        start(285, 137),
        curve((247, 83), (145, 37), (45, 11)),
        line(53, -5),
        curve((165, 10), (256, 42), (332, 88)),
        curve((359, 84), (376, 89), (382, 99)),
        END,
    ]
    r[3] = (
        [
            start(527, 123),
            line(535, 95),
            line(671, 95),
            curve((723, 53), (800, 32), (861, 22)),
        ]
        + p[49:52]
        + [curve((892, 86), (779, 98), (732, 130)), line(712, 150), line(675, 123), END]
    )
    lower = [
        start(264, 44),
        line(271, 19),
        line(386, 19),
        curve((333, -29), (239, -53), (104, -74)),
        line(113, -89),
        curve((293, -75), (402, -45), (468, 19)),
        line(666, 19),
        curve((660, -10), (650, -22), (632, -25)),
        curve((611, -28), (561, -25), (510, -21)),
        line(511, -37),
        curve((559, -45), (589, -56), (598, -86)),
        curve((686, -84), (711, -65), (722, 12)),
        line(746, 25),
        line(683, 73),
        line(650, 44),
        END,
    ]
    yield (0x864B, 0xE0101), "cid35716 / 艹・分", assembled([*r, lower])

    # 虪. Use the separate legs of 虎. 攵 differs from 夂 at its upper right.
    r = original("虪", "cid35787")
    p = r[4]
    r[4] = (
        [start(185, 338)]
        + p[1:5]
        + [line(237, 297), curve((251, 301), (265, 311), (267, 326)), END]
    )
    leg = (
        [start(295, 338)]
        + p[7:14]
        + [line(344, 298), curve((363, 303), (373, 313), (375, 326)), END]
    )
    yield (0x866A, 0xE0100), "cid35787 / 虎・夂", assembled([*r, leg])
    q = r[5]
    r[5] = (
        q[:24]
        + [
            line(929, 720),
            curve((942, 720), (951, 724), (954, 736)),
            curve((927, 762), (886, 795), (886, 795)),
            line(851, 755),
        ]
        + q[27:]
    )
    yield (0x866A, 0xE0101), "cid35787 / 虎・攵", assembled([*r, leg])

    # 衋. Let 聿 continue a little way between the two 百.
    check(unicode_map(noto)[0x884B, 0xE0101] == "cid36610", "Unexpected 衋 variation")
    r = rings(glyphs["cid36610"])
    p = r[3]
    r[3] = (
        p[:81]
        + remap(p[81:83], lambda x, y: (x - 49, y))
        + p[83:103]
        + remap(p[103:106], lambda x, y: (x - 49, y))
        + [
            line(467, 467),
            line(467, 366),
            line(478, 366),
            curve((501, 366), (524, 377), (525, 382)),
            line(525, 467),
        ]
        + p[106:108]
        + [line(545, 428), line(553, 398)]
        + p[110:]
    )
    yield (0x884B, 0xE0103), "cid36610 / 聿", assembled(r)

    # 豓. All three bars of each 丰 join their neighbours in this form.
    r = original("豓", "cid38648")
    p = r[0]
    r[0] = (
        p[:11]
        + [line(473, 709), line(414, 709)]
        + p[27:31]
        + [line(320, 718)]
        + p[44:47]
        + [line(269, 718), line(212, 718)]
        + p[63:67]
        + [line(122, 718)]
        + p[80:]
    )
    openings = [
        aperture(x, y, a, b)
        for x, a in ((122, 172), (212, 269), (320, 373), (414, 473))
        for y, b in ((493, 545), (572, 618), (645, 682))
    ]
    yield (0x8C53, 0xE0102), "cid38648 / 豐", assembled([r[0], *openings, *r[3:]])

    # 逺. The two different joins between 土 and the lower part of 衣.
    r = original("逺", "cid40405")
    p = r[1]
    sweep = [
        curve((662, 223), (766, 120), (906, 62)),
        curve((912, 90), (935, 111), (963, 116)),
        line(964, 130),
        curve((894, 144), (829, 170), (773, 204)),
        curve((814, 226), (872, 272), (902, 301)),
        curve((918, 294), (934, 301), (937, 312)),
        line(858, 361),
        curve((828, 302), (784, 253), (747, 221)),
    ]
    lower = (
        p[:10]
        + [curve((503, 527), (466, 457), (433, 409))]
        + p[11:14]
        + [
            line(545, 369),
            curve((469, 267), (355, 171), (262, 117)),
            line(272, 101),
            curve((367, 138), (466, 203), (545, 279)),
            line(545, 44),
            line(556, 44),
            curve((587, 44), (609, 61), (609, 68)),
            line(609, 282),
        ]
        + remap(
            sweep,
            lambda x, y: (x, y - 16 if y < 212 else round(196 + (y - 212) * 0.73)),
        )
        + [
            curve((690, 260), (648, 311), (620, 379)),
            line(815, 402),
            curve((836, 380), (853, 358), (863, 336)),
            curve((926, 294), (989, 426), (729, 507)),
            line(720, 493),
            curve((745, 475), (775, 451), (797, 426)),
            line(483, 412),
            line(581, 522),
            curve((606, 523), (617, 531), (621, 546)),
            line(554, 582),
        ]
        + p[30:]
    )
    yield (0x903A, 0xE0100), "cid40405 / 衣・横画", assembled([r[0], lower, r[3]])
    alt = (
        p[:10]
        + [
            curve((489, 479), (422, 420), (309, 365)),
            line(319, 350),
            curve((428, 384), (524, 446), (599, 539)),
            curve((620, 539), (633, 545), (635, 555)),
            line(567, 582),
        ]
        + p[30:]
    )
    body = (
        [
            start(802, 479),
            line(724, 533),
            curve((652, 431), (460, 287), (270, 231)),
            line(279, 216),
            curve((373, 237), (459, 271), (541, 313)),
            line(541, 293),
            curve((471, 230), (366, 159), (279, 118)),
            line(286, 101),
            curve((374, 122), (470, 161), (541, 211)),
            line(541, 44),
            line(551, 44),
            curve((575, 44), (606, 58), (606, 65)),
            line(606, 328),
        ]
        + sweep
        + [
            curve((706, 254), (657, 305), (624, 359)),
            curve((688, 401), (740, 441), (768, 464)),
            curve((781, 460), (798, 468), (802, 479)),
            END,
        ]
    )
    body = remap(
        body,
        lambda x, y: (
            x + 13 if x < 300 else x,
            y + (36 if y > 355 else 17 if y > 220 else 1),
        ),
    )
    yield (0x903A, 0xE0103), "cid40405 / 衣・払い", assembled([r[0], alt, body, r[3]])

    # 遴. The three other forms of the right of 舛 parallel 㐄.
    r = original("遴", "cid40564")
    p = r[4]
    dot = remap(r[0], lambda x, y: (x - 19, y - 43))
    yield (0x9074, 0xE0103), "cid40564 / 辶", assembled([dot, *r[2:]])
    loose = (
        [
            start(613, 401),
            line(622, 372),
            line(747, 372),
            line(747, 219),
            line(675, 219),
            line(675, 309),
            curve((693, 311), (699, 320), (700, 332)),
            line(621, 344),
            line(621, 219),
            line(545, 219),
            line(553, 189),
        ]
        + p[63:83]
        + [END]
    )
    # The upper bar of 舛 must remain distinct from the neighbouring 夕.
    z = (
        [start(509, 410)]
        + p[4:59]
        + [curve((596, 377), (604, 386), (607, 392)), line(545, 447), END]
    )
    yield (0x9074, 0xE0104), "cid40564 / 㐄・縦画", assembled([*r[:4], z, loose, r[6]])
    hook = (
        [
            start(618, 400),
            line(626, 372),
            line(747, 372),
            line(747, 219),
            line(674, 219),
            line(691, 309),
            curve((710, 312), (718, 319), (720, 331)),
            line(641, 344),
            line(591, 159),
            line(644, 145),
            line(663, 189),
        ]
        + p[63:83]
        + [END]
    )
    yield (0x9074, 0xE0102), "cid40564 / 㐄・斜画", assembled([*r[:4], z, hook, r[6]])

    # 醷. A horizontal in place of the short vertical of 音.
    r = original("醷", "cid41213")
    p = r[9]
    r[9] = [start(819, 732)] + p[3:9] + [END]
    high = [
        start(516, 806),
        line(524, 777),
        line(798, 777),
        curve((812, 777), (820, 782), (823, 793)),
        curve((793, 821), (750, 854), (750, 854)),
        line(710, 806),
        END,
    ]
    yield (0x91B7, 0xE0101), "cid41213 / 音", assembled([*r, high])

    # 韠. Detached uprights at lower left and in 畢.
    r = original("韠", "cid43796")
    p = r[4]
    upper = p[:14] + p[59:]
    lower = (
        [start(665, 470)]
        + p[15:58]
        + [line(724, 429), curve((740, 432), (749, 441), (751, 455)), END]
    )
    q = r[11]
    side = (
        [
            start(63, 247),
            line(72, 219),
            line(275, 219),
            line(275, 92),
            line(156, 92),
            line(175, 165),
            curve((193, 168), (205, 177), (205, 189)),
            line(124, 202),
            line(73, 9),
            line(129, -3),
            line(148, 62),
        ]
        + q[2:22]
        + [END]
    )
    yield (
        (0x97E0, 0xE0102),
        "cid43796 / 韋・畢",
        assembled([*r[:4], upper, lower, *r[5:10], side]),
    )
    r[4] = (
        p[:58]
        + [line(724, 411), curve((748, 419), (766, 433), (769, 446)), line(724, 456)]
        + p[58:]
    )
    r[11] = (
        q[:18]
        + [line(335, 347)]
        + r[8][5:15]
        + [line(104, 506)]
        + r[8][1:5]
        + [line(275, 347)]
        + q[21:]
    )
    del r[8]
    yield (0x97E0, 0xE0101), "cid43796 / 畢・縦画", assembled(r)

    # 齍. One variant has the legs of 齊 ending above a wide baseline of 皿.
    r = former("齍", "cid48208")
    r[1] = remap(r[1], lambda x, y: (x, y + 6))
    p = r[7]
    r[7] = (
        p[:6]
        + [
            curve((158, 154), (146, 95), (56, 28)),
            line(68, 13),
            curve((196, 80), (217, 176), (217, 284)),
        ]
        + p[9:11]
        + [line(787, 57), line(798, 57), curve((819, 57), (848, 71), (848, 77))]
        + p[28:]
    )
    base = (
        [
            start(41, -28),
            line(49, -58),
            line(938, -58),
            curve((952, -58), (961, -53), (962, -42)),
            curve((927, -6), (877, 29), (877, 29)),
            line(828, -28),
            line(702, -28),
        ]
        + p[14:21]
        + [END]
    )
    yield (0x9F4D, 0xE0101), "cid48208 [1.001] / 皿", assembled([*r, base])

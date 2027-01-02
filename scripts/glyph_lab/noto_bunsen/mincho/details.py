"""Adjust joins and terminals of selected Japanese forms, in Noto's 1000 em."""

from noto_parts import check, rings

from ..static import assembled
from .names import curve, line
from .variants import remap


def start(x, y):
    return "moveTo", ((x, y),)


def double_bar(strokes):
    """Repeat the crossbar in the upper left of the TC frame of 酨."""
    p = strokes[7]
    check(
        len(p) == 46
        and p[8] == line(352, 686)
        and p[13] == line(352, 715)
        and p[20] == line(289, 686),
        "Unexpected crossbar structure for cid41028",
    )

    def lower_arm(x, y):
        # Shorten the inner horizontal and leave room for the top terminal.
        return 352 + round((x - 352) * 0.87), y - 40 - round(max(y - 715, 0) * 0.28)

    return (
        p[:8]
        + remap(p[8:14], lower_arm)
        + remap(p[8:14], lambda x, y: (x, y + 52))
        + p[14:17]
        + remap(p[17:21], lambda x, y: (x, y + 52))
        + remap(p[17:21], lambda x, y: (x + 20 if x < 289 else x, y - 40))
        + p[21:]
    )


def frame_adjustment(row):
    # MJ051233 (U+286B5) takes the original 土; the upper left of
    # MJ051263 (U+286DA) and MJ036642 (U+22A1A) have three horizontal strokes.
    if row["slot"] != "1" or row["keys"] not in ("286DA", "22A1A"):
        return ""
    check(
        row["version"] == "2.003"
        and row["region"] == "TC"
        and row["cid"] == "cid41028"
        and row["rings"] == "1,7"
        and row["axis"] == "-",
        f"Unexpected frame for {row['keys']}",
    )
    return "左上の横画を追加"


def draw(noto):
    glyphs = noto.getGlyphSet()
    cmap = noto.getBestCmap()
    for ch, cid in [
        ("㔺", "cid02779"),
        ("世", "cid09545"),
        ("亡", "cid09732"),
        ("昋", "cid20251"),
    ]:
        check(cmap[ord(ch)] == cid, f"Unexpected Noto source for {ch}")
    lower, upper = rings(glyphs["cid02779"])
    stem = rings(glyphs["cid09545"])[0]
    # Three distinct lower-left returns. MJ000276 has a projecting upright,
    # MJ000277 a rounded corner, MJ000278 a hook and two separate bars.
    foot = remap(stem[3:12], lambda x, y: (x + 15, y + 35 if y >= 0 else y + 5))
    stem1 = remap(lower, lambda x, y: (x, y - 19 if y > 240 else y))
    shorter = remap(upper, lambda x, y: (x, round(y * 0.963 + 8)))
    yield (
        (0x353A, 0xE0100),
        "cid02779 + 世 cid09545",
        assembled([stem1[:11] + foot + stem1[23:], shorter]),
    )
    end = rings(glyphs["cid09732"])[0]
    folded = remap(end[1:11], lambda x, y: (x + (19 if x > 191 else 21), y + 5))
    rounded = remap(lower, lambda x, y: (x, y - 16 if y > 240 else y))
    yield (
        (0x353A, 0xE0101),
        "cid02779 + 亡 cid09732",
        assembled([rounded[:11] + folded + rounded[23:], shorter]),
    )
    r = lower[:3] + [line(536, 370), line(545, 341)] + lower[24:]
    l = (
        [start(277, 370)]
        + lower[4:24]
        + [
            line(456, 341),
            curve((470, 341), (480, 346), (483, 357)),
            curve((452, 387), (401, 426), (401, 426)),
            line(355, 370),
            ("closePath", ()),
        ]
    )
    yield (0x353A, 0xE0102), "cid02779 / 十", assembled([r, l, upper])

    # 昋. In MJ013197 the first bar of 天 is the longer bar. The diagonals
    # leave from the same junction. Keep daylight above 日.
    counters = rings(glyphs["cid20251"])
    a, b, p = counters
    top = (
        [
            start(40, 274),
            line(48, 259),
            curve((261, 312), (416, 402), (491, 563)),
            curve((563, 425), (734, 313), (900, 264)),
            curve((910, 293), (937, 315), (970, 321)),
            line(973, 333),
            curve((794, 362), (615, 435), (524, 563)),
            line(820, 563),
            curve((835, 563), (845, 568), (848, 579)),
            curve((814, 612), (760, 656), (760, 656)),
            line(714, 593),
            line(509, 593),
            curve((528, 638), (539, 686), (545, 747)),
        ]
        + remap(p[24:30], lambda x, y: (x + 43 if x > 600 else x - 46, y))
        + [
            line(468, 747),
            curve((464, 687), (454, 631), (432, 593)),
            line(145, 593),
            line(154, 563),
            line(418, 563),
            curve((352, 424), (213, 333), (40, 274)),
            ("closePath", ()),
        ]
    )
    top = remap(top, lambda x, y: (x, round(780 + (y - 780) * 0.879)))
    wall = remap(p[:12] + p[38:], lambda x, y: (235 if x == 252 else x, y))
    a, b, wall = [
        remap(r, lambda x, y: (x, round(y - 0.062 * max(y, 0)))) for r in [a, b, wall]
    ]
    yield (0x660B, 0xE0101), "cid20251 / 天", assembled([a, b, wall, top])

    # MJ013582 is reached by both U+6730 and the IVS on U+67A9.
    check(
        cmap[0x6730] == "cid20728" and cmap[0x67A9] == "cid20896", "Unexpected 朰 or 枩"
    )
    folded, wood = rings(glyphs["cid20728"])
    form = rings(glyphs["cid20896"])[3]
    form = remap(
        form,
        lambda x, y: (
            x + 27 if x > 443 and y > 83 else x,
            y - 9 if x > 443 and y > 83 else y,
        ),
    )
    # Original 朰 木 and upper turn, ending in the ム from 枩.
    wood = remap(wood, lambda x, y: (x, round(836 + (y - 836) * 1.047)))
    folded = remap(folded, lambda x, y: (x + 76 if x < 174 else x - 31, y - 53))
    hook = (
        folded[:3]
        + [line(581, 276), curve((449, 180), (317, 99), (215, 25)), line(147, 18)]
        + form[3:10]
        + [line(269, 24), curve((417, 97), (595, 189), (725, 263))]
        + folded[16:]
    )
    yield (0x67A9, 0xE0104), "cid20728 + 枩 cid20896", assembled([wood, hook])

    # MJ030983. Two outward dots above a straight stem.
    check(
        cmap[0x20509] == "cid59491" and cmap[0x592B] == "cid14061",
        "Unexpected 𠔉 or 夫",
    )
    original = rings(glyphs["cid59491"])
    dots = [remap(r, lambda x, y: (x, y + 79)) for r in original[:2]]
    body = rings(glyphs["cid14061"])[0]
    upright = (
        body[:17]
        + remap(body[17:21], lambda x, y: (x - 121, y))
        + body[21:26]
        + remap(body[26:28], lambda x, y: (x + 94, y))
        + body[28:]
    )
    top = remap(
        upright,
        lambda x, y: (
            x,
            round(y - 72 if 520 < y < 742 else y - 37 if 280 <= y <= 520 else y),
        ),
    )
    yield (0x20509, 0xE0102), "cid14061 + 𠔉 cid59491", assembled([top, *dots])

    # Extra registered forms.
    def take(ch, cid):
        check(cmap[ord(ch)] == cid, "Unexpected Noto source for " + ch)
        return rings(glyphs[cid])

    # MJ058420 uses the left-connected component inside 舋. Keep the two
    # enclosing stems intact and adapt the counters from the inside of 璺.
    r = take("舋", "cid33213")
    m = take("璺", "cid26705")
    inner = [
        remap(
            z,
            lambda x, y: (
                405 + round((x - 416) * 193 / 178),
                459 + round((y - 401) * 316 / 357),
            ),
        )
        for z in m[2:4]
    ]
    yield (0x820B, 0xE0102), "cid33213 + 璺 cid26705", assembled([r[2], *r[5:], *inner])
    # For 㓃 keep the enclosing 冖. The vertical joins the top bar of 言.
    r = take("㓃", "cid02655")
    up = (
        r[1][:2]
        + [
            line(292, 519),
            line(292, 620),
            curve((312, 622), (318, 629), (320, 639)),
            line(224, 649),
            line(224, 519),
        ]
        + r[1][2:]
    )
    yield (0x34C3, 0xE0101), "cid02655 / 言", assembled([up, *r[2:]])
    # MJ016916 has 大 instead of 犬 below 目. Remove just the detached dot.
    r = take("狊", "cid25895")
    yield (0x72CA, 0xE0100), "cid25895 / 大", assembled(r[1:])
    # MJ016137 omits just the detached dot of 戈 on the right of 瀐.
    r = take("瀐", "cid24534")
    yield (0x7010, 0xE0101), "cid24534 / 戈", assembled(r[:3] + r[4:])

    # The two falling strokes in MJ015676 point the same way.
    # Repeat the left-falling stroke of 兼, including the original shoulder.
    water = take("溓", "cid23845")
    r = take("㻩", "cid05462")
    p = r[1]
    stem = p[:36] + remap(p[31:36], lambda x, y: (x - 190, y)) + p[36:]
    yield (
        (0x6E93, 0xE0102),
        "cid23845 + 㻩 cid05462 / 兼",
        assembled([*water[:3], stem, *r[2:7]]),
    )

    # MJ007892: keep the two counters of 即 and use the parallel
    # terminals from the traditional food radical in 餌.
    r = take("即", "cid11725")
    food = take("餌", "cid44317")[6]
    p = r[2]
    end = remap(
        food[:17],
        lambda x, y: (
            118 if x == 113 else 182 if x == 175 else x + 42,
            round(1.11 * y + 15),
        ),
    )
    left = [start(118, 796)] + end[1:16] + p[9:20] + [("closePath", ())]
    yield (
        (0x5373, 0xE0102),
        "cid11725 + 餌 cid44317",
        assembled([r[0], r[1], left, r[3]]),
    )

    # On MJ007688 the lower ends of the two stems of 廿
    # finish flush with the crossbar.
    r = take("勒", "cid11460")
    p = r[0]
    ledge = [
        line(489, 563),
        curve((503, 563), (513, 568), (516, 579)),
        curve((495, 604), (469, 629), (469, 629)),
        line(439, 593),
        line(424, 593),
    ]
    flat = (
        p[:30]
        + ledge
        + p[34:52]
        + [line(167, 593), line(33, 593), line(42, 563)]
        + p[56:]
    )
    yield (0x52D2, 0xE0102), "cid11460 / 廿", assembled([flat, *r[1:]])

    # MJ059388 has the same flush joint in 勤. Its Japanese
    # compatibility form is reached via the registered U+FA34.
    r = take("勤", "cid58846")
    p = r[1]
    # Remove the shorter of the two lower horizontals. Preserve an
    # open gap below 廿 on MJ059388 and a full-width bar on MJ059389.
    upper = [start(210, 582)] + p[14:40] + [("closePath", ())]

    def adjust(x, y):
        return x, round(y * 1.18 - 132) if 224 < y <= 545 else y

    def lower(body):
        return remap(
            [
                start(521, 342),
                *body,
                line(267, 275),
                *p[50:53],
                line(267, 49),
                *p[58:64],
                line(327, 246),
                *p[4:8],
                ("closePath", ()),
            ],
            adjust,
        )

    body = p[8:12] + p[42:49]
    n = lower(body)
    counters = [remap(r[j], adjust) for j in [3, 4, 5]]
    yield (
        (0x52E4, 0xE0104),
        "勤 cid58846 / 廿",
        assembled([r[0], upper, n, r[2], *counters]),
    )
    linked = (
        p[8:14]
        + [
            line(495, 582),
            curve((509, 582), (519, 587), (522, 598)),
            curve((505, 623), (480, 646), (480, 646)),
            line(458, 611),
            line(455, 611),
        ]
        + p[18:36]
        + [line(149, 611), line(39, 611), line(48, 582)]
        + p[40:49]
    )
    yield (
        (0x52E4, 0xE0105),
        "勤 cid58846 / 廿一",
        assembled([r[0], lower(linked), r[2], *counters]),
    )

    # MJ000988: the upper bar of 㡛 is split. Reset the serif on
    # the inner end of the left bar. The corner underneath the
    # diagonals extends upwards on the left of the horizontal.
    r = take("㡛", "cid03667")
    p = r[5]
    left = (
        [start(561, 718)]
        + p[8:19]
        + [
            line(632, 688),
            curve((645, 688), (654, 693), (657, 704)),
            curve((640, 725), (610, 750), (610, 750)),
            line(589, 718),
            ("closePath", ()),
        ]
    )
    right = p[:7] + [line(676, 718), line(684, 688)] + p[19:]
    p = r[4]
    corner = (
        [
            start(411, 576),
            line(411, 320),
            line(423, 320),
            curve((452, 320), (470, 333), (470, 348)),
        ]
        + remap(
            p[9:15],
            lambda x, y: (x - 48 if x < 550 else x + 24, 545 if y == 494 else y),
        )
        + [curve((494, 547), (503, 554), (505, 565)), ("closePath", ())]
    )
    shoulder = take("俗", "cid10189")[2]
    sweep = remap(
        shoulder[5:10],
        lambda x, y: (round(514 + (x - 267) * 0.465), round(423 + (y - 250) * 0.41)),
    )
    middle = [
        start(696, 565),
        *sweep[:4],
        curve((564, 445), (625, 482), (661, 526)),
        curve((700, 505), (740, 471), (760, 443)),
        curve((811, 410), (839, 490), (670, 538)),
        line(696, 565),
        ("closePath", ()),
    ]
    yield (
        (0x385B, 0xE0100),
        "cid03667 + 俗 cid10189",
        assembled([*r[1:4], r[6], left, right, corner, middle]),
    )

    # MJ043650 joins the two upper bars of the lower component.
    # 咢 supplies the long crossbar and right hook, 笆 the entire 竹.
    bamboo = take("笆", "cid29600")
    p = take("咢", "cid61738")[0]
    base = p[:9] + [line(232, 106), line(300, 100), line(328, 190)] + p[13:]
    yield (
        (0x25AE1, 0xE0100),
        "笆 cid29600 + 咢 cid61738",
        assembled([*bamboo[3:5], base]),
    )

    # MJ058495 has separate upper bars and a long right-hand terminal
    # on the horizontal under the three stems. Keep the 木 intact.
    r = take("𫟒", "cid61602")
    p = r[0]
    left = (
        p[:7]
        + [
            line(449, 710),
            curve((462, 710), (471, 715), (474, 727)),
            curve((449, 751), (407, 785), (407, 785)),
            line(370, 740),
        ]
        + p[21:]
    )
    right = [start(515, 740), line(522, 710)] + p[7:21] + [("closePath", ())]
    p = r[4]
    body = (
        p[:7]
        + [
            line(892, 328),
            curve((907, 328), (917, 333), (920, 344)),
            curve((894, 368), (853, 403), (853, 403)),
            line(815, 358),
            line(788, 358),
        ]
        + p[11:]
    )
    yield (0x2B7D2, 0xE0102), "cid61602 / 艹", assembled([left, right, *r[1:4], body])


def post_adjustment(row):
    """MJ032670 has four uprights on the right side of 𡁖."""
    if row["keys"] != "21056" or row["slot"] != "1":
        return ""
    check(
        row["version"] == "1.001"
        and row["region"] == "JP"
        and row["donor"] == "曗"
        and row["cid"] == "cid21052"
        and row["rings"] == "4,5"
        and row["axis"] == "-",
        "Unexpected upper strokes for 𡁖",
    )
    return "上部を四本の縦画に変更"


def upper_posts(strokes):
    """Replace the diagonals of 曗 with short uprights on the adjacent stems."""
    check(len(strokes) == 6, "Unexpected contour count for cid21052")
    p = strokes[4]
    check(
        len(p) == 67
        and p[23] == line(841, 649)
        and p[30] == line(724, 805)
        and p[37] == line(539, 841)
        and p[38] == line(539, 649),
        "Unexpected stem structure for cid21052",
    )
    # Keep the two central stems and the long crossbar. The outer two
    # stop above it, each joined to its neighbour by a short horizontal.
    return (
        p[:24]
        + [
            line(724, 649),
            line(724, 696),
            line(795, 696),
            line(795, 677),
            line(808, 677),
            curve((828, 677), (850, 689), (850, 696)),
            line(850, 770),
            curve((871, 774), (880, 783), (881, 795)),
            line(795, 805),
            line(795, 726),
            line(724, 726),
        ]
        + p[30:38]
        + [
            line(539, 726),
            line(454, 726),
            line(454, 770),
            curve((475, 774), (484, 783), (485, 795)),
            line(399, 805),
            line(399, 667),
            line(412, 667),
            curve((431, 667), (454, 678), (454, 685)),
            line(454, 696),
            line(539, 696),
        ]
        + p[38:]
    )


def connect_stems(rows, segments):
    """Use the terminals from 蔑 between 曇 and 筸 on selected variants."""
    key = rows[0]["keys"]
    if key not in ("23026", "240B8", "27B6B"):
        return "", segments
    offset = {"23026": 1, "240B8": 2, "27B6B": 3}[key]
    check(len(segments) >= offset + 3, f"Missing donors for {key}")
    upper, legs, foot = segments[offset : offset + 3]
    check(
        [
            (r["donor"], r["region"], r["version"], r["cid"], r["rings"])
            for r in rows[offset : offset + 3]
        ]
        == [
            ("曇", "TC", "2.003", "cid20541", "6,7,8"),
            ("蔑", "TC", "1.001", "cid35826", "0,7"),
            ("筸", "JP", "2.003", "cid29830", "1"),
        ]
        and (len(upper), len(legs), len(foot)) == (26, 24, 23),
        f"Unexpected stem donors for {key}",
    )
    left, right = legs[:11], legs[11:]
    wall = upper[5:21]

    def point(path, j):
        return path[j][1][-1]

    a, b = point(left, 1)[0], point(left, 5)[0]
    c, d = point(right, 4)[0], point(right, 8)[0]
    y = point(foot, 7)[1]
    top = point(wall, 1)[1]
    check(
        point(foot, 8)[0] < a < b < c < d < point(foot, 7)[0]
        and point(wall, 1)[0] < a
        and d < point(wall, 2)[0]
        and y < point(left, 1)[1] < point(left, 8)[1] < top,
        f"Unordered joints for {key}",
    )
    # The same pair of stems can join just the top (𣀦), just the
    # bottom (𤂸), or both bars (𧭫, leaving a closed counter).
    if key == "23026":
        attachment = (
            wall[:2]
            + [line(a, top)]
            + left[8:10]
            + [line(*point(left, 0))]
            + left[1:5]
            + [line(b, top), line(c, top)]
            + right[5:12]
            + [line(*point(right, 0)), right[1], line(d, top)]
            + wall[2:]
        )
        merged = upper[:5] + attachment + upper[21:]
        return "二本の縦画を上の横画に接続", [
            *segments[:offset],
            merged,
            *segments[offset + 2 :],
        ]

    start_bar = foot[:8] + [line(d, y)] + right[8:12] + [line(*point(right, 0))]
    end_bar = left[8:10] + [line(*point(left, 0)), left[1], line(a, y)] + foot[8:]
    head = list(segments[:offset])
    if key == "27B6B":
        bridge = [right[1], line(d, top)] + wall[2:15] + [wall[1], line(a, top)]
        counter = [
            start(c, top),
            line(c, y),
            line(b, y),
            line(b, top),
            ("closePath", ()),
        ]
        merged = upper[:5] + upper[21:] + counter + start_bar + bridge + end_bar
        label = "二本の縦画を上下の横画に接続"
    else:
        bridge = right[1:5] + [line(c, y), line(b, y)] + left[5:8]
        head.append(upper)
        merged = start_bar + bridge + end_bar
        label = "二本の縦画を下の横画に接続"
    return label, [*head, merged, *segments[offset + 3 :]]

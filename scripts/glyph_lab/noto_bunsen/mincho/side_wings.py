"""Tall 羽 in the extension blocks, using two detached sweeps per side."""

from .alternates import END, curve, line, remap, start
from .boats import boat
from .fragments import fit
from .lower_feathers import pair
from .registered_forms import finish
from .singles import Drawing, ink


def upright_wings(s, x, r, b=-77, t=815):
    out = []
    for j, p in enumerate(s.part("翊", 31991, keep=(1, 2))):
        left = x + (r - x) * j // 2
        right = left + (r - x) // 2 - 5
        height = t - b
        stem = [start(*p[4][1][0]), *p[5:19], END]
        low = [*p[:4], END]
        high = [start(*p[20][1][0]), *p[21:24], END]
        (main,) = fit([stem], left + 2, b, right, t)
        edge = main[0][1][0][0]
        top = fit(
            [high],
            left - 2,
            b + round(height * 0.543),
            edge - 22,
            b + round(height * 0.845),
        )
        bottom = fit(
            [low],
            left - 5,
            b + round(height * 0.185),
            edge - 22,
            b + round(height * 0.55),
        )
        out.extend([main, *ink(top, 9, 1), *ink(bottom, 9, 1)])
    return out


def draw(original):
    s = Drawing(original)
    note = "羽は左右それぞれに二本の左払い"
    for c, cid, keep, r in (
        ("䎀", 6705, (0, 3), 430),
        ("䎂", 6707, (4, 5), 446),
        ("䎈", 6713, (3, 4, 5, 6, 7), 458),
        ("䎌", 6717, (2, 3), 444),
        ("䎍", 6718, (2, 3, 4, 5, 6), 451),
        ("䎒", 6723, (0, 1, 4, 5), 433),
        ("䎓", 6724, (2, 3, 4, 5), 432),
        ("䣁", 8168, (2,), 615),
        ("𦏵", 60799, (2, 4), 525),
    ):
        yield finish(
            s, c, "左の" + note, upright_wings(s, 36, r), s.part(c, cid, keep=keep)
        )
    for c, cid, keep, x in (
        ("䎁", 6706, (4, 5), 456),
        ("䎄", 6709, (2, 3, 4), 451),
        ("䎅", 6710, (4, 5, 6), 411),
        ("䎊", 6715, (2, 3, 4), 490),
        ("䎐", 6721, (4, 5, 6), 480),
        ("䎗", 6728, (2, 3, 4, 5, 6, 7), 556),
        ("𦒈", 60809, (0, 3, 4, 5, 8, 9, 10, 11), 511),
        ("𨦫", 61215, (2, 3, 6), 448),
    ):
        left = s.part(c, cid, keep=keep)
        if c == "𦒈":
            left[0] = remap(left[0], lambda a, b: (a + 10 if a < 210 else a, b))
        if c == "䎄":
            left[0] = remap(left[0], lambda a, b: (a, b + 13))
        yield finish(s, c, "右の" + note, left, upright_wings(s, x, 970))
    p = s.glyph("䎔", 6725)
    yield finish(
        s,
        "䎔",
        "尃は右肩に点。" + note,
        upright_wings(s, 36, 467),
        remap(p[0], lambda u, v: (u - 7, v + 12)),
        p[1],
        p[4:9],
    )
    yield finish(
        s, "䎇", "舟偏の下は縦画。右の" + note, boat(s, 414), upright_wings(s, 436, 963)
    )
    yield finish(
        s,
        "䍾",
        "开と羽。" + note,
        s.part("刑", 11163, 33, -72, 449, 812, keep=(2, 3)),
        upright_wings(s, 479, 969),
    )
    yield finish(
        s,
        "䎃",
        "冉と羽。" + note,
        s.part("冉", 10954, 32, -75, 469, 831),
        upright_wings(s, 494, 964),
    )
    yield finish(
        s,
        "䎉",
        "羽と戍。" + note,
        upright_wings(s, 35, 435),
        ink(s.part("戍", 18532, 430, -82, 965, 838), 5, 1),
    )
    yield finish(
        s,
        "䎋",
        "吿の縦画を下の横画から出す。" + note,
        s.part("吿", 12027, 38, -45, 469, 835),
        upright_wings(s, 481, 960),
    )
    p = s.glyph("䎏", 6720)
    yield finish(
        s,
        "䎏",
        "含の今は人の下に横画。" + note,
        [*p[2][:5], *p[2][7:]],
        s.cross(191, 346, 544, 0.43),
        remap(p[3], lambda x, y: (x + 19 if x < 120 else x, y - 27 if y < 341 else y)),
        p[4:6],
        upright_wings(s, 504, 966),
    )
    yield finish(
        s,
        "䎑",
        "羽と彔。" + note,
        upright_wings(s, 36, 459),
        s.part("彔", 17328, 460, -77, 963, 827),
    )
    blue = s.part("靑", 43531, 444, -76, 976, 838)
    blue[0] = [start(*blue[0][-2][1][0]), *blue[0][1:-2], END]
    yield finish(
        s,
        "𦑊",
        "羽の右は靑。下の囲みの中に縦画。" + note,
        upright_wings(s, 34, 461),
        blue,
    )
    p = s.glyph("𦏸", 60800)[2]
    right = [
        *p[:24],
        line(840, 592),
        line(840, 292),
        curve((840, 277), (835, 270), (820, 270)),
        line(754, 274),
        line(754, 257),
        curve((799, 251), (812, 231), (813, 200)),
        curve((885, 210), (896, 238), (896, 282)),
        line(896, 587),
        *p[28:],
    ]
    yield finish(
        s,
        "𦏸",
        "也の右端は縦に下ろしてはねる。" + note,
        upright_wings(s, 35, 454),
        right,
    )
    p = s.glyph("𦒄", 60808)
    left = [
        *p[3][:10],
        line(538, 449),
        line(444, 437),
        line(465, 372),
        line(489, 396),
        line(538, 414),
        *p[3][14:17],
        line(593, 436),
        line(672, 465),
        line(669, 481),
        line(593, 459),
        *p[3][23:],
    ]
    yield finish(
        s,
        "𦒄",
        "彗の左下の一画を右上がりに。" + note,
        upright_wings(s, 36, 422),
        p[2],
        left,
        remap(p[4], lambda x, y: (x + 17 if x < 746 else x, y)),
    )
    p = s.glyph("䎎", 6719)
    e = p[3]
    yield finish(
        s,
        "䎎",
        "羽と耴。" + note,
        upright_wings(s, 33, 422),
        [start(775, 736), *p[2][2:14], line(831, 736), END],
        [*e[:2], line(431, 749), line(440, 720), *e[24:34], *e[37:]],
        p[5:],
    )
    a, b, c = s.part("䎘", 6730, keep=(2, 4, 5))
    bottom = [
        *a[:77],
        line(358, 254),
        line(368, 254),
        curve((386, 254), (403, 267), (405, 271)),
        line(405, 279),
        *a[81:],
    ]
    yield finish(
        s,
        "䎘",
        "肅の右に羽。" + note,
        fit([bottom, b, c], 32, -76, 535, 830),
        upright_wings(s, 558, 970),
    )
    p = s.glyph("䎙", 6731)
    roof = [*p[7][:38], *p[7][42:]]
    yield finish(
        s,
        "䎙",
        "宀の頭は縦画。" + note,
        remap(p[2], lambda x, y: (x, y - 6)),
        remap(p[3], lambda x, y: (x, y - 15)),
        p[4],
        roof,
        s.upright(262, 723, 848, 59),
        p[8:],
        upright_wings(s, 561, 970),
    )
    top = []
    for v in s.part("翟", 32035, 64, 401, 911, 824, keep=(0, 1)):
        top.append([start(*v[5][1][0]), *v[6:21], END])
        top.append([*remap(v[:4], lambda x, y: (x - 10, y)), END])
    yield finish(s, "䍿", "羽の下は王。" + note, top, s.part("䍿", 6704, keep=(2,)))
    e, f = s.part("䎝", 6735, keep=(4, 5))
    yield finish(
        s,
        "䎝",
        "耂の下の" + note,
        e,
        [*f[:28], line(308, 545), *f[31:]],
        ink(s.part("羽", 58823, 67, -78, 925, 362, variant=0), 0, 4),
    )
    yield finish(
        s,
        "䎕",
        "火を二つと冖。その下の" + note,
        s.part("勞", 11479, 58, 490, 920, 838, keep=(0, 1, 2, 3, 6, 7)),
        s.part("勞", 11479, 42, 358, 962, 493, keep=(5,)),
        pair(s, 97, -77, 830, 363),
    )
    yield finish(
        s,
        "𨌺",
        "車偏の右は人の下に羽。" + note,
        s.part("𨌺", 61154, 415, 505, 977, 836, keep=(2,)),
        s.part("𨌺", 61154, 32, -77, 415, 837, keep=(3, 4, 5, 6, 7)),
        upright_wings(s, 433, 963, -77, 512),
    )
    yield finish(
        s,
        "䡪",
        "車偏。扇の戸は左払いで書き始める。" + note,
        s.part("転", 39714, 29, -77, 375, 835, keep=(2, 3, 4, 5, 6)),
        s.part("扇", 62230, 355, -78, 969, 835, variant=1),
    )
    yield finish(
        s,
        "𥔱",
        "石偏。扇の戸は左払いで書き始める。" + note,
        s.part("𥔱", 60637, 29, -51, 370, 781, keep=(6, 7)),
        s.part("扇", 62230, 325, -78, 963, 835, variant=1),
    )

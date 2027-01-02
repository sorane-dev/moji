"""The open left stroke of 爫 and the doubled rising strokes inside 羽."""

from .alternates import END, curve, line, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def claw(s, left, bottom, right, top=840, dx=10, dy=4):
    return ink(s.part("爫", 25632, left, bottom, right, top), dx, dy)


def wings(s, left, bottom, right, top, dx=5, dy=4):
    return ink(s.part("羽", 58823, left, bottom, right, top, variant=0), dx, dy)


def draw(original):
    s = Drawing(original)
    note = "爫の初画の左端から左へ払い、下は二点"
    for ch, cid, k, box in (
        ("㛵", 3273, 4, (412, 577, 962, 841)),
        ("娐", 14570, 4, (436, 598, 967, 837)),
        ("㼏", 5508, 4, (37, 437, 545, 831, 10, 1)),
        ("䧌", 8447, 4, (377, 473, 962, 838, 8, 1)),
        ("㲗", 4814, 4, (34, 535, 493, 837, 9, 1)),
    ):
        yield finish(s, ch, note, s.glyph(ch, cid)[k:], claw(s, *box))
    yield finish(
        s,
        "㸒",
        note + "。その下の壬は下の横画を長くする",
        claw(s, 94, 481, 913, 836, 5, 3),
        s.part("朢", 20704, 68, -42, 944, 435, keep=(4,)),
    )
    for ch, cid, i, box in (
        ("㣪", 3814, 4, (352, 590, 933)),
        ("䁔", 5849, 3, (389, 591, 956)),
        ("愋", 18037, 6, (392, 589, 945)),
        ("䭡", 8875, 12, (474, 634, 953)),
    ):
        v = s.glyph(ch, cid)
        p = v[i]
        v[i] = p[:2] + p[7:]
        if ch == "䭡":
            v[7:11] = ink(
                fit(
                    s.part("飯", 58839, keep=(0, 1, 2, 3), variant=0), 30, -70, 414, 827
                ),
                3,
                0,
            )
        selected = (
            v
            if ch != "䭡"
            else [
                v[0],
                *v[2:5],
                *v[7:],
            ]
        )
        yield finish(
            s,
            ch,
            note,
            selected if ch == "䭡" else v[3:],
            claw(s, *box),
            variation=0 if ch == "䭡" else None,
        )
    for ch, cid, i, omit, box in (
        ("漞", 24107, 6, (0, 1, 2), (381, 612, 955)),
        ("䮭", 8956, 11, (4, 5, 6), (471, 581, 959)),
    ):
        v = s.glyph(ch, cid)
        p = v[i]
        v[i] = [start(*p[3][1][0]), *p[4:35], END]
        yield finish(
            s,
            ch,
            note,
            [path for ix, path in enumerate(v) if ix not in omit],
            claw(s, *box),
        )
    p, _, a, b, c = s.glyph("棦", 21397)
    yield finish(
        s,
        "棦",
        note,
        claw(s, 439, 607, 934),
        a,
        b,
        c,
        p[:7] + [line(446, 580)] + p[19:22] + [line(393, 414), line(401, 385)] + p[24:],
    )
    a, b, c, d, e, _f, x, p, y, q, z = s.glyph("䃣", 5999)
    yield finish(
        s,
        "䃣",
        note,
        claw(s, 429, 613, 971),
        [start(*p[3][1][0]), *p[4:31], END],
        q[:25] + [q[30], END],
        b,
        c,
        d,
        e,
        x,
        y,
        z,
    )
    yield finish(
        s,
        "噅",
        note,
        claw(s, 394, 597, 949),
        s.part("噅", 12845, keep=(1, 2, 3, 4, 8, 9, 10, 11, 12)),
    )
    _, _, _, a, p, b, c, d = s.glyph("䴸", 9371)
    yield finish(
        s,
        "䴸",
        note,
        claw(s, 502, 526, 962),
        [start(469, 729), *p[3:26], END],
        a,
        b,
        c,
        d,
    )
    note = "羽の内側は左右とも二本の左払い"
    for ch, cid, keep, box in (
        ("䈵", 6357, (2, 3, 6, 7), (74, -84, 934, 292, 2, 6)),
        ("䨒", 8521, (2, 3, 4, 5, 8), (64, -77, 937, 464, 1, 6)),
        ("𦑩", 60807, (2, 3, 4, 5, 6), (33, -73, 399, 811, 9, 1)),
    ):
        yield finish(s, ch, note, s.part(ch, cid, keep=keep), wings(s, *box))
    top = s.part("笋", 29612, 31, 591, 962, 842, keep=(3, 4))
    yield finish(
        s,
        "䈳",
        "竹冠の下は開いた枠に横二本。羽の左右に左払いを二本ずつ",
        top,
        s.part("溻", 23915, 173, 352, 830, 587, keep=(3, 4, 8)),
        wings(s, 76, -78, 933, 331, 2, 5),
    )
    p = s.glyph("䎚", 6732)
    yield finish(
        s,
        "䎚",
        note,
        wings(s, 32, -77, 409, 807, 10, 1),
        [p[i] for i in (0, 1, 2, 5, 6, 7)],
        s.part("愛", 18069, 434, -27, 528, 145, keep=(0,)),
    )
    p = s.glyph("䎖", 6727)
    top = ink(s.part("八", 10910, 23, 521, 523, 835), 9, 7)
    v = fit([p[3], p[6][:12] + [line(488, 673), END], p[7], p[8]], 86, 349, 449, 612)
    yield finish(
        s,
        "䎖",
        "曾の頭は八、羽の内側は左右とも二本の左払い",
        top,
        ink(v, 3, 2),
        s.part("䎖", 6727, 95, -75, 466, 324, keep=(9, 10, 11)),
        wings(s, 523, -73, 967, 815, 9, 1),
    )
    yield finish(
        s,
        "䈯",
        "竹冠の下は匕を書く眞",
        s.part("䈯", 6351, keep=(7, 8)),
        ink(s.part("眞", 27817, 40, -84, 996, 586), 1, 5),
    )
    yield finish(
        s,
        "䈦",
        "凶の下は儿、その下に夂",
        s.part("䈦", 6342, keep=(6, 7)),
        s.part("䈦", 6342, 138, 377, 864, 610, keep=(2, 3)),
        ink(s.part("禿", 28946, 61, 211, 951, 428, keep=(0, 1)), 2, 6),
        ink(s.part("䈦", 6342, 50, -77, 962, 236, keep=(4, 5)), 1, 4),
    )
    for ch, cid, left, right, keep in (
        ("䈾", 6366, (411, 448, 582, 571), (769, 425, 945, 564), range(2, 8)),
        ("䵀", 9379, (493, 668, 628, 814), (787, 644, 977, 811), (0, 1, *range(4, 12))),
    ):
        v = s.glyph(ch, cid)
        if ch == "䈾":
            v[2] = v[2][:20] + [
                line(376, 413),
                curve((389, 413), (398, 418), (401, 429)),
                curve((385, 455), (336, 498), (336, 498)),
                END,
            ]
        yield finish(
            s,
            ch,
            "小の左右を外に開く",
            [v[j] for j in keep],
            ink(s.part("小", 15709, *left, keep=(1,)), 6, 4),
            ink(s.part("小", 15709, *right, keep=(0,)), 6, 4),
        )
    for ch, cid, keep, donor, part, box in (
        ("䙖", 7521, (8,), "崩", 62155, (352, -79, 955, 843)),
        ("䨜", 8532, (0, 1, 2, 3, 10), "朋", 62301, (31, -85, 934, 454)),
    ):
        yield finish(
            s,
            ch,
            "朋は左右の月の中にそれぞれ点が二つ",
            s.part(ch, cid, keep=keep)
            if ch != "䙖"
            else s.part("衫", 36660, 29, -74, 369, 839, keep=(3,)),
            ink(s.part(donor, part, *box, variant=1), 3, 3),
        )

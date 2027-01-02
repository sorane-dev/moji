"""Turned feet on selected right-hand components, 丬 and upright caps."""

from .alternates import END, line, start
from .cavities import crown
from .fragments import fit
from .registered_forms import finish
from .shimesu import cap
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    for ch, radical, left in (("㥄", "忄", 317), ("㱥", "歹", 347)):
        if radical == "忄":
            side = s.part("忄", 17520, 33, -79, 322, 837)
        else:
            p = s.glyph("㱥", 4763)[4]
            side = fit([p[:16] + [line(409, 559), *p[37:]]], 37, -73, 398, 819)
        yield finish(
            s,
            ch,
            "夌の中ほどを儿に",
            side,
            ink(s.part("凌", 11056, left, -79, 966, 835, keep=(2, 3, 4)), 2, 2),
        )
    for ch, cid, keep, tip in (
        ("㛬", 3264, (2, 5), 378),
        ("䡜", 8061, (4, 5, 6, 7, 8), 424),
    ):
        yield finish(
            s,
            ch,
            "坴の上の土の下に儿",
            s.part(ch, cid, 36, -79, 406 if ch == "㛬" else 443, 839, keep=keep),
            ink(s.part("陸", 43053, tip, -49, 970, 838, keep=(0, 1)), 2, 1),
        )
    for ch, cid, index, x, y, r, t in (
        ("㣭", 3817, 1, 664, 346, 932, 507),
        ("䁓", 5847, 1, 689, 347, 947, 505),
        ("䎫", 6749, 1, 694, 347, 950, 505),
        ("㯶", 4647, 1, 701, 302, 953, 448),
        ("䞭", 7880, 0, 683, 454, 942, 596),
    ):
        p = s.glyph(ch, cid)
        if ch in "㣭䁓䎫":
            k = 3 if ch == "㣭" else 2
            u = p[k]
            p[k] = u[:7] + [
                line(u[6][1][0][0], 492),
                line(u[15][1][0][0], 492),
                *u[15:],
            ]
        if ch == "㯶":
            u = p[5]
            p[5] = u[:22] + [line(430, 436), line(930, 436), *u[30:]]
        yield finish(
            s,
            ch,
            "中段の右払いを縦から右にはねる",
            p[:index] + p[index + 1 :],
            ink(s.part("俊", 10169, x, y, r, t, keep=(0,)), 2, 4),
        )
    yield finish(
        s,
        "䛎",
        "言の上を横画に、穴の下は儿",
        s.part("計", 37518, 33, -77, 392, 803, keep=(0, 1, 2, 3, 5, 6)),
        s.part("穴", 29262, 412, 484, 972, 837, keep=(2,)),
        ink(s.part("儿", 10839, 344, -70, 961, 542), 5, 3),
    )
    yield finish(
        s,
        "㗧",
        "穴冠を縦画で始め、下を儿に",
        s.part("㗧", 2966, keep=(4, 5)),
        s.part("窒", 29339, 336, -42, 972, 832),
    )
    yield finish(
        s,
        "㙀",
        "旁を儿の究に",
        s.part("㙀", 3063, 38, 52, 375, 810, keep=(3,)),
        ink(s.part("究", 29268, 342, -76, 964, 838), 3, 1),
    )
    yield finish(
        s,
        "㤾",
        "冖の下は儿",
        s.part("㤾", 3901, 32, -78, 338, 838, keep=(2, 3, 4)),
        s.part("深", 23586, 301, -79, 971, 821, keep=(3, 4)),
    )
    yield finish(
        s,
        "㻠",
        "旁は儿の下に犬",
        s.part("㻠", 5450, 34, 18, 378, 795, keep=(6,)),
        ink(s.part("突", 58877, 354, -76, 964, 837, variant=1), 3, 1),
    )
    yield finish(
        s,
        "㡧",
        "穴冠に儿、その下に登",
        s.part("㡧", 3680, 61, -78, 366, 838, keep=(8,)),
        crown(s, 521, 390, 956),
        ink(s.part("登", 27569, 378, -49, 969, 527), 5, 4),
    )
    a = s.glyph("䆪", 6208)
    p = a[4]
    yield finish(
        s,
        "䆪",
        "光の中に儿の空",
        a[0],
        s.part("䆪", 6208, 297, 537, 417, 761, keep=(1,)),
        [start(918, 131), *p[10:17], line(417, 427), line(372, 474), *p[25:45], END],
        ink(s.part("空", 29278, 466, 127, 885, 838), 8, 2),
    )
    a = s.glyph("㝍", 3377)
    yield finish(s, "㝍", "宀の頭を縦画に", a[0], cap(s, 465, 680, 840), a[2:])
    yield finish(
        s,
        "㾁",
        "疒の頭を縦に、朮の下は儿",
        s.part("㾁", 5625, keep=(2, 4)),
        cap(s, 544, 679, 840),
        s.part("朮", 20725, 278, -77, 950, 641),
    )
    yield finish(
        s,
        "㽿",
        "疒の頭を縦に、瓜の中は下端を左へ伸ばす",
        s.part("㽿", 5623, keep=(1, 3)),
        cap(s, 550, 688, 841),
        s.part("瓜", 26766, 210, -76, 948, 645),
    )
    yield finish(
        s,
        "㦃",
        "旁の上部を文の產に",
        s.part("㦃", 3973, 35, -79, 342, 839, keep=(3, 4, 5)),
        ink(s.part("產", 26934, 290, -72, 967, 837), 2, 1),
    )
    yield finish(
        s,
        "𥧌",
        "穴冠の下を丬と未に",
        s.part("𥧌", 60693, keep=(0,)),
        ink(s.part("壮", 13962, 52, -78, 346, 516, keep=(0, 2)), 5, 5),
        ink(s.part("未", 20720, 342, -80, 970, 518), 5, 3),
    )

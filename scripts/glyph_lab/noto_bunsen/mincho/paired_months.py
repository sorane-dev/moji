"""Select 朋 and 朝 by the marks inside each 月, including smaller inset forms."""

from .alternates import curve, line, remap
from .registered_forms import finish
from .singles import Drawing


def friends(s, *box):
    # Leave white space to the right of each dot, even in a narrow left part.
    p = s.part("倗", 10291, *box, keep=(0, 1, 2, 3, 5, 6))
    tight = box[2] - box[0] < 600 and box[3] - box[1] > 600
    for j in range(4):
        x, y = p[j][1][1][0]
        p[j] = remap(
            p[j],
            lambda u, v, x=x, y=y: (
                x - 9 + round(0.91 * (u - x)),
                y + round((0.74 if tight else 0.97) * (v - y)),
            ),
        )
    return p


def collapse(s, *box):
    p = s.part("崩", 62155, *box, variant=1)
    for j in range(4):
        x, y = p[j][1][1][0]
        p[j] = remap(
            p[j],
            lambda u, v, x=x, y=y: (
                x - 16 + round(1.08 * (u - x)),
                y + round(0.94 * (v - y)),
            ),
        )
    return p


def draw(original):
    s = Drawing(original)
    for ch, cid, keep, box in (
        ("㥊", 3913, (0, 1, 2), (292, -78, 964, 816)),
        ("𨂃", 61124, (6, 7), (320, -77, 968, 805)),
    ):
        yield finish(
            s,
            ch,
            "右は朋。二つの月はどちらも中を二点にする",
            s.part(ch, cid, keep=keep),
            friends(s, *box),
        )
    yield finish(
        s,
        "䙀",
        "衣偏の頭は縦画、二つの月はどちらも中を二点にする",
        s.part("衫", 36660, 30, -79, 374, 834, keep=(3,)),
        friends(s, 310, -78, 968, 806),
    )
    yield finish(
        s,
        "䣙",
        "左は崩。二つの月はどちらも中を二点にする",
        collapse(s, 38, -74, 646, 832),
        s.part("䣙", 8193, keep=(1,)),
    )
    foot = s.glyph("㽰", 5605)[0]
    foot[22:26] = [
        curve((681, -5), (748, -66), (887, -66)),
        line(938, -66),
        curve((944, -39), (958, -12), (979, -10)),
        line(979, 2),
        curve((890, 0), (811, 4), (766, 56)),
    ]
    yield finish(
        s,
        "㽰",
        "左は朋。月の中は二点。疋の右下を水平にする",
        friends(s, 29, -75, 549, 806),
        foot,
    )
    month, cross, *day = s.part("朝", 62309, 288, -77, 964, 832, variant=1)
    cross = remap(cross, lambda x, y: (x - 20 if y <= 227 and x > 530 else x, y))
    yield finish(
        s,
        "𢴿",
        "手偏の右に朝、月の中を二点にする",
        s.part("攏", 19821, 33, -79, 306, 836, keep=(1,)),
        month,
        cross,
        day,
    )
    yield finish(
        s,
        "𢽩",
        "左は朋。二つの月はどちらも中を二点にする",
        friends(s, 30, -75, 555, 810),
        s.part("㪁", 4246, 529, -79, 973, 835, keep=(1, 2)),
    )
    yield finish(
        s,
        "𣂤",
        "左は朋。二つの月はどちらも中を二点にする",
        friends(s, 28, -76, 551, 810),
        s.part("斸", 20101, 542, -80, 958, 826, keep=(5,)),
    )
    month, cross, *day = s.part("朝", 62309, 338, -77, 975, 832, variant=1)
    cross = remap(cross, lambda x, y: (x - 23 if y <= 227 and x > 550 else x, y))
    yield finish(
        s,
        "謿",
        "言偏は横画で始め、朝の月の内側に二点",
        s.part("謾", 38212, 36, -63, 322, 817, keep=(0, 1, 2, 3, 4, 5)),
        month,
        cross,
        day,
    )
    gold = s.part("鉦", 41483, 27, -66, 364, 835, keep=(0, 1, 3, 4))
    gold[3] = remap(gold[3], lambda x, y: (x + 14 if y >= 500 and x < 147 else x, y))
    yield finish(
        s,
        "錋",
        "金偏の右は朋。月の内側は左右とも二点",
        gold,
        friends(s, 308, -76, 966, 798),
    )
    yield finish(
        s,
        "蹦",
        "足偏の右は崩。月の内側は左右とも二点",
        s.part("蹦", 39484, keep=(7, 8)),
        collapse(s, 350, -76, 967, 831),
    )

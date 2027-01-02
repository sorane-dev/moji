"""The pair of strokes inside 鬲 and their distinct MJ forms."""

from .alternates import line, shift, start
from .cauldrons import twin_bows
from .chambers import paired
from .compact import cell
from .fragments import fit, solid
from .registered_forms import finish
from .singles import Drawing, ink
from .teeth import teeth


def frame(s, x=386, b=-77, r=966, t=830, *, cross=False):
    if cross:
        p = s.glyph("隔", 62892, 1)
        p[4] = fit([p[4]], 475, 179, 814, 350)[0]
        p[5] = shift(p[5], 0, -13)
        return fit(p[:6], x, b, r, t)
    return s.part("鬲", 45386, x, b, r, t)


def side(s, x=44, b=-77, r=510, t=821):
    p = s.glyph("鬴", 45391)
    p[10] = fit([p[10]], 156, -37, 389, 195)[0]
    return fit([p[0], *p[6:]], x, b, r, t)


def draw(original):
    s = Drawing(original)
    for ch, cid, keep, x, radical in (
        ("㣂", 3774, (2,), 407, "弓"),
        ("㬏", 4395, (6, 7, 8), 381, "日"),
        ("䃒", 5982, (6, 7), 420, "石"),
        ("䙐", 7515, (2, 7), 403, "衣"),
        ("䩹", 8630, (6, 7, 8, 9), 455, "革"),
        ("䮥", 8948, (0, 1, 2, 3, 6, 7, 8, 9), 448, "馬"),
        ("塥", 13724, (6,), 357, "土"),
        ("搹", 19413, (6,), 386, "手"),
        ("滆", 23940, (0, 1, 2), 337, "氵"),
    ):
        cross = ch in "㬏䮥"
        label = "乂の交差" if cross else "儿の折れ"
        yield finish(
            s,
            ch,
            radical + "の右は鬲。中に" + label + "を置き、その下は丁",
            s.part(ch, cid, keep=keep),
            frame(s, x, cross=cross),
        )
    yield finish(
        s,
        "䛿",
        "言偏は横画で始める。右は鬲で、囲みの中は儿と丁",
        s.part("計", 37518, 39, -76, 406, 821, keep=(0, 1, 2, 3, 5, 6)),
        frame(s, 424),
    )
    for ch, cid, keep, r, note in (
        ("䰙", 9071, (2, 3), 507, "支"),
        ("鬸", 45402, (6, 7, 8, 9, 10, 11, 12), 495, "留"),
        ("䣓", 8187, (2,), 613, "おおざと"),
    ):
        yield finish(
            s,
            ch,
            "鬲の中は儿と丁。右に" + note,
            side(s, r=r),
            s.part(ch, cid, keep=keep),
        )
    yield finish(
        s,
        "䰚",
        "鬲の中は儿と丁。右の文は縦画で始める",
        side(s, r=473),
        s.upright(658, 612, 838),
        s.part("䰚", 9072, keep=(7, 8)),
    )
    yield finish(
        s,
        "虉",
        "草冠を二つに分ける。下は鬲と鳥、囲みの中は儿と丁",
        paired(s, 44, 951, 664, 838),
        side(s, 53, -76, 516, 642),
        s.part("虉", 35714, keep=(0, 1, 2, 3, 7, 8, 9)),
    )
    yield finish(
        s,
        "曧",
        "日の下の融は鬲の中に乂と丁",
        s.part("曧", 20593, keep=(7, 8, 9)),
        frame(s, 55, -77, 562, 523, cross=True),
        s.part("曧", 20593, 571, -78, 961, 530, keep=(1, 2, 3)),
    )
    yield finish(
        s,
        "䰝",
        "鬲の中は儿と丁。右は曾の頭を八にし、田に丷を入れる",
        side(s, r=465),
        ink(s.part("兮", 10918, 432, 545, 971, 833, keep=(0, 2)), 4, 3),
        cell(s, 512, 299, 906, 608, stem=53),
        solid(683, 310, 734, 597),
        s.part("曾", 20633, 581, 348, 841, 543, keep=(0, 1)),
        s.part("䰝", 9075, 507, -76, 921, 274, keep=(7, 8, 9)),
    )

    yield from stacks(s)


def centre(s, b, t):
    return [
        side(s, 328, b, 691, t),
        *[s.part("弦", 17234, x, b, x + 253, t, keep=(2,)) for x in (38, 704)],
    ]


def pot(s, t):
    p = s.glyph("鬻", 45407)
    p[5][11] = line(726, 410)
    p[7] = fit([p[7]], 302, -73, 674, 92)[0]
    return fit([p[1], *p[4:]], 58, -77, 949, t)


def stacks(s):
    yield finish(s, "䰜", "左右の弓の間に鬲。囲みの中は儿と丁", *centre(s, -76, 823))
    yield finish(
        s,
        "𢑋",
        "二つの旡を並べる。下は弓と鬲と弓。囲みの中は儿と丁",
        s.part("僭", 10683, 43, 462, 516, 838, keep=(4,)),
        s.part("僭", 10683, 453, 464, 961, 838, keep=(3,)),
        *centre(s, -74, 429),
    )
    yield finish(
        s,
        "𥵰",
        "竹冠の下に木偏。鬲の中は乂の下に丁",
        s.part("笆", 29600, 37, 603, 955, 841, keep=(3, 4)),
        s.part("櫣", 22327, 36, -78, 379, 626, keep=(7,)),
        frame(s, 369, -77, 974, 637, cross=True),
    )
    yield finish(
        s,
        "𩰾",
        "沸の下は鬲。囲みの中は儿と丁",
        s.part("沸", 23118, 37, 462, 942, 839),
        pot(s, 479),
    )
    p = s.part("䰞", 9076, keep=(2, 3, 5, 6, 7))
    p[0] = [
        start(741, 701),
        line(683, 727),
        line(654, 615),
        line(644, 610),
        *p[1][28:52],
        line(679, 805),
        line(687, 775),
        *p[0][16:],
    ]
    p[1] = [
        *p[1][:27],
        line(620, 596),
        line(615, 608),
        *s.glyph("䰞", 9076)[2][4:14],
        line(645, 772),
        p[1][54],
        line(548, 753),
        *p[1][57:],
    ]
    p[4][4] = line(538, 751)
    yield finish(s, "䰞", "二つの弓の間に者。鬲の中は儿と丁", p, pot(s, 435))
    yield finish(
        s,
        "𩱖",
        "二つの弓の間に束。鬲の中は儿と丁",
        *twin_bows(s, 290, 723),
        s.part("束", 20789, 311, 457, 698, 838),
        pot(s, 444),
    )
    p = s.part("𩱳", 61443, keep=tuple(range(8)))
    p[4][2:6] = [line(525, 796), line(525, 838), line(466, 848), line(466, 796)]
    p[4][26:33] = [line(487, 596), line(527, 607)]
    yield finish(
        s, "𩱳", "二つの弓の間は齊。頭に縦画を置き、鬲の中は儿と丁", p, pot(s, 419)
    )

    for ch, x, r0, note in (
        ("㩵", 244, 294, "扌"),
        ("䡾", 293, 314, "車"),
    ):
        sidepart = (
            s.part("㩵", 4234, 21, -76, 275, 837, keep=(1,))
            if ch == "㩵"
            else s.part("軟", 39708, 32, -77, r0, 839, keep=(1, 2, 3, 4, 5))
        )
        p = s.glyph("巘", 16644)
        p[2] = fit([p[2]], 469, -58, 625, 95)[0]
        p[6][19:21] = shift(p[6][19:21], -16, 3)
        p[4][11] = line(619, 389)
        yield finish(
            s,
            ch,
            note + "の右に獻。鬲の中に儿と丁",
            sidepart,
            fit(p[:9], x, -77, 989, 836),
        )
    p = s.part("獻", 26187, 37, 308, 975, 837)
    p[0][4] = line(476, 629)
    p[3][11] = line(458, 581)
    p[3][14] = line(214, 581)
    p[5][23] = line(499, 485)
    p[2][9] = line(405, 402)
    p[2][0:2] = [start(259, 395), line(267, 368)]
    p[5][20:22] = shift(p[5][20:22], -8, 0)
    d = teeth(s, 293)
    d[8][2] = line(529, 87)
    d[6][2] = line(529, -22)
    yield finish(s, "齾", "獻の中は儿と丁のある鬲。下に齒", p, d)

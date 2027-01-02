"""Keep the two diagonals, the left rising stroke and centred serifs distinct."""

from .alternates import END, line, remap, start, window
from .chambers import paired
from .fragments import fit
from .narrow_tiles import tile_side
from .registered_forms import finish
from .singles import Drawing, ink


def strokes(s, box, split=False):
    a, p, _ = s.glyph("倂", 10255)
    if split:
        return fit([a[:5] + a[8:], p], *box)
    return fit([window(512, 333, 724, 583), [*p[:2], *p[5:]]], *box)


def separated(s, box):
    # The two serifs on the left each end before the stroke on the right.
    a, p, _ = s.glyph("倂", 10255)
    left = [
        start(623, 599),
        p[3],
        *p[4:21],
        line(625, 303),
        line(630, 319),
        a[11],
        *a[1:5],
        line(614, 583),
        END,
    ]
    right = [
        *p[:2],
        line(651, 612),
        line(659, 583),
        line(724, 583),
        line(724, 333),
        line(658, 333),
        line(666, 303),
        *p[21:],
    ]
    return fit([left, right], *box)


def gate(s):
    # Leave room below 門 for six strokes without thinning its three horizontals.
    bars = {
        452: 530,
        482: 560,
        600: 636,
        629: 665,
        743: 743,
        398: 490,
        403: 495,
        413: 505,
        418: 510,
        419: 511,
        424: 516,
    }

    def shorten(x, y):
        if 650 <= x <= 834 and y < 80:
            x += round((834 - x) * 0.42)
        return x, bars.get(y, y)

    return [remap(path, shorten) for path in s.glyph("門", 42696)]


def draw(original):
    s = Drawing(original)
    person = s.part("倂", 10255, keep=(2,))
    left, right = s.part("幷", 16884, 312, -79, 963, 836)
    yield finish(
        s,
        "倂",
        "人偏の右は幷。上の横画をつなぎ、左の中の横画を右上がりにする",
        person,
        left,
        right[:2] + [line(610, 609), line(610, 579), *right[4:]],
        variation=2,
    )
    yield finish(
        s,
        "䈂",
        "竹冠の下に幷。下の二画を左に払い、左の横画を右上がりにする",
        s.part("竺", 29580, 34, 521, 954, 837, keep=(2, 3)),
        s.part("幷", 16884, 69, -78, 938, 539),
    )
    yield finish(
        s,
        "荓",
        "草冠を分け、下に幷。左の横画を右上がりにする",
        *paired(s, 49, 953, 656, 835),
        s.part("幷", 16884, 64, -77, 946, 633),
        variation=4,
    )
    yield finish(
        s,
        "𧩱",
        "言偏に屏。尸の中は二つの左払いに、中央に山のない横画を二本",
        s.part("謾", 38212, 30, -51, 355, 818, keep=(0, 1, 2, 3, 4, 5)),
        s.part("屏", 15813, 362, -76, 942, 835, keep=(0, 1)),
        strokes(s, (493, -78, 973, 542)),
    )
    yield finish(
        s,
        "𢼶",
        "左は二つの左払いで始め、上下の横画をそれぞれ一続きにする",
        strokes(s, (37, -78, 497, 829)),
        s.part("䚺", 7628, 428, -79, 969, 838, keep=(4, 5)),
    )
    yield finish(
        s,
        "𤙾",
        "牛偏の右に二つの左払い。上下の横画とも中央の山のすぐ右で離す",
        remap(
            s.part("牯", 25756, 31, -75, 414, 834, keep=(0,))[0],
            lambda x, y: (x, y + 21 if 535 <= y <= 655 else y),
        ),
        separated(s, (360, -74, 961, 828)),
    )
    yield finish(
        s,
        "𦉐",
        "缶と并。瓦は下を閉じて、右脚は斜めに曲げる",
        s.part("罏", 31764, 36, -36, 313, 826, keep=(11,)),
        s.part("艵", 33463, 334, -76, 630, 841, keep=(0, 5, 6)),
        tile_side(s, 601, -77, 977, 817),
    )

    yield finish(
        s,
        "荓",
        "草冠を左右に分け、下に八と开。右払いに横画を付けない",
        *paired(s, 51, 957, 631, 837),
        ink(s.part("父", 25650, 52, 366, 431, 607, keep=(0,)), 6, 6),
        ink(s.part("父", 25650, 565, 424, 947, 606, keep=(1,)), 3, 6),
        s.part("开", 17160, 60, -79, 946, 387),
        variation=2,
    )
    yield finish(
        s,
        "𧫮",
        "言偏の右は尸に二つの左払い。二横を尸につなぎ、どちらも中央に山を置く",
        s.part("謾", 38212, 30, -51, 354, 818, keep=(0, 1, 2, 3, 4, 5)),
        s.part("屏", 15813, 337, -76, 941, 835, keep=(0, 1)),
        strokes(s, (406, -78, 974, 539), True),
    )
    yield finish(
        s,
        "蓱",
        "草冠は十を左右に一つずつ、その下はさんずいに幷",
        *paired(s, 48, 957, 633, 840),
        s.part("蓱", 34851, keep=(0, 1, 2)),
        s.part("蓱", 34851, 287, -79, 975, 623, keep=(4,)),
        variation=2,
    )
    yield finish(
        s,
        "䦕",
        "門の下に二つの左払い。上下の横画とも中央の山のすぐ右で離す",
        gate(s),
        separated(s, (210, -53, 792, 452)),
        variation=1,
    )

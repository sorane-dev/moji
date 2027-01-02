"""Variants of 夒 and 夔. Select the turn, the legs and the final crossing."""

from .alternates import END, curve, line, remap, shift, start
from .chambers import paired
from .fragments import fit
from .insects import crossed_top
from .registered_forms import finish
from .singles import Drawing, ink


def core(s, box, hooks=False, paired_dots=False):
    p = s.glyph("𡖂", 59764)
    if hooks:
        z = p[6]
        right = [
            z[:13]
            + [
                line(728, 544),
                line(836, 544),
                line(836, 469),
                curve((836, 460), (834, 455), (824, 455)),
                line(773, 458),
                line(773, 446),
                curve((815, 439), (821, 427), (824, 393)),
                line(834, 393),
                *z[17:],
            ]
        ]
    else:
        right = p[5:7]
    center = p[9]
    if paired_dots:
        dot, r = s.glyph("䒑", 7005)
        center = center[:2] + [
            line(588, 675),
            *[
                (cmd, tuple((x + 4, y + 302) for x, y in args))
                for cmd, args in r[10:-1]
            ],
            line(671, 887),
            curve((645, 823), (601, 737), (561, 675)),
            *center[2:],
        ]
        left = [remap(dot, lambda x, y: (x, y + 320))]
    else:
        left = []
    short = remap(p[7], lambda x, y: (x - 21 if x >= 290 else x, y))
    group = [*left, short, p[8], center, p[10], p[11]]
    upper = fit(group + right, *box)
    return upper[: -len(right)] + [
        remap(c, lambda x, y: (x + 14, y)) for c in upper[-len(right) :]
    ]


def legs(s, x, y, r, t):
    left = s.part("獿", 26195, x, y, (x + r) // 2 - 12, t, keep=(1,))
    right = s.part("獿", 26195, (x + r) // 2 + 13, y, r, t, keep=(0,))
    return ink([*left, *right], 5, 5)


def end(s, x, y, r, t):
    e, p = s.glyph("巎", 16621)[9:]
    p = [
        *p[:3],
        curve((557, 272), (531, 244), (503, 216)),
        line(467, 231),
        line(455, 222),
        line(481, 193),
        curve((435, 144), (378, 102), (323, 73)),
        p[4],
        curve((392, 80), (449, 107), (505, 145)),
        curve((532, 110), (568, 81), (610, 60)),
        *p[7:],
    ]
    return ink(fit([e, p], x, y, r, t), 1, 4)


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㹛",
        "牛偏に夒。目の下は儿、最下部は夂",
        s.part("牯", 25756, 32, -76, 319, 838, keep=(0,)),
        *[
            remap(
                c,
                lambda x, y, k=k: (
                    x,
                    y - 16 if k == 7 and y > 540 else y - 8 if k in (9, 10) else y,
                ),
            )
            for k, c in enumerate(
                s.part("巎", 16621, 324, -70, 971, 822, keep=range(1, 11)), 1
            )
        ],
    )
    yield finish(
        s,
        "𤫕",
        "王偏に夒。目の下は八、下の夊で左払いを交差",
        s.part("玥", 26252, 30, -17, 301, 814, keep=(0,)),
        core(s, (310, 321, 951, 836)),
        legs(s, 411, 213, 824, 364),
        end(s, 282, -78, 964, 220),
    )
    yield finish(
        s,
        "𢆃",
        "巾偏に夔。目の右は鉤にし、下は八に夊",
        s.part("帄", 16708, 46, -76, 291, 834, keep=(1,)),
        core(s, (320, 306, 951, 837), True, True),
        legs(s, 425, 199, 816, 349),
        end(s, 301, -78, 975, 214),
    )
    yield finish(
        s,
        "𢺕",
        "手偏に夒。目の右は鉤にし、下は八に夂",
        s.part("㧃", 4042, 33, -75, 314, 831, keep=(1,)),
        core(s, (327, 327, 953, 835), True),
        legs(s, 414, 208, 820, 358),
        ink(s.part("巎", 16621, 290, -81, 971, 219, keep=(9, 10)), 2, 4),
    )
    yield finish(
        s,
        "𧅄",
        "分かれた草冠と二点の下に目。右は鉤、下は八に夊",
        *paired(s, 55, 953, 699, 842),
        core(s, (65, 284, 938, 672), True, True),
        legs(s, 227, 173, 784, 308),
        end(s, 50, -78, 958, 184),
    )
    ear = s.glyph("児", 10865)[0]
    low = [*ear[:5], curve((959, 0), (945, 2), (931, 2)), *ear[11:]]
    yield finish(
        s,
        "𠑚",
        "目の下の二画を左右に離し、右の折れははねない。下は衣の裾",
        s.part("亻", 9780, 28, -78, 291, 839),
        core(s, (319, 379, 939, 823)),
        ink(s.part("獿", 26195, 302, 208, 594, 369, keep=(1,)), 4, 4),
        ink(fit([low], 629, 255, 901, 378), 4, 10),
        ink(s.part("𧘇", 61028, 248, -82, 967, 227), 6, 11),
    )
    a = s.part("虁", 35696, 322, -81, 977, 844)
    p = a[7]
    a[7] = [
        *p[:3],
        curve((585, 203), (551, 177), (516, 149)),
        line(471, 174),
        line(460, 161),
        line(495, 130),
        curve((466, 105), (416, 73), (387, 42)),
        p[4],
        curve((445, 45), (500, 72), (527, 98)),
        curve((555, 73), (583, 50), (617, 33)),
        *p[7:],
    ]
    yield finish(
        s,
        "𨈉",
        "足偏に虁。目の下は儿、下の夊で左払いを交差",
        s.part("䟠", 7931, 31, -35, 311, 816, keep=(2, 3)),
        *[
            remap(
                c,
                lambda x, y, k=k: (
                    x + 28 if k == 4 and x >= 507 else x,
                    y + 10 if k in (0, 1, 2, 3, 4, 5) and y < 646 else y,
                ),
            )
            for k, c in enumerate(a)
        ],
    )
    yield finish(
        s,
        "虁",
        "草冠を下の横画につなぐ。目の下は八、夊の左に折れを添える",
        crossed_top(s.glyph("𡖂", 59764), True),
        variation=4,
    )

    p = s.glyph("𡖂", 59764)
    foot = [*p[3][:2], line(390, 243), *p[3][9:]]
    arm = crossed_top(p)[1]
    yield finish(
        s,
        "虁",
        "草冠を下の横画から離す。目の下は八、下は夂",
        p[0],
        arm,
        shift(p[1], 0, 14),
        shift(p[2], 0, 14),
        foot,
        p[4:],
        variation=2,
    )

    p = s.glyph("躨", 39612)
    # Keep the right half of 躨 and close its top bar where it met 足.
    upper = [start(358, 738), *p[5][22:95], END]
    yield finish(
        s,
        "巙",
        "山偏と夔。目の下は八。下は夂で、左払いを交差させない",
        s.part("巙", 16647, 55, 47, 326, 796, keep=(9,)),
        p[0],
        shift(p[1], -20, 0),
        fit(p[2:4], 292, -78, 976, 269),
        p[4],
        upper,
        [*p[6][:3], line(560, 433), line(492, 412), END],
        p[7:10],
        variation=3,
    )

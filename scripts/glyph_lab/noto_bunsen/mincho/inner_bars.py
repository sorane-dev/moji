"""Horizontal strokes and component boundaries in selected MJ forms."""

from .alternates import END, curve, line, remap, start, window
from .fragments import fit, solid
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    a, b, _, *other = s.glyph("灨", 24706)
    core = other[2]
    other[2] = core[:3] + remap(core[3:6], lambda x, y: (x, y - 14)) + core[6:]
    yield finish(
        s,
        "灨",
        "章の最初は縦画。次は横画を一本置く",
        a,
        b,
        s.upright(378, 716, 838, 57),
        *other[:8],
        fit([other[8]], 295, 570, 415, 686),
        *other[9:],
        variation=0,
    )
    p = s.glyph("𤏁", 60397)
    edge = (
        p[7][:4]
        + [
            line(291, 173),
            line(302, 173),
            curve((319, 173), (345, 186), (345, 194)),
            line(345, 217),
        ]
        + p[7][8:]
    )
    yield finish(
        s,
        "𤏁",
        "さんずいを四点の上で止め、臣の右は上まで閉じた巳",
        ink(fit(p[:3], 26, 169, 251, 822), 5, 6),
        fit([edge, *p[8:11]], 265, 175, 609, 833),
        s.part("熙", 25306, 635, 210, 964, 820, keep=(6, 7)),
        fit(p[3:7], 43, -76, 951, 152),
        variation=1,
    )
    z = s.glyph("予", 9697)[0]
    yield finish(
        s,
        "𧎂",
        "右上は予の上半分。右下の又の下に虫を置く",
        ink(s.part("叚", 11881, 60, 322, 411, 831, keep=(0, 1)), 4, 1),
        ink(fit([[start(598, 457), *z[19:31], END]], 453, 629, 916, 834), 6, 6),
        ink(s.part("又", 11858, 431, 331, 970, 591), 4, 7),
        ink(s.part("蟲", 36432, 57, -79, 939, 306, keep=(0, 1, 2)), 3, 1),
    )
    p = s.glyph("蠨", 36540)
    frame = [
        *p[4][:32],
        line(908, 330),
        curve((926, 335), (933, 340), (939, 349)),
        line(876, 392),
        line(842, 360),
        line(675, 360),
        *p[4][47:77],
        line(618, 360),
        line(448, 360),
        line(393, 383),
        END,
    ]
    windows = [window(447, 290, 516, 332), window(778, 290, 852, 332)]
    bottom = [
        line(516, 264),
        line(516, 220),
        line(527, 220),
        curve((544, 220), (564, 230), (564, 239)),
        line(564, 332),
        line(618, 332),
        line(618, 195),
        line(442, 195),
        END,
    ]
    other = [
        line(778, 218),
        line(778, 264),
        line(852, 264),
        line(852, 195),
        line(675, 195),
        line(675, 332),
        line(726, 332),
        END,
    ]
    yield finish(
        s,
        "𢑁",
        "弓の右に蕭。草冠は分け、肅の下半分の左右の四角を閉じる",
        s.part("引", 17198, 33, -77, 333, 816, keep=(1,)),
        s.part("蠨", 36540, 365, 667, 956, 839, keep=(0,)),
        fit(
            [
                frame,
                *windows,
                [start(447, 264), *bottom],
                [start(726, 218), *other],
                *p[5:7],
            ],
            312,
            -79,
            966,
            677,
        ),
    )
    yield finish(
        s,
        "𥐞",
        "石の右に亡。亡の頭は縦画で、石の上の横画から少し空ける",
        s.part("磫", 28550, 42, -51, 408, 801, keep=(1, 2)),
        s.part("汒", 22965, 435, -63, 957, 836, keep=(3,)),
    )
    yield finish(
        s,
        "灧",
        "豐の上部は中央の一画を立て、左と右に三本ずつの短い横画を置く。右は色",
        s.part("灧", 24705, 33, -80, 237, 820, keep=(0, 1, 2)),
        s.post(242, 350, 787, 43),
        s.upright(407, 427, 838, 43),
        s.post(566, 354, 806, 41),
        solid(261, 400, 596, 427),
        s.upright(330, 421, 807, 38),
        s.upright(487, 421, 807, 38),
        *[solid(x, y, x + 85, y + 25) for x in (303, 465) for y in (499, 605, 711)],
        s.part("艷", 33465, 246, -72, 614, 323, keep=(3, 4, 5)),
        s.part("艷", 33465, 629, -55, 973, 835, keep=(6, 7, 8, 9)),
    )
    a, b, c = s.glyph("䞖", 7856)
    yield finish(
        s,
        "䞖",
        "右上に点。弋の横画の左端は走の横画から少し空ける",
        ink(fit([a], 711, 671, 833, 826), 9, 3),
        b[:7] + [line(482, 518), line(491, 490)] + b[9:],
        c,
    )
    p = s.glyph("㱚", 4752)
    yield finish(
        s,
        "㱚",
        "左の歹の中の点をやや長くし、右の月の内側に横画二本",
        p[:3],
        p[3][:8]
        + [
            curve((178, 377), (216, 324), (228, 284)),
            curve((289, 231), (326, 365), (153, 431)),
        ]
        + p[3][10:],
    )
    p = s.glyph("䏍", 6786)
    yield finish(
        s,
        "䏍",
        "厶と月の間を分け、月の内側に横画二本",
        [
            start(650, 754),
            *p[0][1:3],
            curve((623, 589), (416, 586), (198, 583)),
            curve((329, 647), (409, 705), (467, 781)),
            curve((488, 774), (506, 782), (511, 790)),
            line(406, 839),
            curve((363, 752), (246, 645), (156, 585)),
            line(67, 585),
            line(99, 505),
            curve((110, 509), (122, 517), (127, 529)),
            curve((393, 545), (646, 558), (808, 575)),
            *p[0][12:],
        ],
        fit(p[1:], 171, -79, 869, 467),
    )

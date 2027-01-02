"""Open hooks, separate top strokes and the unshared lower bar of 𧹘."""

from .alternates import END, curve, line, start
from .fragments import fit
from .registered_forms import finish
from .shimesu import cap
from .singles import Drawing, ink
from .turtle_forms import shell


def draw(original):
    s = Drawing(original)
    p, _, stem = s.glyph("佨", 10017)
    yield finish(
        s,
        "佨",
        "包の中の横画の左端を開き、下の縦画とは離す",
        stem,
        p[:5] + p[28:],
        [start(397, 337)]
        + p[5:26]
        + [
            line(413, 536),
            line(422, 507),
            line(635, 507),
            line(635, 311),
            line(460, 311),
            END,
        ],
    )
    p = s.glyph("妇", 14231)[2]
    yield finish(
        s,
        "妇",
        "女の右の縦画は下の横画で止め、横画を右へ伸ばす",
        s.part("妇", 14231, 32, -68, 421, 841, keep=(0, 1)),
        [start(850, 0), line(916, 0)] + p[7:-1] + [END],
        s.cross(436, 971, -8, 0.61),
    )
    _, _, base = s.glyph("㢁", 3707)
    p = s.glyph("夕", 14028)[0]
    dot = [
        curve((377, 396), (484, 315), (506, 225)),
        curve((595, 182), (623, 399), (325, 497)),
    ]
    top = p[:4] + dot + p[6:]
    second = [
        start(570, 839),
        curve((506, 622), (301, 407), (80, 287)),
        line(91, 265),
        curve((188, 302), (306, 378), (386, 454)),
        curve((465, 383), (533, 290), (536, 208)),
        curve((614, 168), (659, 368), (404, 471)),
        line(543, 639),
        *p[7:14],
        line(577, 668),
        line(661, 783),
        END,
    ]
    yield finish(
        s,
        "㢁",
        "广の頭は縦画。多の二つの夕は右下へ順にずらす",
        cap(s, 456, 695, 839),
        base,
        ink(fit([top], 235, 221, 731, 641), 12, 7),
        ink(fit([second], 305, -62, 937, 394), 9, 7),
    )
    top = s.glyph("䰍", 9058)
    p = top[3]
    yield finish(
        s,
        "䰍",
        "彡の下の二つの右払いにそれぞれ捺を付ける",
        top[:3],
        [
            start(969, 193),
            *p[5:10],
            curve((635, 314), (757, 273), (896, 258)),
            curve((913, 285), (929, 299), (958, 303)),
            line(960, 314),
            curve((820, 318), (646, 362), (569, 413)),
        ]
        + p[12:71]
        + [
            curve((203, 144), (402, 203), (519, 262)),
            curve((636, 176), (764, 136), (909, 129)),
            *p[3:5],
            END,
        ],
        [start(534, 92)] + p[79:83] + p[87:97] + [END],
        [
            start(416, 89),
            curve((292, 52), (170, 26), (104, 15)),
            *p[84:86],
            curve((303, 9), (366, 39), (420, 68)),
            END,
        ],
        [
            start(206, 153),
            curve((249, 139), (261, 116), (279, 96)),
            curve((321, 66), (369, 132), (217, 162)),
            END,
        ],
        [
            start(609, 84),
            curve((647, 99), (685, 116), (707, 126)),
            line(666, 164),
            curve((648, 139), (614, 106), (591, 85)),
            END,
        ],
    )
    # Retain the oblique bar and curved stem of the left side of 甁.
    p = s.glyph("甁", 26860)[1]
    first = [start(30, 339)] + p[1:10] + [line(216, 736), line(154, 700)] + p[46:]
    right = (
        [start(357, 721)]
        + p[12:20]
        + [line(497, 316), line(489, 341), line(461, 378), line(439, 345)]
        + p[24:25]
        + [line(420, 721), END]
    )
    yield finish(
        s,
        "雃",
        "左の上は短い払い、左下ははね上げ。右の隹の短い画は左払い",
        first,
        right,
        ink(s.stroke("㇒", 36, 677, 306, 822), 11, 12),
        s.cross(273, 539, 705, 0.6),
        s.part("雃", 43195, 448, -78, 973, 839, keep=(1, 2, 3, 4)),
        ink(s.stroke("㇒", 719, 627, 876, 833), 7, 4),
    )
    for ch, cid, keep, x in (("䶱", 9497, (1, 7, 8), 377), ("䶯", 9495, (0, 2), 344)):
        yield finish(
            s,
            ch,
            "龜の上は角頭。中央に横画二本。右の縦画を底まで通す"
            + ("。冬の下ははね上げ" if ch == "䶱" else ""),
            s.part(ch, cid, 32, 145 if ch == "䶱" else -75, x - 40, 836, keep=keep),
            ink(fit(shell(s), x, -59, 968, 836), 3, 0),
            *([ink(s.stroke("㇀", 74, -53, 326, 119), 7, 3)] if ch == "䶱" else []),
        )
    whole = s.glyph("墼", 13871)
    q = whole[7]
    slant = [
        start(555, 466),
        line(544, 455),
        curve((635, 395), (741, 271), (822, 220)),
        curve((899, 179), (1012, 260), (555, 466)),
        END,
    ]
    hook = [
        start(532, 539),
        line(541, 510),
        line(795, 510),
        curve((763, 380), (622, 271), (486, 222)),
        line(494, 208),
        curve((695, 273), (807, 393), (860, 512)),
        *q[12:],
    ]
    left = [*whole[1:7], hook]
    yield finish(
        s,
        "𣤢",
        "車の下は凵、下の両端を突き出す。右は欠",
        ink(fit([*left, slant], 37, -54, 618, 832), 2, -3),
        ink(s.part("次", 22447, 606, -80, 971, 839, keep=(2,)), 10, 0),
    )
    yield finish(
        s,
        "𧈑",
        "虎の横の車の下は凵。下の両端を突き出す",
        ink(s.part("裭", 36922, 36, -77, 342, 838, keep=(1, 2, 3)), 3, 0),
        ink(
            s.part("墼", 13871, 368, -63, 975, 833, keep=(1, 2, 3, 4, 5, 6, 7, 8)),
            2,
            -2,
        ),
    )
    _, _, p = s.glyph("亦", 9742)
    a, b = s.part("亦", 9742, 42, 38, 958, 375, keep=(0, 1))
    yield finish(
        s,
        "𧹘",
        "上は二本の縦と横画二本。下は左払いと鉤を付けた縦、左右に一画ずつ",
        s.part("龷", 47436, 44, 446, 959, 837),
        a,
        b,
        [
            start(375, 465),
            curve((373, 226), (358, 97), (102, -61)),
            *p[6:7],
            curve((425, 69), (434, 237), (441, 465)),
            END,
        ],
        [start(593, 465), *p[9:16], line(658, 465), END],
    )

"""The upper left of 巳 and of the hooked form in 包."""

from .alternates import END, curve, line, remap, start, window
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def loop(s, x, b, r, t, width=58):
    """Fit 巳. Keep the width of each post when it is a narrow right part."""
    p = s.glyph("釲", 41306)[4]
    y = t - min(37, (t - b) // 15)
    h = max(19, min(30, round((t - b) * 0.08)))
    foot = max(28, min(54, round((t - b) * 0.13)))
    a = round(x + (r - x) * 0.68)
    z = b + round((t - b) * 0.46)

    def corner(i, j):
        if i < 650:
            v = x + round((i - 491) * width / 63)
        elif i < 800:
            v = round(x + (r - x) * 0.56)
        else:
            v = r + round((i - 967) * min(1, (r - x) / 416))
        if j >= 99:
            return v, b + round((j + 50) * min(1, (t - b) / 759))
        return v, b + round((j + 50) * foot / 61)

    base = remap(p[1:13], corner)
    tip = remap(
        p[15:22],
        lambda l, k: (
            a + round((l - 829) * width / 62),
            z + round((k - 430) * 0.64) if k < 500 else y + round((k - 775) * 0.74),
        ),
    )
    return [
        [
            start(x, y),
            *base,
            line(x + width, z),
            line(a, z),
            *tip,
            line(x + width + 5, y),
            line(x, y + 25),
            END,
        ],
        window(x + width, z + h, a, y - h),
    ]


def closed_bag(s, x, b, r, t):
    p, q = s.glyph("包", 11541)
    q = q[:22] + [line(250, 548), line(186, 574), END]
    # In a shallow box the left point of the hook otherwise meets the
    # right post. Keep the counter, the post and the hook distinct.
    p[7:9] = remap(p[7:9], lambda i, j: (max(647, i), j))
    p[13:14] = remap(p[13:14], lambda i, j: (i - 18, j))
    q[14:22] = remap(q[14:22], lambda i, j: (i - 32, j))
    body = fit([p, q, window(251, 332, 477, 518)], x, b, r, t)
    # Leave some of the weight on short horizontal strokes.
    return ink(
        body, max(0, round((820 - r + x) / 37)), max(0, round((745 - t + b) / 94))
    )


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "䒻",
        "草冠の左右に十。下は山の底を水平に、右は巳",
        *[
            z
            for x, r in ((45, 481), (509, 957))
            for z in (
                s.upright((x + r) // 2 - 27, 618, 841, 58),
                s.cross(x, r, 716, 0.57),
            )
        ],
        ink(s.part("山", 15875, 58, -46, 437, 596), 9, 3),
        loop(s, 491, -49, 945, 578, 56),
    )

    p = s.glyph("㭒", 4468)[1]
    body = [
        *p[:20],
        line(437, 784),
        line(445, 755),
        line(830, 755),
        line(830, 516),
        line(521, 516),
        line(521, 666),
        curve((545, 668), (555, 675), (558, 691)),
        line(458, 702),
        *p[22:],
    ]
    yield finish(
        s,
        "㭒",
        "右は下の口から上に縦画を延ばし、上の横画から離す",
        s.part("㭒", 4468, keep=(0, 2)),
        body,
        variation=1,
    )

    mount = s.glyph("嶏", 16481)[0]
    mount = (
        mount[:7]
        + [
            line(160, 620),
            line(172, 620),
            curve((199, 620), (225, 632), (225, 640)),
            line(225, 650),
        ]
        + mount[11:]
    )
    yield finish(
        s,
        "嶏",
        "山の下は厂に酉と巳。巳の左上を閉じる",
        s.part("嶏", 16481, keep=(2, 3, 4, 5, 6, 7)),
        mount,
        loop(s, 619, -48, 973, 516, 52),
    )

    p = s.glyph("㚿", 3204)[2]
    p = p[:17] + [
        line(532, 507),
        line(672, 507),
        line(672, 350),
        curve((672, 332), (667, 328), (650, 328)),
        line(568, 335),
        line(568, 318),
        curve((626, 306), (647, 290), (650, 255)),
        curve((714, 264), (732, 286), (732, 341)),
        *p[22:],
    ]
    yield finish(
        s,
        "蚫",
        "虫偏に包。内側の右下は横画で閉じず左にはねる",
        s.part("蚫", 35886, keep=(2, 3, 4)),
        fit([p], 397, -49, 963, 835),
        variation=3,
    )

    yield finish(
        s,
        "苑",
        "草冠は横画をつなぐ。下は夕と巳。巳の左上を閉じる",
        s.part("茄", 33767, keep=(0,)),
        s.part("外", 14030, 45, -75, 508, 566, keep=(0,)),
        loop(s, 546, -61, 954, 564),
        variation=2,
    )

    yield finish(
        s,
        "𥑉",
        "石偏に厂と巳。中の横画で囲みを閉じる",
        s.part("硐", 28298, keep=(1, 2)),
        s.part("𧦠", 61062, keep=(7,)),
        loop(s, 561, -44, 958, 595),
    )

    yield finish(
        s,
        "𧦠",
        "言偏の頭を横画にして、厂と巳を置く",
        s.part("認", 37797, keep=(4, 5, 6, 7, 9, 10)),
        s.part("𧦠", 61062, keep=(7,)),
        loop(s, 566, -41, 960, 588),
    )
    yield finish(
        s,
        "𤥕",
        "王偏に危。中の横画で囲みを閉じる",
        s.part("珀", 26289, 30, 17, 397, 782, keep=(3,)),
        s.part("祪", 28779, keep=(2, 3)),
        loop(s, 559, -61, 968, 460),
    )

    yield finish(
        s,
        "㰆",
        "橐の上部に棐。非の左の縦画を左へ払う",
        s.part("㰆", 4663, keep=(1, 2, 3)),
        ink(s.part("棐", 21359, 136, 191, 478, 501, keep=(0,)), 4, 1),
    )

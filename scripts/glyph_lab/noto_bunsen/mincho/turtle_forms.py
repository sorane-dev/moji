"""Keep independent the middle bars, right box and lower end of 龜."""

from .alternates import END, curve, line, shift, start, window
from .fragments import fit
from .herons import grass
from .registered_forms import finish
from .singles import Drawing, ink


def shell(s, joined=True, raise_box=False, through=True, head_bar=False):
    cross, p, h, j, k, u, v, w = s.glyph("龜", 47400)
    (cross,) = fit([cross], 624, 155, 803, 394 if raise_box else 353)
    if raise_box:
        p[11:16] = shift(p[11:16], 0, 34)
        h = window(600, 135, 821, 406)
    # The right upright can run into the foot or end above it.
    foot = [
        start(455, 25),
        line(455, 105 if joined else 643),
        line(542, 105 if joined else 643),
        line(542, -4),
        line(519, -4),
        curve((474, -4), (455, 6), (455, 25)),
        END,
    ]
    if through:
        p = [start(600, -4), *p[6:-3], line(600, -4), END]
    elif not joined:
        p = [start(455, 25), line(455, 643), line(542, 643), *p[3:]]
    counters = [j, k] if joined else []
    if head_bar:
        counters[:1] = [window(455, 401, 542, 514), window(455, 543, 542, 643)]
    return [cross, p, h, *counters, u, v, w, *([foot] if through else [])]


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "龜",
        "角頭、中央を二本の横画で貫き、右の縦画を底まで通す",
        shell(s),
        variation=6,
    )
    for n, link, above in ((3, False, True), (4, True, False)):
        text = (
            "龜の中央を二本の横画で貫き、右の囲みと高さを揃える"
            if link
            else "龜の中央を空け、右の囲みの上を高くする"
        )
        yield finish(
            s,
            "龝",
            text + "。右の縦画を底まで通す",
            s.part("𥟠", 60676, 29, -75, 373, 840, keep=(4,)),
            fit(shell(s, link, above), 377, -63, 967, 839),
            variation=n,
        )
    # Use the same Japanese side for the two immediately adjacent
    # figures. Here the right enclosure aligns with both left bars.
    cap, grain, top, p, a, b, _, e, f, g, _, _ = s.glyph("蘒", 58826, 2)
    grain[:4] = shift(grain[:4], 0, -12)
    grain[24:] = shift(grain[24:], 0, -12)
    grain[15] = curve((262, 291), (282, 246), (289, 211))
    grain[16] = curve((332, 168), (393, 273), (244, 348))
    p[57:59] = [line(716, 76), line(850, 76)]
    p[62:67] = shift(p[62:67], 0, -30)
    box = window(716, 105, 850, 282)
    cross = s.part("龜", 47400, 728, 117, 838, 266, keep=(0,))
    # The upper and lower combs on the left are separate strokes.
    p = p[:28] + [
        curve((484, 197), (507, 210), (507, 216)),
        line(507, 282),
        line(550, 282),
        line(550, 105),
        line(507, 105),
        line(507, 141),
        curve((520, 144), (531, 150), (536, 156)),
        line(478, 184),
        *p[29:],
    ]
    yield finish(
        s,
        "蘒",
        "草冠の横画はつなぐ。龜の中央を貫く二本の横画を右の囲みと同じ高さにする",
        cap,
        grain,
        top,
        p,
        a,
        b,
        box,
        cross,
        e,
        f,
        g,
        variation=9,
    )
    _, grain, top, p, a, b, _, mid, _ = s.glyph("蘒", 61983, 1)
    small = s.part("龜", 47400, 729, 113, 836, 299, keep=(0,))
    yield finish(
        s,
        "蘒",
        "草冠は二つの十。龜の中央の縦画二本の間を空け、右の縦画を底まで通す",
        grass(s, 45, 959, 671, 840),
        fit(
            [grain, top, p, a, b, window(716, 100, 849, 316), mid, *small],
            33,
            -74,
            971,
            651,
        ),
        variation=8,
    )
    for ch in ("𪛕", "𪛖"):
        dots = ch == "𪛖"
        pipe = s.part("䶳", 9499, keep=(0, *range(3, 15)))
        pipe[0] = shift(pipe[0], 0, -13)
        for j in (10, 12):
            pipe[j][7:8] = shift(pipe[j][7:8], -8, 0)
        beetle = fit(shell(s, through=False), 487, 158 if dots else -65, 971, 839)
        (beetle[0],) = fit(
            [beetle[0]], 806, 317 if dots else 164, 883, 454 if dots else 315
        )
        yield finish(
            s,
            ch,
            "龠の右の龜の中央に横画を二本通す" + ("。下に四点" if dots else ""),
            fit(pipe, 23, -78, 485, 836),
            beetle,
            *(
                [ink(s.part("黒", 46945, 486, -78, 959, 127, keep=(0, 1, 2, 3)), 6, 3)]
                if dots
                else []
            ),
        )

    _, _, p, c, d, e, _, _ = s.glyph("䆋", 6177)
    p[83:88] = shift(p[83:88], 0, 31)
    p = p[:77] + [
        line(665, -7),
        curve((612, -7), (599, 0), (599, 26)),
        line(599, 644),
        line(652, 644),
        line(652, 37),
        line(661, 37),
        curve((682, 37), (706, 49), (706, 57)),
        *p[78:],
    ]
    p = p[:49] + [
        curve((485, 263), (508, 272), (508, 285)),
        line(508, 375),
        line(544, 375),
        line(544, 151),
        line(505, 151),
        line(505, 203),
        curve((520, 206), (531, 215), (536, 222)),
        line(474, 249),
        *p[50:],
    ]
    yield finish(
        s,
        "䆋",
        "龜の中央を空け、右は囲みに交差。右の縦画と底を離す",
        p,
        c,
        d,
        e,
        window(706, 153, 850, 417),
        s.part("龜", 47400, 718, 171, 838, 399, keep=(0,)),
    )
    for v in (1, 2):
        # One figure of 䶰 has an additional bar across the neck and
        # encloses 毛 with its long lower stroke.
        paths = shell(s, through=v == 1, head_bar=v == 1)
        brush = s.part("䶰", 9496, 584, 102 if v == 1 else -68, 968, 838, keep=(5,))
        body = fit(paths, 34, -67, 558, 835)
        if v == 1:
            k = body[1]
            k[-9:-2] = shift(k[-9:-2], 413, 0)
        text = (
            "龜の首に横画を一本通す。右の縦画は底に届き、底を毛の下に延ばす"
            if v == 1
            else "龜の首を横切る画は置かず、右の縦画は底から離す。毛は独立"
        )
        yield finish(s, "䶰", text, body, brush, variation=v)

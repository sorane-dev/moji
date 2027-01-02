"""Join two upright posts under 日 or 田, or keep a gap inside 共.

Use the neutralized quadratic contours, including the original counter,
to retain the side bearings, stroke weight and serif of the source.
"""

from noto_parts import check

from ..geometry import verify_geometry
from ..static import SCALE
from .crowns import adjust, contours, set_contours


def point(x, y):
    return (round(x), round(y)), 1


def arc(path, start, end):
    # Inclusive forward interval, allowing the contour's cyclic origin.
    return path[start : end + 1] if start <= end else path[start:] + path[: end + 1]


def join(paths, indices, peak):
    k, j, i, a, b, c, d = indices
    top, base = paths[k], paths[i]
    (r, y), f = top[j]
    (l, t), g = top[(j + 1) % len(top)]
    ((x, h), (u, h1), (v, h2), (w, h3)) = (base[z][0] for z in (a, b, c, d))
    check(
        k != i
        and f & g & 1
        and y == t
        and l < x < u < v < w < r
        and h == h1 == h2 == h3 < y,
        "Unaligned cap and posts",
    )
    # The two outside edges now belong to a single contour. The inner
    # edges enclose a new counter. Reuse an existing mid-bar peak.
    outside = (
        top[: j + 1] + [point(w, y)] + arc(base, d, a) + [point(x, y)] + top[j + 1 :]
    )
    lower = arc(base, b, c)
    if peak:
        check(
            all(h <= z < h + (y - h) * 0.35 for (_, z), _ in lower), "Occupied mid-bar"
        )
        centre = (u + v) // 2
        rise = min((y - h) * 0.61, (v - u) * 0.325)
        lower = [
            lower[0],
            point(centre - 1.1 * rise, h),
            point(centre - 0.25 * rise, h + rise),
            point(centre + rise, h),
            lower[-1],
        ]
    paths[k] = outside
    paths[i] = lower + [point(v, y), point(u, y)]


def interrupt(paths, indices):
    i, b, c, j = indices
    base, window = paths[i], paths[j]
    (l, h), _ = base[b]
    (r, t), _ = base[c]
    low = max(y for (_, y), _ in window)
    corners = [p for p, _ in window]
    check(
        i != j
        and len(window) == 4
        and h == t
        and 18 * SCALE < h - low < 38 * SCALE
        and (l, low) in corners
        and (r, low) in corners,
        "Wrong central crossbar",
    )
    width = r - l

    def x(f):
        return l + f * width

    rise = min(
        (h - low) * 1.75, width * 0.26, (max(y for (_, y), _ in base) - h) * 0.69
    )
    a = corners.index((l, low))
    counter = window[a:] + window[:a]
    check(
        counter[1][0][0] == l and counter[-1][0] == (r, low),
        "Unexpected counter direction",
    )
    # The left-hand terminal has the raised serif. The other starts
    # after an oblique break. Preserve the original lower window edges.
    paths[i] = arc(base, c, b) + [
        point(x(0.16), h),
        point(x(0.33), h + rise),
        point(x(0.57), h - 0.26 * (h - low)),
        point(x(0.54), low),
        *counter,
        point(x(0.69), low),
        point(x(0.64), h),
    ]
    del paths[j]


def middle(paths):
    # 罼 has a third vertical running across both levels. The two
    # spaces on either side become separate counters.
    p = paths[1]
    y = p[62][0][1]
    paths[1] = p[4:55] + [point(p[54][0][0], y)] + p[63:109] + [point(p[4][0][0], y)]
    paths.extend(
        (p[60:63] + [point(p[60][0][0], y)], p[109:112] + [point(p[111][0][0], y)])
    )


def fused(paths):
    # In 㿺 the serif of the right post already overlaps 日. Remove the
    # shared arc just once. Retain the two lower edges of the outer 日.
    p = paths[0]
    y = p[60][0][1]
    paths[0] = (
        p[:51]
        + [point(p[50][0][0], y)]
        + p[61:81]
        + [point(p[84][0][0], p[80][0][1])]
        + p[84:]
    )
    paths.append(p[56:58] + [point(p[57][0][0], y), point(p[56][0][0], y)])


def apply(plan, rows):
    def transform(row, key, glyph):
        mode = row["mode"]
        cuts = list(map(int, row["indices"].split(","))) if row["indices"] else []
        paths = list(contours(glyph))
        note = "共の縦画を上の横画につなぐ"
        if mode in ("join", "peak"):
            join(paths, cuts, mode == "peak")
            if mode == "peak":
                note += "、中央にうろこ"
        elif mode == "break":
            interrupt(paths, cuts)
            note = "共の横画を中央で切る"
        elif mode == "three" and key == (0x7F7C,):
            middle(paths)
        elif mode == "fused" and key == (0x3FFA,):
            fused(paths)
        else:
            raise ValueError("Unknown post structure")
        revised = set_contours(glyph, paths)
        verify_geometry(revised)
        return revised, note

    return adjust(plan, rows, transform)

"""Choose a bar above 訁 from the same drawing in Noto Serif Regular.

The first point of the word component can be a dot, a horizontal, or
a short vertical sitting on the bar below. Only the first-to-second
of these changes is a simple copy. The tall 亠 forms and the central
諸 component of 㶆, 䃴, 䊰 are drawn in testimony.py.
"""

from noto_parts import check

from ..geometry import verify_geometry
from ..static import SCALE
from .crowns import adjust, contours, set_contours


def change(g, point, bar, dy, inset=0, trim=0, drop=0):
    paths = list(contours(g))
    check(
        point != bar and 0 <= min(point, bar) and max(point, bar) < len(paths),
        "Missing parts of 訁",
    )
    dot, line = paths[point], paths[bar]
    xs, ys = zip(*(p for p, _ in dot))
    us, vs = zip(*(p for p, _ in line))
    check(
        76 * SCALE < max(xs) - min(xs) < 185 * SCALE
        and 101 * SCALE < max(ys) - min(ys) < 179 * SCALE
        and 191 * SCALE < max(us) - min(us) < 391 * SCALE
        and 58 * SCALE < max(vs) - min(vs) < 99 * SCALE
        and 141 * SCALE < dy < 432 * SCALE
        and min(us) < min(xs) < max(xs) < max(us)
        and abs(max(ys) - (max(vs) + dy)) <= 60 * SCALE,
        "Unexpected dot or bar in 訁",
    )
    check(
        0 <= inset <= 30 * SCALE
        and 0 <= trim <= 92 * SCALE
        and 0 <= drop <= 25 * SCALE,
        "Invalid limits for 訁",
    )
    # Keep clear of the next component. The available height is
    # smaller when the entire component sits underneath a grass radical.
    x0 = min(us)
    w = max(us) - x0
    y0 = min(vs)
    h = max(vs) - y0
    paths[point] = [
        (
            (
                x + inset - round((x - x0) * (trim + inset) / w),
                y + dy - round((y - y0) * drop / h),
            ),
            flag,
        )
        for (x, y), flag in line
    ]
    result = set_contours(g, paths)
    verify_geometry(result)
    return result


def apply(plan, rows):
    def transform(row, key, glyph):
        result = change(
            glyph,
            int(row["dot"]),
            int(row["bar"]),
            int(row["dy"]),
            int(row["inset"]),
            int(row["trim"]),
            int(row["drop"]),
        )
        return result, "言偏の最初の画は同じ偏の横画から採る"

    return adjust(plan, rows, transform)

"""The extra descending stroke in 廴."""

from noto_parts import check

from .alternates import line


def cut(path, j=0):
    check(
        [q[0] for q in path[j + 1 : j + 7]]
        == ["lineTo"] * 3 + ["curveTo", "lineTo", "curveTo"],
        "Unexpected fork",
    )
    x, y = path[j][1][-1]
    return path[: j + 1] + [line(x - 17, y - 5)] + path[j + 8 :]

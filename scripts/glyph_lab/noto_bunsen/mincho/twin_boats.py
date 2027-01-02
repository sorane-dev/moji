"""Two independent boats over 勹 and 方."""

from .alternates import remap
from .fragments import fit
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    right = ink(s.part("歬", 22587, 487, 403, 968, 838, keep=range(4)), 9, 0)
    right[1] = fit(right[1:2], 687, 470, 759, 575)[0]
    right[0] = fit(right[:1], 662, 655, 774, 734)[0]
    frame = ink(s.part("勺", 11527, 38, -74, 954, 400, keep=(1,)), 1, 3)[0]
    frame[8:11] = remap(frame[8:11], lambda x, y: (x + round((728 - x) * 0.49), y))
    frame = remap(
        frame,
        lambda x, y: (
            x - round(min(1, max(0, (x - 40) / 155)) * 54) if x < 450 else x,
            y,
        ),
    )
    yield s.finish(
        "𦪤",
        "左の舟は右上がり、右は水平。下の勹の中は縦画で始まる方",
        s.part("搫", 19384, 40, 405, 452, 838, keep=(0, 1, 2, 3)),
        right,
        frame,
        ink(s.part("㫄", 4313, 92, -72, 734, 252, keep=(2,)), 1, 2),
    )

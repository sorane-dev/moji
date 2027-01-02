"""Differentiate the open turn, closed 巳 and the two arms of 𡗜."""

from .alternates import END, curve, line, start
from .fragments import fit
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    upper, frame, *bottom = s.part("邑", 40652, 143, -57, 921, 465)
    yield s.finish(
        "𨚒",
        "少の左払いを鉤から離し、邑の左上につなぐ",
        s.part("毟", 22789, 48, 565, 961, 781, keep=(0, 1)),
        ink(s.part("少", 15713, 364, 563, 582, 832, keep=(2,)), 3, 6),
        ink(s.part("少", 15713, 47, 410, 790, 642, keep=(3,)), 2, 4),
        upper,
        frame[:-2] + [END],
        *bottom,
    )
    # The next leftward stroke belongs to 勹. End the right-hand arm
    # of 𡗜 above it instead of repeating the diagonal below the dot.
    p = s.glyph("獠", 26139)[2]
    upper = (
        p[:15]
        + [curve((484, 564), (399, 460), (306, 399)), *p[21:23]]
        + [
            curve((510, 520), (569, 598), (611, 681)),
            line(685, 681),
            curve((724, 588), (781, 511), (854, 457)),
            *p[41:],
        ]
    )
    z = s.glyph("窇", 29314)
    bag = [
        start(260, 628),
        curve((249, 462), (153, 316), (73, 235)),
        *z[1][7:30],
        line(310, 395),
        line(271, 417),
        *z[1][35:51],
        END,
    ]
    yield s.finish(
        "𫙫",
        "魚偏の右は大に二点。下の勹は巳を包む",
        s.part("鰗", 45775, keep=range(10)),
        fit([upper], 396, 402, 970, 838),
        s.part("㶫", 5109, 411, 520, 517, 654, keep=(1,)),
        fit([bag, z[2]], 404, -68, 953, 523),
    )

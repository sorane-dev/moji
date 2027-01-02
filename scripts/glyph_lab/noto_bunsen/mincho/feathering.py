"""Separate crowded strokes in stacked 隹 forms at regular weight."""

from .fragments import fit
from .horses import mount
from .leaves import leaf
from .lips import drop
from .pulses import heart
from .registered_forms import finish
from .singles import Drawing, ink
from .sunshine import sun
from .underwing import perch


def well(s, x):
    # The compressed 㐩 merges at the centre. Give both 井 full terminals
    # and preserve the two bars rather than flattening their contrast.
    v = s.part("井", 9713, x, 493, x + 413, 670)
    return ink(v, 3, 6)


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "𧆒",
        "草冠を分け、井二つの間を空ける。下は日、隹、心",
        *leaf(s, 692),
        well(s, 76),
        well(s, 514),
        sun(s, 297, 473, 155, 856),
        s.part("隻", 43180, 57, 80, 936, 283, keep=(2, 3, 4, 5)),
        ink(heart(s, t=53, x=67, r=951, b=-77), 6, 3),
    )
    right = ink(s.part("隻", 43180, 408, 377, 936, 638, keep=(2, 3, 4, 5)), 4, 0)
    del right[1][36]
    yield finish(
        s,
        "𩦵",
        "广の中に亻と隹を並べ、下に馬",
        s.part("广", 16900, 28, -74, 959, 838),
        ink(s.part("亻", 9780, 223, 380, 401, 632), 9, 5),
        right,
        mount(s, 354, 181, 959),
    )
    yield finish(
        s,
        "𦏮",
        "羊の左右に合、下に隹。左右の人を横画の下に置く",
        s.cross(85, 913, 718, 0.69),
        s.cross(153, 843, 634, 0.59),
        s.cross(39, 963, 550, 0.73),
        s.post(467, 239, 734, 64),
        ink(drop(s, 244, 732, 376, 831), 8, 4),
        ink(s.stroke("㇒", 570, 727, 731, 835), 12, 6),
        *[ink(s.part("合", 11943, x, 216, x + 394, 533), 3, 3) for x in (48, 553)],
        perch(s, 197, 34, 967),
    )
    yield finish(
        s,
        "𩀾",
        "上は厥、欠の左払いを隹から離す",
        s.part("憠", 18324, 27, 309, 976, 827, keep=(4, 5, 6)),
        perch(s, 291, 79, 952),
    )
    ghost = ink(s.part("鬼", 45410, 42, 439, 963, 837), 3, 2)
    ghost[5:] = fit(ghost[5:], 608, 487, 882, 569)
    net = s.part("羅", 31856, 41, -78, 961, 411)
    net[:7] = ink(fit(net[:7], 41, -78, 961, 259), 1, 2)
    del net[2][27]
    net[7:] = fit(net[7:], 117, 273, 916, 411)
    yield finish(s, "𩵇", "上に鬼、下に羅。鬼の右脚と厶の画を離す", ghost, net)

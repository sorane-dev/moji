"""Use the enclosed vertical in 靑 also in narrow or stacked forms."""

from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def panel(s, *box):
    return s.part("靚", 43547, *box, keep=(1, 2, 3))


def left(s, r=496):
    return s.part("靚", 43547, 34, -78, r, 836, keep=(0, 1, 2, 3))


def draw(original):
    s = Drawing(original)
    note = "靑の下の囲みを縦画で左右に分ける"
    yield finish(
        s,
        "㵾",
        "氵の右は靚。" + note,
        s.part("㵾", 5061, keep=(0, 1, 2, 3, 4, 5, 6, 10)),
        panel(s, 294, -77, 610, 425),
        variation=0,
    )
    yield finish(
        s,
        "䨝",
        "雨の下は靑。" + note,
        s.part("䨝", 8533, keep=(0, 1, 2, 3, 4, 5, 6)),
        s.part("靑", 43531, 206, -81, 840, 279, keep=(0, 1, 2)),
    )
    yield finish(
        s,
        "鼱",
        "鼠の右脚を下に長く伸ばす。" + note,
        s.part("鼩", 47131, keep=(8, 9, 10)),
        s.part("鼩", 47131, 309, 96, 419, 372, keep=(1, 2)),
        s.part("鼩", 47131, 156, 93, 270, 369, keep=(3, 4)),
        s.part("鼫", 47136, 405, -78, 970, 431, keep=(0,)),
        s.part("靚", 43547, 515, 539, 965, 832, keep=(0,)),
        panel(s, 575, 78, 935, 513),
        variation=3,
    )
    (claw,) = s.part("爪", 25630)
    yield finish(
        s,
        "𤂅",
        "右上は爪の左払いと二点。" + note,
        s.part("𤂅", 60329, keep=(0, 5, 6, 7, 8)),
        s.part("𤂅", 60329, 247, 469, 565, 838, keep=(12,)),
        ink(fit([claw[:7] + claw[11:12] + claw[16:]], 586, 411, 956, 833), 7, 7),
        s.part("𤂅", 60329, 726, 477, 862, 685, keep=(3,)),
        s.part("𤂅", 60329, 858, 491, 1004, 722, keep=(3,)),
        panel(s, 264, -69, 561, 430),
    )
    yield finish(
        s,
        "𥴰",
        "竹冠。立の頭は縦画。" + note,
        s.part("𥴰", 60728, keep=(1, 3, 8, 9, 11)),
        s.part("𥴰", 60728, 670, 574, 837, 703, keep=(0,)),
        s.part("𥴰", 60728, 405, 347, 954, 585, keep=(10,)),
        s.part("端", 29561, 52, 437, 436, 627, keep=(3,)),
        panel(s, 476, -77, 897, 331),
    )
    yield finish(
        s,
        "𥶹",
        "竹冠の下は靜。" + note,
        s.part("𥶹", 60732, keep=(0, 1, 2, 3, 4, 5, 9, 10, 11, 12, 13, 14)),
        panel(s, 92, -79, 434, 326),
    )
    yield finish(
        s,
        "𧓔",
        "下に虫。" + note,
        s.part("䊅", 6442, 37, 286, 396, 833, keep=(0, 1, 2)),
        s.part("靚", 43547, 414, 296, 967, 836, keep=(0, 1, 2, 3)),
        s.part("蛪", 35970, 83, -79, 950, 275, keep=(0, 1, 2)),
    )
    yield finish(
        s,
        "𩇗",
        "右は旡。" + note,
        left(s, 478),
        ink(s.part("旡", 20184, 438, -76, 968, 821), 6, 1),
    )
    yield finish(
        s,
        "𩇜",
        "右は先。" + note,
        left(s, 464),
        s.part("䚚", 7593, 455, -78, 970, 834, keep=(6,)),
    )
    yield finish(
        s,
        "𩇠",
        "右は盍。" + note,
        left(s, 456),
        s.part("饁", 44465, 441, -51, 984, 834, keep=(0, 1, 2, 3, 4)),
    )
    yield finish(
        s,
        "𩇣",
        "右は瑟。" + note,
        left(s, 382),
        s.part("璱", 26689, 360, -78, 978, 832, keep=(0, 1, 2, 4, 5, 6)),
    )
    yield finish(
        s,
        "𩗼",
        "風の中は虫。" + note,
        s.part("䬉", 8780, keep=(2,)),
        s.part("䬉", 8780, 141, -68, 517, 698, keep=(3, 4, 5)),
        s.part("靚", 43547, 524, 459, 975, 817, keep=(0,)),
        panel(s, 594, 108, 925, 438),
    )

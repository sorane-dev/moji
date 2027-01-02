"""Figure-specific strokes for characters whose unified default has other parts."""

from ..static import assembled
from .singles import Drawing, collect, ink


def finish(s, ch, description, *parts, variation=None):
    key = (ord(ch),) if variation is None else (ord(ch), 0xE0100 + variation)
    origins = "、".join(f"{letter} cid{cid:05}" for cid, letter in s.used.items())
    s.used.clear()
    return key, origins + " / " + description, assembled(collect(parts))


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㣺",
        "鉤をつけず左右の点を縦の中央に揃える",
        s.part("㣺", 3830, 76, 170, 251, 541, keep=(3,)),
        s.upright(336, -78, 839),
        s.part("㣺", 3830, 484, 160, 705, 544, keep=(0,)),
        s.part("㣺", 3830, 708, 165, 939, 544, keep=(2,)),
        variation=1,
    )
    for ch, cid, keep, box in (
        ("㔕", 2740, (0, 1, 2), (57, 25, 458, 462)),
        ("㧉", 4048, (0, 2), (394, -49, 959, 453)),
        ("㪂", 4247, (0, 1, 2, 3), (52, 64, 427, 454)),
        ("㰟", 4690, (0, 1, 2, 3), (50, 23, 444, 459)),
    ):
        yield finish(
            s,
            ch,
            "气の下を乙の折れに",
            s.part(ch, cid, keep=keep),
            ink(s.part("乞", 9639, *box, keep=(1,)), 10, 2),
        )
    yield finish(
        s,
        "㪔",
        "左に二本の縦と、左右に分かれる林",
        s.part("㪔", 4265, 551, -78, 969, 830, keep=(1, 2)),
        s.upright(190, -78, 831, 58),
        s.upright(465, -74, 831, 58),
        s.cross(38, 322, 600, 0.58),
        s.cross(329, 601, 600, 0.59),
        s.part("靡", 43566, 36, -45, 173, 529, keep=(1,)),
        s.upright(279, 137, 526, 48),
        s.upright(353, 119, 524, 48),
        s.part("靡", 43566, 555, 85, 640, 324, keep=(3,)),
    )
    yield finish(
        s,
        "𭁻",
        "冖の下に屇を置き、尸と田を大きく",
        s.part("冥", 10995, 59, 622, 945, 837, keep=(6,)),
        s.part("屇", 15800, 61, -80, 892, 621),
    )

"""Distinguish the grass forms of 雚. Reuse a sloping head to the right of a radical."""

from .fragments import fit
from .herbs import split
from .registered_forms import finish
from .singles import Drawing, ink
from .watchers import grasp, watch


def grass(s, x=45, r=956, b=667, t=841):
    return fit(split(s.glyph("蘆", 35550)[0]), x, b, r, t)


def heron(s, x, r, separate=False):
    head = (
        grass(s, x + 4, r)
        if separate
        else s.part("艹", 58885, x + 10, 667, r, 839, variant=1)
    )
    return [
        head,
        s.part("觀", 37383, x + 44, 438, r, 647, keep=(0, 1, 6, 7)),
        s.part("觀", 37383, x, -78, r - 6, 416, keep=(2, 3, 4, 5)),
    ]


def draw(original):
    s = Drawing(original)
    for ch, c, cid, p, edge, x, v, sep in (
        ("勸", "觔", 37407, (0,), 533, 519, 2, False),
        ("歡", "歝", 22560, (6,), 537, 530, 2, False),
        ("觀", "靦", 43575, (6, 7, 8, 9), 527, 492, 3, True),
        ("顴", "顛", 43994, (3, 4, 9, 10, 11, 12), 520, 514, 2, False),
        ("鸛", "鵑", 46235, (0, 1, 2, 3, 9, 10, 11), 511, 522, 2, False),
    ):
        yield finish(
            s,
            ch,
            ("雚の草冠は二つの十" if sep else "雚の草冠は中央に向かう横画を置かない")
            + "。隹の短い画は左払い",
            *heron(s, 34, edge, sep),
            s.part(c, cid, x, -78, 967, 829, keep=p),
            variation=v,
        )
    desc = "雚の草冠は中央に向かう横画を置かない。隹の短い画は左払い"
    yield finish(s, "𢑆", desc, s.part("彇", 17303, keep=(0,)), *heron(s, 334, 962))
    yield finish(
        s,
        "𥐓",
        desc,
        s.part("矱", 28165, 33, -74, 414, 836, keep=(0,)),
        *heron(s, 402, 961),
    )
    desc = "草冠は二つの十。隹の短い画は左払い"
    warm = s.part("燋", 25425, 353, -73, 964, 642, keep=(0, 1, 2, 3, 5, 6, 7, 8))
    (warm[0],) = fit([warm[0]], 351, -71, 484, 96, keep=False)
    yield finish(
        s, "藮", desc, grass(s), s.part("㯓", 4608, 30, -78, 393, 645, keep=(7,)), warm
    )
    yield finish(
        s,
        "𦿕",
        desc,
        grass(s),
        ink(s.part("攜", 19848, 43, 208, 350, 641, keep=(0,)), 3, 3),
        s.part("隻", 43180, 375, 235, 949, 644, keep=(2, 3, 4, 5)),
        ink(s.part("樂", 21921, 43, -78, 955, 210, keep=(5,)), 3, 2),
    )
    yield finish(
        s,
        "𧅚",
        "草冠は二つの十。矍の中の隹の短い画は左払い",
        grass(s, 43, 967, 663, 846),
        grasp(s, 65, 935, -77, 641),
    )
    yield finish(
        s,
        "𫉬",
        desc,
        grass(s),
        s.part("㹣", 5318, 36, -78, 359, 626, keep=(4,)),
        s.part("隻", 43180, 332, -78, 953, 645),
    )
    yield finish(
        s,
        "㒛",
        "羽の左右とも二つの左払い。隹の短い画も左払い",
        s.part("㒛", 2611, keep=(3,)),
        s.part("翟", 32035, 362, 481, 932, 829, keep=(0, 1)),
        s.part("翟", 32035, 268, -78, 953, 455, keep=(2, 3, 4, 5)),
    )
    yield finish(
        s,
        "匷",
        "匚に瞿。隹の短い画は左払い",
        s.part("匣", 11595, keep=(5,)),
        watch(s, 202, 885, 82, 706),
    )
    yield finish(
        s,
        "䩌",
        "面に焦。隹の短い画は左払い",
        s.part("䩈", 8581, keep=tuple(range(5, 11))),
        s.part("燋", 25425, 462, -77, 973, 838, keep=(0, 1, 2, 3, 5, 6, 7, 8)),
    )
    yield finish(
        s,
        "𤢐",
        "亠の上は縦画、隹の短い画は左払い",
        s.part("獟", 26138, keep=(4,)),
        s.part("擁", 19650, 344, 693, 962, 834, keep=(1,)),
        s.part("擁", 19650, 337, -74, 618, 537, keep=(2,)),
        s.part("擁", 19650, 347, 407, 543, 669, keep=(3,)),
        s.part("擁", 19650, 565, -65, 973, 666, keep=(4, 5, 6, 7)),
    )

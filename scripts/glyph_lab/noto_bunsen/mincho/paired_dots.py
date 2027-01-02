"""Two-dot 辶 in Extension A and a few specified IVS. Preserve the siblings."""

from .alternates import curve, line
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink
from .watchers import grasp


def walk(s, x=37, b=-76, r=964, t=815):
    return s.part("辿", 40077, x, b, r, t, keep=(0, 1, 3))


def draw(original):
    s = Drawing(original)
    for ch, cid, omit, left, bottom, top, v in (
        ("䢊", 8109, (0, 2), 334, 53, 807, None),
        ("䢎", 8113, (0, 3), 338, 57, 816, None),
        ("䢙", 8124, (2, 7), 337, 49, 819, None),
        ("䢜", 8128, (0, 3), 319, 43, 830, None),
        ("迌", 40110, (0, 4), 296, 81, 805, None),
        ("逰", 40376, (0, 3), 317, 39, 835, None),
        ("遈", 40440, (0, 5), 319, 90, 827, None),
        ("䢡", 8133, (0, 4), 332, 41, 829, None),
        ("䢨", 8140, (1, 5), 313, 54, 836, None),
        ("䢩", 8141, (0, 6), 318, 56, 831, None),
        ("䢪", 8142, (0, 7), 311, 43, 834, None),
        ("䢮", 8147, (4, 11), 308, 44, 838, None),
        ("邆", 40621, (1, 6), 307, 69, 831, None),
        ("䢫", 8143, (0, 6), 321, 32, 843, 0),
        ("𨗨", 61176, (0, 2), 324, 46, 840, None),
        ("𨑨", 61165, (0, 1), 388, 76, 819, None),
    ):
        pcs = s.glyph(ch, cid)
        body = s.part(
            ch,
            cid,
            left,
            bottom,
            949,
            top,
            keep=[i for i in range(len(pcs)) if i not in omit],
        )
        if ch in "䢩䢨䢪逰䢮邆":
            body = ink(body, 2, 1)
        yield finish(
            s, ch, "二点のしんにょう、右側は元字のまま", walk(s), body, variation=v
        )
    for ch, cid, right, v, box, dx, dy in (
        ("䢍", 20103, "方", None, (320, 64, 944, 839), 7, 2),
        ("䢒", 9738, "交", None, (328, 62, 952, 839), 6, 2),
        ("䢓", 15434, "宇", None, (320, 42, 950, 838), 6, 2),
        ("䢑", 22869, "氐", None, (329, 46, 953, 834), 5, 1),
        ("䢚", 20617, "更", None, (325, 64, 952, 818), 7, 2),
        ("䢦", 26212, "率", 0, (341, 51, 970, 839), 5, 2),
        ("䢧", 32004, "翏", None, (308, 47, 950, 830), 5, 1),
        ("䢢", 10266, "倉", None, (315, 41, 967, 845), 5, 2),
        ("迗", 14057, "天", None, (336, 56, 961, 813), 8, 3),
        ("䢝", 9725, "亞", None, (329, 73, 957, 811), 7, 1),
        ("遪", 11849, "參", None, (310, 61, 956, 838), 5, 1),
        ("䢱", 38881, "賣", None, (324, 38, 962, 839), 4, 1),
        ("迳", 13238, "圣", None, (319, 79, 953, 819), 6, 1),
    ):
        yield finish(
            s,
            ch,
            "二点のしんにょうに" + right,
            walk(s),
            ink(s.part(right, cid, *box), dx, dy),
            variation=v,
        )
    a, b, _, p, q, c, _ = s.glyph("䢭", 8145)
    p = p[:5] + [
        curve((708, 125), (790, 53), (897, 8)),
        curve((906, 44), (929, 61), (958, 70)),
        line(959, 83),
        curve((830, 116), (738, 176), (683, 243)),
        *p[7:],
    ]
    yield finish(
        s,
        "䢭",
        "二点のしんにょう。欠の最後は右払い",
        walk(s),
        fit([a, b, p, q, c], 301, 37, 961, 839),
    )
    p = s.glyph("䢋", 8110)[1]
    yield finish(
        s,
        "䢋",
        "二点のしんにょう、右は両方とも縦",
        walk(s),
        p[:5] + [line(457, 80), line(469, 80), line(523, 97), line(523, 709)] + p[8:],
        variation=0,
    )
    yield finish(
        s,
        "䢛",
        "二点のしんにょう、内側の八を儿に",
        walk(s),
        s.part("䢛", 8126, keep=(5,)),
        s.part("䢛", 8126, 485, 175, 774, 454, keep=(3, 4)),
        ink(s.part("児", 10865, 438, 491, 570, 689, keep=(2,)), 10, 6),
        ink(s.part("児", 10865, 621, 507, 799, 688, keep=(0,)), 11, 5),
    )
    yield finish(
        s,
        "䢠",
        "二点のしんにょう、火の下の二画を縦に",
        walk(s),
        s.part("䢠", 8132, 349, 455, 955, 838, keep=(0, 3)),
        s.cross(319, 950, 318, 0.84),
        s.upright(474, 39, 452),
        s.upright(726, 42, 455),
    )
    yield finish(
        s,
        "䢰",
        "一点のしんにょう。翟の上は羽、下の隹の短い画を左に払う",
        s.part("逐", 40287, keep=(0, 2)),
        ink(s.part("翟", 32035, 317, 44, 948, 830), 5, 1),
        variation=1,
    )
    yield finish(
        s,
        "䢬",
        "二点のしんにょう、舜の左下は夕に点",
        walk(s),
        ink(s.part("舜", 62609, 341, 48, 954, 837, variant=1), 5, 1),
    )
    yield finish(
        s,
        "䢯",
        "二点のしんにょう、炎の下は夕に点と枡形の右側",
        walk(s),
        ink(s.part("炎", 24782, 325, 464, 955, 834), 9, 7),
        ink(s.part("舜", 62609, 346, 63, 960, 441, keep=(3, 4, 5), variant=1), 6, 2),
    )
    yield finish(
        s,
        "䢲",
        "二点のしんにょう、隹の短い画は左払い、下に又",
        walk(s),
        grasp(s, 282, 953, 54, 832),
    )
    a, _, b, p, _ = s.glyph("䢤", 8136)
    p = p[:17] + [
        line(769, 524),
        curve((792, 363), (822, 226), (916, 141)),
        curve((929, 175), (946, 189), (971, 194)),
        line(973, 205),
        curve((864, 301), (805, 428), (790, 546)),
        *p[21:],
    ]
    yield finish(
        s,
        "䢤",
        "二点のしんにょう、右の木を下に払う",
        walk(s),
        ink(fit([a, b, p], 315, 51, 970, 830), 2, 2),
    )
    yield finish(
        s,
        "䢖",
        "二点のしんにょうに聿",
        walk(s),
        s.part("䢖", 8121, 344, 55, 952, 839, keep=(1, 2, 3)),
    )
    yield finish(
        s,
        "遢",
        "一点のしんにょう、上を日にして下を羽に",
        s.part("𨕫", 61172, keep=(0, 1)),
        s.part("日", 20195, 363, 521, 892, 827),
        s.part("遢", 40515, keep=(6, 7)),
        variation=3,
    )
    yield finish(
        s,
        "遲",
        "一点のしんにょう、牛の上は四つの横画",
        s.part("逮", 40370, keep=(1, 6)),
        s.part("遲", 40558, 296, 36, 957, 831, keep=(0, 1, 2, 3, 4, 7, 8, 9)),
        variation=2,
    )
    yield finish(
        s,
        "䢕",
        "二点のしんにょうと戍",
        walk(s),
        ink(s.part("戍", 18532, 336, 46, 946, 838), 6, 1),
    )
    yield finish(
        s,
        "䈗",
        "竹冠の下は儿のある俊",
        s.part("䈗", 6326, keep=(4, 5)),
        ink(s.part("俊", 10169, 47, -78, 971, 596), 0, 4),
    )

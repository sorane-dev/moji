"""The open gap between the projecting stem and 口 in 周.

Take the IVS forms of 周, 彫, 鵰, 凋 and 調 from Noto Serif CJK JP.
In 霌 and 䯾 the lower 口 shares a contour with its frame. Change
only the cross there, to retain the original joins and stroke weight.
"""

from .fragments import fit
from .herb_heads import two_crosses
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)
    common = "周の縦画を二本目の横画より下へ延ばし、口から離す"
    for ch, cid, index, box in [
        ("㓮", 2699, 5, (186, 370, 508, 708)),
        ("㚋", 3142, 3, (540, 370, 825, 717)),
        ("㟘", 3524, 3, (521, 370, 824, 717)),
        ("㨄", 4110, 3, (482, 370, 815, 717)),
        ("䎻", 6766, 3, (534, 370, 828, 717)),
        ("䓟", 7097, 2, (259, 256, 749, 531)),
        ("䞴", 7887, 3, (519, 416, 805, 727)),
        ("䧓", 8454, 3, (495, 370, 818, 717)),
        ("䯾", 9043, 4, (254, 189, 754, 394)),
        ("霌", 43360, 5, (266, 207, 737, 427)),
    ]:
        body = list(s.glyph(ch, cid))
        body.pop(index)
        note = common
        if ch == "䓟":
            body[0:1] = two_crosses(body[0], 8, 22)
            note += "。草冠を分ける"
        yield finish(s, ch, note, body, s.part("周", 61737, *box, keep=(1,), variant=0))
    yield finish(
        s,
        "翢",
        common + "。羽の四画は左へ払う",
        s.part("鵰", 46281, 34, -78, 478, 806, keep=(4, 5, 6, 7)),
        ink(s.part("羽", 58823, 510, -78, 963, 813, variant=0), 7, 1),
    )
    for ch, radical, keep, box, edge in [
        ("𥺝", "䊗", (0, 1, 6), (33, -78, 427, 838), 353),
        ("𦈺", "䍎", (11,), (45, 24, 411, 840), 350),
        ("𧣷", "䚪", (1, 2, 3, 4, 5, 6), (30, -76, 408, 839), 380),
        ("𧮻", "𧯇", (1, 2, 9, 10), (39, -62, 431, 822), 394),
        ("𧳜", "𧳅", (0, 1, 2, 3), (40, -75, 436, 836), 378),
        ("𨉜", "軇", (2, 3, 4, 5), (23, -77, 433, 842), 378),
        ("𨡑", "醜", (0, 1, 2, 3, 4, 5), (30, -70, 447, 811), 397),
        ("𩈮", "䩉", (0, 1, 2, 3, 4, 5), (27, -34, 451, 791), 416),
        ("𩋙", "韃", (6, 7, 8, 9), (36, -77, 411, 837), 355),
    ]:
        left = {
            "䊗": 6462,
            "䍎": 6655,
            "䚪": 7610,
            "𧯇": 61089,
            "𧳅": 61097,
            "軇": 39678,
            "醜": 41143,
            "䩉": 8582,
            "韃": 43724,
        }[radical]
        yield finish(
            s,
            ch,
            common,
            s.part(radical, left, *box, keep=keep),
            s.part("調", 62705, edge, -78, 960, 807, keep=(4, 7, 8, 9), variant=1),
        )
    yield finish(
        s,
        "𡦝",
        common,
        s.part("彫", 61748, 38, -78, 511, 806, keep=(3, 4, 5, 6), variant=1),
        s.part("㹲", 5333, 511, -78, 958, 836, keep=(1, 2)),
    )
    yield finish(
        s,
        "𢛇",
        common,
        s.part("周", 61737, 44, 246, 927, 829, variant=0),
        s.part("慰", 18230, 42, -55, 956, 206, keep=(4, 5, 6, 7)),
    )
    yield finish(
        s,
        "𢽧",
        common,
        s.part("彫", 61748, 28, -78, 561, 806, keep=(3, 4, 5, 6), variant=1),
        s.part("㪥", 4282, 518, -79, 969, 837, keep=(6, 7)),
    )
    yield finish(
        s,
        "𤂂",
        common,
        s.part("瀺", 24620, 44, -80, 289, 826, keep=(0, 1, 2)),
        s.part("調", 62705, 282, -79, 967, 830, variant=1),
    )
    yield finish(
        s,
        "𥮐",
        common,
        s.part("䉃", 6372, 38, 564, 954, 838, keep=(2, 3)),
        s.part("周", 61737, 65, -78, 916, 579, variant=0),
    )
    yield finish(
        s,
        "𥶏",
        common,
        s.part("籱", 30368, 46, 581, 948, 838, keep=(13, 14)),
        s.part("調", 62705, 36, -79, 959, 556, variant=1),
    )
    yield finish(
        s,
        "𦶌",
        common + "。草冠を分ける",
        fit(two_crosses(s.glyph("䓟", 7097)[0], 8, 22), 51, 638, 953, 833),
        s.part("凋", 62030, 44, -78, 952, 608, variant=1),
    )
    yield finish(
        s,
        "𩗪",
        common + "。風の内側の上は左払い",
        s.part("𩖸", 61403, keep=(4,)),
        s.part("颭", 44108, 153, -35, 505, 699, keep=(2, 3, 4)),
        s.part("鵰", 46281, 585, 140, 951, 815, keep=(4, 5, 6, 7)),
    )

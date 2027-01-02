"""Speech and the distinguishing third/fourth bars of the 譄 forms."""

from .alternates import remap
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    for ch, cid, which, left, right in (
        ("㶆", 5069, (4, 5, 6), 272, 300),
        ("䃴", 6016, (9, 10), 321, 343),
        ("䊰", 6488, (0, 1, 5), 326, 348),
    ):
        yield finish(
            s,
            ch,
            "諸の言偏は横画から。者に点を入れる",
            s.part(
                ch,
                cid,
                30,
                -35 if ch == "䃴" else -74,
                left,
                800 if ch == "䃴" else 834,
                keep=which,
            ),
            s.part("儲", 10814, right, -78, 972, 835, keep=(0, 1, 2, 3, 4, 5, 6, 7, 9)),
        )
    parts = s.glyph("䜢", 7737)
    arch = parts[9]
    up = remap(
        s.glyph("亠", 9730)[0][2:7],
        lambda x, y: (x + 160, 734 + round((y - 427) * 0.44)),
    )
    roof = arch[:4] + arch[10:57] + up + arch[62:]
    yield finish(
        s,
        "䜢",
        "言偏は横画から。憲の宀の頭は縦画にする",
        s.part("訁", 37505, 34, -68, 362, 827),
        parts[3:7],
        roof,
        parts[10:],
        variation=1,
    )
    part = s.glyph("䜃", 7702)
    slash = remap(s.glyph("隼", 43182)[2][30:35], lambda x, y: (x + 177, y - 5))
    yield finish(
        s,
        "䜃",
        "誰の言偏は横画から。隹の短い画は左払い。下は土",
        s.part("計", 37518, 78, 786, 377, 855, keep=(0,)),
        part[1:3],
        part[4:6],
        part[6][:38] + slash + part[6][38:],
        part[7:10],
        remap(part[10], lambda x, y: (x, y - 20)),
    )
    for var, count in ((2, 3), (6, 4)):
        cap = remap(
            s.glyph("亠", 9730)[0],
            lambda x, y, count=count: (
                x - 7 if x < 441 else x - 295 if x < 650 else x - 559,
                (615 if count == 3 else 666)
                + (y - 398 if y <= 530 else y - 464 if count == 3 else y - 515),
            ),
        )
        heights = (481, 353) if count == 3 else (550, 440, 330)
        yield finish(
            s,
            "譄",
            "言偏は縦画と横画" + ("三本" if count == 3 else "四本") + "。曽の中央は田",
            cap,
            *[s.part("譄", 38226, 73, h, 360, h + 79, keep=(2,)) for h in heights],
            s.part("譄", 38226, 79, -76, 381, heights[-1] - 62, keep=(12, 13)),
            s.part(
                "噌",
                61834,
                424,
                -79,
                972,
                839,
                keep=(0, 1, 2, 3, 4, 5, 8, 9, 10),
                variant=0,
            ),
            variation=var,
        )

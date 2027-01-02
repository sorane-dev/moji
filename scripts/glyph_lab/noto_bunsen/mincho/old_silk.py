"""Selected forms with 糸, 爭, 羽 and 令. Keep left and right parts independent."""

from .alternates import END, curve, line, start
from .fragments import fit
from .lintels import thread
from .registered_forms import finish
from .singles import Drawing, ink


def double_thread(s, *box):
    a = s.part("絲", 30902, *box)
    return [ink([p], 5, 3)[0] if j < 4 else p for j, p in enumerate(a)]


def bottom(s, left, bottom, right, top):
    p = s.glyph("命", 12119)[4]
    q = [start(383, 401), line(391, 372), line(548, 372), *p[1:17], END]
    return fit([q], left, bottom, right, top)


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "䋫",
        "糸偏の下を小に、右に爭",
        thread(s, 395),
        s.part("爭", 25636, 375, -78, 965, 836),
    )
    yield finish(
        s,
        "䱢",
        "魚偏に爭",
        s.part("䱢", 9148, keep=(0, 1, 2, 3, 8, 9, 10, 11, 12, 13)),
        s.part("爭", 25636, 431, -78, 965, 836),
    )
    yield finish(
        s,
        "䍵",
        "羊偏に爭",
        s.part("䍵", 6694, keep=(0, 5)),
        s.part("爭", 25636, 414, -78, 965, 836),
    )
    for c, t, cid, keep, left in (
        ("䋱", "來", 6556, (4, 5, 6), 365),
        ("䋿", "畏", 6571, (4, 5, 6, 7, 8, 9), 391),
    ):
        yield finish(
            s, c, "糸偏の下は小、右に" + t, thread(s, left), s.part(c, cid, keep=keep)
        )
    yield finish(
        s,
        "䋚",
        "糸偏の下は小、右は羽",
        thread(s, 397),
        s.part("羽", 58823, 386, -76, 965, 817, variant=0),
    )
    yield finish(
        s,
        "䌈",
        "糸偏の下を小に、右は冃と羽",
        thread(s, 392),
        s.part("溻", 23915, 427, 491, 918, 822, keep=(3, 4, 8)),
        s.part("羽", 58823, 380, -77, 963, 453, variant=0),
    )
    yield finish(
        s,
        "綒",
        "糸偏の下は小、右は孚",
        thread(s, 382),
        s.part("孚", 15353, 358, -78, 965, 840),
    )
    yield finish(
        s,
        "絉",
        "糸偏の下は小、右は朮",
        thread(s, 398),
        s.part("朮", 20725, 380, -77, 965, 838),
    )
    yield finish(
        s,
        "䌐",
        "糸偏と覓の三点",
        thread(s, 379),
        s.part("覓", 37309, 345, -78, 967, 841),
    )
    yield finish(
        s,
        "䌥",
        "糸偏と㥯の三点",
        thread(s, 364),
        s.part("㥯", 3951, 338, -78, 976, 841),
    )
    yield finish(
        s,
        "䏈",
        "耳と対になった糸、下はどちらも小",
        s.part("䏈", 6780, 33, -76, 351, 817, keep=(6, 7, 8, 9)),
        double_thread(s, 346, -78, 972, 843),
    )
    yield finish(
        s,
        "蕬",
        "草冠の下に小を二つ持つ絲",
        s.part("蕬", 35160, keep=(7,)),
        double_thread(s, 39, -78, 972, 627),
        variation=0,
    )
    yield finish(
        s,
        "䘤",
        "衣偏の上の縦と朮",
        s.part("複", 36980, keep=(0,)),
        s.part("朮", 20725, 330, -78, 974, 836),
    )
    non = s.glyph("䙣", 7535)
    p = non[3]
    non[3] = (
        p[:14]
        + [
            curve((530, 14), (489, -39), (378, -65)),
            line(389, -82),
            curve((561, -58), (592, 5), (592, 76)),
        ]
        + p[17:]
    )
    yield finish(
        s,
        "䙣",
        "衣偏の上を縦画に、非の左は横画の下を払う",
        s.part("複", 36980, 32, -77, 380, 838, keep=(0,)),
        non[2:],
    )
    yield finish(
        s,
        "䍅",
        "缶に令、下は卩",
        s.part("缶", 31707, 42, -69, 437, 840),
        s.part("令", 9833, 408, 319, 969, 837, keep=(0, 1)),
        bottom(s, 448, -80, 897, 365),
    )
    wings = [
        p[:5]
        + [
            line(x, -76),
            line(x + 16, -76),
            curve((x + 40, -76), (x + 64, -64), (x + 64, -53)),
        ]
        + p[12:]
        for p, x in zip(s.glyph("羽", 58823, 0), (389, 832), strict=True)
    ]
    yield finish(
        s,
        "䎆",
        "上に羽、下に令の横画と卩",
        ink(fit(wings, 71, 465, 924, 831), 3, 4),
        s.part("令", 9833, 31, 168, 973, 466, keep=(0, 1)),
        bottom(s, 167, -80, 829, 231),
    )

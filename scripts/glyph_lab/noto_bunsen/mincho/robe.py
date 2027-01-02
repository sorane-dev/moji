"""Robe, township and 臱 compounds with several independent distinctions."""

from .alternates import shift
from .chambers import paired
from .registered_forms import finish
from .singles import Drawing, ink


def robe(s, x, b=-76, r=966, t=838, *, bar=False):
    if bar:
        return s.part("滾", 24044, x, b, r, t, keep=(3, 4, 5))
    dot, cap, hole, body = s.part("滾", 62390, x, b, r, t, keep=(1, 4, 5, 6), variant=1)
    return [shift(dot, 5, 10), cap, hole, body]


def border(s, x, b, r, t):
    parts = s.part("臱", 33162, x, b, r, t)
    # Preserve both endpoints of the long horizontal. Only its terminal
    # needs shortening to leave light below the hook on the right leg.
    parts[1][22:23] = shift(parts[1][22:23], 0, -11)
    return ink(parts, 3 if r - x < 590 else 2, 0) if r - x < 680 else parts


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㙥",
        "土偏。右は袞で、八の下に口を置く",
        s.part("㙥", 3104, 37, 71, 365, 818, keep=(6,)),
        robe(s, 278, r=974),
    )
    yield finish(
        s,
        "㙻",
        "土偏。廛の里の下は儿にし、右脚を曲げてはねる",
        s.part("㙥", 3104, 35, 71, 309, 818, keep=(6,)),
        s.part("廛", 17081, 263, -77, 962, 837),
    )
    cap = s.part("宀", 15418, 42, 610, 958, 838)[0]
    cap[6:9] = shift(cap[6:9], 34, 8)
    yield finish(
        s,
        "㝰",
        "宀の下に臱。自と方の間は穴で儿を置き、方の頭は縦画",
        cap,
        border(s, 43, -78, 954, 683),
    )

    roof = s.glyph("㢍", 3719)[4]
    top = s.glyph("廛", 17081)[7]
    yield finish(
        s,
        "㢍",
        "广の内部は英。草冠を左右の十に分け、下に央を置く",
        roof[:2] + shift(top[10:15], 33, -29) + roof[7:],
        *paired(s, 227, 947, 450, 657),
        s.part("㢍", 3719, keep=(1, 2, 3)),
    )
    yield finish(
        s,
        "㦬",
        "忄の右を羅にし、糸の下は中央の縦画の左右に払いと点。隹は左払い",
        s.part("㦬", 4019, 31, -73, 302, 835, keep=(4, 5, 6)),
        s.part("羅", 31856, 275, -77, 967, 812),
    )

    yield finish(
        s,
        "㨰",
        "扌に袞。上の短い横画から右へ払い、その下は口",
        s.part("㨰", 4156, 37, -74, 337, 836, keep=(6,)),
        robe(s, 339, r=964, bar=True),
    )
    yield finish(
        s,
        "䙛",
        "衤の最初は縦画。右は袞で、八の下に口を置く",
        s.part("䙛", 7526, 31, -77, 369, 665, keep=(7,)),
        s.upright(159, 608, 834, 58),
        robe(s, 364, r=971),
    )
    yield finish(
        s,
        "䜇",
        "言偏は横画から。右は袞で、八の下に口を置く",
        s.part("䜇", 7706, 44, -69, 364, 700, keep=(2, 3, 4, 10, 11)),
        s.cross(77, 346, 764, 0.52),
        robe(s, 353, r=976),
    )
    yield finish(
        s,
        "滚",
        "氵の右は衮。八の右を点にして、下は厶",
        s.part("滚", 23981, keep=(0, 1, 2, 3, 4, 5, 6)),
        s.part("㙥", 3104, 698, 428, 967, 653, keep=(2,)),
    )
    bottom = ink(s.part("衮", 36665, 45, -74, 961, 661), 1, 1)
    bottom[2][:3] = shift(bottom[2][:3], 0, 36)
    bottom[2][23:] = shift(bottom[2][23:], 0, 36)
    bottom[3] = shift(bottom[3], 0, -7)
    yield finish(
        s,
        "蓘",
        "草冠を離し、下は衮。短い横画から右へ払う",
        *paired(s, 64, 957, 673, 836),
        bottom,
    )
    for variant in (1, 2):
        body = s.glyph("衮", 36665)
        yield finish(
            s,
            "衮",
            "八の下に厶。その下は衣の下部と接続し、八の右は"
            + ("払い" if variant == 1 else "短い横画から払う"),
            body[0],
            body[1],
            [*shift(body[2][:3], 0, 47), *body[2][3:23], *shift(body[2][23:], 0, 47)],
            ink(s.stroke("㇏", 590, 431, 955, 665), 9, 5) if variant == 1 else body[3],
            body[4],
            variation=variant,
        )

    root = "穴の下部は儿。自と穴、方の頭は縦画"
    yield finish(
        s,
        "䫵",
        "臱と頁。" + root,
        border(s, 34, -76, 555, 843),
        s.part("頁", 43856, 545, -78, 965, 810),
    )
    yield finish(
        s,
        "䰓",
        "髟の下に臱。" + root,
        ink(s.part("髟", 45205, 54, 545, 947, 838), 2, 4),
        border(s, 45, -77, 954, 530),
    )
    for glyph, part, c, cid, keep, box, left in [
        ("櫋", "木", "櫋", 22283, (6,), (42, -78, 371, 838), 364),
        ("矏", "目", "矏", 28102, (7, 8, 9, 10), (55, 35, 327, 782), 365),
        ("𡒳", "土", "墻", 13870, (0,), (28, 34, 334, 822), 338),
        ("𤁻", "氵", "沦", 23093, (0, 1, 2), (39, -69, 287, 832), 316),
        ("𥣰", "禾", "䅐", 6115, (4,), (36, -77, 362, 831), 351),
        ("𨲾", "長", "镾", 42693, (0,), (47, -72, 362, 814), 381),
    ]:
        yield finish(
            s,
            glyph,
            part + "の右に臱。" + root,
            s.part(c, cid, *box, keep=keep),
            border(s, left, -77, 972, 838),
        )

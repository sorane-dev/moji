"""Side by side components whose crowns or tops vary independently."""

from .alternates import line, remap
from .fragments import fit, solid
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)
    z = s.glyph("譱", 38333)
    yield finish(
        s,
        "𡤮",
        "女偏。右上に卝を置き、干の縦を下に伸ばして両側に言を置く",
        s.part("媪", 14936, 26, -75, 338, 836, keep=(0, 1)),
        s.upright(536, 661, 839, 55),
        solid(354, 715, 563, 744),
        s.upright(700, 661, 839, 55),
        s.cross(736, 955, 715, 0.63),
        s.upright(626, -78, 649, 58),
        s.cross(387, 915, 574, 0.59),
        s.cross(351, 973, 477, 0.67),
        fit(z[4:8] + z[11:], 346, -78, 606, 453),
        fit(z[:4] + z[9:11], 704, -78, 965, 453),
    )
    yield finish(
        s,
        "䕶",
        "草冠はつなぐ。言偏は横画から。隹の短い画は左払い",
        s.part("藹", 35515, keep=(0, 1, 2, 3, 4, 5)),
        s.part("雘", 43238, 411, -76, 973, 614, keep=(3, 4, 5, 6, 7, 8)),
        variation=0,
    )
    z = s.glyph("䖁", 7298)
    body = (
        z[5][:37]
        + [line(70, 275), line(25, 275), line(34, 246), line(70, 246)]
        + z[5][37:]
    )
    head = remap(
        s.glyph("亠", 9730)[0],
        lambda x, y: (
            x + 461 if x < 375 else x + 215 if x < 676 else x - 10,
            698 + (y - 398 if y <= 516 else y - 529),
        ),
    )
    yield finish(
        s,
        "䖁",
        "萬の草冠は十を二つ。冂の横画は左に出す。意の頭は縦画",
        remap(z[0], lambda x, y: (x + 9, y)),
        z[1],
        remap(z[2], lambda x, y: (x, y + 5 if y < 598 else y - 1)),
        z[3],
        remap(z[4], lambda x, y: (x, y - 11 if y > 130 else y)),
        body,
        s.part("𨭬", 61293, 39, 670, 477, 843, keep=(3, 4)),
        head,
        z[7:11],
        remap(z[11], lambda x, y: (x + 24 if x < 489 else x, y - 7 if y < 609 else y)),
        fit(z[12:], 533, 190, 950, 489),
    )
    sound = s.glyph("韺", 43841)
    left = sound[4][:5] + [line(446, 668), line(455, 681)] + sound[4][32:]
    yield finish(
        s,
        "韺",
        "音の頭は縦画。草冠は十を二つ。央の最後は右払い",
        remap(sound[0], lambda x, y: (x, y + (11 if y < 537 else -8))),
        sound[1:4],
        left,
        remap(sound[5], lambda x, y: (x, y - 11 if y > 549 else y)),
        sound[6:],
        s.part("𨭬", 61293, 480, 615, 967, 837, keep=(3, 4)),
        variation=2,
    )
    yield finish(
        s,
        "𨙏",
        "二点のしんにょう。上に艸の縦画を三本ずつ。下の章の頭は縦画",
        s.part("逹", 40403, keep=(0, 1, 2)),
        *[
            s.upright(x, y, 838 if y == 616 else 809, 53)
            for x, y in (
                (316, 655),
                (434, 616),
                (551, 655),
                (650, 655),
                (766, 616),
                (882, 655),
            )
        ],
        solid(344, 689, 576, 716),
        solid(683, 689, 913, 716),
        s.part("章", 29527, 280, 40, 953, 640),
    )
    _, *eyes, p = s.glyph("萬", 34381)
    p = p[:37] + [line(127, 269), line(62, 269), line(71, 240), line(127, 240)] + p[37:]
    yield finish(
        s,
        "𣈦",
        "上に日。禺の冂の横画は左に出す",
        s.part("昂", 20234, 171, 535, 856, 833, keep=(0, 1, 2)),
        fit([p, *eyes], 51, -74, 941, 507),
    )
    yield finish(
        s,
        "𥝃",
        "上に弗。下の禺の冂の横画は左に出す",
        s.part("髴", 45250, 56, 395, 962, 840, keep=(3, 4, 5, 6, 7)),
        fit([p, *eyes], 53, -78, 942, 405),
    )

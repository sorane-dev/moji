"""Food radicals that meet the right side or need a second local change."""

from .alternates import END, line, remap, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing


def draw(original):
    s = Drawing(original)

    def bars(r):
        return s.part("餌", 44317, 24, -79, r, 840, keep=(4, 5, 6, 7))

    def rise(r):
        return s.part("飯", 44246, 24, -72, r, 840, keep=(2, 3, 4))

    yield finish(
        s,
        "䬦",
        "食偏の横画を二本にし、殳と分ける",
        bars(422),
        s.part("設", 37597, 354, -79, 974, 834, keep=(4, 5, 6)),
    )
    yield finish(
        s,
        "䬧",
        "食偏の横画を二本にし、元と分ける",
        bars(421),
        s.part("沅", 23042, 360, -79, 975, 814, keep=(0, 4)),
    )
    yield finish(
        s,
        "䬲",
        "食偏の横画を二本にし、句と分ける",
        bars(406),
        s.part("狗", 25918, 404, -77, 959, 834, keep=(0, 1, 2)),
    )
    yield finish(
        s,
        "饞",
        "食偏の頭を縦画にし、下を払う",
        rise(370),
        s.part("饞", 44546, 357, -75, 975, 841, keep=(0, 1, 2, 3, 4, 5, 6)),
        variation=2,
    )
    yield finish(
        s,
        "䬽",
        "食偏は横画二本、兌の上を八に開く",
        bars(423),
        s.part("悅", 17814, 393, -79, 975, 837, keep=(2, 3)),
    )
    yield finish(
        s,
        "䭃",
        "食偏は縦画、今の中は横画",
        rise(395),
        s.part("捻", 19079, 373, -65, 977, 835, keep=(0, 1, 2, 3, 4, 5, 6)),
        variation=1,
    )
    yield finish(
        s,
        "䭛",
        "食偏は横画二本、敢の耳の上は丁",
        bars(353),
        s.part("敢", 19959, 353, -80, 971, 836),
    )
    first, second, body, *rest = s.glyph("廉", 58800, 0)
    eave = [start(932, 709), *body[13:28], END]
    inside = [start(744, 685), *body[1:11], line(508, 685), *body[29:]]
    yield finish(
        s,
        "䭠",
        "食偏は横画二本、广の中の兼の上を二つの払いに",
        bars(337),
        fit([eave, inside, first, second, *rest], 331, -78, 983, 839),
    )
    yield finish(
        s,
        "䭥",
        "食偏は横画二本。羊の中心を立て、食の上は横画",
        bars(363),
        s.part("養", 62940, 355, -79, 978, 836, variant=1),
    )
    yield finish(
        s,
        "餿",
        "食偏の頭を縦画に、叟の臼の下を左右に開く",
        rise(397),
        s.part("餿", 44458, 367, -75, 974, 836, keep=(4, 5, 6, 7)),
        variation=1,
    )
    yield finish(
        s,
        "𩜲",
        "食偏の下は横画二本。复の日の中を横画で区切る",
        bars(374),
        s.part("復", 17469, 367, -78, 971, 838, keep=(2, 3, 4, 5)),
    )
    top = s.glyph("餩", 44394)[0]
    crossed = remap(
        s.glyph("該", 37743)[5], lambda x, y: (x + 35, 491 + round((y - 658) * 0.76))
    )
    roof = [*crossed[:7], *top[7:21], line(454, 520), line(462, 491), *crossed[18:]]
    sweeps = s.part("該", 37743, 445, -80, 977, 427, keep=(0, 6))
    yield finish(
        s,
        "餩",
        "食偏の上を縦画に、人の下に短い横画",
        rise(415),
        roof,
        sweeps,
        s.cross(606, 768, 583, 0.53),
        variation=0,
    )
    yield finish(
        s,
        "𩜏",
        "食偏の頭は縦画、於の下は右上がり",
        rise(372),
        s.part("淤", 62376, 362, -78, 971, 841, keep=(3, 4, 5, 6), variant=1),
        variation=1,
    )

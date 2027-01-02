"""Restore the falling stroke in 截, even under the bar of 戈."""

from .alternates import curve, line, remap, shift
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def head(s, ch, cid, k, j, x, y):
    v = s.glyph(ch, cid)
    p = v[k]
    # Use the stroke under 戈 in 截. Preserve the original 左払い to its left.
    v[k] = p[:j] + [
        line(x, y),
        curve((x + 22, y + 28), (x + 50, y + 65), (x + 61, y + 83)),
        curve((x + 80, y + 83), (x + 90, y + 89), (x + 93, y + 100)),
        line(x + 19, y + 122),
        curve((x + 13, y + 84), (x - 9, y + 35), (x - 26, y)),
        *p[j : j + 4],
        *p[j + 8 :],
    ]
    if ch == "䥫":
        v[4][5] = curve((709, 373), (712, 374), (715, 376))
        v[2][22:24] = [line(386, 573), line(394, 544)]
    if ch == "䶪":
        for n in (3, 4):
            v[n] = remap(v[n], lambda x, y: (x + max(0, round((231 - x) * 0.075)), y))
    return v


def draw(original):
    s = Drawing(original)
    text = "截の隹の短い画を左払いに"

    def hand():
        return head(s, "擮", 19745, 1, 24, 532, 405)

    yield finish(s, "擮", text, hand())
    yield finish(s, "䥫", text, head(s, "䥫", 8348, 2, 28, 579, 403))
    yield finish(s, "䶪", text, head(s, "䶪", 9490, 1, 50, 605, 403))
    rat = s.part("䶇", 9453, 31, -78, 391, 838, keep=(0, 1, 2, 3, 4))
    rat[0] = shift(rat[0], 7, 0)
    rat[1] = shift(rat[1], 5, 0)
    rat[3] = shift(rat[3], -4, 0)
    yield finish(s, "𪖋", "鼠と截。" + text, rat, fit(hand()[:7], 404, -78, 969, 832))
    yield finish(
        s,
        "䟌",
        text,
        s.part("䟌", 7911, keep=(6,)),
        ink(s.part("截", 18573, 369, 43, 967, 838), 3, 0),
    )
    cut = s.part("截", 18573, 41, 279, 953, 842)
    cut[2:] = ink(cut[2:], 0, 5)
    yield finish(s, "䘁", text, cut, ink(s.part("虫", 35789, 50, -80, 953, 258), 2, 10))

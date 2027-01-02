"""Keep 皀, 良 and the open, hooked, and two-bar forms of 鄕 apart."""

from .alternates import line, shift
from .chambers import paired
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def hooked(s, *box):
    p = s.part("郷", 62852, variant=1)
    p[5:] = fit(p[5:], 37, -78, 335, 836)
    p[4][10:12] = shift(p[4][10:12], 7, 0)
    return fit(p, *box) if box else p


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "㗽",
        "上は白と匕を中央に置く鄕、下は口",
        ink(hooked(s, 32, 236, 963, 839), 0, 2),
        s.part("㗽", 2991, 171, -78, 840, 203, keep=(2, 3)),
    )
    yield finish(
        s,
        "䦳",
        "門の中は白と匕を中央に置く鄕",
        s.part("間", 42721, 89, -79, 928, 828, keep=(3, 4, 5, 6, 7, 8)),
        ink(hooked(s, 181, -7, 779, 425), 0, 2),
    )
    yield finish(
        s,
        "膷",
        "月の中は二本の横画。右は白と匕を中央に置く鄕",
        s.part("膷", 33026, 38, -77, 299, 819, keep=(2, 3, 4)),
        ink(hooked(s, 312, -78, 970, 840), 1, 0),
    )
    yield finish(
        s,
        "𧬰",
        "鄕の中央に白と匕、その下に言",
        ink(hooked(s, 42, 408, 950, 835), 1, 2),
        ink(s.part("讐", 38407, 52, -79, 955, 379, keep=(0, 1, 2, 3, 4, 5)), 1, 1),
    )
    yield finish(
        s,
        "薌",
        "草冠は二つの十。中央は白の下に匕",
        paired(s, 55, 943, 659, 838),
        hooked(s, 43, -76, 966, 633),
        variation=4,
    )
    yield finish(
        s,
        "薌",
        "草冠は二つの十。中央の下はまっすぐな縦と二本の横画",
        paired(s, 55, 943, 659, 838),
        fit(s.part("鄕", 40850, keep=(0, 1, 2, 5)) + hooked(s)[5:], 43, -76, 966, 633),
        variation=2,
    )
    base = hooked(s)
    base[:3] = fit(base[:3], 369, 362, 660, 841)
    base[4] = fit([base[4]], 699, -78, 975, 805)[0]
    yield finish(s, "鄕", "中央は白の下に右上がりで跳ねのある匕", base, variation=2)
    for variant, note in (
        (5, "中央は白と跳ねのない匕"),
        (3, "中央は白の下を短い横画と縦曲がりに"),
    ):
        p = hooked(s)
        v = p[3]
        if variant == 5:
            p[:3] = fit(p[:3], 351, 372, 668, 837)
            p[3] = v[:4] + [line(645, -29), line(645, 28)] + v[11:]
            p[5:] = fit(p[5:], 32, -78, 320, 812)
        else:
            p[:3] = fit(p[:3], 350, 352, 665, 838)
            p[5:] = fit(p[5:], 40, -60, 318, 838)
            p[3] = (
                v[:13]
                + [
                    line(432, 175),
                    line(616, 175),
                    line(642, 190),
                    line(576, 243),
                    line(543, 205),
                    line(432, 205),
                ]
                + v[18:]
            )
            p[4] = fit([p[4]], 695, -69, 966, 831)[0]
            p = ink(p, 2, 2)
        yield finish(s, "鄕", note, p, variation=variant)

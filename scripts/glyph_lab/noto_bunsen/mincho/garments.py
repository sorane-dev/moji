"""Clothing radical with an upright. Keep the distinctions in the right side."""

from .alternates import END, curve, line
from .dragons import folded_head
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def coat(s, right=391):
    return s.part("袙", 36750, 32, -77, right, 837, keep=(3,))


def draw(original):
    s = Drawing(original)
    yield finish(
        s,
        "䘯",
        "衣偏。肖の上は中央から左右へ払う",
        coat(s, 409),
        s.part("稍", 29071, 408, 583, 583, 796, keep=(1,)),
        s.part("稍", 29071, 732, 592, 945, 796, keep=(0,)),
        s.part("䘯", 7481, keep=(3, 4, 5)),
    )
    yield finish(
        s,
        "䘰",
        "衣偏。延の中の縦画は下で右へ曲げる",
        coat(s, 362),
        s.part("䘰", 7482, keep=(2,)),
        s.part("涎", 23415, 618, 137, 963, 823, keep=(3,)),
    )
    yield finish(
        s,
        "䘵",
        "衣偏。右は彔。水の上の二本の横画を左でつなぐ",
        coat(s, 402),
        s.part("綠", 30998, 409, -76, 970, 839, keep=(2, 3, 4)),
    )
    yield finish(
        s,
        "䙙",
        "衣偏。犀の中は縦画の左右に短い横画を二本ずつ",
        coat(s, 386),
        s.part("䙙", 7524, keep=(3, 4, 5)),
        s.part("犀", 25784, 500, 369, 933, 583, keep=(0, 1, 2, 3, 4)),
    )
    yield finish(
        s,
        "䙟",
        "衣偏。圍の中の韋は下の横画を左に出す",
        coat(s, 380),
        s.part("圍", 62103, 390, -79, 951, 811, variant=1, keep=(1, 2, 3, 4, 6, 7)),
        s.part("韋", 43743, 462, 29, 851, 288, keep=(0, 1)),
    )
    p = s.glyph("䙢", 7534)
    panel = p[5][:10] + p[5][15:]
    yield finish(
        s,
        "䙢",
        "衣偏。曾の頭は八。右の払いの上端は横画",
        coat(s, 395),
        ink(s.part("兮", 10918, 382, 573, 580, 795, keep=(0,)), 10, 11),
        ink(s.part("兮", 10918, 630, 558, 964, 829, keep=(2,)), 10, 6),
        ink(fit([p[3], panel, p[6]], 465, 284, 895, 584), 5, 3),
        ink(s.part("曾", 20633, 558, 351, 789, 503, keep=(0, 1)), 5, 3),
        fit(p[7:10], 443, -78, 907, 262),
    )
    p = s.glyph("䙨", 7541)
    p[3] = p[3][:27] + p[3][32:]
    post = s.upright(595, 266, 337, 59)
    p[1] = p[1][:9] + [line(654, 266)] + post[5:7] + post[1:3] + p[1][9:]
    yield finish(
        s, "䙨", "衣偏。果の下は縦画を立てて衣の下部を置く", coat(s, 385), p[1], p[3:]
    )
    p = s.glyph("䘿", 7497)
    stem = p[1]
    middle = [
        line(534, 248),
        line(545, 248),
        curve((573, 248), (588, 261), (588, 269)),
        line(588, 286),
    ]
    end = [
        line(509, -69),
        line(520, -69),
        curve((545, -69), (567, -55), (567, -46)),
        line(567, -12),
    ]
    p[1] = stem[:12] + middle + stem[16:22] + end + stem[26:]
    yield finish(
        s, "䘿", "衣偏。出の左端は上下とも縦画を下に出す", coat(s, 398), p[1:4]
    )
    yield finish(
        s,
        "䙒",
        "衣偏。畜の上は縦画。幺の短い左払いを点と合わせる",
        coat(s, 386),
        ink(s.part("畜", 27019, 376, 276, 963, 839, keep=(0, 6)), 6, 1),
        s.part("䙒", 7517, 417, -76, 928, 305, keep=(4, 5, 6, 7, 8)),
    )
    p = s.glyph("襩", 37216)
    p[6] = (
        p[6][:14]
        + [line(823, 409)]
        + p[6][16:22]
        + [line(851, 417), line(861, 417), curve((881, 417), (911, 422), (912, 435))]
        + p[6][25:]
    )
    p[6][7:9] = [line(501, 109), line(808, 109)]
    inner, bend = s.part("續", 31508, 451, 461, 851, 554, keep=(5, 6))
    inner[3] = curve((548, 530), (530, 506), (469, 489))
    window = (
        inner[:10]
        + [
            curve((807, 490), (825, 492), (825, 501)),
            line(818, 536),
            line(805, 536),
            line(796, 520),
        ]
        + bend[6:9]
        + [line(851, 554), line(851, 461), END]
    )
    yield finish(
        s,
        "襩",
        "衣偏。賣の上に士、横長の囲みの中に儿",
        coat(s, 374),
        p[:2],
        p[6:11],
        window,
    )
    _, a, b, p = s.glyph("黹", 47028)
    yield finish(
        s,
        "𧝉",
        "衣偏。黹の頭は二つの折れ。下に左払いと縦画",
        coat(s, 333),
        fit([a, b, folded_head(p)], 344, -78, 971, 839),
    )

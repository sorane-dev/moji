"""Old forms with two levels of grass, including 蒸 without the short bar."""

from .alternates import line, remap
from .fragments import fit
from .herb_heads import lean, two_crosses
from .registered_forms import finish
from .singles import Drawing, ink
from .yu import crown


def draw(original):
    s = Drawing(original)
    a = s.glyph("䕄", 7224)
    yield finish(
        s,
        "䕄",
        "草冠を二つの十にし、皿のすぐ上の横画を取る",
        two_crosses(a[1], 8, 22),
        a[2:6],
        fit(a[6:], 34, 228, 962, 648),
    )
    yield finish(
        s,
        "蕍",
        "草冠を分け、下は月の二点と二つの折れ",
        crown(s),
        s.part("渝", 23652, 36, -102, 983, 610),
    )
    p = s.glyph("𪅐", 61491)
    yield finish(
        s,
        "𪅐",
        "日の左右から上に出る二つの縦と短い横",
        p[:8],
        s.part("艹", 58885, 44, 598, 546, 833),
        p[9:],
    )
    a = s.glyph("虇", 35710)
    p = a[2]
    tips = remap(lean(640, 284), lambda x, y: (x, 284 + round((y - 284) * 0.71)))
    a[2] = p[:2] + [line(642, 284), *tips] + p[7:]
    a[3:7] = fit(a[3:7], 406, 363, 921, 511)
    a[2][11] = line(465, 346)
    yield finish(
        s,
        "虇",
        "上下二つの草冠を分ける。隹の短い画は左払い",
        a[0],
        s.part("艹", 58886, 50, 653, 949, 841),
        s.part("艹", 58886, 367, 512, 951, 647),
        a[2:],
    )
    yield finish(
        s,
        "𦻗",
        "草冠の横画はつなげ、進のしんにょうは一点",
        s.part("䓘", 7088, keep=(0,)),
        s.part("進", 40382, 37, -78, 958, 611),
    )
    for c, cid, keep in (("儰", 10809, (7,)), ("𤾸", 60592, (4, 5, 6))):
        yield finish(
            s,
            c,
            "草冠を分け、下に爲の三つの折れ",
            s.part(c, cid, keep=keep),
            s.part("艹", 58886, 307, 629, 960, 838),
            s.part("爲", 25644, 251, -78, 972, 606),
        )
    yield finish(
        s,
        "䓘",
        "草冠を分け、咎の右を払いから起こす",
        crown(s),
        s.part("咎", 12141, 38, -78, 955, 622),
    )
    yield finish(
        s,
        "㰶",
        "左は人を持つ咎",
        s.part("㰶", 4714, keep=(0, 1)),
        s.part("咎", 12141, 26, -65, 586, 836),
    )
    yield finish(
        s,
        "㹾",
        "犬偏と人を持つ咎",
        s.part("㹾", 5345, keep=(5,)),
        s.part("咎", 12141, 331, -79, 977, 836),
    )
    left = s.part("謙", 38125, 37, -69, 397, 826, keep=(1, 2, 3, 4, 11, 12))
    body = s.part("咎", 12141, 383, -78, 972, 836)
    yield finish(
        s, "䛮", "言偏は横画から。咎の右は払い", left, body[:3], ink(body[3:], 8, 3)
    )

"""Register 廴 with and without the short branch on its descending stroke."""

from .alternates import remap
from .fragments import fit
from .leaves import leaf
from .registered_forms import finish
from .singles import Drawing, ink
from .step_fork import cut

SIMPLE = (
    ("娗", 14586, 0, 0, None),
    ("犍", 25800, 0, 0, None),
    ("筳", 29817, 3, 8, None),
    ("綖", 30973, 2, 45, None),
    ("脠", 32702, 0, 0, None),
    ("莚", 34072, 1, 0, 1),
    ("蜑", 36029, 0, 0, 1),
    ("鋌", 41637, 2, 8, 2),
    ("頲", 43929, 2, 0, 1),
    ("𢌞", 59961, 3, 8, None),
    ("𦧝", 60859, 0, 0, None),
)
PLAIN = "廴の交差の左上には短い払いを付けない"


def draw(original):
    s = Drawing(original)
    for ch, cid, ring, j, v in SIMPLE:
        paths = s.glyph(ch, cid)
        paths[ring] = cut(paths[ring], j)
        yield finish(s, ch, PLAIN, paths, variation=v)
    branch = s.glyph("筳", 29817)[3]
    # Insert the six segments of the short branch into the lower half of 㯬.
    paths = s.glyph("㯬", 4633)
    arm = remap(
        branch[9:15],
        lambda x, y: (131 + round(0.85 * (x - 171)), 210 + round(0.81 * (y - 202))),
    )
    paths[0] = paths[0][:1] + arm + paths[0][1:]
    yield finish(s, "㯬", "廴の交差の左上に短い払いを付ける", paths, variation=1)
    v = s.glyph("莚", 34072)
    yield finish(
        s,
        "莚",
        "草冠を二つの十に分ける。" + PLAIN,
        *leaf(s, 640),
        cut(v[1]),
        v[2],
        variation=3,
    )
    v = s.glyph("莛", 34075)
    yield finish(
        s,
        "莛",
        "草冠は中央を分ける。壬の下の横画が長い。" + PLAIN,
        *leaf(s, 648),
        v[1],
        cut(v[2]),
        variation=3,
    )
    v = s.glyph("莛", 34075)
    yield finish(
        s,
        "莛",
        "草冠の横画をつなぐ。壬は中の横画が長い。" + PLAIN,
        v[0],
        s.part("筳", 29817, 405, 107, 949, 620, keep=(2,)),
        cut(v[2]),
        variation=2,
    )
    top = s.glyph("蜑", 36029)
    yield finish(
        s,
        "𦿸",
        "草冠をつなぐ。延の中の縦画を下端で右に曲げる。" + PLAIN,
        ink(s.part("𦿸", 60974, 53, 689, 951, 840, keep=(0,)), 1, 4),
        ink(fit([cut(top[0]), top[1]], 44, 214, 954, 663), 3, 4),
        ink(s.part("𦿸", 60974, 87, -78, 955, 223, keep=(2, 3, 4)), 4, 4),
        variation=1,
    )
    v = s.glyph("徤", 17462)
    v[1] = cut(v[1])
    yield finish(
        s,
        "𩻥",
        "魚偏に徤。" + PLAIN,
        ink(s.part("鰼", 45853, 27, -70, 366, 823, keep=tuple(range(10))), 5, 1),
        ink(fit(v, 363, -78, 966, 834), 4, 1),
    )

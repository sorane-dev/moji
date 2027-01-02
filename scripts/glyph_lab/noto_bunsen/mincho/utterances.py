"""Compact speech radicals with an independent second horizontal."""

from .alternates import END, line, remap, start
from .fragments import fit
from .registered_forms import finish
from .singles import Drawing, ink


def draw(original):
    s = Drawing(original)

    def talk(r=382):
        return s.part("謙", 38125, 35, -77, r, 823, keep=(1, 2, 3, 4, 11, 12))

    for ch, r, other, cid, lo, hi, note in (
        ("䛪", 387, "穹", 29275, 410, 976, "穹の穴冠は縦画と儿"),
        ("䛷", 376, "宛", 15476, 399, 968, "宛の宀の頭は縦画"),
        ("謒", 371, "倉", 10266, 393, 970, "倉は人の下に横画"),
        ("譋", 362, "閒", 42719, 385, 963, "門の中は月"),
        ("譤", 348, "敫", 19972, 370, 970, "白の下の方を縦画から始める"),
        ("𧩹", 355, "施", 20110, 374, 971, "施の方は縦画から"),
        ("𧭈", 360, "寧", 15631, 382, 972, "寧の宀の頭は縦画"),
    ):
        parts = s.part(other, cid, lo, -76, hi, 837)
        if ch == "䛷":
            parts[1] = ink([parts[1]], 7, 1)[0]
            parts[0] = ink([parts[0]], 4, 1)[0]
        if ch == "謒":
            parts[1] = ink([parts[1]], 9, 3)[0]
            parts[2] = ink([parts[2]], 5, 2)[0]
        if ch in "譤𧩹":
            parts[0] = ink([parts[0]], 5, 1)[0]
        if ch == "譤":
            parts[4] = ink([parts[4]], 8, 2)[0]
        yield finish(s, ch, "言偏は横画から。" + note, talk(r), parts)
    yield finish(
        s,
        "𧨾",
        "言偏は横画から。冖と儿の下に木",
        talk(392),
        s.part("深", 23586, 413, -77, 970, 827, keep=(3, 4)),
    )
    z = s.glyph("䜛", 7729)
    yield finish(
        s,
        "䜛",
        "言偏は横画から。右は免を縦に二つ重ねる",
        talk(320),
        [
            remap(z[0], lambda x, y: (x, y - 23)),
            remap(z[1], lambda x, y: (x, y + 11 if y < 515 else y - 8)),
        ],
        z[5:7],
        z[7][:4] + [line(355, 611)] + z[7][11:],
        z[10:],
    )
    z = s.glyph("䜀", 7699)
    yield finish(
        s,
        "䜀",
        "言偏は横画から。右に刃を二つ並べ、その下は止",
        talk(307),
        remap(z[3], lambda x, y: (x + 4, y)),
        z[4],
        [start(367, 367)] + z[7][7:24] + [END],
        remap(z[8], lambda x, y: (x, y - 14 if y > 345 else y)),
        remap(z[9], lambda x, y: (x + 17, y + 3)),
    )
    z = s.glyph("隋", 43088)
    p = z[-1]
    outer = p[:4] + [line(146, 187)] + p[12:22] + [END]
    inner = [start(146, 202)] + p[4:10] + [END]
    yield finish(
        s,
        "䜏",
        "言偏は横画から。隋のこざと偏の中を閉じる",
        talk(352),
        fit(z[:-1] + [outer, inner], 376, -78, 975, 841),
    )
    for ch, cid, k, first, last, t, b, r in (
        ("詴", 37747, 3, 7, 39, 436, 632, 403),
        ("諥", 37993, 3, 7, 58, 408, 613, 375),
        ("謴", 38191, 5, 7, 29, 407, 631, 376),
    ):
        z = s.glyph(ch, cid)
        others = [
            p
            for j, p in enumerate(z)
            if j not in {0, 1, 2, 3, k, len(z) - 1, len(z) - 2}
        ]
        right = [start(t, b)] + z[k][first:last] + [line(t - 8, b + 30), END]
        if ch == "謴":
            others = z[:2] + z[6:14]
            right = remap(right, lambda x, y: (x, y + 10 if y <= 530 else y))
        yield finish(
            s,
            ch,
            "言偏は横画から。旁は" + {"詴": "有", "諥": "重", "謴": "貫"}[ch],
            talk(r),
            right,
            others,
        )
    pair = s.part("幾", 16897, keep=(1, 2))
    rows = [
        ink(fit(pair, x, y, x + 249, y + 344), 8, 2)
        for x in (470, 711)
        for y in (16, 481)
    ]
    yield finish(
        s,
        "䜝",
        "言偏は横画から。幺の頭に点を置く形を四つ並べ、左端は縦画で通す",
        talk(357),
        s.upright(386, -76, 835, 56),
        s.cross(405, 962, 393, 0.56),
        s.cross(415, 970, -38, 0.56),
        *rows,
    )
    z = s.glyph("讛", 38431)
    p = z[4]
    side = (
        p[:12]
        + p[38:40]
        + [line(355, 622)]
        + p[48:51]
        + [line(352, 538), line(360, 508)]
        + p[53:]
    )
    yield finish(
        s,
        "讛",
        "言偏は横画から。草冠は二つの十。下は埶と云",
        talk(326),
        s.part("𨭬", 61293, 347, 702, 957, 844, keep=(3, 4)),
        remap(side, lambda x, y: (x - 15 if 585 < x and 282 <= y <= 315 else x, y)),
        remap(z[3], lambda x, y: (x + 26 if x < 445 else x, y - 6)),
        remap(z[7], lambda x, y: (x + 9 if x < 788 else x, y)),
        z[8],
    )

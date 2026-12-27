"""Missing proportional Latin and fullwidth Cyrillic letters drawn with IPAex components.

All dimensions are in the IPAex 2048-unit em. Instructions apply only to unencoded
IPAex codepoints present in the original MJ face, never to another typeface.
"""

from __future__ import annotations

from fontTools.pens.transformPen import TransformPen


class Drawing:
    def __init__(self, font):
        import pathops

        self.ops = pathops
        self.font = font
        self.path = None

    def add(self, path):
        if self.path is None:
            self.path = path
        else:
            self.path = self.ops.op(
                self.path, path, self.ops.PathOp.UNION, clockwise=True
            )

    def bar(self, x, y, right, top):
        p = self.ops.Path()
        p.moveTo(x, y)
        p.lineTo(x, top)
        p.lineTo(right, top)
        p.lineTo(right, y)
        p.close()
        self.add(p)

    def part(self, letter, x, y, width=None, height=None):
        name = self.font.getBestCmap()[ord(letter)]
        glyph = self.font["glyf"][name]
        sx = 1 if width is None else width / (glyph.xMax - glyph.xMin)
        sy = 1 if height is None else height / (glyph.yMax - glyph.yMin)
        dx = x - sx * glyph.xMin
        dy = y - sy * glyph.yMin
        path = self.ops.Path()
        glyph.draw(TransformPen(path.getPen(), (sx, 0, 0, sy, dx, dy)), None)
        self.add(path)

    def finish(self):
        from fontTools.ttLib.removeOverlaps import ttfGlyphFromSkPath

        return ttfGlyphFromSkPath(self.ops.simplify(self.path, clockwise=True))


def supplements(font):
    # Latin dot, bar, ligature and double-accent variants.
    for c in "ıĩ":
        d = Drawing(font)
        d.bar(220, 20, 396, 1040)
        if c == "ĩ":
            d.part("˜", 8, 1233, 600, 217)
        yield c, d
    d = Drawing(font)
    d.part("T", 58, 744, 714, 739)
    d.part("M", 845, 744, 820, 739)
    yield "™", d
    for c, letter, x, y, l, b, r, t in (
        ("Đ", "D", 220, 20, 60, 710, 860, 856),
        ("Ħ", "H", 250, 20, 68, 1080, 1604, 1224),
        ("Ŧ", "T", 16, 20, 160, 648, 1110, 788),
        ("ŧ", "t", 34, -2, 25, 550, 610, 690),
    ):
        d = Drawing(font)
        d.part(letter, x, y)
        d.bar(l, b, r, t)
        yield c, d
    for c, left, right in (("Ĳ", "I", "J"), ("ĳ", "i", "j")):
        d = Drawing(font)
        d.part(left, 256 if c == "Ĳ" else 182, 20)
        d.part(right, 818 if c == "Ĳ" else 576, -10 if c == "Ĳ" else -401)
        yield c, d
    for c, base, x, dx in (("Ŀ", "L", 176, 765), ("ŀ", "l", 124, 494)):
        d = Drawing(font)
        d.part(base, x, 20)
        d.part("˙", dx, 704)
        yield c, d
    d = Drawing(font)
    d.part("N", 248, 20)
    d.part("J", 789, -389, 622, 1312)
    yield "Ŋ", d
    d = Drawing(font)
    d.part("k", 149, 20)
    clip = Drawing(font)
    clip.bar(0, 0, 1200, 1040)
    d.path = d.ops.op(d.path, clip.path, d.ops.PathOp.INTERSECTION, clockwise=True)
    yield "ĸ", d
    d = Drawing(font)
    d.part("’", 110, 1064, 240, 457)
    d.part("n", 469, 20)
    yield "ŉ", d
    for c, accent in zip("ǗǛǙǕ", "´`ˇ¯", strict=True):
        d = Drawing(font)
        d.part("U", 224, -20, 1174, 1380)
        d.part("¨", 536, 1422, 550, 167)
        d.part(accent, 601, 1650, 420, 114 if c == "Ǖ" else 198)
        yield c, d
    # Greek tonos and the two three-mark forms.
    d = Drawing(font)
    d.part("´", 545, 1227, 281, 473)
    yield "΄", d
    for c, base in (("΅", None), ("ΐ", "ι"), ("ΰ", "υ")):
        d = Drawing(font)
        if base:
            letter = font["glyf"][font.getBestCmap()[ord(base)]]
            d.part(base, letter.xMin, letter.yMin)
        mid = 621 if not base else 1050
        d.part("´", mid - 104, 1227, 250, 473)
        for x in (mid - 360, mid + 213):
            d.part("˙", x, 1233, 158, 162)
        yield c, d
    for c, mate in (("Є", "С"), ("є", "с")):
        d = Drawing(font)
        g = font["glyf"][font.getBestCmap()[ord(mate)]]
        d.part(mate, g.xMin, g.yMin)
        mid = (g.yMin + g.yMax) / 2
        d.bar(g.xMin + 80, mid - 73, 1206 if c.isupper() else 1140, mid + 73)
        yield c, d
    for c, mate, x, y, w, h in (
        ("Ѕ", "S", 505, 63, 1038, 1516),
        ("ѕ", "s", 605, 63, 838, 1053),
        ("Ј", "J", 566, 63, 812, 1475),
        ("ј", "j", 699, -198, 462, 1736),
    ):
        d = Drawing(font)
        d.part(mate, x, y, w, h)
        yield c, d
    for c in "ІіЇї":
        d = Drawing(font)
        d.bar(934, 104, 1114, 1538 if c.isupper() else 1077)
        if c == "і":
            d.part("˙", 920, 1296)
        if c in "Її":
            d.part("¨", 732, 1625 if c.isupper() else 1233)
        yield c, d
    for c in "ЉЊљњ":
        d = Drawing(font)
        left = "Л" if c in "Љљ" else "Н"
        if c.islower():
            d.part(left.lower(), 189, 63 if left == "Л" else 104, 974)
            d.part("ь", 1002, 104, 858)
        else:
            d.part(left, 76, 63 if left == "Л" else 104, 1139)
            d.part("Ь", 1059, 104, 916)
        yield c, d
    for c in "Џџ":
        d = Drawing(font)
        x, y, w = (470, 1538, 180) if c == "Џ" else (592, 1077, 172)
        d.bar(x, 104, x + w, y)
        d.bar(2048 - x - w, 104, 2048 - x, y)
        d.bar(x, 104, 2048 - x, 104 + 160)
        d.bar(936, -104, 1112, 150)
        yield c, d
    for c in "ЂЋђћ":
        d = Drawing(font)
        x = 666 if c.isupper() else 600
        d.part("h", x, 104, height=1434 if c.isupper() else 1514)
        d.bar(
            x - (405 if c.isupper() else 164),
            1334 if c.isupper() else 1174,
            x + (632 if c.isupper() else 519),
            1538 if c.isupper() else 1318,
        )
        if c in "Ђђ":
            d.part("J", x + 263, -226, 622, 821)
        yield c, d

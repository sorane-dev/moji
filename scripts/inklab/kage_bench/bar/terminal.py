"""Collect closed and open horizontal approaches in Noto Serif CJK JP.

Learn about the white interval to the right and above an open serif.
No KAGE data or glyph templates are used in this stage. Store aggregate
controls for the handwritten design decisions and keep the observations
local. Do not distribute the source outlines.
"""

import argparse
from collections import Counter

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from sources import fonts, hash_of

from . import FACES, HOME, pack, require


class Native(BasePen):
    def __init__(self, gs):
        super().__init__(gs)
        self.rings = []
        self.ring = []
        self.first = self.current = None

    def _moveTo(self, p):
        self.first = self.current = p
        self.ring = []

    def _lineTo(self, p):
        if p != self.current:
            self.ring.append((self.current, p))
        self.current = p

    def _curveToOne(self, p, q, r):
        self.ring.append((self.current, p, q, r))
        self.current = r

    def _closePath(self):
        self._lineTo(self.first)
        if self.ring:
            self.rings.append(self.ring)
        self.ring = []

    def _endPath(self):
        self._closePath()


def stops(ring):
    # Read the native edges without a cut location. Walk from the
    # underside through a rounded nose, then back past the high point
    # to the top boundary. The four-edge shape is a selection rule
    # specific to this family. A joined middle bar has no such corner.
    chain = ring + ring[:4]
    for i, seg in enumerate(ring):
        if len(seg) != 2 or seg[0][1] != seg[1][1] or seg[1][0] <= seg[0][0] + 6:
            continue
        if len(ring) < 5:
            continue
        a, b, c, d = chain[i + 1 : i + 5]
        if (len(a), len(b), len(c), len(d)) != (4, 4, 2, 2):
            continue
        heel = seg[1]
        tip = a[-1]
        top = b[-1]
        inside = c[-1]
        if not (
            top[0] > inside[0]
            and heel[0] < tip[0]
            and d[1][0] < inside[0]
            and d[1][1] == inside[1]
            and tip[0] > top[0]
            and heel[1] < tip[1] < top[1]
            and inside[1] < top[1]
        ):
            continue
        if not (
            7 <= inside[1] - heel[1] <= 73
            and 8 <= tip[0] - inside[0] <= 286
            and 4 <= top[1] - inside[1] <= 159
        ):
            continue
        yield seg[0], heel, a, b, inside, d[1]


def annotate(rings):
    walls = []
    rules = []
    for i, ring in enumerate(rings):
        for seg in ring:
            if len(seg) != 2:
                continue
            (x, y), (z, w) = seg
            if x == z and y > w + 15:
                walls.append((x, w, y, i))
            if y == w and abs(z - x) > 6:
                rules.append((y, min(x, z), max(x, z), z > x))
    for i, ring in enumerate(rings):
        for left, heel, front, blade, inner, origin in stops(ring):
            x, y = front[-1]
            high = blade[-1]
            touching = [
                wall
                for wall in walls
                if wall[1] <= y - 2 and wall[2] >= y + 2 and wall[0] >= x
            ]
            right = min(touching) if touching else None
            by = heel[1]
            ty = inner[1]
            px = high[0]
            # Only simple horizontal approaches to the same region.
            roof = min(
                (a for a, b, c, f in rules if f and b <= px <= c and a > ty + 1),
                default=None,
            )
            floor = max(
                (a for a, b, c, f in rules if not f and b <= px <= c and a < by - 1),
                default=None,
            )
            row = {
                "pos": [x, 880 - y],
                "bottom": 880 - by,
                "start": [left[0], origin[0]],
                "ink": ty - by,
                "height": high[1] - by,
                "breadth": x - inner[0],
                "apex": x - px,
                "nose": [x - heel[0], y - by],
                "roof": None if roof is None else roof - ty,
                "floor": None if floor is None else by - floor,
                "wall": None
                if not right
                else [right[0] - x, y - right[1], right[2] - y, int(i == right[3])],
                "front": [[x - p[0], p[1] - by] for p in front[1:3]],
                "blade": [[x - p[0], p[1] - by] for p in blade[1:3]],
            }
            yield row


def ideograph(code):
    return (
        0x3400 <= code < 0x4DC0
        or 0x4E00 <= code <= 0x9FFF
        or 0x20000 <= code <= 0x3347F
    )


def inspect(face):
    source = fonts()["NotoSerifCJK-" + face]
    HOME.mkdir(exist_ok=True, parents=True)
    target = HOME / (face + ".jsonl")
    by_name = {}
    n = Counter()
    with TTFont(source, fontNumber=0) as font, target.open("w") as out:
        w = font["OS/2"].usWeightClass
        require(
            w == 300 + FACES.index(face) * 100
            and font["head"].unitsPerEm == 1000
            and font["OS/2"].sTypoAscender == 880
            and "CJKjp" in font["name"].getDebugName(6),
            "wrong collection or weight",
        )
        gs = font.getGlyphSet()
        for cp, name in sorted(font.getBestCmap().items()):
            if not ideograph(cp):
                continue
            by_name.setdefault(name, []).append(cp)
        for i, (name, keys) in enumerate(by_name.items()):
            pen = Native(gs)
            gs[name].draw(pen)
            rows = list(annotate(pen.rings))
            n["glyphs"] += 1
            n["roles"] += len(rows)
            for row in rows:
                wall = row["wall"]
                if wall:
                    n["wall"] += 1
                    if wall[0] <= 110:
                        n["near"] += 1
                        n["within"] += wall[3]
                        n["box"] += int(
                            wall[3]
                            and row["roof"] is not None
                            and row["floor"] is not None
                        )
            if rows:
                out.write(pack([keys, rows]) + "\n")
            if i % 5000 == 0:
                print(face, i, n, flush=True)
    (HOME / (face + ".json")).write_text(
        pack(
            {
                "source": source.name,
                "sha256": hash_of(source),
                "count": n,
                "observations": hash_of(target),
            }
        )
        + "\n"
    )
    print(face, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("face", choices=FACES)
    inspect(p.parse_args().face)

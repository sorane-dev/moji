"""Check a parent-specific proof profile across all 20 uses, not just 3 flags."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import freetype as ft
import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

from .clearance import UNIT, tree, changes, describe
from .component import IPAMJ, HOME
from .hires import placed, inspect
from .part_report import compare, load_tsv
from .readback import pair
from .signals import single, lines

PARENT = "u53dc-02@5"


class Quadratics(BasePen):
    def __init__(self, face):
        super().__init__(face.getGlyphSet())
        self.scale = UNIT * 200 / face["head"].unitsPerEm
        self.ascent = face["OS/2"].sTypoAscender
        self.rings = []

    def _moveTo(self, p):
        self.rings.append([])
        self._lineTo(p)

    def _lineTo(self, p):
        self.rings[-1].append((round(self.scale * p[0]), round(self.scale * (self.ascent - p[1]))))

    def _qCurveToOne(self, b, c):
        a = np.asarray(self._getCurrentPoint())
        b, c = map(np.asarray, (b, c))
        # Max chord error at most |a-2b+c|/4n², in KAGE units.
        n = max(
            1,
            int(np.ceil(np.sqrt(np.linalg.norm(a - 2 * b + c) * self.scale / UNIT / (4 * 0.001)))),
        )
        for j in range(1, n + 1):
            t = j / n
            self._lineTo((1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * c)


def extract(font, pen, gid):
    name = font.getGlyphName(gid)
    pen.rings.clear()
    pen.glyphSet[name].draw(pen)
    return describe(tree(pen.rings))


def draw_truth(dir):
    with ZipFile(IPAMJ) as z:
        f = Path(dir) / "reference.ttf"
        f.write_bytes(z.read("ipamjm.ttf"))
    return f


def measure(tmp):
    stock = pair("gothic", "MJ", "ttf")
    limited = HOME / "limited/gothic"
    selected = limited / stock.name
    paths = [draw_truth(tmp), stock, selected]
    routes = single(selected.with_suffix(".parts.json"))["parents"]
    allrows = single((HOME / "before/gothic" / stock.name).with_suffix(".parts.json"))["parents"]
    names = {k for k, p in allrows.items() if any(m["via"][-1] == PARENT for m in p["matches"])}
    assert len(names) == 20 and set(routes) == names
    for key, row in routes.items():
        for event, old in zip(row["matches"], allrows[key]["matches"], strict=True):
            assert event == dict(old, rule=0) and event["via"][-1] == PARENT
    rows = [r for r in lines(HOME / "before/gothic/MJ.jsonl") if r["post"] in routes]
    assert len(rows) == len(names)
    labels = {q["post"]: [q["ref"], q["gid"], q["gid"]] for q in rows}
    output = dict(
        freetype=ft.version(),
        scope=PARENT,
        targets=sorted(names),
        checks={key: {} for key in names},
    )
    output["ttf"] = compare(selected, stock, rows)
    other = pair("gothic", "GJ", "ttf")
    assert other.read_bytes() == (limited / other.name).read_bytes()
    # In the limited profile the selected glyphs must agree with the
    # broad ablation; every *other* compiled glyph agrees with the stock.
    with TTFont(selected) as s, TTFont(HOME / "before/gothic" / stock.name) as a:
        ids = [q["gid"] for q in rows]
        for gid in ids:
            name = s.getGlyphName(gid)
            assert s["glyf"][name] == a["glyf"][name]
    pairs = load_tsv(limited / "pairs.tsv")
    control = load_tsv(HOME.parent / "gj/ttf-sans.tsv")
    assert len(pairs) == len(control) == 8261
    output["ivs"] = dict(
        n=len(pairs),
        changed=sum(a != b for a, b in zip(pairs, control)),
        shared=sum(bool(set(ids) & {int(q["left"]), int(q["right"])}) for q in pairs),
        flips=sum(a["collapsed"] != b["collapsed"] for a, b in zip(pairs, control)),
    )
    assert not any(q["current"]["declared"] != q["reverted"]["declared"] for q in rows)
    for row in rows:
        key = row["post"]
        output["checks"][key]["native128"] = [
            q["topology"] for q in (row["current"], row["reverted"])
        ]
    fonts = [TTFont(p, lazy=True) for p in paths]
    pens = [Quadratics(f) for f in fonts]
    for key, gids in labels.items():
        vector = changes(*(extract(f, p, i) for f, p, i in zip(fonts, pens, gids, strict=True)))
        output["checks"][key]["vector"] = vector
    for f in fonts:
        f.close()
    for side, phase in [(128, 0.0), (256, 0.0), (512, 0.0), (512, 0.5), (768, 0.25)]:
        faces = [placed(p, side, phase) for p in paths]
        for key, gids in labels.items():
            test = inspect(*(face.draw_gid(gid) for face, gid in zip(faces, gids, strict=True)))
            output["checks"][key][str(side) + "-" + str(phase)] = test
    return output


if __name__ == "__main__":
    cv2.setNumThreads(1)
    with TemporaryDirectory() as tmp:
        data = measure(tmp)
    (HOME / "context.json").write_text(json.dumps(data, sort_keys=True) + "\n")
    for key, items in sorted(data["checks"].items()):
        print(
            key,
            [
                (k, len(r["fixed"]), len(r["added"]))
                for k, r in items.items()
                if k != "native128" and (r["fixed"] or r["added"])
            ],
        )
    print(data["ivs"])

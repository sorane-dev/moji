"""Export calibrated static outlines and their two-axis CFF2 interpolation."""

from dataclasses import dataclass, field
from io import BytesIO
import json

from fontTools import varLib
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.ttLib import TTFont
import numpy as np

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from fontTools.pens.t2CharStringPen import T2CharStringPen
from cubic import build_otf, svg, draw
from cut_geometry import prepare, paths_from
from cut_space import angular
from print_data import KANA
from elastic_curves import render
from cut_motion import outline_info

BASE = 400
CLOSED = "meetref"
OPEN = "airref"
EXTRA = "CNTR"


def kana(c):
    return c in KANA or c in "ーゝゞヽヾ"


@dataclass
class Design:
    paths: list
    motion: dict
    item: dict
    override: dict = field(default_factory=dict)

    @classmethod
    def infer(cls, model, paths, rule, methods):
        item = prepare(paths)
        return cls(paths, model.apply(item, rule, methods), item)

    def master(self, method):
        value = self.item["x"].astype(float)
        if method != "initial":
            value += self.motion[method]
        return np.rint(value / 0.128).astype(np.int32) + self.override.get(method, 0)

    def shapes(self, method):
        return paths_from(self.item, self.paths, self.master(method) * 0.128)

    def proof(self, method):
        s = svg(self.shapes(method))
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000">'
            f'<path d="{s}"/></svg>\n'
        )

    def pixels(self, xy, n=128):
        return render(xy * 0.128, *outline_info(self.item), n)

    def analyze(self, method):
        x = self.master("initial")
        y = self.master(method)
        j = self.item["adj"][:, 1]
        a = x[j] - x
        b = y[j] - y
        total, bad = angular(x * 0.128, self.item["adj"], self.item["on"], y * 0.128)

        def mass(v):
            return float(self.pixels(v).mean() / 255.0)

        return dict(
            turned=int(((a * b) < 0).any(1).sum()),
            vanished=int(((b == 0).all(1) & (a != 0).any(1)).sum()),
            joins=total,
            broken=bad,
            points=len(y),
            area=mass(y),
        )

    def shape_info(self, methods):
        return dict(
            program=[
                dict(ops=ops, indices=ids.tolist())
                for (ops, _), ids in zip(self.paths, self.item["take"], strict=True)
            ],
            positions={k: self.master(k).tolist() for k in ("initial", *methods)},
        )


def metadata(font, names):
    for k, v in names.items():
        if v:
            font["name"].setName(str(v), int(k), 3, 1, 0x409)
    return font


def freeze(font):
    binary = BytesIO()
    font.recalcTimestamp = False
    font.save(binary)
    return binary.getvalue()


def build_static(glyphs, method, family, notice, names, weight=BASE):
    outlines = {ord(c): entry.shapes(method) for c, entry in glyphs.items()}
    data = build_otf(outlines, family, notice, preserve=True)
    font = TTFont(BytesIO(data), recalcTimestamp=False)
    metadata(font, names)
    font["OS/2"].usWeightClass = weight
    return font


def programs(font, glyphs, method, weight, both):
    # The standard CFF2 merge specialises consecutive lines. That can
    # swallow an editable point or even a small reversal. Write each
    # original segment explicitly. At the base weight the second axis
    # has exactly zero effect, so only two regions are needed.
    positive = (0.0, 1.0, 1.0)
    negative = (-1.0, -1.0, 0.0)
    w = positive if weight > BASE else negative
    regions = [{"wght": w}]
    other = CLOSED if method == OPEN else OPEN
    if both:
        regions.append({"wght": w, EXTRA: negative if method == OPEN else positive})
    result = {k: T2CharString(program=[]) for k in font.getGlyphOrder()}
    cmap = font.getBestCmap()
    for c, row in glyphs.items():

        def code(key):
            pen = T2CharStringPen(None, None, CFF2=True)
            draw(row.shapes(key), pen, True, True)
            return pen.getCharString(optimize=False).program

        a, b = code("initial"), code(method)
        y = code(other) if both else b
        ops = []
        for u, v, z in zip(a, b, y, strict=True):
            if u == v == z:
                ops.append(u)
            else:
                if any(isinstance(q, str) for q in (u, v, z)):
                    raise ValueError("command mismatch")
                ops.extend([u, v - u])
                if both:
                    ops.append(z - v)
                ops.extend([1, "blend"])
        result[cmap[ord(c)]] = T2CharString(program=ops)
    if "CFF " in font:
        del font["CFF "]
    font["post"].formatType = 2.0
    font["post"].mapping = {}
    font["post"].extraNames = []
    FontBuilder(font=font).setupCFF2(result, regions=regions)


def variable(glyphs, method, family, notice, names, weight, both=True):
    if not 1 <= weight <= 1000 or weight == BASE:
        raise ValueError("ウエイトは400を除く1〜1000で指定してください")
    doc = DesignSpaceDocument()
    doc.addAxisDescriptor(
        tag="wght",
        name="Weight",
        minimum=min(BASE, weight),
        default=BASE,
        maximum=max(BASE, weight),
    )
    default = 100 if method == OPEN else 0
    if both:
        if method not in (OPEN, CLOSED):
            raise ValueError("two-axis output requires airref or meetref")
        doc.addAxisDescriptor(
            tag=EXTRA, name="Open spaces", minimum=0, default=default, maximum=100
        )
    instances = {}
    for alt in [False, True] if both else [False]:
        setting = 100 - default if alt else default
        for amount in (BASE, weight):
            style = (
                "initial"
                if amount == BASE
                else ((CLOSED if setting == 0 else OPEN) if both else method)
            )
            pos = {"Weight": float(amount)}
            if both:
                pos["Open spaces"] = float(setting)
            font = build_static(glyphs, style, family, notice, names)
            doc.addSourceDescriptor(name=f"master-{amount}-{setting}", font=font, location=pos)
            if not alt:
                instances[
                    "Regular"
                    if amount == BASE
                    else ("Light" if weight < BASE else ("SemiBold" if weight == 600 else "Bold"))
                ] = pos
    for label, pos in instances.items():
        doc.addInstanceDescriptor(name=label, styleName=label, familyName=family, location=pos)
    font, _, _ = varLib.build(doc, exclude=["MVAR", "CFF2"], optimize=False)
    programs(font, glyphs, method, weight, both)
    if "CFF2" not in font or "fvar" not in font:
        raise ValueError("missing variable data")
    return freeze(font)


def interpolate(row, ratio, clearance):
    a = row.master("initial")
    z = row.master(CLOSED) * (1.0 - clearance) + row.master(OPEN) * clearance
    return a * (1.0 - ratio) + z * ratio


def write_bundle(
    folder,
    drawings,
    style,
    method,
    weight,
    notice,
    names,
    record,
    *,
    static_only=False,
    debug=False,
):
    two = method in (CLOSED, OPEN)
    originals = "initial"
    family = f"Ink Lab Weight {style}"
    pack = {}
    for name, k, v in [("base", originals, BASE), ("result", method, weight)]:
        font = build_static(drawings, k, family + " " + name.title(), notice, names, v)
        pack[name + ".otf"] = freeze(font)
    if not static_only:
        pack["variable.otf"] = variable(drawings, method, family, notice, names, weight, two)
    summary = {}
    for letter, row in drawings.items():
        key = f"U+{ord(letter):04X}"
        entry = summary[letter] = dict(unicode=key, stats={})
        for kind in ("initial", *row.motion):
            entry["stats"][kind] = row.analyze(kind)
        if debug:
            entry.update(row.shape_info(row.motion))
        pack["svg/" + key + ".svg"] = row.proof(method).encode()
    record.update(
        selected=method,
        axes=[] if static_only else ["wght"] + ([EXTRA] if two else []),
        weight=weight,
        letters=summary,
    )
    pack["report.json"] = (
        json.dumps(record, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    ).encode()
    for name, content in pack.items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

"""Typeset independent, editable cubic parts in the requested cut.

Read only the selected two impressions (the same ones that conditioned the
net). FreeType gives the proof of each real or candidate outline. Explicitly
report when a traced boundary replaces an unusable original outline.
"""

from collections import OrderedDict
import numpy as np

from cast_data import coverage
from cast_model import pixels
from cubic import separate, map_box, turn_box, displace, samples
from elastic_axes import contact, coupled, imprint
from elastic_curves import Contours
from fragment_print import elevate
from part_clearance import clear
from polish import refine
from print_data import Face

MASKS = ["field", "hint", "free", "affine"]
DETAIL = MASKS + ["move", "dest", "pieces", "trust"]
KINDS = ["placed", "transfer", "pressure", "light", "open", "traced"]
CLEARANCE = {"light": 0.62, "open": 1.35}


def rotate(move, turn):
    if turn:
        return move.transpose(1, 0, 2)[:, :, ::-1].copy()
    return move


class Donors:
    def __init__(self, book, file=None, ink=None, allowed=None, index=0):
        self.face = Face(file, index=index) if file else None
        self.ttf = Contours(file, index=index) if file else None
        self.book = book
        self.images = ink
        self.permitted = allowed
        self.cache = OrderedDict()

    def close(self):
        if self.ttf:
            self.ttf.close()

    def one(self, i, j, field, rect):
        pair = (int(i), j)
        c = self.book.letters[i]
        if self.permitted is not None and c not in self.permitted:
            raise ValueError("no extra references allowed")
        if pair in self.cache:
            return self.cache[pair]
        turn = self.book.turns[i]
        box = turn_box(rect, turn)
        tile = np.rint(coverage(field) * 255.0).astype("uint8")
        mask = tile.T if turn else tile
        recovered = False
        difference = None
        paths = None
        if self.ttf:
            whole = self.images[c] if self.images is not None else self.face.draw(c)
            if whole is None:
                raise ValueError("手本がありません　" + c)
            # The field is coded in steps of 0.05 design pixels.
            # Its support reconstructs the exact native impression except
            # for the first and last few coverage levels at the edge.
            if np.max(tile.astype("int32") - (whole.T if turn else whole)) > 8:
                raise ValueError("手本と部品のインクが一致しません　" + c)
            other = whole * (mask == 0)
            pieces = [mask, other] if j == 0 else [other, mask]
            loops = self.ttf.get(c)
            paths, error = separate(loops, pieces, False)[j]
            if paths and error < 0.13:
                pts = np.concatenate(samples(paths))
                extent = np.r_[pts.min(0), pts.max(0)]
                delta = abs(imprint(paths).astype("float32") - mask)
                difference = float(delta.sum() / max(1.0, float(mask.sum())))
                recovered = bool(difference < 0.085 and max(abs(extent - box)) < 3.2)
        if not recovered:
            paths = elevate(mask)
        if not paths:
            raise ValueError("手本を輪郭にできません　" + c)
        rec = dict(
            char=c,
            formula=self.book.rows[i][1],
            role=j,
            traced=not recovered,
            difference=difference,
            box=box.tolist(),
        )
        value = paths, box, rec
        self.cache[pair] = value
        if len(self.cache) > 384:
            self.cache.popitem(last=False)
        return value


def proof(source, data, k, response, kinds=KINDS):
    turn = bool(data["vertical"][k])
    table = {}
    records = []
    first = []
    flow = []
    shifts = {}
    need = bool(set(kinds) - {"placed", "traced"})
    for j, ref in enumerate(data["letters"][k]):
        paths, source_box, desc = source.one(ref, j, data["samples"][k, j], data["box"][k, j])
        dest = turn_box(response["dest"][k, j], turn)
        placed = map_box(paths, dest, source_box)
        records.append(desc | dict(target=dest.tolist(), confidence=float(data["match"][k, j])))
        first.append(placed)
        if need:
            motion = rotate(response["move"][k, :, :, j * 2 : j * 2 + 2], turn)
            flow.append(displace(placed, motion, width=0.98, strength=0.88))
    if "placed" in kinds:
        table["placed"] = first
    if "transfer" in kinds:
        table["transfer"] = flow
    ink = pixels(response["field"][k])
    if turn:
        ink = ink.T.copy()
    if "traced" in kinds:
        table["traced"] = [elevate(ink)]
    if set(kinds) & {"pressure", *CLEARANCE}:
        z = contact(ink)
        versions = []
        for q in flow:
            paths, _ = coupled(q, z, knots=33, rounds=4, intensity=0.8)
            # Protect short corners. Keep the number and type of
            # control points, including the implied TT joins.
            versions.append(refine(paths, z, 3.4))
        if "pressure" in kinds:
            table["pressure"] = versions
        for name, diameter in CLEARANCE.items():
            if name in kinds:
                table[name], shifts[name] = clear(versions, turn, diameter, 0.66)
    for name, layers in table.items():
        if not all(layers):
            raise ValueError("輪郭を作れません　" + name)
    return table, records, shifts


def moved(pair, deltas):
    # Apply an optional human adjustment in em units. Does not touch
    # points outside the two supplied parts.
    if len(pair) != len(deltas):
        raise ValueError("部品ごとに補正量を指定してください")
    result = []
    for part, delta in zip(pair, deltas, strict=True):
        if len(delta) != 2 or not np.isfinite(delta).all() or np.max(np.abs(delta)) > 0.20:
            raise ValueError("部品の移動は縦横とも全角の20%までです")
        add = np.asarray(delta) * 128.0
        result.append([(ops, xy + add) for ops, xy in part])
    return result

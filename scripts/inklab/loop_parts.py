"""Infer which intact CFF loops belong to each of a compound's parts.

The only supervision is the recurrence of a part label. A loop may be
unusable, for example when the font's overlap removal has merged two parts.
Scores of these cases are carried over to the next stage. We never split
a path into two at a position chosen by a geometric rule.
"""

import argparse
from pathlib import Path
import json
from time import monotonic

import cv2
import numpy as np
from scipy.special import softmax

from loop_data import Loops, Corpus
from loop_affinity import load
from sources import ROOT, hash_of
from tree_ridge import MAX, Vocabulary
from pieces_data import STYLES
from cubic import sample_path
from loop_data import reconstruct


def inside_loops(data, a):
    # In the CFFs under study, outer contours wind clockwise in y-up
    # space. A hole must follow its enclosing contour in any transfer.
    owner = np.full(len(a["owner"]), -1, np.int32)
    geo = a["bbox"]
    area = a["area"]
    for i in range(len(data.rows)):
        sl = slice(data.glyph[i], data.glyph[i + 1])
        ids = np.arange(sl.start, sl.stop)
        if len(ids) <= 1:
            continue
        g = geo[sl]
        both = (
            (g[None, :, :2] - 4.0 <= g[:, None, :2]) & (g[None, :, 2:] + 4.0 >= g[:, None, 2:])
        ).all(2)
        mask = both & ((area[sl, None] > 0) & (area[None, sl] < 0))
        if not mask.any():
            continue
        for row in np.flatnonzero(mask.any(1)):
            cand = ids[mask[row]]
            if len(cand) == 1:
                chief = cand[0]
            else:
                u = data.raw(ids[row])[0][0]
                chief = -1
                for j in cand[np.argsort(abs(area[cand]))]:
                    polygon = sample_path(*reconstruct(*data.raw(j))).astype("float32")
                    if cv2.pointPolygonTest(polygon, tuple(u * 0.128), False) >= 0:
                        chief = j
                        break
            owner[ids[row]] = chief
    return owner


def attribute(data, a, iterations=8):
    # Messages between whole glyphs with a part in common, and separate
    # messages about where the role usually appears, independent of symbol.
    weights = a["weight"]
    prior = a["prior_weight"]
    index = a["index"]
    valid = a["links"] > 0
    occ = a["occasions"].astype("float32")
    total = prior.sum(1)
    eps = 0.0001

    def normalize(x):
        return x / np.maximum(eps, x.sum(1, keepdims=True))

    flat = normalize(valid.astype("float32"))
    unweighted = weights.sum(2) / (occ + 0.00001)
    # The broad prior for a novel role comes from competing, better
    # evidenced roles and the slots of other symbols in this layout.
    full = (weights.sum(2) + 1.5 * 0.27) / (occ + 1.5)
    p = normalize(full * valid)
    for j in range(iterations):
        center = np.zeros_like(p)
        likelihood = np.zeros_like(p)
        for k in range(MAX):
            center[:, k] = (p[a["prior_index"], k] * prior).sum(1)
            likelihood[:, k] = (p[index[:, k], k] * weights[:, k]).sum(1)
        spatial = (center + flat * 1.5) / (total[:, None] + 1.5)
        local = (0.72 * likelihood + 0.28 * weights.sum(2) + 1.4 * spatial * 0.45) / (occ + 1.4)
        # Relative likelihood plus weak, empirical spatial preference.
        # Leave room for sharp local evidence in irregular layouts.
        u = (
            softmax(
                1.56 * np.log(local + 0.014) + 0.92 * np.log(spatial + 0.036) - 1e5 * (~valid), 1
            )
            * valid
        )
        p = p * 0.12 + u * 0.88
        if j in (0, 1, iterations - 1):
            print("step", j, "prob", float(p.max(1).mean()), "mass", p.sum(0), flush=True)
    nesting = inside_loops(data, a)
    holes = nesting >= 0
    # A hollow loop supplies evidence about the part it belongs to, via
    # the exterior loop. It cannot be allocated independently of that loop.
    odds = np.log(p + 0.0002)
    vote = np.zeros_like(odds)
    np.add.at(vote, nesting[holes], odds[holes])
    n = np.bincount(nesting[holes], minlength=len(p))
    p = softmax(odds + 0.38 * vote / np.maximum(n[:, None], 1), 1).astype(np.float32) * valid
    p[holes] = p[nesting[holes]]
    assigned = p.argmax(1).astype(np.int8)
    assigned[~valid.any(1)] = -1
    return dict(belong=p, assignment=assigned, outer=nesting, affinity=unweighted, spatial=spatial)


def build(data, d, part, reg):
    # Assemble the fragments for each role. Estimate how internally
    # consistent the geometric and symbolic evidence is, retaining flags
    # for unsupported, small, and potentially merged realizations.
    flag = part["assignment"]
    offsets = data.glyph[:-1]
    n = len(data.rows)
    output = {
        "whole": np.arange(n, dtype=np.int32),
        "links": d["links"][offsets],
        "bounds": np.zeros((n, MAX, 4), np.float32),
        "group": np.full((n, MAX), -1, np.int32),
    }
    area = d["area"]
    for name in [
        "ink",
        "absolute",
        "loops",
        "anchors",
        "points",
        "confidence",
        "consensus",
        "massloss",
        "margin",
    ]:
        output[name] = np.zeros((n, MAX), np.float32)
    family = {}
    weight = np.sqrt(np.abs(area) + 1)
    for role in range(MAX):
        p = part["belong"][:, role]
        q = (flag == role).astype(np.float32)

        def total(x):
            return np.add.reduceat(x, offsets)

        def average(x):
            return total(x * q * weight) / np.maximum(total(q * weight), 0.001)

        output["ink"][:, role] = total(-area * q)
        output["absolute"][:, role] = total(abs(area) * q)
        output["anchors"][:, role] = total(d["anchors"] * q)
        output["points"][:, role] = total(np.diff(data.loop) * q)
        output["loops"][:, role] = total(q)
        output["confidence"][:, role] = average(p)
        output["consensus"][:, role] = average(part["affinity"][:, role])
        output["massloss"][:, role] = total(weight * abs(q - p)) / np.maximum(
            1.0, total(weight * p)
        )
        output["margin"][:, role] = total((p - 0.5) * weight * q)
        good = output["loops"][:, role] > 0
        box = output["bounds"][:, role]
        sign = np.array([1, 1, -1, -1])
        xy = np.where(q[:, None] > 0, d["bbox"] * sign, np.inf)
        box[good] = np.minimum.reduceat(xy, offsets, axis=0)[good] * sign
        for i in np.flatnonzero(good):
            ids = [m for m in data.ids(i) if flag[m] == role]
            sig = (int(output["links"][i, role]), tuple(sorted(d["kind"][ids].tolist())))
            output["group"][i, role] = family.setdefault(sig, len(family))
    counts = np.bincount(output["group"][output["group"] >= 0])
    output["examples"] = np.where(output["group"] >= 0, counts[output["group"]], 0).astype("int32")
    output["occurs"] = reg.count[output["links"]]
    return output


def inspect(d, k, part, reg):
    known = k["links"] > 0
    n = known.sum()
    complete = (~known | (k["loops"] > 0)).all(1)
    ok = np.all((k["examples"] >= 2) | ~known, axis=1)
    for v in ["loops", "confidence", "consensus", "examples"]:
        print(
            v,
            np.round(np.quantile(k[v][known], [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]), 3),
            flush=True,
        )
    print(
        "n",
        n,
        "complete",
        complete.sum(),
        "shared",
        ok.sum(),
        "n families",
        k["group"].max() + 1,
        flush=True,
    )
    for key in [
        ("⿰", 0, "木"),
        ("⿰", 1, "羊"),
        ("⿱", 0, "艹"),
        ("⿰", 0, "氵"),
        ("⿱", 1, "心"),
        ("⿴", 0, "囗"),
        ("⿺", 0, "辶"),
    ]:
        ids = np.array(reg.groups[key])
        slot = key[1]
        loc = ids[k["examples"][ids, slot].argmax()]
        num = k["group"][loc, slot]
        pop = ids[k["group"][ids, slot] == num]
        med = np.median(k["bounds"][pop, slot], 0)
        print(
            key,
            len(ids),
            len(pop),
            int(k["points"][loc, slot]),
            np.round(med).astype(int),
            np.round(np.std(k["bounds"][pop, slot], 0), 1),
            flush=True,
        )


def run(root, style):
    t = monotonic()
    c = Corpus(root)
    data = Loops(root, style, c)
    d = load(data, root)
    result = attribute(data, d)
    reg = Vocabulary(data.rows)
    summary = build(data, d, result, reg)
    inspect(d, summary, result, reg)
    folder = root / "loop-data" / style
    for name, v in [("ownership", result), ("records", summary)]:
        np.savez(folder / (name + ".npz"), **v)
    meta = {
        name: hash_of(folder / (name + ".npz")) for name in ("ownership", "records", "affinity")
    }
    meta["input"] = data.stamp
    (folder / "assembly.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(style, round(monotonic() - t, 2), flush=True)


class Parts:
    def __init__(self, root, style, c=None, include_affinity=False):
        self.data = Loops(root, style, c)
        folder = root / "loop-data" / style
        meta = json.loads((folder / "assembly.json").read_text())
        self.stamp = hash_of(folder / "assembly.json")
        assert meta["input"] == self.data.stamp
        self.row = self.data.rows
        self.records = {}
        for name in ["records", "ownership", "affinity"]:
            f = folder / (name + ".npz")
            assert meta[name] == hash_of(f)
            with np.load(f) as z:
                if name == "affinity" and not include_affinity:
                    self.records.update(
                        {k: z[k] for k in ["bbox", "owner", "area", "kind", "shift"]}
                    )
                else:
                    self.records.update(dict(z))
        self.__dict__.update(self.records)

    def paths(self, i, slot):
        return self.data.paths(self.loops_of(i, slot))

    def loops_of(self, i, slot):
        return [int(k) for k in self.data.ids(i) if self.assignment[k] == slot]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", required=True, choices=STYLES)
    a = p.parse_args()
    run(a.root, a.style)

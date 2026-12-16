"""Propose two existing components for an independent printed GJ.

No identifiers, KAGE text, or scores from the old draft enter the search.
The old text is used only to prevent a proposal being applied to a new draft.
All outputs are review-only. The Rust evaluator re-expands the components.
"""

import argparse
import json
from collections import defaultdict
from itertools import product
from pathlib import Path

import numpy as np
from sources import hash_of

from . import HOME
from .divide import both, evidence
from .lookup import Library
from .partition import infer, restore


def align(source, target, side):
    # Visible ink -> KAGE coordinates. The child drawing may occupy only
    # the top or one side of the 200-unit component artboard.
    x, y, w, h = map(float, source)
    a, b, u, v = np.asarray(target, dtype=float) * 200 / side
    sx, sy = (u / w, v / h)
    pos = np.rint(
        [a - sx * x, b - sy * y, a + sx * (96 - x), b + sy * (96 - y)]
    ).astype(int)
    if (
        min(pos) < -160
        or max(pos) > 360
        or min(pos[2:] - pos[:2]) < 12
        or max(pos[2:] - pos[:2]) > 420
    ):
        return None
    return pos.tolist()


def shortlist(
    lib, labels, by_code, rank, row, box, axis, slot, side, n, forbidden=None
):
    values = {}
    ids, similarity = rank["blend"]
    for i, s in zip(ids[row], similarity[row], strict=True):
        if int(lib.items[i, 1]) != forbidden:
            values[int(i)] = float(s)
    # Recover natural, generic and position-specific variants of the
    # highest scoring symbols. They are alternatives, not ground truth.
    best = {}
    for i, sim in values.items():
        code = lib.items[i, 1]
        best.setdefault(code, sim)
    for code, v in list(best.items())[:3]:
        for j in by_code[code]:
            values.setdefault(j, v - 0.105)
    for k, penalty in [("learned", 0.04), ("soft", 0.05)]:
        if k not in rank:
            continue
        ids, scores = rank[k]
        for j, s in zip(ids[row, :8], scores[row, :8], strict=True):
            if int(lib.items[j, 1]) != forbidden:
                values[int(j)] = max(float(s) - penalty, values.get(int(j), 0.0))
    pool = []
    for j, v in values.items():
        rect = align(lib.items[j, 3:], box, side)
        if rect is None:
            continue
        name = labels[j]
        role = name.partition("-")[2].split("-")[0]
        # Mild tie break only. The actual render has the last word.
        if role == (("01", "02"), ("03", "07"))[axis][slot]:
            v += 0.035
        elif role in ("", "j", "jn"):
            v += 0.025
        anchor = np.asarray(rect, dtype=float) - [0, 0, 200, 200]
        v -= 0.00017 * np.abs(anchor).sum()
        pool.append(
            (round(float(np.clip(v, 0.0, 1.0)), 6), {"name": name, "rect": rect})
        )
    return sorted(pool, key=lambda r: (-r[0], r[1]["name"]))[:n]


def decode(lib, queries, net, n, axes=1, control="net-blend", forbidden=None):
    labels = lib.labels()
    by_code = defaultdict(list)
    for j, c in enumerate(lib.items[:, 1]):
        by_code[c].append(j)
    if control.startswith("seam"):
        from .seam import detect

        choices = [detect(x, "seam") for x in queries]
        maps = np.stack([[mask for _, mask in pair] for pair in choices])
        costs = np.asarray([[cost for cost, _ in pair] for pair in choices])
        probs = np.eye(2)[np.argmin(costs, axis=1)]
    else:
        probs, maps = infer(net, np.stack([evidence(x) for x in queries]))
    items = []
    for j, (pic, prob, pix) in enumerate(zip(queries, probs, maps, strict=True)):
        halves = list(both(pic, pix))
        for a in np.argsort(-prob)[:axes]:
            box, views = halves[a]
            items.append((j, int(a), float(prob[a]), box, views))
    crops = np.stack([v for *_, views in items for v in views])
    if control.endswith("hist"):
        from .seam import gradients, nearest

        if not hasattr(lib, "histogram"):
            lib.histogram = lib.dense(gradients)
        ranks = lib.ranks(crops, methods=("soft",), limit=60)
        ranks["blend"] = nearest(lib, crops, limit=60)
        # Preserve the same shortlist logic. No network output is consulted here.
        ranks["hist"] = ranks["blend"]
    else:
        ranks = lib.ranks(crops, methods=("blend", "learned", "soft"), limit=60)
    beams = defaultdict(list)
    diagnostics = defaultdict(list)
    for idx, (j, axis, p, box, _) in enumerate(items):
        if min(box[:, 2:].ravel()) < 5:
            continue
        sides = [
            shortlist(
                lib,
                labels,
                by_code,
                ranks,
                idx * 2 + i,
                box[i],
                axis,
                i,
                len(queries[j]),
                n,
                None if forbidden is None else forbidden[j],
            )
            for i in (0, 1)
        ]
        for t, ((a, left), (b, right)) in enumerate(product(*sides)):
            confidence = round((a + b) * 0.5 * (0.8 + 0.2 * p), 6)
            beams[j].append(
                {
                    "id": ("tb" if axis else "lr") + f"-{t:03d}",
                    "confidence": confidence,
                    "parts": [left, right],
                }
            )
        diagnostics[j].append(
            {
                "axis": axis,
                "probability": p,
                "box": box.tolist(),
                "first": {
                    k: [
                        [labels[i], round(float(v), 5)]
                        for i, v in zip(
                            ids[2 * idx : 2 * idx + 2, 0],
                            s[2 * idx : 2 * idx + 2, 0],
                            strict=True,
                        )
                    ]
                    for k, (ids, s) in ranks.items()
                },
                "parts": sides,
            }
        )
    return beams, diagnostics


def run(a):
    if not 2 <= a.variants <= 16:
        raise ValueError("choose 2 to 16 variants")
    if a.source.is_file():
        data = json.loads(a.source.read_bytes())
    else:
        raise FileNotFoundError(
            "run review-definitions with the intended catalog first"
        )
    if data["format"] != 1 or not data["review_only"]:
        raise ValueError("expected unmodified review source")
    roots = {
        r["figure"]: r["original"]
        for r in data["rows"]
        if not a.glyph or r["figure"] in a.glyph
    }
    if a.eligible:
        check = {r["figure"] for r in data["rows"] if r["eligible"]}
        roots = {k: v for k, v in roots.items() if k in check}
    if not roots or (a.glyph and len(roots) != len(a.glyph)):
        raise ValueError("unknown, duplicate or upstream-owned figure")
    with np.load(HOME / "queries.npz") as q:
        if str(q["catalog"]) != data["source"]:
            raise ValueError("catalog changed")
        bank = q["ink"]
        ids = {s: i for i, s in enumerate(q["c"])}
        images = bank[[ids[k] for k in roots]]
    lib = Library(a.device)
    net = restore(HOME / "split", a.device)
    out = a.out
    out.mkdir(exist_ok=False, parents=True)
    count = 0
    with (out / "queries.jsonl").open("w") as f, (out / "search.jsonl").open("w") as g:
        names = list(roots)
        for off in range(0, len(names), 192):
            beams, info = decode(
                lib, images[off : off + 192], net, a.variants, a.axes, a.method
            )
            for j, k in enumerate(names[off : off + 192]):
                if not beams[j]:
                    continue
                req = {"figure": k, "source": roots[k], "drafts": beams[j]}
                print(json.dumps(req, separators=(",", ":")), file=f)
                print(json.dumps({"figure": k, "search": info[j]}), file=g)
                count += 1
            print("attempted", min(off + 192, len(roots)), "offered", count, flush=True)
    record = {
        "programs": hash_of(out / "queries.jsonl"),
        "source": data["source"],
        "count": count,
        "requested": len(roots),
        "variants": a.variants,
        "method": a.method,
        "axes": a.axes,
        "atlas": json.loads((HOME / "inputs.json").read_text())["hash"],
        "query": hash_of(HOME / "queries.npz"),
        "models": [hash_of(HOME / m / "model.safetensors") for m in ("model", "split")],
    }
    (out / "config.json").write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--device", default="cuda")
    p.add_argument("--glyph", action="append")
    p.add_argument("--axes", choices=(1, 2), type=int, default=1)
    p.add_argument("--eligible", action="store_true")
    p.add_argument(
        "--method",
        choices=("net-blend", "net-hist", "seam-hist", "seam-blend"),
        default="net-blend",
    )
    p.add_argument("--variants", type=int, default=8)
    run(p.parse_args())

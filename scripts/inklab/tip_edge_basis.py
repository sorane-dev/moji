"""Observe the weighted stumps before and after coaching.

Neither sample selection nor the hand-specific fit uses reference
outlines of the measured characters. Those are attached at the end.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import ROOT, hash_of
from tip_matrix import format_query
from tip_practice import adjust, guide
from tip_practice_eval import new_targets
from tip_practice_inputs import Pens, panel, printed
from tip_wide import FONTS


def encode(rows):
    t, f, p = zip(*rows)
    t = np.stack(t).astype(np.int32)
    f = np.stack(f).astype(np.float32)
    pixels = np.frombuffer(b"".join(p), dtype=np.uint8).reshape(-1, 448).astype(np.float32)
    pixels = pixels / 128 - 0.32
    k = t[:, 2]
    x = np.column_stack([format_query(f, k), pixels])
    return {"letter": t[:, 0], "kind": k, "f": f, "x": x}


def one(o, pen, index):
    base = o.root / "nibs"
    folder = base / "press" / o.src
    name = FONTS[index][0]
    file = folder / (name + ".jsonl")
    assert hash_of(file) == json.loads(file.with_suffix(".json").read_text())["sha"]
    tags = np.load(folder / (name + "-metrics.npz"))["tags"]
    used = {(cp, s, k) for cp, _, k, s, *_ in tags}
    practice = {ord(c): j for j, c in enumerate(panel(o.root))}
    items = {}
    controls = []
    with file.open() as stream:
        for c, (parts, marks), *_ in map(json.loads, stream):
            cp = ord(c)
            for layer, k, f, ink in marks:
                s = parts[layer][0]
                key = (cp, s, k)
                if cp in practice:
                    controls.append(((practice[cp], s, k), f, bytes.fromhex(ink)))
                if key in used:
                    items[key] = (key, f, bytes.fromhex(ink))
    assert len(used) == len(items) == len(tags)
    records = encode([items[cp, s, k] for cp, _, k, s, *_ in tags])
    target = printed(o.root, pen.m, name)
    updated = pen.packet(encode(controls), target)
    with np.load(base / "practice" / (name + ".npz")) as archive:
        first = dict(archive)
    a = [guide(pen.m, first, k) for k in range(4)]
    b = [guide(pen.m, updated, k) for k in range(4)]
    z, v = pen.draw(records)
    previous = adjust(records["kind"], z, v, [b[0], *a[1:]])
    current = adjust(records["kind"], z, v, b)
    _, g, goal, *_ = new_targets(o.root, name)
    ref = tags[:, 5]
    folder = base / "edge"
    folder.mkdir(exist_ok=True)
    np.savez(folder / (name + "-control.npz"), **updated)
    np.savez(
        folder / (name + ".npz"),
        **records,
        tags=tags,
        z=z,
        z1=v,
        old=previous,
        all=current,
        g=g[ref],
        goal=goal[ref],
    )
    for method, guides in zip(("old", "new"), (a, b)):
        print(
            name,
            method,
            [None if not q else [q["count"], q["mix"].round(2).tolist()] for q in guides],
            flush=True,
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--src", default="column")
    opt = p.parse_args()
    pen = Pens(opt.root)
    for i in [2, 0, 3, 1]:
        one(opt, pen, i)

"""Attach printed training examples to committed weighted openings.

The original match is independent of the generated outline. Exclude the
entire practice panel and the earlier dictionary's reserved examples.
"""

import json
from argparse import ArgumentParser
from base64 import b64decode
from pathlib import Path

import numpy as np
from sources import ROOT, hash_of
from tip_compare import Cast, match
from tip_edge_basis import encode
from tip_exchange import DEV, FACES, KNOWN
from tip_panel import sans
from tip_practice import adjust, guide
from tip_practice_inputs import Pens, panel, printed


def one(root, pen, cast, name):
    base = root / "nibs"
    folder = base / "edge"
    index = FACES.index(name)
    file = folder / "source" / (name + ".jsonl")
    meta = json.loads(file.with_suffix(".json").read_text())
    assert hash_of(file) == meta["sha"] and meta["face"] == name
    prior = base / ("dev" if name in DEV else "data") / (name + ".npz")
    assert hash_of(prior) == json.loads(prior.with_suffix(".json").read_text())["sha256"]
    with np.load(prior) as data:
        tags = data["row"]
        g, goal = data["feat"], data["target"]
    omit = {ord(c): j for j, c in enumerate(panel(root))}
    eligible = np.isin(tags[:, 1], [0, 1]) & ~np.isin(tags[:, 0], [*pen.m.extra, *omit])
    refs = np.flatnonzero(eligible)
    idx = np.concatenate([cast.select(split, sans(index)) for split in [0, 1]])
    a, b, d = match(cast.tags[idx], cast.feat[idx], tags[refs, :3], g[refs])
    keep = idx[a]
    ref = refs[b]
    assert np.array_equal(cast.tags[keep, 0], tags[ref, 0])
    assert np.array_equal(cast.tags[keep, 1], tags[ref, 1])
    keys = cast.tags[keep][:, [0, 4, 5]]
    wanted = {tuple(k) for k in keys}
    items = {}
    support = []
    with file.open() as f:
        for c, marks in map(json.loads, f):
            cp = ord(c)
            for stroke, k, opening, photo in marks:
                if cp in omit:
                    support.append(((omit[cp], stroke, k), opening, b64decode(photo)))
                if (key := (cp, stroke, k)) in wanted:
                    items[key] = (key, opening, b64decode(photo))
    assert len(items) == len(wanted) == len(keys)
    sheet = encode([items[tuple(k)] for k in keys])
    assert not np.any(np.isin(sheet["letter"], list(omit)))
    actual = printed(root, pen.m, name)
    updated = pen.packet(encode(support), actual)
    with np.load(base / "practice" / (name + ".npz")) as archive:
        first = dict(archive)
    initial = [guide(pen.m, first, k) for k in range(4)]
    alternative = [guide(pen.m, updated, k) for k in range(4)]
    z, v = pen.draw(sheet)
    old = adjust(sheet["kind"], z, v, [alternative[0], *initial[1:]])
    retried = adjust(sheet["kind"], z, v, alternative)
    np.savez(folder / (name + "-control.npz"), **updated)
    new_tags = np.column_stack(
        [keys[:, 0], np.full(len(keys), index), keys[:, 2], keys[:, 1], keep, ref]
    )
    np.savez(
        folder / (name + ".npz"),
        **sheet,
        tags=new_tags,
        z=z,
        z1=v,
        old=old,
        all=retried,
        g=g[ref],
        goal=goal[ref],
        distance=d,
        split=tags[ref, 1],
    )
    print(
        name,
        len(keep),
        np.bincount(sheet["kind"], minlength=4),
        np.bincount(tags[ref, 1]),
        flush=True,
    )


def run(o):
    pen = Pens(o.root)
    source = Cast(o.root)
    for face in o.faces or [*DEV, *KNOWN]:
        if o.ready:
            p = o.root / "nibs/edge"
            if not (p / "source" / (face + ".json")).exists() or (p / (face + ".npz")).is_file():
                continue
        one(o.root, pen, source, face)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--faces", nargs="+", choices=DEV + KNOWN)
    p.add_argument("--ready", action="store_true")
    run(p.parse_args())

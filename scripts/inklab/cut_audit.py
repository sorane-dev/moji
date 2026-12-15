"""Count pen-program agreement separately from printed topology.

The optional evaluation records read both designs. This module is never
imported by the cache, training, generator or model selection.
"""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import pathops

from cut_design import SETS, family, subset
from elastic_curves import Contours
from kana_data import HIRA, KATA
from print_data import Face
from sources import ROOT, fonts, hash_of
from structure import outline, groups


def topology(face, images, c):
    paths = face.get(c)
    commands = tuple(ops for ops, _ in paths)
    try:
        vector = (
            outline(face.glyphs, face.map[ord(c)], face.font["head"].unitsPerEm)[2:4]
            .astype(int)
            .tolist()
        )
    except (pathops.PathOpsError, ValueError):
        vector = None
    observation = [vector]
    for raster in images:
        a = raster.draw(c) >= 128
        observation.append([int(groups(a, t).max()) for t in [False, True]])
    return commands, observation


def contrast(left, right):
    a, x = left
    b, y = right
    changed = [None if p is None or q is None else p != q for p, q in zip(x, y, strict=True)]
    stable = all(p == x[0] and q == y[0] for p, q in zip(x, y, strict=True))
    return dict(
        same=a == b,
        loops=len(a) == len(b),
        vector=changed[0],
        unanimous=stable,
        changed=stable and changed[0],
        same_print=stable and not changed[0],
        src=x,
        dst=y,
    )


def work(task):
    root, name, panels = task
    files = fonts(root)
    src, *others = family(name)
    seq = HIRA + KATA
    if name in panels:
        seq = "".join(dict.fromkeys(seq + subset(root, name)))
    sources = [src, *others]
    data = {}
    for key in sources:
        face = Contours(files[key])
        imgs = [Face(files[key], n=n) for n in (128, 256)]
        data[key] = {c: topology(face, imgs, c) for c in seq if ord(c) in face.map}
        face.close()
    out = {}
    for key in others:
        rows = {
            c: contrast(data[src][c], data[key][c])
            for c in seq
            if c in data[src] and c in data[key]
        }
        item = dict(src=hash_of(files[src]), dst=hash_of(files[key]), rows=rows, groups={})
        groups = {"basic": HIRA + KATA}
        if name in panels:
            groups["trial"] = subset(root, name)
        for label, text in groups.items():
            valid = [rows[c] for c in text if c in rows]
            count = {
                k: sum(v[k] is True for v in valid)
                for k in ["same", "loops", "vector", "unanimous", "changed", "same_print"]
            }
            count["missing_vector"] = sum(v["vector"] is None for v in valid)
            item["groups"][label] = dict(n=len(valid), **count)
            print(key, label, len(valid), count, flush=True)
        out[key] = item
    return out


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    jobs = [(a.root, name, SETS["val"] + SETS["test"]) for name in sum(SETS.values(), [])]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        merged = {k: v for r in pool.map(work, jobs) for k, v in r.items()}
    path = a.root / "cut-audit.json"
    path.write_text(json.dumps(merged, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()

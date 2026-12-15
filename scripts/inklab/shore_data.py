"""Whole-island contact training records with disjoint weight families."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from time import monotonic
import numpy as np

from cut_data import file_for, REFERENCE, REVISION
from cut_design import family, subset, SETS
from cut_style import examples
from print_data import KANA, matrix, indices, REF
from shore import Links
from sources import ROOT, fonts, hash_of


def revision():
    return {file: hash_of(Path(__file__).with_name(file)) for file in ("shore.py", "shore_data.py")}


def make(job):
    root, name, force = job
    start = monotonic()
    path = root / "shore-data" / (name + ".npz")
    src, *keys = family(name)
    styles = examples(root, name)
    files = fonts(root)
    chars = REF + "".join(c for c in subset(root, name) if c not in KANA)
    digests = {k: hash_of(files[k]) for k in family(name)}
    stamp = json.dumps(
        dict(sources=digests, code=revision(), archive=hash_of(file_for(root, name)))
    )
    if path.is_file() and not force:
        with np.load(path) as z:
            if str(z["stamp"]) == stamp and str(z["chars"]) == chars:
                return
    with np.load(file_for(root, name)) as z:
        assert int(z["version"]) == REVISION and str(z["sha"]) == digests[src]
        seq = str(z["chars"])
        assert seq == REFERENCE + subset(root, name)
        offset = np.r_[0, z["size"].cumsum()]
        data = {k: z[k] for k in ("x", "adj", "geo", "base")}
    loc = {c: j for j, c in enumerate(seq)}
    target = [matrix(root, k) for k in keys]
    packets = []
    for i, (c, j) in enumerate(zip(chars, indices(chars), strict=True)):
        k = loc[c]
        item = {u: v[offset[k] : offset[k + 1]] for u, v in data.items()}
        q = Links.trace(item)
        if len(q.pair):
            x, y, h = q.describe()
            label = np.column_stack([q.truth(z[j, :, :, 0]) for z in target])
            packets.append((np.full(len(x), i), x, y, h, label.astype(np.int8)))
        if (i + 1) % 1500 == 0:
            print(name, i + 1, round(monotonic() - start, 1), flush=True)
    index, x, y, h, label = (np.concatenate(z) for z in zip(*packets, strict=True))
    assert np.isfinite(x).all() and np.isfinite(y).all()
    s = np.stack([styles[k]["kanji"] for k in keys])
    tmp = path.with_suffix(".tmp.npz")
    np.savez(
        tmp, stamp=stamp, chars=chars, keys=keys, index=index, x=x, y=y, h=h, style=s, touch=label
    )
    tmp.replace(path)
    print(
        name,
        len(chars),
        len(x),
        list(np.round((label == 1).mean(0), 3).astype(float).tolist()),
        round(monotonic() - start, 1),
        flush=True,
    )


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--force", action="store_true")
    p.add_argument("--split", nargs="+", choices=SETS, default=["val", "train"])
    a = p.parse_args()
    (a.root / "shore-data").mkdir(exist_ok=True)
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(make, [(a.root, g, a.force) for k in a.split for g in SETS[k]]))


if __name__ == "__main__":
    main()

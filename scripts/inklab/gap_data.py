"""Hold out entire families and characters for white-interval prediction."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic
import numpy as np

from cut_data import file_for, REFERENCE, REVISION
from cut_design import SETS, subset, family
from cut_space import pairs
from cut_rays import observe, labels
from cut_style import examples
from print_data import matrix, indices, KANA
from sources import ROOT, fonts, hash_of

VERSION = 1


def main_one(job):
    root, name, limit = job
    path = root / "gap-data" / (name + ".npz")
    if path.is_file():
        with np.load(path) as data:
            if data["version"] == VERSION and data["limit"] == limit:
                return
    started = monotonic()
    rng = np.random.default_rng(180934 + sum(map(ord, name)))
    src, *dest = family(name)
    with np.load(file_for(root, name)) as z:
        assert z["version"] == REVISION and str(z["sha"]) == hash_of(fonts(root)[src])
        seq = subset(root, name)
        assert str(z["chars"]) == REFERENCE + seq
        pos = np.r_[0, np.cumsum(z["size"])]
        arrays = {k: z[k] for k in ("x", "adj", "geo")}
    goals = [matrix(root, key) for key in dest]
    refs = examples(root, name)
    cond = np.stack([[refs[key][t] for key in dest] for t in ("kanji", "kana")])
    stats = []
    count = 0
    for j, (c, k) in enumerate(zip(seq, indices(seq), strict=True)):
        i = j + len(REFERENCE)
        row = {key: v[pos[i] : pos[i + 1]] for key, v in arrays.items()}
        info = pairs(row, detail=True, white_only=True)
        n = len(info[0])
        if n:
            ix = np.sort(rng.choice(n, min(n, limit), replace=False))
            geo, view, center, u = observe(info, ix)
            fields = [(z[k, :, :, 1].astype(np.float32) - 128.0) / 20.0 for z in goals]
            script = int(c in KANA)
            d = np.stack(
                [
                    labels(center, u, geo[:, 0], s, field)
                    for s, field in zip(cond[script], fields, strict=True)
                ],
                axis=1,
            )
            stats.append((np.full(len(ix), j, np.int32), geo, view, d))
            count += len(ix)
        if not (j + 1) % 1000:
            print(name, j + 1, count, round(monotonic() - started, 2), flush=True)
    row, geo, view, d = [np.concatenate(b) for b in zip(*stats, strict=True)]
    tmp = path.with_suffix(".tmp.npz")
    np.savez(
        tmp,
        rows=row,
        geo=geo.astype(np.float16),
        view=view,
        goal=d,
        cond=cond,
        chars=seq,
        version=VERSION,
        limit=limit,
        sources=[hash_of(fonts(root)[k]) for k in [src, *dest]],
    )
    tmp.replace(path)
    print(
        name,
        len(row),
        len(np.unique(row)),
        len(seq),
        len(dest),
        round((d < 1.0).mean(), 4),
        round(monotonic() - started, 2),
        flush=True,
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--samples", type=int, default=48)
    p.add_argument("--split", choices=SETS)
    a = p.parse_args()
    (a.root / "gap-data").mkdir(exist_ok=True, parents=True)
    names = SETS[a.split] if a.split else sum(SETS.values(), [])
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(main_one, [(a.root, key, a.samples) for key in names]))

"""Cache the fixed regular design and neighbourhoods for changes of weight."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from cut_design import SETS, SUPPORT, FOUR, family, subset
from cut_geometry import prepare, DIM, VIEWS
from elastic_curves import Contours
from print_data import indices, matrix
from sources import ROOT, fonts, hash_of

cv2.setNumThreads(1)
REFERENCE = "".join(dict.fromkeys(SUPPORT + FOUR))
REVISION = 1


def folder(root):
    return root / "cut-data"


def file_for(root, name):
    return folder(root) / (name + ".npz")


def process(job):
    root, name, force = job
    path = file_for(root, name)
    key = family(name)[0]
    origin = fonts(root)[key]
    digest = hash_of(origin)
    chars = REFERENCE + subset(root, name)
    if path.is_file() and not force:
        with np.load(path, allow_pickle=False) as z:
            if (
                int(z["version"]) == REVISION
                and str(z["sha"]) == digest
                and str(z["chars"]) == chars
            ):
                return
    face = Contours(origin)
    clock = monotonic()
    items = {k: [] for k in ("x", "geo", "adj", "view", "base")}
    size = []
    alpha = matrix(root, key)
    diff = []
    for j, (ch, ix) in enumerate(zip(chars, indices(chars), strict=True)):
        try:
            paths = face.get(ch)
            a = prepare(paths)
        except Exception as e:
            raise ValueError((name, ch, j)) from e
        size.append(len(a["x"]))
        assert len(a["x"]) < 65535
        diff.append(np.mean(np.abs(alpha[ix, :, :, 0].astype(np.float32) - a["img"])) / 255.0)
        for k in items:
            items[k].append(a[k])
        if (j + 1) % 1500 == 0:
            print(name, j + 1, round(monotonic() - clock, 2), flush=True)
    items = {k: np.concatenate(v, axis=0) for k, v in items.items()}
    assert items["geo"].shape == (sum(size), DIM)
    assert items["view"].shape == (sum(size), VIEWS)
    items["geo"] = items["geo"].astype(np.float16)
    items["adj"] = items["adj"].astype(np.uint16)
    tmp = path.with_suffix(".tmp.npz")
    np.savez(
        tmp,
        **items,
        size=np.asarray(size, np.int32),
        chars=chars,
        sha=digest,
        version=REVISION,
        ink_distance=diff,
    )
    tmp.replace(path)
    face.close()
    print(
        name,
        len(size),
        sum(size),
        max(size),
        round(np.mean(diff), 6),
        round(np.max(diff), 6),
        round(monotonic() - clock, 1),
        flush=True,
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--split", choices=list(SETS))
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--force", action="store_true")
    opt = parser.parse_args()
    folder(opt.root).mkdir(exist_ok=True, parents=True)
    names = sum(SETS.values(), []) if not opt.split else SETS[opt.split]
    jobs = [(opt.root, name, opt.force) for name in names]
    with ProcessPoolExecutor(max_workers=opt.workers) as pool:
        list(pool.map(process, jobs))


if __name__ == "__main__":
    main()

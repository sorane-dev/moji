"""Additional JIS characters entirely outside the weight experiment's charts.

This stage needs Regular outlines. Only read the cmap tables for coverage of
the other weights. No requested heavy outline or bitmap is used for synthesis.
"""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic
from fontTools.ttLib import TTFont
import numpy as np

from cut_design import SETS, family
from cut_geometry import prepare
from elastic_curves import Contours
from print_data import ORDER
from sources import ROOT, fonts, hash_of, CHARS

VERSION = 1
EXTRA = CHARS["extra"]
assert len(EXTRA) == len(set(EXTRA)) and not set(EXTRA).intersection(ORDER)


def eligible(root, name):
    files = fonts(root)
    use = set(map(ord, EXTRA))
    for face in family(name):
        with TTFont(files[face], fontNumber=0, lazy=True) as f:
            use.intersection_update(f.getBestCmap())
    return "".join(c for c in EXTRA if ord(c) in use)


def location(root, name):
    return root / "sections-extra" / (name + ".npz")


def make(job):
    root, name = job
    src = fonts(root)[family(name)[0]]
    target = eligible(root, name)
    file = location(root, name)
    file.parent.mkdir(exist_ok=True)
    sha = hash_of(src)
    if file.is_file():
        with np.load(file) as z:
            if str(z["sha"]) == sha and str(z["chars"]) == target and int(z["version"]) == VERSION:
                return
    face = Contours(src)
    t = monotonic()
    sizes = []
    packets = {k: [] for k in ("x", "geo", "adj", "view", "base")}
    for c in target:
        try:
            item = prepare(face.get(c))
        except Exception as e:
            raise ValueError((name, c)) from e
        for k, rows in packets.items():
            dtype = {"adj": np.uint16, "geo": np.float16}.get(k)
            rows.append(item[k] if dtype is None else item[k].astype(dtype))
        sizes.append(len(item["x"]))
        if len(sizes) % 1000 == 0:
            print(name, len(sizes), round(monotonic() - t, 1), flush=True)
    face.close()
    data = {k: np.concatenate(rows) for k, rows in packets.items()}
    tmp = file.with_suffix(".tmp.npz")
    np.savez(tmp, sha=sha, chars=target, version=VERSION, size=np.array(sizes), **data)
    tmp.replace(file)
    print(
        name,
        len(target),
        len(EXTRA) - len(target),
        sum(sizes),
        round(monotonic() - t, 1),
        flush=True,
    )


def read(root, name, limit=0):
    from cut_infer import Panel
    from cut_style import examples

    sha = hash_of(fonts(root)[family(name)[0]])
    with np.load(location(root, name)) as z:
        assert str(z["sha"]) == sha and int(z["version"]) == VERSION
        text = str(z["chars"])
        assert text == eligible(root, name)
        take = np.arange(len(text))
        if limit:
            take = take[np.linspace(0, len(text) - 1, min(len(text), limit)).astype(int)]
        chars = "".join(text[j] for j in take)
        offsets = np.r_[0, z["size"].cumsum()]
        data = {k: z[k] for k in ("x", "geo", "adj", "view", "base")}
    items = [{k: v[offsets[i] : offsets[i + 1]] for k, v in data.items()} for i in take]
    return Panel(name, chars, items, np.zeros(len(chars), bool), examples(root, name), sha, root)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    with ProcessPoolExecutor(max_workers=a.workers) as executor:
        list(executor.map(make, [(a.root, k) for k in SETS["test"]]))

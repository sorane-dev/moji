"""Sample axis-aligned chords across the same printed charts at 128 or 256."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic
import numpy as np

from cut_design import SETS, family, subset
from cut_style import examples, REFERENCES
from ids_tree import Lexis
from print_data import KANA, Face
from sources import ROOT, fonts, hash_of
from stroke_section import NAMES, series

FIELDS = ["index", "axis", "axis_split", *NAMES]


def directory(root, size):
    return root / f"straight-{size}"


def draw_group(job):
    root, size, name, force = job
    files = fonts(root)
    base = directory(root, size)
    src, *targets = family(name)
    source = files[src]
    table = root / "sources/IDS.TXT"
    ids = Lexis(table)
    styles = examples(root, name)
    start = monotonic()
    letters = REFERENCES["kanji"] + "".join(c for c in subset(root, name) if c not in KANA)
    images = Face(source, n=size)
    targetsets = [Face(files[k], n=size) for k in targets]
    if not force and all((base / (k + ".npz")).is_file() for k in targets):
        return
    data = [[] for _ in targets]
    for i, c in enumerate(letters):
        tree = ids.one(c)
        incut = tree[0] if isinstance(tree, tuple) else ""
        a = images.draw(c)
        for j, b in enumerate(targetsets):
            y = b.draw(c)
            ref = styles[targets[j]]["kanji"]
            if a is None or y is None:
                raise ValueError((c, name))
            for axis in range(2):
                flag = incut == "⿰⿱"[axis]
                raw = series(a, y, ref, axis, flag)
                if len(raw):
                    cols = np.broadcast_to([i, axis, float(flag)], (len(raw), 3))
                    data[j].append(np.concatenate([cols, raw], axis=1, dtype=np.float32))
        if i and i % 1000 == 0:
            print(name, i, round(monotonic() - start, 1), flush=True)
    for key, values in zip(targets, data, strict=True):
        path = base / (key + ".npz")
        temp = path.with_suffix(".tmp.npz")
        records = np.vstack(values)
        np.savez_compressed(
            temp,
            letters=letters,
            reference=REFERENCES["kanji"],
            fields=FIELDS,
            records=records,
            src=hash_of(source),
            dst=hash_of(files[key]),
            ids=hash_of(table),
            size=size,
        )
        temp.replace(path)
        print(key, len(letters), len(records), round(monotonic() - start, 2), flush=True)


def make(root, size, workers, split, force):
    directory(root, size).mkdir(exist_ok=True, parents=True)
    jobs = [(root, size, k, force) for key in split for k in SETS[key]]
    with ProcessPoolExecutor(max_workers=workers) as executor:
        list(executor.map(draw_group, jobs))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--size", type=int, choices=[128, 256, 512], default=256)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--force", action="store_true")
    p.add_argument("--split", choices=SETS, nargs="+", default=["test", "val", "train"])
    make(**vars(p.parse_args()))

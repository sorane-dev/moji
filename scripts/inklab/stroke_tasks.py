"""Balanced width prediction tasks. One training task per cut and direction."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import numpy as np

from cut_design import SETS, family, subset
from cut_style import REFERENCES
from print_data import KANA
from stroke_archive import FIELDS, directory
from sources import ROOT, hash_of, fonts

REF = REFERENCES["kanji"]
NUM = len(REF)
FEATURES = (
    "width",
    "runs",
    "opening",
    "span",
    "ink",
    "abs_transverse",
    "abs_longitudinal",
    "transverse",
    "line",
    "crowding",
    "dense",
    "direction",
    "outer",
    "seam",
)
ROLE = FEATURES.index("outer")
K = len(FEATURES)
Y = 2
QUANTA = 48
SEED = 581499


def features(d, axis):
    # The far-side aperture and component index would leak a direct
    # exposure indicator in the ablation, so neither is an input.
    mid = (d["left"] + d["right"]) / 128.0 - 1.0
    y = d["line"] / 64.0 - 1.0
    s = d["width"]
    v = d["opening"].clip(0.0, 64.0)
    counts = d["runs"]
    z = np.column_stack(
        [
            (s - 6.0) / 4.0,
            (counts - 4.0) / 3.0,
            np.log1p(v) / 1.4 - 1.8,
            d["span"] / 64.0 - 1.0,
            d["ink"] * 7.0 - 2.0,
            np.abs(mid) * 2.0 - 1.0,
            np.abs(y) * 2.0 - 1.0,
            mid,
            y,
            4.0 / (v + 2.0) - 0.5,
            counts * s / 30.0 - 1.0,
            np.full_like(y, axis),
            d["outer"],
            d["seam"],
        ]
    )
    assert z.shape == (len(s), K)
    return z.astype(np.float32)


def tasks(root, name):
    return root / "stroke-tasks" / (name + ".npz")


def one(job):
    root, grp, name, force = job
    origin = directory(root, 256) / (name + ".npz")
    include = tasks(root, name)
    if not force and include.is_file():
        with np.load(include) as f:
            if str(f["source"]) == hash_of(origin) and str(f["code"]) == hash_of(Path(__file__)):
                return
    with np.load(origin) as f:
        assert str(f["src"]) == hash_of(fonts(root)[family(grp)[0]])
        assert str(f["dst"]) == hash_of(fonts(root)[name])
        assert str(f["ids"]) == hash_of(root / "sources/IDS.TXT")
        assert f["fields"].tolist() == FIELDS
        letters = str(f["letters"])
        assert letters == REF + "".join(c for c in subset(root, grp) if c not in KANA)
        v = f["records"]
    packet = {}
    for axis in (0, 1):
        keep = (v[:, FIELDS.index("axis")] == axis) & (v[:, FIELDS.index("match")] > 0)
        ids = v[keep, 0].astype(int)
        assert np.all(np.diff(ids) >= 0)
        counts = np.bincount(ids, minlength=len(letters))
        ix = np.flatnonzero(counts)
        # Random training rows with a fixed seed and equal per-letter
        # weight. The report uses all matched stripes for evaluation.
        rng = np.random.default_rng(SEED + axis)
        left = counts.cumsum() - counts
        take = left[ix, None] + rng.integers(0, counts[ix, None], size=(len(ix), QUANTA))
        rows = np.flatnonzero(keep)[take.ravel()]
        sample = v[rows]
        d = {k: sample[:, j] for j, k in enumerate(FIELDS)}
        z = features(d, axis)
        y = np.column_stack([d["change"], d["slide"]])
        both = np.concatenate([z, y], axis=1)
        assert np.isfinite(both).all()
        packet.update({f"id{axis}": ix, f"obs{axis}": both.reshape(len(ix), QUANTA, K + Y)})
    tmp = include.with_suffix(".tmp.npz")
    np.savez(tmp, letters=letters, source=hash_of(origin), code=hash_of(Path(__file__)), **packet)
    tmp.replace(include)
    print(name, len(letters), len(packet["id0"]), len(packet["id1"]), flush=True)


def batches(root):
    dest = root / "stroke-tasks"
    doc = json.loads((dest / "catalog.json").read_text())
    assert doc["features"] == list(FEATURES) and doc["code"] == hash_of(Path(__file__))
    bank = {}
    for s in ("train", "val"):
        rows = {}
        for key, stamp in doc["files"][s].items():
            p = tasks(root, key)
            assert hash_of(p) == stamp
            with np.load(p) as f:
                for i in (0, 1):
                    j = f["id" + str(i)]
                    values = f["obs" + str(i)]
                    rows[(key, i)] = (values[j < NUM], values[j >= NUM])
        bank[s] = rows
    return bank


def make(root, workers, force):
    folder = root / "stroke-tasks"
    folder.mkdir(exist_ok=True, parents=True)
    sessions = {k: [(f, s) for f in SETS[k] for s in family(f)[1:]] for k in ["train", "val"]}
    todo = [(root, f, s, force) for v in sessions.values() for f, s in v]
    with ProcessPoolExecutor(max_workers=workers) as executor:
        list(executor.map(one, todo))
    files = {k: {s: hash_of(tasks(root, s)) for f, s in v} for k, v in sessions.items()}
    (folder / "catalog.json").write_text(
        json.dumps(
            dict(
                files=files,
                code=hash_of(Path(__file__)),
                features=FEATURES,
                samples=QUANTA,
                reference=REF,
                seed=SEED,
            ),
            ensure_ascii=False,
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--force", action="store_true")
    make(**vars(p.parse_args()))

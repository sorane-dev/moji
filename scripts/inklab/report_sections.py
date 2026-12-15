"""Test whether equal-width strokes in the same letter grow by equal amounts.

Cross-sections are nested within letters, and neighboring samples are highly
correlated. Reduce to one paired contrast per letter before resampling.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from cut_design import SETS, family, subset
from cut_style import REFERENCES
from print_data import KANA
from sources import ROOT, fonts, hash_of
from stroke_archive import FIELDS, directory

DRAWS = 3000
SEED = 180582


def measurements(path):
    with np.load(path) as z:
        assert z["fields"].tolist() == FIELDS
        data = z["records"]
        return str(z["letters"]), {c: data[:, j] for j, c in enumerate(FIELDS)}


def contrast(values, letters, positions):
    if not len(values):
        return dict(n=0)
    a = np.array(values, float)
    n = len(a)
    copies = np.random.default_rng(SEED).integers(0, n, size=(DRAWS, n))
    stats = a[:, 0][copies].mean(1)
    order = np.argsort(a[:, 0])
    examples = [
        dict(c=letters[positions[i]], difference=float(a[i, 0]))
        for i in (order[0], order[n // 4], order[n // 2], order[3 * n // 4], order[-1])
    ]
    return dict(
        n=n,
        interval=np.quantile(stats, [0.025, 0.975]).tolist(),
        positive=float((a[:, 0] > 0.0).mean()),
        samples=examples,
        **dict(
            zip(
                ["difference", "left", "right", "width", "space", "crossings", "span"],
                a.mean(0).tolist(),
                strict=True,
            )
        ),
    )


def pair(d, letters, role):
    raw = {}
    for kind in ("all", "similar", "crowded"):
        raw[kind] = ([], [])
    i = d["index"].astype(int)
    for lo, hi in zip(
        np.r_[0, np.flatnonzero(i[1:] != i[:-1]) + 1],
        np.r_[np.flatnonzero(i[1:] != i[:-1]) + 1, len(i)],
        strict=True,
    ):
        if hi <= lo:
            continue
        group = slice(lo, hi)
        outside = d["outer"][group] > 0
        middle = d["seam"][group] > 0
        a = np.flatnonzero(outside if role == "outer" else middle) + lo
        b = np.flatnonzero(~outside if role == "outer" else ~(outside | middle)) + lo
        if not len(a) or not len(b):
            continue
        keys = ("change", "width", "opening", "runs", "span")

        # Cut down repeated identical conditions along straight segments.
        # Multiplicity is preserved; target values enter only after matching.
        def compress(indices):
            key = np.stack(
                [d[k][indices] for k in ("width", "opening", "runs", "span", "side")], axis=1
            )
            v, j, n = np.unique(key, axis=0, return_inverse=True, return_counts=True)
            y = np.bincount(j, weights=d["change"][indices]) / n
            return np.column_stack([y, v]), n

        left, na = compress(a)
        right, nb = compress(b)
        total = (na[:, None] * nb[None, :]).astype(float)
        if role == "seam":
            total *= left[:, 5, None] == right[None, :, 5]
        for kind in raw:
            if kind == "similar":
                total *= np.abs(left[:, 1, None] - right[None, :, 1]) <= 0.55
            if kind == "crowded":
                total *= np.abs(left[:, 2, None] - right[None, :, 2]) <= 2.0
                total *= np.abs(left[:, 3, None] - right[None, :, 3]) <= 2.0
            norm = total.sum()
            if norm <= 0:
                break
            u = total.sum(1) @ left[:, : len(keys)] / norm
            v = total.sum(0) @ right[:, : len(keys)] / norm
            diff = u - v
            raw[kind][0].append([diff[0], u[0], v[0], *diff[1:]])
            raw[kind][1].append(int(i[lo]))
    return {k: contrast(vals, letters, pos) for k, (vals, pos) in raw.items()}


def assess(root, path, group, key, scale):
    files = fonts(root)
    with np.load(path) as z:
        src = family(group)[0]
        assert str(z["src"]) == hash_of(files[src]) and str(z["dst"]) == hash_of(files[key])
        assert str(z["ids"]) == hash_of(root / "sources/IDS.TXT") and int(z["size"]) == scale
    letters, data = measurements(path)
    expected = REFERENCES["kanji"] + "".join(c for c in subset(root, group) if c not in KANA)
    if letters != expected:
        raise ValueError("wrong split")
    records = {}
    for j, k in enumerate(("vertical", "horizontal")):
        use = (data["axis"] == j) & (data["index"] >= len(REFERENCES["kanji"]))
        ok = use & (data["match"] > 0.0)
        groups = {}
        for name, v in [
            ("all", True),
            ("outer", data["outer"] > 0),
            ("inside", data["outer"] == 0),
            ("seam", data["seam"] > 0),
        ]:
            ix = ok & v
            if not ix.any():
                continue
            groups[name] = dict(
                n=int((use & v).sum()),
                hits=int(ix.sum()),
                letters=len(np.unique(data["index"][ix])),
                **{
                    field: float(np.mean(data[field][ix], dtype=float))
                    for field in ("width", "change", "runs", "span")
                },
            )
        d = {m: v[ok] for m, v in data.items()}
        by_role = {label: pair(d, letters, label) for label in ("outer", "seam")}
        records[k] = dict(raw=groups, comparisons=by_role)
        print(
            key,
            k,
            [(a["n"], round(a.get("difference", 0), 3)) for a in by_role["outer"].values()],
            flush=True,
        )
    return dict(records=records, sha=hash_of(path), letters=len(letters) - len(REFERENCES["kanji"]))


def run(root, sizes, split):
    for size in sizes:
        folder = directory(root, size)
        records = {}
        for part in split:
            block = records[part] = {}
            for f in SETS[part]:
                for key in family(f)[1:]:
                    block[key] = assess(root, folder / (key + ".npz"), f, key, size)
        summary = dict(size=size, seed=SEED, draws=DRAWS, cases=records)
        file = folder / "contrast.json"
        file.write_text(json.dumps(summary, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--sizes", nargs="+", type=int, default=[128, 256])
    p.add_argument("--split", nargs="+", choices=SETS, default=["test", "val"])
    run(**vars(p.parse_args()))

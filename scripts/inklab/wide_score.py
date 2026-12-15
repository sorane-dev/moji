"""Evaluate all frozen outlines against the same independent large catalog.

Exhaustive cosine search on CPU. Coverage and rarity slices are diagnostic,
never used for policy selection. Include untouched target prints as a control.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from counterform_edit import METHODS, SELECTED
from pieces_data import STYLES
from rays_inventory import VECTOR_MODE
from report_counterform import Shelf, METRICS, contrast, table, DRAWS, SEED
from score_loops import draws
from sources import ROOT, hash_of
from tree_data import Corpus
from wide_data import Histogram


class Reader(Histogram):
    def __init__(self, path):
        super().__init__()
        self.folder = path
        self.stamp = hash_of(path / "index.json")
        self.info = json.loads((path / "index.json").read_text())
        assert hash_of(path / "features.npy") == self.info["table"]
        self.bank = np.load(path / "features.npy", mmap_mode="r")
        self.labels = {c: i for i, c in enumerate(self.info["chars"])}
        assert self.bank.shape == (len(self.labels), 2048)
        assert np.isfinite(self.bank).all()

    def scan(self, ink, truth, valid):
        out = np.full((len(ink), 2), -1, np.int32)
        ind = np.flatnonzero(valid)
        for j in range(0, len(ind), 256):
            part = ind[j : j + 256]
            z = self.describe(ink[part]) @ self.bank.T
            label = truth[part]
            out[part, 0] = z.argmax(1)
            out[part, 1] = 1 + (z > z[np.arange(len(part)), label, None]).sum(1)
        return out


def study(root, reader, tag):
    t = monotonic()
    s = Shelf(root)
    aliases = {k: "raw_" + k for k in [*METHODS, "tree"]}
    images = s.get("interactions-test", "test")
    vectors = s.get("rays-test", "test", aliases)
    data = s.split["test"]
    pure = "raw_" + VECTOR_MODE
    chars = images[0]["chars"]
    query = np.array([reader.labels[c] for c in chars], np.int32)
    assert len(np.unique(query)) == len(chars)
    provenance = np.array(reader.info["source"])[query]
    dup = reader.info["duplicates"]
    ambiguous = "".join(sorted(set(chars) & (set(dup) | set(dup.values()))))
    c = Corpus(root)
    path = root / "tree-data/test.npy"
    assert hash_of(path) == c.config["sources"]["test"]
    reference = c.ink("test")
    mask = np.isfinite(data[pure][:, :, 0])
    every = np.ones_like(mask)
    n = mask.shape[0]
    known = np.isfinite(data["optical"][:, :, 1])
    counts = np.zeros((n, len(STYLES), 2), int)
    data["real"] = np.zeros_like(data[pure])
    data["real"][:, :, 0] = 1
    saved = dict(labels=query, chars=np.array(list(chars)), source=provenance)
    for j, style in enumerate(STYLES):
        counts[vectors[j]["order"], j] = vectors[j]["counts"]

        def test(k, ok, ink):
            row = data[k][:, j]
            assert np.array_equal(np.isfinite(row[:, 0]), ok)
            scan = reader.scan(ink, query, ok)
            right = scan[ok, 0] == query[ok]
            row[ok, 1] = right
            row[ok, 2] = right & (row[ok, METRICS.index("gap_error")] == 0)
            saved[style + "_" + k] = scan
            print(
                tag,
                style,
                k,
                len(right),
                round(right.mean(), 5),
                round(np.nanmean(row[:, 2]), 5),
                round(monotonic() - t, 2),
                flush=True,
            )

        test("real", every[:, j], reference[:, j, :, :, 0])
        for name in ("optical", SELECTED):
            test(name, *draws(root / "interactions-test" / style, images[j], name))
        for name in ("center", "regress", "affine", "plain", VECTOR_MODE):
            test(aliases.get(name, name), *draws(root / "rays-test" / style, vectors[j], name))
    assert np.array_equal(mask, (counts > 0).all(2))
    path = reader.folder / (tag + ".npz")
    np.savez_compressed(path, **saved)
    images = ["real", "optical", SELECTED]
    keys = ["center", "regress", "affine", "plain", pure, *images]
    for k in keys:
        assert np.array_equal(np.isfinite(data[k]).all(2), every if k in images else mask)
    img = contrast(data, every, [(SELECTED, "optical")])
    vec = contrast(
        data,
        mask,
        [(pure, k) for k in ["center", "regress", "affine", "plain", "optical", SELECTED]],
    )
    slices = {
        "single": counts.min(2) == 1,
        "repeated": counts.min(2) > 1,
        "well_supported": counts.min(2) >= 5,
        "original": known,
        "extension": ~known,
        "ipamj": provenance[:, None] == 0,
        "other": provenance[:, None] != 0,
    }

    def summary(rows, cond):
        return dict(
            characters=int(cond.any(1).sum()), cases=int(cond.sum()), rows=table(data, rows, cond)
        )

    for block, methods, cond in [(img, images, every), (vec, keys, mask)]:
        block["rows"] = table(data, methods, cond)
        block["subsets"] = {
            key: summary(methods, cond & v)
            for key, v in slices.items()
            if (cond & v).any(0).all()
            if block is vec or key not in ("single", "repeated", "well_supported")
        }
    return dict(
        corpus=s.corpus,
        reference=c.config["sources"]["test"],
        ambiguous=ambiguous,
        source=np.bincount(provenance, minlength=len(reader.info["fonts"])).tolist(),
        image=img,
        vector=vec,
        scans=hash_of(path),
        files=s.files,
    )


def run(root):
    cv2.setNumThreads(1)
    r = Reader(root / "wide-judge")
    assert r.info["pool"] == hash_of(root / "tree-data/corpus.json")
    report = dict(
        index=r.stamp,
        table=r.info["table"],
        fonts=r.info["fonts"],
        size=len(r.labels),
        duplicates=r.info["duplicates"],
        policy=[SELECTED, VECTOR_MODE],
        random=SEED,
        draws=DRAWS,
    )
    for tag, base in [("primary", root), ("reserve", root / "reserve")]:
        report[tag] = study(base, r, tag)
    path = r.folder / "summary.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
    print(path, hash_of(path), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))

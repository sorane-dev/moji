"""Paired comparisons from immutable font checksums and character order."""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np

from metrics import interval
from pieces_data import STYLES
from print_data import ORDER
from sources import ROOT, hash_of


KEYS = [
    "iou",
    "right",
    "right5",
    "robust",
    "gap_error",
    "lost",
    "added",
    "merged",
    "split",
    "lost_counter",
    "extra_counter",
    "cross_error",
    "area_pp",
]


def compare(records, a, b, mask):
    result = dict(n=int(mask.sum()), effects={})
    for name in KEYS:
        if any(m + "_" + name not in v for m in (a, b) for v in records):
            continue
        x, y = [
            np.stack([v[m + "_" + name][mask] for v in records], 1).mean(1, dtype=float)
            for m in (a, b)
        ]
        ok = np.isfinite(x) & np.isfinite(y)
        if not ok.any():
            continue
        change = y[ok] - x[ok]
        result["effects"][name] = dict(
            n=int(ok.sum()),
            baseline=float(x[ok].mean()),
            result=float(y[ok].mean()),
            change=float(change.mean()),
            ci95=interval(change),
        )
    return result


def collect(root, split, series, method):
    packs = []
    report = {}
    codes = []
    ids = []
    for style in STYLES:
        folder = root / (series + "-" + split) / style
        meta = json.loads((folder / "report.json").read_text())
        assert hash_of(folder / "scores.npz") == meta["scores"]
        assert hash_of(folder / "manifest.json") == meta["manifest"]
        job = json.loads((folder / "manifest.json").read_text())
        codes.append(job["chars"])
        ids.append(job["ids"])
        with np.load(folder / "scores.npz") as z:
            packs.append(dict(z))
        valid = packs[-1][method + "_valid"]
        assert job["fonts"][method]["indices"] == np.flatnonzero(valid).tolist()
        report[style] = dict(
            accepted=int(valid.sum()),
            n=len(valid),
            sha=job["fonts"][method]["sha"],
            manifest=meta["manifest"],
            points=float(np.mean(job["fonts"][method]["points"])),
        )
    assert codes[0] == codes[1] and ids[0] == ids[1]
    common = np.logical_and.reduce([d[method + "_valid"] & d["tree_valid"] for d in packs])
    catalog = np.array([ch in ORDER for ch in codes[0]])
    simple = np.array([q[0] in "⿰⿱" for q in ids[0]])
    compare_to = dict(
        common=common,
        catalog=common & catalog,
        extended=common & ~catalog,
        simple=common & simple,
        other=common & ~simple,
    )
    result = dict(
        denominator=len(common),
        style=report,
        omitted="".join(np.array(list(codes[0]))[~common]),
        groups={k: compare(packs, "tree", method, v) for k, v in compare_to.items() if v.any()},
    )
    return result


def run(root, split, methods):
    report = {}
    for name in methods:
        summary = report[name] = collect(root, split, name, name)
        for k, tab in summary["groups"].items():
            print(
                name,
                k,
                tab["n"],
                {m: round(v["result"], 5) for m, v in tab["effects"].items() if m in KEYS[:5]},
            )
    path = root / ("loop-comparison-" + split + ".json")
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", default="test")
    p.add_argument("--methods", nargs="+", default=["lend", "balance"])
    run(**vars(p.parse_args()))

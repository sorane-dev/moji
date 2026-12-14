"""Report every request, including the ones that needed an image fallback."""

import argparse
from pathlib import Path
import json

import numpy as np

from metrics import interval
from pieces_data import STYLES
from sources import ROOT, hash_of
from tree_data import Corpus

FIELDS = [
    "iou",
    "right",
    "gap_error",
    "robust",
    "lost",
    "added",
    "merged",
    "lost_counter",
    "area_pp",
    "cross_error",
]


def report(root, split="test", engines=("outline", "optical"), out=None):
    corpus = Corpus(root)
    text = "".join(row[0] for row in corpus.rows[split])
    data = {}
    derived = {}
    checks = {}
    flags = np.zeros(len(text), bool)
    available = np.ones(len(text), bool)
    for engine in engines:
        reports = []
        for kg, style in enumerate(STYLES):
            p = root / (engine + "-" + split) / style
            t = json.loads((p / "report.json").read_text())
            s = json.loads((p / "manifest.json").read_text())
            assert t["corpus"] == corpus.version and text == s["chars"]
            assert t["scores"] == hash_of(p / "scores.npz") and t["manifest"] == hash_of(
                p / "manifest.json"
            )
            assert s["fonts"][engine]["sha"] == hash_of(p / s["fonts"][engine]["path"])
            checks[f"{engine}/{style}"] = hash_of(p / "report.json")
            with np.load(p / "scores.npz") as z:
                row = dict(z)
            assert row[engine + "_valid"].all()
            reports.append(row)
            flags |= np.array([v["traced"] for v in s["notes"]])
            available &= np.isfinite(row["tree_right"])
            derived[engine, style] = t["table"][engine]
        for key in ("tree", engine):
            for f in FIELDS:
                values = np.mean([r[key + "_" + f] for r in reports], axis=0)
                if (key, f) in data:
                    assert np.array_equal(data[key, f], values, equal_nan=True)
                data[key, f] = values
    record = dict(
        source=checks,
        count=len(text),
        traced="".join(np.array(list(text))[flags]),
        by_style={e: {s: derived[e, s] for s in STYLES} for e in engines},
    )

    def reduce(keep):
        summaries = {}
        tests = {}
        for key in ("tree", *engines):
            table = {}
            for f in FIELDS:
                z = data[key, f][keep]
                x = z[np.isfinite(z)]
                if not len(x):
                    continue
                table[f] = dict(n=len(x), mean=float(np.mean(x)))
            summaries[key] = table
        for j, key in enumerate(engines):
            for base in ("tree", *engines[:j]):
                terms = {}
                for f in FIELDS:
                    y = data[key, f][keep] - data[base, f][keep]
                    contrast = y[np.isfinite(y)]
                    if len(contrast) < 2:
                        continue
                    terms[f] = dict(
                        n=len(contrast), mean=float(contrast.mean()), ci=interval(contrast)
                    )
                tests[key + "_minus_" + base] = terms
        return dict(n=int(sum(keep)), scores=summaries, paired=tests)

    record["all"] = reduce(np.ones(len(text), bool))
    record["native"] = reduce(~flags)
    if not available.all():
        record["in_catalog"] = reduce(available)
        record["outside"] = reduce(~available)
    for e, d in record["all"]["scores"].items():
        print(e, *[f"{k}={row['mean']:.5f}" for k, row in d.items()])
    print("traced", flags.sum(), record["traced"][:60])
    target = out or root / ("native-comparison-" + split + ".json")
    target.write_text(json.dumps(record, indent=1, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", default="test")
    p.add_argument("--engines", nargs="+", default=["outline", "optical"])
    p.add_argument("--out", type=Path)
    report(**vars(p.parse_args()))

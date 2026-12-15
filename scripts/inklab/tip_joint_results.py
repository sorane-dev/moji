"""Pair comparisons at exactly the same BIZ UD locations used throughout.

The previous proof varies the pressure. Here that step is shared by all
four options. The pressure, width and arc errors are in final em units.
Corner tests use tangent discontinuities before em rounding.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from sources import ROOT, hash_of
from tip_practice_eval import resample


def summarize(base, folder, other):
    a = np.load(base / "column/metrics.npz")
    b = np.load(base / other / "metrics.npz")
    for k in ["tags", "depths", "original", "practice", "body"]:
        assert np.array_equal(a[k], b[k]), (other, k)
    tags = b["tags"]
    left, right = a["combined"], b["combined"]
    q = tags[:, 2]
    delta = left[:, 0] - right[:, 0]

    def totals(m):
        return np.bincount(q[m], minlength=4).tolist()

    report = json.loads((base / other / "report.json").read_text())
    angles = json.loads((folder / "signs.json").read_text())
    widths = json.loads((folder / "breadth.json").read_text())
    counts = totals(np.ones(len(tags), bool))
    roles = []
    for k, n in enumerate(counts):
        sheets = list(angles["faces"].items())
        angles_k = [z[k][other] for _, z in sheets]
        assert sum(v["n"] for v in angles_k) == n
        den = sum(v["target"] + v["drawn"] for v in angles_k)
        case = dict(
            n=n,
            correct=sum(v["sequence"] for v in angles_k),
            F1=round(2 * sum(v["correct"] for v in angles_k) / den, 6),
        )
        if k in (1, 2):
            w = [widths["faces"][name][str(k)][other] for name, _ in sheets]
            case.update(
                zip(
                    widths["fields"],
                    np.average(w, axis=0, weights=[v["n"] for v in angles_k]).round(6).tolist(),
                    strict=True,
                )
            )
        roles.append(case)
    return dict(
        roles=roles,
        closer=totals(delta > 0.0001),
        farther=totals(delta < -0.0001),
        tied=totals(abs(delta) <= 0.0001),
        gain95=resample(tags, left, right),
        meanPerLocation=round(float(right[:, 0].mean()), 6),
        metrics=report["all"]["combined"],
        perFace={n: v["ends"]["combined"] for n, v in report["faces"].items()},
        trace=hash_of(base / other / "report.json"),
    )


def run(o):
    base = o.root / "nibs/press"
    folder = base / o.dest
    assert o.methods[0] == "column" and o.methods[-1] == o.dest
    results = {m: summarize(base, folder, m) for m in o.methods}
    for k, v in results.items():
        print(
            k,
            v["metrics"]["mean"],
            v["meanPerLocation"],
            v["gain95"]["mean"],
            [(round(r["correct"] / r["n"], 4), r["F1"], r.get("change")) for r in v["roles"]],
            flush=True,
        )
    confirm = json.loads((folder / "confirmed.json").read_text())
    assert results[o.dest]["trace"] == confirm["report"]
    archive = dict(
        arms=results,
        roles=["horizontal", "left", "right", "hook"],
        signs=json.loads((folder / "signs.json").read_text()),
        breadth=json.loads((folder / "breadth.json").read_text()),
        contact=confirm,
    )
    o.out.write_text(json.dumps(archive, indent=1, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dest", default="turn")
    p.add_argument("--methods", nargs="+", default=["column", "rim", "joint", "turn"])
    p.add_argument("--out", type=Path, required=True)
    run(p.parse_args())

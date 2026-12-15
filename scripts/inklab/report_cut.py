"""Pair methods by character, keeping three unseen families together."""

from argparse import ArgumentParser
import json
from pathlib import Path
import numpy as np

from cut_design import SETS, family, letters, KTEST
from score_cut import STUDY, MULTI
from sources import ROOT, hash_of

N = 3000
SEED = 170311
METRICS = """iou right robust area_pp signed_pp center span_x span_y mid_x mid_y
vertical horizontal cross_error gap_error merged split lost added lost_counter
extra_counter turned unlocked collapsed joins broken any_broken""".split()
SIZES = ["iou32", "gap_error32", "iou256", "gap_error256"]
KEYS = "iou robust area_pp center gap_error merged lost_counter cross_error turned broken".split()
COMPARE = [
    ("safe", m)
    for m in [
        "initial",
        "uniform",
        "freetype",
        "checked",
        "projected",
        "blind",
        "direct",
        "four",
        "cross",
        "split",
    ]
] + [("adapt", m) for m in ["safe", "manual", "adapt4", "splitfit", "freetype"]]


COMPARE += [
    ("tangent", "safe"),
    ("meet", "tangent"),
    ("meet", "safe"),
    ("fitted", "adapt"),
    ("meetref", "airref"),
    ("meetref", "meetblind"),
    ("meetref", "meetbody"),
    ("meetref", "fitted"),
    ("meetref", "broad"),
    ("meetref", "adapt"),
    ("meetref", "safe"),
    ("meetref", "freetype"),
    ("meetref", "elastic"),
    ("meetref", "meet"),
    ("meetref", "meetmanual"),
    ("air", "tangent"),
    ("air", "safe"),
] + [
    ("airref", k)
    for k in (
        "adapt",
        "fitted",
        "broad",
        "air",
        "airblind",
        "airbody",
        "airmanual",
        "safe",
        "freetype",
        "elastic",
    )
]


def read(p):
    return json.loads(p.read_text())


def collect(root, folder):
    results = []
    meta = {}
    weights = [
        hash_of(root / k / "model.safetensors")
        for k in ("cut-model", "cut-plain", "gap-model", "gap-blind")
    ]
    for name in SETS["test"]:
        _, key = family(name)
        d = folder / name
        proof = d / (key + ".json")
        source = read(proof)
        assert source["models"] == weights and source["chars"] == letters("test")
        record = d / (key + "-report.json")
        results_file = read(record)
        assert hash_of(proof) == results_file["manifest"]
        stamp = d / (key + "-metrics.npz")
        assert hash_of(stamp) == results_file["numbers"]
        assert set(source["methods"]) == set(STUDY)
        for method, details in source["methods"].items():
            assert hash_of(d / (key + "-" + method + ".otf")) == details["otf"]
            assert hash_of(d / (key + "-" + method + "-motion.npy")) == details["movement"]
        with np.load(stamp, allow_pickle=False) as z:
            results.append(dict(z))
        meta[name] = dict(
            goal=source["goal"],
            source=source["source"],
            manifest=hash_of(proof),
            records=hash_of(record),
            refs=source["refs"],
            fonts={k: v["otf"] for k, v in source["methods"].items()},
        )
    arrays = {k: np.stack([r[k] for r in results]) for k in results[0]}
    assert all(set(r) == set(arrays) for r in results)
    assert np.all(arrays["kana"] == np.array([c in KTEST for c in letters("test")]))
    return arrays, meta, weights


def table(data, mask, extra=False):
    rows = {}
    for method in STUDY:
        metrics = METRICS + (SIZES if extra and method in MULTI else [])
        rows[method] = {k: float(data[method + "_" + k][mask].mean(dtype=float)) for k in metrics}
    return dict(n=int(mask.sum()), methods=rows)


def comparisons(data, mask):
    n = int(mask[0].sum())
    assert np.all(mask == mask[0])
    rng = np.random.default_rng(SEED)
    freq = rng.multinomial(n, np.full(n, 1.0 / n), size=N).astype(float) / n
    paired = {}
    for change, base in COMPARE:
        vals = {}
        for key in KEYS:
            a = data[change + "_" + key].astype(float)
            b = data[base + "_" + key].astype(float)
            v = (a - b).mean(0)[mask[0]]
            sims = freq @ v
            vals[key] = dict(
                mean=float(v.mean()), interval=np.quantile(sims, [0.025, 0.975]).tolist()
            )
        paired[change + "-" + base] = vals
    return paired


def panel(data, mask):
    group = table(data, mask, True)
    group["contrasts"] = comparisons(data, mask)
    by_family = {
        name: table(data, mask & (np.arange(len(mask)) == j)[:, None], True)
        for j, name in enumerate(SETS["test"])
    }
    group["families"] = by_family
    stable = data["same_print"] | data["changed"]
    splits = dict(
        matching=data["same_print"],
        different=data["changed"],
        unsure=~stable,
        program=data["same"],
        other_program=~data["same"],
    )
    group["subsets"] = {k: table(data, mask & v) for k, v in splits.items() if (mask & v).any()}
    return group


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    folder = a.root / "cut-test"
    data, meta, weights = collect(a.root, folder)
    doc = dict(models=weights, sources=meta, draws=N, seed=SEED)
    for script, mask in [("kanji", ~data["kana"]), ("kana", data["kana"])]:
        row = doc[script] = panel(data, mask)
        for k, v in row["methods"].items():
            print(script, k, *(round(v[m], 4) for m in KEYS), flush=True)
    (folder / "results.json").write_text(
        json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    main()

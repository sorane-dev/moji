"""Publish paired comparisons by character, retaining class denominators.

Within a resample, every appearance of one code point stays together,
including all stroke types, reference cuts and weights. The interval
does not generalize beyond this set of typefaces or to human preference.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from sources import ROOT, hash_of
from tip_harvest import FAMILIES, STYLE
from tip_labels import CHARS, KINDS

REPEATS = 4000


def vec(x):
    return np.round(x, 5).tolist()


def entries(x):
    return {"types": vec(x), "mean": float(np.round(x.mean(), 5))}


def means(k, x):
    return np.array([x[k == j].mean() for j in range(4)])


def interval(weights, sums, counts):
    base = weights @ counts
    z = (weights @ sums) / np.maximum(base, 1.0)
    cuts = np.quantile(np.column_stack((z, z.mean(1))), [0.025, 0.975], axis=0)
    return vec(cuts.T)


def paired(tags, methods, primary, expected):
    f, c, k = tags[:, 0], tags[:, 1], tags[:, 3]
    names, idx = np.unique(c, return_inverse=True)
    assert np.all(np.isin(names, [ord(t) for t in CHARS["test"]]))
    n = len(names)
    rng = np.random.default_rng(91346)
    weights = rng.multinomial(n, np.full(n, 1.0 / n), size=REPEATS).astype(np.float64)

    def lump(x):
        return np.bincount(idx * 4 + k, weights=x, minlength=n * 4).reshape(n, 4)

    counts = lump(np.ones(len(idx)))
    baseline = methods[primary]
    table = {}
    for name, x in methods.items():
        d = x - baseline
        table[name] = {
            **entries(means(k, x)),
            "delta": entries(means(k, d)),
            "improvement95": interval(weights, lump(d), counts),
            "selectedLower": int((d > 0).sum()),
            "tied": int((d == 0).sum()),
        }
    face = {}
    for j in np.unique(f):
        t = f == j
        face[FAMILIES[j]] = {
            "n": int(t.sum()),
            "classes": np.bincount(k[t], minlength=4).tolist(),
            "errors": {name: entries(means(k[t], x[t])) for name, x in methods.items()},
        }
    rows = {}
    for ch in expected:
        q = np.flatnonzero(c == ord(ch))
        if not len(q):
            continue
        rows[ch] = {
            "count": np.bincount(k[q], minlength=4).tolist(),
            "sums": {
                name: vec(np.bincount(k[q], weights=x[q], minlength=4))
                for name, x in methods.items()
            },
        }
    return {
        "glyphs": n,
        "n": len(k),
        "classes": np.bincount(k).tolist(),
        "scores": table,
        "byFont": face,
        "primary": primary,
    }, rows


def angular(stats):
    def scores(s):
        result = {
            "true": int(s[:, 3].sum()),
            "n": len(s),
            "skipped": int((s[:, 0] == 0).sum()),
            "meanSegments": round(float(s[:, 1].mean()), 3),
            "meanLines": round(float(s[:, 2].mean()), 3),
            "joinAngleMax": float(s[:, 15].max()),
            "errorBeforeAfter": vec(s[:, 12:14].mean(0)),
        }
        target = result["true"]
        for j, name in [(4, "samples"), (6, "broad"), (8, "decoder"), (10, "curve")]:
            pred, match = map(int, s[:, j : j + 2].sum(0))
            result[name] = {
                "positive": pred,
                "tp": match,
                "spurious": pred - match,
                "missing": target - match,
                "precision": match / max(1, pred),
                "recall": match / max(1, target),
                "f1": 2 * match / max(1, pred + target),
            }
        return result

    return scores(stats)


def report(root, out):
    base = root / "nibs"
    exam = base / "held"
    paths = [
        "matrix.json",
        "atlas.json",
        "range/info.json",
        "echo-long/config.json",
        "finish/config.json",
        "echo-long/model.safetensors",
        "finish/model.safetensors",
        "kage.json",
    ]
    result = dict(
        bootstrap=REPEATS,
        seed=91346,
        test=len(CHARS["test"]),
        roles=KINDS,
        engine=json.loads((base / "kage.json").read_text()),
        inputs={f: hash_of(base / f) for f in paths},
    )

    def get(key):
        p = exam / (key + ".npz")
        meta = json.loads(p.with_suffix(".json").read_text())
        if hash_of(p) != meta["stats"]:
            raise ValueError("changed result table")
        result["inputs"][p.name] = meta["stats"]
        with np.load(p) as z:
            return dict(z)

    engine = get("engine2")
    adjust = get("choices2")
    curves = get("corners")
    assert np.array_equal(engine["labels"], adjust["labels"])
    assert np.array_equal(engine["labels"], curves["labels"])
    assert np.allclose(engine["native"][:, 0], adjust["native"][:, 0])
    assert np.allclose(engine["native"][:, 0], curves["engine"][:, 5], atol=1.0e-4)
    result["adjustments"] = json.loads((exam / "choices2.json").read_text())["lookup"]
    result["filenames"] = FAMILIES
    result["excludedDuplicate"] = FAMILIES[9]
    result["matchCounts"] = json.loads((exam / "engine2.json").read_text())["counts"]
    result["quantizationMax"] = float(abs(engine["echo-long"][:, 0] - curves["engine"][:, 3]).max())
    expected = CHARS["test"]
    per = {}
    for held, name in enumerate(("seen", "held")):
        s = get("split2-" + name)
        m = s["labels"][:, 0] != 9
        methods = {k: v[m, 0] for k, v in s.items() if k not in ("ids", "labels", "peer", "known")}
        recover, source = paired(s["labels"][m], methods, "echo-long", expected)

        def face_mask(x):
            return (np.asarray(STYLE)[x[:, 0]] == held) & (x[:, 0] != 9)

        mask = face_mask(engine["labels"])
        lab = engine["labels"][mask]
        score = {}
        for which, col in [("direct", 0), ("registered", 7)]:
            data = {k: v[mask, col] for k, v in engine.items() if k not in ("labels", "separation")}
            for key in ["tuned", "oracle"]:
                data[key] = adjust[key][mask, int(col > 0)]
            if not col:
                data["finished"] = curves["engine"][mask, 4]
                print(name, "valid", curves["engine"][mask, 0].sum())
            summary, rows = paired(lab, data, "echo-long", expected)
            summary["validPrograms"] = int(curves["engine"][mask, 0].sum())
            summary["distinctSlots"] = len(set(lab[:, 4]))
            score[which] = summary
            if not col:
                per[name] = {"engine": rows, "printed": source}
                for key, x in summary["scores"].items():
                    print(key, round(x["mean"], 3), np.round(x["improvement95"][-1], 3))
        keep = face_mask(curves["tags"])
        stats = curves["stats"][keep]
        t = curves["tags"][keep]
        angles = {
            "total": angular(stats),
            "classes": [angular(stats[t[:, 2] == k]) for k in range(4)],
            "byFont": {FAMILIES[j]: angular(stats[t[:, 0] == j]) for j in np.unique(t[:, 0])},
        }
        result[name] = {"masked": recover, "joints": angles, **score}
    out.parent.mkdir(exist_ok=True, parents=True)
    side = out.parent / (out.stem + "-by-character.json")
    side.write_text(
        json.dumps(per, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    )
    result["characters"] = {"file": side.name, "sha": hash_of(side)}
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/nibs.json"))
    a = p.parse_args()
    report(a.root, a.out)

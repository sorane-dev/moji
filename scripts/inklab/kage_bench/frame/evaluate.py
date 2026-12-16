"""Measure the curves emitted by Rust. Keep unchanged pairs in the denominator."""

import json
import re
from collections import Counter

import numpy as np
from sources import hash_of

from .fit import BASIS, LABELS, infer, load, read, save
from .pairs import POINTS, SPLITS, original
from .teacher import HOME

FOOT = re.compile(
    r"^M[-\d.,]+L[-\d.,]+L[-\d.]+,([-\d.]+)C[-\d.]+,([-\d.]+) [-\d.]+,([-\d.]+) [-\d.]+,([-\d.]+)L"
)


def observe(base, after, change):
    if change != "Changed":
        assert base[:2] == after
        return original(base)
    bar = np.array(POINTS.findall(base[2]), float)
    out = []
    for path, y in zip(after, [bar[3, 1], bar[2, 1]], strict=True):
        matched = FOOT.match(path)
        assert matched is not None, path
        controls = np.array(matched.groups()[::-1], float)
        out.append((controls - y) @ BASIS.T)
    return out


def rows(source):
    with source.open() as stream:
        for c, name, (frames, hands) in map(json.loads, stream):
            for w, label, chosen, trials in hands:
                hand = 3 if label == "wide" else w + 1
                for i, (f, drawing) in enumerate(zip(frames, chosen, strict=True)):
                    for t in trials:
                        a, b = t["marks"][2 * i : 2 * i + 2]
                        assert f["stems"] == [a["index"], b["index"]]
                        assert a["decision"] == b["decision"]
                    yield c, name, hand, f, drawing, i, trials


def resample(values, letters):
    # Cluster both feet and all repeated enclosures of a letter together.
    _, index = np.unique(letters, return_inverse=True)
    n = np.bincount(index)
    x = np.bincount(index, values)
    rng = np.random.default_rng(2569)
    z = []
    for _ in range(64):
        take = rng.integers(0, len(n), size=(64, len(n)))
        z.append(x[take].sum(axis=1) / n[take].sum(axis=1))
    return np.quantile(np.concatenate(z), [0.025, 0.975]).tolist()


def describe(use, actual, motion, source):
    assert use.any()
    y = source["target"][use]
    c = source["c"][use]
    changes = motion[use] == "Changed"
    curves = np.stack((source["base"][use], actual[use, 0], actual[use, 1]), 1)
    e = np.abs(curves - y[:, None, :, :])
    error = e.mean(axis=(2, 3))
    delta = error[:, 0] - error[:, 2]
    d = error[:, 1] - error[:, 2]
    near = source["x"][use, 24] < 20.0
    return {
        "frames": len(y),
        "letters": len(set(c)),
        "applied": changes.sum(axis=0).tolist(),
        "mae": error.mean(0).tolist(),
        "deltaMean": float(delta.mean()),
        "delta95": resample(delta, c),
        "versusFixed": float(d.mean()),
        "versusFixed95": resample(d, c),
        "better": int((delta > 1e-7).sum()),
        "worse": int((delta < -1e-7).sum()),
        "near": int(near.sum()),
        "nearMae": error[near].mean(0).tolist() if near.any() else None,
        "sideError": np.abs(np.diff((curves - y[:, None, :, :]).mean(-1), axis=2))
        .mean((0, 2))
        .tolist(),
        "percentile90": np.quantile(error, 0.9, axis=0).tolist(),
    }


def evaluate():
    data = load()
    code = {
        (k, int(h), int(v)): i
        for i, (k, h, v) in enumerate(
            zip(data["c"], data["h"], data["index"], strict=True)
        )
    }
    assert len(code) == len(data["c"])
    calc = infer(data, read("context"))
    outcomes = np.empty((len(code), 2, 2, 13))
    decisions = np.empty((len(code), 2), dtype="U20")
    valid = np.zeros(len(code), bool)
    counts = Counter()
    totals = Counter()
    source = HOME / "proofs.jsonl"
    for c, _, h, f, base, i, trials in rows(source):
        split = "external" if len(c) > 1 else "mj"
        key = (c, h, f["bar"])
        mark = trials[1]["marks"][2 * i]["decision"]
        counts[split + "-" + LABELS[h] + "-" + mark] += 1
        totals[split + "-" + LABELS[h]] += 1
        if key not in code:
            continue
        j = code[key]
        assert np.max(np.abs(calc[j] - trials[1]["pred"][i])) < 1e-8
        assert np.max(np.abs(data["base"][j] - original(base))) < 1e-5 and not valid[j]
        for t, trial in enumerate(trials):
            decisions[j, t] = trial["marks"][2 * i]["decision"]
            outcomes[j, t] = observe(base, trial["paths"][i], decisions[j, t])
        valid[j] = True
    assert valid.all()
    stats = {
        "model": hash_of(HOME / "context.json"),
        "traces": hash_of(source),
        "columns": ["original", "fixed", "context"],
        "unitsPerEm": 200,
        "frames": dict(totals),
        "decisions": dict(counts),
        "splits": {},
    }
    for g in ("val", "test", "extra"):
        split = stats["splits"].setdefault(g, {})
        for h, label in enumerate(LABELS):
            chosen = (data["k"] == SPLITS.index(g)) & (data["h"] == h)
            summary = describe(chosen, outcomes, decisions, data)
            split[label] = summary
            print(
                g,
                label,
                summary["frames"],
                *summary["applied"],
                np.round(summary["mae"], 3),
                summary["better"],
                summary["worse"],
            )
    save(HOME / "curves.json", stats)
    np.savez_compressed(
        HOME / "measured.npz", **data, proof=outcomes, decision=decisions
    )


if __name__ == "__main__":
    evaluate()

"""Report blind, matched-seam tests with paired uncertainty by character.

Distance is computed on the actual ink including fallbacks. Bootstrap
characters together with all their strokes, then form the four means.
"""

import json
from collections import Counter
from hashlib import sha256

import numpy as np
from sources import CHARS, hash_of

from ..probe import CATALOG, DEFAULT, DUMP, PIN
from .fonts import DEST
from .measure import NAMES, TESTS
from .pairs import DATA, STYLES, WEIGHTS
from .port import ZIP
from .reference import HOME

SEED = 772061
BOOT = 4096
KIND = ["scale", "left", "right", "hook"]
PENS = {
    "noto400": "book",
    "noto300": "book-light",
    "noto500": "book-medium",
    "biz": "wide",
}
SPLITS = {"dev": ("val", 1), "test": ("test", 2), "extra": ("extra", 5)}
OUT = DEST / "learning.json"


def read(p):
    return json.loads(p.read_bytes())


def clustered(ch, k, x, n, rounds=BOOT):
    """Unconditional site means, with characters as units of resampling."""
    assert x.ndim == 2 and x.shape[1] == 4
    cell = np.zeros((n, 4, 4), np.float64)
    np.add.at(cell, (ch, k, 0), 1.0)
    for j in range(3):
        np.add.at(cell, (ch, k, j + 1), x[:, j])

    def reduce(a):
        assert (a[..., 0] > 0).all()
        means = a[..., 1:] / a[..., 0:1]
        return np.concatenate([means, means.mean(-2, keepdims=True)], axis=-2)

    baseline = reduce(cell.sum(0))
    rng = np.random.default_rng(SEED)
    cases = []
    for i in range(0, rounds, 64):
        size = min(64, rounds - i)
        draw = rng.integers(0, n, size=(size, n))
        offsets = n * np.arange(size)[:, None]
        counts = np.bincount((draw + offsets).ravel(), minlength=size * n).reshape(
            size, n
        )
        cases.append(reduce((counts @ cell.reshape(n, -1)).reshape(size, 4, 4)))
    boot = np.concatenate(cases)
    out = []
    for i in range(5):
        report = {}
        for j in (0, 1):
            b = boot[:, i, 2] - boot[:, i, j]
            report[NAMES[j]] = {
                "delta": float(baseline[i, 2] - baseline[i, j]),
                "ci95": np.quantile(b, [0.025, 0.975]).tolist(),
            }
        out.append(report)
    return out


def table(x):
    return {
        measure: dict(zip(NAMES, vals.tolist(), strict=True))
        for measure, vals in zip(TESTS, x.T, strict=True)
    }


def matching(tag1, tag2, group):
    summary = {}
    for raw, caption in [(tag1, "detected"), (tag2, "matched")]:
        t = raw["tag"]
        keep = t[:, 1] == group
        chars = np.unique(t[keep, 0])
        summary[caption] = {
            "chars": len(chars),
            "count": int(keep.sum()),
            "roles": np.bincount(t[keep, 2], minlength=4).tolist(),
        }
    summary["distanceMedian"] = float(
        np.median(tag2["error"][tag2["tag"][:, 1] == group])
    )
    return summary


def outcomes(source, split, observations, chars):
    _, group = SPLITS[split]
    name = source + ("-extra" if split == "extra" else "")
    ref = DATA / (name + ".npz")
    paired = HOME / (name + ".npz")
    a = read(ref.with_suffix(".json"))
    b = read(paired.with_suffix(".json"))
    assert a["sha"] == b["reference"] == hash_of(ref)
    with np.load(ref) as raw, np.load(paired) as links:
        observed = matching(raw, links, group)
        keys = {
            (int(cp), int(j), int(k))
            for (cp, g, k, _, _), j in zip(links["tag"], links["pen"], strict=True)
            if g == group
        }
    rows = [
        t
        for t in observations
        if t[1] == WEIGHTS[source] and t[4] == int(source == "biz")
    ]
    assert len(rows) == len(keys) == observed["matched"]["count"]
    assert keys == {(ord(q[0]), q[2], q[3]) for q in rows}
    text = {c: i for i, c in enumerate(chars)}
    ch = np.array([text[q[0]] for q in rows])
    k = np.array([q[3] for q in rows])
    x = np.stack([q[-1] for q in rows])
    assert np.isfinite(x).all() and x.shape == (len(rows), 4, len(TESTS))
    intervals = clustered(ch, k, x[:, :, 0], len(chars))
    metrics = []
    by_role = {}
    for i, label in enumerate(KIND):
        take = k == i
        groupx = x[take]
        means = groupx.mean(0)
        metrics.append(means)
        dist = groupx[:, :, 0]
        changed = np.array([rows[t][6] == "Changed" for t in np.flatnonzero(take)])
        matches = np.flatnonzero(take)
        assert (dist[~changed, 2] == dist[~changed, 0]).all()
        pairs = {}
        for j in (0, 1):
            delta = dist[:, 2] - dist[:, j]
            pairs[NAMES[j]] = dict(
                better=int((delta < 0).sum()),
                equal=int((delta == 0).sum()),
                worse=int((delta > 0).sum()),
                **intervals[i][NAMES[j]],
            )
        order = np.argsort(dist[:, 2] - dist[:, 0], kind="stable")

        def example(ii, matches=matches, dist=dist):
            c, _, pen, _, _, _, dec, _ = rows[matches[ii]]
            return {
                "char": c,
                "stroke": pen + 1,
                "decision": dec,
                "mae": dict(zip(NAMES, dist[ii].tolist(), strict=True)),
            }

        by_role[label] = {
            "chars": len(set(ch[take])),
            "sites": len(matches),
            "mean": table(means),
            "paired": pairs,
            "decisions": dict(Counter(rows[t][6] for t in matches)),
            "fixed": dict(Counter(rows[t][5] for t in matches)),
            "p90": dict(
                zip(NAMES, np.quantile(dist, 0.90, axis=0).tolist(), strict=True)
            ),
            "improved": example(order[0]),
            "regressed": example(order[-1]),
        }
    return {
        "reference": a["source"],
        "cues": a["cues"],
        "pairing": observed,
        "chars": len(text),
        "unpaired": len(text) - len(set(ch)),
        "macro": table(np.mean(metrics, axis=0)),
        "siteMean": table(x.mean(0)),
        "paired": intervals[-1],
        "roles": by_role,
    }


def model(style):
    log = read(HOME / (style + "-log.json"))
    assert log["sha"] == hash_of(HOME / (style + ".json"))
    for tag in STYLES[style]:
        assert log["source"][tag] == hash_of(HOME / (tag + ".npz"))
    return log


def build():
    inputs = read(HOME / "bank.json")
    chars = set(inputs["kanji"])
    sets = {}
    used = set()
    for split, s in CHARS.items():
        assert not used.intersection(s) and len(s) == len(set(s))
        used.update(s)
        sets[split] = {
            "size": len(s),
            "missing": sorted(set(s) - chars),
            "sha": sha256(s.encode()).hexdigest(),
        }
    assert chars <= used and used - chars == {"葼"}
    outputs = {}
    for split, (key, _) in SPLITS.items():
        path = HOME / (split + "-scores.jsonl")
        with path.open() as f:
            observations = list(map(json.loads, f))
        scores = {}
        for tag, pen in PENS.items():
            scores[pen] = r = outcomes(
                tag, split, observations, [c for c in CHARS[key] if c in chars]
            )
            print(
                split,
                pen,
                r["pairing"]["matched"],
                np.round(list(r["macro"]["distance"].values()), 3),
                np.round(r["paired"]["fixed"]["ci95"], 3),
                flush=True,
            )
        outputs[split] = {"scores": scores, "sha": hash_of(path)}
    doc = {
        "format": "inklab-finish-1",
        "engine": PIN,
        "dump": hash_of(DUMP),
        "catalog": hash_of(DEFAULT / CATALOG),
        "archive": hash_of(ZIP),
        "bootstrap": {"repeats": BOOT, "seed": SEED, "unit": "character"},
        "splits": sets,
        "training": {style: model(style) for style in STYLES},
        "observations": outputs,
    }
    DEST.mkdir(exist_ok=True, parents=True)
    OUT.write_text(
        json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    build()

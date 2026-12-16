"""Aggregate structural recall. Bootstrap over parents, not over typefaces.

Reports separate tasks: given the entire library, recognize the two
ordered Unicode stems and the axis from a print, or read one complete
character. Matching a stem ignores the KAGE variant suffix. Neither task
certifies a Unicode identity or proves a GJ draft is correct.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import hash_of

from . import HOME
from .pairs import CODE

FONTS = ("noto", "biz", "sans", "shippori")
SETS = ("val", "test", "extra")
CHECKS = [
    ("seam_hist", "net_learned"),
    ("seam_hist", "net_blend"),
    ("net_hist", "net_learned"),
    ("net_hist", "net_blend"),
    ("net_soft", "net_learned"),
    ("seam_learned", "net_learned"),
    ("seam_blend", "net_blend"),
    ("net_learned", "net_blend"),
]


def pair(x, y, rng, n=4000):
    assert x.shape == y.shape and len(x) > 0
    # Each row is one parent across all available source families.
    z = (y.astype(float) - x.astype(float)).mean(1)
    means = []
    for i in range(0, n, 100):
        ids = rng.integers(0, len(z), size=(min(n - i, 100), len(z)))
        means.extend(z[ids].mean(1))
    lo, hi = np.quantile(means, [0.025, 0.975])
    return {
        "previous": int(x.sum()),
        "proposed": int(y.sum()),
        "gains": int((~x & y).sum()),
        "losses": int((x & ~y).sum()),
        "mean": float(z.mean()),
        "ci95": [float(lo), float(hi)],
    }


def studies(truth, layout, labels, keys):
    parent, axis, a, b = truth[:, [1, 2, 4, 5]].T
    repeated = np.array([(s, u, v) in keys for s, u, v in zip(axis, a, b, strict=True)])
    supervised = np.isin(truth[:, 4:6], labels)
    x = layout[truth[:, 0]]
    assert np.array_equal(x[:, :6], truth)
    return {
        "all": np.ones(len(parent), bool),
        "unseenPairs": ~repeated,
        "unseenPairsSomeUnpairedChildren": ~repeated & (~supervised).any(1),
        "leftRight": axis == 0,
        "topBottom": axis == 1,
        "overlappingBounds": x[:, -1] < 0,
    }


def result(group, library, lookup, labels, keys, rng):
    src = HOME / "benchmark" / group
    stats = json.loads((src / "metrics.json").read_bytes())
    for stem, digest in stats["params"].items():
        assert hash_of(HOME / stem / "model.safetensors") == digest
    old = [np.load(src / (name + ".npz")) for name in FONTS]
    control = [np.load(HOME / "controls" / group / (name + ".npz")) for name in FONTS]
    truth = old[0]["truth"]
    assert all(np.array_equal(row["truth"], truth) for row in old + control)
    assert all(CODE[chr(c)] == SETS.index(group) + 1 for c in truth[:, 1])
    assert len(set(truth[:, 1])) == len(truth)
    absent = int((~np.isin(truth[:, 4:], library)).sum())
    assert all(absent == stats["scores"][n]["missing"] for n in FONTS)
    headers = ["net", "given", "seam", "line", "seamgiven", "linegiven"]
    exact = {}
    broad = {}
    for policy in ["rule", *headers]:
        data = old if policy == "rule" else control
        axes = np.column_stack([r[policy] == truth[:, 2] for r in data])
        exact[policy] = axes
        for rank in (
            ["overlap", "soft", "learned", "blend"]
            if policy == "rule"
            else ["hist", "soft", "learned", "blend"]
        ):
            label = policy + "_" + rank
            ids = np.stack([r[label] for r in data], axis=1)
            hit = ids == truth[:, None, 4:, None]
            exact[label] = axes & hit[:, :, :, 0].all(2)
            broad[label] = axes & hit.any(3).all(2)
    groups = studies(truth, lookup, labels, keys)
    details = {}
    for study, mask in groups.items():
        if not mask.any():
            continue

        def total(table, mask=mask):
            return {k: v[mask].sum(0).tolist() for k, v in table.items()}

        details[study] = {
            "parents": int(mask.sum()),
            "threeCorrect": total(exact),
            "bothInOwnTop5WithAxis": total(broad),
            "paired": {
                a + ".." + b: pair(exact[a][mask], exact[b][mask], rng)
                for a, b in CHECKS
            },
        }
    return {
        "eligibleParents": len(truth),
        "missingChildrenCountedAsErrors": absent,
        "whole": {name: stats["scores"][name]["whole"] for name in FONTS},
        "groups": details,
    }


def build(path):
    e = np.load(HOME / "layout.npz")["entry"]
    lookup = np.zeros((int(e[:, 0].max()) + 1, e.shape[1]), dtype=e.dtype)
    lookup[e[:, 0]] = e
    lib = np.load(HOME / "dictionary.npz")["items"][:, 1]
    train = e[e[:, 6] == 0]
    keys = set(map(tuple, train[:, [2, 4, 5]]))
    labels = np.unique(np.load(HOME / "learn.npz")["c"])
    rng = np.random.default_rng(6649)
    r = {
        "fonts": FONTS,
        "groups": {},
        "seed": 6649,
        "parentBootstrap": 4000,
        "library": len(lib),
        "labels": len(set(lib)),
        "layoutTraining": len(train),
        "models": {
            s: hash_of(HOME / s / "model.safetensors") for s in ("model", "split")
        },
        "scope": "Two-part programs only. Both ordered Unicode stems plus axis required. Variant suffix ignored. Given uses true axis. A stem without a paired training view may have instance-only augmentation or occur in another layout. Top 5 is per child, not per pair.",
    }
    for g in SETS:
        r["groups"][g] = result(g, lib, lookup, labels, keys, rng)
        for k, x in r["groups"][g]["groups"].items():
            y = x["threeCorrect"]
            print(
                g,
                k,
                x["parents"],
                y["seam_hist"],
                y["net_hist"],
                y["net_learned"],
                y["net_blend"],
                flush=True,
            )
    path.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    build(p.parse_args().out)

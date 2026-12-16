"""Inspect all three proofs independently of the placement objective.

A gap in a KAGE program is a reference for preservation, not a description
of human intent. Compare paired results, including contact lost on roots
that had contact. Exclude unusable programs symmetrically and show the count.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import hash_of

from .transfer import check, codes, names

STYLES = ("mincho", "finished", "gothic")
FLAGS = ("near", "overlap", "outside", "hidden")
METHODS = ("source", "control", "batch", "spaced", "final")


def load(path, letters):
    data = [json.loads(t) for t in path.read_text().splitlines()]
    check([v["code"] for v in data] == list(letters), "order of review rows")
    valid = np.array([v["review"] is not None for v in data])
    values = np.zeros((len(letters), len(STYLES), len(FLAGS)), dtype=bool)
    for k, row in enumerate(data):
        if valid[k]:
            check(len(row["review"]) == 3, "three styles required")
            for i, review in enumerate(row["review"]):
                check(
                    bool(review["near"])
                    == bool(review["adjacent"] + review["overlap"]),
                    "distance marker",
                )
                values[k, i] = [bool(review[key]) for key in FLAGS]
    return valid, values


def counts(masks):
    out = {}
    for j, flag in enumerate(FLAGS):
        group = {k: v[:, :, j] for k, v in masks.items()}
        source = group["source"]
        out[flag] = {}
        for k, x in group.items():
            # For example one new Gothic contact counts even if Mincho is
            # touching in the source. Count at most once per glyph here.
            out[flag][k] = {
                **{style: int(x[:, i].sum()) for i, style in enumerate(STYLES)},
                "any": int(x.any(1).sum()),
                "added": int((x & ~source).any(1).sum()),
                "lost": int((source & ~x).any(1).sum()),
                "onClear": int((x.any(1) & ~source.any(1)).sum()),
                "allLost": int((~x.any(1) & source.any(1)).sum()),
            }
    return out


def delta(masks):
    # Paired bootstrap of parents. Use value frequencies to avoid large
    # matrices. The unit is one glyph flagged in one or several styles.
    rng = np.random.default_rng(377)
    ref = masks["source"]

    def compare(a, b):
        diff = b.astype(int) - a.astype(int)
        freq = np.bincount(diff + 1, minlength=3)
        samples = rng.multinomial(len(a), freq / len(a), size=4000)
        ci = np.quantile((samples[:, 2] - samples[:, 0]) / len(a), [0.025, 0.975])
        return {
            "before": int(a.sum()),
            "after": int(b.sum()),
            "removed": int(freq[0]),
            "appeared": int(freq[2]),
            "change": float(diff.mean()),
            "interval95": ci.tolist(),
        }

    out = {}
    cases = [("batch", k) for k in ("spaced", "final", "adaptive") if k in masks]
    if "adaptive" in masks:
        cases.append(("final", "adaptive"))
    for before, method in cases:
        x, y = masks[before], masks[method]
        out[method if before == "batch" else "guardedToAdaptive"] = {
            "newContact": compare(
                *[((v[:, :, 0] & ~ref[:, :, 0]).any(1)) for v in (x, y)]
            ),
            "lostContact": compare(
                *[((ref[:, :, 0] & ~v[:, :, 0]).any(1)) for v in (x, y)]
            ),
            "anyMismatch": compare(
                *[(v[:, :, 0] != ref[:, :, 0]).any(1) for v in (x, y)]
            ),
            "outside": compare(*[v[:, :, 2].any(1) for v in (x, y)]),
        }
    return out


def run(directory, suite, with_contact=False):
    folder = directory / suite
    letters, truth = names(suite)
    methods = {}
    valid = {}
    inputs = {}
    exact = None
    proposals = None
    for k in (*METHODS, *(("adaptive",) if with_contact else ())):
        src = folder / (k + ".inspection")
        ok, v = load(src, letters)
        valid[k] = ok
        methods[k] = v
        inputs[k] = {"probes": hash_of(src), "available": int(ok.sum())}
        if k == "source":
            check(ok.all(), "reference failed")
            continue
        program = folder / (k + ".jsonl")
        inputs[k]["programs"] = hash_of(program)
        seq = []
        with program.open() as f:
            for code, r, good in zip(letters, map(json.loads, f), ok, strict=True):
                check(
                    r["omit"] == code and (("error" not in r) == good),
                    "candidate mismatch",
                )
                seq.append(codes(r["trials"][0]["draft"]) if good else None)
        if k == "batch":
            proposals = seq
            exact = np.array([x == y for x, y in zip(seq, truth, strict=True)])
        elif k != "control":
            check(seq == proposals, "placement changed component identities")
    common = np.logical_and.reduce(list(valid.values()))
    out = {
        "suite": suite,
        "total": len(letters),
        "inputs": inputs,
        "common": int(common.sum()),
        "seed": 377,
        "pairedResamples": 4000,
        "scope": "192px at alpha >= 128, 8-neighbour or shared pixel for near, vector bounds for outside. Added and lost: any style compared to that same style in the original KAGE. Contacts can be intentional. Exact names conditioned on batch, independent of placement. Change is after minus before.",
    }
    for key, allowed in [("matched", common), ("exact", common & exact)]:
        m = {k: v[allowed] for k, v in methods.items()}
        out[key] = {"n": int(allowed.sum()), "flags": counts(m), "paired": delta(m)}
    (folder / "air.json").write_text(json.dumps(out, indent=1) + "\n")
    for key in ["matched", "exact"]:
        print(
            key,
            out[key]["n"],
            {
                k: [v["any"], v["added"], v["lost"]]
                for k, v in out[key]["flags"]["near"].items()
            },
        )
        print("outside", {k: v["any"] for k, v in out[key]["flags"]["outside"].items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("suite", choices=("test", "extra"))
    parser.add_argument("--adaptive", action="store_true")
    args = parser.parse_args()
    run(args.directory, args.suite, args.adaptive)

"""Measure both layout recovery and cross-style replay of the offline reader.

The control uses the same neural split, quantized dictionary of variants
and rendering budget. It ranks by the geometric fit plus image embedding.
The treatment uses the learned role model and retains its proposed pair.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import hash_of

from .compositor import printed
from .transfer import check, codes, contrast, keys, names, scoring


def replay(out, group, method, letters, truth, refs):
    path = out / group
    batch = path / (method + ".jsonl")
    images = path / (method + ".bin")
    pixels = np.memmap(images, dtype="uint8", mode="r").reshape(-1, 2, 128, 128)
    summary = []
    matched = 0
    with batch.open() as f:
        for i, (cp, target, row, ink) in enumerate(
            zip(letters, truth, map(json.loads, f), pixels, strict=True)
        ):
            check(row["omit"] == cp, "unmatched exclusion")
            available = "error" not in row
            trials = row["trials"] if available else []
            if available:
                check(len(trials) > 0, "missing candidates")
                for t in trials:
                    check(
                        len(t["draft"]["parts"]) == 2
                        and not any(ord(c) == cp for c in keys(codes(t["draft"]))[1:])
                        and t["kage"]
                        == "$".join(
                            "99:0:0:" + ":".join(map(str, p["rect"])) + ":" + p["name"]
                            for p in t["draft"]["parts"]
                        ),
                        "bad candidate",
                    )
            else:
                check(not ink.any(), "unexpected image")
            proposals = [codes(t["draft"]) for t in trials]
            best = proposals[0] if proposals else ("--", "", "")
            hit = {
                "offered": available,
                "both": available and keys(best) == keys(target),
                "bothOrRunner": any(keys(x) == keys(target) for x in proposals[:2]),
                "any": any(keys(x) == keys(target) for x in proposals),
                "exactVariants": best == target,
                "unversioned": best == tuple(x.split("@")[0] for x in target),
                "exactTop8": target in proposals,
                "bestOf8": max([r["fitted"]["iou"] for r in trials], default=0.0),
            }
            for j, key in enumerate(["shippori", "sans"]):
                for name, value in scoring(refs[j][i], ink[j]).items():
                    hit[key + "." + name] = value
            if available:
                check(
                    abs(hit["shippori.iou128"] - trials[0]["fitted"]["iou"]) < 1e-7,
                    "replay drift",
                )
                matched += trials[0]["draft"]["id"].endswith("-000")
            summary.append(hit)
    fields = {k: np.array([v[k] for v in summary]) for k in summary[0]}
    np.savez_compressed(path / (method + ".npz"), codes=letters, **fields)
    print(
        method,
        len(summary),
        matched,
        int(fields["both"].sum()),
        int(fields["exactVariants"].sum()),
        float(fields["shippori.iou128"].mean()),
        float(fields["sans.iou128"].mean()),
    )
    return fields, {
        "programs": hash_of(batch),
        "replay": hash_of(images),
        "keptFirstPair": matched,
    }


def run(out, group, spacing=False, guard=False, adaptive=False):
    letters, truth = names(group)
    refs = [printed(letters, k) for k in ("shippori", "sans")]
    check(
        (out.parent / "reader" / group / "ink.bin").read_bytes() == refs[0].tobytes(),
        "different print",
    )
    meta = json.loads((out / "parts.json").read_bytes())
    model = json.loads((out / "order.json").read_bytes())
    check(
        model["library"] == meta["compressedSha256"] == hash_of(out / "parts.gz"),
        "wrong component library",
    )
    trials = []
    summary = {}
    methods = ["control", "batch"]
    if spacing or guard or adaptive:
        methods = [
            "batch",
            "adaptive" if adaptive else ("final" if guard else "spaced"),
        ]
    for method in methods:
        observations, summary[method] = replay(out, group, method, letters, truth, refs)
        trials.append(observations)
    report = {
        "total": len(letters),
        "suite": group,
        "library": meta,
        "models": hash_of(out / "order.json"),
        "parentBootstrap": 4000,
        "seed": 377,
        "readouts": summary,
        "comparison": contrast(*trials, np.random.default_rng(377)),
        "scope": "Same quantized image networks, candidates per slot and fitting budget. First pair saved by a model fitted on other characters vs image-driven choice. The structural target is an explicit KAGE root. A matching name does not guarantee a matching design.",
    }
    if spacing or guard or adaptive:
        for key in ["both", "exactVariants", "unversioned", "any"]:
            check(
                np.array_equal(trials[0][key], trials[1][key]),
                "unexpected change of names",
            )
        report["scope"] = (
            "Same proposed names in the same order. Reopen placement of the first pair with a cost for ink contact. More renders than the baseline."
        )
    if guard or adaptive:
        report["scope"] += (
            " Includes cross-component ink contact in Gothic and ink at the frame edge."
        )
    name = "guarded.json" if guard else ("spacing.json" if spacing else "report.json")
    if adaptive:
        name = "adaptive.json"
        report["contactModel"] = hash_of(out / "both-linear.json")
        report["scope"] += (
            " Predicted contact at least 0.5 reduces the contact penalty to one eighth. Ink outside the em is penalized independently."
        )
    (out / group / name).write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("group", choices=["test", "extra"])
    group = p.add_mutually_exclusive_group()
    group.add_argument("--spacing", action="store_true")
    group.add_argument("--guard", action="store_true")
    group.add_argument("--adaptive", action="store_true")
    a = p.parse_args()
    run(a.out, a.group, a.spacing, a.guard, a.adaptive)

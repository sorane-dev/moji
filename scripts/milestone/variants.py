"""Measure signed ink differences for every IVS and its corresponding base."""

import csv
import json
import sys
from pathlib import Path

import numpy as np


def overlap(base, variant):
    # Retain added and removed ink separately. A reversal is not agreement.
    want = variant[0].astype(np.int8) - base[0]
    result = {}
    for method, a, b in zip(
        ("primary", "standard", "brush", "selected"), base, variant
    ):
        delta = b.astype(np.int8) - a
        union = np.count_nonzero((want != 0) | (delta != 0))
        result[method + "_diff"] = int(np.count_nonzero(delta))
        result[method + "_signed"] = (
            float(np.count_nonzero((want == delta) & (want != 0)) / union)
            if union
            else None
        )
    return result


def run(root):
    need = set()
    pairs = []
    mapping = {}
    for path in sorted((root / "chunks").glob("*.json")):
        for j, r in enumerate(json.loads(path.read_text())):
            if r["src"] != "0":
                continue
            cp = r["cp"]
            mapping[cp] = (int(path.stem) * 256 + j, r["kage"])
            if "_" in cp:
                parent = cp.split("_")[0]
                pairs.append((cp, parent))
                need.update([cp, parent])
    indices = {mapping[c][0]: c for c in need}
    ink = {}
    for n in sorted({i // 256 for i in indices}):
        masks = [
            np.memmap(
                root / "renders" / f"{n:03}-{k}.bin", mode="r", dtype=np.uint8
            ).reshape(-1, 65536)
            for k in ("primary", "standard", "fitted")
        ]
        masks.append(
            np.memmap(
                root / "scores" / f"{n:03}.bin", mode="r", dtype=np.uint8
            ).reshape(-1, 65536)
        )
        for j in range(len(masks[0])):
            if c := indices.get(n * 256 + j):
                ink[c] = np.packbits(np.stack([a[j] >= 128 for a in masks]), axis=1)
    output = []
    for cp, parent in pairs:
        m = overlap(*[np.unpackbits(ink[k], axis=1).astype(bool) for k in (parent, cp)])
        output.append(
            {"cp": cp, "kage": mapping[cp][1], "base": mapping[parent][1], **m}
        )
    assert len(output) == 6236
    with (root / "site/variants.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=output[0].keys())
        w.writeheader()
        w.writerows(output)
    for mode in ("primary", "standard", "brush", "selected"):
        print(
            mode,
            "identical",
            sum(r[mode + "_diff"] == 0 for r in output),
            "mean signed",
            np.mean([r[mode + "_signed"] for r in output if r["primary_diff"]]),
        )
    print(
        "new collapses",
        sum(
            not r["selected_diff"] and r["standard_diff"] > 0 and r["primary_diff"] > 0
            for r in output
        ),
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))

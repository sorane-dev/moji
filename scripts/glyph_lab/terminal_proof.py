"""Independent local reference evidence and conservative multistyle screening.

The high score of an MJ endpoint classifier alone is never an approval. Keep
every intervention, including rejected ones, separate from the original. The
screen compares actual GJ font renderings in four style conditions.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from highres import ACGJM
from metrics import save_json
from peer_study import peer_results
from prepare import CATALOG, ROOT, digest
from quality import SIZES
from scale_data import teach
from style_review import AUDITOR, audit
from terminal_data import NAMES, TYPES, alternatives, dataset, source

CHUNK = 120


def agreement(views, data):
    if len(views) != len(data) or views.shape[1:] != (8, 48, 48):
        raise ValueError("unaligned endpoint crops")
    result = np.zeros((len(views), 2))
    for i in range(0, len(data), CHUNK):
        sl = slice(i, i + CHUNK)
        for j, k in enumerate((0, 4)):
            a, b, guide = (views[sl, k + y].astype(np.int16) for y in (0, 1, 3))
            change = (np.abs(a - guide) - np.abs(b - guide)).sum((1, 2))
            size = np.abs(a - b).sum((1, 2))
            result[sl, j] = (1 - 2 * data[sl, 3]) * change / np.maximum(size, 1)
    return result


def hashes(root, key):
    return {
        "audit": digest(AUDITOR),
        "catalog": digest(CATALOG),
        "clf": digest(root / f"terminals/{key}/peers.json"),
        "data": digest(root / "terminals/gj/data.json"),
        "reference": digest(ACGJM),
        "styles": [
            digest(ROOT / f"presets/{x}.json")
            for x in ("mincho-v10-bunsen", "gothic-v7-bunsen")
        ],
    }


def inspect(root, key):
    start = monotonic()
    rows, programs, deps, font = source(root, "gj")
    views, info, valid, _ = dataset(root, "gj")
    summary, _, confidence, flags = peer_results(root, key)
    if np.any(flags & ~valid) or int(flags.sum()) != summary["alerts"]:
        raise ValueError("invalid model shortlist")
    evidence = agreement(views, info)
    qualified = np.flatnonzero(flags & (evidence.min(1) > 0))
    reports = []
    for lo in range(0, len(qualified), CHUNK):
        idx = qualified[lo : lo + CHUNK]
        pairs = []
        details = []
        labels = []
        for j in idx:
            i, k, op, tag = map(int, info[j, :4])
            line = programs[i]
            choices = alternatives(line, k)
            if choices[tag] != line:
                raise ValueError(
                    "unchanged endpoint does not reproduce the observation"
                )
            proposal = choices[1 - tag]
            pairs.append([line, proposal])
            labels.append(rows[i])
            details.append(
                {
                    "id": rows[i]["id"],
                    "trial": int(j),
                    "master": i,
                    "pen": k,
                    "operator": NAMES[op],
                    "cursive": rows[i]["cursive"],
                    "from": tag * TYPES[op],
                    "to": (1 - tag) * TYPES[op],
                    "prior": line.split("$")[k],
                    "new": proposal.split("$")[k],
                    "evidence": evidence[j].tolist(),
                    "score": float(abs(confidence[j])),
                }
            )
        teacher = Master(font, labels)
        guide = {s: teach(teacher, s) for s in SIZES}
        results = audit(pairs, deps, guide)
        reports.extend({**d, **r} for d, r in zip(details, results, strict=True))
        print(
            key,
            len(reports),
            len(qualified),
            sum(r["safe"] for r in reports),
            round(monotonic() - start, 1),
            flush=True,
        )
    counts = Counter(
        name
        for row in reports
        for name in ("grammar", "stable", "pixels", "loss", "safe")
        if row[name]
    )
    info = {
        "config": hashes(root, key),
        "model": key,
        "all": int(flags.sum()),
        "positive": len(qualified),
        "counts": dict(counts),
        "rows": reports,
        "stable_glyphs": len({r["id"] for r in reports if r["safe"]}),
    }
    save_json(root / f"terminals/{key}/safeguards.json", info)
    print(key, info["stable_glyphs"], dict(counts), flush=True)


def records(root, key):
    table = read(root / f"terminals/{key}/safeguards.json")
    if table["config"] != hashes(root, key) or table["model"] != key:
        raise ValueError("changed endpoint checks")
    return table


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "keys", nargs="+", choices=("trees", "paired", "context", "guide", "second")
    )
    a = p.parse_args()
    for k in a.keys:
        inspect(a.root, k)

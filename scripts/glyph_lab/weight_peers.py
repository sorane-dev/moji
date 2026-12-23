"""Counterfactual width labels on independent GJ definitions.

Only the calibration subset of the existing GJ controls can train a ranker.
The 2,709 study programs are never used as labels. Oracle labels come from
three separate 4-bit quality reports, not the two CFF inputs to the ranker.
"""

import argparse
import gzip
import json
import os
import subprocess
from pathlib import Path
from time import monotonic

import numpy as np
from catalogue_quality import TOOL, config, differences
from comparison import read
from fontTools.ttLib import TTFont
from highres import ACGJM
from metrics import save_json
from peer_data import load
from prepare import digest
from weight_trials import GROUP, replace, toggle

SEED = 73097
HOLD = 4
STEP = 220
PHASES = ("fit", "cal", "test")


def partition(r):
    if r["partition"] == "test":
        return "test"
    if r["partition"] != "cal":
        raise ValueError("unexpected peer assignment")
    return "cal" if int(r["id"][2:]) % 20 == 0 else "fit"


def population(root):
    records = load(root)
    with TTFont(ACGJM, lazy=True) as font:
        cmap = {v: k for k, v in font.getBestCmap().items()}
    return [
        {
            "id": r["id"],
            "kage": r["kage"],
            "cp": cmap[r["id"]],
            "partition": partition(r),
        }
        for r in records
        if not r["cursive"]
    ]


def selection(row):
    eligible = [k for k, p in enumerate(row["kage"].split("$")) if toggle(p)]
    if row["partition"] == "test" and len(eligible) > HOLD:
        rng = np.random.default_rng(int(row["id"][2:]) + SEED)
        return sorted(rng.choice(eligible, HOLD, replace=False).tolist())
    return eligible


def settings(root):
    return {
        "peers": digest(root / "peer/manifest.json"),
        "control": config(),
        "step": STEP,
        "seed": SEED,
        "limit": HOLD,
        "partitions": list(PHASES),
    }


def execute(rows):
    payload = [
        {
            "figure_name": name.upper(),
            "glyphwiki_name": "jgj-" + name[2:],
            "provisional_codepoint_hex": f"U+{cp:X}",
            "kage": line,
        }
        for name, cp, line in rows
    ]
    doc = json.loads(
        subprocess.check_output(
            [TOOL, "--font", ACGJM],
            input=json.dumps({"items": payload, "dependencies": {}}).encode(),
            env={**os.environ, "RAYON_NUM_THREADS": "2"},
        )
    )
    if [
        (v["id"], int(v["codepoint"].removeprefix("U+"), 16), v["program"])
        for v in doc["rows"]
    ] != rows:
        raise ValueError("mismatched controls")
    return doc["rows"]


def labels(block):
    rows = []
    spans = []
    for item in block:
        name, cp, line = item["id"], item["cp"], item["kage"]
        keys = selection(item)
        spans.append((len(rows), keys))
        rows.append((name, cp, line))
        rows.extend((name, cp, replace(line, k)) for k in keys)
    results = execute(rows)
    return [
        {
            "id": r["id"],
            "partition": r["partition"],
            "pen": k,
            "change": differences(results[offset], results[offset + 1 + i]),
        }
        for (offset, keys), r in zip(spans, block, strict=True)
        for i, k in enumerate(keys)
    ]


def blocks(root, create=False):
    start = monotonic()
    peer = population(root)
    dest = root / GROUP / "peer"
    dest.mkdir(parents=True, exist_ok=True)
    info = settings(root)
    total = 0
    for j in range(0, len(peer), STEP):
        block = peer[j : j + STEP]
        p = dest / f"{j:05d}.gz"
        index = p.with_suffix(".json")
        if create and not index.exists():
            tmp = p.with_suffix(".tmp")
            with gzip.open(tmp, "wt", compresslevel=2) as h:
                json.dump(labels(block), h, allow_nan=False)
            tmp.replace(p)
            save_json(index, {"start": j, "config": info, "data": digest(p)})
        if read(index) != {"start": j, "config": info, "data": digest(p)}:
            raise ValueError("invalid peer trial record")
        with gzip.open(p, "rt") as h:
            data = json.load(h)
        if [(v["id"], v["partition"], v["pen"]) for v in data] != [
            (r["id"], r["partition"], k) for r in block for k in selection(r)
        ]:
            raise ValueError("changed trial assignment")
        total += len(data)
        if create:
            print(j, len(peer), total, round(monotonic() - start, 1), flush=True)
        yield data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    for _ in blocks(p.parse_args().root, True):
        pass

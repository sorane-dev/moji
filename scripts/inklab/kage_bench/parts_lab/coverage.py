"""What can an editor actually ask for? No recognition model is scored.

Run the Rust checker twice on labelled components *after* prediction.
The input is a pair of human-supplied names and the intended layout.
For drawing we always use fixed, equally divided placement rectangles.
"""

import argparse
import gzip
import json
import subprocess
from collections import Counter
from pathlib import Path

from sources import hash_of

from . import HOME
from .transfer import check
from .triage import expected


def inspect(path, exe, requests):
    meta = json.loads((path / "parts.json").read_bytes())
    db = path / "parts.gz"
    check(hash_of(db) == meta["compressedSha256"], "unknown library")
    raw = gzip.decompress(db.read_bytes())
    names = json.loads(raw[raw.index(b'{"definitions":') :])
    keys = {n for n, *_ in names["keys"]} | {n for n, _ in names.get("extras", [])}
    check(len(keys) == meta["parts"] + meta.get("extras", 0), "wrong count")
    text = "".join(json.dumps(record) + "\n" for record in requests)
    job = subprocess.run(
        [exe, db], input=text, capture_output=True, text=True, check=False
    )
    check(not job.returncode, job.stderr[-500:])
    row = Counter()
    scores = []
    for (u, _, pair), line in zip(requests, job.stdout.splitlines(), strict=True):
        outcome = json.loads(line)
        flags = outcome["found"]
        check(
            outcome["code"] == u
            and len(flags) == 2
            and (all(flags) or not outcome["printed"]),
            "wrong row",
        )
        for ok, s in zip(flags, pair, strict=True):
            check(not ok or s in keys, "unknown name")
            row["sidesDrawn"] += int(ok)
            row["sidesListed"] += s in keys
            if "@" in s:
                row["sideWithPin"] += 1
                row["pinsDrawn"] += int(ok)
        row["rows"] += 1
        row["bothListed"] += all(n in keys for n in pair)
        row["bothFound"] += all(flags)
        row["printed"] += outcome["printed"]
        scores.append(outcome["printed"])
    return dict(row), scores


def run(exe, folder, output, groups):
    tables = [folder.parent / "forms", folder]
    result = {
        "layout": "equal",
        "libraries": [hash_of(d / "parts.gz") for d in tables],
        "scores": {},
    }
    for group in groups:
        truth = list(expected(group))
        (before, a), (after, b) = [inspect(d, exe, truth) for d in tables]
        successes = sum(not x and y for x, y in zip(a, b, strict=True))
        losses = sum(x and not y for x, y in zip(a, b, strict=True))
        check(losses == 0, "lost a previously printable pair")
        result["scores"][group] = {
            "before": before,
            "after": after,
            "gained": successes,
            "lost": losses,
        }
        print(group, before, after, successes, flush=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("executable", type=Path)
    p.add_argument(
        "--groups",
        nargs="+",
        choices=("test", "val", "extra", "learn"),
        default=["test", "extra", "val"],
    )
    p.add_argument("--out", type=Path, default=HOME.parent / "regional/coverage.json")
    a = p.parse_args()
    run(a.executable, HOME.parent / "regional", a.out, a.groups)

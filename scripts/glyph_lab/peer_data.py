"""Independent controls from existing GJ programs, excluding the candidate set.

Expand references with the repository expander, then compare program signatures
independently of stroke order. Keep evaluation labels separate from the images.
Whole programs are disjoint; components can still be shared with MJ.
"""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

from comparison import read
from fidelity import Master
from highres import ACGJM
from metrics import save_json
from prepare import CATALOG, RECORDED, ROOT, SOURCES, VISUAL, digest

DUMP = SOURCES / "glyphwiki/dump_newest_only.txt"
EXE = ROOT / "target/release/examples/glyph_controls"
MJ = ("train", "validation", "test", "confirm", "reserve512")
KEY = "peer"


def fingerprint(program):
    return "$".join(sorted(program.split("$")))


def sources(root):
    return {
        str(p): digest(p)
        for p in (DUMP, EXE, CATALOG, ACGJM, *(root / f"{name}.json" for name in MJ))
    }


def prepare(root):
    p = root / KEY / "manifest.json"
    if p.exists():
        raise FileExistsError(p)
    existing = {i["figure_name"].lower() for i in read(CATALOG)["items"]}
    ids = {f"gj{i:06}" for i in range(1, 9421)}
    if not existing <= ids:
        raise ValueError("unexpected candidate range")
    controls = json.loads(
        subprocess.check_output([EXE, "--dump", DUMP, "--catalogue", CATALOG])
    )
    names = {r["id"] for r in controls}
    if len(names) != len(controls) or existing & names or not names <= ids:
        raise ValueError("invalid peer identities")
    blocked = {
        fingerprint(r["kage"]) for name in MJ for r in read(root / f"{name}.json")
    }
    seen = set()
    counts = Counter()
    rows = []
    for item in controls:
        sig = fingerprint(item["kage"])
        if sig in blocked:
            counts["mj"] += 1
            continue
        if sig in seen:
            counts["duplicate"] += 1
            continue
        seen.add(sig)
        i = int(item["id"][2:])
        item["cursive"] = i in RECORDED | VISUAL
        # Reserve approximately 1/5th of the masters for calibration. Never
        # use a different stroke of an evaluation master for that purpose.
        item["partition"] = "cal" if i % 5 == 0 else "test"
        counts[item["partition"]] += 1
        rows.append(item)
    master = Master(ACGJM, rows)
    if len(set(master.gids)) != len(rows):
        raise ValueError("aliased post name")
    p.parent.mkdir(exist_ok=True)
    save_json(
        p,
        {
            "rows": rows,
            "sources": sources(root),
            "counts": dict(counts),
            "missing": sorted(ids - existing - names),
            "expanded": len(controls),
        },
    )
    print("peer controls", len(controls), counts, flush=True)


def load(root):
    data = read(root / KEY / "manifest.json")
    if sources(root) != data["sources"]:
        raise ValueError("changed GJ controls")
    return data["rows"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    prepare(p.parse_args().root)

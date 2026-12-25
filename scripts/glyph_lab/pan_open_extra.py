"""Resolve matches rejected only because another *volume* aliases a Noto GID.

The EX policy uses global uniqueness, which rejects every such Noto glyph.
Retain unconditional exclusion for any ambiguous match *inside* MJ.
Never use the reference-only trial, its measurements or IPA glyph IDs.
"""

import argparse
from collections import Counter
from pathlib import Path

from fontTools.ttLib import TTFont
from pan_open import CANDIDATE, faces, select, verified
from pan_plan import digest, reach, read, store
from pan_shapes import WIDTH, chunk_read, chunk_write, make

EXTRA = "exclusive"
CAMERA = "exclusive-camera"


def resolve(root, plan):
    if plan.get("edition") != CANDIDATE:
        raise ValueError("expected the mixed edition")
    files = verified(root)
    with TTFont(files["serif"], lazy=True) as vf:
        cmap = reach(vf)
    rows = plan["rows"]
    codes = [list(map(tuple, row["codes"])) for row in rows]
    usage = Counter(cmap[q] for seqs in codes for q in seqs if q in cmap)
    resolved = select(codes, cmap, usage)
    more = []
    for before, after in zip(rows, resolved, strict=True):
        if before["source"] == after["source"]:
            if before["ref"] != after["ref"]:
                raise ValueError("the underlying reference has changed")
            continue
        if (before["source"], before["reason"], after["source"]) != ("release", "shared_target", "serif"):
            raise ValueError("unexpected change in eligibility")
        more.append(after)
    refs = [q["ref"] for q in resolved if q["source"] == "serif"]
    # Recheck that no supplementary-volume target is eligible: any of
    # these matching IDs occurs at least once in MJ and once outside.
    with TTFont(files["release"], fontNumber=2, lazy=True) as old:
        elsewhere = {cmap[q] for q in reach(old) if q in cmap}
    if len(set(refs)) != len(refs) or not more or any(r["ref"] not in elsewhere for r in more):
        raise ValueError("cross-volume check failed")
    return more


def effective(root, plan, edits):
    if not {EXTRA, "separated"}.intersection(edits):
        return plan["rows"]
    entries = list(plan["rows"])
    new = resolve(root, plan)
    for row in new:
        entries[row["gid"]] = row
    if "separated" in edits:
        directory = root / "pan/Mincho/MJ"
        config = read(directory / "separated/index.json")["config"]
        report = directory / "variant-camera/report.json"
        if config["report"] != digest(report) or config["reverted"] != read(report)["changes"]:
            raise ValueError("unexpected variant repair")
        for gid in config["reverted"]:
            if entries[gid]["source"] != "serif":
                raise ValueError("invalid source replacement")
            entries[gid] = dict(entries[gid], source="release", ref=gid, reason="variant")
    return entries


def camera(root):
    path = root / "pan/plan-MJ.json"
    more = resolve(root, read(path))
    folder = root / "pan/Mincho/MJ" / CAMERA
    folder.mkdir(exist_ok=True, parents=True)
    source = verified(root)["serif"]
    font = faces(source, "Mincho")[400]
    meta = dict(plan=digest(path), source=digest(source), policy=EXTRA)
    for i in range(0, len(more), WIDTH):
        items = more[i : i + WIDTH]
        path = folder / f"{i:05}.json.gz"
        if not path.exists():
            rows = make(items, {"serif": font}, "Mincho", "EX")
            for row in rows:
                if row["kind"] != "bitmap":
                    raise ValueError("missing trace")
                row["kind"] = "serif"
            chunk_write(path, meta, rows)
        data = chunk_read(path)
        if data["config"] != meta or [x["gid"] for x in items] != [x["gid"] for x in data["rows"]]:
            raise ValueError("incomplete camera block")
        print("additional MJ", i, len(items), flush=True)
    store(folder / "sources.json", dict(meta=meta, items=more))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    camera(parser.parse_args().root)

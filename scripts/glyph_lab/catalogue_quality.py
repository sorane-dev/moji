"""Audit private GJ programmes against the published 4-bit Mincho-v6 target.

The output contains observations, never reviewer decisions. Check that the
exact historical scores can be reproduced on the unmodified catalogue, then
re-evaluate v10 and Gothic v7 separately. The intrinsic audit receives only
the requested GJ identities, without character backfill from dependencies.
"""

import argparse
import json
import os
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np
from comparison import read
from fontTools.ttLib import TTFont
from highres import ACGJM
from metrics import save_json
from prepare import CATALOG, RECORDED, ROOT, VISUAL, digest

TOOL = ROOT / "target/release/examples/glyph_review"
BASE = "catalogue/baseline"
FACES = ("legacy", "mincho", "gothic")
TYPES = ("missing_marks", "new_counters", "opened_counters")
LINKS = ("breaks", "joins")
NATURAL = (
    "p0_count",
    "p1_count",
    "tilted_stems",
    "tiny_line_stubs",
    "unconnected_vert_tops",
    "unnecessary_flatten",
    "micro_patches",
    "buried_patches",
)
FIELDS = ("figure_name", "glyphwiki_name", "provisional_codepoint_hex", "kage")


def identity():
    raw = read(CATALOG)
    items = {r["figure_name"].lower(): r for r in raw["items"]}
    if (
        len(items) != len(raw["items"])
        or len(items) != 2709
        or raw["evaluation"]["preset_sha256"] != digest(ROOT / "presets/mincho-v6.json")
    ):
        raise ValueError("changed historical catalogue")
    with TTFont(ACGJM, lazy=True) as t:
        cmap = t.getBestCmap()
        if any(
            cmap.get(int(r["provisional_codepoint_hex"].removeprefix("U+"), 16)) != name
            for name, r in items.items()
        ):
            raise ValueError("reference identity changed")
    return items, raw["dependencies"]


def config():
    return {
        "catalogue": digest(CATALOG),
        "reference": digest(ACGJM),
        "tool": digest(TOOL),
        "presets": {
            k: digest(ROOT / f"presets/{k}.json")
            for k in ("mincho-v6", "mincho-v10-bunsen", "gothic-v7-bunsen")
        },
        "cursive": sorted(RECORDED | VISUAL),
    }


def validate(data, items):
    names = set()
    for r in data["rows"]:
        name = r["id"]
        item = items[name]
        q = item["quality"]
        if (
            name in names
            or r["program"] != item["kage"]
            or r["codepoint"] != item["provisional_codepoint_hex"]
            or any(
                r["legacy"][k] != q[k]
                for k in ("iou", "status", "topology", "connectivity", "naturalness")
            )
        ):
            raise ValueError(f"failed to reproduce release scores for {name}")
        names.add(name)
    if names != set(items) or any(
        data["intrinsic"][k]["target_count"] != len(items) for k in FACES[1:]
    ):
        raise ValueError("wrong baseline cohort")


def execute(lines, deps=None, *, intrinsic=False):
    items, parts = identity()
    inputs = [{**{k: items[name][k] for k in FIELDS}, "kage": p} for name, p in lines]
    cmd = [TOOL, "--font", ACGJM]
    if intrinsic:
        cmd.append("--intrinsic")
    data = {"items": inputs, "dependencies": parts if deps is None else deps}
    output = json.loads(
        subprocess.check_output(
            cmd,
            input=json.dumps(data).encode(),
            env={**os.environ, "RAYON_NUM_THREADS": "3"},
        )
    )
    if [(r["id"], r["program"]) for r in output["rows"]] != lines:
        raise ValueError("changed evaluation order")
    return output


def baseline(root):
    p = root / BASE
    result = read(p / "report.json")
    doc = read(p / "identity.json")
    if doc != {"data": digest(p / "report.json"), "inputs": config()}:
        raise ValueError("stale published metrics")
    validate(result, identity()[0])
    return result


def counts(rows, face):
    values = [r[face] for r in rows]
    return {
        "n": len(rows),
        "iou": float(np.mean([v["iou"] for v in values])),
        "status": dict(Counter(v["status"] for v in values)),
        **{
            k: sum(q[t][k] for q in values)
            for t, keys in (
                ("topology", TYPES),
                ("connectivity", LINKS),
                ("naturalness", NATURAL),
            )
            for k in keys
        },
        "with_component": sum(v["component_count"] > 0 for v in values),
        "components": sum(v["component_count"] for v in values),
        "direct_strokes": sum(v["stroke_count"] for v in values),
    }


def aggregate(doc):
    result = {
        "axes": {
            k: {
                "overall": v["overall_score"],
                "scores": {a["id"]: a["score"] for a in v["axes"]},
            }
            for k, v in doc["intrinsic"].items()
        }
    }
    for label, group in (("all", None), ("regular", False), ("cursive", True)):
        rows = [
            r
            for r in doc["rows"]
            if group is None or (int(r["id"][2:]) in RECORDED | VISUAL) == group
        ]
        result[label] = {f: counts(rows, f) for f in FACES}
    return result


def create(root):
    p = root / BASE
    p.mkdir(parents=True, exist_ok=True)
    items, _ = identity()
    file = p / "report.json"
    if not file.exists():
        save_json(
            file, execute([(k, v["kage"]) for k, v in items.items()], intrinsic=True)
        )
    result = read(file)
    validate(result, items)
    stats = aggregate(result)
    save_json(p / "summary.json", stats)
    save_json(p / "identity.json", {"data": digest(file), "inputs": config()})
    print("reproduced", stats["all"]["legacy"], flush=True)


def differences(a, b):
    if a["id"] != b["id"] or a["codepoint"] != b["codepoint"]:
        raise ValueError("glyph changed")
    out = {}
    for f in FACES:
        x, y = a[f], b[f]
        result = {
            "iou": y["iou"] - x["iou"],
            "before": x["status"],
            "after": y["status"],
        }
        for field, keys in (
            ("topology", TYPES),
            ("connectivity", LINKS),
            ("naturalness", NATURAL),
        ):
            for k in keys:
                result[k] = int(y[field][k]) - int(x[field][k])
        result["structural"] = all(result[k] <= 0 for k in (*TYPES, *LINKS))
        result["safe"] = (
            result["structural"]
            and y["naturalness"]["p0_count"] == 0
            and all(result[k] <= 0 for k in NATURAL)
        )
        out[f] = result
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    create(p.parse_args().root)

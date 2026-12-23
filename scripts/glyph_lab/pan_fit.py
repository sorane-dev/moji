"""Measure the final study font, recording the exact source and GID pairing."""

import argparse
import csv
import subprocess
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from pan_font import prefix
from pan_plan import digest, read, sources, store

EVALUATOR = Path(__file__).resolve().parents[2] / "target/release/examples/fit_gj"


def pairing(root, style, group, count, edits=()):
    plan = read(root / f"pan/plan-{group}.json")
    preview = root / "serve/fit-gap"
    if style == "Mincho":
        key = {"MJ": "0", "GJ": "1"}[group]
        entries = [
            row for row in plan["rows"][:count] if row["audit"] and (group != "GJ" or row["gid"] != 1)
        ]
        teacher = sources(root)[group.lower()]
        src = preview / "data"
        pairs = {e["ref"]: e for e in entries}
    else:
        key = "2"
        src = preview / "data-gothic"
        teacher = root / "originals/noto-sans-cjk-jp/NotoSansCJKjp-Regular.otf"
        records = read(root / "pan/gothic-targets.json")[group]
        from pan_targets import excluded

        avoid = excluded(root, group, edits)
        pairs = {
            x["ref"]: x for x in records if x["gid"] < count and x.get("audit") and x["gid"] not in avoid
        }
    with (src / "index.tsv").open(encoding="utf-8") as stream:
        base = {int(x["gid"]): x for x in csv.DictReader(stream, delimiter="\t") if x["src"] == key}
    selected = []
    for gid, row in sorted(pairs.items()):
        b = base[gid]
        name = b["ref_diff"] or b["kage"]
        if name.lower() != row["id"].lower():
            raise ValueError((name, row["id"]))
        selected.append(dict(gid=gid, generated=row["gid"], id=name, cp=b["cp"], prior=float(b["iou"])))
    if len(selected) != len(pairs) or not pairs:
        raise ValueError("empty or partial mapping")
    return src, teacher, selected


def review(root, style, group, sample, variable, no_sheets, *, label=None, reference_root=None):
    directory = root / "pan" / style
    folder = directory / ("smoke" if sample else "fonts")
    font = folder / (prefix(style, group) + ("-VF" if variable else "") + ".otf")
    info = read(font.with_suffix(".json"))
    if info["sha"] != digest(font) or info["sample"] != sample:
        raise ValueError("unverified proof")
    with TTFont(font, lazy=True) as f:
        if len(f.getGlyphOrder()) != info["count"]:
            raise ValueError("incorrect character count")
    if reference_root:
        # This operation is read-only w.r.t. the blended proof. Its output
        # belongs in the external evaluation tree and is never build input.
        source = read(reference_root / f"pan/plan-{group}.json")
        built = read(root / f"pan/plan-{group}.json")
        if info["plan"] != digest(root / f"pan/plan-{group}.json") or any(
            (a["gid"], a["codes"]) != (b["gid"], b["codes"])
            for a, b in zip(source["rows"], built["rows"], strict=True)
        ):
            raise ValueError("incompatible review mapping")
        directory = reference_root / "pan" / "comparison" / info["sha"][:12] / style
    src, teacher, pairs = pairing(reference_root or root, style, group, info["count"], info["edits"])
    dest = (
        directory
        / (label or ("sample-audit" if sample else "audit"))
        / (group + ("-VF" if variable else ""))
    )
    dest.mkdir(parents=True, exist_ok=True)
    store(dest / "pairs.json", pairs)
    args = [
        EVALUATOR,
        "--proof",
        font,
        "--reference",
        teacher,
        "--pairs",
        dest / "pairs.json",
        "--out",
        dest,
    ]
    if no_sheets:
        args.append("--no-sheets")
    subprocess.run(args, check=True)
    results = read(dest / "fit.json")["rows"]
    if [(r["gid"], r["id"], r["cp"]) for r in results] != [(r["gid"], r["id"], r["cp"]) for r in pairs]:
        raise ValueError("audit pairing lost")
    x = np.array([r["prior"] for r in pairs])
    y = np.array([r["fit"]["iou"] for r in results])
    if np.any(~np.isfinite(y)) or min(y) < 0 or max(y) > 1:
        raise ValueError("bad metric")
    # A preceding-em combining mark had a blank reference in the old
    # audit. Keep the measurement, exclude it from the *paired* comparison.
    paired = np.array([not r["fit"].get("preceding_em", False) for r in results])
    if not paired.any():
        raise ValueError("no comparable baseline")
    worst = np.argsort(y)[:32]
    fail = {
        str(s): sum(r["fit"][f"counters_gen_{s}"] != r["fit"][f"counters_ref_{s}"] for r in results)
        for s in (24, 128)
    }
    summary = dict(
        count=len(x),
        before=float(x[paired].mean()),
        after=float(y.mean()),
        min=float(y.min()),
        compared=int(paired.sum()),
        paired_after=float(y[paired].mean()),
        p01=float(np.quantile(y, 0.01)),
        higher=int(((y > x) & paired).sum()),
        lower=int(((y < x) & paired).sum()),
        gaps=fail,
        below_95=int((y < 0.95).sum()),
    )
    print(style, group, summary, flush=True)
    stamps = {
        p.name: digest(p)
        for p in (font, teacher, src / "index.tsv", dest / "pairs.json", dest / "fit.json", EVALUATOR)
    }
    doc = dict(
        stats=summary,
        sha256=stamps,
        images=not no_sheets,
        worst=[dict(pairs[i], iou=float(y[i])) for i in worst],
    )
    store(dest / "review.json", doc)
    return doc


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic"])
    p.add_argument("group", choices=["MJ", "GJ", "EX"])
    p.add_argument("--sample", action="store_true")
    p.add_argument("--variable", action="store_true")
    p.add_argument("--no-sheets", action="store_true")
    p.add_argument("--label")
    p.add_argument("--reference-root", type=Path)
    review(**vars(p.parse_args()))

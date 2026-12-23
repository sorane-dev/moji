"""Challenge difficult grid-aligned glyphs using a sparse sampling sweep.

Choose against the last compiled edition and render again with independent
sizes. Use exactly the same constraints as on the original retakes. Export
one merged overlay, never silently replace an accepted GJ master.
"""

import argparse
from pathlib import Path

import cv2
import freetype as ft
from pan_choose import adjust, candidate, infer, solve
from pan_extra import write_edit
from pan_font import prefix
from pan_gj import approved
from pan_plan import digest, read, sources, store
from pan_retake import load_results, trial
from pan_shapes import chunk_read
from pan_targets import noto

RECIPES = [
    (size, native, alpha, tolerance, cut)
    for size in (1024, 1280, 1536, 1792, 2048, 2304, 2560, 2816, 3072, 3584, 4096)
    for native, alpha, tolerance, cut in (
        (False, 0.5, 0.12, 128),
        (True, 0.68, 0.2, 128),
        (False, 0.7, 0.18, 110),
        (False, 0.64, 0.18, 146),
    )
]


def fractional():
    # Move the high-resolution grid by changing its prime and non-prime
    # dimensions. This is for a very small number of ambiguous hairlines.
    for size in (
        1500,
        1600,
        1728,
        1800,
        1920,
        2000,
        2053,
        2112,
        2176,
        2280,
        2400,
        2500,
        2688,
        2752,
        2880,
        3000,
        3104,
        3200,
        3328,
        3400,
        3500,
        3600,
        3712,
        3840,
        3968,
        4000,
        4352,
        4480,
        4608,
        4800,
        5120,
    ):
        for native, cut in ((True, 128), (False, 128), (False, 114), (False, 142)):
            yield size, native, 0.57, 0.12, cut


def study(root, style, group, checkpoint, prior, output, label, threshold, sparse):
    cv2.setNumThreads(1)
    directory = root / "pan" / style
    audit = directory / label / group
    checks = read(audit / "review.json")["sha256"]
    source = noto(root) if style == "Gothic" else sources(root)[group.lower()]
    file = directory / "fonts" / (prefix(style, group) + ".otf")
    for path in (audit / "fit.json", audit / "pairs.json", source, file):
        if digest(path) != checks[path.name]:
            raise ValueError("incorrect audit")
    fixed = approved(root)[1] if (style, group) == ("Mincho", "GJ") else {}
    old = {
        q["generated"]: (q, r["fit"])
        for q, r in zip(read(audit / "pairs.json"), read(audit / "fit.json")["rows"], strict=True)
        if r["fit"]["iou"] < threshold and q["id"].lower() not in fixed
    }
    if not old:
        raise ValueError("no cases")
    folder = directory / "tail" / group / checks[file.name][:12]
    trials = {}
    items = [q for q, f in old.values()]
    print("difficult", style, group, len(old), flush=True)
    for size, native, alpha, opt, cut in fractional() if sparse else RECIPES:
        tag = f"{size}-{'native' if native else 'common'}-{cut}"
        sub = folder / tag
        if not (sub / "fit.json").exists():
            trial(source, sub, items, (size, native, alpha, opt, cut))
        records = load_results(sub)
        if set(records) - set(old):
            raise ValueError("stale trial")
        trials[tag] = ft.Face(str(sub / "batch.otf")), records
    base = ft.Face(str(file))
    teacher = ft.Face(str(source))
    batch = []
    for k, (q, f) in old.items():
        chosen = candidate(base, teacher, q, f, trials)
        if chosen:
            batch.append(chosen)
    predictions = infer([r for r, d in batch], checkpoint)
    input_dir = directory / group / prior
    config = dict(
        plan=digest(root / f"pan/plan-{group}.json"),
        style=style,
        group=group,
        parent=checks[file.name],
        model=digest(checkpoint),
    )
    edits = {}
    report = {}
    if prior:
        stamp = read(input_dir / "index.json")
        config["source"] = digest(input_dir / "index.json")
        if read(file.with_suffix(".json"))["edits"].get(prior) != config["source"]:
            raise ValueError("unknown starting edition")
        for name, sha in stamp["files"].items():
            if digest(input_dir / name) != sha:
                raise ValueError("stale previous edit")
            edits.update({r["gid"]: r for r in chunk_read(input_dir / name)["rows"]})
        report.update({r["gid"]: r for r in stamp["report"]})
    changed = []
    for row, meta in batch:
        gid = row["gid"]
        from pan_axis import calibrated

        y = calibrated(predictions[gid], style)
        moves, info = solve(row, y)
        if moves is None:
            moves, info = adjust(row, y)
        if moves is None:
            continue
        edits[gid] = dict(row, moves=moves.tolist())
        report[gid] = dict(meta, axis=info)
        changed.append(gid)
        print("accepted", meta["id"], meta["trace"], meta["iou"], flush=True)
    dest = directory / group / output
    dest.mkdir(exist_ok=True, parents=True)
    stamps = write_edit(dest, list(edits.values()), config)
    desc = dict(accepted=len(edits), tail=changed, remaining=len(old) - len(changed))
    store(
        dest / "index.json", dict(config=config, summary=desc, files=stamps, report=list(report.values()))
    )
    print(desc, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style")
    p.add_argument("group")
    p.add_argument("checkpoint", type=Path)
    p.add_argument("--prior", default="retake")
    p.add_argument("--output", default="sweep")
    p.add_argument("--label", default="audit")
    p.add_argument("--threshold", default=0.95, type=float)
    p.add_argument("--sparse", action="store_true")
    study(**vars(p.parse_args()))

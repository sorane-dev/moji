"""Recheck candidate images at independent raster sizes, including counters.

Keep regular and motion as one edit. Never update or re-index the cached
originals. The final font is measured again after all edits and subsetting.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import cv2
import freetype as ft
import numpy as np
from motion_data import curves
from outline import set_origin
from pan_axis import solve
from pan_font import prefix
from pan_gj import approved
from pan_plan import digest, read, sources, store
from pan_predict import infer
from pan_repair import adjust
from pan_retake import TRIALS, audit_rows, gap, load_results
from pan_shapes import WIDTH, chunk_write, drawing
from prepare import render

SIZES = (32, 48, 96, 160, 256)


def scores(face, gid):
    for n in SIZES:
        set_origin(face, n)
        a = render(face, gid, n, [])
        bitmap = a >= 128
        background = np.pad(~bitmap, 1, constant_values=True).astype(np.uint8)
        _, _, stats, _ = cv2.connectedComponentsWithStats(background, connectivity=4)
        # Exclude the component touching the pad at (0,0), and the ink.
        holes = int((stats[2:, cv2.CC_STAT_AREA] >= max(2, n * n // 2500)).sum())
        yield a, bitmap, holes


def against(face, gid, ref):
    out = []
    for (a, x, h), (b, y, k) in zip(scores(face, gid), ref, strict=True):
        hard = (x & y).sum() / max(1, (x | y).sum())
        soft = np.minimum(a, b).sum() / max(1, np.maximum(a, b).sum())
        out.append((hard, soft, abs(h - k)))
    return np.array(out)


def good(old, new):
    return (
        new["iou"] >= old["iou"]
        and new["soft_iou"] >= old["soft_iou"] - 0.0008
        and all(gap(new, n) <= gap(old, n) for n in (24, 128))
        and (
            new["iou"] > old["iou"]
            or new["soft_iou"] > old["soft_iou"]
            or any(gap(new, n) < gap(old, n) for n in (24, 128))
        )
    )


def candidate(base, teacher, pair, old, trials):
    key = pair["generated"]
    eligible = []
    for label, (face, entries) in trials.items():
        row = entries.get(key)
        if row is None:
            continue
        if row["gid"] != pair["gid"]:
            raise ValueError("reference mismatch")
        if good(old, row["fit"]):
            eligible.append((label, face, row["slot"], row["fit"]))
    if not eligible:
        return
    truth = list(scores(teacher, pair["gid"]))
    original = against(base, key, truth)
    best = -1
    decision = None
    for label, face, slot, fit in eligible:
        after = against(face, slot, truth)
        diff = after - original
        hard, soft, holes = diff.mean(axis=0)
        if (
            hard < -0.0018
            or soft < -0.00065
            or min(diff[:, 0]) < -0.021
            or min(diff[:, 1]) < -0.0035
            or holes > 0.2
            or max(diff[:, 2]) > 1
        ):
            continue
        delta = fit["iou"] - old["iou"]
        gain = fit["soft_iou"] - old["soft_iou"]
        fixed = sum(gap(old, n) - gap(fit, n) for n in (24, 128))
        value = 0.01 * fixed + delta + gain + hard * 0.6 + soft * 2 - 0.001 * holes
        if value <= max(0.0001, best):
            continue
        try:
            loops = drawing(curves(face, slot))
        except (IndexError, ValueError):
            continue
        if not loops:
            continue
        best = value
        record = dict(gid=key, loops=loops, kind="retake", trace=label)
        decision = (
            record,
            dict(
                gid=key,
                trace=label,
                id=pair["id"],
                original=original.tolist(),
                revised=after.tolist(),
                iou=[old["iou"], fit["iou"]],
                closed=fixed,
            ),
        )
    return decision


def run(root, style, group, labels, checkpoint, output):
    cv2.setNumThreads(1)
    start = monotonic()
    directory = root / "pan" / style
    stem = prefix(style, group) + ".otf"
    file = directory / "initial" / stem
    if not file.exists():
        file = directory / "fonts" / stem
    stamp = read(directory / "audit-initial" / group / "review.json")["sha256"]
    if digest(file) != stamp[stem]:
        raise ValueError("changed original")
    ref = (
        sources(root)[group.lower()]
        if style == "Mincho"
        else root / "originals/noto-sans-cjk-jp/NotoSansCJKjp-Regular.otf"
    )
    if digest(ref) != stamp[ref.name]:
        raise ValueError("changed teacher")
    locked = approved(root)[1] if style == "Mincho" and group == "GJ" else {}
    audits = audit_rows(directory, group)
    folder = directory / "retakes" / group
    trials = {}
    for label in labels:
        sub = folder / label
        config = read(sub / "map.json")
        if config["source"] != stamp[ref.name] or config["settings"] != list(TRIALS[label]):
            raise ValueError("invalid retake")
        trials[label] = ft.Face(str(sub / "batch.otf")), load_results(sub)
    teacher = ft.Face(str(ref))
    font = ft.Face(str(file))
    keys = sorted(set().union(*(set(x[1]) for x in trials.values())))
    edited = []
    report = []
    failed = []
    for start_at in range(0, len(keys), WIDTH):
        batch = []
        for gid in keys[start_at : start_at + WIDTH]:
            row = audits[gid]
            if row["pair"]["id"].lower() in locked:
                continue
            result = candidate(font, teacher, row["pair"], row["fit"], trials)
            if result:
                batch.append(result)
        pred = infer([r for r, d in batch], checkpoint)
        for glyph, meta in batch:
            from pan_axis import calibrated

            y = calibrated(pred[glyph["gid"]], style)
            moves, details = solve(glyph, y)
            if moves is None:
                moves, details = adjust(glyph, y)
            if moves is None:
                failed.append(glyph["gid"])
                continue
            report.append(dict(**meta, axis=details))
            edited.append(dict(glyph, moves=moves.tolist()))
        print(
            "judged",
            min(start_at + WIDTH, len(keys)),
            len(edited),
            len(failed),
            round(monotonic() - start, 2),
            flush=True,
        )
    folder = directory / group / output
    folder.mkdir(parents=True, exist_ok=True)
    meta = dict(
        plan=digest(root / f"pan/plan-{group}.json"),
        style=style,
        group=group,
        initial=stamp[stem],
        model=digest(checkpoint),
        sizes=list(SIZES),
    )
    used = Counter(x["trace"] for x in report)
    summary = dict(
        used=dict(used),
        accepted=len(report),
        attempts=len(keys),
        failed=failed,
        closed=sum(x["closed"] for x in report),
    )
    for kind in ("original", "revised"):
        if report:
            summary[kind] = np.array([x[kind] for x in report]).mean(0).tolist()
    print(summary, flush=True)
    blocks = {}
    for glyph in edited:
        blocks.setdefault(glyph["gid"] // WIDTH * WIDTH, []).append(glyph)
    stamps = {}
    for i, items in blocks.items():
        path = folder / f"{i:05}.json.gz"
        chunk_write(path, meta, items)
        stamps[path.name] = digest(path)
    store(folder / "index.json", dict(config=meta, files=stamps, summary=summary, report=report))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=("Mincho", "Gothic"))
    p.add_argument("group", choices=("MJ", "GJ", "EX"))
    p.add_argument("checkpoint", type=Path)
    p.add_argument("--labels", nargs="+", choices=TRIALS, required=True)
    p.add_argument("--output", default="retake")
    run(**vars(p.parse_args()))

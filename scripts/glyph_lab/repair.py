"""One more closed loop. Re-trace only uncertain details and recompile each trial.

At inference the only source is a single 256px mask. At 128px we approximate
area reduction, at 24 and 48px a frozen classifier estimates threshold crossings.
Neither the proposed edit nor acceptance can consult the reference font.
"""

import argparse
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from comparison import assemble, read
from contours import FONT_ARGS, VARIANTS, extract, issue_counts, load_edge
from critical import sensitive, windows
from gate import coverage, decision, inputs, select_tiles
from metrics import save_json
from outline import compile_otf, trace
from prepare import digest
from qa_data import candidates
from quality import SIZES, compare, metrics
from subpixel import predict

MODES = ("high", "all")
AMOUNTS = (18, 40, 68, 104)


def edits(target, tile):
    """Pixel coordinates where a threshold flip can change a connection."""
    y, x = np.nonzero((target >= 128) != (tile >= 128))
    idx = (np.zeros(len(y), int), y, x)
    mask = sensitive(windows(target[None], idx)) | sensitive(windows(tile[None], idx))
    if mask.any():
        y, x = y[mask], x[mask]
    return [
        (len(tile), int(i), int(j), 1 if target[i, j] >= 128 else -1)
        for i, j in zip(y, x, strict=True)
    ]


def shifted(high, positions, amount):
    out = high.copy()
    # Only modify the confidence of edge subpixels. Preserve solid interiors.
    for side, i, j, sign in positions:
        scale = len(high) / side
        y = slice(round(i * scale), round((i + 1) * scale))
        x = slice(round(j * scale), round((j + 1) * scale))
        src = high[y, x]
        out[y, x] = np.clip(src.astype(np.int16) + sign * amount, 0, 255)
    return out


def proposals(raw, params, variant, positions, widen=False):
    alpha, k = VARIANTS[variant]
    opts = ("-k", str(k), "-a", str(alpha), "-O", "0.15")
    hi = predict(raw, params)
    result = [trace(shifted(hi, positions, a), 1, opts) for a in AMOUNTS]
    if widen:
        for distance in (1, 2):
            result.append(trace(offset_edges(hi, positions, distance), 1, opts))
    return result


def offset_edges(high, positions, distance):
    """Extend a proposal by one or two outline-grid units at a local edge."""
    from scipy.ndimage import maximum_filter, minimum_filter

    out = high.copy()
    for side, y, x, sign in positions:
        scale = len(high) / side
        bounds = [round(v * scale) for v in (y, y + 1, x, x + 1)]
        y0, y1, x0, x1 = bounds
        top = max(y0 - distance, 0)
        left = max(x0 - distance, 0)
        roi = high[top : y1 + distance, left : x1 + distance]
        filter_op = maximum_filter if sign > 0 else minimum_filter
        change = filter_op(roi, 2 * distance + 1, mode="constant")
        out[y0:y1, x0:x1] = change[y0 - top : y1 - top, x0 - left : x1 - left]
    return out


def mismatch(profile):
    return profile["changed"] + 4 * profile["lost"]


def profile(target, rendered, i):
    return {s: metrics(target[s][i], rendered[s][i]) for s in SIZES}


def key(stats):
    return (
        sum(mismatch(stats[s]) for s in (256, 128)),
        sum(mismatch(stats[s]) for s in (24, 48)),
    )


def refine(raw, paths, side, tiles, choice, targets, params, mode, *, widen=False):
    """Accept fewer structural errors without materially shifting total ink."""
    if mode not in MODES:
        raise ValueError("unexpected refinement")
    base = select_tiles(tiles, choice)
    out = [paths[v][i] for i, v in enumerate(choice)]
    changed = np.zeros(len(out), int)
    selected = []
    points = []
    initial = []
    for i in range(len(raw)):
        old = profile(targets, base, i)
        if not key(old)[0] and (mode == "high" or not key(old)[1]):
            continue
        updates = []
        for s in SIZES:
            if (mode == "all" or s >= 128) and mismatch(old[s]):
                updates.extend(edits(targets[s][i], base[s][i]))
        if updates:
            selected.append(i)
            initial.append(old)
            points.append(updates)
    if not selected:
        return out, changed

    def make(j):
        i = selected[j]
        return proposals(raw[i], params, choice[i], points[j], widen)

    with ThreadPoolExecutor(max_workers=5) as workers:
        options = list(workers.map(make, range(len(selected))))
    subset = {s: v[selected] for s, v in targets.items()}
    best = list(initial)
    # Negative codes record the radius of an edge proposal, not an ink shift.
    codes = (*AMOUNTS, -1, -2) if widen else AMOUNTS
    for amount, trial in zip(codes, zip(*options, strict=True), strict=True):
        rendered, _, over = compile_otf(
            {"paths": trial, "side": side}, SIZES, font_args=FONT_ARGS
        )
        outside = {gid - 1 for a in over.values() for gid in a}
        for j, i in enumerate(selected):
            if j in outside:
                continue
            new = profile(subset, rendered, j)
            if any(new[s]["iou"] < initial[j][s]["iou"] - 0.00025 for s in (128, 256)):
                continue
            if key(new) >= key(best[j]) or key(new)[1] > key(initial[j])[1]:
                continue
            best[j] = new
            out[i] = trial[j]
            changed[i] = amount
    return out, changed


def decide(root, raw, paths, side, tiles, methods, outside=None):
    plan = read(root / "qa/selection.json")
    if inputs(root) != plan["sources"]:
        raise ValueError("changed QA family")
    targets = {}
    choices, risks = decision(raw, tiles, root, targets=targets, outside=outside)
    selected = choices[plan["winner"]]
    _, params = load_edge(root / "edge8-wide.npz")
    for mode in methods:
        choice = choices["baseline"] if mode == "projection" else selected
        if mode in MODES:
            strings, change = refine(
                raw, paths, side, tiles, choice, targets, params, mode
            )
        elif mode in ("projection", "qa"):
            strings = [paths[v][i] for i, v in enumerate(choice)]
            change = np.zeros(len(raw), int)
        else:
            raise ValueError("unknown method")
        yield (
            mode,
            {"paths": strings, "side": side},
            risks[choice, np.arange(len(raw))],
            change,
        )


def config(root):
    return {
        "selection": digest(root / "qa/selection.json"),
        "amounts": list(AMOUNTS),
        "variants": list(map(list, VARIANTS)),
        "font_args": FONT_ARGS,
    }


def render_candidates(root, raw):
    meta, params = load_edge(root / "edge8-wide.npz")
    paths = extract(raw, params, 1)
    side = meta["side"] * meta["factor"]
    views = {s: [] for s in SIZES}
    outside = np.zeros((len(paths), len(raw)), bool)
    for i, strings in enumerate(paths):
        masks, _, over = compile_otf(
            {"paths": strings, "side": side}, SIZES, font_args=FONT_ARGS
        )
        for group in over.values():
            for gid in group:
                outside[i, gid - 1] = True
        for s in SIZES:
            views[s].append(masks[s])
    return paths, side, views, outside


def project(root, raw):
    plan = read(root / "repair/selection.json")
    if plan["config"] != config(root):
        raise ValueError("changed tracing settings")
    paths, side, views, outside = render_candidates(root, raw)
    _, batch, risk, change = next(
        decide(root, raw, paths, side, views, [plan["winner"]], outside)
    )
    return batch, risk, change


def audit(root, part):
    output = root / "repair" / part
    output.mkdir(parents=True, exist_ok=True)
    plan_file = output.parent / "selection.json"
    qa = read(root / "qa/selection.json")
    if part == "validation":
        methods = ["projection", "qa", *MODES]
    else:
        plan = read(plan_file)
        if plan["config"] != config(root):
            raise ValueError("changed correction plan")
        methods = list(dict.fromkeys(["projection", "qa", plan["winner"]]))
    rows, master, tiles = candidates(root, part)
    raw = master.images(256)
    base = root / "contours/gj" if part == "gj" else root / "qa" / part
    cache = base / "edge8-wide-r1.json.gz"
    if digest(cache) != read(root / "qa" / part / "tiles.json")["paths"]:
        raise ValueError("changed paths")
    with gzip.open(cache, "rt") as f:
        data = json.load(f)
    # Complete all predictions before opening held-out small sizes.
    trials = list(
        decide(root, raw, data["paths"], data["metadata"]["side"], tiles, methods)
    )
    targets = {s: master.images(s) if s != 256 else raw for s in SIZES}
    reports = {}
    scores = {}
    for method, batch, risk, change in trials:
        masks, nbytes, over = compile_otf(batch, SIZES, font_args=FONT_ARGS)
        record = issue_counts(compare(targets, masks, over, master.ids))
        if method == "qa" and part in ("validation", "gj"):
            previous = read(root / "qa" / part / (qa["winner"] + ".json"))
            if record["rows"] != previous["rows"]:
                raise ValueError("inconsistent re-render")
        ok = np.array([r["pass"] for r in record["rows"]])
        record.update(
            coverage=coverage(risk, ok, qa["thresholds"]),
            bytes=nbytes,
            risk=risk.tolist(),
            correction=change.tolist(),
            input="direct",
            ordering=read(root / "qa" / part / "tiles.json")["metadata"]["signature"],
        )
        reports[method] = record
        m = record["sizes"]
        lost = sum(v["lost"] for v in m.values())
        scores[method] = [record["passed"] - lost, record["counts_ok"], m["128"]["iou"]]
        print(
            part,
            method,
            "edited",
            int((change > 0).sum()),
            "strict",
            record["passed"],
            "counts",
            record["counts_ok"],
            "lost",
            lost,
            "structural",
            [v["changed"] for v in m.values()],
            round(m["128"]["iou"], 6),
            flush=True,
        )
        save_json(output / f"{method}.json", record)
        if part != "validation" and method == plan["winner"]:
            for s, tile in masks.items():
                tile.tofile(output / f"{method}-{s}.raw")
            with gzip.open(output / "selected.json.gz", "wt", compresslevel=1) as f:
                json.dump(batch, f)
    if part == "validation":
        winner = max(scores, key=scores.get)
        plan = {"config": config(root), "winner": winner, "scores": scores}
        if plan_file.exists() and read(plan_file) != plan:
            raise ValueError("correction settings already frozen")
        save_json(plan_file, plan)
    report = assemble(rows, reports, ["projection", "qa"], plan["winner"])
    report.update(coverage=reports[plan["winner"]]["coverage"])
    save_json(output / "summary.json", report)
    print(part, "selected", plan["winner"], report["coverage"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "part", choices=["validation", "confirm", "gj", "novel", "supplement"]
    )
    args = p.parse_args()
    audit(args.root, args.part)

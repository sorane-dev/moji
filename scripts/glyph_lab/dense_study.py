"""Move native CFF control points on a finer grid, retaining every measured size."""

import argparse
import gzip
import io
import json
import subprocess
from pathlib import Path
from time import monotonic

import numpy as np
from adaptive_study import acquire
from comparison import read
from continuum_data import EXTERNAL, PROBE, SAMPLE, cohort, parent
from cross_size import GRID, more_sizes
from dense_fit import BINARY, BLOCK, emit, refine
from display_fit import LARGE, scan
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from highres import ACGJM, IPAMJ
from metrics import save_json
from native_fit import check
from native_study import analyze, grade
from native_study import frozen as prior
from polish import likeness
from precision import SIZE
from prepare import digest
from protected_fit import protect
from quality import SIZES, metrics
from scale_collect import PANELS

DENSE = 16384
LABEL = "dense13"
METHODS = {
    "native": (512,),
    "coupled": (512, 256, 192, 128, 96, 64, 48, 24),
    "upper": (512, 256, 128),
}
ROUNDS = 5


def parameters(root):
    return {
        "prior": prior(root)[1],
        "grid": DENSE,
        "seed_grid": GRID,
        "compiler": digest(BINARY),
        "steps": ROUNDS,
        "levels": {k: list(v) for k, v in METHODS.items()},
        "inputs": list(PANELS),
        "external": list(EXTERNAL),
        "excluded": list(PROBE),
    }


def freeze(root):
    f = root / "dense/selection.json"
    doc = read(f)
    best = min(doc["scores"], key=doc["scores"].get)
    if (
        doc["config"] != parameters(root)
        or best != doc["choice"]
        or best not in METHODS
    ):
        raise ValueError("incorrect high-resolution recipe")
    return best, digest(f)


def align(batch):
    # Both CFF compilers round their ascender independently. Read the true
    # emitted integers to retain implicit closing edges and halfway ties.
    if batch["side"] != SIZE:
        raise ValueError("expected 2048 tracing units")
    scale = SIZE * 10 / GRID
    origin = (DENSE - round(0.88 * DENSE)) * SIZE * 10 / DENSE
    transform = (scale, 0, 0, scale, 0, origin)
    paths = []
    buf = subprocess.check_output(
        [BINARY, "--upem", str(GRID), "--no-simplify"], input=json.dumps(batch).encode()
    )
    with TTFont(io.BytesIO(buf)) as f:
        top = f["CFF "].cff.topDictIndex[0]
        names = f.getBestCmap()
        for i in range(len(batch["paths"])):
            pen = SVGPathPen(None)
            top.CharStrings[names[i + 0xF0000]].draw(
                TransformPen(ReverseContourPen(pen), transform)
            )
            paths.append(pen.getCommands())
    return {"side": SIZE, "paths": paths}


def retain_contours(path):
    """Keep small subpaths across the compiler's pre-rounding area filter.

    A 4096-unit contour can cross the area threshold during rounding. Spread
    its pre-quantized points within their existing 16384-unit rounding cells.
    This leaves every emitted point on the original lattice, including the
    dots and small counters. The caller verifies every observed size.
    """
    from fontTools.pens.areaPen import AreaPen
    from fontTools.pens.recordingPen import replayRecording
    from outline_lattice import rings

    output = SVGPathPen(None)
    unit = SIZE * 10 / DENSE
    minimum = 4 * (SIZE * 10 / 2048) ** 2
    for part in rings(path):
        area = AreaPen(None)
        replayRecording(part, area)
        before = abs(area.value)
        if 0 < before < minimum:
            coords = np.asarray([point for _, points in part for point in points])
            mid = (coords.min(0) + coords.max(0)) * 0.5
            # Bounded displacement on the trace grid. Testing exact points
            # after quantization also rules out moving across an edge tie.
            adjust = np.clip(
                (coords - mid) * ((minimum / before) ** 0.5 * 1.0001 - 1),
                -0.49 * unit,
                0.49 * unit,
            )
            changed = coords + adjust
            if not np.array_equal(np.rint(changed / unit), np.rint(coords / unit)):
                raise ValueError("changed rounding cell")
            it = iter(map(tuple, changed))
            part = [(op, tuple(next(it) for _ in points)) for op, points in part]
        replayRecording(part, output)
    return output.getCommands()


def inspect(tiles, clips, ref):
    n = len(tiles[512])
    cost = np.zeros(n, int)
    for s, x in tiles.items():
        r = ref[s]
        for j in np.flatnonzero(np.any((x >= 128) != (r >= 128), axis=(1, 2))):
            m = metrics(r[j], x[j])
            cost[j] += (1 + 12 * (s in SIZES)) * m["changed"] + 128 * m["lost"]
        for g in clips[s]:
            cost[g - 1] += 1000
    quality = sum((s / 512) ** 1.15 * likeness(ref[s], tiles[s]) for s in PANELS)
    return cost, quality


def proposal(base, observations, method):
    if method not in METHODS:
        raise ValueError("unknown precision trial")
    chunk = {s: observations[s] for s in METHODS[method]}
    masks, _, over = emit(base, PANELS, DENSE, False)
    cost, level = inspect(masks, over, observations)
    candidate, history = refine(base, chunk, DENSE, False, steps=ROUNDS)
    trial, _, clip = emit(candidate, PANELS, DENSE, False)
    after, quality = inspect(trial, clip, observations)
    safe = (after == 0) & ((cost > 0) | (quality >= level))
    paths = [
        b if ok else a
        for ok, a, b in zip(safe, base["paths"], candidate["paths"], strict=True)
    ]
    return paths, safe, history


def failures(paths, side):
    font = io.BytesIO(
        subprocess.check_output(
            [BINARY, "--upem", str(DENSE), "--no-simplify"],
            input=json.dumps({"side": side, "paths": paths}).encode(),
        )
    )
    return scan(font, len(paths), LARGE)


def recover(root, batch, obs, moves, method, *, sample=False):
    n = check(obs)
    if len(batch["paths"]) != n:
        raise ValueError("wrong initial batch")
    start = monotonic()
    guarded, events = protect(root, batch, obs, moves)
    pinned = align(guarded)
    codes = np.asarray(moves["correction"], int).copy()
    for j, event in events.items():
        if event["used"]:
            codes[j] = 4500
    changed = []
    paths = []
    checks = []
    lifted = []
    for i in range(0, n, BLOCK):
        sl = slice(i, i + BLOCK)
        src = {"side": batch["side"], "paths": pinned["paths"][sl]}
        target = {s: x[sl] for s, x in obs.items()}
        earlier = {"side": batch["side"], "paths": guarded["paths"][sl]}
        a, _, u = emit(earlier, PANELS, GRID, False)
        b, _, v = emit(src, PANELS, DENSE, False)
        if u != v:
            raise ValueError("upsampling changed clipping")
        # An extremely small contour may be culled when its rounded area
        # crosses the compiler's threshold. Audit this on every input.
        mismatch = np.logical_or.reduce(
            [np.any(a[s] != b[s], axis=(1, 2)) for s in PANELS]
        )
        for j in np.flatnonzero(mismatch):
            delta = {
                s: float(likeness(a[s][j : j + 1], b[s][j : j + 1])[0]) for s in PANELS
            }
            if min(delta.values()) < 0.999 or any(
                metrics(a[s][j], b[s][j])["changed"] for s in PANELS
            ):
                adjusted = retain_contours(src["paths"][j])
                repaired, _, clip = emit(
                    {"side": SIZE, "paths": [adjusted]}, PANELS, DENSE, False
                )
                if any(clip.values()) or any(
                    not np.array_equal(a[s][j], repaired[s][0]) for s in PANELS
                ):
                    raise ValueError(
                        f"grid conversion changed reference structure at {i + j}"
                    )
                src["paths"][j] = adjusted
                pinned["paths"][i + j] = adjusted
                lifted.append({"index": int(i + j), "min_iou": 1.0, "restored": True})
                continue
            lifted.append({"index": int(i + j), "min_iou": min(delta.values())})
        edited, applied, steps = proposal(src, target, method)
        paths.extend(edited)
        changed.extend(i + int(j) for j in np.flatnonzero(applied))
        checks.append(steps)
        if i % (BLOCK * 10) == 0 or len(paths) == n:
            print(
                method,
                len(paths),
                len(changed),
                round(monotonic() - start, 1),
                flush=True,
            )
    rejected = {}
    if not sample:
        for j, sizes in failures(paths, batch["side"]).items():
            if j not in changed:
                raise ValueError(f"original failed at large sizes: {j}")
            paths[j] = pinned["paths"][j]
            changed.remove(j)
            rejected[j] = sizes
    codes[changed] = 16000
    return {"side": batch["side"], "paths": paths}, {
        "correction": codes.tolist(),
        "changed": changed,
        "lifted_differences": lifted,
        "fallback": events,
        "display_rollback": rejected,
        "steps": checks,
    }


def study(root, part):
    sample = part == SAMPLE
    rows, teacher, order = cohort(root, part)
    previous, key, signature = parent(root, part)
    p = previous / f"{key}.json.gz"
    doc = read(previous / f"{key}-moves.json")
    if (
        doc["selection"] != signature
        or doc["ordering"] != order
        or doc["order"] != teacher.ids
        or doc["paths"] != digest(p)
    ):
        raise ValueError("unrecognized native batch")
    with gzip.open(p, "rt") as f:
        batch = json.load(f)
    obs = acquire(teacher, {s: np.arange(len(rows)) for s in PANELS})
    folder = root / "dense" / part
    source = ACGJM if part.endswith("gj") else IPAMJ
    scores = {}
    if sample:
        registry = {k: (k, None) for k in METHODS}
    else:
        registry = {LABEL: freeze(root)}
    for label, (recipe, token) in registry.items():
        paths, record = recover(root, batch, obs, doc, recipe, sample=sample)
        result = analyze(
            folder,
            label,
            source,
            rows,
            teacher,
            order,
            obs,
            paths,
            record,
            token,
            sample=sample,
            grid=DENSE,
        )
        earlier = read(previous / f"{key}-summary.json")
        if set(result["acquisition_misses"]) - set(earlier["acquisition_misses"]):
            raise ValueError("lost observations")
        if sample:
            scores[recipe] = grade(result)
            print("selection", grade(earlier), scores, flush=True)
        else:
            if result["display_failures"]:
                raise ValueError("remaining high-resolution problems")
            neutral = more_sizes(
                teacher, folder / f"{label}.otf", teacher.ids, EXTERNAL
            )
            save_json(folder / f"{label}-external.json", neutral)
            print(part, "external", neutral["passed"], flush=True)
    if sample:
        save_json(
            root / "dense/selection.json",
            {
                "config": parameters(root),
                "scores": scores,
                "base": grade(earlier),
                "winner": LABEL,
                "choice": min(scores, key=scores.get),
                "inputs": list(PANELS),
            },
        )
        print("locked", freeze(root), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "part", choices=(SAMPLE, "gj", "view_gj", "scale_gj", "cal_test", "ivs")
    )
    args = p.parse_args()
    study(args.root, args.part)

"""Inspect discrete CFF control points in a temporary 4096 UPEM font.

Work on compiled control coordinates. A change of model geometry must be
checked again by the actual renderer, even if a projected coordinate lies
in the same predicted 26.6 bin.
"""

import numpy as np
from cross_size import GRID
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.pointInsidePen import PointInsidePen
from fontTools.pens.recordingPen import RecordingPen, replayRecording
from fontTools.pens.reverseContourPen import reversedContour
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from polish import evaluate, likeness
from precision import SIZE, measure, sites
from quality import metrics

FACTOR = GRID / (SIZE * 10)
OFFSET = np.array([0, round(0.88 * GRID) - GRID])
CODES = {"moveTo": "M", "lineTo": "L", "curveTo": "C", "closePath": "Z"}


def coords(path):
    p = RecordingPen()
    parse_path(path, p)
    a = []
    pattern = []
    for op, args in p.value:
        if op == "moveTo":
            first = args[0]
        if op == "closePath" and pattern[-1][0] == "L" and a[-1] == first:
            pattern.pop()
            a.pop()
        a.extend(args)
        pattern.append((CODES[op], len(args)))
    return pattern, np.rint(FACTOR * np.array(a) + OFFSET).astype(int)


def string(ops, points):
    a = np.rint((points - OFFSET) / FACTOR).astype(int).tolist()
    result = []
    n = 0
    for k, v in ops:
        result.append(k + " ".join(f"{x} {y}" for x, y in a[n : n + v]))
        n += v
    if n != len(points):
        raise ValueError("inconsistent control count")
    return "".join(result)


def q(a, s):
    return np.sign(a) * ((np.abs(a) * s + 32) // 64)


def project(initial, goal, sizes):
    """Move toward the source coordinates inside specified rounding cells."""
    if (
        initial.shape != goal.shape
        or not sizes
        or min(sizes) < 16
        or any(not np.issubdtype(z.dtype, np.integer) for z in (initial, goal))
    ):
        raise ValueError("invalid rounding projection")
    result = initial.copy()
    for _ in range(4):
        proposed = result + np.sign(goal - result)
        keep = np.logical_and.reduce([q(proposed, k) == q(initial, k) for k in sizes])
        result = np.where(keep, proposed, result)
    return result


def rings(path):
    """One reversed subpath per probe, with exactly the same geometry."""
    p = RecordingPen()
    parse_path(path, p)
    sub = []
    parts = []
    for item in p.value:
        sub.append(item)
        if item[0] == "closePath":
            parts.append(sub)
            sub = []
    if sub:
        raise ValueError("open contour")
    return parts


def outer(parts, idx):
    """Only consider isolated outer contours in the dominant direction."""
    areas = []
    start = parts[idx][0][1][0]
    for j, t in enumerate(parts):
        pen = AreaPen(None)
        replayRecording(t, pen)
        areas.append(pen.value)
        if j != idx:
            pen = PointInsidePen(None, start)
            replayRecording(t, pen)
            if pen.getResult():
                return False
    return areas[idx] * max(areas, key=abs) > 0


def reversals(path):
    parts = rings(path)
    paths = [path]
    for i in range(len(parts)):
        pen = SVGPathPen(None)
        for j, t in enumerate(parts):
            replayRecording(reversedContour(t.copy()) if i == j else t, pen)
        paths.append(pen.getCommands())
    return paths


def neighbourhood(ops, coordinates, wrong):
    # Include a long edge even if neither endpoint is close to the pixel.
    found = set()
    n = 0
    for op, count in ops:
        if op == "M":
            first = n
        else:
            keys = [n - 1, *(range(n, n + count) if count else [first])]
            pts = coordinates[keys]
            xy = np.column_stack([pts[:, 0], round(0.88 * GRID) - pts[:, 1]]) / GRID
            lo, hi = xy.min(0), xy.max(0)
            for s, y, x in wrong:
                center = (np.array([x, y]) + 0.5) / s
                if ((lo - center) * s <= 0.85).all() and (
                    (center - hi) * s <= 0.85
                ).all():
                    found.update(keys)
        n += count
    return sorted(found)


def trial_paths(path, wrong, steps):
    ops, x = coords(path)
    for k in neighbourhood(ops, x, wrong):
        for axis in (0, 1):
            for amount in steps:
                changed = x.copy()
                changed[k, axis] += amount
                yield string(ops, changed)


def best_verified(candidates, targets, minimum):
    """Verify the fine-scale outcomes after a cheap small-scale prefilter."""
    if not candidates:
        return None
    sizes = sorted(targets)
    mask, _, over = evaluate(
        {"side": SIZE, "paths": candidates}, GRID, [s for s in sizes if s < 256]
    )
    ok = np.ones(len(candidates), bool)
    for s in mask:
        for i in np.flatnonzero(ok):
            ok[i] = (i + 1 not in over[s]) and not metrics(targets[s][0], mask[s][i])[
                "changed"
            ]
    keep = np.flatnonzero(ok)
    if not len(keep):
        return None
    images, _, outside = evaluate(
        {"side": SIZE, "paths": [candidates[i] for i in keep]}, GRID, (256, 512)
    )
    native = likeness(targets[256], images[256])
    quality = likeness(targets[512], images[512]) + native
    for s in mask:
        quality += likeness(targets[s], mask[s][keep])
    for i in np.argsort(-quality, kind="stable"):
        if native[i] >= minimum and all(
            i + 1 not in outside[s]
            and not metrics(targets[s][0], images[s][i])["changed"]
            for s in images
        ):
            return candidates[keep[i]]
    return None


def cancellation(path, targets, minimum):
    """Diagnostic only. Mixed winding can cancel adjacent antialiased strokes.

    Require evidence from multiple scales. This does not infer directions from
    a reference outline. Keep this proposal out of the normal font builds.
    """
    masks, bad, _ = measure(path, targets)
    conflicts = severe(masks, targets, bad)
    if len(conflicts) < 2:
        return None, {}
    paths = reversals(path)
    images, _, _ = evaluate({"side": SIZE, "paths": paths}, GRID, tuple(targets))
    score = np.array([likeness(targets[s], images[s]) for s in targets])
    best = int(np.argmax(score.mean(0)))
    if best == 0 or not outer(rings(path), best - 1):
        return None, {}
    signed = paths[best]
    tiles, changed, _ = measure(signed, targets)
    options = [signed]
    if changed:
        evidence = sites(targets, tiles, changed)
        if not evidence or len(evidence) > 4:
            return None, {}
        from itertools import batched

        probed = 0
        steps = tuple(
            k * a for a in (1, 2, 3, 4, 6, 8, 10, 12, 14, 16, 20, 24) for k in (-1, 1)
        )
        for part in batched(trial_paths(signed, evidence, steps), 96):
            probed += len(part)
            ink, _, _ = evaluate({"side": SIZE, "paths": part}, GRID, sorted(changed))
            keep = np.logical_and.reduce(
                [
                    (ink[s][:, y, x] >= 128) == (targets[s][0, y, x] >= 128)
                    for s, y, x in evidence
                ]
            )
            options.extend(part[i] for i in np.flatnonzero(keep))
            if probed >= 4096:
                break
    else:
        probed = 0
    chosen = best_verified(options, targets, minimum)
    stats = {
        "reversed": best - 1,
        "changes_after_reversal": sorted(changed),
        "contours": len(paths) - 1,
        "conflicts": sorted(conflicts),
        "edits_tested": probed,
    }
    if chosen is None:
        return None, stats
    result, failed, _ = measure(chosen, targets)
    if failed:
        raise ValueError("inconsistent cancellation proof")
    updated = np.array([likeness(targets[s], result[s])[0] for s in targets])
    stats.update(
        before=score[:, 0].tolist(), after=updated.tolist(), sizes=list(targets)
    )
    if np.max(score[:, 0] - updated) > 0.0005 or updated.mean() <= score[:, 0].mean():
        return None, stats
    return chosen, stats


SPANS = (1.25, 0.65, 0.55, 0.45, 0.95, 1.75, 2.8)
RESTARTS = 4
REFITS = 5
SOLVER_STEPS = 26
BASE_MARGIN = (0.22, 0.10)


def local_bins(ops, x, where):
    """Only freeze a scale where its critical pixels can see the segment."""
    by = {}
    for s, y, k in where:
        by.setdefault(s, set()).update(neighbourhood(ops, x, [(s, y, k)]))
    return {s: np.array(sorted(idx), int) for s, idx in by.items()}


def project_local(initial, goal, by):
    """Intersect the allowed rounding cells for each control independently."""
    result = goal.copy()
    for indices in by.values():
        result[indices] = initial[indices]
    for _ in range(4):
        proposal = result + np.sign(goal - result)
        keep = np.ones_like(result, bool)
        for s, indices in by.items():
            keep[indices] &= q(proposal[indices], s) == q(initial[indices], s)
        result = np.where(keep, proposal, result)
    return result


def refits(seed, solution, targets, guards):
    from polish import error, update

    ops, x = coords(solution)
    old, y = coords(seed)
    if old != ops:
        return
    by = local_bins(ops, x, guards)
    current = solution
    for i in range(REFITS + 1):
        if not i:
            goal = y
        else:
            batch = {"side": SIZE, "paths": [current]}
            mask = evaluate(batch, GRID, (256,))[0][256]
            new = update(
                batch,
                GRID,
                {256: (1.0, error(targets[256], mask))},
                smoothing=0.025,
                damping=0.015,
                step=0.95,
                iterations=25,
            )
            codes, goal = coords(new["paths"][0])
            if ops != codes:
                return
        current = string(ops, project_local(x, goal, by))
        yield current
        if not i:
            yield string(ops, project(x, goal, (16,)))


def adjust(seed, solution, targets, minimum, where):
    guards = set(where)
    for turn in range(RESTARTS):
        options = list(
            dict.fromkeys([solution, *refits(seed, solution, targets, sorted(guards))])
        )
        # Reject unaffordable edits before running the connected-region audit.
        masks, _, over = evaluate({"side": SIZE, "paths": options}, GRID, (256,))
        native = likeness(targets[256], masks[256])
        failures = []
        for i in np.argsort(-native, kind="stable"):
            if native[i] < minimum:
                break
            if i + 1 in over[256]:
                continue
            updated, bad, quality = measure(options[i], targets)
            if not bad and quality >= minimum:
                return options[i], turn
            failures.extend(sites(targets, updated, bad))
        if not set(failures) - guards:
            break
        guards.update(failures)
    return None, None


def severe(masks, targets, changes):
    return [
        s for s in changes if np.max(abs(masks[s].astype(np.int16) - targets[s])) >= 64
    ]


def refine(path, incoming, targets, *, diagnostic=False):
    """Additional raster-only recovery with the same native fidelity budget."""
    from precision import LIMIT, PROFILES, pieces, solve

    if not any(set(targets) == set(keys) for keys in PROFILES.values()) or any(
        raw.shape != (1, k, k) or raw.dtype != np.uint8 for k, raw in targets.items()
    ):
        raise ValueError("expected measured coverage at every profile size")
    masks, bad, current = measure(path, targets)
    if not bad:
        return path, "original", {}
    base, errors, native = measure(incoming, targets)
    minimum = max(current, native) - LIMIT
    if len(severe(masks, targets, bad)) >= 2:
        if diagnostic:
            candidate, stats = cancellation(path, targets, minimum)
            if candidate is not None:
                return candidate, "mixed-winding", stats
            return path, "unresolved", stats
        return path, "unresolved", {"severe": True}
    starts = [(incoming, sites(targets, base, errors), BASE_MARGIN[0])]
    if path != incoming:
        starts.append((path, sites(targets, masks, bad), BASE_MARGIN[1]))
    for span in SPANS:
        for j, (source, where, margin) in enumerate(starts):
            if not where:
                continue
            seed = pieces(source, SIZE, span, where)
            result, n = solve(seed, targets, -1, margin, rounds=SOLVER_STEPS)
            if not result:
                continue
            trial, k = adjust(seed, result, targets, minimum, where)
            if trial is not None:
                return (
                    trial,
                    "projected",
                    {"span": span, "stage": j, "steps": n, "restarts": k},
                )
    return path, "unresolved", {}

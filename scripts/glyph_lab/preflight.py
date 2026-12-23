"""Repair rare FreeType raster overflow on very shallow, long segments.

The search uses only supplied rasters and a renderability test. It never
compares against a large-size reference. The fast screen is followed by an
exhaustive check of each replacement. A final independent font sweep is
required to certify all unchanged glyphs as well.
"""

import io
from time import monotonic

import numpy as np
from canvas_fit import grade, measure, raw_font
from dense_fit import emit
from dense_study import DENSE
from display_fit import LARGE, scan
from fontTools.pens.recordingPen import RecordingPen, replayRecording
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from joint_fit import take
from native_fit import check
from polish import likeness
from precision import SIZE
from press_study import SIZES, sweep
from quality import metrics
from scale_collect import PANELS

CHECK = tuple(sorted(set(SIZES[:48] + SIZES[48:384:24] + LARGE), reverse=True))
LIMIT = 0.00020
LENGTH = 80.0
HEIGHT = 2.0
COORD = DENSE / (SIZE * 10)


def trial(batch, sizes, *, early=False):
    return scan(io.BytesIO(raw_font(batch)), len(batch["paths"]), sizes, early=early)


def strokes(path):
    """Build a shared endpoint index, including implicit closing lines."""
    reader = RecordingPen()
    parse_path(path, reader)
    commands = []
    points = []
    segments = []
    start = None
    for key, args in reader.value:
        a = len(points)
        ids = list(range(a, a + len(args)))
        if key == "moveTo" and start is None:
            start = a
            points.extend(args)
        elif start is not None and key in ("lineTo", "curveTo", "closePath"):
            if key == "closePath":
                if points[a - 1] != points[start]:
                    segments.append([a - 1, start])
                start = None
            else:
                points.extend(args)
                segments.append([a - 1, *ids])
        else:
            raise ValueError("unexpected CFF contour")
        commands.append((key, ids))
    if start is not None or not points:
        raise ValueError("missing closed contours")
    # If an explicit segment closes the contour, keep that endpoint pinned
    # to its matching start even when a preceding segment changes.
    position = 0
    last = previous = None
    for index, (key, ids) in enumerate(commands):
        if key == "moveTo":
            start = ids[0]
        elif key == "closePath":
            if previous is None or last == start:
                raise ValueError("empty contour")
            if points[last] == points[start]:
                segments[position - 1][-1] = start
                commands[previous][1][-1] = start
            else:
                position += 1
        else:
            position += 1
        if ids:
            last = ids[-1]
        previous = index
    return commands, np.asarray(points, float), segments


def shapes(path):
    commands, points, segments = strokes(path)
    lattice = np.rint(points * COORD).astype(int)
    candidates = []
    for ids in segments:
        w, h = np.ptp(lattice[ids], axis=0) * SIZE / DENSE
        if w >= LENGTH and 0 < h <= HEIGHT:
            candidates.append((w / (0.5 + h), ids))
    best = [v for _, v in sorted(candidates, reverse=True)[:14]]
    seen = set()
    groups = [[line] for line in best] + [
        best[:i] for i in (2, 3, 4, 6, 10, len(best)) if i <= len(best)
    ]
    for group in groups:
        if not group:
            continue
        for label, op in (
            ("mean", np.mean),
            ("level", np.median),
            ("first", lambda y: y[0]),
            ("last", lambda y: y[-1]),
        ):
            z = points.copy()
            for ids in group:
                z[ids, 1] = round(op(lattice[ids, 1])) / COORD
            key = z[:, 1].tobytes()
            if key in seen:
                continue
            seen.add(key)
            pen = SVGPathPen(None)
            replayRecording(
                [(op, tuple(map(tuple, z[ids]))) for op, ids in commands], pen
            )
            yield pen.getCommands(), {"lines": len(group), "alignment": label}


def flat_runs(path):
    """Try a single height for connected near-horizontal edges.

    Levelling a segment independently can leave the next one shallow. Fit
    all endpoints and controls of that run on the same integer CFF grid.
    """
    commands, points, segments = strokes(path)
    lattice = np.rint(points * COORD).astype(int)
    clusters = []
    for ids in segments:
        w,h = np.ptp(lattice[ids],axis=0)*SIZE/DENSE
        if w < LENGTH or h > HEIGHT:
            continue
        run = set(ids)
        for group in clusters.copy():
            if run.intersection(group):
                run.update(group)
                clusters.remove(group)
        clusters.append(run)
    groups = [sorted(run) for run in clusters
              if np.ptp(lattice[sorted(run),1]) > 0]
    if not groups:
        return
    for group in [groups]+[[idx] for idx in groups if len(groups)>1]:
        for offset in (0,1,-1,2,-2,3,-3,4,-4,5,-5,6,-6,7,-7,8,-8):
            z = points.copy()
            for idx in group:
                z[idx,1] = (round(np.mean(lattice[idx,1]))+offset)/COORD
            pen = SVGPathPen(None)
            replayRecording([(op,tuple(map(tuple,z[ids]))) for op,ids in commands],pen)
            yield f"run-{len(group)}-{offset}",pen.getCommands()

def pack(paths):
    return {"side": SIZE, "paths": paths}


def certify(path):
    return not trial(pack([path]), SIZES, early=True)


class NoDisplayRepair(ValueError):
    """No locally safe change renders at every required size."""


def improve(path, obs, sizes, extra=(), web=None):
    candidates = [(path, {"source": "initial"}), *shapes(path)]
    for tag, p in extra:
        if p != path:
            candidates.append((p, {"source": tag}))
    batch = pack([p for p, _ in candidates])
    masks, _, clips = emit(batch, PANELS, DENSE, False)
    if any(1 in ids for ids in clips.values()):
        raise ValueError("incoming clipping")
    n = len(candidates)
    valid = np.ones(n, bool)
    cost = np.zeros(n, float)
    for s in PANELS:
        ref = obs[s]
        score = likeness(ref, masks[s])
        cost += (score[0] - score) * (s / 512) ** 1.5
        if s in (256, 512):
            valid &= score >= score[0] - LIMIT
        valid[np.asarray(clips[s], int) - 1] = False
        control = metrics(ref[0], masks[s][0])
        for i in np.flatnonzero(valid):
            if np.array_equal(masks[s][i] >= 128, masks[s][0] >= 128):
                continue
            current = metrics(ref[0], masks[s][i])
            if any(current[k] > control[k] for k in ("lost", "changed", "topology")):
                valid[i] = False
    valid[0] = False
    if web is not None:
        actual, bounds = measure(batch)
        status, quality = grade(
            {s: np.repeat(v, n, axis=0) for s, v in web.items()}, actual, bounds
        )
        valid &= (status <= status[0]).all(axis=1)
        cost += 0.16 * (quality[0] - quality)
    for i in np.argsort(cost, kind="stable"):
        if not valid[i]:
            continue
        p, meta = candidates[i]
        if not trial(pack([p]), tuple(sizes), early=True) and certify(p):
            return p, {"sizes": list(sizes), "change": meta, "loss": float(cost[i])}
    raise NoDisplayRepair(f"no safe repair for {len(sizes)} display failures in {n} trials")


def fix(batch, obs, alternatives=(), *, web=None, full=False, dest=None, identity=None, fallback=None):
    n = check(obs)
    if (
        batch["side"] != SIZE
        or len(batch["paths"]) != n
        or any(x["side"] != SIZE or len(x["paths"]) != n for _, x in alternatives)
    ):
        raise ValueError("incorrect preflight inputs")
    started = monotonic()
    bad = sweep(
        io.BytesIO(raw_font(batch)), n, dest, identity, sizes=SIZES if full else CHECK
    )
    result = batch["paths"].copy()
    events = {}
    for i, sizes in sorted(bad.items()):
        donors = [(name, t["paths"][i]) for name, t in alternatives]
        here = slice(i, i + 1)
        target = take(web, here) if web is not None else None
        samples = take(obs, here)
        try:
            result[i], events[i] = improve(result[i], samples, sizes, donors, target)
        except NoDisplayRepair:
            if fallback is None or web is not None:
                raise
            result[i], events[i] = fallback(result[i], samples, sizes, donors)
        print(
            "repaired",
            i,
            events[i]["change"],
            round(monotonic() - started, 2),
            flush=True,
        )
    return pack(result), events

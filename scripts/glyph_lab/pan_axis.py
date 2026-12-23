"""Turn per-vertex estimates into compatible Light, Medium and Bold masters.

Validate curves, separated counters, bounds and *continuous* monotone
signed ink area between consecutive masters. The compiled font is independently
reviewed after interpolation and rounding in the target rasterizer.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from motion_geometry import ASCENT, SCALE, UPEM, ContourSet, proposals, quantize
from motion_local import restrict
from motion_regularize import edges
from motion_repair import group
from motion_select import scaled
from outline_health import valid
from pan_plan import GROUPS, SIZES, digest, read, store
from pan_predict import load
from pan_shapes import WIDTH, chunk_read, unpack

GRID = (700, 300, 500, 600, 350, 450, 325, 375, 425, 475, 525, 550, 575, 625, 650, 675)
# Selected on the unseen-radical validation set in pan_bench.py.
# Use the same scalar at recovery time and on sparse replacement glyphs.
GAINS = {"Mincho": (1.0, 1.0, 1.0), "Gothic": (1.09, 1.12, 1.12)}


def calibrated(y, style):
    return y if style == "Mincho" else y * np.array(GAINS[style])[None, :, None]


# Exact integral of x dy - y dx on a cubic. Each row represents one
# pair of Bernstein controls. Straight segments have P0=P1 and P2=P3.
COEFFICIENT = np.array([6, 3, 1, 3, 3, 6], dtype=np.int64)
II, JJ = np.triu_indices(4, 1)


def area(item, xy):
    a, b = xy[item.segments].transpose(2, 0, 1)
    return ((a[:, II] * b[:, JJ] - a[:, JJ] * b[:, II]).sum(0) @ COEFFICIENT).item()


def area_test(item, moves):
    m = moves[item.handles]
    a = item.base
    b = a + m[:, 0]
    c = a + m[:, 1]
    d = a + m[:, 2]
    v = area(item, a)
    if v == 0:
        return None
    t = [area(item, p) / v for p in (b, a, c, d)]
    for i, step in enumerate((-m[:, 0], m[:, 1], m[:, 2] - m[:, 1])):
        # A(t) = A0 + t (A1 - A0 - K) + t*t*K; K is the signed
        # area of the control-point differences in the same order.
        if t[i + 1] - t[i] <= abs(area(item, step) / v) + 1.0e-6:
            return None
    return t


def normal_field(loops):
    """Counter-preserving secondary proposal for simple rules and punctuation."""
    p, adj = edges(loops)
    tangent = p[adj] - p
    v = np.column_stack((tangent[:, 1], -tangent[:, 0]))
    v /= np.maximum(1.0e-6, np.linalg.norm(v, axis=1, keepdims=True))
    unit = v + v[np.argsort(adj)]
    unit /= np.maximum(0.65, np.linalg.norm(unit, axis=1, keepdims=True))
    if np.sum(p[:, 0] * p[adj, 1] - p[adj, 0] * p[:, 1]) < 0:
        unit = -unit
    return unit[:, None, :] * np.array([-3.0, 3.2, 9.5])[None, :, None]


def bounds(item, moves):
    lo = np.minimum(item.base.min(0), [0, ASCENT - UPEM])
    hi = np.maximum(item.base.max(0), [UPEM, ASCENT])
    delta = item.base[:, None, :] + moves[item.handles]
    # Use an identical translation for every point within a master.
    low = lo - delta.min(0)
    high = hi - delta.max(0)
    if np.any(low > high):
        return None
    offset = np.minimum(np.maximum(low, 0), high)
    if np.max(abs(offset)) > SCALE * 15:
        return None
    return moves + offset


def check(item, moves, grid=GRID, steps=32):
    corrected = bounds(item, moves)
    if corrected is None:
        return "overshoot", None
    levels = area_test(item, corrected)
    if not levels:
        return "area", None
    for w in grid:
        xy = item.base + item.extend(scaled(corrected, w))
        detail = item.health(xy, steps)
        if not valid(detail):
            return next(
                k for k in ("open", "degenerate", "curves", "self", "pairs", "winding") if detail.get(k)
            ), None
    return None, (corrected, levels)


def proposals_for(item, loops, pred):
    first = proposals(loops, pred, "aligned")
    yield "aligned", first
    yield "linked", group(item, first, 2.0, cusps=True)
    for profile, limit, interval in [
        ("aligned", 0.61, 6.0),
        ("close", 0.56, 6.0),
        ("protected", 0.44, 5.0),
    ]:
        revised = restrict(item, loops, pred, name=profile, limit=limit, interval=interval)
        yield profile + "-local", revised
        yield profile + "-linked", group(item, revised, 4.0, cusps=True)
    yield "protected-wide", group(item, revised, 9.0, cusps=True)
    for s in (0.86, 0.72, 0.55, 0.36, 0.22, 0.1):
        yield f"reduced-{s}", revised * s
    # Punctuation or a tiny counter can be outside the training distribution.
    # Keep this explicit in the report instead of silently freezing the glyph.
    field = normal_field(loops)
    for s in (1.0, 0.56, 0.3, 0.15, 0.07, 0.03, 0.015):
        yield f"normal-{s}", field * s


def solve(data, pred, grid=GRID, steps=32):
    loops = unpack(data["loops"])
    item = ContourSet.read(loops)
    if pred.shape != (item.ends[-1], 3, 2) or not np.isfinite(pred).all():
        raise ValueError("bad inference")
    rejected = []
    for tag, shift in proposals_for(item, loops, pred):
        reason, result = check(item, quantize(shift), grid, steps)
        if result is not None:
            moves, levels = result
            info = dict(gid=data["gid"], method=tag, area=levels)
            if rejected:
                info["first"] = rejected[0]
            return moves, info
        rejected.append(reason)
    return None, dict(gid=data["gid"], method="retry", rejected=rejected)


def write_one(folder, block, pred, seg, positions, style="Mincho"):
    folder.mkdir(exist_ok=True, parents=True)
    output = folder / (block.name[:5] + ".npz")
    report = output.with_suffix(".json")
    checks = dict(
        regular=digest(block), prediction=digest(pred), steps=seg, positions=list(positions), recipe=1
    )
    if style != "Mincho":
        checks["gains"] = list(GAINS[style])
    if report.exists():
        prior = read(report)
        if prior["input"] != checks or prior["sha"] != digest(output):
            raise ValueError("changed input")
        return prior["rows"]
    rows = chunk_read(block)["rows"]
    y, model = load(pred, block)
    info = []
    moves = {}
    for r in rows:
        if r["kind"] in ("space", "notdef", "approved", "retry"):
            info.append(dict(gid=r["gid"], method=r["kind"]))
            continue
        try:
            v, meta = solve(r, calibrated(y.pop(r["gid"]), style), positions, seg)
        except (ArithmeticError, ValueError, IndexError) as e:
            v, meta = None, dict(gid=r["gid"], method="retry", reason=str(e))
        info.append(meta)
        if v is not None:
            moves[r["gid"]] = v
    if y:
        raise ValueError("unused network estimates")
    tmp = output.with_suffix(".tmp")
    steps = np.vstack(list(moves.values())) if moves else np.empty((0, 3, 2))
    if steps.size and np.max(np.abs(steps)) > 32760:
        raise ValueError("oversized movement")
    with tmp.open("wb") as f:
        np.savez(
            f,
            gids=np.array(list(moves), np.uint32),
            lengths=[len(v) for v in moves.values()],
            moves=steps.astype(np.int16),
        )
    tmp.replace(output)
    store(report, dict(input=checks, model=model, sha=digest(output), rows=info))
    return info


def displacements(path):
    meta = read(path.with_suffix(".json"))
    if meta["sha"] != digest(path):
        raise ValueError("changed offsets")
    with np.load(path, allow_pickle=False) as z:
        arrays = (
            np.split(z["moves"].astype(np.int64), np.cumsum(z["lengths"])[:-1]) if len(z["gids"]) else []
        )
        return dict(zip(z["gids"].tolist(), arrays, strict=True)), meta


def run(root, style, face, lane, lanes, start, stop, available):
    directory = root / "pan" / style / face
    total = Counter()
    t = monotonic()
    for i in range(start + lane * WIDTH, min(stop, SIZES[GROUPS.index(face)]), WIDTH * lanes):
        raw = directory / "regular" / f"{i:05}.json.gz"
        model = directory / "prediction" / f"{i:05}.npz"
        if available and not model.exists():
            continue
        info = write_one(directory / "axis", raw, model, 32, GRID, style)
        total.update(x["method"] for x in info)
        print(
            face,
            lane,
            i,
            sum(total.values()),
            "aligned",
            total["aligned"],
            "retry",
            total["retry"],
            round(monotonic() - t, 1),
            flush=True,
        )
    print(dict(total), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=("Mincho", "Gothic"))
    p.add_argument("face", choices=GROUPS)
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stop", type=int, default=65536)
    p.add_argument("--available", action="store_true")
    a = p.parse_args()
    if not 0 <= a.lane < a.lanes or a.start % WIDTH:
        p.error("invalid worker slice")
    run(**vars(a))

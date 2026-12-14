"""Fit periodic quadratic outlines to a level set.

Each stored point is a genuine TrueType off-curve point; all on-curve points
are consecutive midpoints. Displacement, angle and area use em coordinates.
A target raster is used ONLY by measure_reference (never by generation).
"""

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from skimage.measure import find_contours


def lengths(u):
    return np.linalg.norm(u, axis=-1)


def loops(mask, level=127.5, min_area=0.26):
    a = np.asarray(mask, dtype="float64")
    result = []
    for raw in find_contours(
        np.pad(a, 1, constant_values=min(0.0, float(a.min()) - 1)),
        level,
        fully_connected="high",
        positive_orientation="high",
    ):
        pts = raw[:-1, ::-1] - 0.5
        if len(pts) < 3:
            continue
        x, y = pts.T
        area = (x @ np.roll(y, -1) - y @ np.roll(x, -1)) * 0.5
        if abs(area) < min_area:
            continue
        result.append(pts)
    return result


def profile(p):
    gap = lengths(p - np.roll(p, 1, 0))
    u = np.cumsum(gap)
    # Uniform arc length samples before measuring changes of direction.
    t = np.linspace(0, u[-1], max(16, round(u[-1] * 1.28)), endpoint=False)
    q = np.stack([np.interp(t, np.r_[0, u], np.r_[f[-1], f]) for f in p.T], -1)
    d = q - np.roll(q, 1, 0)
    d /= np.maximum(1.0e-7, lengths(d)[:, None])
    # Suppress staircase jitter before allotting extra control points at corners.
    d = (np.roll(d, 1, 0) + 2 * d + np.roll(d, -1, 0)) * 0.25
    d /= np.maximum(1.0e-7, lengths(d)[:, None])
    turn = lengths(d - np.roll(d, -1, 0))
    weight = u[-1] / len(q) + 5.4 * (turn + 0.1 * turn**2)
    return q, weight


def quotas(weights, n):
    # No disappearing islands at small budgets. Flag any budget overrun.
    n = max(3 * len(weights), n)
    left = n - 3 * len(weights)
    count = left * np.asarray(weights) / sum(weights)
    m = count.astype("int32")
    m[np.argsort(m - count, kind="stable")[: left - m.sum()]] += 1
    return m + 3


def banded_fit(col, c, q, m):
    """Solve a cyclic pentadiagonal normal system in linear space and time.

    Each row has three consecutive nonzero entries, wrapping around the
    contour. Eliminate the first two unknowns with a Schur complement to
    reduce the remainder to the ordinary banded case. The smoothness matrix
    is the autocorrelation of (-1, 2, -1).
    """
    from scipy.linalg import solveh_banded

    def count(index, x):
        return np.bincount(index, x, minlength=m)

    indices = col.ravel()
    diag = count(indices, (c * c).ravel()) + 0.0008 * 6 + 1.0e-7
    off = count(col[:, :2].ravel(), (c[:, :2] * c[:, 1:]).ravel()) - 0.0008 * 4
    two = count(col[:, 0], c[:, 0] * c[:, 2]) + 0.0008
    rhs = np.stack([count(indices, (c * t[:, None]).ravel()) for t in q.T], 1)
    cap = np.array([[diag[0], off[0]], [off[0], diag[1]]])
    corner = np.zeros((m - 2, 2))
    corner[0, :] = [two[0], off[1]]
    corner[1, 1] = two[1]
    corner[-2, 0] = two[-2]
    corner[-1, :] = [off[-1], two[-1]]
    band = np.stack([diag[2:], off[2:], two[2:]])
    terms = solveh_banded(band, np.column_stack([rhs[2:], corner]), lower=True, check_finite=False)
    base, adjust = terms[:, :2], terms[:, 2:]
    head = np.linalg.solve(cap - corner.T @ adjust, rhs[:2] - corner.T @ base)
    return np.vstack([head, base - adjust @ head])


def fit(q, weights, m, large=84):
    # B-spline least squares with local closest-point parameter updates.
    def params(u):
        whole = np.floor(u).astype("int32")
        x = u - whole
        return (
            (whole[:, None] + np.array([-1, 0, 1])) % m,
            np.stack([0.5 * (1 - x) ** 2, 0.5 + x - x * x, 0.5 * x * x], 1),
            x,
        )

    arc = 0.5 * (weights + np.roll(weights, 1))
    t = np.cumsum(arc) * m / arc.sum()
    if m < large:
        row = np.arange(len(t))[:, None]
        smooth = np.eye(m)
        smooth = 2 * smooth - np.roll(smooth, 1, 0) - np.roll(smooth, -1, 0)
        reg = 0.0008 * (smooth.T @ smooth) + 1e-7 * np.eye(m)
    for j in range(6):
        col, c, x = params(t)
        if m < large:
            basis = np.zeros((len(t), m))
            basis[row, col] = c
            ctrl = np.linalg.solve(basis.T @ basis + reg, basis.T @ q)
        else:
            ctrl = banded_fit(col, c, q, m)
        if j == 5:
            break
        p = ctrl[col]
        der = np.stack((x - 1, 1 - 2 * x, x), 1)
        tangent = np.einsum("nkd,nk->nd", p, der)
        error = q - np.einsum("nkd,nk->nd", p, c)
        shift = np.einsum("ij,ij->i", tangent, error) / (1e-5 + (tangent * tangent).sum(1))
        d = np.diff(np.r_[t[-1] - m, t])
        t += np.clip(shift, -np.minimum(0.38 * d, 0.22), np.minimum(0.38 * np.roll(d, -1), 0.22))
    return ctrl


def curve_groups(input_loops, budget=None, scale=1.0):
    if not input_loops:
        return []
    items = [profile(p) for p in input_loops]
    weights = [v.sum() for _, v in items]
    if budget is None:
        counts = [
            max(5, min(len(p) - 1, round(w * scale / 3.2))) for (p, _), w in zip(items, weights)
        ]
    else:
        counts = quotas(weights, int(budget))
    return [fit(p, v, int(m)) for (p, v), m in zip(items, counts)]


def svgpath(groups):
    out = []
    for c in groups:
        mid = (c + np.roll(c, -1, 0)) * 0.5
        out.append("M%.4f,%.4f" % tuple(mid[-1]))
        for ctrl, pt in zip(c, mid):
            out.append("Q%.4f,%.4f %.4f,%.4f" % (*ctrl, *pt))
        out.append("Z")
    return "".join(out)


def count_holes(mask):
    import cv2

    a = np.pad(mask.astype("uint8"), 1)
    n, _, r, _ = cv2.connectedComponentsWithStats(a, connectivity=8)
    m, _, s, _ = cv2.connectedComponentsWithStats(1 - a, connectivity=4)
    return int((r[1:, 4] >= 10).sum()), int((s[2:, 4] >= 10).sum())


def fit_budgets(arg):
    image, n, pen, symbols = arg
    contours = loops(image)
    out = {}
    for key, budget in [
        ("same", n),
        ("slots", symbols),
        ("pen", pen),
        ("double", 2 * n),
        ("quad", 4 * n),
    ]:
        rings = curve_groups(contours, budget=budget)
        control = [np.round(c * 200 / 128, 1) for c in rings]
        out[key] = (svgpath(control), sum(map(len, control)), int(budget))
    return out


def measure_reference(root):
    from reference import RANGE, raster

    folder = root / "fit"
    rows = json.loads((folder / "results.json").read_text())
    assert len(rows) == len(RANGE) and all(r["cp"] == f"U+{u:X}" for r, u in zip(rows, RANGE))
    drawings = raster(root, 128)
    result = []
    args = []
    for r, mask in zip(rows, drawings):
        n = sum((len(s.split(":")) - 3) // 2 for s in r["fallback"].split("$"))
        pen = sum(3 + 8 * len(p["curves"]) for p in r["brush"]["paths"])
        item = {k: r["metrics"][k]["iou256"] for k in ["source", "tiered", "variable"]}
        item.update(
            cp=r["cp"],
            n=n,
            pen_scalars=pen,
            chosen=r["metrics"]["smooth" if r["use_smooth"] else "opt"]["iou256"],
        )
        args.append((mask, n, pen // 2, n + 3 * len(r["fallback"].split("$")) // 2))
        result.append(item)
    with ProcessPoolExecutor(max_workers=4) as ex:
        groups = list(ex.map(fit_budgets, args, chunksize=6))
    # Open the larger reference only after all candidate curves have been fixed.
    goal = raster(root, 256) >= 128
    stats = dict(
        n=len(rows),
        dump=(folder / "dump.sha256").read_text().strip(),
        avg_xy=float(np.mean([i["n"] for i in result])),
        pen_scalars=float(np.mean([i["pen_scalars"] for i in result])),
    )
    for name in ["source", "chosen", "tiered", "variable"]:
        stats[name] = float(np.mean([item[name] for item in result]))
    for name in groups[0]:
        paths = [g[name][0] for g in groups]
        (folder / (name + ".json")).write_text(json.dumps(paths))
        out = raster(root, 256, paths) >= 128
        inter = (out & goal).sum((1, 2))
        union = (out | goal).sum((1, 2))
        score = inter / union
        delta = score - np.array([r["tiered"] for r in result])
        count = [g[name][1] for g in groups]
        mismatch = [count_holes(a) != count_holes(b) for a, b in zip(out, goal)]
        over = [g[name][1] > g[name][2] for g in groups]
        for i, (item, value, m) in enumerate(zip(result, score, count)):
            item[name] = float(value)
            item[name + "_xy"] = int(m)
        stats[name] = dict(
            iou=float(score.mean()),
            median=float(np.median(score)),
            worst=float(score.min()),
            points=float(np.mean(count)),
            overruns=sum(over),
            changed=int(sum(mismatch)),
            better_tiered=int(sum(delta > 0)),
            better_variable=int(sum(score > np.array([r["variable"] for r in result]))),
        )
    print(json.dumps(stats, indent=2))
    (folder / "bench.json").write_text(json.dumps(dict(stats=stats, rows=result), indent=1) + "\n")

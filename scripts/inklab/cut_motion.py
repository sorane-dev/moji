"""Infer edits from the regular glyph and reference pairs only."""

from ctypes import POINTER, byref, c_long, c_short, c_ubyte

import freetype as ft
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

from cut_style import miter_motion

BASIC = ("initial", "uniform", "direction", "body", "freetype", "locked", "checked")
LEVELS = {"axis": 0.0, "light": 0.04, "normal": 0.18, "firm": 0.65}


def axis_groups(x, j):
    # Equivalence when the source shares a coordinate along a handle
    # or edge. A closing edge can join the first and last runs.
    n = len(x)
    i = np.arange(n)
    equal = x == x[j]
    row = i == 0
    row[1:] |= ~equal[:-1] | (j[:-1] != i[1:])
    labels = np.cumsum(row) - 1
    end = (j <= i) & equal
    idx = np.arange(labels[-1] + 1)
    idx[labels[end]] = labels[j[end]]
    _, inverse = np.unique(idx[labels], return_inverse=True)
    return inverse


def constrain(x, j, step, strength):
    # Trust predicted positions while tying shared axes and regularising
    # relative shifts of short handles. All terms depend on the input.
    n = len(x)
    length = np.linalg.norm(x - x[j], axis=1)
    w = strength / (0.15 + (length / 3.0) ** 2)
    movement = np.empty((n, 2), float)
    for axis in (0, 1):
        ix = axis_groups(x[:, axis], j)
        rhs = np.bincount(ix, weights=step[:, axis])
        if not strength:
            movement[:, axis] = (rhs / np.bincount(ix))[ix]
            continue
        u, v = ix, ix[j]
        size = len(rhs)
        weight = np.concatenate([1.0 + w, w, -w, -w])
        src = np.concatenate([u, v, u, v])
        dst = np.concatenate([u, v, v, u])
        mat = coo_matrix((weight, (src, dst)), shape=(size, size)).tocsc()
        movement[:, axis] = spsolve(mat, rhs)[ix]
    return movement


def project(x, base, step):
    # Retain the part explainable by per-glyph thickness, translation
    # and separate x/y scale choices. The fit is to the model's own
    # prediction. It never reads the actual target of a query.
    eye = np.broadcast_to(np.eye(2), base.shape)
    a = np.concatenate([base, eye, eye * (x[:, None, :] / 64.0 - 1.0)], axis=1)
    mat = np.swapaxes(a, 1, 2).reshape(-1, 6)
    beta = np.linalg.lstsq(mat, step.ravel(), rcond=1.0e-7)[0]
    return (mat @ beta).reshape(x.shape)


def freetype_motion(x, tags, ends, style):
    # Native FreeType control. Compensate its bottom/left origin and
    # apply the same measured advance-relative translation and scaling.
    points = np.ascontiguousarray(np.rint(x * 64.0), dtype=c_long)
    ends = np.ascontiguousarray(ends, dtype=np.int16)
    tags = np.ascontiguousarray(tags, dtype=np.uint8)

    def ptr(z, t):
        return z.ctypes.data_as(POINTER(t))

    shape = ft.FT_Outline(
        len(ends),
        len(points),
        ptr(points, ft.FT_Vector),
        ptr(tags, c_ubyte),
        ptr(ends, c_short),
        ft.FT_OUTLINE_REVERSE_FILL,
    )
    strength = np.rint(style[:2] * 64.0).astype(int)
    e = ft.FT_Outline_EmboldenXY(byref(shape), c_long(2 * strength[0]), c_long(2 * strength[1]))
    if e:
        raise ValueError(f"FT_Outline_EmboldenXY error {e}")
    return (points - strength) / 64.0 - x + style[2:4] + (x / 64.0 - 1.0) * style[4:6]


def outline_info(row):
    n = len(row["x"])
    tags = (2.0 - row["geo"][:, 0]).astype(np.uint8)
    ends = np.flatnonzero(row["adj"][:, 1] <= np.arange(n)).astype(np.int16)
    return tags, ends


def action(item, condition, method, prediction=None):
    x = item["x"].astype(float)
    base = item["base"]
    j = item["adj"][:, 1]
    if method in ("initial", "uniform", "body", "direction"):
        return miter_motion(base, x, condition, method)
    if method == "locked":
        return constrain(x, j, miter_motion(base, x, condition, "body"), LEVELS["normal"])
    if method == "freetype":
        return freetype_motion(x, *outline_info(item), condition)
    if method == "checked":
        return positive_links(x, j, miter_motion(base, x, condition, "body"))
    if method == "direct":
        return prediction
    if method in RETAIN:
        return positive_links(x, j, prediction, *RETAIN[method])
    if method in LEVELS:
        return constrain(x, j, prediction, LEVELS[method])
    if method == "projected":
        return positive_links(x, j, project(x, base, prediction))
    if method == "projection":
        return project(x, base, prediction)
    raise ValueError(method)


def geometry(a):
    return {k: a[k] for k in ("x", "geo", "adj", "view", "base")}


def curves(model, items, conditions, scripts, batch=30, features=False):
    import torch

    with torch.inference_mode():
        return _curves(model, items, conditions, scripts, batch, features)


def _curves(model, items, conditions, scripts, batch, features):
    import torch

    order = sorted(range(len(items)), key=lambda i: len(items[i]["x"]))
    result = [None] * len(order)
    for j in range(0, len(order), batch):
        sel = order[j : j + batch]
        lengths = np.array([len(items[i]["x"]) for i in sel])
        cap = int(lengths.max())

        def make(key, dtype=np.float32):
            shape = items[sel[0]][key].shape[1:]
            value = np.zeros((len(sel), cap, *shape), dtype=dtype)
            for row, i in enumerate(sel):
                value[row, : lengths[row]] = items[i][key]
            return torch.from_numpy(value)

        mask = np.arange(cap)[None, :] < lengths[:, None]
        out = model(
            make("x"),
            make("geo"),
            make("adj", np.int64),
            torch.from_numpy(mask),
            make("view", np.uint8),
            make("base"),
            torch.tensor(np.asarray(conditions)[sel], dtype=torch.float32),
            torch.tensor(np.asarray(scripts)[sel], dtype=torch.float32),
            features=features,
        )
        for k, i in enumerate(sel):
            result[i] = out[k, : lengths[k]].numpy().astype(float)
            if not np.isfinite(result[i]).all():
                raise FloatingPointError("invalid coordinates")
    return result


# Preserve a fraction of the signed dx and dy on each consecutive
# handle pair, including the closing edge. After the design is rounded
# to a 1000-unit em, a small link may vanish but cannot reverse.
RETAIN = {"tie": (0.0, 0.14), "safe": (0.04, 0.14), "safe18": (0.18, 0.14), "safe35": (0.04, 0.35)}


def positive_links(x, j, step, strength=0.04, keep=0.14):
    if not (0.0 < keep < 1.0):
        raise ValueError("invalid fraction")
    n = len(x)
    length = np.linalg.norm(x - x[j], axis=1)
    w = strength / (0.15 + (length / 3.0) ** 2)
    result = np.empty_like(step, dtype=np.float64)
    for axis in (0, 1):
        coord = x[:, axis].astype(float)
        original = coord[j] - coord
        lift = coord * (1.0 - keep)
        target = lift + step[:, axis]
        # Solve for y = x' - keep * x on the equivalence classes
        # of shared coordinates. Pool any local order violations.
        rhs = target.copy()
        if strength:
            lap = w * (lift - lift[j])
            rhs += lap - np.bincount(j, weights=lap, minlength=n)
        ix = axis_groups(coord, j)
        while True:
            if strength:
                u, v = ix, ix[j]
                size = ix.max() + 1
                vals = np.concatenate([1.0 + w, w, -w, -w])
                row = np.concatenate([u, v, u, v])
                col = np.concatenate([u, v, v, u])
                mat = coo_matrix((vals, (row, col)), shape=(size, size)).tocsc()
                fitted = spsolve(mat, np.bincount(ix, weights=rhs))[ix]
            else:
                fitted = (np.bincount(ix, weights=rhs) / np.bincount(ix))[ix]
            bad = (fitted[j] - fitted) * original < 0
            if not np.any(bad):
                break
            before = ix.max()
            for a in np.flatnonzero(bad):
                ix[ix == ix[j[a]]] = ix[a]
            _, ix = np.unique(ix, return_inverse=True)
            assert ix.max() < before
        result[:, axis] = fitted - lift
    return result

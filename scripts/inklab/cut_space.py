"""Protect tangent joins and selected short gaps in a change of weight.

A post-process on the source and the predicted motion only. Distances at
sample pairs can discourage collisions but cannot certify non-intersection.
"""

import cv2
import numpy as np
from scipy.sparse import eye, diags, kron, hstack
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

from cut_geometry import unit, turn
from cut_motion import outline_info, positive_links
from elastic_curves import render, quadrature

# Initial motion, whether to keep the source's smooth joins,
# resistance to losing an interval, and minimum desired paper width.
MODES = {
    "tangent": ("safe", True, 0.0, 0.0),
    "spaced": ("safe", True, 1.5, 1.1),
    "narrow": ("safe", True, 0.55, 0.75),
    "clear": ("safe", True, 3.5, 1.6),
    "fitted": ("adapt", True, 1.5, 1.1),
    "touch": ("adapt", True, 0.55, 0.75),
    "broad": ("adapt", True, 3.5, 1.6),
    "elastic": ("checked", True, 1.5, 1.1),
    "air": ("safe", True, 2.60, 1.70),
    "meet": ("safe", True, 2.60, 1.70),
    "airref": ("adapt", True, 2.60, 1.70),
    "meetref": ("adapt", True, 2.60, 1.70),
    "meetbody": ("checked", True, 2.60, 1.70),
    "meetblind": ("adapt", True, 2.60, 1.70),
    "airblind": ("adapt", True, 2.60, 1.70),
    "meetmanual": ("manual", True, 2.60, 1.70),
    "airmanual": ("manual", True, 2.60, 1.70),
    "airbody": ("checked", True, 2.60, 1.70),
}
LEARNED = {
    "air",
    "meet",
    "airref",
    "meetref",
    "meetbody",
    "meetblind",
    "airblind",
    "airmanual",
    "meetmanual",
    "airbody",
}


def ends(x, prev, nxt):
    a = x - x[prev]
    b = x[nxt] - x
    return np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1), (unit(a) * unit(b)).sum(-1)


def angular(x, adj, on, new):
    i, j = adj[:, :2].T
    d, e, z = ends(x, i, j)
    test = on & (d > 1.0) & (e > 1.0) & (z > 0.998)
    p, q, after = ends(new, i, j)
    # G1 consistency after em quantization. Treat collapsed tangents
    # as a separate failure instead of dropping them from the count.
    err = (after < np.cos(np.deg2rad(8.0))) | (p < 0.01) | (q < 0.01)
    return int(test.sum()), int((test & err).sum())


def smooth_energy(item):
    x = item["x"].astype(float)
    left, right = item["adj"][:, :2].T
    n = len(x)
    d, e, col = ends(x, left, right)
    anchor = item["geo"][:, 0] > 0
    same = anchor & (col > 0.998) & (e > 0.2) & (d > 0.2)
    w = np.where(same, 28.0, np.where(col > 0.82, 0.42, 0.0))
    identity = eye(n, format="csr")
    edge = identity[right] - identity
    inv = 1.0 / np.maximum(d + e, 0.01)
    turn = diags(e * inv) @ edge[left] - diags(d * inv) @ edge
    # Small resistance to bending when an opposing line pushes back.
    smooth = (
        identity + edge.T @ diags(0.09 / (1.0 + (e / 5.0) ** 2)) @ edge + turn.T @ diags(w) @ turn
    )
    system = kron(smooth, eye(2), format="csr")
    joint = kron(edge, eye(2), format="csr")
    return system + joint.T @ diags(((x == x[right]) * 1.0e5).ravel()) @ joint


def sampling(item):
    x = item["x"].astype(float)
    adj = item["adj"]
    right = adj[:, 1]
    geo = item["geo"]
    on = np.flatnonzero(geo[:, 0])
    line = on[geo[on, 1] > 0]
    cubic = on[geo[on, 1] == 0]
    edges = (
        np.column_stack([line, right[line]]).tolist()
        + np.column_stack([cubic, right[cubic], right[right[cubic]], adj[cubic, 3]]).tolist()
    )
    return quadrature(x, edges)


def pairs(item, *, detail=False, white_only=False):
    # For each short ray follow the original field up to the *first*
    # change of colour. Recover the other edge explicitly, so both
    # sides can move. Discard nearly parallel rays and hidden edges.
    x = item["x"].astype(float)
    mask = render(x, *outline_info(item))
    interp, derivative = sampling(item)
    pos = interp @ x
    normal = turn(unit(derivative @ x)) * item["geo"][0, 44]
    tree = cKDTree(pos)
    rows = []
    for direction in (1.0,) if white_only else (1.0, -1.0):
        t = np.arange(0.52, 12.0, 0.68)
        take = np.arange(0, len(pos), 2)
        start = pos[take]
        ray = normal[take] * direction
        sites = start[:, None] + ray[:, None] * t[None, :, None]
        dark = cv2.remap(mask, (sites - 0.5).astype(np.float32), None, cv2.INTER_LINEAR)
        flip = (dark >= 128) if direction > 0 else (dark < 128)
        index = np.argmax(flip, axis=1)
        good = np.flatnonzero(index > 0)
        i = take[good]
        loc = sites[good, index[good]] - 0.34 * ray[good]
        dist, j = tree.query(loc)
        diff = pos[j] - pos[i]
        r = np.linalg.norm(diff, axis=1)
        u = unit(diff)
        aligned = ((normal[i] * u).sum(1) * direction > 0.8) & (
            (normal[j] * u).sum(1) * direction < -0.68
        )
        valid = (dist < 0.91) & (r > 0.95) & aligned
        rows.append((i[valid], j[valid], u[valid], r[valid], np.full(valid.sum(), direction > 0)))
    i, j, u, r, white = (np.concatenate(v) for v in zip(*rows, strict=True))
    info = ((pos[i] + pos[j]) * 0.5, u, normal[i], normal[j], r, mask) if detail else None
    if white_only:
        return info
    z = interp[j] - interp[i]
    mat = hstack([diags(col) @ z for col in u.T], format="csr")
    mat = mat[:, np.arange(2 * len(x)).reshape(2, len(x)).T.ravel()]
    if detail:
        return mat, r, white, info
    return mat, r, white


def protect(item, step, method, net=None, condition=None, kana=None, *, predict=None):
    x = item["x"].astype(float)
    _, smooth, penalty, size = MODES[method]
    graph = smooth_energy(item) if smooth else eye(x.size, format="csr")
    rhs = step.ravel()
    raw = spsolve(graph.tocsc(), rhs)
    if penalty:
        if method in LEARNED:
            if predict is None:
                from gap_model import predict

            mat, r, white, info = pairs(item, detail=True)
            if net is None:
                raise ValueError("gap model required")
            diameter, p_open = predict(net, info, white, condition, kana)
        else:
            mat, r, white = pairs(item)
        target = np.where(white, np.minimum(size, r * 0.56), np.minimum(1.35, r * 0.63))
        gain = np.ones(len(r))
        sense = np.ones(len(r))
        if method in LEARNED and white.any():
            # A confident open call protects a lower bound. Only let a
            # confident closure pull together two already close shores.
            target[white] = np.minimum(
                np.minimum(size, 0.68 * r[white]), 0.87 * diameter.clip(0.05)
            )
            gain[white] = np.clip((p_open - 0.32) / 0.53, 0.0, 1.0)
            if method.startswith("meet"):
                remain = (mat @ raw + r)[white]
                close = (p_open < 0.25) & (remain < 2.65) & (diameter < 0.5)
                selected = np.flatnonzero(white)[close]
                target[selected] = np.clip(diameter[close] * 0.75, -0.55, 0.12)
                gain[selected] = np.minimum(1.0, (0.25 - p_open[close]) * 5.0)
                sense[selected] = -1.0
        slack = r - target
        for _ in range(3):
            active = np.flatnonzero(((mat @ raw + slack) * sense < 0.0) & (gain > 0))
            if not len(active):
                break
            current = mat[active]
            transpose = current.T @ diags(penalty * gain[active])
            solved = spsolve((graph + transpose @ current).tocsc(), rhs - transpose @ slack[active])
            raw = 0.15 * raw + 0.85 * solved
    return positive_links(x, item["adj"][:, 1], raw.reshape(x.shape), strength=0.0)

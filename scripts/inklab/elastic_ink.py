"""Shape derivatives of 26 measurements, using no target bitmap.

A perturbation v adds local area (v . n) ds. For a shifted overlap, both
copies of the silhouette move. The four angular terms differentiate the
same blurred edge operator used in kana_data.py. Sampling at a boundary is
a quadrature approximation to the derivative of the unhinted print.
"""

import cv2
import numpy as np

from kana_data import properties
from elastic_curves import turn


def edge_gradient(a, features):
    def blur(x):
        return cv2.GaussianBlur(x, (7, 7), 1.1, borderType=cv2.BORDER_CONSTANT)

    gy, gx = np.gradient(blur(a))
    r = np.hypot(gx, gy)
    length = r.sum()
    nx = gx / np.maximum(r, 1.0e-6)
    ny = gy / np.maximum(r, 1.0e-6)
    c = nx * nx - ny * ny
    s = 2 * nx * ny
    h = np.stack(
        (np.ones_like(nx), c - features[7], s - features[8], 2 * c * c - 1 - features[9]), -1
    )
    derivative = np.stack((np.zeros_like(nx), -2 * s, 2 * c, -8 * c * s), -1)
    du = (h * nx[..., None] - derivative * ny[..., None]) / length
    dv = (h * ny[..., None] + derivative * nx[..., None]) / length

    def adj(v):
        # The adjoint of np.gradient(...,edge_order=1) along axis zero.
        y = np.zeros_like(v)
        y[:-2] -= 0.5 * v[1:-1]
        y[2:] += 0.5 * v[1:-1]
        y[0] -= v[0]
        y[1] += v[0]
        y[-1] += v[-1]
        y[-2] -= v[-1]
        return y

    return blur(adj(du.transpose(1, 0, 2)).transpose(1, 0, 2) + adj(dv))


LAGS = np.array(
    [(x, y) for s in (2.0, 5.0, 10.0, 20.0) for x, y in ((s, 0), (0, s), (s, s), (-s, s))],
    np.float32,
)


def surface(a, pos, features):
    mass = a.sum()
    # First and second *central* moments, with changes in centroid and
    # normalization included. The area denominator is in raster pixels.
    z = (pos / 128.0 - features[1:3]) * np.exp(-features[3:5])
    x, y = z.T
    moments = (
        np.column_stack(
            [
                np.ones(len(z)),
                z * np.exp(features[3:5]),
                0.5 * (z * z - 1),
                x * y - 0.5 * features[5] * (x * x + y * y),
            ]
        )
        / mass
    )
    samples = pos.astype("float32") - 0.5

    def probe(im, at):
        return cv2.remap(im, at, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    edge = probe(edge_gradient(a, features), samples[:, None, :])[:, 0]
    other = probe(a, samples[:, None] + LAGS) + probe(a, samples[:, None] - LAGS)
    overlaps = (other - features[10:]) / mass
    return np.column_stack([moments, edge, overlaps])


def jacobian(form, x, ink=None):
    if ink is None:
        ink = form.ink(x)
    values = properties(ink[None])[0]
    pos, direction, normal, ds = form.geometry(x)
    field = surface(ink.astype("float32") / 255.0, pos, values)
    # For each feature integrate along all curves. The Bernstein polynomials
    # split this derivative between endpoints and handles.
    kernel = field[:, :, None] * (normal * ds[:, None])[:, None, :]
    g = (form.M.T @ kernel.reshape(len(pos), -1)).reshape(len(x), -1, 2).transpose(1, 0, 2)
    return values, g.reshape(len(values), -1)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1.0e-8)


def miter(form):
    # Attach width modes to tangents, including one-sided derivatives at
    # a corner. Limit miter length near very sharp terminals.
    p = form.x
    k = form.next
    j = form.prev
    diff = p[k] - p
    u = unit(diff)
    v = unit(p - p[j])
    for i in range(3):
        u = np.where((np.linalg.norm(u, axis=1) < 0.1)[:, None], u[k], u)
        v = np.where((np.linalg.norm(v, axis=1) < 0.1)[:, None], v[j], v)
    n = turn(unit(u + v)) * form.sign
    denom = (turn(u) * form.sign * n).sum(1)
    factor = n / np.maximum(0.69, denom[:, None])
    x, y = n.T
    harmonics = np.column_stack([np.ones_like(x), x * x - y * y, 2 * x * y])
    offsets = factor[:, :, None] * harmonics[:, None, :]
    # A handle translates with its endpoint. The remaining degrees of
    # freedom are provided by local regularized edits.
    anchor = np.where(form.tags == 1, np.arange(len(p)), np.where(form.tags[j] == 1, j, k))
    return offsets[anchor]


def transforms(form):
    p = form.x
    q = p - 64
    xs = q[:, 0]
    ys = q[:, 1]
    u = np.ones(len(p))
    z = np.zeros_like(u)
    global_modes = np.stack(
        [
            np.stack([x, y], 1)
            for x, y in (
                (u * 3.0, z),
                (z, u * 3.0),
                (xs * 0.072, z),
                (z, ys * 0.072),
                (ys * 0.045, z),
                (z, xs * 0.025),
            )
        ],
        -1,
    )
    return global_modes.reshape(p.size, -1), miter(form).reshape(p.size, -1) * [0.94, 0.63, 0.42]


class Compliance:
    """Velocity covariance from smoothness on the contour control graph."""

    def __init__(self, form, mode):
        from scipy.sparse import diags, eye
        from scipy.sparse.linalg import splu

        motion, nib = transforms(form)
        self.basis = motion if mode == "pose" else np.hstack([motion, nib])
        self.solver = None
        if mode in ("pose", "nib"):
            return
        p = form.x
        # Soft equalities preserve coincidence, straight segments and
        # the ratio of the two handles at smooth joins.
        eye_n = eye(len(p), format="csr")
        ahead = eye_n[form.next] - eye_n
        left = ahead[form.prev]
        a = p - p[form.prev]
        b = p[form.next] - p
        d = np.linalg.norm(a, axis=1)
        e = np.linalg.norm(b, axis=1)
        s = 1.0 / np.maximum(d + e, 0.01)
        weight = 0.27 + np.minimum(1800.0, 15.0 / (0.08 + e) ** 1.45)
        collinear = (unit(a) * unit(b)).sum(1)
        smooth = np.where(
            (form.tags == 1) & (collinear > 0.998), 90.0, np.where(collinear > 0.86, 1.7, 0.1)
        )
        curve = diags(e * s) @ left - diags(d * s) @ ahead
        K = 0.37 * eye_n + ahead.T @ diags(weight) @ ahead + curve.T @ diags(smooth) @ curve
        self.solver = splu(K.tocsc())

    def apply(self, G):
        # K = low rank affine/pressure directions + local inverse penalty
        KT = self.basis @ (self.basis.T @ G.T)
        if self.solver is not None:
            d = G.T.reshape(-1, 2 * len(G))
            KT += self.solver.solve(d).reshape(G.shape[1], -1)
        return KT


def scales(rules, ids):
    # Observational tolerance, here in the units of the 26 descriptors.
    base = np.array(
        [
            0.026,
            0.003,
            0.003,
            0.015,
            0.015,
            0.026,
            0.027,
            0.017,
            0.016,
            0.034,
            *([0.012] * 4),
            *([0.014] * 4),
            *([0.018] * 4),
            *([0.02] * 4),
        ]
    )
    return np.maximum(base, rules.scale[ids] * 0.14)


class Proximity:
    """A sample of opposite boundary points across ink and across paper.

    Linearized inner products give a lower bound on the remaining distance
    *for the paired points*. They are not a proof against all intersections.
    """

    def __init__(self, form):
        from scipy.spatial import cKDTree
        from scipy.sparse import diags, hstack

        points, _, normal, _ = form.geometry(form.x)
        # Prefer near-normal alignments to nearby, same-direction neighbors.
        table = cKDTree(points)
        i, j = table.query_pairs(10.0, output_type="ndarray").T
        diff = points[j] - points[i]
        d = np.linalg.norm(diff, axis=1)
        u = unit(diff)

        def dot(a, b):
            return np.einsum("ij,ij->i", a, b)

        a, b = dot(normal[i], u), dot(normal[j], u)
        ok = (a * b < -0.48) & (dot(normal[i], normal[j]) < -0.5) & (d > 0.32)
        i, j, u, d, a = (x[ok] for x in (i, j, u, d, a))
        # Keep the closest comparison at each fourth sample and both sides
        # of a loop. The sparsity bounds the size of the active-set solve.
        key = i // 4
        score = d * (1 + 0.7 * (1.0 - abs(a)))
        order = np.argsort(score)
        _, winners = np.unique(key[order], return_index=True)
        best = order[winners]
        z = form.M[j[best]] - form.M[i[best]]
        n = len(form.x)
        xy = hstack([diags(c) @ z for c in u[best].T], format="csr")
        self.matrix = xy[:, np.arange(2 * n).reshape(2, n).T.ravel()]
        self.black = a[best] < 0
        self.size = d[best]
        self.room = np.where(self.black, 0.56, 0.53) * self.size

    def worst(self, stroke):
        if not len(self.size):
            return 1.0
        return float((1.0 + (self.matrix @ stroke) / self.size).min())

    def restrict(self, motion, gain, G, solve):
        if not len(self.size):
            return motion
        base = motion
        active = np.empty(0, dtype=int)
        for _ in range(3):
            risk = self.matrix @ motion + self.room
            if risk.min() > -0.008:
                break
            clip = np.argsort(risk)[:48]
            active = np.union1d(active, clip[risk[clip] < -0.008])
            H = self.matrix[active].toarray()
            # Condition on the profile measurements first, then protect
            # the intervals that are collapsing in the current solution.
            cov = gain.apply(H)
            posterior = cov - solve @ (G @ cov)
            small = H @ posterior + np.eye(len(active)) * 0.012
            force = np.linalg.solve(small, -self.room[active] - H @ base)
            motion = base + posterior @ force
        return motion


def trimmed_cost(v):
    return (np.hypot(v, 1.0) - 1).mean()


def guarded(form, x):
    from metrics import topology

    def key(pts):
        # Check the final 1000-unit grid, and expose how much of the edit
        # could be applied before the number of holes or islands changed.
        mask = form.ink(np.rint(pts / 0.128) * 0.128, 256)
        return topology(mask >= 128)

    base = key(form.x)
    for fraction in [1.0, 0.875, 0.75, 0.625, 0.5, 0.375, 0.25, 0.125]:
        candidate = form.x + (x - form.x) * fraction
        if key(candidate) == base:
            return candidate, fraction
    return form.x, 0.0


def fit(form, desired, tolerance, mode="safe", steps=4):
    if mode not in ("base", "pose", "nib", "local", "safe", "guard", "stable"):
        raise ValueError(mode)
    prior = Compliance(form, mode) if mode != "base" else None
    edges = Proximity(form) if mode in ("safe", "guard", "stable") else None
    tolerance = tolerance.copy()
    tolerance[9] *= 1.8
    if mode == "pose":
        tolerance[6:] *= 2.5
    x = form.x
    best = x
    score = np.inf
    info = {}
    progress = []
    for iteration in range(steps + 1):
        v, G = jacobian(form, x)
        z = (desired - v) / tolerance
        value = trimmed_cost(z)
        progress.append(round(float(value), 6))
        if iteration == 0:
            info["original"] = float(value)
            info["origin"] = v.tolist()
        if value < score:
            best = x
            score = value
            info.update(chosen=iteration, fit=float(value), after=v.tolist())
        elif value > score * 1.08:
            break
        if mode == "base" or iteration == steps or value < 0.001:
            break
        # Linearized absolute edit, not an unregularized accumulation of
        # successive corrections. Downweight highly surprising observations.
        step = (x - form.x).ravel()
        e = desired - v + G @ step
        noise = tolerance * np.sqrt(1.0 + 0.018 * z * z)
        proj = prior.apply(G)
        jac = G @ proj + np.diag(noise**2)
        gain = np.linalg.solve(jac, proj.T).T
        shift = gain @ e
        if edges is not None:
            shift = edges.restrict(shift, prior, G, gain)
        fraction = 0.86 if iteration == 0 else 0.72
        change = shift - step
        change *= min(fraction, 8.0 / max(0.01, abs(change).max()))
        x = x + change.reshape(x.shape)
        if not np.isfinite(x).all():
            raise ValueError("unstable velocity")
    amount = 1.0
    if mode == "guard":
        best, amount = guarded(form, best)
    if mode == "stable":
        from shape_guard import stable

        best, amount = stable(form, best)
    info.update(fraction=amount, progress=progress, peak=float(abs(best - form.x).max()))
    if edges is not None:
        info.update(gap_fraction=edges.worst((best - form.x).ravel()), pairs=len(edges.size))
    return best, info

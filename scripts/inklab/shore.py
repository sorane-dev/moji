"""Candidate contacts between *different* islands of regular ink.

The polygon's sampling density is independent of the new weight. Incidence,
distances, and the arc samples used by the classifier are all measured
before any motion. The supervised event concerns two whole islands.
"""

from dataclasses import dataclass
import cv2
import numpy as np
from scipy.sparse import hstack, diags
from scipy.spatial import cKDTree

from cut_geometry import turn, unit
from cut_motion import outline_info
from cut_space import sampling
from elastic_curves import render
from structure import groups

MAX_DISTANCE = 12.0
POINTS = 16
GLOBAL = 26
LOCAL = 18
ZOOM = 11


def plane(x):
    return groups(x >= 128, False)[1:-1, 1:-1]


def parts(a):
    # Match by overlap with the unchanged body, not geometric proximity.
    n = int(a.max() + 1)
    y, x = np.indices(a.shape, dtype=float) + 0.5
    w = np.bincount(a.ravel())

    def stats(z):
        lo = np.full(n, np.inf)
        hi = np.zeros(n)
        np.minimum.at(lo, a, z - 0.5)
        np.maximum.at(hi, a, z + 0.5)
        center = np.bincount(a.ravel(), weights=z.ravel()) / np.maximum(1, w)
        return lo, hi, center

    return w, np.stack([stats(x), stats(y)], axis=2)


def matched(a, b):
    n, m = int(a.max() + 1), int(b.max() + 1)
    cm = np.bincount((a * m + b).ravel(), minlength=n * m).reshape(n, m)
    # Use the same 1/8 overlap threshold as the spatial audit.
    same = cm >= np.maximum(2.0, 0.125 * np.minimum(cm.sum(0), cm.sum(1)[:, None]))
    same[0] = False
    same[:, 0] = False
    return same


def nearest(pos, island):
    # Every sample votes for a close point on each other island. Keep
    # reciprocal and one-way hits, but count a sample pair only once.
    unique, sizes = np.unique(island, return_counts=True)
    order = np.argsort(island, kind="stable")
    box = np.zeros((len(unique), 4))
    trees = {}
    for j, (k, num) in enumerate(zip(np.r_[0, np.cumsum(sizes)[:-1]], sizes, strict=True)):
        indices = order[k : k + num]
        data = pos[indices]
        box[j] = np.r_[data.min(0), data.max(0)]
        trees[j] = indices, cKDTree(data)
    results = []
    for j, (take, tree) in trees.items():
        if unique[j] == 0:
            continue
        delta = np.maximum(box[:, :2] - box[j, 2:], box[j, :2] - box[:, 2:])
        use = np.flatnonzero((unique > 0) & (unique != unique[j]) & (delta.max(1) < MAX_DISTANCE))
        if not len(use):
            continue
        ix = np.concatenate([trees[h][0] for h in use])
        distance, opposite = tree.query(pos[ix], distance_upper_bound=MAX_DISTANCE)
        ok = np.isfinite(distance) & (distance > 0.1)
        src = take[opposite[ok]]
        dst = ix[ok]
        forward = island[src] < island[dst]
        results.append(np.where(forward, src, dst) * len(pos) + np.where(forward, dst, src))
    if not results:
        return np.zeros((2, 0), int)
    return divmod(np.unique(np.concatenate(results)), len(pos))


@dataclass
class Links:
    source: np.ndarray
    origin: np.ndarray
    pair: np.ndarray
    part: np.ndarray
    i: np.ndarray
    j: np.ndarray
    m: object
    pos: np.ndarray
    normal: np.ndarray
    embedding: np.ndarray
    r: np.ndarray
    unit: np.ndarray

    @classmethod
    def trace(cls, item):
        x = item["x"].astype(float)
        image = render(x, *outline_info(item))
        a = plane(image)
        m, du = sampling(item)
        pos = m @ x
        normal = turn(unit(du @ x)) * item["geo"][0, 44]
        # Interpolate the two unit directional miter displacements as
        # descriptors. They don't need any example of the target cut.
        base = (m @ item["base"].reshape(len(x), 4)).reshape(len(pos), 2, 2)

        def read(t):
            xy = np.floor(pos + t * normal).astype(int).clip(0, 127)
            return a[xy[:, 1], xy[:, 0]]

        inside = read(-0.67)
        inside = np.where(inside == 0, read(-1.15), inside)
        ink = np.where(read(0.56) == 0, inside, 0)
        i, j = nearest(pos, ink)
        diff = pos[j] - pos[i]
        r = np.linalg.norm(diff, axis=1)
        u = unit(diff)
        # Edges which point away from one another, or have a third
        # island between them, cannot be a candidate first contact.
        xy = np.floor(0.5 * (pos[i] + pos[j])).astype(int).clip(0, 127)
        valid = (
            (np.einsum("ij,ij->i", normal[i], u) > -0.12)
            & (np.einsum("ij,ij->i", normal[j], u) < 0.12)
            & (a[xy[:, 1], xy[:, 0]] == 0)
        )
        i, j, r, u = i[valid], j[valid], r[valid], u[valid]
        pair, k = np.unique(np.c_[ink[i], ink[j]], axis=0, return_inverse=True)
        return cls(image, a, pair, k.reshape(-1), i, j, m, pos, normal, base, r, u)

    def linearize(self):
        s = self.m[self.j] - self.m[self.i]
        a = hstack([diags(col) @ s for col in self.unit.T], format="csr")
        return a[:, np.arange(a.shape[1]).reshape(2, -1).T.ravel()]

    def truth(self, goal):
        hit = matched(self.origin, plane(goal))
        first, second = self.pair.T
        seen = np.logical_and(hit[first].any(1), hit[second].any(1))
        touch = (hit[first] & hit[second]).any(1)
        return np.where(seen, touch.astype(int), -1)

    def describe(self):
        count = len(self.pair)
        if count == 0:
            return (
                np.empty((0, GLOBAL), np.float32),
                np.empty((0, POINTS, LOCAL), np.float32),
                np.empty((0, ZOOM, ZOOM), np.uint8),
            )
        weight, (lo, hi, center) = parts(self.origin)
        p, q = self.pair.T
        r, k, u = self.r, self.part, self.unit
        order = np.lexsort((self.i, r, k))
        size = np.bincount(k)
        starts = size.cumsum() - size
        j = order[starts]
        a, b = self.i[j], self.j[j]
        overlap = np.minimum(hi[p], hi[q]) - np.maximum(lo[p], lo[q])
        si = hi - lo
        s, t = si[p], si[q]
        d = center[p] - center[q]
        place = (center[p] + center[q]) * 0.5
        closest = r[j]
        pivot = (self.pos[a] + self.pos[b]) * 0.5
        active = np.bincount(k, weights=r < closest[k] + 1.0)
        prop = np.bincount(k, weights=r < closest[k] + 3.0)
        area = np.c_[weight[p], weight[q]]
        dim = np.column_stack(
            [
                closest / 4.0,
                np.log1p(size) / 3.0,
                np.log1p(active) / 3.0,
                np.log1p(prop) / 3.0,
                d / 64.0,
                place / 64.0 - 1.0,
                pivot / 64.0 - 1.0,
                (pivot - place) / 48.0,
                s / 64.0,
                t / 64.0,
                overlap / 64.0,
                np.log1p(area) / 4.0,
                area / (np.c_[s.prod(1), t.prod(1)]).clip(1.0),
                np.broadcast_to([len(weight) / 10.0, self.source.mean() / 64.0], (count, 2)),
                np.abs(u[j]),
            ]
        )
        assert dim.shape == (count, GLOBAL)
        # Include the minimum and quantiles of the neighbouring contacts.
        offset = np.minimum(
            np.floor(np.linspace(0.0, 1.0, POINTS)[None, :] ** 2 * size[:, None]), size[:, None] - 1
        ).astype(int)
        sel = order[starts[:, None] + offset].ravel()
        ids = self.part[sel]
        low, h = self.i[sel], self.j[sel]
        delta = self.embedding[h] - self.embedding[low]
        n = u[sel]
        course = (self.pos[low] + self.pos[h]) * 0.5
        features = np.column_stack(
            [
                r[sel] / 5.0,
                (r[sel] - closest[ids]) / 4.0,
                n,
                self.normal[low],
                self.normal[h],
                course / 64.0 - 1.0,
                (course - pivot[ids]) / 22.0,
                delta.reshape(len(sel), 4) / 2.0,
                np.einsum("ij,ikj->ik", n, delta) / 2.0,
            ]
        )
        assert features.shape == (count * POINTS, LOCAL)
        direction = u[j]
        along = turn(direction)
        at = np.array([-16.0, -11.0, -7.0, -4.0, -2.0, 0.0, 2.0, 4.0, 7.0, 11.0, 16.0])
        window = (
            pivot[:, None, None, :]
            + direction[:, None, None, :] * at[None, :, None]
            + along[:, None, None, :] * at[None, :, None, None]
        )
        view = cv2.remap(
            self.source,
            (window.reshape(-1, ZOOM, 2) - 0.5).astype(np.float32),
            None,
            cv2.INTER_LINEAR,
        )
        return (
            dim.astype(np.float32),
            features.reshape(count, POINTS, LOCAL).astype(np.float32),
            view.reshape(count, ZOOM, ZOOM),
        )

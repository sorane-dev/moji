"""Cut a complete terminal off a native closed outline.

A pair of intersections with a line across the stroke is the seam. The
extracted arc is in drawing order, from positive to negative lateral side.
Neighbouring contours and the uncut part form the observation. Positions
are measured in thousandths of the em square, y down.
"""

from dataclasses import dataclass

import numpy as np

from traces import sample_line

SAMPLES = 97
# Projection and its left-handed (y down) transverse coordinate.
STEPS = np.asarray([(1.0, 0.0), (-0.8, 0.60), (0.8, 0.60), (0.0, 1.0)])
FRAME = np.stack((STEPS, STEPS[:, ::-1] * [-1.0, 1.0]), axis=2)
DEPTHS = (
    (180.0, 155.0, 134.0, 110.0, 92.0, 207.0, 233.0),
    (187.0, 151.0, 115.0),
    (184.0, 146.0, 115.0),
    (166.0, 139.0, 111.0, 194.0, 222.0),
)
PIECES = 10


def bez(t):
    z = 1.0 - t
    return np.stack([z**3, 3 * z * z * t, 3 * z * t * t, t**3], -1)


WEIGHTS = bez(np.arange(PIECES) / PIECES)


@dataclass
class Ring:
    controls: np.ndarray
    lines: np.ndarray
    points: np.ndarray
    time: np.ndarray

    def at(self, t):
        s = t % len(self.lines)
        return bez(s % 1.0) @ self.controls[int(s)]

    def locate(self, j, a):
        n = len(self.points)
        j %= n
        return self.time[j] * (1.0 - a) + self.time[j + 1] * a

    def split(self, j, u, frame):
        # Refine the sampled contour intersection to sub-design precision.
        projection = self.points @ frame
        i = j % len(projection)
        diff = projection[(i + 1) % len(projection)] - projection[i]
        t = self.locate(i, float(np.clip((u - projection[i]) / diff, 0.0, 1.0)))
        if self.lines[int(self.time[i])]:
            return t
        lo, hi = self.time[i : i + 2]
        for _ in range(11):
            if (self.at(t) @ frame - u) * diff > 0:
                hi = t
            else:
                lo = t
            t = (lo + hi) * 0.5
        return t


def make_ring(ctrl, lines):
    n = len(lines)
    lines = np.asarray(lines, dtype=bool)
    ctrl = np.asarray(ctrl, dtype=np.float64)
    lengths = np.where(lines, 1, PIECES)
    x = np.empty((lengths.sum(), 2), np.float64)
    pos = lengths.cumsum() - lengths
    x[pos] = ctrl[:, 0]
    if not lines.all():
        idx = pos[~lines, None] + np.arange(PIECES)
        x[idx] = WEIGHTS @ ctrl[~lines]
    t = np.repeat(np.arange(n), lengths) + (np.arange(len(x)) - np.repeat(pos, lengths)) / PIECES
    return Ring(ctrl, lines, x, np.r_[t, float(n)])


def curves(paths):
    rings = []
    for tags, data in paths:
        # Source paths in the 128-unit page convention of elastic_curves.
        pts = (data.astype(np.float64) * (1000.0 / 128.0)).tolist()
        ctrl = []
        lines = []
        j = 0
        for code in tags[1:]:
            if code == "curveTo":
                ctrl.append(pts[j : j + 4])
                lines.append(False)
                j += 3
                continue
            if code not in ("lineTo", "closePath"):
                raise ValueError(code)
            end = j + 1 if code == "lineTo" else 0
            a, b = pts[j], pts[end]
            if a != b:
                x, y = a
                u, v = b
                ctrl.append(
                    [a, [(x * 2 + u) / 3, (y * 2 + v) / 3], [(x + u * 2) / 3, (y + v * 2) / 3], b]
                )
                lines.append(True)
            j = end
        if ctrl:
            rings.append(make_ring(ctrl, lines))
    if rings:
        outer = max(rings, key=lambda r: np.prod(np.ptp(r.points, axis=0)))
        x, y = outer.points.T
        if x @ np.roll(y, -1) > y @ np.roll(x, -1):
            rings = [make_ring(r.controls[::-1, ::-1], r.lines[::-1]) for r in rings]
    return rings


@dataclass
class Tip:
    layer: int
    kind: int
    before: float
    after: float
    anchor: np.ndarray
    width: float
    depth: float
    path: np.ndarray
    run: np.ndarray
    score: float
    stroke: int = -1

    def world(self, local):
        return np.asarray(local) @ FRAME[self.kind].T + self.anchor

    def local(self, global_xy):
        return (global_xy - self.anchor) @ FRAME[self.kind]


def cut(ring, layer, k, peak, uv, depth):
    n = len(uv)
    u, v = uv.T
    gate = u[peak] - depth
    outer = np.flatnonzero(u <= gate)
    if len(outer) < 1:
        return
    # Index of the edge across each side, in cyclic order.
    pos = np.searchsorted(outer, peak)
    left = int(outer[pos - 1])
    right = int(outer[pos % len(outer)])
    if left >= peak:
        left -= n
    if right <= peak:
        right += n
    if right - left >= n:
        return

    # Approximate transverse intercepts. In this convention outer
    # contours have negative area and the lower boundary comes first.
    def cross(j, i):
        return v[j] + (gate - u[j]) * (v[i] - v[j]) / (u[i] - u[j])

    a = cross(left, left + 1)
    b = cross(right % n, (right - 1) % n)
    width = a - b
    if width < (10.0, 11.0, 15.0, 21.0)[k] or width > (152.0, 160.0, 187.0, 172.0)[k]:
        return
    pts = uv[np.arange(left + 1, right) % n]
    if pts[:, 0].max() > u[peak] + 0.01:
        return
    base = (a + b) * 0.5
    y = pts[:, 1] - base
    if k == 0:
        if y.max() > width * 0.5 + 29 or y.min() < -205 or abs(v[peak] - base) > width * 0.5 + 38:
            return
    if k in (1, 2):
        margin = 128.0 if k == 1 else 145.0
        if max(abs(y.min()), abs(y.max())) > margin or abs(v[peak] - base) > 0.66 * depth:
            return
    if k == 3:
        # A descending stem with a turn toward the left.
        if y.max() < max(width * 0.73, 72.0) or y.min() < -width * 0.5 - 43.0:
            return
        if y.max() > 330.0 or abs(v[peak] - base) > 255.0:
            return
    frame = FRAME[k]
    start = ring.split(left, gate, frame[:, 0])
    end = ring.split(right - 1, gate, frame[:, 0])
    p = ring.at(start)
    q = ring.at(end)
    center = (p + q) * 0.5
    width = float((p - q) @ frame[:, 1])
    local = (np.vstack((p, pts @ frame.T, q)) - center) @ frame
    length = np.linalg.norm(np.diff(local, axis=0), axis=1).sum()
    if length > 2.0 * depth + (389.0, 225.0, 295.0, 670.0)[k]:
        return
    arc = sample_line(local, SAMPLES)
    # Estimate the incoming direction just *behind* each cut. It must
    # be available with the actual end removed.
    rows = []
    for t, sign in ((start, -1.0), (end, 1.0)):
        dt = t % 1.0
        edge = int(t) % len(ring.lines)
        ctrl = ring.controls[edge]
        a1, b1, c1 = np.diff(ctrl, axis=0)
        tangent = (1.0 - dt) ** 2 * a1 + 2 * dt * (1.0 - dt) * b1 + dt**2 * c1
        tangent = tangent @ frame * (-sign)
        rows.append(tangent / max(0.0001, np.linalg.norm(tangent)))
    run = np.stack(rows)
    if run[:, 0].min() < (0.89, 0.44, 0.36, 0.78)[k]:
        return
    if k == 0 and abs(run[:, 1]).max() > 0.32:
        return
    if k == 3 and abs(run[:, 1]).max() > 0.51:
        return
    # Reject cuts on the wrong side of the ink (including holes).
    check = np.flatnonzero((u > gate) != np.roll(u > gate, -1))
    if len(check) > 2:
        others = [cross(j, (j + 1) % n) for j in check if j not in (left % n, (right - 1) % n)]
        if any(b < z < a for z in others):
            return
    return Tip(layer, k, start, end, center, width, depth, arc, run, 0.0)


def extract(rings, observed, range_error=155.0):
    options = []
    for k, axis in enumerate(FRAME):
        hints = [(s, x, y, d) for s, g, x, y, d in observed if g == k]
        if not hints:
            continue
        for h, ring in enumerate(rings):
            uv = ring.points @ axis
            u = uv[:, 0]
            if len(u) < 3 or np.ptp(u) < min(DEPTHS[k]):
                continue
            peaks = np.flatnonzero((np.roll(u, 1) < u) & (np.roll(u, -1) <= u))
            for peak in peaks:
                target = ring.points[peak]
                best = min(
                    hints, key=lambda row: (row[1] - target[0]) ** 2 + (row[2] - target[1]) ** 2
                )
                d = np.linalg.norm(target - best[1:3])
                if k == 3:
                    d = np.hypot(
                        max(abs(target[0] + 88.0 - best[1]) - 62.0, 0.0),
                        (target[1] - 32.0 - best[2]),
                    )
                if d >= range_error or best[3] < 83:
                    continue
                for j, depth in enumerate(DEPTHS[k]):
                    tip = cut(ring, h, k, int(peak), uv, depth)
                    if tip is None:
                        continue
                    tip.stroke = int(best[0])
                    tip.score = float(d + 9 * j)
                    options.append(tip)
                    break
    found = {}
    for tip in sorted(options, key=lambda t: t.score):
        if tip.stroke in found:
            continue
        if any(
            np.linalg.norm(tip.world(tip.path[SAMPLES // 2]) - q.world(q.path[SAMPLES // 2])) < 55
            for q in found.values()
        ):
            continue
        found[tip.stroke] = tip
    return sorted(found.values(), key=lambda t: t.stroke)

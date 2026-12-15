"""Find places where a short terminal stroke can be redesigned as a unit."""

from dataclasses import dataclass

import numpy as np

from atlas_data import signed_area


def boundaries(ink):
    """Subpixel isocontours. Traverse negative exterior loops in y-down space."""
    a = np.pad(ink.astype(float), 1)
    m = a >= 127.5
    p = {}
    h, w = m.shape
    # A grid edge is identified by its upper or left endpoint and its
    # axis. Putting each segment in the same winding makes a directed graph.
    for step, dy, dx in [(0, 0, 1), (1, 1, 0)]:
        r = np.s_[: h - dy, : w - dx]
        i, j = np.nonzero(m[r] != m[dy:, dx:])
        t = (127.5 - a[i, j]) / (a[i + dy, j + dx] - a[i, j])
        for k, x, y in zip(2 * (i * w + j) + step, j + dx * t - 0.5, i + dy * t - 0.5, strict=True):
            p[k] = (x, y)
    code = m[:-1, :-1].astype("uint8") + 2 * m[:-1, 1:] + 4 * m[1:, 1:] + 8 * m[1:, :-1]
    # top,right,bottom,left. Connect diagonal foreground at checkerboards.
    graph = {}
    for i, j in zip(*np.nonzero((code != 0) & (code != 15)), strict=True):
        key = (i * w + j) * 2
        edges = [key, key + 3, key + w * 2, key + 1]
        word = code[i, j]
        for b in range(4):
            if not ((word >> b) & 1) and (word >> ((b + 1) % 4)) & 1:
                # For top-left-only (corner 0) the boundary runs
                # left edge to top edge, with the interior on the left.
                end = next(
                    (b + k) % 4
                    for k in (3, 2, 1)
                    if (word >> ((b + k) % 4)) & 1 and not (word >> ((b + k + 1) % 4)) & 1
                )
                graph[edges[b]] = edges[end]
    out = []
    while graph:
        start = next(iter(graph))
        loop = []
        j = start
        while True:
            loop.append(p[j])
            j = graph.pop(j)
            if j == start:
                break
        x = np.asarray(loop)
        if len(x) > 3 and abs(signed_area(x)) > 0.7:
            out.append(x)
    return sorted(out, key=lambda v: (signed_area(v) > 0, -abs(signed_area(v))))


def length(p):
    return np.linalg.norm(p, axis=-1)


def unit(p):
    return p / np.maximum(length(p)[..., None], 1.0e-9)


def dot(a, b):
    return (a * b).sum(-1)


def sample(p, arc, t):
    return np.stack([np.interp(t, arc, np.r_[q, q[0]]) for q in p.T], -1)


@dataclass
class Track:
    points: np.ndarray
    arc: np.ndarray
    frame: np.ndarray
    params: np.ndarray
    pitch: float
    span: float

    @classmethod
    def make(cls, p, pitch=0.78):
        if p.ndim == 3:
            t = np.arange(22) / 22
            b = np.stack(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3), axis=1)
            curve = (b @ np.concatenate([p, np.roll(p[:, :1], -1, 0)], 1)).reshape(-1, 2)
            pos = np.arange(len(curve) + 1) / 22.0
        else:
            curve = p
            pos = np.arange(len(p) + 1, dtype=float)
        arc = np.r_[0.0, length(np.roll(curve, -1, 0) - curve).cumsum()]
        n = max(12, round(arc[-1] / pitch))
        at = np.arange(n) / n * arc[-1]
        return cls(
            curve, arc, sample(curve, arc, at), np.interp(at, arc, pos), arc[-1] / n, arc[-1]
        )

    def section(self, start, count, steps):
        loc = (start + np.linspace(0, count, steps)) * self.pitch
        return sample(self.points, self.arc, loc % self.span)


@dataclass
class Slice:
    ring: int
    start: int
    span: int
    size: float
    quality: float
    depth: float
    axis: np.ndarray
    local: np.ndarray

    @property
    def base(self):
        return 0.5 * (self.local[0] + self.local[-1])

    @property
    def normal(self):
        return np.array([self.axis[1], -self.axis[0]])

    @property
    def tip(self):
        return self.local[np.argmax((self.local - self.base) @ self.axis)]

    @property
    def angle(self):
        return np.degrees(np.arctan2(self.axis[1], self.axis[0]))


def tips(track, ring=0):
    """Look for nearly normal interior chords with two stable shoulders.

    The short forward arc should protrude from the chord, return, and be
    followed on both sides by a longer portion of the same stroke.
    """
    p = track.frame
    step = track.pitch
    n = len(p)
    if n < 16 or signed_area(p) >= 0:
        return []
    r = max(1, round(2.35 / step))
    a = np.roll(p, r, 0)
    b = np.roll(p, -r, 0)
    before = unit(p - a)
    after = unit(b - p)
    vel = unit(before + after)
    stable = dot(before, after)
    i = np.flatnonzero(stable > 0.65)[:, None]
    gap = np.arange(max(5, round(5.2 / step)), min(n // 2 + 1, round(59 / step)))
    j = (i + gap) % n
    vec = p[j] - p[i]
    w = length(vec)
    u = np.stack((-vec[..., 1], vec[..., 0]), -1) / w[..., None].clip(0.0001)
    good = (
        (w > 1.85)
        & (w < 24.0)
        & (gap * step > w * 1.86)
        & (gap * step < w * 5.1)
        & (stable[j] > 0.65)
    )
    good &= (dot(u, vel[i]) > 0.65) & (dot(u, vel[j]) < -0.65)
    row, col = np.nonzero(good)
    if not len(col):
        return []
    width = w[row, col]
    forward = u[row, col]
    side = np.stack([forward[:, 1], -forward[:, 0]], 1)
    a = i[row, 0]
    b = j[row, col]
    mid = 0.5 * (p[a] + p[b])
    arc = gap[col]
    idx = (a[:, None] + np.rint(arc[:, None] * np.arange(1, 16)[None] / 16.0).astype(int)) % n
    local = (p[idx] - mid[:, None]) / width[:, None, None]
    up = dot(local, forward[:, None])
    across = dot(local, side[:, None])
    height = up.max(1)
    alive = (
        (height > 0.38) & (height < 1.95) & (up.min(1) > -0.05) & (np.max(abs(across), 1) < 1.22)
    )
    # Assess the stroke before the candidate splice. Permit ordinary
    # taper and turning, discourage junctions at the splice itself.
    reach = np.round(np.clip(width * 0.72, 2.4, 7.0) / step).astype(int)
    va = p[a] - p[(a - reach) % n]
    vb = p[b] - p[(b + reach) % n]
    approach = unit(va + vb)
    travel = dot(approach, forward)
    normal = 0.5 * dot(vel[a] - vel[b], forward)
    quality = 1.0 - 1.9 * (1.0 - normal) - 0.46 * (2 - stable[a] - stable[b])
    quality -= 0.52 * (height - 1.04) ** 2 + 0.19 * (across.mean(1) * 2) ** 2
    quality -= 0.52 * (1.0 - travel) + 0.24 * (
        2.0 - dot(unit(va), forward) - dot(unit(vb), forward)
    )
    quality -= 0.14 * np.maximum(0.0, np.max(abs(across), 1) - 0.63)
    live = np.flatnonzero(alive & (quality > 0.49))
    order = live[np.argsort(-quality[live], kind="stable")]
    chosen = []
    blocked = np.zeros(n, bool)
    for k in order:
        used = (a[k] + np.arange(arc[k] + 1)) % n
        if np.any(blocked[used]):
            continue
        curve = track.section(a[k], arc[k], 41)
        selected = Slice(
            ring,
            int(a[k]),
            int(arc[k]),
            float(width[k]),
            float(quality[k]),
            float(height[k]),
            forward[k],
            curve,
        )
        chosen.append(selected)
        blocked[used] = True
    return chosen


def find(shapes):
    tracks = [Track.make(p) for p in shapes]
    return tracks, [cap for i, t in enumerate(tracks) for cap in tips(t, i)]

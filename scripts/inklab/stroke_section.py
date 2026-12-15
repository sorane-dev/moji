"""Measure near-axis strokes without matching outlines or inferring a pen order.

Widths and coordinates in 128 units, x across the stroke, y along it.
Every measurement describes a horizontal scan across a vertical stroke,
or its transpose. Inputs are coverage samples in a fixed body.
"""

from dataclasses import dataclass
import numpy as np

NAMES = (
    "line",
    "left",
    "right",
    "width",
    "flat",
    "span",
    "runs",
    "opening",
    "back",
    "outer",
    "seam",
    "side",
    "ink",
    "control",
    "match",
    "goal_width",
    "slide",
    "change",
)
INDEX = {k: j for j, k in enumerate(NAMES)}


def separator(mask):
    # Only use a straight strip free of ink on *every* scanline.
    # Never cut a stroke. Report an abstention for touching shapes.
    n = mask.shape[1]
    mass = mask.sum(0)
    total = mass.sum()
    if total == 0:
        return None
    frac = mass.cumsum() / total
    a = np.flatnonzero(
        (mass == 0)
        & (frac > 0.15)
        & (frac < 0.85)
        & (np.arange(n) > n * 0.17)
        & (np.arange(n) < n * 0.83)
    )
    if not len(a):
        return None
    groups = np.split(a, np.flatnonzero(np.diff(a) > 1) + 1)
    best = max(
        groups,
        key=lambda j: len(j) / n - 0.45 * abs(frac[j[0]] - 0.5) - 0.2 * abs(j.mean() / n - 0.5),
    )
    return float(best.mean() + 0.5) * 128.0 / n


@dataclass
class Slabs:
    mask: np.ndarray
    y: np.ndarray
    lo: np.ndarray
    hi: np.ndarray
    index: np.ndarray
    size: int

    @property
    def mid(self):
        return (self.lo + self.hi) * 0.5

    @property
    def pitch(self):
        return 128.0 / self.size

    @classmethod
    def read(cls, image):
        n = len(image)
        if n < 64 or image.shape != (n, n) or image.dtype != np.uint8:
            raise ValueError("square uint8 coverage required")
        a = np.pad(image, ((0, 0), (1, 1))).astype(np.float32) / 255.0
        mask = a >= 0.5
        on = mask[:, 1:] & ~mask[:, :-1]
        off = ~mask[:, 1:] & mask[:, :-1]
        y, p = on.nonzero()
        end, q = off.nonzero()
        count = len(y)
        assert np.array_equal(y, end)
        # Subpixel correction by integrating the two straddling pixels.
        lo = (p + 1.0 - a[y, p] - a[y, p + 1]) * 128.0 / n
        hi = (q - 1.0 + a[y, q] + a[y, q + 1]) * 128.0 / n
        ix = np.cumsum(on[:, :n], dtype=np.int32).reshape(n, n) - 1
        ix[~mask[:, 1:-1]] = -1
        assert count == 0 or ix.max() == count - 1
        return cls(mask[:, 1:-1], y, lo, hi, ix, n)

    def lookup(self, x, y):
        pitch = self.pitch
        j = (x / pitch).astype(np.int32)
        k = (y / pitch).astype(np.int32)
        good = (x >= 0.0) & (y >= 0.0) & (x < 128.0) & (y < 128.0)
        ans = np.full(j.shape, -1, np.int32)
        ans[good] = self.index[k[good], j[good]]
        return ans

    def characterize(self, span=True):
        # Does the same segment continue, with both edges close to straight?
        tol = 0.44
        m = self.mid
        scale = self.pitch
        edge = np.ones(len(m), bool)
        for k in (1.0, 2.0):
            step = max(1, round(k / scale))
            for sign in (-1, 1):
                ix = self.lookup(m, (self.y + 0.5 + step * sign) * scale)
                edge &= (
                    (ix >= 0)
                    & (abs(self.lo - self.lo[ix]) <= tol)
                    & (abs(self.hi - self.hi[ix]) <= tol)
                )
        edge &= (self.hi - self.lo > 1.05) & (self.lo > 0.0) & (self.hi < 128.0)
        if not span:
            return edge
        # Length of uninterrupted black through the centre. May include
        # intersections, so never treat this as a ground-truth stroke label.
        black = self.mask
        j = np.arange(self.size)[:, None]
        before = np.maximum.accumulate(np.where(black, -1, j), axis=0)
        after = np.minimum.accumulate(np.where(black, self.size, j)[::-1], axis=0)[::-1]
        loc = self.y, (m / scale).astype(np.int32).clip(0, self.size - 1)
        return edge, (after[loc] - before[loc] - 1) * scale

    def conditions(self, split):
        index = np.arange(len(self.y))
        count = np.bincount(self.y, minlength=self.size)
        back = index - (count.cumsum() - count)[self.y]
        front = count[self.y] - back - 1
        first = back == 0
        last = front == 0
        left = np.where(first, 128.0, self.lo - np.roll(self.hi, 1))
        r = np.where(last, 128.0, np.roll(self.lo, -1) - self.hi)
        margin = separator(self.mask) if split else None
        outer = first | last
        seam = np.zeros_like(first)
        side = np.full(len(first), -1)
        if margin is not None:
            side = (self.mid > margin).astype(int)
            across = ~last & (side != np.roll(side, -1))
            seam = (across | np.roll(across, 1)) & ~outer
        return count[self.y], np.minimum(left, r), np.maximum(left, r), outer, seam, side


def align(src, dst, s, axis):
    # Match each cross-section by two-way containment of its centre.
    # The body shift/scale is measured on separate references, never
    # estimated by aligning the requested glyph with its answer.
    delta = np.asarray(s[2:4], float)[:: 1 if axis == 0 else -1]
    scale = 1.0 + np.asarray(s[4:6], float)[:: 1 if axis == 0 else -1] / 64.0

    def move(v, j):
        return 64.0 + (v - 64.0) * scale[j] + delta[j]

    center = src.mid
    y = (src.y + 0.5) * src.pitch
    ix = dst.lookup(move(center, 0), move(y, 1))
    fit = (ix >= 0) & dst.characterize(False)[ix]
    inverse = (dst.mid[ix] - 64.0 - delta[0]) / scale[0] + 64.0
    fit &= (inverse >= src.lo) & (inverse < src.hi)
    # Reject a split or merger even if just one centre survived the
    # round trip. Check which other centres on this line fall inside.
    for shift in (-1, 1):
        old = np.roll(center, shift)
        hit = dst.lookup(move(old, 0), move(y, 1))
        fit &= (np.roll(src.y, shift) != src.y) | (hit != ix)
        other = (np.roll(dst.mid, shift)[ix] - 64.0 - delta[0]) / scale[0] + 64.0
        fit &= (np.roll(dst.y, shift)[ix] != dst.y[ix]) | (other < src.lo) | (other >= src.hi)
    return ix, fit, move(center, 0)


def series(source, target, style, axis=0, split=False):
    a, b = (Slabs.read((f.T if axis else f)) for f in (source, target))
    if not len(a.lo) or not len(b.lo):
        return np.empty((0, len(NAMES)), np.float32)
    flat, span = a.characterize()
    count, inside, far, outer, seam, side = a.conditions(split)
    ix, ok, aligned = align(a, b, style, axis)
    width = a.hi - a.lo
    # All selection other than match is made on the regular design.
    keep = flat & (width <= 19.0) & (span >= 5.0)
    goal = np.where(ok, b.hi[ix] - b.lo[ix], np.nan)
    slide = np.where(ok, b.mid[ix] - aligned, np.nan)
    yy = (a.y + 0.5) * a.pitch
    rows = np.c_[
        yy,
        a.lo,
        a.hi,
        width,
        flat,
        span,
        count,
        inside,
        far,
        outer,
        seam,
        side,
        np.full(len(yy), source.mean() / 255.0),
        np.full(len(yy), style[axis]),
        ok,
        goal,
        slide,
        goal - width,
    ]
    assert rows.shape[1] == len(NAMES)
    return rows[keep].astype(np.float32)


def synthetic():
    # Six bars. One pair in each half faces the unbroken middle lane.
    for scale in (1, 2, 4):
        src, dst = [np.zeros((128 * scale,) * 2, np.uint8) for _ in range(2)]
        for x in (10, 28, 46, 82, 100, 118):

            def box(img, lo, hi):
                img[12 * scale : 116 * scale, lo * scale : hi * scale] = 255

            box(src, x - 3, x + 3)
            box(dst, x - 5, x + 5)
        for axis in (0, 1):
            a, b = (q.T if axis else q for q in (src, dst))
            z = series(a, b, np.zeros(16), axis, True)
            assert len(z) == 6 * 100 * scale and z[:, INDEX["match"]].all()
            np.testing.assert_allclose(z[:, INDEX["width"]], 6.0)
            np.testing.assert_allclose(z[:, INDEX["change"]], 4.0)
            for field in ("outer", "seam"):
                assert z[:, INDEX[field]].sum() == 2 * 100 * scale
        dst[:, 25 * scale : 51 * scale] = src[:, 25 * scale : 51 * scale]
        dst[12 * scale : 116 * scale, 24 * scale : 51 * scale] = 255
        z = series(src, dst, np.zeros(16))
        assert (z[:, INDEX["match"]] == 0.0).sum() == 2 * 100 * scale
    print("horizontal and vertical widths, seams and mergers at three resolutions verified")


if __name__ == "__main__":
    synthetic()

"""Recover rectangular counters only where the IPAmj reference is rectangular too."""

from __future__ import annotations

import cv2
import numpy as np

if __package__:
    from . import gothic_profiles as profiles
    from .gothic_crisp import compatible, safe_outline, transform
    from .gothic_parts import rings
    from .gothic_screen import PAD
    from .gothic_strokes import Part, Plan
else:
    import gothic_profiles as profiles
    from gothic_crisp import compatible, safe_outline, transform
    from gothic_parts import rings
    from gothic_screen import PAD
    from gothic_strokes import Part, Plan


def regions(ref):
    """Map substantial rectangular white interiors back to em coordinates."""
    out = []
    for i in range(ref.count):
        keep = ref.ids == i
        x, y = ref.x[keep] - PAD, ref.baseline - ref.y[keep] - 1
        lo = np.array([x.min(), y.min()])
        hi = np.array([x.max() + 1, y.max() + 1])
        if min(hi - lo) >= 8 and len(x) >= np.prod(hi - lo) * 0.984:
            out.append((i, np.stack((lo, hi))))
    return out


def bounds(ref):
    return [box for _, box in regions(ref)]


def match(points, boxes):
    """Reject black paths, narrow slots, triangles, notches and ambiguous references."""
    lo, hi = points.min(0), points.max(0)
    width = hi - lo
    if width.min() < 7 or width.max() > 170 or width.max() > 8 * width.min():
        return None
    area = cv2.contourArea(points.astype(np.float32), True) / np.prod(width)
    if area < 0.81 or np.max(np.minimum(points - lo, hi - points).min(1)) > 5.5:
        return None
    if np.max((np.minimum(points - lo, hi - points) / width).min(1)) > 0.19:
        return None
    good = []
    for k, (a, b) in enumerate(boxes):
        overlap = np.maximum(0, np.minimum(hi, b) - np.maximum(lo, a)).prod()
        if overlap >= np.prod(width) * 0.84 and overlap >= np.prod(b - a) * 0.44:
            good.append(k)
    if len(good) != 1:
        return None
    return good[0]


def compact_match(points, boxes):
    """Recover small counters whose corners have almost vanished in the prediction.

    Require an unambiguous small reference, a simple outline without deep
    notches and the same centre to within a fraction of one cell.
    """
    if len(points) < 4:
        return None
    lo, hi = points.min(0), points.max(0)
    width = hi - lo
    if width.min() < 6 or width.max() > 48 or width.max() > 4 * width.min():
        return None
    area = cv2.contourArea(points.astype(np.float32), True) / np.prod(width)
    if (
        area < 0.45
        or np.max((np.minimum(points - lo, hi - points) / width).min(1)) > 0.26
    ):
        return None
    good = []
    for k, (a, b) in enumerate(boxes):
        size = b - a
        if size.max() > 46 or (abs((hi + lo - a - b) / 2) > 0.31 * size).any():
            continue
        overlap = np.maximum(0, np.minimum(hi, b) - np.maximum(lo, a)).prod()
        if overlap >= np.prod(width) * 0.57 and overlap >= np.prod(size) * 0.32:
            good.append(k)
    return good[0] if len(good) == 1 else None


def compact_box(points, ref):
    """Bring the centre and aspect closer to the source, keeping the open area."""
    lo, hi = points.min(0), points.max(0)
    size = 0.55 * (ref[1] - ref[0]) + 0.45 * (hi - lo)
    area = cv2.contourArea(points.astype(np.float32), True)
    size *= np.sqrt(area / np.prod(size))
    centre = 0.50 * ref.mean(0) + 0.25 * (lo + hi)
    return np.array([centre - size / 2, centre + size / 2])


CORNERS = np.array([[0, 1], [0, 0], [1, 0], [1, 1]])


def walls(old):
    """Fit each wall near its extremum. Carry its normal motion to both corners."""
    p = old.points
    lo, hi = p.min(0), p.max(0)
    width = hi - lo
    at = np.empty((2, 2))
    moves = np.empty((len(old.shifts), 2, 2))
    for side, edge in enumerate([lo, hi]):
        for j in range(2):
            d = abs(p[:, j] - edge[j])
            aligned = d <= min(2.75, width[j] * 0.135)
            # Near a corner the neighbouring wall also contributes vertices.
            # Its extrema alone are a poor estimate of the motion of this edge.
            v = p[:, 1 - j]
            inside = np.minimum(v - lo[1 - j], hi[1 - j] - v)
            w = (
                aligned
                * (0.15 + np.minimum(1, inside * 6 / width[1 - j]))
                / (1 + d * 0.65)
            )
            w /= w.sum()
            depth = 0.60 * (w @ d)
            at[side, j] = edge[j] + depth * (1 - 2 * side)
            moves[:, side, j] = old.shifts[:, :, j] @ w
    return at, moves


def aligned(k, estimates, refs):
    """Use a common row or column only for corresponding walls in the original."""
    box = estimates[k]
    result = box.copy()
    for side, axis in np.ndindex(2, 2):
        locations = [
            other[side, axis]
            for j, other in estimates.items()
            if abs(refs[j][side, axis] - refs[k][side, axis]) <= 1
            and abs(other[side, axis] - box[side, axis]) <= 2.5
            and abs(refs[j][1 - side, axis] - refs[k][1 - side, axis]) <= 4
        ]
        result[side, axis] = float(np.median(locations))
    return result


def preserved(ref, base, trial):
    """A later projection may improve a counter but must not undo a square."""
    if not ref:
        return True
    for w in (300, 400, 700):
        a, b = (
            profiles.fills(ref, masks[w][PAD:-PAD, PAD:-PAD]) for masks in (base, trial)
        )
        if np.any((b < a - 0.02) | ((a >= 0.99) & (b < 0.99)) | ((a > 0) & (b == 0))):
            return False
    return True


class Boxes(Plan):
    """Reuse normal contour assembly and rollback without refitting the outer paths."""

    def __init__(self, letter):
        self.glyph = g = letter.e.glyph
        self.original = []
        self.refs = {}
        self.fixed = set()
        self.compact = set()
        items = regions(letter.ref)
        boxes = [box for _, box in items]
        self.source = {}
        self.used = {}
        self.seen = set()
        self.masks = None
        if not boxes:
            return
        found = {}
        for k, sl in enumerate(rings(g)):
            p = np.asarray(g.coordinates[sl], float) / 8
            old = Part(p, np.asarray(g.flags[sl]), letter.shifts[:, sl])
            self.original.append(old)
            index = match(p, boxes)
            if index is None:
                index = compact_match(p, boxes)
                if index is not None:
                    self.compact.add(k)
            if index is None:
                continue
            if index in found:
                self.refs.pop(found[index], None)
                continue
            found[index] = k
            self.refs[k] = boxes[index]
            self.source[k] = items[index][0]
            if (
                len(p) == 4
                and (old.flags & 1).all()
                and np.all(np.diff(p, axis=0, append=p[:1]).prod(1) == 0)
            ):
                self.fixed.add(k)

    def proposals(self, letter):
        active = self.refs.keys() - self.fixed
        if not active:
            return
        fitted = {k: walls(self.original[k]) for k in self.refs}

        small = {
            k: compact_box(self.original[k].points, self.refs[k])
            for k in active & self.compact
        }
        # First try the tightly fitted walls alone. For small counters also
        # interpolate with the tight bounding box. An inscribed square can
        # lose coverage at 16px even when it preserves the overall white area.
        plain = (0.0, 0.22, 0.50, 0.92, -0.30, -0.60)
        compact = (
            (0.0, 0),
            (-0.5, 0),
            (0.5, 0),
            (-0.85, 0),
            (-1.2, 0),
            (0.0, 0.5),
            (-0.5, 0.5),
            (0.30, 0.8),
            (0.0, 1),
        )
        options = [(inset, None) for inset in plain]
        if small:
            options.extend(compact)
        for i, (inset, blend) in enumerate(options):
            estimates = {
                k: b if k in self.fixed else b + [[inset, inset], [-inset, -inset]]
                for k, (b, _) in fitted.items()
            }
            if blend is not None:
                for k, b in small.items():
                    p = self.original[k].points
                    b = b * (1 - blend) + np.stack((p.min(0), p.max(0))) * blend
                    estimates[k] = b + [[inset, inset], [-inset, -inset]]
            choices = (True, False) if len(estimates) > 1 else (False,)
            for align in choices:
                self.changed = {}
                for k in sorted(active if blend is not None else active - self.compact):
                    box = aligned(k, estimates, self.refs) if align else estimates[k]
                    old = self.original[k].points
                    if (
                        min(box[1] - box[0]) < 6
                        or np.max(abs(box - [old.min(0), old.max(0)])) > 3.5
                    ):
                        continue
                    self.changed[k] = Part(
                        box[CORNERS, np.arange(2)],
                        np.ones(4, np.uint8),
                        fitted[k][1][:, CORNERS, np.arange(2)],
                    )
                use = compatible(self, set(self.changed))
                if not use:
                    continue
                result = self.make(letter, use, i * 2 + int(not align))
                if result:
                    yield result

    def make(self, letter, use, profile):
        key = tuple(
            (k, np.rint(self.changed[k].points * 8).tobytes()) for k in sorted(use)
        )
        if not key or key in self.seen:
            return
        self.seen.add(key)
        e = transform(letter.e, self, use)
        if not e or not safe_outline(self.glyph, e.glyph):
            return
        # A weight collision guard must not change the outer contours.
        if all(
            a.coordinates[before] == b.coordinates[after]
            for k, (before, after) in enumerate(
                zip(rings(self.glyph), rings(e.glyph), strict=True)
            )
            if k not in use
            for a, b in zip(letter.e.moves, e.moves, strict=True)
        ):
            self.used[profile] = {k: self.changed[k] for k in use}
            return profile, e

    def retry(self, letter, profile, bad):
        """Restore the exact original contours for failed apertures and retest."""
        prev = self.used[profile]
        self.changed = {k: part for k, part in prev.items() if not bad[self.source[k]]}
        if not self.changed or len(prev) == len(self.changed):
            return
        return self.make(letter, set(self.changed), profile + 100)

    def rank(self, letter, after, actual):
        d = after - letter.before
        if d[3] > -0.002 or abs(d[4]) > 0.55 or abs(d[6]) > 0.008:
            return
        # Tiny diamonds can score higher for right angles than a true square
        # after contour simplification. Check the actual white pixel regions.
        if self.masks is None:
            self.masks = profiles.rectangles(letter.original[PAD:-PAD, PAD:-PAD])
        stats = profiles.counters(
            self.masks,
            (letter.base[400][PAD:-PAD, PAD:-PAD], actual[PAD:-PAD, PAD:-PAD]),
        )
        gain = stats[7] - stats[6]
        if stats[2] or stats[8] or stats[5] < stats[4] or gain <= 0.0:
            return
        if min(d[1:3]) < -0.30 and (gain < 0.05 or stats[5] == stats[4]):
            return
        drift = abs(after - letter.expected) - abs(letter.before - letter.expected)
        value = (
            max(d[1], -0.3) * 0.7
            + max(d[2], -0.3) * 0.6
            - d[3] * 26
            - abs(d[4]) * 0.6
            - max(0, drift[0]) * 0.9
            + gain * 1.5
        )
        return float(value) if value > 0.065 else None

    def retained(self, letter, trial):
        for w in (300, 700):
            stats = profiles.counters(
                self.masks,
                (letter.base[w][PAD:-PAD, PAD:-PAD], trial[w][PAD:-PAD, PAD:-PAD]),
            )
            if stats[2] or stats[8] or stats[5] < stats[4]:
                return False
        return True

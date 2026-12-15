"""Local application of a learned pen-end proposal on a generated outline."""

import numpy as np

from cap_data import descriptor
from cap_graft import fresh, patch
from cap_survey import find
from kana_fit import cubic
from kana_master import paths
from kana_atlas import compatible


def simple(z):
    # Don't consume an additional hook on the way to the end. For a
    # simple cap the height goes from 0 to 1 and back to 0 once.
    u = np.diff(z.reshape(-1, 2), axis=0)
    turn = np.diff(np.unwrap(np.arctan2(u[:, 1], u[:, 0])))
    return abs(u[:, 1]).sum() < 2.065 and abs(u[:, 0]).sum() < 1.94 and abs(turn).sum() < 5.0


class Splice:
    def __init__(self, c, shape):
        self.c = c
        self.shape = shape
        x, sizes = cubic(shape)
        self.x = x
        self.rings = np.split(x, np.cumsum(sizes)[:-1])
        self.paths, self.slices = find(self.rings)
        self.keys = np.array([descriptor(s, self.paths[s.ring], c) for s in self.slices]).reshape(
            -1, 104
        )

    def predict(self, artist, refs, mode="soft"):
        labels, table = refs
        mask = (
            np.broadcast_to((np.asarray(labels) != self.c)[None], (len(self.slices), len(table)))
            if labels
            else None
        )
        v, w = artist.predict(self.keys, table, mask, mode)
        records = []
        for s, t, a in zip(self.slices, v, w, strict=True):
            ids = np.argsort(-a)
            records.append(
                dict(
                    location=s.base.tolist(),
                    axis=s.axis.tolist(),
                    size=s.size,
                    quality=s.quality,
                    strength=float(a[ids[0]]),
                    keep=float(a[-1]),
                    sources=[(labels[j], int(j), float(a[j])) for j in ids if j < len(labels)][:3],
                )
            )
        return v, records

    def apply(self, v, records, amount, black, white, press, flags=None):
        active = []
        trace = []
        accepted = [[] for _ in self.rings]
        curves = self.rings.copy()
        for i, (s, t, r) in enumerate(zip(self.slices, v, records, strict=True)):
            ok = (
                (s.quality > 0.67 and s.size >= 3.15 and simple(self.keys[i, 22:]))
                if flags is None
                else i in flags
            )
            trace.append(None)
            if not ok:
                continue
            q = s.ring
            splice = fresh(self.rings[q], self.paths[q], s, t, amount)
            if splice is None:
                continue
            chosen = accepted[q] + [splice]
            curve = patch(self.rings[q], chosen)
            if curve is None:
                continue
            new = curves.copy()
            new[q] = curve
            if not press.apply(np.concatenate(new), [len(p) for p in new], black, mode=6):
                continue
            curves = new
            accepted[q] = chosen
            active.append(i)
            trace[i] = [float(h) for h in splice[:2]]
        out = paths(np.concatenate(curves), list(map(len, curves)))
        if not active or not compatible(out, [black, white]):
            return self.shape, [], [None] * len(trace)
        return out, active, trace

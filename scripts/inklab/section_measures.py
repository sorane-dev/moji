"""Measure local width success and whole connectedness on reprinted fonts."""

from dataclasses import dataclass
import numpy as np
from scipy.special import expit
from scipy.stats import rankdata

from shore import matched, plane
from stroke_section import Slabs, align


def count_links(origin, pairs, target):
    hit = matched(origin, plane(target))
    u, v = pairs.T
    used = hit[u].any(1) & hit[v].any(1)
    joined = (hit[u] & hit[v]).any(1)
    return np.where(used, joined.astype(int), -1)


def confusion(truth, logits):
    result = {}
    use = truth >= 0
    for name, score in logits.items():
        z = score[use]
        y = truth[use].astype(bool)
        p = expit(z)
        pred = p >= 0.5
        n = int(y.sum())
        m = int((~y).sum())
        result[name] = dict(
            n=len(p),
            positive=n,
            wrong=int(np.sum(y != pred)),
            join=int(np.sum(~y & pred)),
            miss=int(np.sum(y & ~pred)),
            cross=float(np.mean(np.logaddexp(0.0, np.where(y, -z, z)))),
            brier=float(np.mean((p - y) ** 2)),
            auc=float((rankdata(p)[y].sum() - n * (n + 1) * 0.5) / (n * m)) if n * m else None,
        )
    return result


@dataclass
class Stable:
    src: Slabs
    axis: int
    s: np.ndarray
    use: np.ndarray
    widths: np.ndarray

    @classmethod
    def measure(cls, regular, target, axis, s):
        x = Slabs.read(regular.T if axis else regular)
        y = Slabs.read(target.T if axis else target)
        if not len(x.lo) or not len(y.lo):
            raise ValueError("missing comparison print")
        index, ok, _ = align(x, y, s, axis)
        edge, span = x.characterize()
        use = ok & edge & (span >= 5.0) & (x.hi - x.lo <= 19.0)
        return cls(x, axis, s, use, (y.hi - y.lo)[index[use]])

    def check(self, print_):
        if not len(self.widths):
            return [0, 0, 0, 0.0]
        t = Slabs.read(print_.T if self.axis else print_)
        if not len(t.lo):
            return [len(self.widths), 0, 0, 0.0]
        ix, ok, _ = align(self.src, t, self.s, self.axis)
        found = ok[self.use]
        error = abs((t.hi - t.lo)[ix[self.use]] - self.widths)[found]
        return [len(self.widths), int(found.sum()), int((error <= 0.5).sum()), float(error.sum())]


def estimate(lines):
    n, k, h, e = np.array(lines).sum(0)
    return dict(
        tested=int(n),
        measured=int(k),
        close=int(h),
        absolute=e,
        retained=k / n if n else np.nan,
        accurate=h / n if n else np.nan,
        conditional=e / k if k else np.nan,
    )

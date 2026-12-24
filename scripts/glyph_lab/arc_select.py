"""Choose an encoding for each glyph with an upper bound on the whole OTC."""

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from arc_build import COUNTS, GROUPS, UPM
from fit_roster import require


@dataclass
class Candidate:
    directory: Path
    gid: np.ndarray
    status: np.ndarray
    keep: np.ndarray
    score: np.ndarray
    size: np.ndarray
    offset: np.ndarray
    units: int


def open_bank(path):
    metrics = np.loadtxt(path / "fit.tsv", dtype=np.int32, skiprows=1, ndmin=2)
    n = len(metrics)
    require(n > 0 and metrics.shape[1] == 9 and metrics[0, 0] >= 0, "invalid candidate table")
    require(
        np.isin(metrics[:, 3], (0, 1)).all() and np.all((metrics[:, 4:] >= 0) & (metrics[:, 4:] <= 65534)),
        "invalid midpoint or score",
    )
    require(np.array_equal(np.fromfile(path / "mid.keep", dtype="u1"), metrics[:, 3]), "midpoint mismatch")
    b = path / "tables"
    with (b / "boxes.tsv").open() as stream:
        units, count, _ = map(int, stream.readline().split())
        points = np.loadtxt(stream, usecols=5, dtype=np.int64, ndmin=1)
    require(n == len(points) == count and np.all(np.diff(metrics[:, 0]) > 0), "bad glyph ID order")
    require(np.all((points >= 0) & (points <= 32760)), "bad point counts")
    offset = 12 + np.cumsum(np.insert(4 + 17 * points, 0, 0))
    data = path / "source.bgv"
    with data.open("rb") as src:
        require(src.read(12) == struct.pack("<4sII", b"BGV1", units, n), "bad outline header")
    require(offset[-1] == data.stat().st_size, "incomplete outlines")
    loca = np.fromfile(b / "loca", ">u4").astype(np.int64)
    gvar = np.fromfile(b / "gvar", ">u4", offset=20, count=n + 1).astype(np.int64)
    require(loca.size == gvar.size == n + 1, "bad offsets")
    require(
        loca[-1] == (b / "glyf").stat().st_size
        and gvar[-1] + 26 + 4 * (n + 1) == (b / "gvar").stat().st_size,
        "bad size",
    )
    require(
        loca[0] == gvar[0] == 0 and np.all(np.diff(loca) >= 0) and np.all(np.diff(gvar) >= 0),
        "non-monotone offsets",
    )
    size = np.diff(loca + gvar) + 8
    return Candidate(
        path, metrics[:, 0], metrics[:, 2], metrics[:, 3], metrics[:, 4:9], size, offset, units
    )


def cost(score):
    error = 65534 - score.astype(float)
    # Prioritize Regular, then the two ends of the axis. Charge extra for
    # slack in the worst sample. Isolated poor shapes need more points.
    average = (error * np.array([0.235, 0.30, 0.135, 0.10, 0.23])).sum(-1)
    worst = error.max(-1)
    return 0.82 * average + 0.18 * worst + np.maximum(0, worst - 620) ** 2 / 420


class Pool:
    def __init__(self, banks, gids):
        require(len(banks) > 0 and len(gids) > 0 and np.all(np.diff(gids) > 0), "empty or unordered pool")
        self.banks = banks
        self.gids = gids
        n = len(gids)
        m = len(banks)
        self.index = np.full((m, n), -1, dtype=np.int32)
        self.error = np.full((m, n), np.inf)
        self.size = np.zeros((m, n), dtype=np.int32)
        self.score = np.zeros((m, n, 5), dtype=np.int32)
        self.keep = np.zeros((m, n), dtype=np.uint8)
        for i, b in enumerate(banks):
            at = np.searchsorted(gids, b.gid)
            require(
                np.all(at < n) and np.array_equal(gids[at], b.gid) and b.units == banks[0].units,
                "mismatched glyphs",
            )
            self.index[i, at] = np.arange(len(at))
            self.size[i, at] = b.size
            self.error[i, at] = np.where(b.status >= 0, cost(b.score), np.inf)
            self.score[i, at] = b.score
            self.keep[i, at] = b.keep
        self.ids = np.arange(n)

    def misses(self):
        return ~np.isfinite(self.error.min(0))

    def select(self, rate):
        return np.argmin(self.error + rate * self.size, axis=0)

    def usage(self, choice):
        return self.size[choice, self.ids].sum()

    def write(self, choice, root):
        require(np.array_equal(self.gids, self.ids) and not self.misses().any(), "incomplete pool")
        require(
            self.banks[0].units == UPM and np.isfinite(self.error[choice, self.ids]).all(), "unsafe outline"
        )
        root.mkdir(exist_ok=True, parents=True)
        self.keep[choice, self.ids].tofile(root / "mid.keep")
        part = [b""] * len(choice)
        for i, bank in enumerate(self.banks):
            data = (bank.directory / "source.bgv").read_bytes()
            for gid in np.flatnonzero(choice == i):
                k = self.index[i, gid]
                require(k >= 0 and bank.gid[k] == gid, "unaligned record")
                part[gid] = data[bank.offset[k] : bank.offset[k + 1]]
        require(all(part), "empty records")
        with (root / "source.bgv").open("wb") as stream:
            stream.write(struct.pack("<4sII", b"BGV1", UPM, len(choice)))
            stream.writelines(part)
        np.savetxt(
            root / "choice.tsv",
            np.column_stack(
                (
                    self.ids,
                    choice,
                    self.size[choice, self.ids],
                    self.keep[choice, self.ids],
                    self.score[choice, self.ids],
                )
            ),
            fmt="%d",
            delimiter="\t",
            comments="",
            header="gid\tbank\tbytes\tmid\ti300\ti400\ti500\ti600\ti700",
        )


def pools(root, style, labels, pilot=False):
    result = {}
    for idx, g in enumerate(GROUPS):
        paths = [root / tag / (style + "-" + g) for tag in labels]
        require(len(labels) > 0 and len(set(labels)) == len(labels), "need distinct candidate labels")
        items = [open_bank(p) for p in paths]
        gids = items[0].gid if pilot else np.arange(COUNTS[idx])
        result[g] = Pool(items, gids)
    return result


def optimize(banks, budget, minimum_rate=0):
    require(banks and all(not p.misses().any() for p in banks.values()), "unresolved contours")

    def assign(rate):
        v = {g: p.select(rate) for g, p in banks.items()}
        return sum(p.usage(v[g]) for g, p in banks.items()), v

    lo, hi = minimum_rate, 1000000.0
    require(assign(hi)[0] <= budget, "size target unreachable from available candidates")
    if assign(lo)[0] > budget:
        for _ in range(48):
            mid = (lo + hi) / 2
            if assign(mid)[0] > budget:
                lo = mid
            else:
                hi = mid
    else:
        hi = lo
    size, result = assign(hi)
    return result, int(size), hi

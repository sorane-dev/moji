"""Handle almost stationary straight strokes identified by the axis audit."""

import argparse
import struct
from pathlib import Path

import numpy as np

from fit_roster import require
from pan_plan import store

POINT = np.dtype([("mat", "<i2", (4, 2)), ("flags", "u1")])


def stream(data):
    version, units, count = struct.unpack_from("<4sII", data)
    require(version == b"BGV1" and 16 <= units <= 16384, "invalid master stream")
    pos = 12
    for i in range(count):
        (n,) = struct.unpack_from("<I", data, pos)
        pos += 4
        yield i, np.frombuffer(data, dtype=POINT, count=n, offset=pos)
        pos += n * POINT.itemsize
    require(pos == len(data), "unexpected stream length")


def adjust(src, report, dest):
    data = bytearray(src.read_bytes())
    rows = np.loadtxt(report, skiprows=1)
    log = {}
    for i, p in stream(data):
        if not i or not len(p) or rows[i, 11] == 0:
            continue
        require(i == rows[i, 0], "misordered GIDs")
        m = p["mat"]
        before = m.copy()
        if not np.any(m[:, 1]) and np.any(m[:, 3]):
            # Light rounded to the neutral outline. Recover the smallest
            # representable opposing displacement on the strongest points.
            b = m[:, 3]
            m[:, 1] = np.where(abs(b) == np.max(abs(b)), -np.sign(b), 0)
        if rows[i, 8] > 0:
            # A one-unit disagreement in the motion of the two ends of a
            # horizontal stroke can reverse ink change between 400 and 500.
            require(np.all(p["flags"] & 1), "unexpected reversal outside line glyphs")
            start = 0
            for last in np.flatnonzero(p["flags"] & 128):
                s = m[start : last + 1]
                if np.ptp(s[:, 0, 0]) > 4 * np.ptp(s[:, 0, 1]) and np.ptp(s[:, 2, 1]) <= 1:
                    s[:, 2, 1] = np.rint(s[:, 2, 1].mean())
                start = last + 1
        if not np.array_equal(before, m):
            log[i] = np.argwhere(before != m).tolist()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    store(dest.with_suffix(".edits.json"), log)
    print(dest.name, log, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("src", "report", "dest"):
        p.add_argument(name, type=Path)
    adjust(**vars(p.parse_args()))

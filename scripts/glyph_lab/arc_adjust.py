"""Bounded last resort for nearly stationary outlines.

Very small changes in total area can be obscured by coordinate rounding
in the decoder. Move one component of one non-default control point at
a time, no more than one design unit away from the existing fit.
"""

import struct
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from arc_batch import HEADER
from arc_build import PEAK, UPM
from arc_preflight import probe_font, swept
from arc_recipe import run
from fit_roster import require

POINT = struct.Struct("<8hB")
WEIGHTS = (300, 400, 500, 600, 700)


def neighbors(base, current, keep):
    yield current
    for i in range(len(base)):
        for j in (2, 3, 4, 5, 6, 7) if keep else (2, 3, 6, 7):
            for amount in (-1, 1):
                value = current[i, j] + amount
                if abs(value - base[i, j]) > 1:
                    continue
                choice = current.copy()
                choice[i, j] = value
                yield choice


def serialize(points):
    return struct.pack("<I", len(points)) + b"".join(POINT.pack(*v) for v in points)


def test(folder, tools, style, old, index, gid, variants, keep, margin):
    n = len(variants)
    path = folder / "source.bgv"
    mid = folder / "mid.keep"
    with path.open("wb") as stream:
        stream.write(HEADER.pack(b"BGV1", UPM, n))
        stream.writelines(serialize(p) for p in variants)
    mid.write_bytes(bytes([int(keep)]) * n)
    (folder / "fit.tsv").write_text("gid\n" + (str(gid) + "\n") * n)
    bad = swept(path, mid, folder / "changes.sweep", tools, n, margin)
    run(tools / "compact_sfnt", path, folder, PEAK[style], 0, mid)
    probe_font(folder, style, n)
    scan = folder / "changes.tsv"
    run(tools / "compact_audit", folder / "trial.ttf", 0, 1, 1, scan)
    a = np.loadtxt(scan, skiprows=1, ndmin=2)
    require(a.shape == (n, 15) and np.array_equal(a[:, 0], np.arange(n)), "bad repair audit")
    bad |= (a[:, 3:8] != 0).any(1) | (np.diff(a[:, 10:], axis=1) <= 0).any(1)
    scores = []
    for px in (128, 256):
        run(tools / "arc_compare", folder, old, index, PEAK[style], px, *WEIGHTS)
        stats = np.loadtxt(folder / f"cmp-{px}.tsv", dtype=int, ndmin=2)
        require(stats.shape == (n, 11) and np.all(stats[:, 0] == gid), "bad repair reference")
        scores.append(stats[:, 1::2])
    return bad, a[:, 8], a[:, 9], np.column_stack(scores)


def adjust(raw, keep, style, old, index, gid, tools, qa, margin):
    require(gid > 0, "missing .notdef fit")
    base = np.asarray(list(POINT.iter_unpack(raw[4:])), dtype=np.int32)
    require(len(base) == struct.unpack_from("<I", raw)[0] and 0 < len(base) <= 512, "invalid repair size")
    current = base
    with TemporaryDirectory(dir=qa) as name:
        for turn in range(24):
            choices = list(neighbors(base, current, keep))
            bad, count, worst, scores = test(
                Path(name), tools, style, old, index, gid, choices, keep, margin
            )
            if turn == 0:
                require(not bad[0] and count[0] > 0, "unexpected cause for motion retry")
                start = scores[0]
                origin = int(count[0])
            # A minute movement must not spoil an otherwise good fit.
            bad |= (scores < start - 80).any(1)
            distance = np.array([np.count_nonzero(p - base) for p in choices])
            loss = np.maximum(start - scores, 0)
            # Prefer the smallest edit that keeps the mean match, and
            # avoid trading a large single loss for tiny gains elsewhere.
            gain = scores.sum(1) - start.sum()
            merit = -gain + np.maximum(0, -gain) * 2 + np.maximum(loss.max(1) - 16, 0) * 4 + distance * 3
            key = np.lexsort((np.arange(len(choices)), distance, loss.sum(1), merit, worst, count, bad))
            j = key[0]
            print(
                "adjust", index, gid, turn, int(count[j]), worst[j], int(j), scores[j] - start, flush=True
            )
            if j == 0 or bad[j]:
                if bad[0] or count[0]:
                    break
                changes = np.argwhere(current != base)
                log = dict(
                    gid=int(gid),
                    initial_reversals=origin,
                    initial_scores=start.tolist(),
                    adjusted_scores=scores[j].tolist(),
                    edits=[[int(i), int(k), int(current[i, k] - base[i, k])] for i, k in changes],
                )
                return serialize(current), log
            current = choices[j]
    raise ValueError(f"no monotone fit for {index} glyph {gid}")


def locate(stream, gid):
    stream.seek(0)
    magic, units, count = HEADER.unpack(stream.read(HEADER.size))
    require(magic == b"BGV1" and units == UPM and 0 <= gid < count, "bad motion repair input")
    for _ in range(gid):
        n = struct.unpack("<I", stream.read(4))[0]
        stream.seek(POINT.size * n, 1)
    pos = stream.tell()
    header = stream.read(4)
    n = struct.unpack("<I", header)[0]
    return pos, header + stream.read(POINT.size * n)


def resolve_motion(master, style, old, index, gid, tools, qa, margin):
    with (master / "source.bgv").open("rb") as stream:
        _, raw = locate(stream, gid)
    keep = (master / "mid.keep").read_bytes()[gid]
    after, record = adjust(raw, keep, style, old, index, gid, tools, qa, margin)
    return raw, after, record


def apply_motion(master, repairs):
    logs = []
    if not repairs:
        return logs
    with (master / "source.bgv").open("r+b") as stream:
        for gid, (original, revised, record) in sorted(repairs.items()):
            offset, raw = locate(stream, gid)
            require(original == raw and len(raw) == len(revised), "different motion input")
            stream.seek(offset)
            stream.write(revised)
            logs.append(record)
    return logs

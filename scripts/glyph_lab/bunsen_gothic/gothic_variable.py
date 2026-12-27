"""Infer and constrain variable weight movement for a fully checked MJ Regular."""

from __future__ import annotations

import argparse
import itertools
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTCollection, TTFont, newTable

if __package__:
    from . import build_vf_gothic as vf
    from .gothic_cache import Chunk, fingerprint
    from .gothic_data import digest, save
    from .gothic_motion import variations
else:
    import build_vf_gothic as vf
    from gothic_cache import Chunk, fingerprint
    from gothic_data import digest, save
    from gothic_motion import variations


def active(font):
    for gid, name in enumerate(font.getGlyphOrder()):
        g = font["glyf"][name]
        if g.numberOfContours < 0:
            raise ValueError(f"Unexpected composite in MJ face {gid} {name}")
        if g.numberOfContours:
            yield gid, g


def chunks(args, font):
    key = fingerprint(
        args.motion,
        args.out / "Regular.ttf",
        args.binary,
        device=args.device,
        extract=digest(Path(vf.__file__)),
        kind="canonical-cues-v2",
        factors=vf.FACTORS.tolist(),
        gains=vf.GAINS.tolist(),
        scales=vf.SCALES,
        side=vf.SIDE,
        size=vf.SOURCE,
        orientation=digest(Path(__file__).with_name("gothic_motion.py")),
    )
    for idx, group in enumerate(itertools.batched(active(font), 1024)):
        ids, glyphs = zip(*group, strict=True)
        lengths = tuple(len(g.coordinates) for g in glyphs)
        yield (
            Chunk(args.out / "motion" / f"axis-{idx:03d}.npz", key, ids, lengths),
            glyphs,
        )


def evaluate_motion(args, chunk, glyphs, parts):
    x = np.vstack([p[0] for p in parts])
    meta = [row for _, rows in parts for row in rows]
    y = vf.run_motion(x, device=args.device, model=args.motion, binary=args.binary)
    off = 0
    full = []
    for gid, n, g, (i, count, on) in zip(
        chunk.gids, chunk.lengths, glyphs, meta, strict=True
    ):
        if gid != i or count != n:
            raise ValueError(f"Unpaired motion data for GID {gid}")
        full.append(
            vf.expand_oncurve_deltas(n, on, y[off : off + len(on)], g.endPtsOfContours)
        )
        off += len(on)
    if off != len(y):
        raise ValueError("Unused on-curve predictions")
    chunk.write(deltas=np.vstack(full))
    return off


def infer(args):
    """Overlap extraction of the next glyph batch with one inference subprocess."""
    start = time.monotonic()
    path = args.out / "Regular.ttf"
    pending = None
    previous = path
    with (
        TTFont(path, lazy=True) as font,
        ProcessPoolExecutor(max_workers=args.workers) as pool,
        ThreadPoolExecutor(max_workers=1) as predictor,
    ):
        for chunk, gs in chunks(args, font):
            if chunk.ready():
                continue
            points = [
                (i, list(g.coordinates), list(g.flags), list(g.endPtsOfContours))
                for i, g in zip(chunk.gids, gs, strict=True)
            ]
            width = (len(points) + args.workers - 1) // args.workers
            batches = [
                (str(path), points[k : k + width]) for k in range(0, len(gs), width)
            ]
            rows = list(pool.map(vf.worker_extract, batches))
            if pending:
                print(
                    previous.name,
                    pending.result(),
                    round(time.monotonic() - start, 1),
                    flush=True,
                )
            previous = chunk.path
            pending = predictor.submit(evaluate_motion, args, chunk, gs, rows)
        if pending:
            print(
                previous.name,
                pending.result(),
                round(time.monotonic() - start, 1),
                flush=True,
            )


def apply_motion(record):
    g, d = record
    return variations(g, d)


def jobs(args, font):
    for chunk, gs in chunks(args, font):
        data = chunk.read()["deltas"]
        offset = 0
        for gid, g, count in zip(chunk.gids, gs, chunk.lengths, strict=True):
            yield gid, g, data[offset : offset + count]
            offset += count


def build(args):
    start = time.monotonic()
    path = args.out / "Regular.ttf"
    log = {}
    scales = Counter()
    with (
        TTFont(path, lazy=True, recalcTimestamp=False) as font,
        TTCollection(args.base, lazy=True) as collection,
    ):
        if len(collection.fonts) != 2:
            raise ValueError("Expected MJ and GJ in the base collection")
        base = collection.fonts[0]
        if font.getGlyphOrder() != base.getGlyphOrder():
            raise ValueError("GID order differs from the base")
        for tag in ("fvar", "avar", "STAT", "HVAR", "name"):
            font[tag] = base[tag]
        gv = newTable("gvar")
        gv.version = 1
        gv.reserved = 0
        gv.variations = {n: [] for n in font.getGlyphOrder()}
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for batch in itertools.batched(jobs(args, font), 1024):
                moves = pool.map(
                    apply_motion, ((g, d) for _, g, d in batch), chunksize=8
                )
                for (gid, _, _), (tv, stats) in zip(batch, moves, strict=True):
                    gv.variations[font.getGlyphName(gid)] = tv
                    log[gid] = stats
                    scales.update(str(row["scale"]) for row in stats)
                print(
                    len(log),
                    round(time.monotonic() - start, 1),
                    dict(scales),
                    flush=True,
                )
        font["gvar"] = gv
        save(args.out / "axis.json", log)
        # The caller must recheck the entire serialized collection. Do not ship this intermediate file.
        proof = TTCollection()
        collection.fonts[1].recalcTimestamp = False
        proof.fonts = [font, collection.fonts[1]]
        with tempfile.TemporaryDirectory(dir=args.out) as folder:
            dest = Path(folder) / "axis.otc"
            proof.save(dest, shareTables=False)
            dest.replace(args.out / "axis.otc")
    return int(any(rec["scale"] <= 0 for stats in log.values() for rec in stats))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("infer", "build"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--base", type=Path, help="Two-face variable collection for metadata and GJ"
    )
    p.add_argument("--motion", type=Path, default=vf.CKPT)
    p.add_argument("--binary", type=Path, default=vf.GLYPH_MOTION)
    p.add_argument("--device", choices=("wgpu", "flex"), default="flex")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.workers < 1 or (args.stage == "build" and not args.base):
        p.error("Use positive --workers and a --base when building")
    cv2.setNumThreads(1)
    if args.stage == "infer":
        infer(args)
    else:
        return build(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

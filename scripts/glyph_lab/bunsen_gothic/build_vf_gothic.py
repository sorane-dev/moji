#!/usr/bin/env python3
"""Add variable weight (wght 300..700) gvar/fvar/avar to BunsenGothic-MJ-v2-Regular.ttf
using model-gothic/epoch-026.bpk (glyph_motion --device flex --spatial).

Supports resumable chunked inference (`infer --max-chunks N`) and `build`.
"""

import argparse
import subprocess
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._a_v_a_r import table__a_v_a_r
from fontTools.ttLib.tables._f_v_a_r import Axis, NamedInstance, table__f_v_a_r
from fontTools.ttLib.tables._g_v_a_r import table__g_v_a_r
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from .gothic_cache import Chunk, fingerprint
    from .gothic_quality import render
else:
    from gothic_cache import Chunk, fingerprint
    from gothic_quality import render

ROOT = Path("work/bunsen-gothic-proto")
IN_TTF = ROOT / "BunsenGothic-MJ-v2-Regular.ttf"
OUT_TTF = ROOT / "BunsenGothic-MJ-v2-VF.ttf"
CKPT = (
    ROOT
    / "sources/models/Bunsen-Models-v0.10.0/switch-book/pan/model-gothic/epoch-026.bpk"
)
GLYPH_MOTION = Path("target/release/examples/glyph_motion")

SIDE = 16
SOURCE = 400
SCALES = (2.5, 8.0, 24.0)
FACTORS = np.array([8.0, 11.0, 32.0], dtype=np.float32)
GAINS = np.array([1.09, 1.12, 1.12], dtype=np.float32)
CHUNK_SIZE = 4000


def render_400(face, gid):
    return render(face, gid, SOURCE)


def contour_features_oncurve(ink_400, coords_list, flags_list, end_pts):
    """Extract 784-byte motion_data features for on-curve points only."""
    xy_all = np.array(coords_list, dtype=np.float64) * (1000.0 / 2048.0)
    xy_all[:, 1] = 880.0 - xy_all[:, 1]
    flags_arr = np.array(flags_list, dtype=np.uint8) & 1

    pos_parts = []
    cue_parts = []
    on_indices = []
    start = 0
    for end in end_pts:
        p = xy_all[start : end + 1]
        on = flags_arr[start : end + 1]
        k = len(p)
        idx_on = np.flatnonzero(on == 1)
        if len(idx_on) == 0:
            idx_on = np.arange(k)
        on_indices.append(start + idx_on)
        start = end + 1

        prev_p = np.roll(p, 1, axis=0)[idx_on]
        next_p = np.roll(p, -1, axis=0)[idx_on]
        cur_p = p[idx_on]
        inward = prev_p - cur_p
        outward = next_p - cur_p
        v = np.stack((inward, outward), axis=1)
        sizes = np.linalg.norm(v, axis=2)
        unit = v / np.maximum(sizes[:, :, None], 0.01)
        unit_flat = unit.reshape(len(idx_on), 4)
        prev_is_curve = (np.roll(on, 1)[idx_on] == 0).astype(np.float64)
        next_is_curve = (np.roll(on, -1)[idx_on] == 0).astype(np.float64)
        cue = np.zeros((len(idx_on), 16), dtype=np.float64)
        cue[:, :2] = cur_p / 500.0 - 1.0
        cue[:, 2:6] = unit_flat
        cue[:, 6:8] = np.clip(np.log2(sizes + 1.0) / 4.0 - 1.0, -1.0, 1.0)
        cue[:, 8] = 2.0 * prev_is_curve - 1.0
        cue[:, 9] = 2.0 * next_is_curve - 1.0
        cue[:, 10] = 1.0
        cue[:, 11:15] = unit_flat
        cue[:, 15] = (unit_flat[:, :2] * unit_flat[:, 2:]).sum(1)
        pos_parts.append(cur_p)
        cue_parts.append(np.rint(127.5 + 127.5 * cue).clip(0, 255).astype(np.uint8))

    pos = np.vstack(pos_parts)
    guide = np.vstack(cue_parts)

    half = np.arange(SIDE, dtype=np.float32) - (SIDE - 1) / 2.0
    grid = np.stack(np.meshgrid(half, half), axis=2).reshape(1, -1, 2)
    outputs = []
    for scale in SCALES:
        width = round(1000.0 / scale)
        tile = (
            ink_400
            if width == SOURCE
            else cv2.resize(ink_400, (width, width), interpolation=cv2.INTER_AREA)
        )
        loc = pos.astype(np.float32)[:, None, :] * (width / 1000.0) + grid - 0.5
        outputs.append(
            cv2.remap(tile, loc, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        )
    return np.column_stack((*outputs, guide)), np.concatenate(on_indices)


def worker_extract(args):
    ttf_path, batch_items = args
    cv2.setNumThreads(1)
    face = ft.Face(str(ttf_path))
    feats = []
    meta = []
    for gid, coords, flags, end_pts in batch_items:
        ink = render_400(face, gid)
        f, on_idx = contour_features_oncurve(ink, coords, flags, end_pts)
        feats.append(f)
        meta.append((gid, len(coords), on_idx))
    return np.vstack(feats), meta


def run_motion(x):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        x.tofile(d / "in.raw")
        subprocess.run(
            [
                str(GLYPH_MOTION),
                "--initial",
                str(CKPT),
                "--input",
                str(d / "in.raw"),
                "--out",
                str(d / "out.raw"),
                "--device",
                "flex",
                "--batch",
                "4096",
                "--spatial",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        y = np.fromfile(d / "out.raw", "<f4").reshape(len(x), 3, 2)
    return y * (FACTORS * GAINS)[None, :, None]


def expand_oncurve_deltas(n_total, on_idx, y_on, end_pts):
    """Interpolate off-curve point deltas from neighboring on-curve points."""
    full = np.zeros((n_total, 3, 2), dtype=np.float32)
    full[on_idx] = y_on
    on_set = set(on_idx.tolist())
    start = 0
    for end in end_pts:
        k = end - start + 1
        c_on = [i - start for i in range(start, end + 1) if i in on_set]
        if 0 < len(c_on) < k:
            for i in range(k):
                if (start + i) not in on_set:
                    # Find nearest previous & next on-curve point in contour
                    prev_i = max([c for c in c_on if c < i], default=c_on[-1])
                    next_i = min([c for c in c_on if c > i], default=c_on[0])
                    full[start + i] = 0.5 * (
                        full[start + prev_i] + full[start + next_i]
                    )
        start = end + 1
    return full


def get_active(tt):
    glyf = tt["glyf"]
    order = tt.getGlyphOrder()
    active = []
    for gid, gname in enumerate(order):
        g = glyf[gname]
        if hasattr(g, "coordinates") and len(g.coordinates) > 0 and not g.isComposite():
            active.append(
                (gid, list(g.coordinates), list(g.flags), list(g.endPtsOfContours))
            )
    return active


def motion_chunks(active):
    # The full input TTF hash covers coordinates, on-curve flags, endpoints and metrics.
    key = fingerprint(
        CKPT,
        IN_TTF,
        GLYPH_MOTION,
        kind="motion-v1",
        scales=SCALES,
        factors=FACTORS.tolist(),
        gains=GAINS.tolist(),
        side=SIDE,
        size=SOURCE,
        device="flex",
    )
    for start in range(0, len(active), CHUNK_SIZE):
        batch = active[start : start + CHUNK_SIZE]
        yield (
            Chunk(
                ROOT / "motion_chunks" / f"mchunk_{start:05d}.npz",
                key,
                tuple(row[0] for row in batch),
                tuple(len(row[1]) for row in batch),
            ),
            batch,
        )


def stage_infer(max_chunks=None):
    t0 = time.time()
    tt = TTFont(IN_TTF, lazy=False)
    active = get_active(tt)
    total = len(active)
    print(f"Active glyphs: {total}")

    ran = 0
    for i, (chunk, batch) in enumerate(motion_chunks(active)):
        start = i * CHUNK_SIZE
        if chunk.ready():
            continue
        if max_chunks is not None and ran >= max_chunks:
            print(f"Reached max_chunks={max_chunks}, stopping cleanly.")
            break
        sub_size = (len(batch) + 3) // 4
        sub_batches = [
            (str(IN_TTF), batch[k * sub_size : (k + 1) * sub_size])
            for k in range(4)
            if k * sub_size < len(batch)
        ]
        with ProcessPoolExecutor(max_workers=4) as ex:
            res = list(ex.map(worker_extract, sub_batches))
        x_cat = np.vstack([r[0] for r in res])
        meta = [m for r in res for m in r[1]]
        y_cat = run_motion(x_cat)

        gids = []
        lengths = []
        deltas = []
        off = 0
        for (gid, n_tot, on_idx), (_, _, _, end_pts) in zip(meta, batch, strict=True):
            n_on = len(on_idx)
            y_on = y_cat[off : off + n_on]
            off += n_on
            full = expand_oncurve_deltas(n_tot, on_idx, y_on, end_pts)
            gids.append(gid)
            lengths.append(n_tot)
            deltas.append(full)
        if (
            tuple(gids) != chunk.gids
            or tuple(lengths) != chunk.lengths
            or off != len(y_cat)
        ):
            raise ValueError(f"Motion order or point mismatch for {chunk.path}")
        chunk.write(deltas=np.vstack(deltas))
        ran += 1
        done = min(start + CHUNK_SIZE, total)
        elapsed = time.time() - t0
        rate = (ran * CHUNK_SIZE) / elapsed if elapsed > 0 else 0
        eta = (total - done) / rate if rate > 0 else 0
        print(
            f"  Motion {done}/{total} ({elapsed:.1f}s, {rate:.1f} glyphs/s, ETA {eta / 60:.1f}m)",
            flush=True,
        )


def signed_area_total(xy, end_pts):
    total = 0.0
    start = 0
    for end in end_pts:
        p = xy[start : end + 1]
        start = end + 1
        if len(p) >= 3:
            total += 0.5 * float(
                np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])
            )
    return total


def stage_build():
    t0 = time.time()
    tt = TTFont(IN_TTF, lazy=False)
    order = tt.getGlyphOrder()
    active = get_active(tt)

    all_deltas = {}
    for chunk, _ in motion_chunks(active):
        deltas = chunk.read()["deltas"]
        off = 0
        for gid, n in zip(chunk.gids, chunk.lengths, strict=True):
            all_deltas[gid] = deltas[off : off + n]
            off += n
    print(f"Loaded motion deltas for {len(all_deltas)} / {len(active)} glyphs")

    fvar = table__f_v_a_r()
    axis = Axis()
    axis.axisTag = "wght"
    axis.minValue = 300.0
    axis.defaultValue = 400.0
    axis.maxValue = 700.0
    axis.axisNameID = 256
    fvar.axes = [axis]

    name_table = tt["name"]
    name_table.setName("Weight", 256, 3, 1, 0x409)
    instances = [
        ("Light", 300.0, 257),
        ("Regular", 400.0, 258),
        ("Medium", 500.0, 259),
        ("SemiBold", 600.0, 260),
        ("Bold", 700.0, 261),
    ]
    for label, val, nid in instances:
        name_table.setName(label, nid, 3, 1, 0x409)
        inst = NamedInstance()
        inst.subfamilyNameID = nid
        inst.coordinates = {"wght": val}
        fvar.instances.append(inst)
    tt["fvar"] = fvar

    avar = table__a_v_a_r()
    avar.segments = {
        "wght": {-1.0: -1.0, 0.0: 0.0, 0.33331298828125: 7156 / 16384.0, 1.0: 1.0}
    }
    tt["avar"] = avar

    gvar = table__g_v_a_r()
    gvar.version = 1
    gvar.reserved = 0
    gvar.variations = {}

    scale_2048 = 2048.0 / 1000.0
    stats = Counter()
    for gid, coords, _, end_pts in active:
        gname = order[gid]
        base = np.array(coords, dtype=np.float64)
        base_area = abs(signed_area_total(base, end_pts))
        raw = all_deltas[gid]
        d300 = np.column_stack([raw[:, 0, 0] * scale_2048, -raw[:, 0, 1] * scale_2048])
        d700 = np.column_stack([raw[:, 2, 0] * scale_2048, -raw[:, 2, 1] * scale_2048])

        chosen_scale = 0.0
        for s in (1.0, 0.75, 0.5, 0.25, 0.0):
            a300 = abs(signed_area_total(base + d300 * s, end_pts))
            a700 = abs(signed_area_total(base + d700 * s, end_pts))
            if s == 0.0 or (a300 < base_area and a700 > base_area):
                chosen_scale = s
                break
        stats[f"scale_{chosen_scale}"] += 1

        if chosen_scale == 0.0:
            gvar.variations[gname] = []
        else:
            c300 = [
                (round(x * chosen_scale), round(y * chosen_scale)) for x, y in d300
            ] + [(0, 0)] * 4
            c700 = [
                (round(x * chosen_scale), round(y * chosen_scale)) for x, y in d700
            ] + [(0, 0)] * 4
            gvar.variations[gname] = [
                TupleVariation({"wght": (-1.0, -1.0, 0.0)}, c300),
                TupleVariation({"wght": (0.0, 1.0, 1.0)}, c700),
            ]

    for gname in order:
        if gname not in gvar.variations:
            gvar.variations[gname] = []

    tt["gvar"] = gvar
    tt.save(OUT_TTF)
    print(
        f"Saved {OUT_TTF} ({OUT_TTF.stat().st_size:,} bytes) in {time.time() - t0:.1f}s"
    )
    print("Scale stats:", dict(stats))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["infer", "build"])
    p.add_argument("--max-chunks", type=int)
    args = p.parse_args()
    if args.action == "infer":
        stage_infer(max_chunks=args.max_chunks)
    else:
        stage_build()


if __name__ == "__main__":
    main()

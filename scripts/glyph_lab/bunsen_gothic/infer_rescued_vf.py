#!/usr/bin/env python3
"""Infer variable weight deltas ONLY for newly rescued glyphs (not in motion_chunks/)."""

import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_vf_gothic as bvf

ROOT = Path("work/bunsen-gothic-proto")


def main():
    tt = TTFont(bvf.IN_TTF, lazy=False)
    active = bvf.get_active(tt)
    existing_gids = set()
    for cpath in sorted((ROOT / "motion_chunks").glob("mchunk_*.npz")):
        with np.load(cpath) as z:
            existing_gids.update(int(g) for g in z["gids"])

    missing = [item for item in active if item[0] not in existing_gids]
    print(f"Active={len(active)}, Reused={len(active) - len(missing)}, Missing={len(missing)}", flush=True)

    m2_dir = ROOT / "motion_chunks_rescued"
    m2_dir.mkdir(exist_ok=True)
    t0 = time.time()
    CHUNK = 2000
    for start in range(0, len(missing), CHUNK):
        cpath = m2_dir / f"rchunk_{start:05d}.npz"
        if cpath.exists():
            continue
        batch = missing[start : start + CHUNK]
        sub_size = (len(batch) + 3) // 4
        sub_batches = [
            (str(bvf.IN_TTF), batch[k * sub_size : (k + 1) * sub_size])
            for k in range(4)
            if k * sub_size < len(batch)
        ]
        with ProcessPoolExecutor(max_workers=4) as ex:
            res = list(ex.map(bvf.worker_extract, sub_batches))
        x_cat = np.vstack([r[0] for r in res])
        meta = [m for r in res for m in r[1]]
        y_cat = bvf.run_motion(x_cat)
        gids, lengths, deltas = [], [], []
        off = 0
        for (gid, n_tot, on_idx), (_, _, _, end_pts) in zip(meta, batch, strict=True):
            y_on = y_cat[off : off + len(on_idx)]
            off += len(on_idx)
            gids.append(gid)
            lengths.append(n_tot)
            deltas.append(bvf.expand_oncurve_deltas(n_tot, on_idx, y_on, end_pts))
        tmp = cpath.with_suffix(".tmp.npz")
        np.savez_compressed(
            tmp,
            gids=np.array(gids, np.uint32),
            lengths=np.array(lengths, np.uint32),
            deltas=np.vstack(deltas),
        )
        tmp.replace(cpath)
        print(f"  Rescued VF {min(start + CHUNK, len(missing))}/{len(missing)} ({time.time() - t0:.1f}s)", flush=True)


if __name__ == "__main__":
    main()

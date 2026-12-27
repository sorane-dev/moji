#!/usr/bin/env python3
"""Optimize gvar table of BunsenGothic-MJ-Release-VF.ttf using parallel IUP delta compaction,
rebuild BunsenGothic-VF.otc, and verify size (< 128 MB).
"""

import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont
from fontTools.varLib import iup

ROOT = Path("work/bunsen-gothic-proto")
IN_MJ = ROOT / "BunsenGothic-MJ-Release-VF.ttf"
OUT_MJ = ROOT / "BunsenGothic-MJ-Opt-VF.ttf"
KAGE_FB = ROOT / "tmp_kage_fb.ttf"
KAGE_GJ = ROOT / "tmp_kage_gj.ttf"
OUT_OTC = ROOT / "BunsenGothic-VF.otc"


def iup_worker(items):
    out = []
    tot = 0
    kept = 0
    for gname, coords, ends, tv_coords_list in items:
        n = len(coords)
        res_list = []
        for d in tv_coords_list:
            # A verified sparse tuple has already passed a check *after* IUP.
            # Recompressing it as though every delta were explicit discards that check.
            if len(d) != n or any(point is None for point in d):
                res_list.append(d)
                continue
            opt = iup.iup_delta_optimize(d, coords, ends, tolerance=0.0)
            kept_tv = sum(1 for x in opt if x is not None)
            tot += n
            if kept_tv <= int(n * 0.65) and list(iup.iup_delta(opt, coords, ends)) == list(d):
                kept += kept_tv
                res_list.append(opt)
            else:
                kept += n
                res_list.append(d)
        out.append((gname, res_list))
    return out, tot, kept


def main():
    t0 = time.time()
    print("Loading Face 0 VF...", flush=True)
    tt = TTFont(IN_MJ, lazy=False)
    glyf = tt["glyf"]
    hmtx = tt["hmtx"]
    gvar = tt["gvar"]

    work_items = []
    for gname, tv_list in gvar.variations.items():
        if not tv_list:
            continue
        g = glyf[gname]
        if not hasattr(g, "coordinates") or not g.coordinates:
            continue
        aw, lsb = hmtx[gname]
        xMin = getattr(g, "xMin", 0)
        coords = list(g.coordinates) + [(xMin - lsb, 0), (xMin - lsb + aw, 0), (0, 0), (0, 0)]
        ends = list(g.endPtsOfContours)
        work_items.append((gname, coords, ends, [tv.coordinates for tv in tv_list]))

    print(f"Running spawn IUP on {len(work_items)} glyphs ({time.time() - t0:.1f}s)...", flush=True)
    batches = [work_items[i : i + 4000] for i in range(0, len(work_items), 4000)]
    del work_items

    total_pts = 0
    kept_pts = 0
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=3, mp_context=ctx) as ex:
        for res_list, tot, kept in ex.map(iup_worker, batches):
            total_pts += tot
            kept_pts += kept
            for gname, new_coords_list in res_list:
                for tv, nc in zip(gvar.variations[gname], new_coords_list, strict=True):
                    tv.coordinates = nc

    print(
        f"IUP summary: kept {kept_pts}/{total_pts} pts "
        f"({kept_pts/max(1,total_pts)*100:.1f}%) in {time.time() - t0:.1f}s",
        flush=True,
    )
    tt.save(OUT_MJ)
    print(f"Saved {OUT_MJ}: {OUT_MJ.stat().st_size:,} bytes ({OUT_MJ.stat().st_size / 1e6:.2f} MB)", flush=True)

    k_fb = TTFont(KAGE_FB, lazy=False)
    k_gj = TTFont(KAGE_GJ, lazy=False)
    col = TTCollection()
    col.fonts = [tt, k_fb, k_gj]
    col.save(OUT_OTC)
    otc_bytes = OUT_OTC.stat().st_size
    print(f"Saved {OUT_OTC}: {otc_bytes:,} bytes ({otc_bytes / 1e6:.2f} MB), under 128 MB = {otc_bytes <= 128_000_000}", flush=True)
    print(f"Elapsed: {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()

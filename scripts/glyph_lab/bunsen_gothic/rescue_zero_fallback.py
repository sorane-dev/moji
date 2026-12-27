#!/usr/bin/env python3
"""Reinfer clipped glyphs and retry rejected fits. Keep failed builds out of the OTC."""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib import iup

if __package__:
    from . import build_full_gothic as bfg
    from . import build_vf_gothic as bvf
    from .gothic_fit import edge, padded_input, resolve, set_metrics
else:
    import build_full_gothic as bfg
    import build_vf_gothic as bvf
    from gothic_fit import edge, padded_input, resolve, set_metrics

ROOT = Path("work/bunsen-gothic-proto")
IPAMJ = ROOT / "sources/ipamj/ipamjm.ttf"
IN_MJ_VF = ROOT / "BunsenGothic-MJ-Release-VF.ttf"
OUT_MJ_VF = ROOT / "BunsenGothic-MJ-ZeroFB-VF.ttf"
KAGE_GJ = ROOT / "tmp_kage_gj.ttf"
OUT_OTC = ROOT / "BunsenGothic-VF.otc"
PUP_JSON = Path("data/backward-compat-pup.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ckpt", type=Path, default=bfg.DEFAULT_CKPT)
    parser.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    args = parser.parse_args()
    t0 = time.time()
    tt = TTFont(IN_MJ_VF, lazy=False)
    ipamj_tt = TTFont(IPAMJ, lazy=True)
    glyf = tt["glyf"]
    hmtx = tt["hmtx"]
    gvar = tt["gvar"]
    order = tt.getGlyphOrder()

    cls = json.loads((ROOT / "classification.json").read_text())
    by_gid = {r["gid"]: r for r in cls["rows"]}

    # Identify all empty glyphs that should be rescued (exclude spaces/.notdef)
    empty_gids = {
        gid
        for gid, gname in enumerate(order)
        if by_gid[gid]["tier"] not in ("notdef", "space")
        and glyf[gname].numberOfContours == 0
    }
    print(
        f"Targeting {len(empty_gids)} remaining fallback glyphs for rescue...",
        flush=True,
    )

    # Load cached src/pred for empty_gids
    cached = {
        gid: (src.copy(), raw.copy())
        for gid, src, raw in bfg.predictions(args.ckpt, cls["rows"], device=args.device)
        if gid in empty_gids
    }
    if cached.keys() != empty_gids:
        raise ValueError(
            f"Missing predictions for GIDs {sorted(empty_gids - cached.keys())}"
        )
    edge_gids = [
        gid
        for gid, (_, raw) in cached.items()
        if edge(cv2.GaussianBlur(raw, (0, 0), 0.75))
    ]
    print(f"Re-inferring {len(edge_gids)} clipped glyphs with padding...", flush=True)
    mj_face = ft.Face(str(IPAMJ))
    padded_preds = {}
    for start in range(0, len(edge_gids), 512):
        batch = edge_gids[start : start + 512]
        pad_in = np.stack([padded_input(mj_face, gid) for gid in batch])
        pad_out = bfg.run_glyph_transfer(args.ckpt, pad_in, device=args.device)
        padded_preds.update(zip(batch, pad_out, strict=True))
    stats = Counter()
    rescued_items = []
    reports = {}
    for gid in sorted(empty_gids):
        gname = order[gid]
        src, raw = cached[gid]
        trial = resolve(
            src, padded_preds.get(gid, raw), padded=gid in padded_preds, deep=True
        )
        reports[gid] = trial.report()
        g = trial.glyph
        if g is None:
            stats["still_failed"] += 1
            continue
        stats[trial.params["image"]] += 1
        glyf[gname] = g
        gvar.variations[gname] = []
        set_metrics(tt, gname, g, ipamj_tt)
        rescued_items.append(
            (gid, list(g.coordinates), list(g.flags), list(g.endPtsOfContours))
        )
    (ROOT / "rescue_report.json").write_text(json.dumps(reports, indent=2))
    if stats["still_failed"]:
        raise ValueError(
            f"{stats['still_failed']} unresolved glyphs. Inspect rescue_report.json before packaging."
        )

    print(
        f"Rescued {len(rescued_items)} / {len(empty_gids)} glyphs ({time.time() - t0:.1f}s)",
        flush=True,
    )
    print("Rescue breakdown:", dict(stats), flush=True)

    # Restore full cmap (Format 4, 12, 14) + MJ PUP + GSUB from ipamjm.ttf for Face 0!
    orig_cmap4 = None
    orig_cmap12 = None
    orig_uvs = None
    for t in ipamj_tt["cmap"].tables:
        if t.format == 4 and t.platformID == 3:
            orig_cmap4 = dict(t.cmap)
        elif t.format == 12:
            orig_cmap12 = dict(t.cmap)
        elif t.format == 14:
            orig_uvs = {vs: list(pairs) for vs, pairs in t.uvsDict.items()}

    for t in tt["cmap"].tables:
        if t.format == 4 and orig_cmap4:
            t.cmap.update(orig_cmap4)
        elif t.format == 12 and orig_cmap12:
            t.cmap.update(orig_cmap12)
        elif t.format == 14 and orig_uvs:
            t.uvsDict = orig_uvs

    # Re-apply MJ PUP (all 10,209!)
    pup_data = json.loads(PUP_JSON.read_text())
    by_mj = {
        n.lower().upper(): n
        for n in order
        if n.lower().startswith("mj") and len(n) == 8
    }
    pup_map = {}
    for entry in pup_data.get("mj_pup", []):
        cp = int(entry["pup"].lstrip("U+"), 16)
        gn = by_mj.get(entry.get("mj", ""))
        if gn:
            pup_map[cp] = gn
    for t in tt["cmap"].tables:
        if t.format == 12:
            t.cmap.update(pup_map)
    print(f"Restored full IPAmj cmap + {len(pup_map)} MJ PUP mappings!", flush=True)

    # Save intermediate TTF so FreeType can render the rescued glyphs for glyph_motion
    tmp_vf = ROOT / "tmp_rescued_vf.ttf"
    tt.save(tmp_vf)

    # Predict VF weights for rescued_items and IUP-optimize
    if rescued_items:
        print(
            f"Predicting VF weights for {len(rescued_items)} rescued glyphs...",
            flush=True,
        )
        feats, meta = bvf.worker_extract((str(tmp_vf), rescued_items))
        y_cat = bvf.run_motion(feats)
        scale_2048 = 2048.0 / 1000.0
        off = 0
        for (gid, n_tot, on_idx), (_, coords, _, end_pts) in zip(
            meta, rescued_items, strict=True
        ):
            gname = order[gid]
            y_on = y_cat[off : off + len(on_idx)]
            off += len(on_idx)
            raw = bvf.expand_oncurve_deltas(n_tot, on_idx, y_on, end_pts)
            base = np.array(coords, dtype=np.float64)
            base_area = abs(bvf.signed_area_total(base, end_pts))
            d300 = np.column_stack(
                [raw[:, 0, 0] * scale_2048, -raw[:, 0, 1] * scale_2048]
            )
            d700 = np.column_stack(
                [raw[:, 2, 0] * scale_2048, -raw[:, 2, 1] * scale_2048]
            )
            chosen_scale = 0.0
            for s in (1.0, 0.75, 0.5, 0.25, 0.0):
                a300 = abs(bvf.signed_area_total(base + d300 * s, end_pts))
                a700 = abs(bvf.signed_area_total(base + d700 * s, end_pts))
                if s == 0.0 or (a300 < base_area and a700 > base_area):
                    chosen_scale = s
                    break
            if chosen_scale == 0.0:
                gvar.variations[gname] = []
            else:
                aw, lsb = hmtx[gname]
                xMin = getattr(glyf[gname], "xMin", 0)
                coords_p = coords + [
                    (xMin - lsb, 0),
                    (xMin - lsb + aw, 0),
                    (0, 0),
                    (0, 0),
                ]
                c300 = [
                    (round(x * chosen_scale), round(y * chosen_scale)) for x, y in d300
                ] + [(0, 0)] * 4
                c700 = [
                    (round(x * chosen_scale), round(y * chosen_scale)) for x, y in d700
                ] + [(0, 0)] * 4
                tv_list = []
                for peak, c in ((-1.0, c300), (1.0, c700)):
                    opt = iup.iup_delta_optimize(c, coords_p, end_pts, tolerance=8.0)
                    kept_tv = sum(1 for x in opt if x is not None)
                    tv_coords = opt if kept_tv <= int(len(coords_p) * 0.65) else c
                    reg = (-1.0, -1.0, 0.0) if peak < 0 else (0.0, 1.0, 1.0)
                    tv_list.append(TupleVariation({"wght": reg}, tv_coords))
                gvar.variations[gname] = tv_list

    tt.save(OUT_MJ_VF)
    print(
        f"Saved {OUT_MJ_VF}: {OUT_MJ_VF.stat().st_size:,} bytes ({OUT_MJ_VF.stat().st_size / 1e6:.2f} MB)",
        flush=True,
    )

    # Pack clean 2-face OTC: Face 0 = Bunsen Gothic MJ (100% IPAmj!), Face 1 = Bunsen Gothic GJ (9,624 GJ!)
    k_gj = TTFont(KAGE_GJ, lazy=False)
    col = TTCollection()
    col.fonts = [tt, k_gj]
    col.save(OUT_OTC)
    otc_bytes = OUT_OTC.stat().st_size
    print(
        f"Saved 2-face {OUT_OTC}: {otc_bytes:,} bytes ({otc_bytes / 1e6:.2f} MB), under 128 MB = {otc_bytes <= 128_000_000}",
        flush=True,
    )


if __name__ == "__main__":
    main()

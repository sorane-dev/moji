"""Extended GJ component discovery & matching (Steps A–D).

Preserves the exact license and provenance boundaries of pairing.py:
  - Reference outlines (acgjm.ttf) are used ONLY for recognition/segmentation
    discovery; zero reference contours ever enter an output recipe.
  - Every proposed donor resolves to an original Noto Serif CJK GID/CID.

Capabilities added over baseline pairing.py:
  1. Exact-integer soft bilinear 8x8 orientation binning (Step A).
  2. Unlearned Stage-2 continuous 24x24 shift-tolerant + 6x6 worst-patch
     reranking/verification (Step B, via fine.py).
  3. Standalone Noto Serif CJK bank fallback, 1-level recursive 3-part splits
     (⿰(L, ⿱(T,B)) and ⿱(T, ⿰(L,R))), and disjoint TTF contour-group
     discovery (including ⿸/⿺ semi-enclosures) for raster-unsplit glyphs (Step C).
  4. Optional Stage-1 cross-font Ridge projection paired with unlearned Stage-2
     verification (Step D, via crossfont.py).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import cv2
import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import check

from . import boundaries, crossfont, fine, orientation, pairing, profiles
from .pairing import AXES, LIMIT, RETRIEVE, Location, Match

# Sentinel split index indicating an entire standalone Noto Serif CJK glyph.
STANDALONE_SPLIT = -1
# Scale-matched limit for soft bilinear 8x8 (median soft/hard L2^2 ratio = 0.5405).
SOFT_LIMIT = 17_300


@dataclass(frozen=True)
class ThreePartReading:
    """A 1-level recursive 3-part reading, e.g. outer='⿰', inner='⿱'."""

    outer: str
    inner: str
    subject: Location
    fixed_side: int  # 0 if left/top matched directly, 1 if right/bottom matched directly
    fixed_match: Match
    sub_matches: tuple[Match, Match]

    @property
    def max_cost(self) -> int:
        return max(
            self.fixed_match.cost,
            self.sub_matches[0].cost,
            self.sub_matches[1].cost,
        )


def collect_dictionary(ids, render, axis, *, soft=False):
    """Like pairing.Dictionary.collect, with optional exact-integer soft binning."""
    locations = []
    batch = []
    features = []
    for gid in ids:
        for j, pair in enumerate(pairing.segments(render(gid), axis)):
            locations.append(Location(gid, j))
            batch.extend(profiles.crop(image) for image in pair)
            if len(batch) == 192:
                features.append(orientation.encode(np.stack(batch), soft=soft))
                batch = []
    if batch:
        features.append(orientation.encode(np.stack(batch), soft=soft))
    if not locations:
        return pairing.Dictionary([], np.empty((0, 2, 512), np.float32))
    return pairing.Dictionary(
        locations, np.vstack(features).reshape(len(locations), 2, 512)
    )


class StandaloneBank:
    """All standalone Noto Serif CJK glyphs encoded for whole-part fallback lookup."""

    def __init__(self, gids: list[int], features: np.ndarray, *, soft: bool):
        check(len(gids) == len(features) and len(gids) >= 2, "Empty standalone bank")
        self.gids = gids
        self.features = features
        self.norms = (features * features).sum(axis=1)
        self.soft = soft

    @classmethod
    def collect(cls, gids: list[int], render, *, soft: bool = False) -> StandaloneBank:
        batches = []
        for start in range(0, len(gids), 192):
            tiles = np.stack(
                [profiles.crop(render(gid)) for gid in gids[start : start + 192]]
            )
            batches.append(orientation.encode(tiles, soft=soft))
        return cls(gids, np.vstack(batches), soft=soft)

    def match_features(
        self,
        query_features: np.ndarray,
        *,
        limit: int = LIMIT,
        retrieve: int = RETRIEVE,
    ):
        for start in range(0, len(query_features), 96):
            q = query_features[start : start + 96]
            costs = profiles.distances(q, self.features, self.norms)
            for row in costs:
                if row.min() > limit:
                    yield ()
                    continue
                order = profiles.lowest(row, retrieve)
                yield tuple(
                    Match(int(row[j]), Location(self.gids[int(j)], STANDALONE_SPLIT))
                    for j in order[np.lexsort((order, row[order]))]
                    if row[j] <= limit
                )


def match_side(
    bank: pairing.Dictionary,
    query_features: np.ndarray,
    side: int,
    *,
    limit: int = LIMIT,
    retrieve: int = RETRIEVE,
):
    """Match (N, 512) query features against one side of a pairing.Dictionary."""
    check(len(bank.locations) and side in (0, 1), "Empty or invalid part dictionary")
    matrix = bank.features[:, side].copy()
    norm = (matrix**2).sum(1)
    for start in range(0, len(query_features), 96):
        costs = profiles.distances(query_features[start : start + 96], matrix, norm)
        for row in costs:
            if row.min() > limit:
                yield ()
                continue
            order = profiles.lowest(row, retrieve)
            yield tuple(
                Match(int(row[j]), bank.locations[int(j)])
                for j in order[np.lexsort((order, row[order]))]
                if row[j] <= limit
            )


def sub_splits(mask: np.ndarray):
    """Split a component mask into 2 sub-components (⿱ or ⿰) for 3-part discovery."""
    x, y, w, h = pairing.box(mask)
    if w < 24 or h < 24:
        return []
    out = []
    # Vertical split (⿱)
    if h >= 40:
        crop_t = mask[y : y + h, x : x + w].T
        for a in boundaries.islands(crop_t, 70):
            ax, _, aw, ah = pairing.box(a)
            if aw < max(10, int(0.12 * h)) or ah < max(14, int(0.35 * w)):
                continue
            b = crop_t - a
            bx, _, bw, bh = pairing.box(b)
            if bw < max(10, int(0.15 * h)) or bh < max(14, int(0.35 * w)):
                continue
            if bx - (ax + aw) >= -int(0.20 * h):
                out.append(("⿱", a.T, b.T))
                break
    # Horizontal split (⿰)
    if w >= 40:
        crop_h = mask[y : y + h, x : x + w]
        for a in boundaries.islands(crop_h, 70):
            ax, _, aw, ah = pairing.box(a)
            if aw < max(10, int(0.14 * w)) or ah < max(20, int(0.45 * h)):
                continue
            b = crop_h - a
            bx, _, bw, bh = pairing.box(b)
            if bw < max(10, int(0.14 * w)) or bh < max(20, int(0.45 * h)):
                continue
            if bx - (ax + aw) >= -int(0.20 * w):
                out.append(("⿰", a, b))
                break
    return out


def _outer_contour_groups(ttfont: TTFont, glyph_name: str):
    """Group TTF contours with their interior hole contours for segmentation discovery only."""
    glyf = ttfont["glyf"][glyph_name]
    if glyf.numberOfContours <= 0:
        return []
    coords, end_pts, _ = glyf.getCoordinates(ttfont["glyf"])
    polys = []
    boxes = []
    start = 0
    for end in end_pts:
        pts = list(coords[start : end + 1])
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        polys.append(pts)
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
        start = end + 1

    parents = list(range(len(boxes)))

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for i, (ax0, ay0, ax1, ay1) in enumerate(boxes):
        for j, (bx0, by0, bx1, by1) in enumerate(boxes):
            if i != j and bx0 <= ax0 and by0 <= ay0 and ax1 <= bx1 and ay1 <= by1:
                parents[find(i)] = find(j)
                break

    grouped = defaultdict(list)
    for i in range(len(boxes)):
        grouped[find(i)].append(i)
    groups = []
    for indices in grouped.values():
        b = (
            min(boxes[i][0] for i in indices),
            min(boxes[i][1] for i in indices),
            max(boxes[i][2] for i in indices),
            max(boxes[i][3] for i in indices),
        )
        groups.append((b, [polys[i] for i in indices]))
    return groups


def _rasterize_groups(groups_subset, upem: int, size: int = 160) -> np.ndarray:
    """Rasterize a subset of reference TTF contours onto the 168x168 recognition canvas."""
    pad = round(size / 40)
    canvas = np.zeros((size + 2 * pad, size + 2 * pad), dtype=np.uint8)
    # Match impression(): baseline = round(size * 0.88) + pad
    scale = size / upem
    baseline = round(size * 0.88) + pad
    polys = []
    for _, contour_list in groups_subset:
        for pts in contour_list:
            arr = np.array(
                [
                    [round(pad + x * scale), round(baseline - y * scale)]
                    for x, y in pts
                ],
                dtype=np.int32,
            )
            if len(arr) >= 3:
                polys.append(arr)
    if polys:
        cv2.fillPoly(canvas, polys, 255)
    return canvas


def vector_splits(ttfont: TTFont, glyph_name: str):
    """Discover binary (⿰, ⿱, ⿸, ⿺) recognition masks from disjoint TTF contour groups.

    Used strictly as a recognition hint on raster-unsplit glyphs; contours never
    leave this module or enter any font recipe.
    """
    upem = ttfont["head"].unitsPerEm
    groups = _outer_contour_groups(ttfont, glyph_name)
    if len(groups) < 2:
        return []
    boxes = [b for b, _ in groups]
    gx0 = min(b[0] for b in boxes)
    gy0 = min(b[1] for b in boxes)
    gx1 = max(b[2] for b in boxes)
    gy1 = max(b[3] for b in boxes)
    gw = max(1, gx1 - gx0)
    gh = max(1, gy1 - gy0)
    out = []

    # 1. Left/Right (⿰)
    order_x = sorted(range(len(groups)), key=lambda i: boxes[i][0] + boxes[i][2])
    for k in range(1, len(order_x)):
        L_idx, R_idx = order_x[:k], order_x[k:]
        L = [boxes[i] for i in L_idx]
        R = [boxes[i] for i in R_idx]
        lx0, ly0, lx1, ly1 = (
            min(b[0] for b in L),
            min(b[1] for b in L),
            max(b[2] for b in L),
            max(b[3] for b in L),
        )
        rx0, ry0, rx1, ry1 = (
            min(b[0] for b in R),
            min(b[1] for b in R),
            max(b[2] for b in R),
            max(b[3] for b in R),
        )
        if (
            (lx1 - lx0) >= 0.08 * gw
            and (rx1 - rx0) >= 0.14 * gw
            and (ly1 - ly0) >= 0.42 * gh
            and (ry1 - ry0) >= 0.45 * gh
            and (rx0 - lx1) >= -0.18 * gw
            and lx1 <= gx0 + 0.80 * gw
            and rx0 >= gx0 + 0.14 * gw
        ):
            m_l = _rasterize_groups([groups[i] for i in L_idx], upem)
            m_r = _rasterize_groups([groups[i] for i in R_idx], upem)
            if (m_l >= 80).any() and (m_r >= 80).any():
                out.append(("⿰", m_l, m_r))
                break

    # 2. Top/Bottom (⿱)
    order_y = sorted(range(len(groups)), key=lambda i: -(boxes[i][1] + boxes[i][3]))
    for k in range(1, len(order_y)):
        T_idx, B_idx = order_y[:k], order_y[k:]
        T = [boxes[i] for i in T_idx]
        B = [boxes[i] for i in B_idx]
        tx0, ty0, tx1, ty1 = (
            min(b[0] for b in T),
            min(b[1] for b in T),
            max(b[2] for b in T),
            max(b[3] for b in T),
        )
        bx0, by0, bx1, by1 = (
            min(b[0] for b in B),
            min(b[1] for b in B),
            max(b[2] for b in B),
            max(b[3] for b in B),
        )
        if (
            (ty1 - ty0) >= 0.08 * gh
            and (by1 - by0) >= 0.14 * gh
            and (tx1 - tx0) >= 0.42 * gw
            and (bx1 - bx0) >= 0.45 * gw
            and (ty0 - by1) >= -0.18 * gh
            and ty0 >= gy0 + 0.20 * gh
            and by1 <= gy1 - 0.14 * gh
        ):
            m_t = _rasterize_groups([groups[i] for i in T_idx], upem)
            m_b = _rasterize_groups([groups[i] for i in B_idx], upem)
            if (m_t >= 80).any() and (m_b >= 80).any():
                out.append(("⿱", m_t, m_b))
                break

    # 3. Semi-enclosures: ⿸ (top-left L-wrap) and ⿺ (bottom-left L-wrap)
    for axis in ("⿸", "⿺"):
        outer_idx, inner_idx = [], []
        for idx, (x0, y0, x1, y1) in enumerate(boxes):
            in_corner = (
                (x0 >= gx0 + 0.18 * gw and y1 <= gy1 - 0.16 * gh)
                if axis == "⿸"
                else (x0 >= gx0 + 0.20 * gw and y0 >= gy0 + 0.14 * gh)
            )
            (inner_idx if in_corner else outer_idx).append(idx)
        if outer_idx and inner_idx:
            O = [boxes[i] for i in outer_idx]
            I = [boxes[i] for i in inner_idx]
            ow = max(b[2] for b in O) - min(b[0] for b in O)
            oh = max(b[3] for b in O) - min(b[1] for b in O)
            iw = max(b[2] for b in I) - min(b[0] for b in I)
            ih = max(b[3] for b in I) - min(b[1] for b in I)
            if ow >= 0.72 * gw and oh >= 0.72 * gh and iw >= 0.30 * gw and ih >= 0.35 * gh:
                m_o = _rasterize_groups([groups[i] for i in outer_idx], upem)
                m_i = _rasterize_groups([groups[i] for i in inner_idx], upem)
                if (m_o >= 80).any() and (m_i >= 80).any():
                    out.append((axis, m_o, m_i))

    return out


def analyze_extended(
    noto_render,
    noto_gids: list[int],
    entries: dict,
    ref_render,
    ref_ttfont: TTFont | None = None,
    *,
    soft: bool = True,
    standalone: bool = True,
    three_part: bool = True,
    vector_hints: bool = True,
    projection: crossfont.Projection | None = None,
    limit: int = LIMIT,
):
    """Run extended GJ matching (Steps A–D) and return detailed per-stage recovery counts."""
    if projection is not None:
        check(
            projection.soft == soft,
            "Cross-font projection soft flag must match matcher soft flag",
        )

    def project(feats: np.ndarray) -> np.ndarray:
        return projection.apply(feats) if projection is not None else feats

    banks = {}
    for axis in AXES:
        banks[axis] = collect_dictionary(noto_gids, noto_render, axis, soft=soft)

    standalone_bank = (
        StandaloneBank.collect(noto_gids, noto_render, soft=soft)
        if standalone
        else None
    )

    target_entries = {
        label: entry for label, entry in entries.items() if entry["sample"] == "other"
    }
    target_gids = [e["gid"] for e in target_entries.values()]
    gid_to_label = {e["gid"]: label for label, e in target_entries.items()}

    # Stage 1: Standard ⿰ and ⿱ raster binary matching (with soft + optional projection)
    paired_binary = defaultdict(list)
    one_side_ok = defaultdict(list)  # gid -> list of (axis, loc, fixed_side, fixed_match, missing_feat)
    raster_seen = set()

    for axis in AXES:
        probes = collect_dictionary(target_gids, ref_render, axis, soft=soft)
        raster_seen.update(loc.gid for loc in probes.locations)
        if not probes.locations:
            continue
        q0 = project(probes.features[:, 0])
        q1 = project(probes.features[:, 1])
        m0_list = list(match_side(banks[axis], q0, 0, limit=limit))
        m1_list = list(match_side(banks[axis], q1, 1, limit=limit))
        for idx, (loc, a, b) in enumerate(
            zip(probes.locations, m0_list, m1_list, strict=True)
        ):
            if a and b:
                paired_binary[loc.gid].append(pairing.Reading(axis, loc, (a, b)))
            elif a and not b:
                one_side_ok[loc.gid].append((axis, loc, 0, a[:8], q1[idx]))
            elif b and not a:
                one_side_ok[loc.gid].append((axis, loc, 1, b[:8], q0[idx]))

    # Stage 2: Standalone Noto fallback for one-sided matches (not yet paired)
    paired_standalone = {}
    if standalone_bank is not None:
        todo_items = [
            (gid, axis, loc, fixed_side, fixed_hits, feat)
            for gid, items in one_side_ok.items()
            if gid not in paired_binary
            for axis, loc, fixed_side, fixed_hits, feat in items
        ]
        if todo_items:
            q_mat = np.stack([item[5] for item in todo_items])
            st_matches = list(standalone_bank.match_features(q_mat, limit=limit))
            for (gid, axis, loc, fixed_side, fixed_hits, _), st_hits in zip(
                todo_items, st_matches, strict=True
            ):
                if not st_hits:
                    continue
                pair_m = (
                    (fixed_hits, st_hits)
                    if fixed_side == 0
                    else (st_hits, fixed_hits)
                )
                cand = pairing.Reading(axis, loc, pair_m)
                prev = paired_standalone.get(gid)
                if prev is None or cand.quality < prev.quality:
                    paired_standalone[gid] = cand

    # Stage 3: 1-level recursive 3-part matching for remaining one-sided matches
    paired_three_part: dict[int, ThreePartReading] = {}
    if three_part:
        resolved = set(paired_binary) | set(paired_standalone)
        sub_jobs = []
        for gid, items in one_side_ok.items():
            if gid in resolved:
                continue
            # Use best one-sided cut per glyph (lowest fixed_hits[0].cost)
            axis, loc, fixed_side, fixed_hits, _ = min(items, key=lambda x: x[3][0].cost)
            fixed_m = fixed_hits[0]
            miss_side = 1 - fixed_side
            miss_mask = loc.read(ref_render, axis)[miss_side]
            for inner_axis, ma, mb in sub_splits(miss_mask):
                sub_jobs.append(
                    (
                        gid,
                        axis,
                        inner_axis,
                        loc,
                        fixed_side,
                        fixed_m,
                        profiles.crop(ma),
                        profiles.crop(mb),
                    )
                )
        if sub_jobs:
            fa = project(
                orientation.encode(np.stack([j[6] for j in sub_jobs]), soft=soft)
            )
            fb = project(
                orientation.encode(np.stack([j[7] for j in sub_jobs]), soft=soft)
            )
            # Match each sub-part against both compressed part banks AND standalone bank
            pools_a = [
                list(match_side(banks["⿱"], fa, 0, limit=limit, retrieve=4)),
                list(match_side(banks["⿰"], fa, 0, limit=limit, retrieve=4)),
                list(match_side(banks["⿰"], fa, 1, limit=limit, retrieve=4)),
            ]
            pools_b = [
                list(match_side(banks["⿱"], fb, 1, limit=limit, retrieve=4)),
                list(match_side(banks["⿰"], fb, 1, limit=limit, retrieve=4)),
            ]
            if standalone_bank is not None:
                pools_a.append(
                    list(standalone_bank.match_features(fa, limit=limit, retrieve=4))
                )
                pools_b.append(
                    list(standalone_bank.match_features(fb, limit=limit, retrieve=4))
                )
            for idx, (gid, outer, inner, loc, fixed_side, fixed_m, _, _) in enumerate(
                sub_jobs
            ):
                best_a = min(
                    (p[idx][0] for p in pools_a if p[idx]),
                    key=lambda m: m.cost,
                    default=None,
                )
                best_b = min(
                    (p[idx][0] for p in pools_b if p[idx]),
                    key=lambda m: m.cost,
                    default=None,
                )
                if best_a and best_b:
                    cand = ThreePartReading(
                        outer, inner, loc, fixed_side, fixed_m, (best_a, best_b)
                    )
                    prev = paired_three_part.get(gid)
                    if prev is None or cand.max_cost < prev.max_cost:
                        paired_three_part[gid] = cand

    # Stage 4: Disjoint TTF vector-contour discovery on raster-unsplit glyphs
    paired_vector = {}
    vector_enclosure_inner = {}
    if vector_hints and ref_ttfont is not None:
        unsplit_gids = [g for g in target_gids if g not in raster_seen]
        lr_jobs, tb_jobs, enc_jobs = [], [], []
        for gid in unsplit_gids:
            label = gid_to_label[gid]
            for axis, m0, m1 in vector_splits(ref_ttfont, label.lower()):
                t0, t1 = profiles.crop(m0), profiles.crop(m1)
                if axis == "⿰":
                    lr_jobs.append((gid, t0, t1))
                elif axis == "⿱":
                    tb_jobs.append((gid, t0, t1))
                else:
                    enc_jobs.append((gid, axis, t0, t1))

        for axis, jobs in (("⿰", lr_jobs), ("⿱", tb_jobs)):
            if not jobs:
                continue
            f0 = project(orientation.encode(np.stack([j[1] for j in jobs]), soft=soft))
            f1 = project(orientation.encode(np.stack([j[2] for j in jobs]), soft=soft))
            m0 = list(match_side(banks[axis], f0, 0, limit=limit, retrieve=8))
            m1 = list(match_side(banks[axis], f1, 1, limit=limit, retrieve=8))
            st1 = (
                list(standalone_bank.match_features(f1, limit=limit, retrieve=8))
                if standalone_bank is not None
                else [() for _ in jobs]
            )
            for (gid, _, _), h0, h1, hs1 in zip(jobs, m0, m1, st1, strict=True):
                right_h = h1 or hs1
                if h0 and right_h:
                    cost = max(h0[0].cost, right_h[0].cost)
                    prev = paired_vector.get(gid)
                    if prev is None or cost < prev[0]:
                        paired_vector[gid] = (cost, axis, h0[0], right_h[0])

        # For semi-enclosures (⿸/⿺), match the inner component against standalone + part banks
        if enc_jobs and standalone_bank is not None:
            fi = project(
                orientation.encode(np.stack([j[3] for j in enc_jobs]), soft=soft)
            )
            ms = list(standalone_bank.match_features(fi, limit=limit, retrieve=4))
            mr = list(match_side(banks["⿰"], fi, 1, limit=limit, retrieve=4))
            mb = list(match_side(banks["⿱"], fi, 1, limit=limit, retrieve=4))
            for (gid, axis, _, _), hs, hr, hb in zip(
                enc_jobs, ms, mr, mb, strict=True
            ):
                if gid in paired_vector:
                    continue
                best = min(
                    (h[0] for h in (hs, hr, hb) if h),
                    key=lambda m: m.cost,
                    default=None,
                )
                if best is not None:
                    prev = vector_enclosure_inner.get(gid)
                    if prev is None or best.cost < prev[0]:
                        vector_enclosure_inner[gid] = (best.cost, axis, best)

    stats = {
        "target": len(target_gids),
        "cursive": len(entries) - len(target_gids),
        "raster_split": len(raster_seen),
        "raster_unsplit": len(target_gids) - len(raster_seen),
        "paired_binary": len(paired_binary),
        "rescued_standalone": len(paired_standalone),
        "rescued_three_part": len(paired_three_part),
        "rescued_vector_binary": len(paired_vector),
        "vector_enclosure_inner_matched": len(vector_enclosure_inner),
        "total_full_paired": len(
            set(paired_binary)
            | set(paired_standalone)
            | set(paired_three_part)
            | set(paired_vector)
        ),
    }
    return {
        "stats": stats,
        "paired_binary": dict(paired_binary),
        "paired_standalone": paired_standalone,
        "paired_three_part": paired_three_part,
        "paired_vector": paired_vector,
        "vector_enclosure_inner": vector_enclosure_inner,
    }


def run_cli(args):
    """CLI entry point for `gj-match-ext`."""
    from dataclasses import asdict
    from pathlib import Path

    import freetype as ft
    from noto_parts import HASHES, sha

    from ..mincho.quickproof.run import impression
    from . import gj_match, material, records

    entries = gj_match.registry(args.reference)
    names, _ = material.inventory(args.font, {})
    source = ft.Face(str(args.font))
    sample = ft.Face(str(args.reference))
    proj = crossfont.Projection.load(args.projection) if args.projection else None
    limit = (
        args.limit
        if args.limit is not None
        else (SOFT_LIMIT if args.soft else LIMIT)
    )

    with records.destination(args.dest, "gj-match-ext") as (out, meta):
        with TTFont(args.reference, lazy=True) as ref_tt:
            result = analyze_extended(
                lambda gid: impression(source, gid),
                list(names),
                entries,
                lambda gid: impression(sample, gid),
                ref_tt if args.vector_hints else None,
                soft=args.soft,
                standalone=args.standalone,
                three_part=args.three_part,
                vector_hints=args.vector_hints,
                projection=proj,
                limit=limit,
            )
        rows = []
        for label, entry in entries.items():
            gid = entry["gid"]
            if entry["sample"] != "other":
                kind, detail = "cursive", {}
            elif gid in result["paired_binary"]:
                best = sorted(result["paired_binary"][gid], key=lambda s: s.quality)[0]
                kind = "paired_binary"
                detail = {
                    "axis": best.axis,
                    "subject": asdict(best.subject),
                    "costs": [best.matches[0][0].cost, best.matches[1][0].cost],
                    "donors": [
                        asdict(best.matches[0][0].location),
                        asdict(best.matches[1][0].location),
                    ],
                    "shortlists": [
                        [
                            {"cost": m.cost, **asdict(m.location)}
                            for m in side_matches[:8]
                        ]
                        for side_matches in best.matches
                    ],
                }
            elif gid in result["paired_standalone"]:
                best = result["paired_standalone"][gid]
                kind = "rescued_standalone"
                detail = {
                    "axis": best.axis,
                    "subject": asdict(best.subject),
                    "costs": [best.matches[0][0].cost, best.matches[1][0].cost],
                    "donors": [
                        asdict(best.matches[0][0].location),
                        asdict(best.matches[1][0].location),
                    ],
                    "shortlists": [
                        [
                            {"cost": m.cost, **asdict(m.location)}
                            for m in side_matches[:8]
                        ]
                        for side_matches in best.matches
                    ],
                }
            elif gid in result["paired_three_part"]:
                tp = result["paired_three_part"][gid]
                kind = "rescued_three_part"
                detail = {
                    "outer": tp.outer,
                    "inner": tp.inner,
                    "fixed_side": tp.fixed_side,
                    "costs": [
                        tp.fixed_match.cost,
                        tp.sub_matches[0].cost,
                        tp.sub_matches[1].cost,
                    ],
                    "donors": [
                        asdict(tp.fixed_match.location),
                        asdict(tp.sub_matches[0].location),
                        asdict(tp.sub_matches[1].location),
                    ],
                }
            elif gid in result["paired_vector"]:
                cost, axis, m0, m1 = result["paired_vector"][gid]
                kind = "rescued_vector_binary"
                detail = {
                    "axis": axis,
                    "costs": [m0.cost, m1.cost],
                    "donors": [asdict(m0.location), asdict(m1.location)],
                }
            elif gid in result["vector_enclosure_inner"]:
                cost, axis, m_in = result["vector_enclosure_inner"][gid]
                kind = "vector_enclosure_inner"
                detail = {
                    "axis": axis,
                    "costs": [cost],
                    "donors": [asdict(m_in.location)],
                }
            else:
                kind, detail = "unmatched", {}
            rows.append(
                {
                    "id": label,
                    "sequence": entry["sequence"],
                    "gid": gid,
                    "kind": kind,
                    **detail,
                }
            )
        records.lines(out / "readings-ext.jsonl", rows)
        meta.update(
            reference=sha(args.reference),
            font=HASHES["Serif"],
            soft=args.soft,
            standalone=args.standalone,
            three_part=args.three_part,
            vector_hints=args.vector_hints,
            projection=sha(args.projection) if args.projection else None,
            limit=limit,
            stats=result["stats"],
            algorithms={
                m.__name__: sha(Path(m.__file__))
                for m in (orientation, pairing, fine, crossfont)
            }
            | {__name__: sha(Path(__file__))},
        )
    print("GJ-EXT", result["stats"], flush=True)

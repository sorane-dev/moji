"""Compose and verify Step C extended GJ proposals (including standalone Noto donors).

Uses ONLY Noto Serif CJK 2.003 CFF outlines replayed through mincho.regional.piece:
  - Fixed half-side donor: intact CFF contour subset (`rings="0,1,..."`, `axis="-"`).
  - Standalone whole-glyph donor: ALL CFF contours (`rings="*"`), fitted into the
    target half-box via strictly monotone 2-knot `axis="xy"` spacing knots so
    mincho.regional.piece() replays the exact curves bit-for-bit.

Every proposal must pass the same strict geometric and visual gauntlet as 007 Civic:
  - Zero pathops donor collision, valid em bounds, and inter-part gap in [4, 32] (audit [6, 27])
  - Exact CFF replay verification via regional.piece()
  - Component re-separation check (`gj_fit.reread`) and 160 ppem topology match
  - Multi-scale 256/384/512 ppem ink/counter loss audit (`gj_fit.warnings`)
  - Local dot/vertical (`gj_marks`) and 隹/月/黄 (`gj_signs`) probe checks
  - Full 9,420-GJ nearest-neighbor confusion + Step B `fine.discrepancy` local 6x6 patch guard
"""

from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
import pathops
from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, rings, sha

from .. import geometry, gj_check
from ..donors import cut
from ..mincho import regional
from ..mincho.quickproof.run import impression
from ..mincho.variants import remap, spacing
from ..static import EM, ORIGIN, SCALE, assembled
from . import (
    fine,
    font,
    gj_archive,
    gj_compose,
    gj_eval,
    gj_fit,
    gj_marks,
    gj_match,
    gj_parts,
    gj_signs,
    library,
    material,
    orientation,
    pairing,
    pairing_ext,
    profiles,
    recipes,
    records,
)

# Conservative linear scale bounds for fitting a standalone Noto glyph into a half-box.
MIN_SCALE_X = 0.56
MAX_SCALE_X = 1.04
MIN_SCALE_Y = 0.56
MAX_SCALE_Y = 1.04
SHIFTS = (0, 6, -6, 12, -12, 18, -18)
VERIFY_SIZES = (256, 384, 512)


def _contour_bounds_1000(paths):
    xs = [pt[0] for path in paths for _, pts in path for pt in pts]
    ys = [pt[1] for path in paths for _, pts in path for pt in pts]
    check(xs and ys, "Empty contour paths")
    return min(xs), min(ys), max(xs), max(ys)


def _mask_box_1000(mask):
    """Convert 160 ppem (pad=4, baseline=round(160*ORIGIN/EM)+4) bbox to 1000-em coordinates."""
    x, y, w, h = pairing.box(mask)
    check(w > 0 and h > 0, "Empty mask")
    pad = round(160 / 40)
    baseline = round(160 * ORIGIN / EM) + pad
    scale = 1000.0 / 160.0
    x0 = (x - pad) * scale
    x1 = (x + w - pad) * scale
    y1 = (baseline - y) * scale
    y0 = (baseline - (y + h)) * scale
    return x0, y0, x1, y1


def linear_knots(src_min, src_max, dst_min, dst_max, *, invert_y=False):
    """Build a strictly monotone 2-knot map ('0,u0 1000,u1') for regional.spacing().

    For axis='y', regional.spacing() measures u = 880 - y downward from top of em.
    """
    if invert_y:
        a0, a1 = 880.0 - src_max, 880.0 - src_min
        b0, b1 = 880.0 - dst_max, 880.0 - dst_min
    else:
        a0, a1 = float(src_min), float(src_max)
        b0, b1 = float(dst_min), float(dst_max)
    span = a1 - a0
    check(span > 40.0, "Degenerate donor span")
    slope = (b1 - b0) / span
    u0 = round(b0 - slope * a0)
    u1 = round(b0 + slope * (1000.0 - a0))
    check(u1 > u0 + 100, "Non-monotone knot fit")
    return f"0,{u0} 1000,{u1}", slope


def standalone_knots(donor_paths, target_mask, dx=0, dy=0):
    """Compute monotone xy knots mapping a standalone Noto glyph into target_mask's 1000-em box."""
    sx0, sy0, sx1, sy1 = _contour_bounds_1000(donor_paths)
    tx0, ty0, tx1, ty1 = _mask_box_1000(target_mask)
    kx, scale_x = linear_knots(sx0, sx1, tx0 + dx, tx1 + dx, invert_y=False)
    ky, scale_y = linear_knots(sy0, sy1, ty0 + dy, ty1 + dy, invert_y=True)
    if not (MIN_SCALE_X <= scale_x <= MAX_SCALE_X and MIN_SCALE_Y <= scale_y <= MAX_SCALE_Y):
        return None
    return f"{kx}/{ky}"


def _soft_tile_cost(a, b, *, soft=True):
    hist = orientation.encode(
        np.stack([profiles.crop(a), profiles.crop(b)]), soft=soft
    )
    return int(((hist[0] - hist[1]) ** 2).sum())


def _standalone_ops(donor_paths, knots_xy):
    flat = [op for path in donor_paths for op in path]
    return remap(flat, regional.transform("xy", knots_xy))


def _part_row(key, slot, source_triple, rings_spec, x, y, axis, knots):
    return dict(
        zip(
            recipes.FIELDS,
            [
                key,
                str(slot),
                *source_triple,
                rings_spec,
                str(x),
                str(y),
                axis,
                knots,
                "0",
                "0",
                regional.CURRENT,
            ],
            strict=True,
        )
    )


def replay_extended(entry, order, rows, catalog):
    """Replay a 2-part extended GJ recipe (fixed + optional standalone fitted) via regional.piece()."""
    check(len(rows) == 2 and order in ("⿰", "⿱"), "Expected binary GJ recipe")
    check(
        rows[0]["donor"] != rows[1]["donor"] and rows[0]["cid"] != rows[1]["cid"],
        "Require distinct donors",
    )
    key = recipes.key(entry["inputs"][0])
    ops = []
    for i, r in enumerate(rows, 1):
        check(
            r["keys"] == key
            and r["slot"] == str(i)
            and r["version"] == regional.CURRENT
            and r["dx"] == r["dy"] == "0",
            "Invalid extended GJ recipe row",
        )
        if r["rings"] == "*":
            check(r["axis"] == "xy" and r["x"] == r["y"] == "0", "Invalid standalone fit")
        else:
            check(r["axis"] == r["knots"] == "-", "Invalid fixed-side row")
        ops.append(regional.piece(r, catalog)[1])
    glyph, parts, gap = gj_fit.geometry_of(ops)
    proof, *actual = gj_fit.render([glyph, *parts])
    check(gj_fit.reread(order, proof, actual), "Replayed parts are inseparable")
    return glyph, gap


def fit_standalone_candidate(
    bank: gj_parts.Source,
    names: dict,
    ref_draw,
    entry: dict,
    row_ext: dict,
    *,
    soft: bool = True,
):
    """Compose a rescued_standalone GJ glyph using intact Noto half-part + fitted standalone Noto glyph."""
    axis = row_ext["axis"]
    subj = pairing.Location(**row_ext["subject"])
    gid = subj.gid
    original = ref_draw(gid, 160)
    ref256 = ref_draw(gid, 256)
    masks = subj.read(lambda g: ref_draw(g, 160), axis)
    shortlists = row_ext.get("shortlists")
    if not shortlists:
        # Fallback if only top-1 donors were recorded
        shortlists = [
            [{"cost": row_ext["costs"][s], **row_ext["donors"][s]}] for s in (0, 1)
        ]

    # Identify which side is standalone (split == -1) and which is fixed part (split >= 0)
    stand_sides = [
        s
        for s in (0, 1)
        if shortlists[s] and shortlists[s][0]["split"] == pairing_ext.STANDALONE_SPLIT
    ]
    if len(stand_sides) != 1:
        return None, "unsupported"
    stand_side = stand_sides[0]
    fixed_side = 1 - stand_side

    # Extract fixed-side CFF donor nominees (same topology/dimension rules as gj_parts)
    fixed_matches = tuple(
        pairing.Match(m["cost"], pairing.Location(m["gid"], m["split"]))
        for m in shortlists[fixed_side]
        if m["split"] >= 0
    )
    if not fixed_matches:
        return None, "parts"
    fixed_nominees = list(
        bank.nominees(axis, fixed_side, masks[fixed_side], fixed_matches)
    )
    if not fixed_nominees:
        return None, "parts"

    # Extract standalone-side donor candidates (topology-checked against target mask)
    target_topo = gj_check.counts(masks[stand_side])
    stand_nominees = []
    seen_stand = set()
    for m in shortlists[stand_side]:
        dgid = m["gid"]
        if dgid in seen_stand:
            continue
        seen_stand.add(dgid)
        try:
            donor_paths = bank.contours(dgid)
            knots = standalone_knots(donor_paths, masks[stand_side], 0, 0)
            if knots is None:
                continue
            ops = _standalone_ops(donor_paths, knots)
            g_part = assembled([ops])
            geometry.verify_geometry(g_part)
            img = gj_fit.render([g_part])[0]
        except (ValueError, pathops.PathOpsError):
            continue
        if gj_check.counts(img) != target_topo:
            continue
        stand_nominees.append((m["cost"], dgid, donor_paths))
        if len(stand_nominees) >= 4:
            break
    if not stand_nominees:
        return None, "parts"

    key = recipes.key(entry["inputs"][0])
    best = None
    tested = 0
    stage = "fit"
    whole_limit = pairing_ext.SOFT_LIMIT if soft else pairing.LIMIT

    # Search (fixed_nominee, standalone_nominee, shift) sorted by match cost + shift
    trials = []
    for f_piece, (s_cost, s_gid, s_paths) in product(fixed_nominees, stand_nominees):
        if f_piece.gid == s_gid or f_piece.source(names)[0] == names[s_gid][0]:
            continue
        for shift in SHIFTS:
            trials.append((f_piece.distance + s_cost + abs(shift) * 120, f_piece, s_cost, s_gid, s_paths, shift))

    for est, f_piece, s_cost, s_gid, s_paths, shift in sorted(trials, key=lambda t: t[0]):
        if best and est > best[0] + 25_000:
            break
        moves = gj_fit.moves(axis, shift)
        f_move = moves[fixed_side]
        s_move = moves[stand_side]
        try:
            knots = standalone_knots(s_paths, masks[stand_side], s_move[0], s_move[1])
            if knots is None:
                continue
            f_ops = cut(bank.contours(f_piece.gid), f_piece.rings, f_move[0], f_move[1])
            s_ops = _standalone_ops(s_paths, knots)
            pair_ops = [f_ops, s_ops] if fixed_side == 0 else [s_ops, f_ops]
            glyph, parts, gap = gj_fit.geometry_of(pair_ops)
        except (ValueError, pathops.PathOpsError):
            continue
        stage = "structure"
        tested += 1
        if tested > gj_fit.MAX_CANDIDATES:
            break
        proof, a, b = gj_fit.render([glyph, *parts])
        if gj_check.counts(original) != gj_check.counts(proof) or not gj_fit.reread(
            axis, proof, (a, b)
        ):
            continue
        whole_dist = _soft_tile_cost(proof, original, soft=soft)
        side_scores = (
            _soft_tile_cost(a, masks[0], soft=soft),
            _soft_tile_cost(b, masks[1], soft=soft),
        )
        flags = list(gj_fit.warnings(ref256, gj_fit.render([glyph], 256)[0]))
        if whole_dist > whole_limit:
            flags.append("whole")
        f_row = _part_row(
            key,
            fixed_side + 1,
            f_piece.source(names),
            ",".join(map(str, f_piece.rings)),
            f_move[0],
            f_move[1],
            "-",
            "-",
        )
        s_row = _part_row(
            key,
            stand_side + 1,
            names[s_gid],
            "*",
            0,
            0,
            "xy",
            knots,
        )
        recipe = [f_row, s_row] if fixed_side == 0 else [s_row, f_row]
        rank = est + whole_dist // 2 + 75 * abs(gap - 13) + 15000 * len(flags)
        if best is None or rank < best[0]:
            best = (
                rank,
                {
                    "axis": axis,
                    "split": subj.split,
                    "gap": gap,
                    "rank": est,
                    "whole": whole_dist,
                    "scores": list(side_scores),
                    "warnings": flags,
                    "recipe": recipe,
                    "glyph": glyph,
                },
            )
    return (best[1], "drawn") if best else (None, stage)


def _worker(packet):
    args, items = packet
    cv2.setNumThreads(1)
    ink = ft.Face(str(args.font))
    ref = ft.Face(str(args.reference))
    names, _ = material.inventory(args.font, {})
    rows = []

    def original(gid, size=160):
        return impression(ref, gid, size)

    with TTFont(args.font, fontNumber=0, lazy=True) as face:
        bank = gj_parts.Source(face, names, lambda gid: impression(ink, gid))
        for label, entry, row_ext in items:
            kind = row_ext["kind"]
            r = {
                "id": label,
                "gid": entry["gid"],
                "seq": entry["sequence"],
                "kind": kind,
                "state": kind,
            }
            rows.append(r)
            if kind != "rescued_standalone":
                continue
            art, state = fit_standalone_candidate(
                bank, names, original, entry, row_ext, soft=args.soft
            )
            r["state"] = state
            if art:
                glyph = art.pop("glyph")
                r.update(art)
                r["signature"] = gj_eval.bind(label, entry, r["axis"], r["recipe"])
                r["_trial"] = glyph.compile(None)
    return rows


def run_cli(args):
    """CLI entry point for `gj-compose-ext` (compose + full audit of Step C rescued_standalone GJ)."""
    check(1 <= args.jobs <= 64, "Expected between 1 and 64 workers")
    meta_in = records.report(args.readings, "gj-match-ext")
    entries = gj_match.registry(args.reference)
    check(
        meta_in["reference"] == sha(args.reference) and meta_in["font"] == HASHES["Serif"],
        "Mismatched gj-match-ext inputs",
    )
    args.soft = bool(meta_in["soft"])
    ext_rows = {}
    with (args.readings / "readings-ext.jsonl").open(encoding="utf8") as stream:
        for row in map(json.loads, stream):
            ext_rows[row["id"]] = row

    items = [
        (label, entries[label], ext_rows[label])
        for label in sorted(entries)
        if ext_rows[label]["kind"] == "rescued_standalone"
    ]
    if args.limit_count:
        items = items[: args.limit_count]

    with records.destination(args.dest, "gj-compose-ext") as (out, meta):
        if args.jobs == 1 or len(items) <= 1:
            rows = _worker((args, items))
        else:
            count = min(args.jobs, len(items))
            with ProcessPoolExecutor(max_workers=count) as pool:
                chunks = pool.map(
                    _worker, [(args, items[j::count]) for j in range(count)]
                )
                rows = sorted(
                    [r for group in chunks for r in group], key=lambda row: row["id"]
                )

        # Replay every composed glyph from its serialized recipe via regional.piece()!
        images = {}
        with TTFont(args.font, fontNumber=0, lazy=True) as face:
            library.credits(face, args.font, "noto", out)
            catalog = {
                regional.CURRENT: (
                    regional.mappings(face, args.font),
                    face.getGlyphSet(),
                )
            }
            for r in rows:
                if r["state"] != "drawn":
                    continue
                label = r["id"]
                g, gap = replay_extended(entries[label], r["axis"], r["recipe"], catalog)
                check(
                    gap == r["gap"] and g.compile(None) == r.pop("_trial"),
                    "Changed extended CFF replay for " + label,
                )
                images[label] = gj_compose.Proof(g)
                r["proof_gid"] = len(images)

        if images:
            font.write_subset(out, out, entries, images, with_licenses=False)
            proof_ft = ft.Face(str(out / font.PROOF))
            ref_ft = ft.Face(str(args.reference))
            locations = {k: j for j, k in enumerate(images, 1)}

            # Multi-scale 256/384/512 + gj_marks + gj_signs rescan
            for r in rows:
                if r["state"] != "drawn":
                    continue
                label = r["id"]
                pgid = locations[label]
                rgid = entries[label]["gid"]
                a160 = impression(ref_ft, rgid, 160)
                b160 = impression(proof_ft, pgid, 160)
                flags = ["whole"] if "whole" in r["warnings"] else []
                if gj_check.counts(a160) != gj_check.counts(b160):
                    flags.append("topology160")
                if list(gj_marks.changes(a160, b160)):
                    flags.append("cap")
                for name, _, _ in gj_signs.changes(a160, b160):
                    tag = name.split("-")[0]
                    if tag not in flags:
                        flags.append(tag)
                for sz in VERIFY_SIZES:
                    for w in gj_fit.warnings(
                        impression(ref_ft, rgid, sz), impression(proof_ft, pgid, sz)
                    ):
                        tag = f"{w}{sz}"
                        if tag not in flags:
                            flags.append(tag)
                r["warnings"] = flags

            def draw_proof(k):
                return impression(proof_ft, locations[k], 160)

            # Full 9,420-GJ whole-glyph confusion audit + Step B fine_limit local 6x6 guard!
            gj_eval.audit(
                entries,
                ref_ft,
                rows,
                draw_proof,
                soft=args.soft,
                fine_limit=gj_eval.FINE_PATCH_LIMIT,
            )

        counts = Counter(r["state"] for r in rows)
        reasons = Counter(w for r in rows for w in r.get("warnings", ()))
        records.lines(out / "figures.jsonl", rows)
        fields = [
            "id",
            "seq",
            "gid",
            "proof_gid",
            "state",
            "axis",
            "gap",
            "whole",
            "local_patch",
            "nearest",
            "distance",
            "other",
            "alternative",
            "signature",
        ]
        records.table(
            out / "figures.tsv",
            ["figure", "sequence", "reference_gid", *fields[3:], "warnings"],
            (
                [*(r.get(k, "") for k in fields), ",".join(r.get("warnings", ()))]
                for r in rows
            ),
        )
        records.table(
            out / "parts.tsv",
            ["figure", *recipes.FIELDS],
            (
                [r["id"], *(row[k] for k in recipes.FIELDS)]
                for r in rows
                for row in r.get("recipe", ())
            ),
        )
        meta.update(
            font=HASHES["Serif"],
            reference=sha(args.reference),
            readings=sha(args.readings / "summary.json"),
            soft=args.soft,
            fine_patch_limit=gj_eval.FINE_PATCH_LIMIT,
            total=len(rows),
            states=dict(counts),
            drawn=counts["candidate"] + counts["flag"],
            warnings=dict(reasons),
            algorithms={
                m.__name__: sha(Path(m.__file__))
                for m in (
                    pairing,
                    pairing_ext,
                    fine,
                    gj_parts,
                    gj_fit,
                    gj_eval,
                    gj_marks,
                    gj_signs,
                    material,
                    font,
                )
            }
            | {__name__: sha(Path(__file__))},
        )
    print("GJ-COMPOSE-EXT", len(rows), dict(counts), dict(reasons), flush=True)

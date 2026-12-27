"""Repair only reported variable glyphs. Recheck the compiled outlines and raster each pass."""

from __future__ import annotations

import argparse
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib import iup

if __package__:
    from .gothic_data import digest, save
    from .gothic_fit import trial_font
    from .gothic_motion import damp_near
    from .gothic_quality import missing_region, render, soft_iou
    from .gothic_spikes import find, retract
    from .gothic_sweep import (
        GEOMETRY,
        PROBLEMS,
        batch,
        contact_pairs,
        faces,
        inspect,
        read_native,
        verify_reports,
    )
else:
    from gothic_data import digest, save
    from gothic_fit import trial_font
    from gothic_motion import damp_near
    from gothic_quality import missing_region, render, soft_iou
    from gothic_spikes import find, retract
    from gothic_sweep import (
        GEOMETRY,
        PROBLEMS,
        batch,
        contact_pairs,
        faces,
        inspect,
        read_native,
        verify_reports,
    )


@dataclass
class Entry:
    glyph: object
    moves: list
    metrics: tuple[int, int]


def expanded(glyph, tv):
    raw = iup.iup_delta(
        tv.coordinates, list(glyph.coordinates) + [(0, 0)] * 4, glyph.endPtsOfContours
    )
    if len(raw) != len(glyph.coordinates) + 4 or any(x or y for x, y in raw[-4:]):
        raise ValueError("Unexpected point count or non-zero phantoms")
    return np.ascontiguousarray(raw[:-4], dtype=np.float64)


def replace_delta(tv, delta):
    return TupleVariation(
        tv.axes, [(int(x), int(y)) for x, y in np.rint(delta)] + [(0, 0)] * 4
    )


def straighten(entry):
    old = entry.glyph
    fixed, pairs, scores = retract(old)
    moves = []
    for tv in entry.moves:
        # Decode IUP against the old point coordinates before moving the knot.
        shift = expanded(old, tv)
        for knot, handle in pairs:
            shift[handle] = shift[knot]
        moves.append(replace_delta(tv, shift))
    entry.glyph = fixed
    entry.moves = moves
    return {"pairs": pairs, "iou": scores}


def remove_slivers(entry):
    """Limit this to tiny degenerate loops in a glyph flagged for winding changes."""
    g = entry.glyph
    start = 0
    retained = []
    ends = []
    for end in g.endPtsOfContours:
        ids = range(start, end + 1)
        points = np.asarray(g.coordinates[start : end + 1])
        span = np.ptp(points, axis=0)
        if not (len(points) <= 3 and max(span) <= 10 and min(span) <= 2):
            retained.extend(ids)
            ends.append(len(retained) - 1)
        start = end + 1
    if not ends or len(ends) == g.numberOfContours:
        return False
    entry.moves = [replace_delta(v, expanded(g, v)[retained]) for v in entry.moves]
    old = (g.xMin, g.yMin, g.xMax, g.yMax)
    g.coordinates = GlyphCoordinates(g.coordinates[i] for i in retained)
    g.flags = bytearray(g.flags[i] for i in retained)
    g.numberOfContours = len(ends)
    g.endPtsOfContours = ends
    g.recalcBounds(None)
    if old != (g.xMin, g.yMin, g.xMax, g.yMax):
        raise ValueError("Sliver defined a bounding edge")
    return True


def groups_for(g, pairs, side, radius):
    result = []
    ends = np.asarray(g.endPtsOfContours)
    for s, i, j in pairs:
        if s != side:
            continue
        connected = set()
        for a in (i, j):
            ix = int(np.searchsorted(ends, a))
            start = int(ends[ix - 1]) + 1 if ix else 0
            length = int(ends[ix]) + 1 - start
            connected.update(
                start + (a - start + t) % length for t in range(-radius, radius + 1)
            )
        for group in result[:]:
            if connected.intersection(group):
                connected.update(group)
                result.remove(group)
        result.append(connected)
    return [sorted(ids) for ids in result]


def missing(fs, gid, report):
    """Accumulate lost or conflated white areas at all measured instances by side."""
    masks = {}
    base = render(fs[400], gid, pad=64)
    for w in sorted(
        {item[0] for k in ("lost", "merged") for item in report.get(k, [])}
    ):
        actual = render(fs[w], gid, pad=64)
        key = int(w > 400)
        selected = masks.setdefault(key, np.zeros_like(base))
        for holes in (True, False):
            cv2.max(selected, missing_region(base, actual, holes), selected)
    return masks


def adjust(entry, pairs, regions, scale, turn, upem, baseline):
    g = entry.glyph
    # Translate the real outline into the padded rendering frame.
    size = 256 + 2 * 64
    coords = np.array(g.coordinates, dtype=np.float64)
    coords[:, 0] += 64 * upem / 256 + entry.metrics[1] - g.xMin
    proxy = SimpleNamespace(coordinates=coords, endPtsOfContours=g.endPtsOfContours)
    for idx, tv in enumerate(entry.moves):
        side = int(tv.axes["wght"][1] > 0)
        groups = groups_for(g, pairs, side, min(1 + turn, 5))
        if not (groups or side in regions or scale < 1):
            continue
        d = expanded(g, tv) * scale
        if side in regions:
            d = damp_near(
                proxy,
                d,
                regions[side],
                min(8 + turn * 6, 48),
                upem=upem * size / 256,
                baseline=baseline + 64,
            )
        for group in groups:
            d[group] = np.rint(np.mean(d[group], axis=0))
        entry.moves[idx] = replace_delta(tv, d)


def save_subset(entry_map, source, path):
    data = list(entry_map.values())
    font = trial_font([entry.glyph for entry in data])
    font.recalcTimestamp = False
    for field in ("unitsPerEm", "created", "modified"):
        setattr(font["head"], field, getattr(source["head"], field))
    for tag in ("name", "hhea", "OS/2", "fvar", "avar"):
        if tag in source:
            font[tag] = deepcopy(source[tag])
    font["hmtx"].metrics.update({f"g{i}": e.metrics for i, e in enumerate(data)})
    gv = newTable("gvar")
    gv.version = 1
    gv.reserved = 0
    gv.variations = {".notdef": [], **{f"g{i}": e.moves for i, e in enumerate(data)}}
    font["gvar"] = gv
    font.save(path)
    font.close()


def errors(row, pixels):
    return {k for k in GEOMETRY if row.get(k)} | {k for k in PROBLEMS if pixels.get(k)}


def inspect_subset(path, out, workers, binary):
    inspect(path, 0, out, workers, binary)
    table = out / "axis-0.tsv"
    geom = read_native(table)
    pairs = contact_pairs(table)
    if len(geom) < 512 or workers == 1:
        pixels = dict(batch((str(path), 0, range(1, len(geom)))))
    else:
        jobs = (
            (str(path), 0, range(j, min(j + 128, len(geom))))
            for j in range(1, len(geom), 128)
        )
        with ProcessPoolExecutor(max_workers=workers) as pool:
            pixels = {i: row for group in pool.map(batch, jobs) for i, row in group}
    if set(pixels) != set(range(1, len(geom))):
        raise ValueError("Incomplete raster audit of corrected outlines")
    return {i: (geom[i], pixels[i], pairs[i]) for i in pixels}


def baseline(result, source, index, n):
    rows, pixels = verify_reports(result, digest(source), index, n)
    pairs = contact_pairs(result / f"axis-{index}.tsv")
    return {
        gid: (row, px, pairs[gid])
        for gid, row in rows.items()
        if gid != 0 and errors(row, px := pixels["marked"].get(str(gid), {}))
    }


def repair(args):
    index = args.index
    with TTFont(
        args.font, fontNumber=index, lazy=True, recalcTimestamp=False
    ) as source:
        return repair_face(args, source, index)


def repair_face(args, source, index):
    todo = baseline(args.audit, args.font, index, len(source.getGlyphOrder()))
    spikes = find(args.font, index)
    for gid in spikes:
        if gid == 0:
            raise ValueError("Unexpected spike in .notdef")
        todo.setdefault(gid, ({"winding": 0, "reverse": 0}, {}, set()))
    if not todo:
        raise ValueError("No affected letters")
    args.out.mkdir(parents=True, exist_ok=True)
    order = source.getGlyphOrder()
    original = faces(str(args.font), index)
    original[400].set_pixel_sizes(256, 256)
    height = round(original[400].size.ascender / 64)
    edits = {}
    history = []
    for gid in todo:
        name = order[gid]
        edits[gid] = Entry(
            deepcopy(source["glyf"][name]),
            deepcopy(source["gvar"].variations[name]),
            source["hmtx"][name],
        )
    touched = {i: straighten(edits[i]) for i in spikes}
    ids = {}
    current_faces = original
    for turn in range(10):
        if not todo:
            break
        folder = args.out / f"round-{turn}"
        folder.mkdir(exist_ok=True)
        path = folder / "probe.ttf"
        count = Counter()
        current = {}
        if turn == 0 and spikes:
            count["spikes"] = len(spikes)
        for gid, (geo, px, pairs) in todo.items():
            count.update(errors(geo, px))
            e = edits[gid]
            idx = gid if turn == 0 else ids[gid]
            if geo["winding"] and remove_slivers(e):
                pairs = set()
            regions = missing(original if turn == 0 else current_faces, idx, px)
            shrink = 1.0
            if geo["reverse"] or px.get("weight") or turn >= 4:
                shrink = 0.85 if turn < 6 else 0.65
            adjust(e, pairs, regions, shrink, turn, source["head"].unitsPerEm, height)
            current[gid] = e
        print("round", turn, len(todo), dict(count), flush=True)
        ids = {gid: i + 1 for i, gid in enumerate(current)}
        save_subset(current, source, path)
        results = inspect_subset(path, folder, args.workers, args.binary)
        current_faces = faces(str(path), 0)
        todo = {}
        for gid, j in ids.items():
            geo, px, pairs = results[j]
            if soft_iou(
                render(original[400], gid, pad=64),
                render(current_faces[400], j, pad=64),
            ) < (0.9998 if gid in touched else 0.9999):
                raise ValueError(f"Unexpected Regular change at GID {gid}")
            if errors(geo, px):
                todo[gid] = (geo, px, pairs)
        history.append(
            {
                "iteration": turn,
                "checked": len(current),
                "counts": dict(count),
                "remaining": sorted(todo),
            }
        )
        save(args.out / "passes.json", history)
    if todo:
        save(
            args.out / "unresolved.json",
            {
                i: {"geometry": row, "pixels": px, "pairs": sorted(ps)}
                for i, (row, px, ps) in todo.items()
            },
        )
        raise ValueError(f"{len(todo)} unresolved glyphs")
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        subset = Path(tmp) / "corrected.ttf"
        save_subset(edits, source, subset)
        if find(subset, 0):
            raise ValueError("Remaining reversals in repaired subset")
        subset.replace(args.out / "corrected.ttf")
    save(
        args.out / "edits.json",
        {
            "input": digest(args.font),
            "index": index,
            "spikes": touched,
            "gids": list(edits),
            "subset": digest(args.out / "corrected.ttf"),
        },
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--index", required=True, type=int, choices=(0, 1))
    p.add_argument("--audit", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--binary", type=Path)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.workers < 1:
        p.error("Expected positive --workers")
    repair(args)


if __name__ == "__main__":
    main()

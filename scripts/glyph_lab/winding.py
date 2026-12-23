"""Test whether an isolated contour with opposite winding alters small-size coverage.

This diagnostic reads the reference only after inference. A reversed *copy* in
memory acts as a counterfactual. No target, selected model or source file changes.
"""

import argparse
import io
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.pointInsidePen import PointInsidePen
from fontTools.pens.recordingPen import RecordingPen, replayRecording
from fontTools.ttLib import TTFont
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import set_origin
from prepare import digest, render
from qa_data import load
from quality import metrics
from scale_collect import PANELS


def rings(glyph, tables):
    pen = RecordingPen()
    glyph.draw(pen, tables)
    commands = []
    for op, args in pen.value:
        commands.append((op, args))
        if op == "closePath":
            yield commands
            commands = []
    if commands:
        raise ValueError("open TrueType contour")


def opposite(glyph, tables):
    """Find positively oriented outer contours. Leave nested counters alone."""
    if glyph.numberOfContours <= 0:
        return []
    paths = list(rings(glyph, tables))
    if len(paths) != glyph.numberOfContours:
        raise ValueError("inconsistent glyph contours")
    coords = np.asarray(glyph.coordinates)
    ranges = list(
        zip(
            [0, *[i + 1 for i in glyph.endPtsOfContours[:-1]]],
            [i + 1 for i in glyph.endPtsOfContours],
            strict=True,
        )
    )
    bounds = [(coords[a:b].min(0), coords[a:b].max(0)) for a, b in ranges]
    result = []
    for i, path in enumerate(paths):
        pen = AreaPen(None)
        replayRecording(path, pen)
        if pen.value <= 0:
            continue
        a, b = ranges[i]
        start = path[0][1][0]
        contained = False
        for j, (lo, hi) in enumerate(bounds):
            if i == j or np.any(start < lo) or np.any(start > hi):
                continue
            point = PointInsidePen(None, start)
            replayRecording(paths[j], point)
            if point.getResult():
                contained = True
                break
        if not contained:
            result.append((a, b))
    return result


def reverse(glyph, spans):
    for a, b in spans:
        # Keep the same start point, and preserve on-curve flags on all points.
        glyph.coordinates[a + 1 : b] = glyph.coordinates[a + 1 : b][::-1]
        glyph.flags[a + 1 : b] = glyph.flags[a + 1 : b][::-1]


def modified(source, rows):
    data = io.BytesIO()
    flagged = {}
    skipped = 0
    with TTFont(source, recalcBBoxes=False, recalcTimestamp=False) as tt:
        table = tt["glyf"]
        for i, r in enumerate(rows):
            glyph = table[r["id"]]
            if glyph.isComposite():
                skipped += 1
                continue
            spans = opposite(glyph, table)
            if not spans:
                continue
            reverse(glyph, spans)
            flagged[i] = spans
        if flagged:
            tt.save(data)
    if not flagged:
        return None, flagged, skipped
    return ft.Face.from_bytes(data.getvalue()), flagged, skipped


def inspect(root, part):
    rows, ref, order = load(root, part)
    source = ACGJM if part in ("gj", "scale_gj") else IPAMJ
    model = (
        ft.Face(str(root / "proof-scale4/gj-local-preview.otf"))
        if part == "gj"
        else None
    )
    face, flagged, skipped = modified(source, rows)
    results = {}
    for i, spans in flagged.items():
        gid = ref.gids[i]
        changes = {}
        for s in PANELS:
            set_origin(ref.face, s)
            set_origin(face, s)
            a = render(ref.face, gid, s, [])
            b = render(face, gid, s, [])
            delta = np.abs(a.astype(np.int16) - b)
            item = {
                **metrics(a, b),
                "peak": int(delta.max()),
                "pixels": int(np.sum(delta >= 32)),
            }
            if model is not None:
                set_origin(model, s)
                raster = render(model, model.get_char_index(0xF0000 + i), s, [])
                item["original"] = metrics(a, raster)
                item["reversed"] = metrics(b, raster)
            changes[str(s)] = item
        results[rows[i]["id"]] = {"spans": spans, "sizes": changes}
    counts = {
        str(s): int(sum(row["sizes"][str(s)]["changed"] for row in results.values()))
        for s in PANELS
    }
    changed = sum(
        any(k["changed"] for k in row["sizes"].values()) for row in results.values()
    )
    report = {
        "order": order,
        "source": digest(source),
        "n": len(rows),
        "skipped_composite": skipped,
        "flagged": len(flagged),
        "changed": changed,
        "counts": counts,
        "rows": results,
    }
    folder = root / "winding"
    folder.mkdir(exist_ok=True)
    save_json(folder / f"{part}.json", report)
    print(
        part,
        len(rows),
        "composites excluded",
        skipped,
        "candidate",
        len(flagged),
        "changed",
        changed,
        counts,
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "parts",
        nargs="+",
        choices=["gj", "ivs", "scale_gj", "validation", "supplement"],
    )
    args = p.parse_args()
    for key in args.parts:
        inspect(args.root, key)

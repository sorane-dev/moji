"""Repair an interpolation contact in the *compiled* font, never the approved subset.

Prefer binding only adjacent vertices near the contact. Repeat the independent
FreeType readback at all 401 integer weights on every proposed fix and once
more on the complete final face. Preserve Regular exactly.
"""

import argparse
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from motion_font import REGIONS
from motion_geometry import ASCENT, SCALE, UPEM, ContourSet, quantize
from motion_repair import group as link
from pan_axis import check, normal_field
from pan_codec import mini, program
from pan_contact import collision_groups
from pan_extra import write_edit
from pan_font import records
from pan_guard import defects, files, rows
from pan_plan import GROUPS, SIZES, digest, read, store
from pan_repair import pin
from pan_shapes import WIDTH, unpack


def programs(directory, entries):
    """One independent minifont for a batch of candidate repairs."""
    face, _ = mini([glyph["loops"] for glyph, m in entries])
    regular = directory / "regular.otf"
    regular.write_bytes(face._filebodys[0])
    b = FontBuilder(UPEM, isTTF=False)
    names = [".notdef"] + [f"g{i}" for i in range(len(entries))]
    b.setupGlyphOrder(names)
    b.setupCharacterMap({0xF0000 + i: n for i, n in enumerate(names[1:])})
    b.setupHorizontalMetrics({n: (UPEM, 0) for n in names})
    b.setupHorizontalHeader(ascent=ASCENT, descent=ASCENT - UPEM)
    b.setupNameTable(dict(familyName="Local check", styleName="Regular"))
    b.setupOS2()
    b.setupPost(keepGlyphNames=False)
    b.setupFvar([("wght", 300, 400, 700, "Weight")], [])
    chars = {".notdef": T2CharString(bytecode=b"")}
    for (r, m), name in zip(entries, names[1:], strict=True):
        chars[name] = T2CharString(bytecode=program(r["loops"], moves=m.tolist()))
    b.setupCFF2(chars, regions=REGIONS)
    b.setupMaxp()
    b.font.recalcBBoxes = False
    variable = directory / "axis.otf"
    b.save(variable)
    return regular, variable


def validate(root, entries):
    with TemporaryDirectory() as work:
        dest = Path(work)
        witnesses = programs(dest, entries)
        path = dest / "check.tsv"
        subprocess.run(
            [root / "pan/pan_verify", *witnesses, path, "1", "0", "1", "1"],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        return list(rows(path))


def suggest(glyph, old, bad):
    loops = unpack(glyph["loops"])
    item = ContourSet.read(loops)
    # Tiny curves drawn at a cusp may round in opposite directions at a
    # single weight. Linking the endpoints prevents that relative motion.
    value = np.asarray(old, dtype=np.float64)
    raw = value / [SCALE, -SCALE]
    w = bad["weight"] or bad["bad_at"]
    grid = sorted(
        {n for n in (w - 2, w - 1, w, w + 1, w + 2, 300, 500, 600, 700) if 300 <= n <= 700 and n != 400}
    )

    def candidates():
        for radius in (1.0, 3.0, 6.0, 10.0, 15.0, 22.0):
            yield f"linked-{radius}", link(item, raw, radius, cusps=True)
        for name, grouped in collision_groups(item, value, w):
            delta = grouped / [SCALE, -SCALE]
            yield name, delta
            yield name + "-linked", link(item, delta, 5.0, cusps=True)
        for s in (0.997, 0.99, 0.98, 0.96, 0.92, 0.85, 0.74, 0.62, 0.5, 0.4, 0.3, 0.2, 0.12, 0.07):
            yield f"reduced-{s}", raw * s
            yield f"joined-{s}", link(item, raw, 8.0, cusps=True) * s
        for s in (1.04, 1.15, 1.3, 1.5, 1.7, 2.0):
            yield f"stronger-{s}", raw * s
        secondary = normal_field(loops)
        for s in (1.0, 0.75, 0.5, 0.33, 0.15, 0.08, 0.03):
            yield f"normal-{s}", secondary * s

    seen = set()
    for tag, v in candidates():
        q = quantize(v)
        if np.array_equal(q, value) or q.tobytes() in seen:
            continue
        seen.add(q.tobytes())
        for current in (q, pin(item, q)):
            reason, checked = check(item, current, grid, steps=128)
            if reason is None:
                moves, areas = checked
                yield tag, moves, areas
                break


def repair(root, style, group, label, output):
    base = root / "pan" / style / group
    data = read(base / label / "report.json")
    target = {int(k): r for k, r in data["errors"].items()}
    regular, vf = files(root, style, group)
    verify = data["config"]
    if (
        verify["tool"] != digest(root / "pan/pan_verify")
        or verify["font"] != digest(vf)
        or verify["source"] != digest(regular)
    ):
        raise ValueError("stale audit")
    inputs = read(vf.with_suffix(".json"))["edits"]
    selected = {k // WIDTH * WIDTH for k in target}
    glyphs = {}
    suggestions = {}
    for glyph, motion in records(
        root, style, group, SIZES[GROUPS.index(group)], True, inputs, slices=selected
    ):
        i = glyph["gid"]
        if i not in target:
            continue
        if glyph["kind"] in ("approved", "space", "notdef"):
            raise ValueError(f"protected glyph {i}")
        glyphs[i] = glyph
        suggestions[i] = suggest(glyph, motion, target[i])
    if set(glyphs) != set(target):
        raise ValueError("missing target glyph")
    edits = []
    log = []
    dropped = []
    turn = 0
    while suggestions:
        turn += 1
        batch = []
        for i in list(suggestions):
            choice = next(suggestions[i], None)
            if choice is None:
                suggestions.pop(i)
                dropped.append(i)
            else:
                batch.append((i, *choice))
        if not batch:
            break
        tests = validate(root, [(glyphs[i], steps) for i, tag, steps, area in batch])
        for (i, tag, steps, area), rec in zip(batch, tests, strict=True):
            if list(defects(rec)):
                continue
            edits.append(dict(glyphs[i], moves=steps.tolist()))
            log.append(dict(gid=i, strategy=tag, area=area, check=rec))
            suggestions.pop(i)
        print("repair", turn, "ok", len(log), "pending", len(suggestions), flush=True)
    folder = base / output
    folder.mkdir(exist_ok=True, parents=True)
    cfg = dict(
        plan=digest(root / f"pan/plan-{group}.json"),
        style=style,
        group=group,
        axis_only=True,
        prior=digest(vf),
        inputs=inputs,
        report=digest(base / label / "report.json"),
    )
    stamps = write_edit(folder, edits, cfg)
    stats = dict(repaired=len(edits), failed=dropped, technique=dict(Counter(q["strategy"] for q in log)))
    store(folder / "index.json", dict(config=cfg, files=stamps, summary=stats, report=log))
    print(style, group, stats, flush=True)
    if dropped:
        raise ValueError("unresolved contacts")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style")
    p.add_argument("group")
    p.add_argument("--label", default="integer")
    p.add_argument("--output", default="fixed")
    repair(**vars(p.parse_args()))

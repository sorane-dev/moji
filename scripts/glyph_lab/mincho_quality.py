"""Release checks on the serialized two-face Bunsen Mincho, relative to v0.22.0."""

from __future__ import annotations

import csv
import json
import os
import struct
import subprocess
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from itertools import combinations, pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

import freetype as ft
import numpy as np
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.sfnt import calcChecksum

import bunsen_mincho as mincho
from bunsen_gothic import gothic_gate as gate
from bunsen_gothic import gothic_sweep as sweep
from bunsen_gothic import gothic_variants
from bunsen_gothic.gothic_quality import ink, render, soft_iou
from bunsen_gothic.gothic_screen import Enclosures, observed
from compact_collection import inspect
from duo_otc import digest, require

TEXT_WEIGHTS = (
    300,
    313,
    341,
    352,
    383,
    401,
    450,
    473,
    500,
    532,
    557,
    575,
    600,
    619,
    658,
    665,
    690,
    700,
)
PHASES = (
    (0, 0),
    (16, 0),
    (32, 0),
    (-16, 0),
    (0, -16),
    (0, 16),
    (16, -16),
    (-16, 16),
    (32, 16),
)
SCALES = (256, 384, 512, 640)
TEXT_SIZES = range(9, 65)


def verify_tables(old, new, changes):
    """Check the exact address and value of each changed delta, including sparse tuples."""
    tags = set(old.reader.keys())
    require(tags == set(new.reader.keys()), "Table list changed")
    different = {tag for tag in tags if old.reader[tag] != new.reader[tag]}
    require(
        different == {"gvar", "head", "name"}, f"Unexpected table changes {different}"
    )
    expected = {tag: deepcopy(old[tag]) for tag in ("name", "head")}
    mincho.update_version(expected)
    require(
        expected["name"].compile(old) == new.reader["name"],
        "Unexpected family or version change",
    )
    a = expected["head"].compile(old)
    b = new.reader["head"]
    require((a[:8], a[12:]) == (b[:8], b[12:]), "Unexpected header change")
    a, b = old.reader["gvar"], new.reader["gvar"]
    start = old["gvar"].offsetToGlyphVariationData
    require(
        len(a) == len(b) and a[:start] == b[:start],
        "Changed gvar offsets or shared tuples",
    )
    count = old["maxp"].numGlyphs
    offsets = struct.unpack_from(f">{count + 1}I", a, 20)
    actual = {
        gid
        for gid, (lo, hi) in enumerate(pairwise(offsets))
        if a[start + lo : start + hi] != b[start + lo : start + hi]
    }
    require(actual == changes.keys(), f"Wrong gvar coverage {actual ^ changes.keys()}")
    for gid, edits in changes.items():
        name = old.getGlyphName(gid)
        records = deepcopy(old["gvar"].variations[name])
        mincho.apply(records, edits)
        require(
            records == new["gvar"].variations[name], f"Unexpected movement in {name}"
        )


def verify_layout(base, target, index, old, new, original):
    a, b = gate.harfbuzz(base, index), gate.harfbuzz(target, index)
    inputs = gate.build_reach(old)
    require(inputs == gate.build_reach(new), "Changed cmap or variation sequences")
    if index == 0:
        report = gate.layout(b, a, original, new)
        uvs = {seq: gid for seq, gid in inputs.items() if len(seq) == 2}
        require(
            len(uvs) == 11482 and all(gate.shape(b, s) == [g] for s, g in uvs.items()),
            "IVS substitution failed",
        )
        report["full_uvs"] = {"count": len(uvs), "errors": 0}
    else:
        report = {
            key: {
                "count": len(inputs),
                "errors": sum(
                    gate.shape(a, s, vert=v) != gate.shape(b, s, vert=v) for s in inputs
                ),
            }
            for key, v in (("horizontal", False), ("vertical", True))
        }
    require(
        all(row["count"] and not row["errors"] for row in report.values()),
        f"Layout regression {report}",
    )
    advances = gate.advances(a, b, None, None, new["maxp"].numGlyphs)
    require(
        not any(any(d.values()) for d in advances.values()),
        f"Advance changed {advances}",
    )
    return {
        "substitutions": {k: v["count"] for k, v in report.items()},
        "advance_errors": advances,
    }


def check_blends(target, index, edits, checker, workers):
    """Exhaust the normalized FreeType axis for the edited glyphs only."""
    gids = sorted(edits)
    out = subprocess.check_output(
        [checker, target, str(index), "--blend", *map(str, gids)],
        text=True,
        env={**os.environ, "OMP_NUM_THREADS": str(workers)},
    )
    rows = list(csv.DictReader(out.splitlines(), delimiter="\t"))
    require(
        gids and [int(r["gid"]) for r in rows] == gids,
        "Incomplete normalized axis audit",
    )
    samples = 2 * 65536 + 1
    for row in rows:
        require(
            int(row["samples"]) == samples
            and int(row["new_hits"]) == int(row["winding"]) == 0,
            f"Normalized axis regression {index=} {row}",
        )
    return {"glyphs": len(rows), "positions": samples, "new_hits": 0, "winding": 0}


def check_axis(base, target, index, edits, folder, checker, workers):
    reports = []
    for path in (base, target):
        dest = folder / ("before" if path == base else "after")
        dest.mkdir(exist_ok=True)
        scores = sweep.inspect(path, index, dest, workers, checker)
        rows = sweep.read_native(dest / f"axis-{index}.tsv")
        # Each native row counts weights with a new contact, even if multiple
        # segment pairs meet at that weight. The sweep summary counts glyphs.
        scores["new_hit_instances"] = sum(r["new_hits"] for r in rows.values())
        require(
            not scores["reverse"] and not scores["winding"],
            "Area or winding regression",
        )
        hits = {g: r["first"] for g, r in rows.items() if r["new_hits"]}
        if path == base:
            require(
                hits == {g: v[0].first_wght for g, v in edits.items()},
                "Ledger does not reproduce all original contacts",
            )
            reference = rows
        else:
            require(not hits, f"Remaining contacts {hits}")
            for gid, row in rows.items():
                require(
                    all(
                        row[key] == reference[gid][key]
                        for key in ("original_hits", "points", "metrics")
                    ),
                    f"Geometry or advance changed at {gid}",
                )
        reports.append(scores)
    return {
        "before": reports[0],
        "after": reports[1],
        "normalized_after": check_blends(target, index, edits, checker, workers),
    }


def events(before, after):
    """Track identities. Losing one counter while recovering another still matters."""
    live = [i for i, a in enumerate(before) if a]
    lost = {(i,) for i in live if not after[i]}
    joined = {
        (i, j)
        for i, j in combinations(live, 2)
        if before[i] != before[j] and after[i] and after[i] == after[j]
    }
    return lost | joined


def reference(face, gid):
    mask = render(face, gid, pad=64)
    return Enclosures(mask, 64 + round(face.size.ascender / 64))


def check_text(job):
    base, target, index, gid = job
    a, b = ft.Face(str(base), index=index), ft.Face(str(target), index=index)
    a.set_var_design_coords([400])
    ref = reference(a, gid)
    if not ref.count:
        return 0
    for w in TEXT_WEIGHTS:
        for f in (a, b):
            f.set_var_design_coords([w])
        for size in TEXT_SIZES:
            for x, y in PHASES:
                before = observed(ref, a, gid, size, x, y)
                after = observed(ref, b, gid, size, x, y)
                if not np.array_equal(before, after) and events(before, after):
                    raise ValueError(
                        f"Counter regression {index=} {gid=} {w=} {size=} {x=} {y=}"
                    )
    return len(TEXT_WEIGHTS) * len(TEXT_SIZES) * len(PHASES)


def check_text_pair(job):
    """Compare each IVS pair per rendering. A gain elsewhere cannot offset a loss."""
    base, target, i, j = job
    fonts = [ft.Face(str(path), index=0) for path in (base, target)]
    totals = np.zeros((2, 2, 2), dtype=np.int64)
    matrix = ft.Matrix(65536, 0, 0, 65536)
    for w in range(300, 701):
        for face in fonts:
            face.set_var_design_coords([w])
        for k, (x, y) in enumerate(PHASES if w in TEXT_WEIGHTS else [(0, 0)]):
            for face in fonts:
                face.set_transform(matrix, ft.Vector(x, y))
            for size in TEXT_SIZES:
                matches = []
                for face in fonts:
                    a, b = (render(face, g, size, pad=size // 4) for g in (i, j))
                    matches.append(
                        (np.array_equal(a, b), np.array_equal(a >= 128, b >= 128))
                    )
                if any(new and not old for old, new in zip(*matches)):
                    raise ValueError(
                        f"New IVS match {i=} {j=} {w=} {size=} {x=} {y=} {matches=}"
                    )
                totals[int(k != 0)] += matches
    return totals


def check_text_variants(base, target, groups, edits, workers):
    pairs = sorted(
        {
            (a, b)
            for gids in groups.values()
            for a, b in combinations(gids, 2)
            if a in edits or b in edits
        }
    )
    require(len(pairs) == 10, "Unexpected IVS coverage for edited glyphs")
    jobs = [(base, target, a, b) for a, b in pairs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        totals = sum(pool.map(check_text_pair, jobs))
    result = {"pairs": len(pairs)}
    for key, n, counts in zip(
        ("aligned", "shifted"), (401, len(TEXT_WEIGHTS) * (len(PHASES) - 1)), totals
    ):
        result[key] = {
            "comparisons": len(pairs) * len(TEXT_SIZES) * n,
            "identical_before": dict(zip(("gray", "binary"), counts[0].tolist())),
            "identical_after": dict(zip(("gray", "binary"), counts[1].tolist())),
            "new_matches": 0,
        }
    return result


def counter_history(fs, gid):
    """A gap can close at one raster size even in the default. Track each pair across sizes."""
    ref = reference(fs[400], gid)
    active = None
    for index, size in enumerate(SCALES):
        default = observed(ref, fs[400], gid, size)
        issues = {
            (w, *e)
            for w, f in fs.items()
            if w != 400
            for e in events(default, observed(ref, f, gid, size))
        }
        active = issues if active is None else active & issues
        if not active:
            return index
    return len(SCALES)


def check_raster(base, target, index, edits, folder, workers):
    old = sweep.faces(str(base), index)
    new = sweep.faces(str(target), index)
    overlap, delta = 1.0, 0.0
    for gid in edits:
        existing = sweep.check_glyph(old, gid)
        require(
            not any(existing.get(k) for k in sweep.PROBLEMS),
            f"Unexpected baseline mask {gid}",
        )
        for w, f in old.items():
            a, b = render(f, gid, pad=64), render(new[w], gid, pad=64)
            if w == 400:
                require(np.array_equal(a, b), f"Default changed {gid}")
            overlap = min(overlap, soft_iou(a, b))
            delta = max(delta, abs(1 - ink(b) / ink(a)))
    require(overlap >= 0.9998 and delta <= 0.00015, "Excessive outline change")
    report = folder / f"pixels-{index}.json"
    summary = sweep.raster(target, index, report, workers)
    marked = json.loads(report.read_text())["marked"]
    require(
        summary["empty"] == summary["weight"] == 0
        and summary["unmoved"] == 1
        and marked["0"]["unmoved"],
        "Unexpected weight or blank",
    )
    require(
        not any(str(g) in marked for g in edits),
        "New raster warning in corrected glyphs",
    )
    ids = [int(g) for g, r in marked.items() if r.get("lost") or r.get("merged")]
    histories = {gid: counter_history(new, gid) for gid in ids}
    counts = {
        size: sum(n > k for n in histories.values()) for k, size in enumerate(SCALES)
    }
    with ProcessPoolExecutor(max_workers=workers) as pool:
        checks = list(pool.map(check_text, [(base, target, index, g) for g in edits]))
    return {
        "min_iou": overlap,
        "max_relative_ink_change": delta,
        "summary": summary,
        "counter_warnings": len(ids),
        "persistent_through": counts,
        "text_glyphs": sum(bool(n) for n in checks),
        "text_comparisons": sum(checks),
    }


def verify(base, target, mj, sources, workers):
    require(digest(base) == mincho.BASE_SHA, "Wrong Mincho reference")
    sha = digest(target)
    edits = mincho.read_edits()
    report = {
        "name": target.name,
        "sha256": sha,
        "bytes": target.stat().st_size,
        "freetype_py": ft.version(),
        "text_weights": TEXT_WEIGHTS,
        "text_px_range": [TEXT_SIZES[0], TEXT_SIZES[-1]],
        "offsets_26_6": PHASES,
        "faces": [],
    }
    with (
        TemporaryDirectory() as tmp,
        TTCollection(base, lazy=True, recalcTimestamp=False, recalcBBoxes=False) as old,
        TTCollection(target, lazy=True, checkChecksums=2) as new,
        TTFont(mj, lazy=True) as original,
    ):
        work = Path(tmp)
        checker = work / "compact_audit"
        sweep.compile_checker(checker)
        parts = inspect(target, work)
        require(
            len(new.fonts) == len(parts) == 2, "Expected two independent Mincho faces"
        )
        for i, (face, changes) in enumerate(edits.items()):
            info = parts[i]
            print("Checking", face, len(changes), "glyphs", flush=True)
            require(
                calcChecksum((work / str(i)).read_bytes()) == 0xB1B0AFBA,
                "Invalid split font checksum",
            )
            with (sources / face / "sources.tsv").open(encoding="utf-8") as stream:
                names = {
                    int(r["gid"]): r["original_name" if i == 0 else "gj_name"].upper()
                    for r in csv.DictReader(stream, delimiter="\t")
                }
            require(
                all(names[g] == row[0].source for g, row in changes.items()),
                "Source ledger mismatch",
            )
            verify_tables(old[i], new[i], changes)
            info.update(
                face=face,
                glyphs=new[i]["maxp"].numGlyphs,
                changed=len(changes),
                points=sum(len({e.point for e in row}) for row in changes.values()),
            )
            info["layout"] = verify_layout(base, target, i, old[i], new[i], original)
            info["axis"] = check_axis(base, target, i, changes, work, checker, workers)
            info["raster"] = check_raster(base, target, i, changes, work, workers)
            report["faces"].append(info)
        groups = gothic_variants.grouped(new[0])
        variants = gothic_variants.compare(
            groups,
            ft.Face(str(mj)),
            sweep.faces(str(base), 0),
            sweep.faces(str(target), 0),
        )
        require(
            variants["distinct_pairs"] == 8267 and not variants["issues"],
            "Variant identities changed",
        )
        report["variants"] = variants
        report["text_variants"] = check_text_variants(
            base, target, groups, edits["MJ"], workers
        )
    require(digest(target) == sha, "Mincho candidate changed during verification")
    return report

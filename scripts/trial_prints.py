#!/usr/bin/env python3
"""Recheck full, non-PUA-remapped trial volumes against the source GJ.

Large unhinted proofs ask whether the original site remains repaired.
At 9-18 ppem measure *both* rescued and lost reference features. Never use a
net total as an approval rule. A degree of disagreement need not be an error
in the definition: the reference design can also differ from this one.
"""

import argparse
import logging
from collections import Counter, defaultdict
from contextlib import ExitStack
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import freetype as ft
import numpy as np
from check_definition_prints import (
    EXTRA,
    GRIDS,
    changed,
    evidence,
    locate,
    normal,
    placed,
    tile_mask,
)
from finish_plan import overlaps, read, require, save
from fontTools.ttLib import TTFont
from trial_catalog import CAT, FACES, HANDS, PATCHES, grouping, hashfile, variant

NATIVE = ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_NO_AUTOHINT | ft.FT_LOAD_PEDANTIC
COVER = (64, 102, 140)
SIZES = tuple(range(9, 19))
READS = (*GRIDS, *EXTRA)


def cp(change):
    return int(change["cp"].removeprefix("U+"), 16)


def check_input(root, catalog, edits, patches):
    trials = read(root / "trials.json")
    entries = read(edits)
    src = read(catalog)
    require(
        trials["catalog"] == hashfile(catalog) == entries["catalog"]
        and trials["edits"] == hashfile(edits)
        and trials["overlay"] == hashfile(patches),
        "unrelated review",
    )
    require(entries["schema"] == 1 and entries["review_only"] is True, "not a trial")
    by = {case["change"]["id"]: case for case in entries["cases"]}
    records = {}
    for t, (batch, group) in enumerate(
        zip(trials["batches"], grouping(entries["cases"]), strict=True), 1
    ):
        path = root / f"unapproved-{t}.json"
        require(
            batch["catalog"] == hashfile(path) and read(path) == variant(src, group),
            "changed working catalog",
        )
        require(batch["ids"] == [q["id"] for q in group.values()], "wrong batch")
        records[t] = {cp(by[i]["change"]): by[i] for i in batch["ids"]}
        require(len(records[t]) == len(batch["ids"]), "duplicate codepoint")
    return records


def open_volumes(root, versions, hand, label, archive):
    common = None
    files = []
    hashes = []
    fmt, hint = FACES[label]
    for t in versions:
        folder = root / str(t) / hand
        volume = folder / (label + "." + fmt)
        path = folder / (label + ".json")
        seal = read(folder / (label + "-done.json"))
        require(
            seal["manifest"] == hashfile(path) and seal["font"] == hashfile(volume),
            "changed volume",
        )
        stamp = read(path)
        require(
            stamp["format"] == fmt
            and stamp["style"] == ("gothic" if hand == "gothic" else "mincho")
            and stamp["weight"] == ("Regular" if hand == "gothic" else hand.title())
            and stamp["tt_hinting" if fmt == "ttf" else "cff_hinting"] == hint,
            "different settings",
        )
        info = stamp["volumes"]
        require(
            len(info) == 1
            and info[0]["volume_name"] == "GJ"
            and not info[0]["missing_ref_glyphs"],
            "incomplete volume",
        )
        if common is None:
            common = seal["inputs"]
            require(
                common["acgjm"] == archive
                and common["trials"] == hashfile(root / "trials.json"),
                "different references",
            )
        require(common == seal["inputs"], "inconsistent inputs")
        files.append(volume)
        hashes.append(seal["font"])
    return files, hashes, common


def programs(f):
    if "CFF " in f:
        top = f["CFF "].cff.topDictIndex[0]
        require(
            not len(top.GlobalSubrs) and not getattr(top.Private, "Subrs", None),
            "unexpected subroutines",
        )
        return [
            top.CharStrings[k].bytecode for k in f.getGlyphOrder()
        ], top.Private.rawDict
    data = f.getTableData("glyf")
    loc = f["loca"].locations
    global_tables = {
        k: f.getTableData(k) for k in ("cvt ", "fpgm", "prep", "gasp") if k in f
    }
    return [data[a:b] for a, b in pairwise(loc)], global_tables


def compare_fonts(before, after, targets):
    require(before.getGlyphOrder() == after.getGlyphOrder(), "different glyph order")
    for table in ("cmap", "name"):
        require(
            before.getTableData(table) == after.getTableData(table),
            "different " + table,
        )
    units = before["head"].unitsPerEm
    require(units == after["head"].unitsPerEm, "different em")
    names = before.getBestCmap()
    intended = {names[c] for c in targets}
    require(
        len(intended) == len(targets)
        and {x for x, v in names.items() if v in intended} == set(targets),
        "ambiguous GJ slot",
    )
    require(
        all(names[c] == "gj" + v["change"]["figure"][2:] for c, v in targets.items()),
        "reassigned GJ",
    )
    old, g0 = programs(before)
    new, g1 = programs(after)
    require(g0 == g1, "global hint settings changed")
    points = set()
    for label, prev, next_ in zip(before.getGlyphOrder(), old, new, strict=True):
        for tag in ("hmtx", "vmtx"):
            require(before[tag][label][0] == after[tag][label][0], "changed advance")
            if label not in intended:
                require(before[tag][label] == after[tag][label], "changed bearing")
        if prev != next_:
            points.add(label)
    require(points <= intended, "unrelated glyph programs changed")
    return {
        "compared": len(old),
        "repertoire": len(names),
        "changed": sorted(points),
        "targets": sorted(intended),
    }


def padded(path, code, size, flags):
    # Measure the normal horizontal layout at an integer pen position.
    face = ft.Face(str(path))
    face.set_pixel_sizes(0, size)
    gid = face.get_char_index(code)
    require(gid != 0, "missing character")
    face.load_glyph(gid, flags | ft.FT_LOAD_RENDER)
    glyph = face.glyph
    bitmap = glyph.bitmap
    require(
        bitmap.pixel_mode == ft.FT_PIXEL_MODE_GRAY
        and bitmap.pitch > 0
        and bitmap.width,
        "missing native proof",
    )
    pad = 3
    baseline = round(size * face.ascender / face.units_per_EM) + pad
    data = np.array(bitmap.buffer, dtype=np.uint8).reshape(bitmap.rows, bitmap.pitch)[
        :, : bitmap.width
    ]
    out = np.zeros((size + 2 * pad,) * 2, np.uint8)
    x, y = glyph.bitmap_left + pad, baseline - glyph.bitmap_top
    require(
        x >= 0
        and y >= 0
        and y + data.shape[0] <= len(out)
        and x + data.shape[1] <= len(out),
        "overhang",
    )
    out[y : y + data.shape[0], x : x + data.shape[1]] = data
    return out, baseline, glyph.advance.x


def regions(mask, ink):
    result = cv2.connectedComponentsWithStats(
        np.ascontiguousarray(mask, np.uint8), connectivity=8 if ink else 4
    )
    _, labels, boxes, _ = result
    if not ink:
        labels[
            np.isin(
                labels, np.r_[labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]
            )
        ] = 0
    return labels, boxes


def views(reference, size, baseline, *, indices=False):
    # Project the reference region to the low resolution grid. Each
    # selected cell must cover at least 0.1 square pixel of that region.
    image, base, _ = reference
    n = len(image) - 6
    pos = np.arange(len(image)) + 0.5
    u = np.floor((pos - 3) * size / n + 3).astype(int)
    v = np.floor((pos - base) * size / n + baseline).astype(int)
    width = size + 6
    require(min(u.min(), v.min()) >= 0 and max(u.max(), v.max()) < width, "bad grid")
    pixels = (v[:, None] * width + u).ravel()
    scale = (size / n) ** 2
    fields = []
    ids = []
    for ink, mask in ((True, image >= 128), (False, image < 128)):
        labels, boxes = regions(mask, ink)
        selected = np.flatnonzero(
            (boxes[:, 4] * scale >= 0.5) & (np.arange(len(boxes)) != 0)
        )
        count = np.bincount(
            pixels + labels.ravel() * width**2, minlength=width**2 * len(boxes)
        ).reshape(len(boxes), -1)
        selected = selected[count[selected].sum(axis=1) > 0]
        fields.append(count[selected] * scale >= 0.1)
        ids.append(selected)
    return (
        (fields, dict(zip(("ink", "white"), ids, strict=True))) if indices else fields
    )


def survives(bitmap, level, projected):
    result = {}
    for kind, areas in zip(("ink", "white"), projected, strict=True):
        ink = kind == "ink"
        mask = bitmap >= level if ink else bitmap < level
        labels = regions(mask, ink)[0].ravel()
        comp = int(labels.max()) + 1
        idx, at = np.nonzero(areas)
        seen = (
            np.bincount(idx * comp + labels[at], minlength=comp * len(areas)).reshape(
                len(areas), comp
            )[:, 1:]
            > 0
        )
        result[kind] = (seen & (seen.sum(0) == 1)).any(1)
    return result


def differences(a, b, high, size, y):
    common, ids = views(high, size, y, indices=True)
    item = {
        "size": size,
        "changes": [],
        "different": int(abs(a.astype(int) - b).sum()),
    }
    for k in ("ink", "white"):
        item[k] = {"lost": 0, "gained": 0, "available": 0}
    for threshold in COVER:
        first = survives(a, threshold, common)
        last = survives(b, threshold, common)
        for k, p in first.items():
            q = last[k]
            target = item[k]
            target["available"] += len(p)
            for side, mask in (("lost", p & ~q), ("gained", q & ~p)):
                target[side] += int(mask.sum())
                item["changes"].extend(
                    [threshold, k, int(index), side] for index in ids[k][mask]
                )
    return item


def small(before, after, ref, code, label):
    high = padded(ref, code, 256, NATIVE | ft.FT_LOAD_NO_HINTING)
    metrics = {}
    configs = [(label, NATIVE)]
    if label == "ttf":
        configs.append(("default", ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_PEDANTIC))
    for mode, flags in configs:
        records = []
        for size in SIZES:
            a, y, u = padded(before, code, size, flags)
            b, z, v = padded(after, code, size, flags)
            require((y, u) == (z, v), "different placement")
            records.append(differences(a, b, high, size, y))
        metrics[mode] = records
    return metrics


def stable_intersection(rows):
    sites = []
    for w in rows[0]:
        if all(any(overlaps(w, q) for q in z) for z in rows[1:]):
            sites.append(w)
    return sites


def measurements(paths, source, hand, label, records):
    fmt = FACES[label][0]
    form = hand + ("/ttf" if fmt == "ttf" else "/cff")
    found = {}
    hits = defaultdict(list)
    joins = defaultdict(Counter)
    for t, row in records.items():
        for code, case in row.items():
            uid = case["change"]["id"]
            found[uid] = {
                "form": form,
                "warnings": [],
                "large": [],
                "small": small(paths[0], paths[t], source, code, label),
            }
    for side, phase in READS:
        faces = [placed(path, side, phase) for path in paths]
        ref = placed(source, side, phase)
        cache = {}
        for t, row in records.items():
            for code, case in row.items():
                if code not in cache:
                    given = tile_mask(ref, code)
                    original = tile_mask(faces[0], code)
                    scratch = {}
                    old = locate(given, original, scratch)
                    cache[code] = given, original, scratch, old
                given, original, scratch, old = cache[code]
                new = tile_mask(faces[t], code)
                added, reduced = changed(old, locate(given, new, scratch))
                uid = case["change"]["id"]
                outcome = found[uid]
                hits[uid].append([normal(v, side) for v in reduced])
                repaired = []
                if added:
                    outcome["warnings"].append([side, phase, "topology"])
                for j, segment in enumerate(case["bridges"].get(form, [])):
                    fixed, bad = evidence(given, original, new, segment, phase)
                    if bad:
                        outcome["warnings"].append([side, phase, "junction"])
                    if fixed:
                        joins[uid][j] += 1
                        repaired.append(j)
                outcome["large"].append(
                    {"grid": [side, phase], "removed": reduced, "joined": repaired}
                )
    for uid, record in found.items():
        record["stable"] = stable_intersection(hits[uid])
        record["joins"] = [j for j, n in joins[uid].items() if n == len(READS)]
    return found


def run(root, edits, archive, output, catalog, patches, hands, labels):
    cv2.setNumThreads(1)
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    require(not output.exists(), "choose a new report")
    labels = labels or list(FACES)
    hands = hands or list(HANDS)
    require(
        len(labels) == len(set(labels)) and len(hands) == len(set(hands)),
        "duplicate format",
    )
    records = check_input(root, catalog, edits, patches)
    data = {
        "review_only": True,
        "edits": hashfile(edits),
        "grids": READS,
        "sizes": SIZES,
        "levels": COVER,
        "freetype": ft.version(),
        "hands": hands,
        "faces": labels,
        "batches": len(records),
        "prints": {},
        "measurements": {},
    }
    src = hashfile(archive)
    with TemporaryDirectory() as folder:
        with ZipFile(archive) as z:
            (entry,) = [s for s in z.namelist() if s.split("/")[-1] == "acgjm.ttf"]
            reference = Path(folder) / "source.ttf"
            reference.write_bytes(z.read(entry))
        for hand in hands:
            for label in labels:
                key = hand + "/" + label
                print("measure", key, flush=True)
                paths, hashes, info = open_volumes(
                    root, [0, *records], hand, label, src
                )
                require(data.setdefault("inputs", info) == info, "mixed builds")
                with ExitStack() as stack:
                    series = [stack.enter_context(TTFont(f, lazy=True)) for f in paths]
                    checks = [
                        compare_fonts(series[0], series[tag], v)
                        for tag, v in records.items()
                    ]
                data["prints"][key] = {"files": hashes, "tested": checks}
                result = measurements(paths, reference, hand, label, records)
                data["measurements"][key] = result
                print(
                    "compared",
                    len(result),
                    "with recovery",
                    sum(bool(t["stable"] or t["joins"]) for t in result.values()),
                    "with new sites",
                    sum(bool(t["warnings"]) for t in result.values()),
                    flush=True,
                )
    save(output, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("edits", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--catalog", type=Path, default=CAT)
    p.add_argument("--patches", type=Path, default=PATCHES)
    p.add_argument("--hand", action="append", choices=HANDS)
    p.add_argument("--face", action="append", choices=tuple(FACES))
    a = p.parse_args()
    run(a.folder, a.edits, a.reference, a.out, a.catalog, a.patches, a.hand, a.face)

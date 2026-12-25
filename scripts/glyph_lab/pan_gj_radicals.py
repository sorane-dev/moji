"""Restore clipped ice and water radicals in five reviewed Gothic transfers.

Use components from two existing KAGE-derived Gothic GJ glyphs. All other
contours, including the right side, retain the exact recovered geometry.
The indices and placements are specific to this pinned master revision.
"""

import argparse
import gzip
import json
import struct
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont

from pan_delta import dictionary
from pan_fix import validate
from pan_guard import defects
from pan_package import guard
from pan_plan import digest, read, store
from pan_shapes import WIDTH
from pan_sources import approvals
from rebuild import VARIANTS, build

# GID, glyph name, left contours in the target, donor, copied contours,
# horizontal stretch and origin adjustment (in 1/256 em).
RETOUCH = {
    1567: ("GJ001567", (0, 1, 3), 1558, (1, 2), 0.90, 7),
    4610: ("GJ004609", (0, 1, 4), 4944, (0, 7, 8), 1.05, 7),
    4631: ("GJ004630", (0, 1, 5), 4944, (0, 7, 8), 1.08, 8),
    4770: ("GJ004769", (0, 4, 6), 4944, (0, 7, 8), 1.00, 6),
    4808: ("GJ004807", (1, 4, 7), 4944, (0, 7, 8), 0.85, 1),
}
DONORS = {1558: "GJ001558", 4944: "GJ004943"}


def parts(row):
    pos = 0
    result = []
    for tags, xy in row["loops"]:
        end = pos + tags.count(1)
        result.append((tags, xy, row["moves"][pos:end]))
        pos = end
    guard(pos == len(row["moves"]), "invalid contour offsets")
    return result


def stitch(rows, gid, rule):
    _, discard, source, selection, scale, dx = rule
    other = parts(rows[source])
    right = [p for j, p in enumerate(parts(rows[gid])) if j not in discard]
    left = []
    for j in selection:
        tags, xy, moves = other[j]
        coords = np.rint(np.array(xy) * [scale, 1] + [64 * dx, 0]).astype(int)
        changes = np.rint(np.array(moves) * [scale, 1]).astype(int)
        left.append((tags, coords.tolist(), changes.tolist()))
    loops = [[t, xy] for t, xy, _ in [*left, *right]]
    motion = [delta for _, _, values in [*left, *right] for delta in values]
    merged = {"gid": gid, "loops": loops, "moves": motion}
    guard(parts(merged)[len(left) :] == right, "changed right component")
    return merged


def proposals(root, masters):
    folder = masters / "Gothic/GJ"
    recipe = read(folder / "recipe.json")
    guard(
        recipe["compiled"]["variable"]
        == "fd739358ce1da7fb59870f90193404e3b004eba5ce2565b0279b92e8c8999841",
        "unreviewed base",
    )
    data = read(folder / "outlines/index.json")
    guard(digest(folder / "outlines/index.json") == recipe["geometry"], "unverified base")
    rows = {}
    for i in [*RETOUCH, *DONORS]:
        name = f"{i // WIDTH * WIDTH:05}.json.gz"
        f = folder / "outlines" / name
        guard(digest(f) == data["blocks"][name], "different master block")
        rows[i] = json.loads(gzip.decompress(f.read_bytes()))[i % WIDTH]
        guard(rows[i]["gid"] == i, "wrong source GID")
    patch = {i: stitch(rows, i, rule) for i, rule in RETOUCH.items()}
    tests = validate(root, [(row, np.asarray(row["moves"])) for row in patch.values()])
    failures = {i: list(defects(t)) for i, t in zip(patch, tests, strict=True) if list(defects(t))}
    print("repaired", len(patch), "failures", failures, flush=True)
    guard(not failures, "unsafe radical edit")
    return patch


def revised_provenance(directory, prior, proposal):
    path = directory / "sources.tsv"
    lines = [s.split("\t") for s in path.read_text(encoding="utf-8").splitlines()]
    table = {int(parts[1]): parts for parts in lines if parts[0] == "GJ"}
    for gid, name in DONORS.items():
        guard(table[gid][4:] == [name, "BunsenGothic-0.9.0-GJ", str(gid)], "incorrect radical donor")
    corrections = {}
    for gid, (name, discard, donor, select, scale, dx) in RETOUCH.items():
        row = table[gid]
        guard(row[4:6] == [name, "acgjm-20260818-style-transfer"], "incorrect target glyph")
        row[5] += " + BunsenGothic-0.9.0-GJ"
        row[6] += f" + {DONORS[donor]} (left)"
        corrections[gid] = {
            "name": name,
            "source": DONORS[donor],
            "donor_gid": donor,
            "discard": discard,
            "select": select,
            "scale_x": scale,
            "offset_x": dx * 64,
        }
    path.write_text("".join("\t".join(row) + "\n" for row in lines), encoding="utf-8")
    proof = read(directory / "approval.json")
    face = proof["faces"]["GJ"]
    face["release_change"] = {
        "previous_geometry": face["geometry"],
        "previous_mapping": proof["mapping"],
        "baseline": prior["compiled"],
        "radicals": corrections,
    }
    face["geometry"] = proposal["geometry"]
    proof["mapping"] = digest(path)
    store(directory / "approval.json", proof)


def metrics(original, path, variant, recipe, patch):
    with TTFont(original, lazy=True) as f:
        for tag in ("hmtx", "vmtx"):
            dest = path / variant / (tag.encode().hex() + ".bin")
            data = bytearray(dest.read_bytes())
            guard(data == f.reader[tag], "unexpected original metrics")
            n = f["hhea"].numberOfHMetrics if tag == "hmtx" else f["vhea"].numberOfVMetrics
            for gid, row in patch.items():
                x, y = zip(*(point for _, loop in row["loops"] for point in loop), strict=True)
                x0, y0, x1, y1 = recipe["bbox"]
                guard(x0 < min(x) <= max(x) < x1 and y0 < min(y) <= max(y) < y1, "changed global limits")
                bearing = min(x) if tag == "hmtx" else f["VORG"][f.getGlyphName(gid)] - max(y)
                offset = gid * 4 + 2 if gid < n else n * 4 + (gid - n) * 2
                struct.pack_into(">h", data, offset, bearing)
            dest.write_bytes(data)
            recipe["tables"][variant][tag] = digest(dest)


def compare_gj(before, after, tag):
    with TTFont(before, lazy=True) as a, TTFont(after, lazy=True) as b:
        order = a.getGlyphOrder()
        guard(order == b.getGlyphOrder(), "different order")
        for key in set(a.reader.keys()) - {tag, "hmtx", "vmtx", "head"}:
            guard(a.reader[key] == b.reader[key], f"changed {key} table")
        for key in ("hmtx", "vmtx"):
            for i, name in enumerate(order):
                guard(
                    a[key][name] == b[key][name] or (i in RETOUCH and a[key][name][0] == b[key][name][0]),
                    "changed advance or adjacent bearing",
                )
        first, old = dictionary(a, tag, len(order))
        second, new = dictionary(b, tag, len(order))
        guard(first == second, "changed shared CFF data")
        changes = [i for i, name in enumerate(order) if old[name].bytecode != new[name].bytecode]
        guard(set(changes) == RETOUCH.keys(), "unexpected changes")
        print("verified", after.name, changes, flush=True)


def revise(root, masters, pub, candidate):
    prior_dir = masters / "Gothic/GJ"
    directory = candidate / "masters/Gothic"
    folder = directory / "GJ"
    recipe = read(prior_dir / "recipe.json")
    patch = proposals(root, masters)
    idx = read(prior_dir / "outlines/index.json")
    for name in {f"{i // WIDTH * WIDTH:05}.json.gz" for i in patch}:
        batch = json.loads(gzip.decompress((prior_dir / "outlines" / name).read_bytes()))
        updated = [patch.get(g["gid"], g) for g in batch]
        target = folder / "outlines" / name
        target.write_bytes(
            gzip.compress(json.dumps(updated, separators=(",", ":")).encode(), compresslevel=3, mtime=0)
        )
        idx["blocks"][name] = digest(target)
    store(folder / "outlines/index.json", idx)
    recipe["geometry"] = digest(folder / "outlines/index.json")
    refs = {}
    for variant in VARIANTS:
        file = pub / "Gothic" / (recipe["stem"] + ("-VF" if variant == "variable" else "") + ".otf")
        guard(digest(file) == recipe["compiled"][variant], "unrecognized baseline")
        metrics(file, folder, variant, recipe, patch)
        refs[variant] = file
    recipe.pop("compiled")
    store(folder / "recipe.json", recipe)
    dest = candidate / "compiled/Gothic"
    recipe["compiled"] = build(folder, dest)
    for variant, file in refs.items():
        compare_gj(file, dest / file.name, VARIANTS[variant])
    store(folder / "recipe.json", recipe)
    revised_provenance(directory, read(prior_dir / "recipe.json"), recipe)
    approvals(candidate / "masters", "Gothic")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("root", "masters", "pub", "candidate"):
        parser.add_argument(key, type=Path)
    revise(**vars(parser.parse_args()))

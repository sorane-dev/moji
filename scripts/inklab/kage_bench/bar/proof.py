"""Test the contextual and fixed pen in the real MJ and GJ volumes.

Every path is read back from the built font. The reference enters the
topology audit after inference. Its geometry is never served to the site.
"""

import argparse
import itertools
import logging
from collections import Counter

import cv2
import freetype as ft
from check_definition_prints import changed, locate, placed
from check_mj_prints import PHASE, assignment, crosswalk
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from hold_family import sequences
from sources import hash_of

from ..frame.passages import input_for, run
from . import BASE, FACES, HOME, pack, read, require
from .survey import ARCHIVES, INPUT, LABELS, MODES, TTF, sites

logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)


def book(face, mode, volume, form):
    folders = BASE / "fonts"
    extra = "-" + face if face != "Regular" else ""
    key = MODES[mode][:-1]
    if mode != "original":
        folder = folders / "bar"
        tag = "book-bar" + ("-fixed" if mode == "median" else "") + extra.lower()
        suffix = extra + "-" + key
    else:
        folder = folders / "next"
        tag = face.lower() if extra else "current"
        suffix = extra
    path = folder / f"BunsenMincho{suffix}-{volume}.{form}"
    manifest = read(folder / f"{tag}-{form}.json")
    require(
        manifest["optical"]
        == {"weight": face, "response": "Balanced", "finish": key or "Original"}
        and manifest["format"] == form
        and not manifest["remove_overlaps"],
        "wrong variant",
    )
    (row,) = [r for r in manifest["volumes"] if r["volume_name"] == volume]
    v = row["verification"]
    for k in (
        "checked_cmap_failed",
        "checked_ivs_failed",
        "outline_draw_errors",
        "non_finite_coords",
    ):
        require(v[k] == 0, "manifest failed")
    require(row["file_bytes"] == path.stat().st_size == v["file_bytes"], "wrong file")
    return path


def records(f):
    # Raw CharStrings are comparable here because subroutines and hints
    # are both disabled. Test the preconditions before trusting the bytes.
    if "glyf" in f:
        glyf = memoryview(f.reader["glyf"])
        off = f["loca"].locations
        for i, j in itertools.pairwise(off):
            yield glyf[i:j]
    else:
        top = f["CFF "].cff.topDictIndex[0]
        idx = top.CharStrings.charStringsIndex
        require(
            not len(idx.globalSubrs) and len(getattr(top.Private, "Subrs", [])) == 0,
            "subroutines would invalidate byte comparison",
        )
        for i in range(len(idx)):
            yield idx[i].bytecode


def glyph(gs, font, gid):
    pen = SVGPathPen(gs)
    gs[font.getGlyphName(gid)].draw(pen)
    return [font["head"].unitsPerEm, font["OS/2"].sTypoAscender, pen.getCommands()]


def get_rooms(cases, face):
    for name, case in cases.items():
        if "control" in case:
            yield name, "control", case["control"], [False, False]
            continue
        for j, data in case["cuts"][face].items():
            yield (
                name,
                j,
                data["room"]["probes"],
                [a["report"]["decision"] == "Changed" for a in data["proposals"]],
            )


def difference(control, current):
    require(control.getGlyphOrder() == current.getGlyphOrder(), "reordered")
    require(
        control["head"].unitsPerEm == current["head"].unitsPerEm
        and control["OS/2"].sTypoAscender == current["OS/2"].sTypoAscender,
        "different units",
    )
    require(sequences(control) == sequences(current), "changed mapping")
    for table in ("hmtx", "vmtx"):
        require((table in control) == (table in current), "inconsistent metrics")
        if table in control:
            a = control[table].metrics
            b = current[table].metrics
            require(all(a[g][0] == b[g][0] for g in a), "changed advances")
    return {
        j
        for j, (a, b) in enumerate(zip(records(control), records(current), strict=True))
        if a != b
    }


def outlines(face, volume, form, paths, indices, cases):
    rooms = list(get_rooms(cases, face))
    batch = []
    key = []
    details = {
        g: {"key": r["key"], "gid": indices[r["key"][0]], "ink": {}, "measure": {}}
        for g, r in cases.items()
    }
    control = paths[0]
    with TTFont(control, lazy=True) as before:
        meta = {
            "nGlyphs": len(before.getGlyphOrder()),
            "nSequences": len(sequences(before)),
            "edits": {},
        }
        for k, (label, path) in enumerate(zip(LABELS, paths, strict=True)):
            with TTFont(path, lazy=True) as f:
                if k:
                    edited = difference(before, f)
                    expected = {
                        details[name]["gid"]
                        for name, j, probes, modes in rooms
                        if modes[k - 1]
                    }
                    require(
                        edited == expected,
                        f"{label} unexpected edits {sorted(edited - expected)[:12]}, missing {sorted(expected - edited)[:12]}",
                    )
                    meta["edits"][label] = len(edited)
                gs = f.getGlyphSet()
                for name, row in details.items():
                    row["ink"][label] = glyph(gs, f, row["gid"])
                for name, j, probes, modes in rooms:
                    tag = "source" if not k else ("changed" if modes[k - 1] else "kept")
                    batch.append(input_for(details[name]["ink"][label], *probes))
                    key.append((name, j, label, tag))
    reports = run(BASE / "white/pass", batch)
    for report, (n, j, label, tag) in zip(reports, key, strict=True):
        by_mode = details[n]["measure"].setdefault(j, {})
        by_mode[label] = {**report, "decision": tag}
        if tag == "kept":
            require(
                by_mode[label]["diameter"] == by_mode["original"]["diameter"],
                "other edit affected passage",
            )
    return details, meta


def audit(reference, details, paths, side, phase):
    c = Counter()
    before = placed(reference, side, phase)
    after = [placed(p, side, phase) for p in paths]
    for name, r in details.items():
        target = before.draw_gid(r["key"][0])
        ink = [z.draw_gid(r["gid"]) for z in after]
        require(
            target is not None and all(b is not None for b in ink), f"blank at {name}"
        )
        cache = {}
        alerts = [locate(target, t, cache) for t in ink]
        row = {"base": alerts[0]}
        c["glyphs"] += 1
        c["base"] += len(alerts[0])
        for j, label in enumerate(LABELS[1:], 1):
            added, resolved = changed(alerts[0], alerts[j])
            row[label] = {
                "alerts": alerts[j],
                "added": added,
                "resolved": resolved,
                "inkDelta": int(ink[j].sum()) - int(ink[0].sum()),
            }
            c[label] += len(alerts[j])
            c[label + "Added"] += int(added)
            c[label + "Resolved"] += len(resolved)
        r.setdefault("audit", {})[str(side)] = row
    return c


def compare(face, form, volume, reference, sites, cases):
    paths = [book(face, mode, volume, form) for mode in LABELS]
    ids = crosswalk(
        assignment(reference), assignment(paths[0]), {x[0] for x in sites.values()}
    )
    details, meta = outlines(face, volume, form, paths, ids, cases)
    meta["files"] = {p.name: hash_of(p) for p in paths}
    meta["reference"] = hash_of(reference)
    meta["topology"] = {
        str(side): audit(reference, details, paths, side, phase)
        for side, phase in PHASE.items()
    }
    totals = sum((Counter(c) for c in meta["topology"].values()), Counter())
    print(face, form, volume, meta["edits"], dict(totals), flush=True)
    return {
        "face": face,
        "form": form,
        "volume": volume,
        "details": details,
        "meta": meta,
    }


def examine(face, form):
    meta = read(HOME / "inventory.json")
    require(meta["inventory"] == hash_of(INPUT), "stale inventory")
    table = sites()
    destination = HOME / "proofs"
    destination.mkdir(exist_ok=True)
    cv2.setNumThreads(1)
    for volume, rows in table.items():
        reference = HOME / TTF[volume]
        d = compare(
            face, form, volume, reference, rows, meta["volumes"][volume]["cases"]
        )
        d.update(
            {
                "pen": meta["model"],
                "archive": hash_of(ARCHIVES[volume]),
                "ft": ".".join(map(str, ft.version())),
            }
        )
        (destination / f"{face}-{form}-{volume}.json").write_text(pack(d) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("face", choices=FACES)
    p.add_argument("form", choices=("ttf", "otf"))
    args = p.parse_args()
    examine(args.face, args.form)

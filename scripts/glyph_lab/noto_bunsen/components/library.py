"""An OFL-only component library and an independent round-trip check."""

from __future__ import annotations

import json
import shutil
from collections import Counter
from dataclasses import dataclass

import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import HASHES, ROOT, check, rings, sha

from .. import geometry, plates
from ..mincho import posts, regional, sources
from ..mincho.quickproof.run import impression
from ..repertoire import aliases, mapping
from ..static import EM, assembled
from . import deconstructor as dc
from . import recognizer, records


def source_kind(path, digest):
    # A font used to recognize a shape is not thereby a source of outlines.
    if digest == HASHES["Serif"]:
        return "noto"
    check(
        digest != plates.IPA and path.name == "BunsenMinchoOFL-Regular.otc",
        "Drawing requires the pinned Noto Serif CJK or a Bunsen OFL Regular package",
    )
    meta = json.loads((path.parent / "QA.json").read_text(encoding="utf8"))
    check(
        meta["sha256"] == digest
        and meta["input_sha256"][sources.CJK] == HASHES["Serif"],
        "OFL package mismatch",
    )
    return "bunsen"


def credits(font, path, kind, out):
    if kind == "noto":
        notice = (
            "Noto Serif CJK 2.003, Regular. Glyphs converted to quadratic outlines.\n"
        )
        notice += (
            font["name"].getDebugName(0) or ""
        ) + "\nNoto is a trademark of Google Inc.\n"
        (out / "NOTICE.txt").write_text(notice, encoding="utf8")
        shutil.copyfile(ROOT / "OFL.txt", out / "OFL.txt")
    else:
        for name in ("OFL.txt", "NOTICE.txt"):
            shutil.copyfile(path.parent / name, out / name)
        shutil.copytree(path.parent / "LICENSES", out / "LICENSES")


def outline(font, gid, kind):
    name = font.getGlyphName(gid)
    if kind == "noto":
        # Keep the CFF contour numbers alongside the quadratics. A later
        # production recipe can replay the original curves, not this proof.
        paths = rings(font.getGlyphSet()[name])
        result = assembled(paths)
        result.recalcBounds(None)
        check(len(paths) == result.numberOfContours, "Changed CFF contour order")
        return result
    check(
        font["head"].unitsPerEm == EM
        and font["name"].getDebugName(1) == "Bunsen Mincho OFL",
        "Unexpected OFL source",
    )
    return font["glyf"][name]


def validated(layout, lib):
    """A connected part, a broken counter or a partial side is not a donor."""
    if not layout.split:
        return "shared"
    left, right = (dc.glyph(p.placed(lib)) for p in layout.pieces)
    try:
        for g in (left, right):
            geometry.verify_geometry(g)
    except ValueError:
        return "geometry"
    return ""


def isolate(layouts, library):
    """Read the extracted sides again by themselves, in a single scratch face."""
    held = {}
    eligible = {}
    for label, layout in layouts.items():
        problem = validated(layout, library)
        if problem:
            held[label] = problem
        else:
            eligible[label] = dc.glyph(layout.pieces[0].placed(library))
    if eligible:
        face = geometry.tiny_face(eligible.values())
        for j, label in enumerate(eligible, 1):
            found = recognizer.read(impression(face, j), isolated=True)
            if not found or found.shape != layouts[label].shape:
                held[label] = "ambiguous"
    return held


def verify(original, rebuilt):
    """Compare serialized TT contours and independent scratch-face impressions."""
    check(original.keys() == rebuilt.keys(), "Lost a layout")
    if not original:
        return
    for label, g in original.items():
        check(
            g.compile(None) == rebuilt[label].compile(None), "Changed outline " + label
        )
    a = geometry.tiny_face(original.values())
    b = geometry.tiny_face([rebuilt[k] for k in original])
    for j, label in enumerate(original, 1):
        check(
            np.array_equal(impression(a, j), impression(b, j)),
            "Changed raster " + label,
        )


def references(path, wanted):
    """Resolve immutable CIDs to real source cmaps, preferring JP."""
    found = {}
    for member, tag in enumerate(regional.REGIONS):
        with TTFont(path, fontNumber=member, lazy=True) as f:
            reverse = f.getReverseGlyphMap()
            for cp, name in sorted(f.getBestCmap().items()):
                gid = reverse[name]
                if gid in wanted:
                    found.setdefault(gid, [chr(cp), tag, name])
    return found


def name_inputs(font):
    ids = font.getReverseGlyphMap()
    return {ids[key]: values for key, values in aliases(mapping(font)).items()}


def deconstruct(args):
    meta = records.report(args.readings, "recognize")
    digest = sha(args.font)
    check(
        meta["font"] == digest and meta["member"] == 0 and meta["weight"] == 400,
        "Readings are not from this Regular 400 face",
    )
    kind = source_kind(args.font, digest)
    items = records.trees(args.readings / "structures.jsonl")
    rows = {r["figure"]: r for r in plates.tsv(args.readings / "read.tsv")}
    check(
        items and items.keys() == rows.keys(),
        "Empty or inconsistent recognition report",
    )
    sources_by_id = {}
    layouts = {}
    candidates = {}
    names = (
        references(args.font, {int(row["gid"]) for row in rows.values()})
        if kind == "noto"
        else {}
    )
    with records.destination(args.dest, "deconstruct") as (out, result):
        with TTFont(args.font, fontNumber=0, lazy=True) as font:
            credits(font, args.font, kind, out)
            inputs = name_inputs(font)
            if kind == "noto":
                result["upright"] = {
                    "source": ["庭", "JP", "cid16981"],
                    "outline": posts.terminal(font),
                }
            for label, shape in items.items():
                g = outline(font, int(rows[label]["gid"]), kind)
                sources_by_id[label] = g
                layouts[label] = dc.split(g, shape, candidates)
        holds = isolate(layouts, candidates)
        for label in holds:
            if layouts[label].split:
                layouts[label] = dc.split(
                    sources_by_id[label], items[label], candidates, allow_left=False
                )
        library = {
            p.key: candidates[p.key]
            for layout in layouts.values()
            for p in layout.pieces
        }
        states = Counter(layout.pieces[0].role for layout in layouts.values())
        records.lines(
            out / "parts.jsonl",
            ({"id": key, "paths": library[key]} for key in sorted(library)),
        )
        records.lines(
            out / "layouts.jsonl",
            (
                {
                    "id": k,
                    "gid": int(rows[k]["gid"]),
                    "sequence": rows[k]["sequence"],
                    "hold": holds.get(k, ""),
                    "cid": names.get(int(rows[k]["gid"])),
                    "inputs": inputs.get(int(rows[k]["gid"]), []),
                    **v.record(),
                }
                for k, v in layouts.items()
            ),
        )
        records.table(
            out / "index.tsv",
            ["figure", "sequence", "gid", "part", "head", "role", "hold", "parts"],
            (
                [
                    k,
                    rows[k]["sequence"],
                    rows[k]["gid"],
                    v.shape.left,
                    v.shape.head,
                    v.pieces[0].role,
                    holds.get(k, ""),
                    " ".join(p.key for p in v.pieces),
                ]
                for k, v in layouts.items()
            ),
        )
        result.update(
            font=digest,
            kind=kind,
            em=EM,
            layouts=len(layouts),
            roles=dict(states),
            holds=dict(Counter(holds.values())),
            vectors=len(library),
            input=sha(args.readings / "summary.json"),
        )
        # Round-trip through both JSON files, not just the in-memory objects.
        restored = Bank.load(out, result)
        verify(sources_by_id, {label: restored.glyph(label) for label in layouts})
        result["roundtrip"] = len(layouts)
    print(
        "Verified",
        len(layouts),
        "layouts,",
        dict(states),
        "distinct parts",
        len(library),
    )


@dataclass
class Bank:
    meta: dict
    entries: dict
    layouts: dict
    vectors: dict

    def glyph(self, label):
        return dc.restore(self.layouts[label], self.vectors)

    @classmethod
    def load(cls, folder, meta=None):
        if meta is None:
            meta = records.report(folder, "deconstruct")
        library = {}
        with (folder / "parts.jsonl").open(encoding="utf8") as stream:
            for record in map(json.loads, stream):
                key, paths = record["id"], record["paths"]
                check(
                    key not in library and key == dc.digest(paths),
                    "Bad component reference",
                )
                library[key] = paths
        entries = {}
        layouts = {}
        with (folder / "layouts.jsonl").open(encoding="utf8") as stream:
            for record in map(json.loads, stream):
                label = record["id"]
                check(label not in entries, "Repeated component layout " + label)
                entries[label] = record
                layouts[label] = dc.Layout.parse(record)
        check(
            len(library) == meta["vectors"] and len(layouts) == meta["layouts"],
            "Incomplete bank",
        )
        return cls(meta, entries, layouts, library)

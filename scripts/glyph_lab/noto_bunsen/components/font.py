"""A non-installation proof face. Verify names, routes and every contour."""

from __future__ import annotations

import hashlib
import shutil

import freetype as ft
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from .. import geometry
from ..mincho.quickproof.run import impression
from ..repertoire import mapping
from ..static import EM, ORIGIN
from . import recognizer

PROOF = "BunsenComponentStudy-Regular.ttf"


def build(out, folder, body, results):
    expected = {
        k: body.layouts[k].shape if r.action == "hold" else r.requested
        for k, r in results.items()
    }
    return write(out, folder, body.entries, results, expected, with_licenses=True)


def write(out, folder, entries, results, expected, *, with_licenses):
    count = write_subset(out, folder, entries, results, with_licenses=with_licenses)
    face = ft.Face(str(out / PROOF))
    for gid, label in enumerate(results, 1):
        observed = recognizer.read(impression(face, gid))
        check(
            observed and observed.shape == expected[label],
            "Unexpected re-reading of " + label,
        )
    return count


def write_subset(out, folder, entries, results, *, with_licenses):
    """Write the proof. The caller re-reads its own structure after this check."""

    # This is a local subset with its own names and IDs. Preserve the real
    # cmap/IVS aliases of every selected slot. Do not create scalar aliases.
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    routes = {}
    identity = hashlib.sha256()
    for label, r in results.items():
        glyphs[label] = r.glyph
        identity.update(label.encode("ascii"))
        identity.update(hashlib.sha256(r.glyph.compile(None)).digest())
        for seq in entries[label]["inputs"]:
            key = tuple(seq)
            check(
                len(key) in (1, 2) and key not in routes, "Duplicate or invalid input"
            )
            routes[key] = label
            identity.update(repr(key).encode("ascii"))
    check(len(glyphs) < 65536 and routes, "Empty or oversized proof")
    fb = FontBuilder(EM, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap(
        {k[0]: v for k, v in routes.items() if len(k) == 1},
        [(*k, v) for k, v in sorted(routes.items()) if len(k) == 2],
    )
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(
        {k: (EM, getattr(g, "xMin", 0)) for k, g in glyphs.items()}
    )
    fb.setupHorizontalHeader(ascent=ORIGIN, descent=ORIGIN - EM)
    fb.setupVerticalMetrics(
        {k: (EM, ORIGIN - getattr(g, "yMax", ORIGIN)) for k, g in glyphs.items()}
    )
    fb.setupVerticalHeader(ascent=EM // 2, descent=-EM // 2)
    fb.setupNameTable(
        {
            "familyName": "Bunsen Component Study",
            "styleName": "Regular",
            "uniqueFontIdentifier": "Bunsen Component Study 0.001 "
            + identity.hexdigest()[:16],
            "fullName": "Bunsen Component Study Regular",
            "psName": "BunsenComponentStudy-Regular",
            "version": "Version 0.001",
            "copyright": "Copyright 2026 moji contributors. "
            "Copyright 2017-2024 Adobe. See NOTICE.txt for further credits.",
            "licenseDescription": "Licensed under the SIL Open Font License, Version 1.1.",
            "licenseInfoURL": "https://openfontlicense.org/",
        }
    )
    fb.setupOS2(
        sTypoAscender=ORIGIN,
        sTypoDescender=ORIGIN - EM,
        usWinAscent=max(ORIGIN, max(getattr(g, "yMax", 0) for g in glyphs.values())),
        usWinDescent=max(
            EM - ORIGIN, max(-getattr(g, "yMin", 0) for g in glyphs.values())
        ),
        usWeightClass=400,
    )
    fb.setupPost()
    fb.font["head"].created = fb.font["head"].modified = 3850070400
    fb.font.recalcTimestamp = False
    fb.save(out / PROOF)
    for name in ("OFL.txt", "NOTICE.txt"):
        if folder != out:
            shutil.copyfile(folder / name, out / name)
    if with_licenses:
        shutil.copytree(folder / "LICENSES", out / "LICENSES")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as stream:
        stream.write(
            "\nBunsen Component Study, a local subset with reassembled parts.\n"
            "The names, proofs and QA files of the original package describe its source.\n"
        )
    with TTFont(out / PROOF, lazy=True) as f:
        check(
            mapping(f) == routes and f.getGlyphOrder() == list(glyphs),
            "Wrong proof routing",
        )
        for label, r in results.items():
            g = f["glyf"][label]
            check(
                g.compile(None) == r.glyph.compile(None)
                and f["hmtx"][label] == (EM, g.xMin)
                and f["vmtx"][label] == (EM, ORIGIN - g.yMax),
                "Wrong proof outline or metrics " + label,
            )
    return len(routes)


def compare(after, body, results):
    return contrast(after, body.entries, results)


def contrast(after, entries, results):
    """Only the exact registry key may identify the corresponding later slot."""
    from ..mincho.inspection.catalog import askey

    face = ft.Face(str(after))
    proof = geometry.tiny_face([r.glyph for r in results.values()])
    diffs = []
    with TTFont(after, fontNumber=0, lazy=True) as f:
        paths = mapping(f)
        gids = f.getReverseGlyphMap()
        check(
            f["head"].unitsPerEm == EM
            and "glyf" in f
            and "fvar" not in f
            and f["OS/2"].usWeightClass == 400,
            "Expected a Regular 400 collection",
        )
        for j, (label, result) in enumerate(results.items(), 1):
            row = entries[label]
            seq = askey(row["sequence"])
            check(
                seq in paths and row["gid"] == gids[paths[seq]],
                "Reassigned figure " + label,
            )
            name = paths[seq]
            glyph = result.glyph
            if (
                f["glyf"][name].compile(None) != glyph.compile(None)
                or f["hmtx"][name] != (EM, glyph.xMin)
                or f["vmtx"][name] != (EM, ORIGIN - glyph.yMax)
                or not np.array_equal(
                    impression(face, row["gid"]), impression(proof, j)
                )
            ):
                diffs.append(label)
    return {"sha256": sha(after), "compared": len(results), "different": diffs}

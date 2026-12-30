"""Exercise the serialized collection. No system font fallback is permitted."""

from __future__ import annotations

import hashlib
from collections import Counter
from statistics import median

import freetype as ft
import numpy as np
import uharfbuzz as hb
from fontTools.ttLib import TTFont

from bunsen_gothic.gothic_quality import render, soft_iou
from bunsen_gothic.proof_metrics import SIZES, variant_pairs, variants
from mincho_quality import PHASES
from noto_parts import check, sha, shape

from .geometry import check_saved
from .repertoire import (
    FACES,
    HINTS,
    aliases,
    equivalent,
    fingerprint,
    mapping,
    sequence,
)


def verify_blanks(f, keys, face):
    required = {0x20, 0xA0}
    if face == "MJ":
        required.update((0x2002, 0x2003, 0x3000, *HINTS))
    glyf = f["glyf"]
    actual = {k for k, name in keys.items() if not glyf[name].numberOfContours}
    check(actual == {(c,) for c in required}, "Missing drawing or unexpected space")
    return list(map(sequence, sorted(actual)))


def layout(f, shaper, keys, pairs):
    order = f.getGlyphOrder()
    vertical = {}
    if "GSUB" in f:
        table = f["GSUB"].table
        for feature in table.FeatureList.FeatureRecord:
            if feature.FeatureTag == "vert":
                for index in feature.Feature.LookupListIndex:
                    for sub in table.LookupList.Lookup[index].SubTable:
                        vertical.update(sub.mapping)
    for d in ("ltr", "ttb"):
        for k, name in keys.items():
            run = shape(shaper, order, k, d)
            dest = vertical.get(name, name) if d == "ttb" else name
            if k == (0xAD,):
                # HarfBuzz uses an invisible, zero-advance space for soft hyphen.
                dest = keys[32,]
                check(run and run[0][1:3] == (0, 0), "Visible soft hyphen")
            if len(run) != 1 or run[0][0] != dest or dest == ".notdef":
                raise ValueError(f"Unexpected {d} shaping of {sequence(k)}")
        for k, p in pairs.items():
            a, b = (shape(shaper, order, q, d) for q in [k, (p,)])
            check(
                a == b and len(a) == 1 and a[0][0] != ".notdef",
                f"Bad composition {sequence(k)}",
            )
    if pairs:
        ch = (0x31F7, 0x309A)
        check(pairs[ch] == 0x100242 and keys[0x100242,] in vertical, "No vertical ㇷ゚")
    return len(vertical)


class Reference:
    """Translate output GIDs to the original OFL collection only at raster load."""

    def __init__(self, data, by_gid):
        self.face = ft.Face.from_bytes(data, index=0)
        self.by_gid = by_gid

    def load_glyph(self, gid, flags):
        self.face.load_glyph(self.by_gid[gid], flags)

    def __getattr__(self, key):
        return getattr(self.face, key)


def distinctions(f, before, after, edits):
    pairs = variant_pairs(f)
    check(len(pairs) == 8267, "Unexpected variation families")
    affected = [(i, j) for i, j in pairs if i in edits or j in edits]
    scores, worse = variants(pairs, before, after, edits, PHASES)
    check(not worse, f"New ties {worse[:10]}")
    keys = aliases(mapping(f))
    inherited = []
    for i, j in pairs:
        if np.array_equal(render(after, i, 256, pad=64), render(after, j, 256, pad=64)):
            check(i not in edits and j not in edits, "Indistinct new outlines")
            inherited.append(
                [[sequence(k) for k in keys[f.getGlyphName(g)]] for g in (i, j)]
            )
    return {
        "pairs": len(pairs),
        "affected": len(affected),
        "sizes": SIZES,
        "phases_64ths": PHASES,
        "conditions": sum(
            v["tested"] for (group, px, cut), v in scores.items() if group == "edited"
        ),
        "new_ties": len(worse),
        "inherited_grayscale_ties_256px": inherited,
    }


def drawings(f, after, edits, source, noto):
    pixels = {}
    ratios = []
    for name in set(mapping(f).values()):
        gid = f.getGlyphID(name)
        a = render(after, gid, 144, pad=8, baseline=127)
        if gid in edits:
            check(a.any(), f"Blank drawing {gid}")
            kind, cid = edits[gid]
            if kind in ("body", "variant", "linked"):
                b = render(source, noto.getGlyphID(cid), 144, pad=8, baseline=127)
                ratios.append(soft_iou(a, b))
        if a.any():
            other = pixels.setdefault(hashlib.sha256(a).digest(), gid)
            if other != gid and (gid in edits or other in edits):
                raise ValueError(f"Indistinguishable at 144 px: {gid}/{other}")
    check(min(ratios) > 0.985, "Source fidelity")
    return {
        "size": 144,
        "duplicates_involving_edits": 0,
        "matched_bodies": len(ratios),
        "min_iou": round(min(ratios), 6),
        "median_iou": round(median(ratios), 6),
    }


def validate(path, base, targets, noto, source, edits, prior, corrected):
    data = path.read_bytes()
    report = {
        "output": path.name,
        "sha256": sha(path),
        "bytes": len(data),
        "faces": {},
        "directions": ["ltr", "ttb"],
        "mj_drawings": dict(Counter(k for k, _ in edits.values())),
    }
    for i, face in enumerate(FACES):
        with TTFont(path, fontNumber=i, lazy=True, checkChecksums=2) as f:
            for tag in f.reader.tables:
                f.reader[tag]
            check(
                "fvar" not in f and "gvar" not in f and f["OS/2"].usWeightClass == 400,
                "Expected static 400",
            )
            keys = mapping(f)
            equivalent(targets[i], keys)
            shaper = hb.Font(hb.Face(data, i))
            pairs = {} if i else base.pairs
            vertical = layout(f, shaper, keys, pairs)
            glyphs = f["maxp"].numGlyphs
            check(
                glyphs == len(f.getGlyphOrder()) == shaper.face.glyph_count,
                "Mismatched maxp",
            )
            report["faces"][face] = {
                "scalars": len(f.getBestCmap()),
                "intentionally_blank": verify_blanks(f, keys, face),
                "inputs": len(keys),
                "encoded_glyphs": len(set(keys.values())),
                "glyphs": glyphs,
                "combining": len(pairs),
                "vertical_substitutions": vertical,
                "alias_sha256": fingerprint(keys),
                "simple_outlines_verified": check_saved(f),
            }
            if i == 0:
                after = ft.Face(str(path), index=0)
                check(
                    after.num_faces == 2 and after.num_glyphs == glyphs,
                    "Invalid collection",
                )
                report["raster"] = drawings(
                    f, after, edits, ft.Face(str(source), index=0), noto
                )
                report["variations"] = distinctions(
                    f, Reference(base.data, prior), after, edits.keys() | corrected
                )
    return report

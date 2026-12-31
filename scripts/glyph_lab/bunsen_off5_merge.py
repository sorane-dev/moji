#!/usr/bin/env python3
"""Merge a 3-face Bunsen KAGE variable OTC (MJ + GJ + EX) into one OFF5 TTF.

Creates an experimental single-face ISO/IEC 14496-22:2026 (Open Font Format
5th Edition / Beyond 64K) variable TrueType font using 24-bit glyph indices
via ``fontTools.ttLib.beyond64k.upper_tables``.

Priority when resolving overlapping mappings is MJ > GJ > EX.
All three faces of Bunsen KAGE Mincho and Bunsen KAGE Gothic are licensed
under SIL Open Font License 1.1. Bunsen Mincho (Duo) mixes IPA Font License
v1.0 (MJ) and SIL OFL 1.1 (GJ) and is rejected by default unless
``--allow-mixed-license-local-only`` is explicitly specified.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

FORBIDDEN_NAME_TOKENS = (
    "ipa",
    "ipamj",
    "gjmincho",
    "gj明朝",
    "追加文字行政事務標準明朝",
    "acgjm",
)

OFL_LICENSE = (
    "Licensed under the SIL Open Font License, Version 1.1 (OFL-1.1). "
    "Experimental ISO/IEC 14496-22:2026 (OFF 5th Edition / Beyond 64K) "
    "single-face merge of Bunsen KAGE MJ, GJ, and EX faces. "
    "Retain accompanying copyright, Reserved Font Name, and OFL.txt notices."
)

LOCAL_MIXED_LICENSE = (
    "LOCAL-USE-ONLY MERGED FONT (DO NOT REDISTRIBUTE). "
    "Built locally by merging MJ (IPA Font License v1.0) and GJ (SIL OFL 1.1) "
    "into an experimental ISO/IEC 14496-22:2026 single-face font."
)


def validate_family_names(family_en: str, family_ja: str) -> None:
    """Reject empty names or names containing reserved upstream tokens."""
    for label, value in (("family_en", family_en), ("family_ja", family_ja)):
        stripped = value.strip()
        if not stripped:
            raise ValueError(f"{label} must not be empty")
        lowered = stripped.casefold()
        for token in FORBIDDEN_NAME_TOKENS:
            if token.casefold() in lowered:
                raise ValueError(
                    f"{label} {value!r} contains reserved/forbidden token {token!r}"
                )


def _is_duo_edition(mj_font) -> bool:
    name_table = mj_font["name"]
    lic = name_table.getDebugName(13) or ""
    if "IPA Font License" in lic:
        return True
    en1 = name_table.getDebugName(1) or ""
    return "Bunsen Mincho" in en1 and "KAGE" not in en1


def _set_name_record(name_table, name_id: int, text: str, lang_id: int) -> None:
    rec = name_table.getName(name_id, 3, 1, lang_id)
    if rec is not None:
        rec.string = text
    else:
        name_table.setName(text, name_id, 3, 1, lang_id)


def _update_identity(
    font,
    *,
    family_en: str,
    family_ja: str,
    version_str: str,
    license_text: str,
) -> None:
    name_table = font["name"]
    prefix = re.sub(r"[^A-Za-z0-9]", "", family_en) or "BunsenKAGEOFF5"

    _set_name_record(name_table, 1, family_en, 0x409)
    _set_name_record(name_table, 1, family_ja, 0x411)
    _set_name_record(name_table, 3, f"OFF5:{prefix}:{version_str}", 0x409)
    _set_name_record(name_table, 4, f"{family_en} Regular", 0x409)
    _set_name_record(name_table, 4, f"{family_ja} Regular", 0x411)
    _set_name_record(name_table, 6, f"{prefix}-Regular", 0x409)
    _set_name_record(name_table, 13, license_text, 0x409)
    _set_name_record(name_table, 25, prefix, 0x409)

    for lang_id, text in ((0x409, family_en), (0x411, family_ja)):
        rec16 = name_table.getName(16, 3, 1, lang_id)
        if rec16 is not None:
            rec16.string = text

    if "fvar" in font:
        for inst in font["fvar"].instances:
            style = name_table.getDebugName(inst.subfamilyNameID) or "Regular"
            style_ps = re.sub(r"[^A-Za-z0-9]", "", style) or "Regular"
            if 256 <= inst.postscriptNameID <= 32767:
                _set_name_record(
                    name_table, inst.postscriptNameID, f"{prefix}-{style_ps}", 0x409
                )


def _num_faces_in_otc(path: Path) -> int:
    import struct

    with path.open("rb") as f:
        header = f.read(12)
    magic, _version, num_fonts = struct.unpack(">4sII", header)
    if magic != b"ttcf":
        raise ValueError(f"{path} is not an OpenType Collection (ttcf)")
    return num_fonts


def _glyph_outline_signature(glyph_table, glyph_name: str) -> bytes | None:
    """Return a canonical digest of a simple glyph's geometry, or None."""
    gl = glyph_table[glyph_name]
    if gl.isComposite() or gl.numberOfContours <= 0:
        return None
    raw = gl.compile(glyph_table)
    return hashlib.blake2b(raw, digest_size=16).digest()


def _gvar_signature(gvar_table, glyph_name: str) -> bytes:
    """Return a canonical digest of a glyph's gvar tuple variations."""
    vars_list = gvar_table.variations.get(glyph_name)
    if not vars_list:
        return b""
    h = hashlib.blake2b(digest_size=16)
    for tv in vars_list:
        axes_key = tuple(sorted((k, v) for k, v in tv.axes.items()))
        h.update(repr((axes_key, tv.coordinates)).encode("utf-8"))
    return h.digest()


def _make_ref_composite(target_name: str, glyf_table):
    """Build a 1-component composite glyph referencing target_name at (0, 0)."""
    from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

    comp = GlyphComponent()
    comp.glyphName = target_name
    comp.x = 0
    comp.y = 0
    comp.flags = 0x0002  # ARGS_ARE_XY_VALUES

    gl = Glyph()
    gl.numberOfContours = -1
    gl.components = [comp]
    src = glyf_table[target_name]
    if hasattr(src, "xMin"):
        gl.xMin = src.xMin
        gl.yMin = src.yMin
        gl.xMax = src.xMax
        gl.yMax = src.yMax
    return gl


def _rename_glyphs_in_object(obj, rename_map: dict[str, str]) -> None:
    """Recursively rename glyph references in an otTables GSUB/GPOS lookup."""
    from fontTools.ttLib.tables import otTables
    from fontTools.ttLib.tables.otTraverse import dfs_base_table

    def _visit(path) -> None:
        val = path[-1].value
        if isinstance(val, otTables.Coverage):
            val.glyphs = [rename_map.get(g, g) for g in val.glyphs]
        elif isinstance(val, otTables.ClassDef):
            val.classDefs = {
                rename_map.get(g, g): c for g, c in val.classDefs.items()
            }
        elif isinstance(val, otTables.SingleSubst):
            if hasattr(val, "mapping") and val.mapping:
                val.mapping = {
                    rename_map.get(k, k): rename_map.get(v, v)
                    for k, v in val.mapping.items()
                }
        elif isinstance(val, otTables.PairPos) and val.Format == 1:
            if hasattr(val, "PairSet"):
                for ps in val.PairSet:
                    for pvr in ps.PairValueRecord:
                        pvr.SecondGlyph = rename_map.get(
                            pvr.SecondGlyph, pvr.SecondGlyph
                        )

    for node in dfs_base_table(obj):
        _visit(node)


def _merge_gsub_from_face(
    base_font, src_font, rename_map: dict[str, str]
) -> dict[str, int]:
    """Merge non-conflicting SingleSubst GSUB mappings (e.g., vert) into base."""
    merged_counts: dict[str, int] = {}
    if "GSUB" not in src_font or "GSUB" not in base_font:
        return merged_counts
    src_gsub = src_font["GSUB"].table
    base_gsub = base_font["GSUB"].table
    if not src_gsub.FeatureList or not base_gsub.FeatureList:
        return merged_counts

    # Index base SingleSubst lookup by feature tag (first lookup if single)
    base_feat_lookups: dict[str, list[int]] = {}
    for fr in base_gsub.FeatureList.FeatureRecord:
        base_feat_lookups.setdefault(fr.FeatureTag, []).extend(
            fr.Feature.LookupListIndex
        )

    for fr in src_gsub.FeatureList.FeatureRecord:
        tag = fr.FeatureTag
        if tag not in base_feat_lookups:
            continue
        target_lk_idx = base_feat_lookups[tag][0]
        target_lk = base_gsub.LookupList.Lookup[target_lk_idx]
        if target_lk.LookupType != 1 or not target_lk.SubTable:
            continue
        target_map = target_lk.SubTable[0].mapping
        added = 0
        for src_lk_idx in fr.Feature.LookupListIndex:
            src_lk = src_gsub.LookupList.Lookup[src_lk_idx]
            if src_lk.LookupType != 1:
                continue
            for st in src_lk.SubTable:
                for k, v in st.mapping.items():
                    if k not in rename_map or v not in rename_map:
                        continue
                    nk, nv = rename_map[k], rename_map[v]
                    if nk not in target_map:
                        target_map[nk] = nv
                        added += 1
        if added:
            merged_counts[tag] = merged_counts.get(tag, 0) + added
    return merged_counts


def _merge_gpos_from_face(
    base_font, src_font, rename_map: dict[str, str]
) -> dict[str, int]:
    """Append renamed GPOS lookups from src_font onto matching features in base."""
    merged_counts: dict[str, int] = {}
    if "GPOS" not in src_font or "GPOS" not in base_font:
        return merged_counts
    src_gpos = src_font["GPOS"].table
    base_gpos = base_font["GPOS"].table
    if not src_gpos.FeatureList or not base_gpos.FeatureList:
        return merged_counts

    base_feats_by_tag: dict[str, list] = {}
    for fr in base_gpos.FeatureList.FeatureRecord:
        base_feats_by_tag.setdefault(fr.FeatureTag, []).append(fr.Feature)

    for fr in src_gpos.FeatureList.FeatureRecord:
        tag = fr.FeatureTag
        if tag not in base_feats_by_tag:
            continue
        for src_lk_idx in fr.Feature.LookupListIndex:
            src_lk = copy.deepcopy(src_gpos.LookupList.Lookup[src_lk_idx])
            _rename_glyphs_in_object(src_lk, rename_map)
            new_idx = len(base_gpos.LookupList.Lookup)
            base_gpos.LookupList.Lookup.append(src_lk)
            for feat in base_feats_by_tag[tag]:
                feat.LookupListIndex.append(new_idx)
            merged_counts[tag] = merged_counts.get(tag, 0) + 1
    return merged_counts


def _collect_reachable_glyphs(
    src_font,
    root_glyphs: set[str],
) -> set[str]:
    """Expand root_glyphs transitively across composite components."""
    glyf = src_font["glyf"]
    order_set = set(src_font.getGlyphOrder())
    seen: set[str] = set()
    stack = [g for g in root_glyphs if g in order_set]
    while stack:
        g = stack.pop()
        if g in seen:
            continue
        seen.add(g)
        gl = glyf[g]
        if gl.isComposite():
            for comp in gl.components:
                if comp.glyphName not in seen and comp.glyphName in order_set:
                    stack.append(comp.glyphName)
    return seen


def _table_sizes(font_path: Path) -> dict[str, int]:
    """Return raw byte sizes of each SFNT table inside the saved font."""
    import struct

    sizes: dict[str, int] = {}
    with font_path.open("rb") as f:
        _sfnt, num_tables, _sr, _es, _rs = struct.unpack(">4sHHHH", f.read(12))
        for _ in range(num_tables):
            tag, _csum, _off, length = struct.unpack(">4sIII", f.read(16))
            sizes[tag.decode("latin1")] = length
    return dict(sorted(sizes.items(), key=lambda kv: kv[1], reverse=True))


def build_off5_font(
    otc_path: Path,
    output_path: Path,
    *,
    family_en: str | None = None,
    family_ja: str | None = None,
    dedup_cross_face: bool = False,
    allow_mixed_license_local_only: bool = False,
    allow_under_64k: bool = False,
    gid_map_out: Path | None = None,
    force: bool = False,
) -> dict:
    """Merge MJ + GJ (+ EX) faces from an OTC into a single OFF5 variable TTF."""
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.beyond64k import upper_tables

    if output_path.exists() and not force:
        raise FileExistsError(
            f"Refusing to overwrite existing {output_path} (pass --force to overwrite)"
        )

    num_faces = _num_faces_in_otc(otc_path)
    if num_faces not in (2, 3):
        raise ValueError(f"Expected 2 or 3 faces in {otc_path}, got {num_faces}")
    face_labels = ["MJ", "GJ", "EX"][:num_faces]

    fonts = [TTFont(otc_path, fontNumber=i, recalcTimestamp=False) for i in range(num_faces)]
    try:
        mj = fonts[0]
        is_duo = _is_duo_edition(mj)
        if is_duo and not allow_mixed_license_local_only:
            raise ValueError(
                f"{otc_path} is a mixed-license Duo edition (IPA v1.0 + SIL OFL 1.1). "
                "Pass --allow-mixed-license-local-only for strictly local experiments."
            )

        orig_en = (mj["name"].getDebugName(1) or "Bunsen").strip()
        orig_ja_rec = mj["name"].getName(1, 3, 1, 0x411)
        orig_ja = orig_ja_rec.toUnicode().strip() if orig_ja_rec else orig_en
        version_str = (mj["name"].getDebugName(5) or "Version 0.14.0").strip()

        eff_en = family_en if family_en is not None else f"{orig_en} OFF5"
        eff_ja = family_ja if family_ja is not None else f"{orig_ja} OFF5"
        validate_family_names(eff_en, eff_ja)

        # Compatibility checks across all faces
        base_upem = mj["head"].unitsPerEm
        base_axes = [
            (a.axisTag, a.minValue, a.defaultValue, a.maxValue)
            for a in mj["fvar"].axes
        ]
        base_avar = mj["avar"].segments
        for label, ft in zip(face_labels[1:], fonts[1:], strict=True):
            if ft["head"].unitsPerEm != base_upem:
                raise ValueError(
                    f"UPEM mismatch: MJ={base_upem} vs {label}={ft['head'].unitsPerEm}"
                )
            axes = [
                (a.axisTag, a.minValue, a.defaultValue, a.maxValue)
                for a in ft["fvar"].axes
            ]
            if axes != base_axes:
                raise ValueError(f"fvar axis mismatch: MJ={base_axes} vs {label}={axes}")
            if ft["avar"].segments != base_avar:
                raise ValueError(f"avar segment mismatch between MJ and {label}")

        mj_format12 = [t for t in mj["cmap"].tables if t.format == 12]
        if not mj_format12:
            raise ValueError("MJ face has no cmap Format 12 subtable")
        mj_format14 = [t for t in mj["cmap"].tables if t.format == 14]
        if not mj_format14:
            raise ValueError("MJ face has no cmap Format 14 subtable")

        mj_glyf = mj["glyf"]
        mj_gvar = mj["gvar"]
        mj_hmtx = mj["hmtx"]
        mj_vmtx = mj["vmtx"] if "vmtx" in mj else None
        glyph_order = list(mj.getGlyphOrder())
        used_names = set(glyph_order)

        # Track existing codepoints and UVS pairs (priority MJ > GJ > EX)
        seen_cps = set(mj.getBestCmap().keys())
        seen_uvs: set[tuple[int, int]] = set()
        for t in mj_format14:
            for vs, pairs in t.uvsDict.items():
                for base_cp, _gn in pairs:
                    seen_uvs.add((base_cp, vs))

        # Index MJ simple glyphs for cross-face deduplication stats
        # key: (outline_sig, gvar_sig) -> (glyph_name, raw_bytes_estimate)
        outline_index: dict[tuple[bytes, bytes], str] = {}
        full_index: dict[tuple[bytes, bytes, tuple, tuple | None], str] = {}
        for gn in glyph_order:
            osig = _glyph_outline_signature(mj_glyf, gn)
            if osig is None:
                continue
            gsig = _gvar_signature(mj_gvar, gn)
            key = (osig, gsig)
            if key not in outline_index:
                outline_index[key] = gn
            hm = mj_hmtx[gn]
            vm = mj_vmtx[gn] if mj_vmtx is not None else None
            fkey = (osig, gsig, hm, vm)
            if fkey not in full_index:
                full_index[fkey] = gn

        # Representatives captured during merge for post-save verification
        mj_best_cps = sorted(mj.getBestCmap().keys())
        sample_cps: dict[str, list[int]] = {
            "MJ": [c for c in (0x6C38, 0x53E3, 0x845B, 0x9F4B) if c in seen_cps]
            or mj_best_cps[:4]
        }
        sample_uvs: dict[str, list[tuple[int, int]]] = {
            "MJ": [
                p
                for p in ((0x845B, 0xE0102), (0x535A, 0xE0103))
                if p in seen_uvs
            ]
        }
        if not sample_uvs["MJ"] and seen_uvs:
            sample_uvs["MJ"] = sorted(seen_uvs)[:2]

        # Track (face, orig_gid) -> new_gid and dedup references
        mj_order_orig = list(mj.getGlyphOrder())
        face_gid_map: dict[str, dict[str, int]] = {
            "MJ": {str(i): i for i in range(len(mj_order_orig))}
        }
        dedup_refs: list[dict[str, int | str]] = []
        new_gid_of_name: dict[str, int] = {
            gn: i for i, gn in enumerate(mj_order_orig)
        }

        face_stats: dict[str, dict] = {
            "MJ": {"imported": len(glyph_order), "dedup_outline": 0, "dedup_full": 0}
        }
        gsub_merged: dict[str, dict[str, int]] = {}
        gpos_merged: dict[str, dict[str, int]] = {}

        for label, src in zip(face_labels[1:], fonts[1:], strict=True):
            prefix = label.lower() + "_"
            src_cmap = src.getBestCmap() or {}
            src_glyf = src["glyf"]
            src_gvar = src["gvar"]
            src_hmtx = src["hmtx"]
            src_vmtx = src["vmtx"] if "vmtx" in src else None
            src_order = src.getGlyphOrder()
            src_gid_of = {g: i for i, g in enumerate(src_order)}
            face_gid_map[label] = {}

            # 1. Determine new codepoints & UVS pairs not already covered
            new_cps: list[tuple[int, str]] = []
            for cp, gn in sorted(src_cmap.items()):
                if cp not in seen_cps and gn != ".notdef":
                    new_cps.append((cp, gn))
            new_uvs: list[tuple[int, int, str | None]] = []
            for t in src["cmap"].tables:
                if t.format == 14:
                    for vs, pairs in t.uvsDict.items():
                        for base_cp, gn in pairs:
                            if (base_cp, vs) not in seen_uvs:
                                new_uvs.append((base_cp, vs, gn))

            # 2. Root glyphs needed from src: new cmap + new UVS + GSUB/GPOS targets
            roots: set[str] = {gn for _cp, gn in new_cps}
            for _bcp, _vs, gn in new_uvs:
                if gn is not None:
                    roots.add(gn)
            if "GSUB" in src and src["GSUB"].table.LookupList:
                for lk in src["GSUB"].table.LookupList.Lookup:
                    if lk.LookupType == 1:
                        for st in lk.SubTable:
                            for k, v in st.mapping.items():
                                if k in roots:
                                    roots.add(v)

            needed = _collect_reachable_glyphs(src, roots)
            needed.discard(".notdef")

            # Preserve source glyph order for determinism
            ordered_needed = [g for g in src_order if g in needed]

            rename_map: dict[str, str] = {}
            for old_name in ordered_needed:
                new_name = f"{prefix}{old_name}"
                if new_name in used_names:
                    suffix = 1
                    while f"{new_name}_{suffix}" in used_names:
                        suffix += 1
                    new_name = f"{new_name}_{suffix}"
                used_names.add(new_name)
                rename_map[old_name] = new_name

            dedup_outline_count = 0
            dedup_full_count = 0
            dedup_saved_bytes = 0
            dedup_applied_count = 0

            for old_name in ordered_needed:
                new_name = rename_map[old_name]
                gl = copy.deepcopy(src_glyf[old_name])
                if gl.isComposite():
                    for comp in gl.components:
                        comp.glyphName = rename_map[comp.glyphName]

                osig = _glyph_outline_signature(src_glyf, old_name)
                gsig = _gvar_signature(src_gvar, old_name)
                hm = src_hmtx[old_name]
                vm = src_vmtx[old_name] if src_vmtx is not None else None

                shared_target: str | None = None
                if osig is not None:
                    okey = (osig, gsig)
                    fkey = (osig, gsig, hm, vm)
                    if okey in outline_index:
                        dedup_outline_count += 1
                        shared_target = outline_index[okey]
                    if fkey in full_index:
                        dedup_full_count += 1
                    if okey not in outline_index:
                        outline_index[okey] = new_name
                    if fkey not in full_index:
                        full_index[fkey] = new_name

                new_gid = len(glyph_order)
                orig_gid = src_gid_of[old_name]
                face_gid_map[label][str(orig_gid)] = new_gid
                new_gid_of_name[new_name] = new_gid

                if dedup_cross_face and shared_target is not None:
                    orig_gl_bytes = len(gl.compile(src_glyf))
                    gl = _make_ref_composite(shared_target, mj_glyf)
                    # Estimate composite size without invoking 16-bit glyf.compile()
                    # (shared_target may already have GID > 65535 prior to upper_tables).
                    new_gl_bytes = 17
                    dedup_saved_bytes += max(0, orig_gl_bytes - new_gl_bytes)
                    dedup_applied_count += 1
                    mj_gvar.variations[new_name] = []
                    dedup_refs.append(
                        {
                            "face": label,
                            "orig_gid": orig_gid,
                            "new_gid": new_gid,
                            "target_gid": new_gid_of_name[shared_target],
                        }
                    )
                else:
                    if old_name in src_gvar.variations:
                        mj_gvar.variations[new_name] = copy.deepcopy(
                            src_gvar.variations[old_name]
                        )
                    else:
                        mj_gvar.variations[new_name] = []

                mj_glyf[new_name] = gl
                mj_hmtx[new_name] = hm
                if mj_vmtx is not None and vm is not None:
                    mj_vmtx[new_name] = vm
                glyph_order.append(new_name)

            # 3. Append cmap Format 12 mappings
            for cp, old_name in new_cps:
                new_name = rename_map[old_name]
                for sub in mj_format12:
                    sub.cmap[cp] = new_name
                seen_cps.add(cp)

            # 4. Append cmap Format 14 UVS mappings
            for base_cp, vs, old_name in new_uvs:
                new_name = rename_map[old_name] if old_name is not None else None
                for sub in mj_format14:
                    sub.uvsDict.setdefault(vs, []).append((base_cp, new_name))
                seen_uvs.add((base_cp, vs))

            # 5. Merge GSUB / GPOS
            gsub_res = _merge_gsub_from_face(mj, src, rename_map)
            gpos_res = _merge_gpos_from_face(mj, src, rename_map)
            if gsub_res:
                gsub_merged[label] = gsub_res
            if gpos_res:
                gpos_merged[label] = gpos_res

            # Capture representative samples for self-check
            sample_cps[label] = [cp for cp, _gn in new_cps[:4]]
            if label == "GJ" and 0x10022A in seen_cps:
                sample_cps[label].append(0x10022A)
            if new_uvs:
                sample_uvs[label] = [
                    (b, v) for b, v, g in new_uvs if g is not None
                ][:3]

            face_stats[label] = {
                "imported": len(ordered_needed),
                "new_cmap": len(new_cps),
                "new_uvs": len(new_uvs),
                "dedup_outline_matches": dedup_outline_count,
                "dedup_full_matches": dedup_full_count,
                "dedup_applied": dedup_applied_count,
                "dedup_glyf_bytes_saved_est": dedup_saved_bytes,
            }

        # Sort UVS lists per selector for deterministic Format 15 compilation
        for sub in mj_format14:
            for vs in list(sub.uvsDict.keys()):
                sub.uvsDict[vs] = sorted(sub.uvsDict[vs], key=lambda item: item[0])

        mj.setGlyphOrder(glyph_order)
        mj["maxp"].numGlyphs = len(glyph_order)
        mj["hhea"].numberOfHMetrics = len(glyph_order)
        if mj_vmtx is not None and "vhea" in mj:
            mj["vhea"].numberOfVMetrics = len(glyph_order)
        if "post" in mj:
            mj["post"].formatType = 3.0

        license_text = LOCAL_MIXED_LICENSE if is_duo else OFL_LICENSE
        _update_identity(
            mj,
            family_en=eff_en,
            family_ja=eff_ja,
            version_str=version_str,
            license_text=license_text,
        )

        # Convert all supported tables to OFF 5th Edition / Beyond 64K forms
        upper_tables(mj)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output_path.parent) as tmpdir:
            tmp_out = Path(tmpdir) / output_path.name
            mj.save(tmp_out)
            os.replace(tmp_out, output_path)
    finally:
        for ft in fonts:
            ft.close()

    # Read-back verification
    with TTFont(output_path) as check:
        req_tables = ("MAXP", "GLYF", "LOCA", "GVAR", "HHEA", "HMTX")
        for tag in req_tables:
            if tag not in check:
                raise AssertionError(f"Missing OFF5 uppercase table: {tag}")
        for old_tag in ("maxp", "glyf", "loca", "gvar", "hhea", "hmtx"):
            if old_tag in check:
                raise AssertionError(f"Unexpected lowercase table remains: {old_tag}")

        num_glyphs = check["MAXP"].numGlyphs
        if not allow_under_64k and num_glyphs <= 65535:
            raise AssertionError(
                f"Expected >65535 glyphs in OFF5 font, got {num_glyphs}"
            )
        check_order = check.getGlyphOrder()
        gid_of = {g: i for i, g in enumerate(check_order)}

        cmap_fmts = sorted({t.format for t in check["cmap"].tables})
        if 12 not in cmap_fmts or (not allow_under_64k and 15 not in cmap_fmts):
            raise AssertionError(f"Expected cmap formats 12 and 15, got {cmap_fmts}")

        best_cmap = check.getBestCmap() or {}
        uvs_table = next(
            (t for t in check["cmap"].tables if t.format in (15, 14)), None
        )
        uvs_lookup: dict[tuple[int, int], str | None] = {}
        if uvs_table is not None:
            for vs, pairs in uvs_table.uvsDict.items():
                for base_cp, gn in pairs:
                    uvs_lookup[(base_cp, vs)] = gn

        for label, cps in sample_cps.items():
            for cp in cps:
                if cp not in best_cmap:
                    raise AssertionError(f"Missing {label} sample U+{cp:04X}")
                gn = best_cmap[cp]
                if not allow_under_64k and label == "EX" and gid_of[gn] <= 65535:
                    raise AssertionError(
                        f"Expected {label} U+{cp:04X} to have GID > 65535, got {gid_of[gn]}"
                    )
        if (
            not allow_under_64k
            and 0x10022A in best_cmap
            and gid_of[best_cmap[0x10022A]] <= 65535
        ):
            raise AssertionError(
                f"Expected GJ U+10022A to have GID > 65535, got {gid_of[best_cmap[0x10022A]]}"
            )
        for label, pairs in sample_uvs.items():
            for bcp, vs in pairs:
                if (bcp, vs) not in uvs_lookup:
                    raise AssertionError(
                        f"Missing {label} sample UVS U+{bcp:04X} U+{vs:04X}"
                    )

        gsub_tbl = check["GSUB"].table if "GSUB" in check else None
        gsub_fl = (
            (getattr(gsub_tbl, "FeatureList2", None) or gsub_tbl.FeatureList)
            if gsub_tbl is not None
            else None
        )
        gsub_feats = (
            sorted({r.FeatureTag for r in gsub_fl.FeatureRecord})
            if gsub_fl is not None
            else []
        )
        for feat in ("jp90", "vert"):
            if feat not in gsub_feats:
                raise AssertionError(f"Missing GSUB feature: {feat}")

        gpos_tbl = check["GPOS"].table if "GPOS" in check else None
        gpos_fl = (
            (getattr(gpos_tbl, "FeatureList2", None) or gpos_tbl.FeatureList)
            if gpos_tbl is not None
            else None
        )
        gpos_feats = (
            sorted({r.FeatureTag for r in gpos_fl.FeatureRecord})
            if gpos_fl is not None
            else []
        )
        total_uvs = len(uvs_lookup)
        total_cmap = len(best_cmap)

    if gid_map_out is not None:
        gid_map_out.parent.mkdir(parents=True, exist_ok=True)
        gid_map_out.write_text(
            json.dumps(
                {
                    "input_otc": str(otc_path),
                    "output": str(output_path),
                    "num_glyphs": num_glyphs,
                    "dedup_cross_face": dedup_cross_face,
                    "face_gid_map": face_gid_map,
                    "dedup_refs": dedup_refs,
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

    table_sizes = _table_sizes(output_path)
    return {
        "input_otc": str(otc_path),
        "input_bytes": otc_path.stat().st_size,
        "output": str(output_path),
        "output_bytes": output_path.stat().st_size,
        "delta_bytes": output_path.stat().st_size - otc_path.stat().st_size,
        "dedup_cross_face": dedup_cross_face,
        "family_en": eff_en,
        "family_ja": eff_ja,
        "num_glyphs": num_glyphs,
        "cmap_format12_count": total_cmap,
        "cmap_format15_uvs_count": total_uvs,
        "cmap_formats": cmap_fmts,
        "gsub_features": gsub_feats,
        "gpos_features": gpos_feats,
        "gsub_merged": gsub_merged,
        "gpos_merged": gpos_merged,
        "faces": face_stats,
        "sample_cps": {k: [f"U+{c:04X}" for c in v] for k, v in sample_cps.items()},
        "sample_uvs": {
            k: [f"U+{b:04X} U+{v:04X}" for b, v in vals]
            for k, vals in sample_uvs.items()
        },
        "table_sizes": table_sizes,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("otc", type=Path, help="Input 2- or 3-face Bunsen variable OTC")
    p.add_argument("output", type=Path, help="Output OFF5 single-face variable TTF")
    p.add_argument("--family-en", help="Custom English family name")
    p.add_argument("--family-ja", help="Custom Japanese family name")
    p.add_argument(
        "--dedup-cross-face",
        action="store_true",
        help="Share identical (outline+gvar) simple glyphs across faces via composites",
    )
    p.add_argument(
        "--allow-mixed-license-local-only",
        action="store_true",
        help="Allow merging mixed-license Duo OTCs strictly for local experiments",
    )
    p.add_argument(
        "--allow-under-64k",
        action="store_true",
        help="Allow <= 65535 glyphs (for synthetic unit test fixtures)",
    )
    p.add_argument(
        "--gid-map-out",
        type=Path,
        help="Write (face, orig_gid) -> new_gid and dedup_refs JSON map",
    )
    p.add_argument("--json-out", type=Path, help="Write JSON report to this path")
    p.add_argument("--force", action="store_true", help="Overwrite existing output")
    args = p.parse_args(argv)

    report = build_off5_font(
        args.otc,
        args.output,
        family_en=args.family_en,
        family_ja=args.family_ja,
        dedup_cross_face=args.dedup_cross_face,
        allow_mixed_license_local_only=args.allow_mixed_license_local_only,
        allow_under_64k=args.allow_under_64k,
        gid_map_out=args.gid_map_out,
        force=args.force,
    )

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    diff_mb = report["delta_bytes"] / (1024 * 1024)
    print(
        f"Wrote {report['output']} ({report['output_bytes']:,} bytes; "
        f"vs OTC {report['input_bytes']:,} bytes, delta={diff_mb:+.2f} MiB)\n"
        f"  Family: {report['family_ja']} / {report['family_en']}\n"
        f"  Glyphs: {report['num_glyphs']:,} (dedup_cross_face={report['dedup_cross_face']})\n"
        f"  cmap:   formats={report['cmap_formats']}, "
        f"f12={report['cmap_format12_count']:,}, f15_uvs={report['cmap_format15_uvs_count']:,}\n"
        f"  GSUB:   {report['gsub_features']} (merged={report['gsub_merged']})\n"
        f"  GPOS:   {report['gpos_features']} (merged={report['gpos_merged']})\n"
        f"  Faces:  {report['faces']}\n"
        f"  Top tables: {list(report['table_sizes'].items())[:8]}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

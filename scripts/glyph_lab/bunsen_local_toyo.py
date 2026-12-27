#!/usr/bin/env python3
"""Build a user-local single-face variable TTF merging MJ (pruned) + GJ.

Standard OpenType 1.x limits each SFNT face to 65,535 glyphs, and Bunsen
Mincho (Duo) keeps its MJ face (IPA Font License v1.0) separate from its GJ
face (SIL OFL 1.1). This helper lets a user locally merge a pruned MJ subset
and the GJ Plane-16 glyphs into a single variable TrueType font on their own
computer for applications that cannot configure multi-face font fallback.

IMPORTANT LICENSE NOTICE:
- For Bunsen Mincho / Bunsen Mincho Screen (Duo): the merged output combines
  IPA Font License v1.0 outlines (MJ) with SIL OFL 1.1 outlines (GJ). It is
  intended strictly for local use on your own computer. DO NOT redistribute
  the merged font file.
- For Bunsen KAGE Mincho / Bunsen KAGE Gothic: all faces are SIL OFL 1.1.
"""

from __future__ import annotations

import argparse
import copy
import csv
import os
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

MAX_GLYPHS = 65535
PLANE16_MIN = 0xF0000
COMB_PUP_RANGE = range(0x10022A, 0x1002F4)
MJ_PUP_MIN = 0x101000

FORBIDDEN_NAME_TOKENS = (
    "ipa",
    "ipamj",
    "gjmincho",
    "gj明朝",
    "追加文字行政事務標準明朝",
    "acgjm",
)

MJ_ID_RE = re.compile(r"\bMJ(\d{6})\b", re.IGNORECASE)

DUO_LOCAL_LICENSE = (
    "LOCAL-USE-ONLY MERGED FONT (DO NOT REDISTRIBUTE). "
    "Built locally by combining the MJ face (IPA Font License Agreement v1.0) "
    "and the GJ face (SIL Open Font License 1.1) from a Bunsen Mincho OTC "
    "for personal/local use on the user's own computer. "
    "Do not redistribute this merged font file."
)

KAGE_OFL_LICENSE = (
    "Licensed under the SIL Open Font License, Version 1.1 (OFL-1.1). "
    "Built from Bunsen KAGE MJ (pruned) and GJ faces. "
    "Retain accompanying copyright, Reserved Font Name, and OFL.txt notices."
)


def validate_family_names(family_en: str, family_ja: str) -> None:
    """Reject empty names or names containing forbidden upstream tokens."""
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


def jisx0213_codepoints() -> set[int]:
    """Return Unicode scalar values representable in JIS X 0213:2004 (euc_jis_2004)."""
    cps: set[int] = set()
    # Plane 1 (2-byte EUC-JIS-2004)
    for b1 in range(0xA1, 0xFF):
        for b2 in range(0xA1, 0xFF):
            try:
                ch = bytes((b1, b2)).decode("euc_jis_2004")
            except UnicodeDecodeError:
                continue
            if len(ch) == 1:
                cps.add(ord(ch))
    # Plane 2 (3-byte EUC-JIS-2004 prefixed by SS3 0x8F)
    for b1 in range(0xA1, 0xFF):
        for b2 in range(0xA1, 0xFF):
            try:
                ch = bytes((0x8F, b1, b2)).decode("euc_jis_2004")
            except UnicodeDecodeError:
                continue
            if len(ch) == 1:
                cps.add(ord(ch))
    return cps


def _read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Could not decode {path} as UTF-8 or CP932")


def parse_drop_mj_csv(path: Path) -> set[str]:
    """Parse a Digital Agency 予備文字 CSV or plain MJXXXXXX list into uppercase IDs."""
    text = _read_text_auto(path)
    lines = text.splitlines()
    if not lines:
        return set()

    ids: set[str] = set()
    # Try DictReader first when a header with MJ文字図形名 is present.
    reader = csv.DictReader(lines)
    if reader.fieldnames and "MJ文字図形名" in reader.fieldnames:
        for row in reader:
            cell = (row.get("MJ文字図形名") or "").strip()
            for m in MJ_ID_RE.finditer(cell):
                ids.add(f"MJ{m.group(1)}")
        return ids

    # Otherwise scan every line for MJ###### identifiers.
    for line in lines:
        for m in MJ_ID_RE.finditer(line):
            ids.add(f"MJ{m.group(1)}")
    return ids


def parse_sources_mj_gids(path: Path) -> dict[str, set[int]]:
    """Map uppercase MJ###### IDs to integer GIDs from a Duo MJ/sources.tsv."""
    text = _read_text_auto(path)
    mapping: dict[str, set[int]] = {}
    reader = csv.DictReader(text.splitlines(), delimiter="\t")
    if not reader.fieldnames:
        return mapping

    if "original_name" in reader.fieldnames and "gid" in reader.fieldnames:
        for row in reader:
            gid_str = (row.get("gid") or "").strip()
            orig = (row.get("original_name") or "").strip()
            if not gid_str.isdigit():
                continue
            m = MJ_ID_RE.fullmatch(orig) or MJ_ID_RE.search(orig)
            if m:
                key = f"MJ{m.group(1)}"
                mapping.setdefault(key, set()).add(int(gid_str))
        return mapping

    # Check KAGE-style sources.tsv (face, gid, sequences, ...).
    if "face" in reader.fieldnames and "gid" in reader.fieldnames:
        for row in reader:
            if (row.get("face") or "").strip() != "MJ":
                continue
            gid_str = (row.get("gid") or "").strip()
            if not gid_str.isdigit():
                continue
            joined = " ".join(v or "" for v in row.values())
            for m in MJ_ID_RE.finditer(joined):
                mapping.setdefault(f"MJ{m.group(1)}", set()).add(int(gid_str))
        return mapping

    return mapping


def _is_duo_edition(mj_font) -> bool:
    name_table = mj_font["name"]
    lic = name_table.getDebugName(13) or ""
    if "IPA Font License" in lic:
        return True
    en1 = name_table.getDebugName(1) or ""
    return "Bunsen Mincho" in en1 and "KAGE" not in en1


def _collect_mj_kept_glyphs(
    mj_font,
    *,
    drop_mj_ids: set[str] | None,
    mj_id_to_gids: dict[str, set[int]] | None,
    allow_extra_sip_prune: bool,
    gj_add_count: int,
) -> tuple[set[str], str]:
    glyph_order = mj_font.getGlyphOrder()
    cmap = mj_font.getBestCmap() or {}
    jis_cps = jisx0213_codepoints()

    essential_names = {".notdef", ".null", "CR", "space"}
    protected_by_cmap: set[str] = set()
    for cp, gname in cmap.items():
        if cp < 0x10000 or cp in jis_cps or cp >= PLANE16_MIN:
            protected_by_cmap.add(gname)

    protected_by_ivs: set[str] = set()
    for table in mj_font["cmap"].tables:
        if table.format == 14:
            for _vs, pairs in table.uvsDict.items():
                for base_cp, gname in pairs:
                    if base_cp < 0x10000 or base_cp in jis_cps:
                        if gname is not None:
                            protected_by_ivs.add(gname)
                        elif base_cp in cmap:
                            protected_by_ivs.add(cmap[base_cp])

    non_jis_sip_kept = (
        (set(glyph_order) & essential_names)
        | protected_by_cmap
        | protected_by_ivs
    )

    if drop_mj_ids is None:
        return non_jis_sip_kept, "non-jis-sip"

    if not mj_id_to_gids:
        raise ValueError(
            "--drop-mj-csv requires --sources pointing to a sources.tsv with MJ###### IDs"
        )

    drop_gids: set[int] = set()
    for mj_id in drop_mj_ids:
        drop_gids.update(mj_id_to_gids.get(mj_id, ()))

    drop_names = {
        glyph_order[gid]
        for gid in drop_gids
        if 0 < gid < len(glyph_order) and glyph_order[gid] not in essential_names
    }
    # Never drop BMP / JIS X 0213 default glyph if it is mapped only via a dropped MJ ID?
    # Wait: the user explicitly requested dropping the listed 予備文字 MJ IDs,
    # so drop them except essential whitespace/.notdef.
    kept = set(glyph_order) - drop_names
    kept |= set(glyph_order) & essential_names

    if len(kept) + gj_add_count > MAX_GLYPHS:
        if allow_extra_sip_prune:
            kept &= non_jis_sip_kept
            mode = "drop-mj-csv+non-jis-sip"
        else:
            raise ValueError(
                f"After dropping {len(drop_names)} MJ glyphs from CSV, "
                f"MJ ({len(kept)}) + GJ ({gj_add_count}) = {len(kept) + gj_add_count} "
                f"> {MAX_GLYPHS}. Re-run with --allow-extra-sip-prune."
            )
    else:
        mode = "drop-mj-csv"

    return kept, mode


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
    prefix = re.sub(r"[^A-Za-z0-9]", "", family_en)
    if not prefix:
        prefix = "BunsenLocalToyo"

    _set_name_record(name_table, 1, family_en, 0x409)
    _set_name_record(name_table, 1, family_ja, 0x411)
    _set_name_record(name_table, 3, f"LOCAL:{prefix}:{version_str}", 0x409)
    _set_name_record(name_table, 4, f"{family_en} Regular", 0x409)
    _set_name_record(name_table, 4, f"{family_ja} Regular", 0x411)
    _set_name_record(name_table, 6, f"{prefix}-Regular", 0x409)
    _set_name_record(name_table, 13, license_text, 0x409)
    _set_name_record(name_table, 25, prefix, 0x409)

    # Keep Typographic Family Name (nameID 16) aligned with nameID 1 if present.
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


def build_local_toyo(
    otc_path: Path,
    output_path: Path,
    *,
    family_en: str | None = None,
    family_ja: str | None = None,
    drop_mj_csv: Path | None = None,
    sources_tsv: Path | None = None,
    allow_extra_sip_prune: bool = False,
    strip_hints: bool = False,
    force: bool = False,
) -> dict:
    """Merge pruned MJ (face 0) + GJ Plane-16 glyphs (face 1) into one TTF."""
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.tables.ttProgram import Program

    if output_path.exists() and not force:
        raise FileExistsError(
            f"Refusing to overwrite existing {output_path} (pass --force to overwrite)"
        )

    mj = TTFont(otc_path, fontNumber=0, recalcTimestamp=False)
    gj = TTFont(otc_path, fontNumber=1, recalcTimestamp=False)
    try:
        is_duo = _is_duo_edition(mj)
        orig_en = (mj["name"].getDebugName(1) or "Bunsen").strip()
        orig_ja_rec = mj["name"].getName(1, 3, 1, 0x411)
        orig_ja = orig_ja_rec.toUnicode().strip() if orig_ja_rec else orig_en
        version_str = (mj["name"].getDebugName(5) or "Version 0.14.0").strip()

        eff_en = family_en if family_en is not None else f"{orig_en} Local Toyo"
        eff_ja = family_ja if family_ja is not None else f"{orig_ja} ローカル当用版"
        validate_family_names(eff_en, eff_ja)

        # Compatibility checks
        if mj["head"].unitsPerEm != gj["head"].unitsPerEm:
            raise ValueError(
                f"UPEM mismatch: MJ={mj['head'].unitsPerEm} vs GJ={gj['head'].unitsPerEm}"
            )
        mj_axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in mj["fvar"].axes]
        gj_axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in gj["fvar"].axes]
        if mj_axes != gj_axes:
            raise ValueError(f"fvar axis mismatch: MJ={mj_axes} vs GJ={gj_axes}")
        if mj["avar"].segments != gj["avar"].segments:
            raise ValueError("avar segment mismatch between MJ and GJ faces")

        # Collect GJ Plane-16 glyphs (unique glyph order sorted by first codepoint)
        gj_cmap = gj.getBestCmap() or {}
        gj_glyph_to_cps: dict[str, list[int]] = {}
        for cp, gname in sorted(gj_cmap.items()):
            if cp >= PLANE16_MIN:
                gj_glyph_to_cps.setdefault(gname, []).append(cp)

        gj_items = sorted(gj_glyph_to_cps.items(), key=lambda kv: kv[1][0])
        gj_codepoints = {cp for _g, cps in gj_items for cp in cps}

        # Guard against composite GJ glyphs referencing GJ-local names
        gj_glyf = gj["glyf"]
        for old_name, _cps in gj_items:
            if gj_glyf[old_name].isComposite():
                raise ValueError(
                    f"Unexpected composite GJ glyph {old_name!r}; cannot import directly"
                )

        # Parse optional CSV drop list
        drop_mj_ids = parse_drop_mj_csv(drop_mj_csv) if drop_mj_csv is not None else None
        mj_id_to_gids = parse_sources_mj_gids(sources_tsv) if sources_tsv is not None else None

        kept_mj, prune_mode = _collect_mj_kept_glyphs(
            mj,
            drop_mj_ids=drop_mj_ids,
            mj_id_to_gids=mj_id_to_gids,
            allow_extra_sip_prune=allow_extra_sip_prune,
            gj_add_count=len(gj_items),
        )

        # Subset MJ with layout, variation, and identity tables preserved
        options = subset.Options()
        options.layout_features = ["*"]
        options.name_IDs = ["*"]
        options.name_legacy = True
        options.name_languages = ["*"]
        options.glyph_names = False
        options.notdef_outline = True
        options.recommended_glyphs = True
        options.hinting = not strip_hints
        options.drop_tables = []
        options.passthrough_tables = True
        options.prune_unicode_ranges = False

        subsetter = subset.Subsetter(options=options)
        subsetter.populate(glyphs=kept_mj)
        subsetter.subset(mj)

        # Verify zero codepoint overlap with kept MJ cmap
        mj_cmap_after = mj.getBestCmap() or {}
        overlap = mj_cmap_after.keys() & gj_codepoints
        if overlap:
            sample = ", ".join(f"U+{c:04X}" for c in sorted(overlap)[:5])
            raise ValueError(
                f"Codepoint overlap between kept MJ and GJ ({len(overlap)}): {sample}"
            )

        mj_glyph_order = list(mj.getGlyphOrder())
        total_after = len(mj_glyph_order) + len(gj_items)
        if total_after > MAX_GLYPHS:
            raise ValueError(
                f"Merged glyph count {total_after} exceeds {MAX_GLYPHS} "
                f"(MJ subset={len(mj_glyph_order)}, GJ={len(gj_items)})"
            )

        has_mj_hints = any(t in mj for t in ("fpgm", "prep", "cvt "))
        clear_gj_program = has_mj_hints or strip_hints

        mj_glyf = mj["glyf"]
        mj_gvar = mj["gvar"]
        gj_gvar = gj["gvar"]
        mj_hmtx = mj["hmtx"]
        gj_hmtx = gj["hmtx"]
        mj_vmtx = mj["vmtx"] if "vmtx" in mj else None
        gj_vmtx = gj["vmtx"] if "vmtx" in gj else None
        mj_format12 = [t for t in mj["cmap"].tables if t.format == 12]
        if not mj_format12:
            raise ValueError("MJ face has no cmap Format 12 subtable")

        mj_gdef_classes = None
        if "GDEF" in mj and mj["GDEF"].table.GlyphClassDef is not None:
            mj_gdef_classes = mj["GDEF"].table.GlyphClassDef.classDefs

        var_maps: list[tuple[dict[str, int], int]] = []
        for tbl_tag, attr_names in (
            ("HVAR", ("AdvWidthMap", "LsbMap", "RsbMap")),
            ("VVAR", ("AdvHeightMap", "TsbMap", "BsbMap", "VOrgMap")),
        ):
            if tbl_tag in mj:
                tbl = mj[tbl_tag].table
                for attr in attr_names:
                    vmap = getattr(tbl, attr, None)
                    if vmap is not None and hasattr(vmap, "mapping"):
                        zero_val = vmap.mapping.get(".notdef", 0)
                        var_maps.append((vmap.mapping, zero_val))

        used_names = set(mj_glyph_order)
        for old_name, cps in gj_items:
            new_name = f"gj_{cps[0]:06X}"
            if new_name in used_names:
                raise ValueError(f"Generated glyph name collision: {new_name}")
            used_names.add(new_name)

            gl = copy.deepcopy(gj_glyf[old_name])
            if clear_gj_program:
                gl.program = Program()
            mj_glyf[new_name] = gl

            if old_name in gj_gvar.variations:
                mj_gvar.variations[new_name] = copy.deepcopy(gj_gvar.variations[old_name])
            else:
                mj_gvar.variations[new_name] = []

            mj_hmtx[new_name] = gj_hmtx[old_name]
            if mj_vmtx is not None and gj_vmtx is not None:
                mj_vmtx[new_name] = gj_vmtx[old_name]

            for sub in mj_format12:
                for cp in cps:
                    sub.cmap[cp] = new_name

            if mj_gdef_classes is not None:
                mj_gdef_classes[new_name] = 1

            for mapping, zero_val in var_maps:
                mapping[new_name] = zero_val

            mj_glyph_order.append(new_name)

        mj.setGlyphOrder(mj_glyph_order)
        mj["maxp"].numGlyphs = len(mj_glyph_order)

        # Keep table counts consistent
        mj["hhea"].numberOfHMetrics = len(mj_glyph_order)
        if mj_vmtx is not None and "vhea" in mj:
            mj["vhea"].numberOfVMetrics = len(mj_glyph_order)

        license_text = DUO_LOCAL_LICENSE if is_duo else KAGE_OFL_LICENSE
        _update_identity(
            mj,
            family_en=eff_en,
            family_ja=eff_ja,
            version_str=version_str,
            license_text=license_text,
        )

        # Ensure safe compile order: glyf->loca, hmtx->hhea, vmtx->vhea, head last
        if "post" in mj:
            mj["post"].formatType = 3.0

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output_path.parent) as tmpdir:
            tmp_out = Path(tmpdir) / output_path.name
            mj.save(tmp_out)
            os.replace(tmp_out, output_path)
    finally:
        mj.close()
        gj.close()

    # Fast read-back verification
    with TTFont(output_path) as check:
        num_glyphs = check["maxp"].numGlyphs
        if num_glyphs > MAX_GLYPHS:
            raise AssertionError(f"Saved font exceeds {MAX_GLYPHS} glyphs: {num_glyphs}")
        check_cmap = check.getBestCmap() or {}
        missing_gj = gj_codepoints - check_cmap.keys()
        if missing_gj:
            raise AssertionError(f"Missing {len(missing_gj)} GJ codepoints after save")
        for req_table in ("fvar", "avar", "gvar"):
            if req_table not in check:
                raise AssertionError(f"Missing required variable table: {req_table}")
        gsub_feats = (
            {r.FeatureTag for r in check["GSUB"].table.FeatureList.FeatureRecord}
            if "GSUB" in check and check["GSUB"].table.FeatureList
            else set()
        )
        if "jp90" not in gsub_feats:
            raise AssertionError("GSUB jp90 feature was not preserved")
        comb_count = sum(1 for c in COMB_PUP_RANGE if c in check_cmap)
        mj_pup_count = sum(
            1 for c in check_cmap if c >= MJ_PUP_MIN and c not in gj_codepoints
        )
        has_hint_after = any(t in check for t in ("fpgm", "prep", "cvt "))

    return {
        "output": str(output_path),
        "bytes": output_path.stat().st_size,
        "edition": "Duo" if is_duo else "KAGE",
        "prune_mode": prune_mode,
        "family_en": eff_en,
        "family_ja": eff_ja,
        "num_glyphs": num_glyphs,
        "mj_kept_after_subset": num_glyphs - len(gj_items),
        "gj_added": len(gj_items),
        "gj_codepoints": len(gj_codepoints),
        "mj_pup_count": mj_pup_count,
        "combining_pup_count": comb_count,
        "mj_hinting_preserved": has_hint_after,
        "gj_bytecode_stripped": clear_gj_program,
        "gsub_jp90": True,
        "local_use_only": is_duo,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("otc", type=Path, help="Input Bunsen variable OTC file")
    p.add_argument("output", type=Path, help="Output single-face variable TTF path")
    p.add_argument("--family-en", help="Custom English family name")
    p.add_argument("--family-ja", help="Custom Japanese family name")
    p.add_argument(
        "--drop-mj-csv",
        type=Path,
        help="Optional 予備文字 CSV (MJ文字図形名 column) or MJ###### line list to drop",
    )
    p.add_argument(
        "--sources",
        type=Path,
        help="Corresponding MJ/sources.tsv (required with --drop-mj-csv)",
    )
    p.add_argument(
        "--allow-extra-sip-prune",
        action="store_true",
        help="Allow extra non-JIS SIP pruning if --drop-mj-csv alone still exceeds 65,535 glyphs",
    )
    p.add_argument(
        "--strip-hints",
        action="store_true",
        help="Strip all hinting tables (fpgm/prep/cvt /gasp and glyph bytecode)",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite output if it already exists",
    )
    args = p.parse_args(argv)

    result = build_local_toyo(
        args.otc,
        args.output,
        family_en=args.family_en,
        family_ja=args.family_ja,
        drop_mj_csv=args.drop_mj_csv,
        sources_tsv=args.sources,
        allow_extra_sip_prune=args.allow_extra_sip_prune,
        strip_hints=args.strip_hints,
        force=args.force,
    )

    print(
        f"Wrote {result['output']} ({result['bytes']:,} bytes)\n"
        f"  Family: {result['family_ja']} / {result['family_en']}\n"
        f"  Mode:   {result['prune_mode']}\n"
        f"  Glyphs: {result['num_glyphs']:,} "
        f"(MJ={result['mj_kept_after_subset']:,} + GJ={result['gj_added']:,})\n"
        f"  Checks: GJ_cps={result['gj_codepoints']:,}, "
        f"MJ_PUP={result['mj_pup_count']:,}, "
        f"combining_PUP={result['combining_pup_count']:,}, "
        f"jp90={result['gsub_jp90']}, "
        f"hinting={result['mj_hinting_preserved']}, "
        f"gj_bytecode_stripped={result['gj_bytecode_stripped']}"
    )
    if result["local_use_only"]:
        print("\n[LICENSE NOTICE]")
        print(DUO_LOCAL_LICENSE)
    return 0


if __name__ == "__main__":
    sys.exit(main())

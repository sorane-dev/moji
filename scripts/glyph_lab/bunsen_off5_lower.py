#!/usr/bin/env python3
"""Subset and lower an OFF 5th Edition (Beyond 64K / VARC / cubic GLYF) font
to a standard 16-bit OpenType 1.x TTF and/or WOFF2 usable on macOS, Windows,
and web browsers.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

DROP_ON_STATIC = ("VARC", "GVAR", "gvar", "fvar", "avar", "STAT", "HVAR", "VVAR", "MVAR")
CUBIC_FLAG = 0x80


def parse_unicodes(spec: str) -> set[int]:
    """Parse comma-separated Unicode codepoints/ranges such as 'U+4E00-4E10,3001,E0100'."""
    cps: set[int] = set()
    for raw in spec.split(","):
        tok = raw.strip()
        if not tok:
            continue
        if tok.upper().startswith("U+"):
            tok = tok[2:]
        if "-" in tok:
            lo_s, hi_s = tok.split("-", 1)
            lo = int(lo_s.strip().removeprefix("U+").removeprefix("u+"), 16)
            hi = int(hi_s.strip().removeprefix("U+").removeprefix("u+"), 16)
            if lo > hi:
                raise ValueError(f"Invalid unicode range: {raw!r}")
            cps.update(range(lo, hi + 1))
        else:
            cps.add(int(tok, 16))
    return cps


def _collect_subset_codepoints(
    text: str | None,
    text_file: Path | None,
    unicodes: str | None,
) -> list[int] | None:
    if text is None and text_file is None and unicodes is None:
        return None
    cps: set[int] = set()
    if text is not None:
        cps.update(ord(ch) for ch in text)
    if text_file is not None:
        cps.update(ord(ch) for ch in text_file.read_text(encoding="utf-8"))
    if unicodes is not None:
        cps.update(parse_unicodes(unicodes))
    return sorted(cps)


def _subset_in_process(
    input_ttf: Path,
    codepoints: list[int],
    layout_features: str,
) -> bytes:
    import uharfbuzz as hb

    blob = hb.Blob.from_file_path(str(input_ttf))
    face = hb.Face(blob, 0)
    inp = hb.SubsetInput()
    inp.unicode_set.set(codepoints)

    inp.layout_feature_tag_set.clear()
    if layout_features.strip() == "*":
        inp.layout_feature_tag_set.invert()
    else:
        for raw_tag in layout_features.split(","):
            tag = raw_tag.strip()
            if not tag:
                continue
            if len(tag) != 4:
                raise ValueError(f"Layout feature tag must be 4 ASCII chars: {tag!r}")
            inp.layout_feature_tag_set.add(int.from_bytes(tag.encode("ascii"), "big"))

    inp.drop_table_tag_set.discard(int.from_bytes(b"VARC", "big"))
    inp.name_id_set.clear()
    inp.name_id_set.invert()
    inp.name_lang_id_set.clear()
    inp.name_lang_id_set.invert()

    sub_face = hb.subset(face, inp)
    return bytes(sub_face.blob.data)


def _has_cubic_contours(glyf_tbl) -> bool:
    for gn in list(glyf_tbl.glyphs.keys()):
        gl = glyf_tbl[gn]
        if gl.numberOfContours > 0 and any(f & CUBIC_FLAG for f in gl.flags):
            return True
    return False


def _collect_cmap_and_uvs_codepoints(tt) -> set[int]:
    keep: set[int] = set()
    if "cmap" not in tt:
        return keep
    for st in tt["cmap"].tables:
        if hasattr(st, "cmap") and st.cmap:
            keep.update(st.cmap.keys())
        if hasattr(st, "uvsDict") and st.uvsDict:
            for vs, pairs in st.uvsDict.items():
                keep.add(vs)
                for base_cp, _gn in pairs:
                    keep.add(base_cp)
    return keep


def _update_static_weight_metadata(tt, wght: float) -> None:
    w_int = max(100, min(900, int(round(wght))))
    if "OS/2" in tt:
        os2 = tt["OS/2"]
        os2.usWeightClass = w_int
        if wght >= 700.0:
            os2.fsSelection = (os2.fsSelection | 0x20) & ~0x40
        elif w_int == 400:
            os2.fsSelection = (os2.fsSelection | 0x40) & ~0x20
        else:
            os2.fsSelection &= ~(0x20 | 0x40)
    if "head" in tt:
        if wght >= 700.0:
            tt["head"].macStyle |= 0x01
        else:
            tt["head"].macStyle &= ~0x01


def _update_maxp_limits(tt, max_points: int, max_contours: int) -> None:
    maxp_tag = "MAXP" if "MAXP" in tt else ("maxp" if "maxp" in tt else None)
    if maxp_tag is None:
        return
    maxp = tt[maxp_tag]
    maxp.maxPoints = max_points
    maxp.maxContours = max_contours
    maxp.maxCompositePoints = 0
    maxp.maxCompositeContours = 0
    maxp.maxComponentElements = 0
    maxp.maxComponentDepth = 0


def lower_off5_font(
    input_ttf: Path,
    output_path: Path,
    *,
    woff2_out: Path | None = None,
    text: str | None = None,
    text_file: Path | None = None,
    unicodes: str | None = None,
    layout_features: str = "*",
    wght: float = 400.0,
    keep_vf: bool = False,
    max_err: float = 1.0,
    prune: bool = True,
) -> dict:
    """Subset (optional) and lower an OFF 5th Edition font to 16-bit OpenType 1.x."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.subset import Options, Subsetter
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.beyond64k import lower_tables

    input_ttf = Path(input_ttf)
    output_path = Path(output_path)
    woff2_out = Path(woff2_out) if woff2_out is not None else None
    codepoints = _collect_subset_codepoints(text, text_file, unicodes)

    if codepoints is not None:
        sub_bytes = _subset_in_process(input_ttf, codepoints, layout_features)
        tt = TTFont(io.BytesIO(sub_bytes), recalcBBoxes=True)
    else:
        tt = TTFont(input_ttf, recalcBBoxes=True)

    has_varc = "VARC" in tt
    glyf_tag = "GLYF" if "GLYF" in tt else "glyf"
    glyf_tbl = tt[glyf_tag]
    has_cubic = _has_cubic_contours(glyf_tbl)

    if keep_vf:
        if has_varc or has_cubic:
            raise ValueError(
                "Cannot use --keep-vf on a font with VARC or cubic GLYF contours; "
                "omit --keep-vf to instantiate statically at --wght."
            )
        if "MAXP" in tt or "GLYF" in tt:
            lower_tables(tt)
        num_glyphs_before_prune = int(tt["maxp"].numGlyphs)
    else:
        hmtx_tag = "HMTX" if "HMTX" in tt else "hmtx"
        vmtx_tag = "VMTX" if "VMTX" in tt else ("vmtx" if "vmtx" in tt else None)
        hmtx_tbl = tt[hmtx_tag]
        vmtx_tbl = tt[vmtx_tag] if vmtx_tag is not None else None

        gs = tt.getGlyphSet(location={"wght": float(wght)}) if "fvar" in tt else tt.getGlyphSet()
        glyph_order = list(tt.getGlyphOrder())

        # Pass 1 (read-only): snapshot original yMax/width and decompose + convert to quadratic.
        staged: dict[str, tuple[int, int, object]] = {}
        for gn in glyph_order:
            orig_gl = glyf_tbl[gn]
            if orig_gl.numberOfContours != 0:
                orig_gl.recalcBounds(glyf_tbl)
                old_ymax = int(orig_gl.yMax)
            else:
                old_ymax = 0
            orig_aw, _ = hmtx_tbl[gn]
            glyph_obj = gs[gn]
            new_aw = int(round(glyph_obj.width)) if hasattr(glyph_obj, "width") else orig_aw
            rec = DecomposingRecordingPen(gs)
            glyph_obj.draw(rec)
            tp = TTGlyphPen(None)
            rec.replay(Cu2QuPen(tp, max_err=max_err, reverse_direction=False))
            staged[gn] = (old_ymax, new_aw, tp.glyph())

        # Pass 2 (write-back): replace glyphs, update bounds/metrics preserving vertOriginY.
        max_points = 0
        max_contours = 0
        for gn, (old_ymax, new_aw, new_gl) in staged.items():
            glyf_tbl.glyphs[gn] = new_gl
            if new_gl.numberOfContours > 0:
                max_contours = max(max_contours, int(new_gl.numberOfContours))
                max_points = max(max_points, len(new_gl.coordinates))
                new_gl.recalcBounds(glyf_tbl)
                hmtx_tbl[gn] = (new_aw, int(new_gl.xMin))
                if vmtx_tbl is not None and gn in vmtx_tbl.metrics:
                    ah, old_tsb = vmtx_tbl[gn]
                    vmtx_tbl[gn] = (ah, (old_ymax + old_tsb) - int(new_gl.yMax))
            else:
                _, orig_lsb = hmtx_tbl[gn]
                hmtx_tbl[gn] = (new_aw, orig_lsb)

        for tag in DROP_ON_STATIC:
            if tag in tt:
                del tt[tag]

        _update_static_weight_metadata(tt, wght)
        _update_maxp_limits(tt, max_points, max_contours)

        if "GLYF" in tt or "MAXP" in tt:
            lower_tables(tt)

        num_glyphs_before_prune = int(tt["maxp"].numGlyphs)

        if prune:
            keep_cps = _collect_cmap_and_uvs_codepoints(tt)
            opts = Options()
            opts.layout_features = (
                ["*"]
                if layout_features.strip() == "*"
                else [t.strip() for t in layout_features.split(",") if t.strip()]
            )
            opts.notdef_outline = True
            opts.retain_gids = False
            opts.glyph_names = False
            opts.name_IDs = ["*"]
            opts.name_legacy = True
            opts.name_languages = ["*"]
            opts.hinting = False
            opts.recalc_bounds = True
            opts.recalc_average_width = False
            opts.drop_tables = [t for t in opts.drop_tables if t not in ("vmtx", "vhea")]
            subsetter = Subsetter(options=opts)
            subsetter.populate(unicodes=sorted(keep_cps))
            subsetter.subset(tt)

    num_glyphs = len(tt.getGlyphOrder())
    tt["maxp"].numGlyphs = num_glyphs
    if num_glyphs > 65535:
        raise ValueError(f"Lowered font still has {num_glyphs:,} glyphs (> 65,535 limit)")
    if "glyf" not in tt or "GLYF" in tt or "VARC" in tt:
        raise AssertionError(
            f"Unexpected table state after lowering: tables={sorted(tt.keys())}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.suffix.lower() == ".woff2":
        tt.flavor = "woff2"
        tt.save(output_path)
        out_bytes = output_path.stat().st_size
        woff2_bytes = out_bytes
    else:
        tt.flavor = None
        tt.save(output_path)
        out_bytes = output_path.stat().st_size
        woff2_bytes = None

    if woff2_out is not None:
        woff2_out.parent.mkdir(parents=True, exist_ok=True)
        tt.flavor = "woff2"
        tt.save(woff2_out)
        woff2_bytes = woff2_out.stat().st_size

    cmap_formats = sorted({int(st.format) for st in tt["cmap"].tables}) if "cmap" in tt else []
    report = {
        "input_ttf": str(input_ttf),
        "input_bytes": input_ttf.stat().st_size,
        "output": str(output_path),
        "output_bytes": out_bytes,
        "woff2_output": str(woff2_out) if woff2_out is not None else None,
        "woff2_bytes": woff2_bytes,
        "subset_codepoints": len(codepoints) if codepoints is not None else None,
        "num_glyphs_before_prune": num_glyphs_before_prune,
        "num_glyphs": num_glyphs,
        "wght": float(wght),
        "keep_vf": bool(keep_vf),
        "flattened_varc": bool(has_varc and not keep_vf),
        "flattened_cubic": bool(has_cubic and not keep_vf),
        "cmap_formats": cmap_formats,
        "tables": sorted(k for k in tt.keys() if k != "GlyphOrder"),
    }
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input_ttf", type=Path, help="Source OFF 5th Edition TTF")
    p.add_argument("-o", "--output", type=Path, required=True, help="Output .ttf or .woff2")
    p.add_argument("--woff2", type=Path, default=None, help="Also write a .woff2 copy")
    p.add_argument("--text", type=str, default=None, help="Literal UTF-8 text to subset to")
    p.add_argument("--text-file", type=Path, default=None, help="UTF-8 file to subset to")
    p.add_argument("--unicodes", type=str, default=None, help="Comma-separated codepoints/ranges")
    p.add_argument("--layout-features", type=str, default="*", help="'*' or comma-separated tags")
    p.add_argument("--wght", type=float, default=400.0, help="Static weight when flattening")
    p.add_argument(
        "--keep-vf",
        action="store_true",
        help="Keep variable tables (only for plain quadratic OFF5 fonts without VARC/cubic)",
    )
    p.add_argument("--max-err", type=float, default=1.0, help="Cu2QuPen max error in font units")
    p.add_argument("--no-prune", action="store_true", help="Skip pruning dead VARC component glyphs")
    p.add_argument("--json-out", type=Path, default=None, help="Write JSON summary report")
    args = p.parse_args(argv)

    rep = lower_off5_font(
        args.input_ttf,
        args.output,
        woff2_out=args.woff2,
        text=args.text,
        text_file=args.text_file,
        unicodes=args.unicodes,
        layout_features=args.layout_features,
        wght=args.wght,
        keep_vf=args.keep_vf,
        max_err=args.max_err,
        prune=not args.no_prune,
    )
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")

    w2_info = f", woff2={rep['woff2_bytes']:,} B" if rep["woff2_bytes"] is not None else ""
    print(
        f"Lowered {args.input_ttf.name} -> {args.output.name}: "
        f"{rep['num_glyphs']:,} glyphs, {rep['output_bytes']:,} B{w2_info}, "
        f"wght={rep['wght']:g}, keep_vf={rep['keep_vf']}, cmap={rep['cmap_formats']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

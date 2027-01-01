#!/usr/bin/env python3
"""Reusable QA suite for Hybrid OFF 5th Edition (VARC + cubic GLYF) TTFs.

Checks:
1. Structural tables & zero broken GLYF -> VARC composite references.
2. HarfBuzz 15 shaping parity against the baseline Plain OFF5 TTF across
   cmap format 12, IVS/UVS (format 14/15), and GSUB SingleSubst (vert/jp90).
3. Full non-blank outline audit via uharfbuzz draw_glyph at wght=400.
4. 16-bit OpenType 1.x lowering roundtrip via bunsen_off5_lower.py at wght=400/700
   (verifying exact horizontal and vertical HarfBuzz positioning parity + WOFF2).
5. Optional Rust `moji-kage verify-font` structural/outline verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

LAB = Path(__file__).resolve().parent
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))

import bunsen_off5_lower as lower_mod  # noqa: E402

REQUIRED_TABLES = ("GLYF", "GVAR", "VARC", "MAXP", "HMTX", "VMTX", "fvar", "avar", "STAT")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _hb_font(path: Path):
    import uharfbuzz as hb

    blob = hb.Blob.from_file_path(str(path))
    return hb.Font(hb.Face(blob, 0))


def _hb_shape_pos(font, buf, codepoints: list[int], features: dict[str, bool] | None = None, vertical: bool = False):
    import uharfbuzz as hb

    buf.clear_contents()
    buf.add_codepoints(codepoints)
    buf.guess_segment_properties()
    if vertical:
        buf.direction = "ttb"
    hb.shape(font, buf, features or {})
    return [
        (info.codepoint, pos.x_advance, pos.y_advance, pos.x_offset, pos.y_offset)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def _extract_feature_pairs(tt, tag: str) -> list[int]:
    if "GSUB" not in tt:
        return []
    gsub_tbl = tt["GSUB"].table
    # OFF 5th Edition (GSUB v0x10002 / beyond64k) stores lists in FeatureList2/LookupList2.
    fl_obj = getattr(gsub_tbl, "FeatureList2", None) or getattr(gsub_tbl, "FeatureList", None)
    ll_obj = getattr(gsub_tbl, "LookupList2", None) or getattr(gsub_tbl, "LookupList", None)
    if not fl_obj or not ll_obj:
        return []
    best = tt.getBestCmap() or {}
    rev_cmap: dict[str, int] = {}
    for cp, gn in best.items():
        rev_cmap.setdefault(gn, cp)
    fl = fl_obj.FeatureRecord
    ll = ll_obj.Lookup
    cps: list[int] = []
    seen: set[int] = set()
    for fr in fl:
        if fr.FeatureTag != tag:
            continue
        for li in fr.Feature.LookupListIndex:
            lk = ll[li]
            for st in lk.SubTable:
                if lk.LookupType == 7 and getattr(st, "ExtensionLookupType", None) == 1:
                    st = st.ExtSubTable
                elif lk.LookupType != 1:
                    continue
                mapping = getattr(st, "mapping", {}) or {}
                for src_gn in mapping:
                    cp = rev_cmap.get(src_gn)
                    if cp is not None and cp not in seen:
                        seen.add(cp)
                        cps.append(cp)
    return sorted(cps)


def _check_structure_and_composites(baseline_ttf: Path, hybrid_ttf: Path) -> tuple[dict, list[int], list[tuple[int, int]], list[int], list[int], int]:
    from fontTools.ttLib import TTFont

    with TTFont(baseline_ttf, lazy=True) as bt:
        base_num_glyphs = int(bt["MAXP"].numGlyphs)
        base_cmap12: list[int] = []
        uvs_pairs: list[tuple[int, int]] = []
        seen_cp: set[int] = set()
        seen_uvs: set[tuple[int, int]] = set()
        for st in bt["cmap"].tables:
            if st.format == 12 and st.cmap:
                for cp in sorted(st.cmap.keys()):
                    if cp not in seen_cp:
                        seen_cp.add(cp)
                        base_cmap12.append(cp)
            elif hasattr(st, "uvsDict") and st.uvsDict:
                for vs, pairs in sorted(st.uvsDict.items()):
                    for base_cp, _gn in pairs:
                        if (base_cp, vs) not in seen_uvs:
                            seen_uvs.add((base_cp, vs))
                            uvs_pairs.append((base_cp, vs))
        vert_cps = _extract_feature_pairs(bt, "vert")
        jp90_cps = _extract_feature_pairs(bt, "jp90")

    with TTFont(hybrid_ttf, lazy=True) as ht:
        missing = [t for t in REQUIRED_TABLES if t not in ht]
        if missing:
            raise AssertionError(f"Hybrid font missing required tables: {missing}")
        hybrid_num_glyphs = int(ht["MAXP"].numGlyphs)
        varc_cov = set(ht["VARC"].table.Coverage.glyphs)
        glyf_tbl = ht["GLYF"]
        broken = 0
        composites = 0
        for gn in ht.getGlyphOrder():
            gl = glyf_tbl[gn]
            if gl.numberOfContours == -1:
                composites += 1
                for comp in gl.components:
                    if comp.glyphName in varc_cov:
                        broken += 1
        if broken:
            raise AssertionError(f"Found {broken} broken GLYF -> VARC composite references")

    base_bytes = baseline_ttf.stat().st_size
    hyb_bytes = hybrid_ttf.stat().st_size
    info = {
        "baseline_bytes": base_bytes,
        "hybrid_bytes": hyb_bytes,
        "compression_ratio": round(hyb_bytes / base_bytes, 4),
        "baseline_num_glyphs": base_num_glyphs,
        "hybrid_num_glyphs": hybrid_num_glyphs,
        "varc_glyphs": len(varc_cov),
        "glyf_composites": composites,
        "broken_glyf_varc_composites": broken,
    }
    return info, base_cmap12, uvs_pairs, vert_cps, jp90_cps, base_num_glyphs


def _check_shaping_parity(
    baseline_ttf: Path,
    hybrid_ttf: Path,
    cmap12_cps: list[int],
    uvs_pairs: list[tuple[int, int]],
    vert_cps: list[int],
    jp90_cps: list[int],
    weights: tuple[float, ...],
    max_cmap: int,
) -> dict:
    import uharfbuzz as hb

    base_f = _hb_font(baseline_ttf)
    hyb_f = _hb_font(hybrid_ttf)
    buf = hb.Buffer()

    test_cmap = cmap12_cps[:max_cmap] if max_cmap > 0 else cmap12_cps
    mismatches: list[str] = []
    cmap_checked = 0
    uvs_checked = 0
    vert_checked = 0
    jp90_checked = 0

    for w in weights:
        base_f.set_variations({"wght": float(w)})
        hyb_f.set_variations({"wght": float(w)})

        for cp in test_cmap:
            a = _hb_shape_pos(base_f, buf, [cp])
            b = _hb_shape_pos(hyb_f, buf, [cp])
            cmap_checked += 1
            if a != b or any(item[0] == 0 for item in b):
                mismatches.append(f"cmap U+{cp:04X} w={w}: {a} vs {b}")
                if len(mismatches) >= 10:
                    break

        if len(mismatches) < 10:
            for base_cp, vs in uvs_pairs:
                a = _hb_shape_pos(base_f, buf, [base_cp, vs])
                b = _hb_shape_pos(hyb_f, buf, [base_cp, vs])
                uvs_checked += 1
                if a != b or any(item[0] == 0 for item in b):
                    mismatches.append(f"uvs U+{base_cp:04X}+U+{vs:04X} w={w}: {a} vs {b}")
                    if len(mismatches) >= 10:
                        break

        if len(mismatches) < 10:
            for cp in vert_cps:
                a = _hb_shape_pos(base_f, buf, [cp], {"vert": True}, vertical=True)
                b = _hb_shape_pos(hyb_f, buf, [cp], {"vert": True}, vertical=True)
                vert_checked += 1
                if a != b or any(item[0] == 0 for item in b):
                    mismatches.append(f"vert U+{cp:04X} w={w}: {a} vs {b}")
                    if len(mismatches) >= 10:
                        break

        if len(mismatches) < 10:
            for cp in jp90_cps:
                a = _hb_shape_pos(base_f, buf, [cp], {"jp90": True})
                b = _hb_shape_pos(hyb_f, buf, [cp], {"jp90": True})
                jp90_checked += 1
                if a != b or any(item[0] == 0 for item in b):
                    mismatches.append(f"jp90 U+{cp:04X} w={w}: {a} vs {b}")
                    if len(mismatches) >= 10:
                        break

        if len(mismatches) >= 10:
            break

    if mismatches:
        raise AssertionError(f"HarfBuzz shaping parity failed: {mismatches[:5]}")

    return {
        "weights": list(weights),
        "cmap12_checks": cmap_checked,
        "uvs_checks": uvs_checked,
        "vert_checks": vert_checked,
        "jp90_checks": jp90_checked,
        "total_checks": cmap_checked + uvs_checked + vert_checked + jp90_checked,
        "mismatches": 0,
    }


def _check_nonblank_audit(baseline_ttf: Path, hybrid_ttf: Path, base_num_glyphs: int) -> dict:
    import uharfbuzz as hb

    base_f = _hb_font(baseline_ttf)
    hyb_f = _hb_font(hybrid_ttf)
    base_f.set_variations({"wght": 400.0})
    hyb_f.set_variations({"wght": 400.0})

    flag = [False]

    def _hit(*_args):
        flag[0] = True

    funcs = hb.DrawFuncs()
    funcs.set_move_to_func(_hit)
    funcs.set_line_to_func(_hit)
    funcs.set_quadratic_to_func(_hit)
    funcs.set_cubic_to_func(_hit)

    newly_blank = 0
    newly_inked = 0
    both_blank = 0
    samples_blank: list[int] = []
    samples_inked: list[int] = []

    for gid in range(base_num_glyphs):
        flag[0] = False
        base_f.draw_glyph(gid, funcs, None)
        b_ink = flag[0]

        flag[0] = False
        hyb_f.draw_glyph(gid, funcs, None)
        h_ink = flag[0]

        if b_ink and not h_ink:
            newly_blank += 1
            if len(samples_blank) < 10:
                samples_blank.append(gid)
        elif not b_ink and h_ink:
            newly_inked += 1
            if len(samples_inked) < 10:
                samples_inked.append(gid)
        elif not b_ink and not h_ink:
            both_blank += 1

    if newly_blank or newly_inked:
        raise AssertionError(
            f"Non-blank audit failed: newly_blank={newly_blank} ({samples_blank}), "
            f"newly_inked={newly_inked} ({samples_inked})"
        )

    return {
        "glyphs_checked": base_num_glyphs,
        "newly_blank": newly_blank,
        "newly_inked": newly_inked,
        "both_blank": both_blank,
    }


def _select_lower_test_text(
    cmap12_cps: list[int],
    uvs_pairs: list[tuple[int, int]],
    vert_cps: list[int],
    jp90_cps: list[int],
) -> str:
    cmap_set = set(cmap12_cps)
    chosen: list[str] = []
    for ch in "文選明朝永口葛、。𠮟𪚲":
        if ord(ch) in cmap_set:
            chosen.append(ch)
    if len(chosen) < 2:
        chosen = [chr(cp) for cp in cmap12_cps[:16] if cp != 0x20]
    if vert_cps and chr(vert_cps[0]) not in chosen:
        chosen.append(chr(vert_cps[0]))
    if jp90_cps and chr(jp90_cps[0]) not in chosen:
        chosen.append(chr(jp90_cps[0]))
    text = "".join(chosen)
    if uvs_pairs:
        preferred = next(((b, v) for b, v in uvs_pairs if b == 0x845B and v == 0xE0100), uvs_pairs[0])
        text += chr(preferred[0]) + chr(preferred[1])
    return text


def _check_lower_roundtrip(
    hybrid_ttf: Path,
    cmap12_cps: list[int],
    uvs_pairs: list[tuple[int, int]],
    vert_cps: list[int],
    jp90_cps: list[int],
) -> dict:
    import uharfbuzz as hb
    from fontTools.ttLib import TTFont

    text = _select_lower_test_text(cmap12_cps, uvs_pairs, vert_cps, jp90_cps)
    hyb_f = _hb_font(hybrid_ttf)
    buf = hb.Buffer()
    cps = [ord(ch) for ch in text]
    results = {}

    with TemporaryDirectory() as td:
        d = Path(td)
        for w in (400.0, 700.0):
            out_ttf = d / f"low-{int(w)}.ttf"
            out_w2 = d / f"low-{int(w)}.woff2"
            rep = lower_mod.lower_off5_font(
                hybrid_ttf,
                out_ttf,
                woff2_out=out_w2,
                text=text,
                wght=w,
            )
            with TTFont(out_ttf, lazy=True) as lf:
                if int(lf["maxp"].numGlyphs) > 65535 or "glyf" not in lf or "VARC" in lf:
                    raise AssertionError(f"Lowered font check failed at wght={w}")

            low_f = _hb_font(out_ttf)
            hyb_f.set_variations({"wght": w})
            h_src = [p[1:] for p in _hb_shape_pos(hyb_f, buf, cps)]
            h_low = [p[1:] for p in _hb_shape_pos(low_f, buf, cps)]
            v_src = [p[1:] for p in _hb_shape_pos(hyb_f, buf, cps, {"vert": True}, vertical=True)]
            v_low = [p[1:] for p in _hb_shape_pos(low_f, buf, cps, {"vert": True}, vertical=True)]
            if h_src != h_low:
                raise AssertionError(f"Lowered horizontal mismatch at wght={w}: {h_src} vs {h_low}")
            if v_src != v_low:
                raise AssertionError(f"Lowered vertical mismatch at wght={w}: {v_src} vs {v_low}")
            results[str(int(w))] = {
                "num_glyphs": rep["num_glyphs"],
                "ttf_bytes": rep["output_bytes"],
                "woff2_bytes": rep["woff2_bytes"],
                "cmap_formats": rep["cmap_formats"],
                "horiz_match": True,
                "vert_match": True,
            }
    return {"passed": True, "text_len": len(text), "weights": results}


def _check_rust_verify(hybrid_ttf: Path, verify_bin: Path, verify_json_out: Path | None) -> dict:
    with TemporaryDirectory() as td:
        jpath = verify_json_out if verify_json_out is not None else Path(td) / "verify.json"
        jpath.parent.mkdir(parents=True, exist_ok=True)
        out = subprocess.check_output(
            [str(verify_bin), "verify-font", "--font", str(hybrid_ttf), "--json", str(jpath)],
            encoding="utf-8",
        )
        data = json.loads(jpath.read_text(encoding="utf-8"))
        for key in ("outline_draw_errors", "hinted_draw_errors", "non_finite_coords"):
            if data.get(key, 1) != 0:
                raise AssertionError(f"verify-font failed: {key}={data.get(key)}")
        return {
            "passed": True,
            "outline_draw_errors": data["outline_draw_errors"],
            "hinted_draw_errors": data["hinted_draw_errors"],
            "non_finite_coords": data["non_finite_coords"],
            "summary": out.strip(),
        }


def check_hybrid_font(
    baseline_ttf: Path,
    hybrid_ttf: Path,
    *,
    weights: tuple[float, ...] = (400.0,),
    max_cmap: int = 0,
    verify_bin: Path | None = None,
    verify_json_out: Path | None = None,
    skip_verify_bin: bool = False,
) -> dict:
    baseline_ttf = Path(baseline_ttf)
    hybrid_ttf = Path(hybrid_ttf)

    print(f"[1/5] Checking structure & GLYF->VARC composites for {hybrid_ttf.name}...", flush=True)
    struct, cmap12, uvs, vert, jp90, base_ng = _check_structure_and_composites(baseline_ttf, hybrid_ttf)
    print(
        f"      OK: {struct['hybrid_bytes']:,} B ({struct['compression_ratio']*100:.1f}%), "
        f"varc={struct['varc_glyphs']:,}, broken={struct['broken_glyf_varc_composites']}",
        flush=True,
    )

    print(f"[2/5] Checking HarfBuzz shaping parity (weights={weights})...", flush=True)
    shaping = _check_shaping_parity(baseline_ttf, hybrid_ttf, cmap12, uvs, vert, jp90, weights, max_cmap)
    print(
        f"      OK: {shaping['total_checks']:,} checks "
        f"(cmap12={shaping['cmap12_checks']:,}, uvs={shaping['uvs_checks']:,}, "
        f"vert={shaping['vert_checks']:,}, jp90={shaping['jp90_checks']:,}), mm=0",
        flush=True,
    )

    print(f"[3/5] Checking non-blank outline audit ({base_ng:,} glyphs, wght=400)...", flush=True)
    nonblank = _check_nonblank_audit(baseline_ttf, hybrid_ttf, base_ng)
    print(
        f"      OK: newly_blank={nonblank['newly_blank']}, newly_inked={nonblank['newly_inked']}, "
        f"both_blank={nonblank['both_blank']}",
        flush=True,
    )

    print("[4/5] Checking 16-bit lowering roundtrip (wght=400/700, H+V parity + WOFF2)...", flush=True)
    lowering = _check_lower_roundtrip(hybrid_ttf, cmap12, uvs, vert, jp90)
    print("      OK: horiz=PASS, vert=PASS (wght=400, 700)", flush=True)

    rust_v = {"passed": None, "skipped": True}
    if not skip_verify_bin:
        vbin = Path(verify_bin) if verify_bin is not None else Path("target/release/moji-kage")
        print(f"[5/5] Running {vbin} verify-font...", flush=True)
        rust_v = _check_rust_verify(hybrid_ttf, vbin, verify_json_out)
        print("      OK", flush=True)
    else:
        print("[5/5] Skipping Rust verify-font (--skip-verify-bin)", flush=True)

    return {
        "baseline_ttf": baseline_ttf.name,
        "baseline_ttf_sha256": _sha256_file(baseline_ttf),
        "hybrid_ttf": hybrid_ttf.name,
        "hybrid_ttf_sha256": _sha256_file(hybrid_ttf),
        "structure": struct,
        "shaping": shaping,
        "nonblank_audit": nonblank,
        "lower_roundtrip": lowering,
        "rust_verify": rust_v,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline_ttf", type=Path, help="Baseline Plain OFF5 TTF")
    p.add_argument("hybrid_ttf", type=Path, help="Hybrid OFF5 TTF (VARC + cubic GLYF)")
    p.add_argument("--report-json", type=Path, required=True, help="Output QA JSON path")
    p.add_argument("--verify-json", type=Path, default=None, help="Output Rust verify-font JSON")
    p.add_argument("--verify-bin", type=Path, default=Path("target/release/moji-kage"))
    p.add_argument("--skip-verify-bin", action="store_true")
    p.add_argument("--weights", type=str, default="400", help="Comma-separated weights (e.g. 300,400,500,700)")
    p.add_argument("--max-cmap", type=int, default=0, help="Limit cmap12 checks (0 = all)")
    args = p.parse_args(argv)

    weights = tuple(float(x.strip()) for x in args.weights.split(",") if x.strip())
    report = check_hybrid_font(
        args.baseline_ttf,
        args.hybrid_ttf,
        weights=weights,
        max_cmap=args.max_cmap,
        verify_bin=args.verify_bin,
        verify_json_out=args.verify_json,
        skip_verify_bin=args.skip_verify_bin,
    )
    args.report_json.parent.mkdir(parents=True, exist_ok=True)
    args.report_json.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote Hybrid QA report: {args.report_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

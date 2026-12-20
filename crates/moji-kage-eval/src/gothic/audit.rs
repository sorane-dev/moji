use std::collections::{BTreeMap, HashMap};
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;

use kurbo::{BezPath, Shape};
use moji_kage_engine::{GothicParams, GothicRenderOptions, render_gothic_strokes};
use moji_kage_format::{GlyphStore, expand_glyph};
use rayon::prelude::*;
use skrifa::GlyphId;

use crate::EvalError;
use crate::audit::{
    AuditTarget, catalog_gothic_mask, classify_block, collect_font_targets, fast_aligned_iou_64,
    has_oob, mask_geometry_kage,
};
use crate::corpus::{SourceSet, stroke_features};
use crate::metrics::{
    GapCause, chamfer_and_hausdorff95, classify_gap_cause, compute_ious, compute_ssim,
    count_enclosed_counters,
};
use crate::raster::{ContactSheetRow, rasterize_kage_path, render_contact_sheet, write_png_rgba};
use crate::ref_font::RefFont;

use super::corpus::{is_kana_char, resolve_jp_kage_name};
use super::eval::summarize_gothic;
use super::optimize::mask_ink_fraction;
use super::{
    GothicAiGjIntrinsicSummary, GothicAuditReport, GothicCoverageSummary, GothicGlyphEval,
    GothicIntrinsicAuditSummary,
};

struct GidReach {
    base_cps: Vec<char>,
    ivs_pairs: Vec<(char, char)>,
}

struct GothicAuditTarget {
    gid: GlyphId,
    ref_name: String,
    kage_name: String,
    match_kind: String,
    cp_str: String,
    unicode_block: String,
    is_ivs: bool,
    is_kana: bool,
    ref_advance_width: u16,
}

struct GothicAuditRow {
    gid: u32,
    ref_name: String,
    kage_name: String,
    match_kind: String,
    cp_str: String,
    unicode_block: String,
    is_ivs: bool,
    is_kana: bool,
    ref_advance_width: u16,
    stroke_count: usize,
    ref_count: usize,
    missing_ref_count: usize,
    truncated_depth: bool,
    used_99_stretch: bool,
    used_99_opt_stretch: bool,
    used_box_transform: bool,
    has_oob_coords: bool,
    eval: GothicGlyphEval,
    best_dx_kage: f64,
    best_dy_kage: f64,
    best_scale: f64,
    gen_bbox: [f64; 4],
    ref_bbox: [f64; 4],
    naturalness_p0: u16,
    naturalness_p1: u16,
    naturalness_score: f64,
}

enum GothicOutcome {
    RefEmpty,
    Evaluated(Box<GothicAuditRow>),
}

fn collect_gothic_audit_targets<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
) -> (Vec<GothicAuditTarget>, GothicCoverageSummary) {
    let rev_post = ref_font.reverse_post_names();
    let mut by_gid: BTreeMap<u32, GidReach> = BTreeMap::new();

    let mut cmap_cps = 0usize;
    for (ch, gid) in ref_font.codepoint_mappings() {
        cmap_cps += 1;
        by_gid
            .entry(gid.to_u32())
            .or_insert_with(|| GidReach {
                base_cps: Vec::new(),
                ivs_pairs: Vec::new(),
            })
            .base_cps
            .push(ch);
    }

    let mut ivs_mappings = 0usize;
    for (&base, variants) in ref_font.ivs_entries() {
        for &(vs, gid) in variants {
            ivs_mappings += 1;
            by_gid
                .entry(gid.to_u32())
                .or_insert_with(|| GidReach {
                    base_cps: Vec::new(),
                    ivs_pairs: Vec::new(),
                })
                .ivs_pairs
                .push((base, vs));
        }
    }

    let distinct_reachable_gids = by_gid.len();
    let mut targets = Vec::new();
    let mut match_kind_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut unmatched = 0usize;

    for (gid_u32, mut reach) in by_gid {
        reach.base_cps.sort_unstable();
        reach.base_cps.dedup();
        reach.ivs_pairs.sort_unstable();
        reach.ivs_pairs.dedup();

        let gid = GlyphId::new(gid_u32);
        let post_nm = rev_post.get(&gid).cloned().unwrap_or_default();

        let resolved = reach
            .base_cps
            .iter()
            .find_map(|&cp| {
                let kname = resolve_jp_kage_name(store, cp)?;
                let kind = if kname.ends_with("-j") {
                    "jp_j"
                } else {
                    "jp_base"
                };
                Some((
                    kname,
                    kind,
                    format!("U+{:04X}", cp as u32),
                    classify_block(cp).to_string(),
                    false,
                    is_kana_char(cp),
                    cp.to_string(),
                ))
            })
            .or_else(|| {
                reach.ivs_pairs.iter().find_map(|&(b, vs)| {
                    let kname = format!("u{:04x}-u{:04x}", b as u32, vs as u32);
                    store.get(&kname)?;
                    Some((
                        kname,
                        "ivs",
                        format!("U+{:04X}_U+{:04X}", b as u32, vs as u32),
                        classify_block(b).to_string(),
                        true,
                        is_kana_char(b),
                        b.to_string(),
                    ))
                })
            });

        if let Some((kage_name, kind, cp_str, unicode_block, is_ivs, is_kana, _label)) = resolved {
            *match_kind_counts.entry(kind.to_string()).or_insert(0) += 1;
            targets.push(GothicAuditTarget {
                gid,
                ref_name: if post_nm.is_empty() {
                    format!("gid{gid_u32}")
                } else {
                    post_nm
                },
                kage_name,
                match_kind: kind.to_string(),
                cp_str,
                unicode_block,
                is_ivs,
                is_kana,
                ref_advance_width: ref_font.advance_width(gid),
            });
        } else {
            unmatched += 1;
            *match_kind_counts
                .entry("unmatched".to_string())
                .or_insert(0) += 1;
        }
    }

    let summary = GothicCoverageSummary {
        source: "NotoSansCJKjp".to_string(),
        cmap_cps,
        ivs_mappings,
        distinct_reachable_gids,
        matched_total: targets.len(),
        evaluated: 0,
        ref_empty: 0,
        kage_empty: 0,
        with_missing_refs: 0,
        unmatched,
        match_kind_counts,
    };
    (targets, summary)
}

fn evaluate_gothic_audit_target<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    target: &GothicAuditTarget,
    opts: &GothicRenderOptions,
) -> Result<GothicOutcome, EvalError> {
    let ref_path = ref_font.extract_kage_outline(target.gid)?;
    if ref_path.elements().is_empty() {
        return Ok(GothicOutcome::RefEmpty);
    }
    let exp = expand_glyph(store, &target.kage_name, opts.max_depth);
    let ref_128 = rasterize_kage_path(&ref_path, 128);
    let ref_24 = rasterize_kage_path(&ref_path, 24);
    let (ink_ref, cx_r, cy_r, bw_r, bh_r, ref_bbox) = mask_geometry_kage(&ref_128, 128);
    let (cr_128, _) = count_enclosed_counters(&ref_128, 128);
    let (cr_24, _) = count_enclosed_counters(&ref_24, 24);

    if exp.strokes.is_empty() {
        let eval = GothicGlyphEval {
            id: target.kage_name.clone(),
            ref_name: target.ref_name.clone(),
            stratum: target.unicode_block.clone(),
            split: target.match_kind.clone(),
            label: target.cp_str.clone(),
            stroke_count: 0,
            is_kana: target.is_kana,
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            iou: 0.0,
            soft_iou: 0.0,
            aligned_iou: 0.0,
            chamfer_px: 128.0,
            hausdorff95_px: 128.0,
            ssim: 0.0,
            ink_gen: 0.0,
            ink_ref,
            ink_diff: -ink_ref,
            centroid_dx: 100.0 - cx_r,
            centroid_dy: 100.0 - cy_r,
            bbox_dw: -bw_r,
            bbox_dh: -bh_r,
            counters_gen_128: 0,
            counters_ref_128: cr_128,
            counters_gen_24: 0,
            counters_ref_24: cr_24,
            counter_preservation: if cr_128 == 0 && cr_24 == 0 { 1.0 } else { 0.0 },
            gap_cause: GapCause::KageStructure,
        };
        return Ok(GothicOutcome::Evaluated(Box::new(GothicAuditRow {
            gid: target.gid.to_u32(),
            ref_name: target.ref_name.clone(),
            kage_name: target.kage_name.clone(),
            match_kind: target.match_kind.clone(),
            cp_str: target.cp_str.clone(),
            unicode_block: target.unicode_block.clone(),
            is_ivs: target.is_ivs,
            is_kana: target.is_kana,
            ref_advance_width: target.ref_advance_width,
            stroke_count: 0,
            ref_count: exp.ref_count,
            missing_ref_count: exp.missing_refs.len(),
            truncated_depth: exp.truncated_depth,
            used_99_stretch: exp.used_99_stretch,
            used_99_opt_stretch: exp.used_99_opt_stretch,
            used_box_transform: exp.used_box_transform,
            has_oob_coords: false,
            eval,
            best_dx_kage: 0.0,
            best_dy_kage: 0.0,
            best_scale: 1.0,
            gen_bbox: [0.0; 4],
            ref_bbox,
            naturalness_p0: 0,
            naturalness_p1: 0,
            naturalness_score: 1.0,
        })));
    }

    let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
    let has_oob_coords = has_oob(&exp.strokes);
    let gen_path = render_gothic_strokes(&exp.strokes, opts).unwrap_or_default();
    let gen_128 = rasterize_kage_path(&gen_path, 128);
    let gen_24 = rasterize_kage_path(&gen_path, 24);

    let (iou, soft_iou) = compute_ious(&gen_128, &ref_128);
    let (chamfer_px, hausdorff95_px) = chamfer_and_hausdorff95(&gen_128, &ref_128, 128);
    let ssim = compute_ssim(&gen_128, &ref_128, 128);
    let (ink_gen, cx_g, cy_g, bw_g, bh_g, gen_bbox) = mask_geometry_kage(&gen_128, 128);
    let ink_diff = ink_gen - ink_ref;

    let (cg_128, _) = count_enclosed_counters(&gen_128, 128);
    let (cg_24, _) = count_enclosed_counters(&gen_24, 24);
    let pres_128 = if cr_128 > 0 {
        (cg_128.min(cr_128) as f64) / (cr_128 as f64)
    } else {
        1.0
    };
    let pres_24 = if cr_24 > 0 {
        (cg_24.min(cr_24) as f64) / (cr_24 as f64)
    } else {
        1.0
    };
    let counter_preservation = 0.6 * pres_128 + 0.4 * pres_24;
    let (aligned_iou, best_dx_kage, best_dy_kage, best_scale) =
        fast_aligned_iou_64(&gen_128, &ref_128, iou);
    let gap_cause = classify_gap_cause(iou, aligned_iou, chamfer_px, ink_diff);

    let eval = GothicGlyphEval {
        id: target.kage_name.clone(),
        ref_name: target.ref_name.clone(),
        stratum: target.unicode_block.clone(),
        split: target.match_kind.clone(),
        label: target.cp_str.clone(),
        stroke_count: exp.strokes.len(),
        is_kana: target.is_kana,
        has_quad,
        has_bend_otsu,
        has_cubic,
        has_vert_sweep,
        iou,
        soft_iou,
        aligned_iou,
        chamfer_px,
        hausdorff95_px,
        ssim,
        ink_gen,
        ink_ref,
        ink_diff,
        centroid_dx: cx_g - cx_r,
        centroid_dy: cy_g - cy_r,
        bbox_dw: bw_g - bw_r,
        bbox_dh: bh_g - bh_r,
        counters_gen_128: cg_128,
        counters_ref_128: cr_128,
        counters_gen_24: cg_24,
        counters_ref_24: cr_24,
        counter_preservation,
        gap_cause,
    };

    let nat = moji_kage_format::analyze_expanded_strokes(&exp.strokes, exp.ref_count, false).summary;

    Ok(GothicOutcome::Evaluated(Box::new(GothicAuditRow {
        gid: target.gid.to_u32(),
        ref_name: target.ref_name.clone(),
        kage_name: target.kage_name.clone(),
        match_kind: target.match_kind.clone(),
        cp_str: target.cp_str.clone(),
        unicode_block: target.unicode_block.clone(),
        is_ivs: target.is_ivs,
        is_kana: target.is_kana,
        ref_advance_width: target.ref_advance_width,
        stroke_count: exp.strokes.len(),
        ref_count: exp.ref_count,
        missing_ref_count: exp.missing_refs.len(),
        truncated_depth: exp.truncated_depth,
        used_99_stretch: exp.used_99_stretch,
        used_99_opt_stretch: exp.used_99_opt_stretch,
        used_box_transform: exp.used_box_transform,
        has_oob_coords,
        eval,
        best_dx_kage,
        best_dy_kage,
        best_scale,
        gen_bbox,
        ref_bbox,
        naturalness_p0: nat.p0_count.min(u16::MAX as usize) as u16,
        naturalness_p1: nat.p1_count.min(u16::MAX as usize) as u16,
        naturalness_score: f64::from(nat.naturalness_score),
    })))
}

fn path_has_finite_nonempty_bounds(path: &BezPath) -> bool {
    if path.elements().is_empty() {
        return false;
    }
    let bbox = path.bounding_box();
    bbox.x0.is_finite()
        && bbox.y0.is_finite()
        && bbox.x1.is_finite()
        && bbox.y1.is_finite()
        && (bbox.width() > 0.0 || bbox.height() > 0.0)
}

fn write_tier1_sheet<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    opts: &GothicRenderOptions,
    out_dir: &Path,
    filename: &str,
    title: &str,
    selected: &[&GothicAuditRow],
) -> Result<(), EvalError> {
    let mut bufs = Vec::with_capacity(selected.len());
    for row in selected {
        let exp = expand_glyph(store, &row.kage_name, opts.max_depth);
        let gen_path = if exp.strokes.is_empty() {
            BezPath::new()
        } else {
            render_gothic_strokes(&exp.strokes, opts).unwrap_or_default()
        };
        let ref_path = ref_font.extract_kage_outline(GlyphId::new(row.gid))?;
        let g128 = rasterize_kage_path(&gen_path, 128);
        let r128 = rasterize_kage_path(&ref_path, 128);
        let g24 = rasterize_kage_path(&gen_path, 24);
        let r24 = rasterize_kage_path(&ref_path, 24);
        let label = format!(
            "{} ({})\nIOU={:.3} ALN={:.3}\n{}",
            row.kage_name,
            row.cp_str,
            row.eval.iou,
            row.eval.aligned_iou,
            row.eval.gap_cause.as_str()
        );
        bufs.push((label, g128, r128, g24, r24));
    }
    let sheet_rows: Vec<ContactSheetRow<'_>> = bufs
        .iter()
        .map(|(label, g128, r128, g24, r24)| ContactSheetRow {
            label: label.as_str(),
            gen_128: g128.as_slice(),
            ref_128: r128.as_slice(),
            gen_24: g24.as_slice(),
            ref_24: r24.as_slice(),
        })
        .collect();
    let (w, h, rgba) = render_contact_sheet(&sheet_rows, title);
    write_png_rgba(&out_dir.join(filename), w, h, &rgba)
}

/// Run the 2-tier Gothic audit:
/// - Tier 1: Full reference fit/gap audit across all codepoints/IVS in `ref_font` (Noto Sans CJK JP).
/// - Tier 2: Optional intrinsic Gothic structure/density/counter audit across all IPAmj/acgjm glyphs.
pub fn run_gothic_audit<S: GlyphStore + Sync>(
    store: &S,
    ref_font: &RefFont,
    ipamj: Option<&RefFont>,
    acgjm: Option<&RefFont>,
    params: &GothicParams,
    out_dir: &Path,
) -> Result<GothicAuditReport, EvalError> {
    run_gothic_audit_with_catalog(store, ref_font, ipamj, acgjm, params, out_dir, None, None)
}

/// Run the 2-tier Gothic audit while using an optional AI GJ catalog overlay and frozen store.
#[allow(clippy::too_many_arguments)]
pub fn run_gothic_audit_with_catalog<S: GlyphStore + Sync>(
    store: &S,
    ref_font: &RefFont,
    ipamj: Option<&RefFont>,
    acgjm: Option<&RefFont>,
    params: &GothicParams,
    out_dir: &Path,
    ai_match_kinds: Option<&HashMap<String, String>>,
    frozen: Option<&S>,
) -> Result<GothicAuditReport, EvalError> {
    fs::create_dir_all(out_dir)?;

    // Tier 1: Reference font fit/gap audit
    let (targets, mut cov) = collect_gothic_audit_targets(store, ref_font);
    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps: false,
    };

    let outcomes: Vec<Result<GothicOutcome, EvalError>> = targets
        .par_iter()
        .map(|t| evaluate_gothic_audit_target(store, ref_font, t, &opts))
        .collect();

    let mut rows = Vec::with_capacity(targets.len());
    for res in outcomes {
        match res? {
            GothicOutcome::RefEmpty => cov.ref_empty += 1,
            GothicOutcome::Evaluated(row) => {
                if row.stroke_count == 0 {
                    cov.kage_empty += 1;
                }
                if row.missing_ref_count > 0 {
                    cov.with_missing_refs += 1;
                }
                cov.evaluated += 1;
                rows.push(*row);
            }
        }
    }
    rows.sort_by_key(|a| a.gid);

    let mut t1_tsv = BufWriter::new(File::create(out_dir.join("tier1_noto_per_glyph.tsv"))?);
    writeln!(
        t1_tsv,
        "gid\tref_name\tkage_name\tmatch_kind\tcp\tblock\tivs\tkana\tadv_w\tstrokes\tmissing_refs\ttrunc\toob\tiou\tsoft_iou\taligned_iou\tdx\tdy\tscale\tchamfer_px\th95_px\tssim\tink_gen\tink_ref\tink_diff\tcg_128\tcr_128\tcg_24\tcr_24\tcounter_pres\tcause"
    )?;
    for r in &rows {
        let e = &r.eval;
        writeln!(
            t1_tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{:.4}\t{:.4}\t{:.2}\t{:.2}\t{:.2}\t{:.3}\t{:.3}\t{:.4}\t{:.4}\t{:.4}\t{:+.4}\t{}\t{}\t{}\t{}\t{:.3}\t{}",
            r.gid,
            r.ref_name,
            r.kage_name,
            r.match_kind,
            r.cp_str,
            r.unicode_block,
            r.is_ivs,
            r.is_kana,
            r.ref_advance_width,
            r.stroke_count,
            r.missing_ref_count,
            r.truncated_depth,
            r.has_oob_coords,
            e.iou,
            e.soft_iou,
            e.aligned_iou,
            r.best_dx_kage,
            r.best_dy_kage,
            r.best_scale,
            e.chamfer_px,
            e.hausdorff95_px,
            e.ssim,
            e.ink_gen,
            e.ink_ref,
            e.ink_diff,
            e.counters_gen_128,
            e.counters_ref_128,
            e.counters_gen_24,
            e.counters_ref_24,
            e.counter_preservation,
            e.gap_cause.as_str(),
        )?;
    }
    t1_tsv.flush()?;

    let mut tsv = BufWriter::new(File::create(out_dir.join("results.tsv"))?);
    writeln!(
        tsv,
        "source\tgid\tref_name\tkage_name\tmatch_kind\tcp\tunicode_block\tis_ivs\tref_advance_width\tstroke_count\tref_count\tmissing_ref_count\ttruncated_depth\tused_99_stretch\tused_99_opt_stretch\tused_box_transform\thas_quad\thas_bend_otsu\thas_cubic\thas_vert_sweep\thas_oob_coords\tiou\tsoft_iou\taligned_iou\tbest_dx_kage\tbest_dy_kage\tbest_scale\tchamfer_px\thausdorff95_px\tssim\tink_gen\tink_ref\tink_diff\tcentroid_dx\tcentroid_dy\tbbox_dw\tbbox_dh\tgen_x0\tgen_y0\tgen_x1\tgen_y1\tref_x0\tref_y0\tref_x1\tref_y1\tcounters_gen_128\tcounters_ref_128\tcounters_gen_24\tcounters_ref_24\tcounter_preservation\tgap_cause\tnaturalness_p0\tnaturalness_p1\tnaturalness_score"
    )?;
    for r in &rows {
        let e = &r.eval;
        writeln!(
            tsv,
            "NotoSansCJKjp\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.5}\t{:.5}\t{:.5}\t{:.2}\t{:.2}\t{:.2}\t{:.3}\t{:.3}\t{:.5}\t{:.5}\t{:.5}\t{:+.5}\t{:+.3}\t{:+.3}\t{:+.4}\t{:+.4}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{}\t{}\t{}\t{}\t{:.4}\t{}\t{}\t{}\t{:.4}",
            r.gid,
            r.ref_name,
            r.kage_name,
            r.match_kind,
            r.cp_str,
            r.unicode_block,
            r.is_ivs as u8,
            r.ref_advance_width,
            r.stroke_count,
            r.ref_count,
            r.missing_ref_count,
            r.truncated_depth as u8,
            r.used_99_stretch as u8,
            r.used_99_opt_stretch as u8,
            r.used_box_transform as u8,
            e.has_quad as u8,
            e.has_bend_otsu as u8,
            e.has_cubic as u8,
            e.has_vert_sweep as u8,
            r.has_oob_coords as u8,
            e.iou,
            e.soft_iou,
            e.aligned_iou,
            r.best_dx_kage,
            r.best_dy_kage,
            r.best_scale,
            e.chamfer_px,
            e.hausdorff95_px,
            e.ssim,
            e.ink_gen,
            e.ink_ref,
            e.ink_diff,
            e.centroid_dx,
            e.centroid_dy,
            e.bbox_dw,
            e.bbox_dh,
            r.gen_bbox[0],
            r.gen_bbox[1],
            r.gen_bbox[2],
            r.gen_bbox[3],
            r.ref_bbox[0],
            r.ref_bbox[1],
            r.ref_bbox[2],
            r.ref_bbox[3],
            e.counters_gen_128,
            e.counters_ref_128,
            e.counters_gen_24,
            e.counters_ref_24,
            e.counter_preservation,
            e.gap_cause.as_str(),
            r.naturalness_p0,
            r.naturalness_p1,
            r.naturalness_score,
        )?;
    }
    tsv.flush()?;

    let is_clean = |r: &GothicAuditRow| {
        r.stroke_count > 0 && r.missing_ref_count == 0 && !r.truncated_depth && !r.has_oob_coords
    };
    let is_kanji_block =
        |b: &str| matches!(b, "CJK_URO" | "CJK_ExtA" | "CJK_Compat" | "CJK_SIP_TIP");
    let fullwidth_min_adv = (ref_font.units_per_em() * 0.75) as u16;
    let tier1_overall = summarize_gothic(rows.iter().filter(|r| is_clean(r)).map(|r| &r.eval));
    let tier1_fullwidth_all = summarize_gothic(
        rows.iter()
            .filter(|r| {
                is_clean(r)
                    && r.unicode_block != "ASCII"
                    && r.ref_advance_width >= fullwidth_min_adv
            })
            .map(|r| &r.eval),
    );
    let tier1_kanji = summarize_gothic(
        rows.iter()
            .filter(|r| {
                is_clean(r)
                    && is_kanji_block(&r.unicode_block)
                    && r.ref_advance_width >= fullwidth_min_adv
            })
            .map(|r| &r.eval),
    );
    let tier1_kana = summarize_gothic(
        rows.iter()
            .filter(|r| is_clean(r) && r.is_kana && r.ref_advance_width >= fullwidth_min_adv)
            .map(|r| &r.eval),
    );
    let tier1_high_density = summarize_gothic(
        rows.iter()
            .filter(|r| {
                is_clean(r) && r.stroke_count >= 13 && r.ref_advance_width >= fullwidth_min_adv
            })
            .map(|r| &r.eval),
    );
    let tier1_nonkanji = summarize_gothic(
        rows.iter()
            .filter(|r| is_clean(r) && !is_kanji_block(&r.unicode_block) && !r.is_kana)
            .map(|r| &r.eval),
    );

    let mut worst_kanji: Vec<&GothicAuditRow> = rows
        .iter()
        .filter(|r| {
            is_clean(r)
                && is_kanji_block(&r.unicode_block)
                && r.ref_advance_width >= fullwidth_min_adv
        })
        .collect();
    worst_kanji.sort_by(|a, b| a.eval.iou.total_cmp(&b.eval.iou));
    worst_kanji.truncate(20);
    write_tier1_sheet(
        store,
        ref_font,
        &opts,
        out_dir,
        "contact_worst_noto_kanji.png",
        "WORST NOTO SANS CJK JP KANJI (BY IOU)",
        &worst_kanji,
    )?;

    let mut worst_kana: Vec<&GothicAuditRow> = rows
        .iter()
        .filter(|r| is_clean(r) && r.is_kana && r.ref_advance_width >= fullwidth_min_adv)
        .collect();
    worst_kana.sort_by(|a, b| a.eval.iou.total_cmp(&b.eval.iou));
    worst_kana.truncate(20);
    write_tier1_sheet(
        store,
        ref_font,
        &opts,
        out_dir,
        "contact_worst_noto_kana.png",
        "WORST NOTO SANS CJK JP KANA (BY IOU)",
        &worst_kana,
    )?;

    let mut worst_aligned: Vec<&GothicAuditRow> = rows
        .iter()
        .filter(|r| {
            is_clean(r) && r.unicode_block != "ASCII" && r.ref_advance_width >= fullwidth_min_adv
        })
        .collect();
    worst_aligned.sort_by(|a, b| a.eval.aligned_iou.total_cmp(&b.eval.aligned_iou));
    worst_aligned.truncate(20);
    write_tier1_sheet(
        store,
        ref_font,
        &opts,
        out_dir,
        "contact_worst_noto_low_aligned.png",
        "WORST NOTO SANS CJK JP (BY ALIGNED IOU)",
        &worst_aligned,
    )?;

    // Tier 2: Optional intrinsic MJ/GJ Gothic structural, density & counter audit
    let mut tier2_targets: Vec<AuditTarget> = Vec::new();
    if let Some(ip) = ipamj {
        let (t, _) = collect_font_targets(store, ip, SourceSet::Ipamj, None);
        tier2_targets.extend(t);
    }
    if let Some(gj) = acgjm {
        let (t, _) = collect_font_targets(store, gj, SourceSet::Acgjm, ai_match_kinds);
        tier2_targets.extend(t);
    }

    let tier2_intrinsic = if !tier2_targets.is_empty() {
        struct IntrinsicRow {
            source: &'static str,
            gid: u32,
            kage_name: String,
            match_kind: String,
            cp_str: String,
            unicode_block: String,
            stroke_count: usize,
            missing_refs: usize,
            truncated_depth: bool,
            has_oob: bool,
            valid_path: bool,
            ink_gen: f64,
            cg_128: usize,
            cg_24: usize,
            cr_128: Option<usize>,
        }

        let i_rows: Vec<IntrinsicRow> = tier2_targets
            .par_iter()
            .map(|t| {
                let is_ai = t.match_kind.starts_with("ai_jgj_");
                let effective_store = if is_ai {
                    frozen.unwrap_or(store)
                } else {
                    store
                };
                let exp = expand_glyph(effective_store, &t.kage_name, opts.max_depth);
                let src = match t.source {
                    SourceSet::Ipamj => "IPAmj",
                    SourceSet::Acgjm => "acgjm",
                };
                let cr_128 = if is_ai {
                    acgjm
                        .and_then(|gj| gj.extract_kage_outline(t.gid).ok())
                        .and_then(|ref_path| {
                            if ref_path.elements().is_empty() {
                                None
                            } else {
                                let r128 = rasterize_kage_path(&ref_path, 128);
                                Some(count_enclosed_counters(&r128, 128).0)
                            }
                        })
                } else {
                    None
                };
                if exp.strokes.is_empty() {
                    return IntrinsicRow {
                        source: src,
                        gid: t.gid.to_u32(),
                        kage_name: t.kage_name.clone(),
                        match_kind: t.match_kind.clone(),
                        cp_str: t.cp_str.clone(),
                        unicode_block: t.unicode_block.clone(),
                        stroke_count: 0,
                        missing_refs: exp.missing_refs.len(),
                        truncated_depth: exp.truncated_depth,
                        has_oob: false,
                        valid_path: false,
                        ink_gen: 0.0,
                        cg_128: 0,
                        cg_24: 0,
                        cr_128,
                    };
                }
                let oob = has_oob(&exp.strokes);
                let (valid_path, g128, g24) = if is_ai {
                    if let (Some(m128), Some(m24)) = (
                        catalog_gothic_mask(effective_store, &t.kage_name, *params, 128),
                        catalog_gothic_mask(effective_store, &t.kage_name, *params, 24),
                    ) {
                        let non_empty = m128.iter().any(|&v| v >= 20);
                        (non_empty, m128, m24)
                    } else {
                        let path = render_gothic_strokes(&exp.strokes, &opts).unwrap_or_default();
                        (
                            path_has_finite_nonempty_bounds(&path),
                            rasterize_kage_path(&path, 128),
                            rasterize_kage_path(&path, 24),
                        )
                    }
                } else {
                    let path = render_gothic_strokes(&exp.strokes, &opts).unwrap_or_default();
                    (
                        path_has_finite_nonempty_bounds(&path),
                        rasterize_kage_path(&path, 128),
                        rasterize_kage_path(&path, 24),
                    )
                };
                let ink_gen = mask_ink_fraction(&g128);
                let (cg_128, _) = count_enclosed_counters(&g128, 128);
                let (cg_24, _) = count_enclosed_counters(&g24, 24);
                IntrinsicRow {
                    source: src,
                    gid: t.gid.to_u32(),
                    kage_name: t.kage_name.clone(),
                    match_kind: t.match_kind.clone(),
                    cp_str: t.cp_str.clone(),
                    unicode_block: t.unicode_block.clone(),
                    stroke_count: exp.strokes.len(),
                    missing_refs: exp.missing_refs.len(),
                    truncated_depth: exp.truncated_depth,
                    has_oob: oob,
                    valid_path,
                    ink_gen,
                    cg_128,
                    cg_24,
                    cr_128,
                }
            })
            .collect();

        let mut t2_tsv = BufWriter::new(File::create(out_dir.join("tier2_mj_gj_intrinsic.tsv"))?);
        writeln!(
            t2_tsv,
            "source\tkage_name\tmatch_kind\tcp\tblock\tstrokes\tmissing_refs\ttrunc\toob\tvalid_path\tink_gen\tcg_128\tcg_24"
        )?;
        for r in &i_rows {
            writeln!(
                t2_tsv,
                "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{}\t{}",
                r.source,
                r.kage_name,
                r.match_kind,
                r.cp_str,
                r.unicode_block,
                r.stroke_count,
                r.missing_refs,
                r.truncated_depth,
                r.has_oob,
                r.valid_path,
                r.ink_gen,
                r.cg_128,
                r.cg_24
            )?;
        }
        t2_tsv.flush()?;

        let mut clean_rendered = 0usize;
        let mut kage_empty = 0usize;
        let mut with_missing_refs = 0usize;
        let mut truncated_depth = 0usize;
        let mut with_oob_coords = 0usize;
        let mut non_finite_or_empty_path = 0usize;
        let mut over_dark_count = 0usize;
        let mut clean_inks = Vec::new();
        let mut dense_count = 0usize;
        let mut dense_ink_sum = 0.0;
        let mut counters_128_nonzero = 0usize;
        let mut counters_24_retained = 0usize;

        for r in &i_rows {
            if r.stroke_count == 0 {
                kage_empty += 1;
                continue;
            }
            if r.missing_refs > 0 {
                with_missing_refs += 1;
            }
            if r.truncated_depth {
                truncated_depth += 1;
            }
            if r.has_oob {
                with_oob_coords += 1;
            }
            if !r.valid_path {
                non_finite_or_empty_path += 1;
            }
            if r.missing_refs == 0 && !r.truncated_depth && !r.has_oob && r.valid_path {
                clean_rendered += 1;
                clean_inks.push(r.ink_gen);
                if r.ink_gen > 0.55 {
                    over_dark_count += 1;
                }
                if r.stroke_count >= 13 {
                    dense_count += 1;
                    dense_ink_sum += r.ink_gen;
                }
                if r.cg_128 > 0 {
                    counters_128_nonzero += 1;
                    if r.cg_24 > 0 {
                        counters_24_retained += 1;
                    }
                }
            }
        }

        clean_inks.sort_by(f64::total_cmp);
        let mean_ink = if clean_inks.is_empty() {
            0.0
        } else {
            clean_inks.iter().sum::<f64>() / clean_inks.len() as f64
        };
        let p95_ink = clean_inks
            .get(((clean_inks.len().saturating_sub(1)) * 95) / 100)
            .copied()
            .unwrap_or(0.0);
        let max_ink = clean_inks.last().copied().unwrap_or(0.0);
        let dense_mean_ink = if dense_count > 0 {
            dense_ink_sum / dense_count as f64
        } else {
            0.0
        };
        let counter_24_retention_rate = if counters_128_nonzero > 0 {
            counters_24_retained as f64 / counters_128_nonzero as f64
        } else {
            1.0
        };

        let ai_rows: Vec<&IntrinsicRow> = i_rows
            .iter()
            .filter(|r| r.match_kind.starts_with("ai_jgj_"))
            .collect();
        let ai_gj_summary = if !ai_rows.is_empty() {
            let mut ai_clean = 0usize;
            let mut ai_empty = 0usize;
            let mut ai_missing = 0usize;
            let mut ai_oob = 0usize;
            let mut ai_invalid = 0usize;
            let mut ai_over_dark = 0usize;
            let mut ai_inks = Vec::new();
            let mut ai_dense = 0usize;
            let mut ai_dense_sum = 0.0;
            let mut ai_c128 = 0usize;
            let mut ai_c24 = 0usize;
            let mut zero_counter_128_when_ref_nonzero = 0usize;
            let mut counter_loss_ge2_count = 0usize;

            for r in &ai_rows {
                if r.stroke_count == 0 {
                    ai_empty += 1;
                    continue;
                }
                if r.missing_refs > 0 {
                    ai_missing += 1;
                }
                if r.has_oob {
                    ai_oob += 1;
                }
                if !r.valid_path {
                    ai_invalid += 1;
                }
                if r.missing_refs == 0 && !r.truncated_depth && !r.has_oob && r.valid_path {
                    ai_clean += 1;
                    ai_inks.push(r.ink_gen);
                    if r.ink_gen > 0.55 {
                        ai_over_dark += 1;
                    }
                    if r.stroke_count >= 13 {
                        ai_dense += 1;
                        ai_dense_sum += r.ink_gen;
                    }
                    if r.cg_128 > 0 {
                        ai_c128 += 1;
                        if r.cg_24 > 0 {
                            ai_c24 += 1;
                        }
                    }
                    let ref_c = r.cr_128.unwrap_or(0);
                    if ref_c > 0 && r.cg_128 == 0 {
                        zero_counter_128_when_ref_nonzero += 1;
                    }
                    if ref_c.saturating_sub(r.cg_128) >= 2 {
                        counter_loss_ge2_count += 1;
                    }
                }
            }
            ai_inks.sort_by(f64::total_cmp);
            let ai_mean_ink = if ai_inks.is_empty() {
                0.0
            } else {
                ai_inks.iter().sum::<f64>() / ai_inks.len() as f64
            };
            let ai_p95_ink = ai_inks
                .get(((ai_inks.len().saturating_sub(1)) * 95) / 100)
                .copied()
                .unwrap_or(0.0);
            let ai_max_ink = ai_inks.last().copied().unwrap_or(0.0);
            let ai_dense_mean = if ai_dense > 0 {
                ai_dense_sum / ai_dense as f64
            } else {
                0.0
            };
            let ai_c24_rate = if ai_c128 > 0 {
                ai_c24 as f64 / ai_c128 as f64
            } else {
                1.0
            };

            if let Some(gj) = acgjm {
                let mut worst = ai_rows.clone();
                worst.sort_by(|a, b| {
                    let a_bad =
                        !a.valid_path || a.stroke_count == 0 || a.has_oob || a.missing_refs > 0;
                    let b_bad =
                        !b.valid_path || b.stroke_count == 0 || b.has_oob || b.missing_refs > 0;
                    let a_zero = a.cr_128.unwrap_or(0) > 0 && a.cg_128 == 0;
                    let b_zero = b.cr_128.unwrap_or(0) > 0 && b.cg_128 == 0;
                    let a_loss = a.cr_128.unwrap_or(0).saturating_sub(a.cg_128);
                    let b_loss = b.cr_128.unwrap_or(0).saturating_sub(b.cg_128);
                    b_bad
                        .cmp(&a_bad)
                        .then_with(|| b_zero.cmp(&a_zero))
                        .then_with(|| b_loss.cmp(&a_loss))
                        .then_with(|| b.ink_gen.total_cmp(&a.ink_gen))
                        .then_with(|| a.kage_name.cmp(&b.kage_name))
                });
                let effective_store = frozen.unwrap_or(store);
                let mut bufs = Vec::new();
                for r in worst.into_iter().take(24) {
                    let exp = expand_glyph(effective_store, &r.kage_name, opts.max_depth);
                    let (g128, g24) = if let (Some(m128), Some(m24)) = (
                        catalog_gothic_mask(effective_store, &r.kage_name, *params, 128),
                        catalog_gothic_mask(effective_store, &r.kage_name, *params, 24),
                    ) {
                        (m128, m24)
                    } else {
                        let path = render_gothic_strokes(&exp.strokes, &opts).unwrap_or_default();
                        (
                            rasterize_kage_path(&path, 128),
                            rasterize_kage_path(&path, 24),
                        )
                    };
                    let ref_path = gj.extract_kage_outline(GlyphId::new(r.gid))?;
                    let r128 = rasterize_kage_path(&ref_path, 128);
                    let r24 = rasterize_kage_path(&ref_path, 24);
                    let label = format!(
                        "{} ({})\nink={:.3} strk={}\nctr G={} R={}",
                        r.kage_name,
                        r.match_kind,
                        r.ink_gen,
                        r.stroke_count,
                        r.cg_128,
                        r.cr_128.unwrap_or(0)
                    );
                    bufs.push((label, g128, r128, g24, r24));
                }
                let sheet_rows: Vec<ContactSheetRow<'_>> = bufs
                    .iter()
                    .map(|(label, g128, r128, g24, r24)| ContactSheetRow {
                        label: label.as_str(),
                        gen_128: g128.as_slice(),
                        ref_128: r128.as_slice(),
                        gen_24: g24.as_slice(),
                        ref_24: r24.as_slice(),
                    })
                    .collect();
                let (w, h, rgba) =
                    render_contact_sheet(&sheet_rows, "Gothic v4 AI GJ Worst (GOTHIC | ACGJM REF)");
                write_png_rgba(&out_dir.join("contact_gothic_ai_gj_worst.png"), w, h, &rgba)?;
            }

            Some(GothicAiGjIntrinsicSummary {
                total_targets: ai_rows.len(),
                clean_rendered: ai_clean,
                kage_empty: ai_empty,
                with_missing_refs: ai_missing,
                with_oob_coords: ai_oob,
                non_finite_or_empty_path: ai_invalid,
                mean_ink: ai_mean_ink,
                p95_ink: ai_p95_ink,
                max_ink: ai_max_ink,
                over_dark_count: ai_over_dark,
                dense_count: ai_dense,
                dense_mean_ink: ai_dense_mean,
                counters_128_nonzero: ai_c128,
                counters_24_retained: ai_c24,
                counter_24_retention_rate: ai_c24_rate,
                zero_counter_128_when_ref_nonzero,
                counter_loss_ge2_count,
            })
        } else {
            None
        };

        Some(GothicIntrinsicAuditSummary {
            total_targets: i_rows.len(),
            clean_rendered,
            kage_empty,
            with_missing_refs,
            truncated_depth,
            with_oob_coords,
            non_finite_or_empty_path,
            mean_ink,
            p95_ink,
            max_ink,
            over_dark_count,
            dense_count,
            dense_mean_ink,
            counters_128_nonzero,
            counters_24_retained,
            counter_24_retention_rate,
            ai_gj_summary,
        })
    } else {
        None
    };

    fs::write(
        out_dir.join("coverage.json"),
        serde_json::to_string_pretty(&serde_json::json!({
            "noto_sans_cjk_jp": &cov,
        }))?,
    )?;

    let report = GothicAuditReport {
        tier1_coverage: cov,
        tier1_overall,
        tier1_kanji,
        tier1_kana,
        tier1_high_density,
        tier1_nonkanji,
        tier1_fullwidth_all,
        tier2_intrinsic,
    };
    fs::write(
        out_dir.join("summary.json"),
        serde_json::to_string_pretty(&report)?,
    )?;

    Ok(report)
}

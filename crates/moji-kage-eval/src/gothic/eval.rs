use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;

use moji_kage_engine::{GothicParams, GothicRenderOptions, render_gothic_strokes};
use rayon::prelude::*;
use serde::Serialize;

use crate::EvalError;
use crate::metrics::{
    AggregateSummary, IvsPairResult, chamfer_and_hausdorff95, classify_gap_cause,
    coarse_aligned_iou, compute_ious, compute_ssim, count_enclosed_counters, mask_geometry,
};
use crate::raster::{ContactSheetRow, rasterize_kage_path, render_contact_sheet, write_png_rgba};

use super::{GothicCorpus, GothicCorpusEntry, GothicEvalReport, GothicGlyphEval};

pub(super) fn summarize_gothic<'a>(
    items: impl Iterator<Item = &'a GothicGlyphEval>,
) -> AggregateSummary {
    let vec: Vec<&GothicGlyphEval> = items.collect();
    let n = vec.len();
    if n == 0 {
        return AggregateSummary {
            count: 0,
            mean_iou: 0.0,
            median_iou: 0.0,
            p10_iou: 0.0,
            mean_soft_iou: 0.0,
            mean_aligned_iou: 0.0,
            mean_chamfer_px: 0.0,
            mean_hausdorff95_px: 0.0,
            mean_ssim: 0.0,
            mean_abs_ink_diff: 0.0,
            mean_ink_diff: 0.0,
            mean_counter_preservation: 0.0,
            cause_counts: BTreeMap::new(),
        };
    }

    let mut ious: Vec<f64> = vec.iter().map(|g| g.iou).collect();
    ious.sort_by(f64::total_cmp);
    let median_iou = ious[n / 2];
    let p10_iou = ious[n / 10];

    let mut cause_counts = BTreeMap::new();
    for g in &vec {
        *cause_counts
            .entry(g.gap_cause.as_str().to_string())
            .or_insert(0) += 1;
    }

    let nf = n as f64;
    AggregateSummary {
        count: n,
        mean_iou: vec.iter().map(|g| g.iou).sum::<f64>() / nf,
        median_iou,
        p10_iou,
        mean_soft_iou: vec.iter().map(|g| g.soft_iou).sum::<f64>() / nf,
        mean_aligned_iou: vec.iter().map(|g| g.aligned_iou).sum::<f64>() / nf,
        mean_chamfer_px: vec.iter().map(|g| g.chamfer_px).sum::<f64>() / nf,
        mean_hausdorff95_px: vec.iter().map(|g| g.hausdorff95_px).sum::<f64>() / nf,
        mean_ssim: vec.iter().map(|g| g.ssim).sum::<f64>() / nf,
        mean_abs_ink_diff: vec.iter().map(|g| g.ink_diff.abs()).sum::<f64>() / nf,
        mean_ink_diff: vec.iter().map(|g| g.ink_diff).sum::<f64>() / nf,
        mean_counter_preservation: vec.iter().map(|g| g.counter_preservation).sum::<f64>() / nf,
        cause_counts,
    }
}

fn evaluate_gothic_entry_rasters(
    entry: &GothicCorpusEntry,
    gen_128: &[u8],
    ref_128: &[u8],
    gen_24: &[u8],
    ref_24: &[u8],
) -> GothicGlyphEval {
    let (iou, soft_iou) = compute_ious(gen_128, ref_128);
    let (chamfer_px, hausdorff95_px) = chamfer_and_hausdorff95(gen_128, ref_128, 128);
    let ssim = compute_ssim(gen_128, ref_128, 128);
    let (ink_gen, cx_g, cy_g, bw_g, bh_g) = mask_geometry(gen_128, 128);
    let (ink_ref, cx_r, cy_r, bw_r, bh_r) = mask_geometry(ref_128, 128);
    let ink_diff = ink_gen - ink_ref;

    let (cg_128, _) = count_enclosed_counters(gen_128, 128);
    let (cr_128, _) = count_enclosed_counters(ref_128, 128);
    let (cg_24, _) = count_enclosed_counters(gen_24, 24);
    let (cr_24, _) = count_enclosed_counters(ref_24, 24);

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
    let aligned_iou = coarse_aligned_iou(gen_128, ref_128, 128);
    let gap_cause = classify_gap_cause(iou, aligned_iou, chamfer_px, ink_diff);

    GothicGlyphEval {
        id: entry.id.clone(),
        ref_name: entry.ref_name.clone(),
        stratum: entry.stratum.clone(),
        split: entry.split.clone(),
        label: entry.label.clone(),
        stroke_count: entry.stroke_count,
        is_kana: entry.is_kana,
        has_quad: entry.has_quad,
        has_bend_otsu: entry.has_bend_otsu,
        has_cubic: entry.has_cubic,
        has_vert_sweep: entry.has_vert_sweep,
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
    }
}

/// Evaluate all entries and IVS pairs in `corpus` using Gothic `params`.
pub fn evaluate_gothic_corpus(
    corpus: &GothicCorpus,
    params: &GothicParams,
    remove_overlaps: bool,
) -> GothicEvalReport {
    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps,
    };

    let items: Vec<GothicGlyphEval> = corpus
        .entries
        .par_iter()
        .map(|entry| {
            let gen_path = render_gothic_strokes(&entry.strokes, &opts).unwrap_or_default();
            let gen_128 = rasterize_kage_path(&gen_path, 128);
            let gen_24 = rasterize_kage_path(&gen_path, 24);
            evaluate_gothic_entry_rasters(entry, &gen_128, &entry.ref_128, &gen_24, &entry.ref_24)
        })
        .collect();

    let ivs_pairs: Vec<IvsPairResult> = corpus
        .ivs_pairs
        .par_iter()
        .map(|pair| {
            let pa = render_gothic_strokes(&pair.strokes_a, &opts).unwrap_or_default();
            let pb = render_gothic_strokes(&pair.strokes_b, &opts).unwrap_or_default();
            let ga = rasterize_kage_path(&pa, 128);
            let gb = rasterize_kage_path(&pb, 128);
            let (gen_iou, _) = compute_ious(&ga, &gb);
            let (ref_iou, _) = compute_ious(&pair.ref_a_128, &pair.ref_b_128);
            let gen_diff = 1.0 - gen_iou;
            let ref_diff = 1.0 - ref_iou;
            let preserved = gen_diff > 0.01 && (ref_diff < 0.02 || gen_diff >= ref_diff * 0.35);
            IvsPairResult {
                base_char: pair.base_char.clone(),
                glyph_a: pair.glyph_a.clone(),
                glyph_b: pair.glyph_b.clone(),
                ref_diff,
                gen_diff,
                preserved,
            }
        })
        .collect();

    let ivs_preservation_rate = if ivs_pairs.is_empty() {
        1.0
    } else {
        ivs_pairs.iter().filter(|p| p.preserved).count() as f64 / ivs_pairs.len() as f64
    };

    let mut by_bucket = BTreeMap::new();
    by_bucket.insert(
        "kana".into(),
        summarize_gothic(items.iter().filter(|g| g.is_kana)),
    );
    by_bucket.insert(
        "kanji".into(),
        summarize_gothic(items.iter().filter(|g| !g.is_kana)),
    );
    by_bucket.insert(
        "straight_only".into(),
        summarize_gothic(
            items
                .iter()
                .filter(|g| !g.has_quad && !g.has_bend_otsu && !g.has_cubic && !g.has_vert_sweep),
        ),
    );
    by_bucket.insert(
        "has_quad".into(),
        summarize_gothic(items.iter().filter(|g| g.has_quad)),
    );
    by_bucket.insert(
        "has_bend_otsu".into(),
        summarize_gothic(items.iter().filter(|g| g.has_bend_otsu)),
    );
    by_bucket.insert(
        "has_cubic".into(),
        summarize_gothic(items.iter().filter(|g| g.has_cubic)),
    );
    by_bucket.insert(
        "has_vert_sweep".into(),
        summarize_gothic(items.iter().filter(|g| g.has_vert_sweep)),
    );
    by_bucket.insert(
        "low_density".into(),
        summarize_gothic(items.iter().filter(|g| g.stroke_count <= 5)),
    );
    by_bucket.insert(
        "mid_density".into(),
        summarize_gothic(items.iter().filter(|g| (6..=12).contains(&g.stroke_count))),
    );
    by_bucket.insert(
        "high_density".into(),
        summarize_gothic(items.iter().filter(|g| g.stroke_count >= 13)),
    );

    GothicEvalReport {
        overall: summarize_gothic(items.iter()),
        tuning: summarize_gothic(items.iter().filter(|g| g.split == "tuning")),
        holdout: summarize_gothic(items.iter().filter(|g| g.split == "holdout")),
        specimens: summarize_gothic(items.iter().filter(|g| g.split == "specimen")),
        kana: summarize_gothic(items.iter().filter(|g| g.is_kana)),
        kana_tuning: summarize_gothic(items.iter().filter(|g| g.split == "tuning" && g.is_kana)),
        kana_holdout: summarize_gothic(items.iter().filter(|g| g.split == "holdout" && g.is_kana)),
        kanji_tuning: summarize_gothic(items.iter().filter(|g| g.split == "tuning" && !g.is_kana)),
        kanji_holdout: summarize_gothic(
            items.iter().filter(|g| g.split == "holdout" && !g.is_kana),
        ),
        by_bucket,
        ivs_pairs,
        ivs_preservation_rate,
        items,
    }
}

/// Write `metrics.json`, `per_glyph.tsv`, `specimens.png`, and `worst.png` for a Gothic evaluation.
pub fn write_gothic_eval_outputs(
    out_dir: &Path,
    corpus: &GothicCorpus,
    report: &GothicEvalReport,
    params: &GothicParams,
    remove_overlaps: bool,
    title: &str,
) -> Result<(), EvalError> {
    fs::create_dir_all(out_dir)?;

    #[derive(Serialize)]
    struct SummaryJson<'a> {
        title: &'a str,
        params: &'a GothicParams,
        overall: &'a AggregateSummary,
        tuning: &'a AggregateSummary,
        holdout: &'a AggregateSummary,
        specimens: &'a AggregateSummary,
        kana: &'a AggregateSummary,
        kana_tuning: &'a AggregateSummary,
        kana_holdout: &'a AggregateSummary,
        kanji_tuning: &'a AggregateSummary,
        kanji_holdout: &'a AggregateSummary,
        by_bucket: &'a BTreeMap<String, AggregateSummary>,
        ivs_preservation_rate: f64,
        ivs_pairs: &'a [IvsPairResult],
    }

    let summary_json = SummaryJson {
        title,
        params,
        overall: &report.overall,
        tuning: &report.tuning,
        holdout: &report.holdout,
        specimens: &report.specimens,
        kana: &report.kana,
        kana_tuning: &report.kana_tuning,
        kana_holdout: &report.kana_holdout,
        kanji_tuning: &report.kanji_tuning,
        kanji_holdout: &report.kanji_holdout,
        by_bucket: &report.by_bucket,
        ivs_preservation_rate: report.ivs_preservation_rate,
        ivs_pairs: &report.ivs_pairs,
    };
    fs::write(
        out_dir.join("metrics.json"),
        serde_json::to_string_pretty(&summary_json)?,
    )?;

    let mut tsv = BufWriter::new(File::create(out_dir.join("per_glyph.tsv"))?);
    writeln!(
        tsv,
        "id\tref_name\tstratum\tsplit\tlabel\tstrokes\tis_kana\tiou\tsoft_iou\taligned_iou\tchamfer_px\th95_px\tssim\tink_gen\tink_ref\tink_diff\tcx_dx\tcy_dy\tbbox_dw\tbbox_dh\tcg_128\tcr_128\tcg_24\tcr_24\tcounter_pres\tcause"
    )?;
    for it in &report.items {
        writeln!(
            tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{:.4}\t{:.4}\t{:.3}\t{:.3}\t{:.4}\t{:.4}\t{:.4}\t{:+.4}\t{:+.2}\t{:+.2}\t{:+.4}\t{:+.4}\t{}\t{}\t{}\t{}\t{:.3}\t{}",
            it.id,
            it.ref_name,
            it.stratum,
            it.split,
            it.label,
            it.stroke_count,
            it.is_kana,
            it.iou,
            it.soft_iou,
            it.aligned_iou,
            it.chamfer_px,
            it.hausdorff95_px,
            it.ssim,
            it.ink_gen,
            it.ink_ref,
            it.ink_diff,
            it.centroid_dx,
            it.centroid_dy,
            it.bbox_dw,
            it.bbox_dh,
            it.counters_gen_128,
            it.counters_ref_128,
            it.counters_gen_24,
            it.counters_ref_24,
            it.counter_preservation,
            it.gap_cause.as_str(),
        )?;
    }
    tsv.flush()?;

    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps,
    };
    let entry_map: BTreeMap<(&str, &str), &GothicCorpusEntry> = corpus
        .entries
        .iter()
        .map(|e| ((e.split.as_str(), e.id.as_str()), e))
        .collect();

    let render_sheet_for = |selected: &[&GothicGlyphEval],
                            filename: &str,
                            sheet_title: &str|
     -> Result<(), EvalError> {
        let mut bufs = Vec::with_capacity(selected.len());
        for ev in selected {
            let Some(entry) = entry_map.get(&(ev.split.as_str(), ev.id.as_str())) else {
                continue;
            };
            let gen_path = render_gothic_strokes(&entry.strokes, &opts).unwrap_or_default();
            let g128 = rasterize_kage_path(&gen_path, 128);
            let g24 = rasterize_kage_path(&gen_path, 24);
            let label = format!(
                "{} ({})\nIOU={:.3} ALN={:.3}\nINK={:+.3} {}",
                ev.id,
                ev.ref_name,
                ev.iou,
                ev.aligned_iou,
                ev.ink_diff,
                ev.gap_cause.as_str()
            );
            bufs.push((
                label,
                g128,
                entry.ref_128.clone(),
                g24,
                entry.ref_24.clone(),
            ));
        }
        let rows: Vec<ContactSheetRow<'_>> = bufs
            .iter()
            .map(|(label, g128, r128, g24, r24)| ContactSheetRow {
                label: label.as_str(),
                gen_128: g128.as_slice(),
                ref_128: r128.as_slice(),
                gen_24: g24.as_slice(),
                ref_24: r24.as_slice(),
            })
            .collect();
        let (w, h, rgba) = render_contact_sheet(&rows, sheet_title);
        write_png_rgba(&out_dir.join(filename), w, h, &rgba)
    };

    let specimens: Vec<&GothicGlyphEval> = report
        .items
        .iter()
        .filter(|g| g.split == "specimen")
        .take(36)
        .collect();
    render_sheet_for(&specimens, "specimens.png", &format!("{title} - SPECIMENS"))?;

    let mut worst: Vec<&GothicGlyphEval> = report
        .items
        .iter()
        .filter(|g| g.split != "specimen")
        .collect();
    worst.sort_by(|a, b| a.iou.total_cmp(&b.iou));
    worst.truncate(24);
    render_sheet_for(&worst, "worst.png", &format!("{title} - WORST 24"))?;

    Ok(())
}

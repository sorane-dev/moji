use std::path::Path;

use moji_kage_engine::{
    GothicParamSpec, GothicParams, GothicRenderOptions, render_gothic_strokes,
};
use moji_kage_format::ExpandedStroke;
use rayon::prelude::*;

use crate::EvalError;
use crate::metrics::{
    RefDistanceField, compute_ious, compute_ssim, count_enclosed_counters,
};
use crate::optimize::{TuneConfig, TuneScope, bounded_pattern_search, sha256_file};
use crate::raster::rasterize_kage_path;

use super::eval::evaluate_gothic_corpus;
use super::{GothicCorpus, GothicTuneProvenance, GothicTuneResult};

struct GothicTuneTarget {
    strokes: Vec<ExpandedStroke>,
    stroke_count: usize,
    is_kana: bool,
    ref_mask: Vec<u8>,
    #[allow(dead_code)]
    ref_field: RefDistanceField,
    ref_ink: f64,
    ref_counters: usize,
}

fn resample_mask(mask_128: &[u8], dst_side: u32) -> Vec<u8> {
    if dst_side == 128 {
        return mask_128.to_vec();
    }
    let dst = dst_side as usize;
    let mut out = vec![0u8; dst * dst];
    for y in 0..dst {
        let y0 = (y * 128) / dst;
        let y1 = (((y + 1) * 128) / dst).max(y0 + 1).min(128);
        for x in 0..dst {
            let x0 = (x * 128) / dst;
            let x1 = (((x + 1) * 128) / dst).max(x0 + 1).min(128);
            let mut sum = 0u32;
            let mut cnt = 0u32;
            for sy in y0..y1 {
                for sx in x0..x1 {
                    sum += u32::from(mask_128[sy * 128 + sx]);
                    cnt += 1;
                }
            }
            out[y * dst + x] = (sum / cnt.max(1)) as u8;
        }
    }
    out
}

pub(super) fn mask_ink_fraction(mask: &[u8]) -> f64 {
    let sum: u64 = mask.iter().map(|&v| u64::from(v)).sum();
    sum as f64 / (mask.len() as f64 * 255.0)
}

fn score_gothic_params(
    targets: &[GothicTuneTarget],
    params: &GothicParams,
    eval_size: u32,
) -> f64 {
    if targets.is_empty() {
        return 0.0;
    }
    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps: false,
    };
    let side = eval_size as usize;

    #[derive(Default)]
    struct Acc {
        iou_sum: f64,
        soft_iou_sum: f64,
        ssim_sum: f64,
        abs_ink_sum: f64,
        ink_diff_sum: f64,
        counter_pres_sum: f64,
        counter_ref_nonzero: usize,
        sparse_ink_diff_sum: f64,
        sparse_abs_ink_sum: f64,
        sparse_count: usize,
        dense_abs_ink_sum: f64,
        dense_over_ink_sq_sum: f64,
        dense_count: usize,
        very_dense_ink_diff_sum: f64,
        very_dense_abs_ink_sum: f64,
        very_dense_count: usize,
        kana_iou_sum: f64,
        kana_soft_iou_sum: f64,
        kana_abs_ink_sum: f64,
        kana_ink_diff_sq_sum: f64,
        kana_count: usize,
    }

    let totals = targets
        .par_iter()
        .map(|t| {
            let path = render_gothic_strokes(&t.strokes, &opts).unwrap_or_default();
            let gen_m = rasterize_kage_path(&path, eval_size);
            let (iou, soft_iou) = compute_ious(&gen_m, &t.ref_mask);
            let ssim = compute_ssim(&gen_m, &t.ref_mask, side);
            let ink_gen = mask_ink_fraction(&gen_m);
            let ink_diff = ink_gen - t.ref_ink;
            let abs_ink = ink_diff.abs();

            let mut a = Acc {
                iou_sum: iou,
                soft_iou_sum: soft_iou,
                ssim_sum: ssim,
                abs_ink_sum: abs_ink,
                ink_diff_sum: ink_diff,
                ..Default::default()
            };

            if t.ref_counters > 0 {
                let (cg, _) = count_enclosed_counters(&gen_m, side);
                a.counter_pres_sum = (cg.min(t.ref_counters) as f64) / (t.ref_counters as f64);
                a.counter_ref_nonzero = 1;
            }
            if !t.is_kana && t.stroke_count <= 9 {
                a.sparse_ink_diff_sum = ink_diff;
                a.sparse_abs_ink_sum = abs_ink;
                a.sparse_count = 1;
            }
            if t.stroke_count >= 13 {
                let over = ink_diff.max(0.0);
                a.dense_abs_ink_sum = abs_ink;
                a.dense_over_ink_sq_sum = over * over;
                a.dense_count = 1;
            }
            if !t.is_kana && t.stroke_count >= 22 {
                a.very_dense_ink_diff_sum = ink_diff;
                a.very_dense_abs_ink_sum = abs_ink;
                a.very_dense_count = 1;
            }
            if t.is_kana {
                a.kana_iou_sum = iou;
                a.kana_soft_iou_sum = soft_iou;
                a.kana_abs_ink_sum = abs_ink;
                a.kana_ink_diff_sq_sum = ink_diff * ink_diff;
                a.kana_count = 1;
            }
            a
        })
        .reduce(Acc::default, |mut acc, x| {
            acc.iou_sum += x.iou_sum;
            acc.soft_iou_sum += x.soft_iou_sum;
            acc.ssim_sum += x.ssim_sum;
            acc.abs_ink_sum += x.abs_ink_sum;
            acc.ink_diff_sum += x.ink_diff_sum;
            acc.counter_pres_sum += x.counter_pres_sum;
            acc.counter_ref_nonzero += x.counter_ref_nonzero;
            acc.sparse_ink_diff_sum += x.sparse_ink_diff_sum;
            acc.sparse_abs_ink_sum += x.sparse_abs_ink_sum;
            acc.sparse_count += x.sparse_count;
            acc.dense_abs_ink_sum += x.dense_abs_ink_sum;
            acc.dense_over_ink_sq_sum += x.dense_over_ink_sq_sum;
            acc.dense_count += x.dense_count;
            acc.very_dense_ink_diff_sum += x.very_dense_ink_diff_sum;
            acc.very_dense_abs_ink_sum += x.very_dense_abs_ink_sum;
            acc.very_dense_count += x.very_dense_count;
            acc.kana_iou_sum += x.kana_iou_sum;
            acc.kana_soft_iou_sum += x.kana_soft_iou_sum;
            acc.kana_abs_ink_sum += x.kana_abs_ink_sum;
            acc.kana_ink_diff_sq_sum += x.kana_ink_diff_sq_sum;
            acc.kana_count += x.kana_count;
            acc
        });

    let nf = targets.len() as f64;
    let mean_iou = totals.iou_sum / nf;
    let mean_soft_iou = totals.soft_iou_sum / nf;
    let mean_ssim = totals.ssim_sum / nf;
    let mean_abs_ink = totals.abs_ink_sum / nf;
    let mean_ink_diff = totals.ink_diff_sum / nf;
    let counter_score = if totals.counter_ref_nonzero > 0 {
        totals.counter_pres_sum / totals.counter_ref_nonzero as f64
    } else {
        1.0
    };
    let sparse_penalty = if totals.sparse_count > 0 {
        let sf = totals.sparse_count as f64;
        1.6 * (totals.sparse_abs_ink_sum / sf) + 2.4 * (totals.sparse_ink_diff_sum / sf).abs()
    } else {
        0.0
    };
    let dense_penalty = if totals.dense_count > 0 {
        let df = totals.dense_count as f64;
        1.8 * (totals.dense_abs_ink_sum / df) + 24.0 * (totals.dense_over_ink_sq_sum / df)
    } else {
        0.0
    };
    let very_dense_penalty = if totals.very_dense_count > 0 {
        let vf = totals.very_dense_count as f64;
        1.8 * (totals.very_dense_abs_ink_sum / vf)
            + 2.6 * (totals.very_dense_ink_diff_sum / vf).abs()
    } else {
        0.0
    };
    let kana_bonus = if totals.kana_count > 0 {
        let kf = totals.kana_count as f64;
        let k_iou = totals.kana_iou_sum / kf;
        let k_soft = totals.kana_soft_iou_sum / kf;
        let k_abs = totals.kana_abs_ink_sum / kf;
        let k_sq = totals.kana_ink_diff_sq_sum / kf;
        0.16 * (0.5 * k_soft + 0.5 * k_iou) - 1.2 * k_abs - 10.0 * k_sq
    } else {
        0.0
    };

    0.45 * mean_soft_iou + 0.35 * mean_iou + 0.18 * mean_ssim + 0.10 * counter_score
        - 0.35 * mean_abs_ink
        - 0.80 * mean_ink_diff.abs()
        + kana_bonus
        - sparse_penalty
        - dense_penalty
        - very_dense_penalty
}

fn scale_gothic_stem_weights(p: &GothicParams, factor: f64) -> GothicParams {
    let mut out = *p;
    out.horiz_half_w = (p.horiz_half_w * factor).clamp(3.0, 9.5);
    out.vert_half_w = (p.vert_half_w * factor).clamp(3.5, 10.5);
    out.curve_half_w = (p.curve_half_w * factor).clamp(3.5, 10.5);
    out
}

const GOTHIC_COUPLED_PAIRS: &[(&str, &str)] = &[
    ("vert_half_w", "density_strength"),
    ("density_strength", "density_global_thresh"),
    ("vert_half_w", "horiz_half_w"),
    ("scale_x", "scale_y"),
    ("hook_left_dx", "hook_left_dy"),
    ("sweep_taper_start", "sweep_taper_exp"),
    ("dot_start_w", "dot_end_w"),
];

/// Coupled pattern search optimization over `GothicParams` using the `tuning` split.
pub fn tune_gothic_params(
    corpus: &GothicCorpus,
    initial: &GothicParams,
    cfg: &TuneConfig,
    dump_path: &Path,
    ref_font_path: &Path,
) -> Result<GothicTuneResult, EvalError> {
    let side = cfg.eval_size as usize;
    let targets: Vec<GothicTuneTarget> = corpus
        .entries
        .iter()
        .filter(|e| e.split == "tuning")
        .map(|e| {
            let ref_mask = resample_mask(&e.ref_128, cfg.eval_size);
            let ref_field = RefDistanceField::from_mask(&ref_mask, side);
            let ref_ink = mask_ink_fraction(&ref_mask);
            let (ref_counters, _) = count_enclosed_counters(&ref_mask, side);
            GothicTuneTarget {
                strokes: e.strokes.clone(),
                stroke_count: e.stroke_count,
                is_kana: e.is_kana,
                ref_mask,
                ref_field,
                ref_ink,
                ref_counters,
            }
        })
        .collect();

    let specs: &[GothicParamSpec] = match cfg.scope {
        TuneScope::Full => GothicParams::tunable_specs(),
        TuneScope::WeightDensity => GothicParams::tunable_weight_density_specs(),
    };

    let scope = cfg.scope;
    let initial_thresh = initial.density_global_thresh;
    let search = bounded_pattern_search(
        initial,
        specs,
        GOTHIC_COUPLED_PAIRS,
        cfg.rounds,
        "gothic tune",
        |cand| score_gothic_params(&targets, cand, cfg.eval_size),
        |current, best_score, round, _step_scale, eval| {
            if round != 0 {
                return false;
            }
            // Coarse coupled density-threshold + global stem scale pre-sweep on round 0
            let mut best_pre: Option<GothicParams> = None;
            match scope {
                TuneScope::Full => {
                    for thresh in [4.5, 6.5, 8.5, 10.5, initial_thresh] {
                        for factor in [0.95, 1.00, 1.05, 1.10, 1.15] {
                            let mut cand = scale_gothic_stem_weights(current, factor);
                            cand.density_global_thresh = thresh;
                            let sc = eval(&cand);
                            if sc > *best_score + 1e-5 {
                                *best_score = sc;
                                best_pre = Some(cand);
                            }
                        }
                    }
                }
                TuneScope::WeightDensity => {
                    for factor in [0.85, 0.90, 0.95, 1.05, 1.10, 1.15] {
                        let cand = scale_gothic_stem_weights(current, factor);
                        let sc = eval(&cand);
                        if sc > *best_score + 1e-5 {
                            *best_score = sc;
                            best_pre = Some(cand);
                        }
                    }
                }
            }
            if let Some(cand) = best_pre {
                *current = cand;
                true
            } else {
                false
            }
        },
        |current, best_score, _round, step_scale, eval| {
            let post_factors = [
                1.0 - 0.015 * step_scale,
                1.0 - 0.0075 * step_scale,
                1.0 + 0.0075 * step_scale,
                1.0 + 0.015 * step_scale,
            ];
            let mut best_post: Option<GothicParams> = None;
            for factor in post_factors {
                let cand = scale_gothic_stem_weights(current, factor);
                let sc = eval(&cand);
                if sc > *best_score + 1e-5 {
                    *best_score = sc;
                    best_post = Some(cand);
                }
            }
            if let Some(cand) = best_post {
                *current = cand;
                true
            } else {
                false
            }
        },
    );

    let before = evaluate_gothic_corpus(corpus, initial, cfg.remove_overlaps);
    let after = evaluate_gothic_corpus(corpus, &search.best, cfg.remove_overlaps);

    let dump_sha256 = sha256_file(dump_path)?;
    let ref_font_sha256 = sha256_file(ref_font_path)?;
    let provenance = GothicTuneProvenance {
        dump_path: dump_path.display().to_string(),
        dump_sha256,
        ref_font_path: ref_font_path.display().to_string(),
        ref_font_sha256,
        tuning_glyphs: before.tuning.count,
        holdout_glyphs: before.holdout.count,
        kana_tuning_glyphs: before.kana_tuning.count,
        kana_holdout_glyphs: before.kana_holdout.count,
        scope: match cfg.scope {
            TuneScope::Full => "full".to_string(),
            TuneScope::WeightDensity => "weight-density".to_string(),
        },
        rounds: cfg.rounds,
        objective_before: search.objective_before,
        objective_after: search.objective_after,
    };

    Ok(GothicTuneResult {
        initial_params: *initial,
        tuned_params: search.best,
        provenance,
        before,
        after,
    })
}

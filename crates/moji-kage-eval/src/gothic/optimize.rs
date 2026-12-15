use std::path::Path;

use moji_kage_engine::{GothicParamSpec, GothicParams, GothicRenderOptions, render_gothic_strokes};
use moji_kage_format::ExpandedStroke;
use rayon::prelude::*;

use crate::EvalError;
use crate::metrics::{
    RefDistanceField, chamfer_with_ref_dt, compute_ious, compute_ssim, count_enclosed_counters,
};
use crate::optimize::{TuneConfig, TuneScope, bounded_pattern_search, sha256_file};
use crate::raster::rasterize_kage_path;

use super::eval::evaluate_gothic_corpus;
use super::{GothicCorpus, GothicTuneProvenance, GothicTuneResult};

struct GothicTuneTarget {
    strokes: Vec<ExpandedStroke>,
    stroke_count: usize,
    is_kana: bool,
    is_hiragana: bool,
    is_katakana: bool,
    ref_mask: Vec<u8>,
    ref_field: RefDistanceField,
    ref_ink: f64,
    ref_counters: usize,
    ref_counters_24: usize,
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

fn score_gothic_params(targets: &[GothicTuneTarget], params: &GothicParams, eval_size: u32) -> f64 {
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
        chamfer_sum: f64,
        abs_ink_sum: f64,
        ink_diff_sum: f64,
        counter_pres_sum: f64,
        counter_ref_nonzero: usize,
        very_sparse_ink_diff_sum: f64,
        very_sparse_abs_ink_sum: f64,
        very_sparse_count: usize,
        mid_light_ink_diff_sum: f64,
        mid_light_abs_ink_sum: f64,
        mid_light_count: usize,
        mid_dense_ink_diff_sum: f64,
        mid_dense_abs_ink_sum: f64,
        mid_dense_count: usize,
        dense_abs_ink_sum: f64,
        dense_over_ink_sq_sum: f64,
        dense_count: usize,
        very_dense_ink_diff_sum: f64,
        very_dense_abs_ink_sum: f64,
        very_dense_count: usize,
        hira_iou_sum: f64,
        hira_soft_iou_sum: f64,
        hira_abs_ink_sum: f64,
        hira_ink_diff_sum: f64,
        hira_count: usize,
        kata_iou_sum: f64,
        kata_soft_iou_sum: f64,
        kata_abs_ink_sum: f64,
        kata_ink_diff_sum: f64,
        kata_count: usize,
    }

    let totals = targets
        .par_iter()
        .map(|t| {
            let path = render_gothic_strokes(&t.strokes, &opts).unwrap_or_default();
            let gen_m = rasterize_kage_path(&path, eval_size);
            let (iou, soft_iou) = compute_ious(&gen_m, &t.ref_mask);
            let ssim = compute_ssim(&gen_m, &t.ref_mask, side);
            let chamfer = chamfer_with_ref_dt(&gen_m, &t.ref_field);
            let ink_gen = mask_ink_fraction(&gen_m);
            let ink_diff = ink_gen - t.ref_ink;
            let abs_ink = ink_diff.abs();

            let mut a = Acc {
                iou_sum: iou,
                soft_iou_sum: soft_iou,
                ssim_sum: ssim,
                chamfer_sum: chamfer,
                abs_ink_sum: abs_ink,
                ink_diff_sum: ink_diff,
                ..Default::default()
            };

            if t.ref_counters > 0 || t.ref_counters_24 > 0 {
                let pres_eval = if t.ref_counters > 0 {
                    let (cg, _) = count_enclosed_counters(&gen_m, side);
                    (cg.min(t.ref_counters) as f64) / (t.ref_counters as f64)
                } else {
                    1.0
                };
                let pres_24 = if t.ref_counters_24 > 0 {
                    let gen_24 = rasterize_kage_path(&path, 24);
                    let (cg24, _) = count_enclosed_counters(&gen_24, 24);
                    (cg24.min(t.ref_counters_24) as f64) / (t.ref_counters_24 as f64)
                } else {
                    1.0
                };
                a.counter_pres_sum = if t.ref_counters > 0 && t.ref_counters_24 > 0 {
                    0.6 * pres_eval + 0.4 * pres_24
                } else if t.ref_counters > 0 {
                    pres_eval
                } else {
                    pres_24
                };
                a.counter_ref_nonzero = 1;
            }
            if !t.is_kana && t.stroke_count <= 5 {
                a.very_sparse_ink_diff_sum = ink_diff;
                a.very_sparse_abs_ink_sum = abs_ink;
                a.very_sparse_count = 1;
            } else if !t.is_kana && (6..=12).contains(&t.stroke_count) {
                a.mid_light_ink_diff_sum = ink_diff;
                a.mid_light_abs_ink_sum = abs_ink;
                a.mid_light_count = 1;
            }
            if !t.is_kana && (14..=24).contains(&t.stroke_count) {
                a.mid_dense_ink_diff_sum = ink_diff;
                a.mid_dense_abs_ink_sum = abs_ink;
                a.mid_dense_count = 1;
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
            if t.is_hiragana {
                a.hira_iou_sum = iou;
                a.hira_soft_iou_sum = soft_iou;
                a.hira_abs_ink_sum = abs_ink;
                a.hira_ink_diff_sum = ink_diff;
                a.hira_count = 1;
            } else if t.is_katakana {
                a.kata_iou_sum = iou;
                a.kata_soft_iou_sum = soft_iou;
                a.kata_abs_ink_sum = abs_ink;
                a.kata_ink_diff_sum = ink_diff;
                a.kata_count = 1;
            }
            a
        })
        .reduce(Acc::default, |mut acc, x| {
            acc.iou_sum += x.iou_sum;
            acc.soft_iou_sum += x.soft_iou_sum;
            acc.ssim_sum += x.ssim_sum;
            acc.chamfer_sum += x.chamfer_sum;
            acc.abs_ink_sum += x.abs_ink_sum;
            acc.ink_diff_sum += x.ink_diff_sum;
            acc.counter_pres_sum += x.counter_pres_sum;
            acc.counter_ref_nonzero += x.counter_ref_nonzero;
            acc.very_sparse_ink_diff_sum += x.very_sparse_ink_diff_sum;
            acc.very_sparse_abs_ink_sum += x.very_sparse_abs_ink_sum;
            acc.very_sparse_count += x.very_sparse_count;
            acc.mid_light_ink_diff_sum += x.mid_light_ink_diff_sum;
            acc.mid_light_abs_ink_sum += x.mid_light_abs_ink_sum;
            acc.mid_light_count += x.mid_light_count;
            acc.mid_dense_ink_diff_sum += x.mid_dense_ink_diff_sum;
            acc.mid_dense_abs_ink_sum += x.mid_dense_abs_ink_sum;
            acc.mid_dense_count += x.mid_dense_count;
            acc.dense_abs_ink_sum += x.dense_abs_ink_sum;
            acc.dense_over_ink_sq_sum += x.dense_over_ink_sq_sum;
            acc.dense_count += x.dense_count;
            acc.very_dense_ink_diff_sum += x.very_dense_ink_diff_sum;
            acc.very_dense_abs_ink_sum += x.very_dense_abs_ink_sum;
            acc.very_dense_count += x.very_dense_count;
            acc.hira_iou_sum += x.hira_iou_sum;
            acc.hira_soft_iou_sum += x.hira_soft_iou_sum;
            acc.hira_abs_ink_sum += x.hira_abs_ink_sum;
            acc.hira_ink_diff_sum += x.hira_ink_diff_sum;
            acc.hira_count += x.hira_count;
            acc.kata_iou_sum += x.kata_iou_sum;
            acc.kata_soft_iou_sum += x.kata_soft_iou_sum;
            acc.kata_abs_ink_sum += x.kata_abs_ink_sum;
            acc.kata_ink_diff_sum += x.kata_ink_diff_sum;
            acc.kata_count += x.kata_count;
            acc
        });

    let nf = targets.len() as f64;
    let mean_iou = totals.iou_sum / nf;
    let mean_soft_iou = totals.soft_iou_sum / nf;
    let mean_ssim = totals.ssim_sum / nf;
    let mean_chamfer = totals.chamfer_sum / nf;
    let mean_abs_ink = totals.abs_ink_sum / nf;
    let mean_ink_diff = totals.ink_diff_sum / nf;
    let counter_score = if totals.counter_ref_nonzero > 0 {
        totals.counter_pres_sum / totals.counter_ref_nonzero as f64
    } else {
        1.0
    };
    let very_sparse_penalty = if totals.very_sparse_count > 0 {
        let sf = totals.very_sparse_count as f64;
        1.6 * (totals.very_sparse_abs_ink_sum / sf)
            + 2.4 * (totals.very_sparse_ink_diff_sum / sf).abs()
    } else {
        0.0
    };
    let mid_light_penalty = if totals.mid_light_count > 0 {
        let mf = totals.mid_light_count as f64;
        1.2 * (totals.mid_light_abs_ink_sum / mf) + 2.0 * (totals.mid_light_ink_diff_sum / mf).abs()
    } else {
        0.0
    };
    let mid_dense_penalty = if totals.mid_dense_count > 0 {
        let mf = totals.mid_dense_count as f64;
        let mb = totals.mid_dense_ink_diff_sum / mf;
        1.2 * (totals.mid_dense_abs_ink_sum / mf) + 28.0 * mb * mb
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
    let hira_bonus = if totals.hira_count > 0 {
        let hf = totals.hira_count as f64;
        let h_iou = totals.hira_iou_sum / hf;
        let h_soft = totals.hira_soft_iou_sum / hf;
        let h_abs = totals.hira_abs_ink_sum / hf;
        let h_bias = totals.hira_ink_diff_sum / hf;
        0.17 * (0.5 * h_soft + 0.5 * h_iou) - 0.35 * h_abs - 5.0 * h_bias * h_bias
    } else {
        0.0
    };
    let kata_bonus = if totals.kata_count > 0 {
        let kf = totals.kata_count as f64;
        let k_iou = totals.kata_iou_sum / kf;
        let k_soft = totals.kata_soft_iou_sum / kf;
        let k_abs = totals.kata_abs_ink_sum / kf;
        let k_bias = totals.kata_ink_diff_sum / kf;
        0.19 * (0.5 * k_soft + 0.5 * k_iou) - 0.35 * k_abs - 6.0 * k_bias * k_bias
    } else {
        0.0
    };

    0.45 * mean_soft_iou + 0.35 * mean_iou + 0.18 * mean_ssim + 0.22 * counter_score
        - 1.4 * (mean_chamfer / f64::from(eval_size))
        - 0.35 * mean_abs_ink
        - 0.80 * mean_ink_diff.abs()
        + hira_bonus
        + kata_bonus
        - very_sparse_penalty
        - mid_light_penalty
        - mid_dense_penalty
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
    ("density_strength", "density_global_tau"),
    ("density_global_thresh", "density_global_tau"),
    ("vert_half_w", "horiz_half_w"),
    ("scale_x", "scale_y"),
    ("offset_x", "offset_y"),
    ("hook_left_dx", "hook_left_dy"),
    ("sweep_taper_start", "sweep_taper_exp"),
    ("dot_start_w", "dot_end_w"),
    ("kana_curve_ratio", "cubic_width_ratio"),
    ("kana_scale_x", "kana_scale_y"),
    ("kana_offset_x", "kana_offset_y"),
    ("kana_voiced_offset_x", "kana_voiced_offset_y"),
    ("kana_short_y_boost", "kana_scale_y"),
    ("kana_ornament_scale", "kana_curve_ratio"),
    ("cursive_kana_offset_x", "cursive_kana_offset_y"),
    ("cursive_kana_scale", "cursive_kana_width_ratio"),
    ("small_kana_scale", "kana_scale_x"),
    ("kana_dakuten_offset_x", "kana_dakuten_offset_y"),
    ("kana_voiced_offset_y", "kana_dakuten_offset_y"),
    ("kana_voiced_offset_x", "kana_dakuten_offset_x"),
    ("small_kana_scale", "small_kana_offset_y"),
    ("kana_offset_y", "small_kana_offset_y"),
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
    let kana_only = cfg.scope == TuneScope::KanaOnly;
    let targets: Vec<GothicTuneTarget> = corpus
        .entries
        .iter()
        .filter(|e| e.split == "tuning" && (!kana_only || e.is_kana))
        .map(|e| {
            let ref_mask = resample_mask(&e.ref_128, cfg.eval_size);
            let ref_field = RefDistanceField::from_mask(&ref_mask, side);
            let ref_ink = mask_ink_fraction(&ref_mask);
            let (ref_counters, _) = count_enclosed_counters(&ref_mask, side);
            let (ref_counters_24, _) = count_enclosed_counters(&e.ref_24, 24);
            let ch_code = e.label.chars().next().map(|c| c as u32);
            let is_hiragana = ch_code.is_some_and(|u| (0x3040..=0x309F).contains(&u));
            let is_katakana = ch_code
                .is_some_and(|u| (0x30A0..=0x30FF).contains(&u) || (0x31F0..=0x31FF).contains(&u));
            GothicTuneTarget {
                strokes: e.strokes.clone(),
                stroke_count: e.stroke_count,
                is_kana: e.is_kana,
                is_hiragana,
                is_katakana,
                ref_mask,
                ref_field,
                ref_ink,
                ref_counters,
                ref_counters_24,
            }
        })
        .collect();

    let specs: &[GothicParamSpec] = match cfg.scope {
        TuneScope::Full => GothicParams::tunable_specs(),
        TuneScope::WeightDensity => GothicParams::tunable_weight_density_specs(),
        TuneScope::KanaBalance => GothicParams::tunable_kana_balance_specs(),
        TuneScope::KanaOnly => GothicParams::tunable_kana_only_specs(),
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
                    for thresh in [3.0, 4.5, 6.5, 8.5, 9.5, initial_thresh] {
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
                TuneScope::KanaBalance | TuneScope::KanaOnly => return false,
            }
            if let Some(cand) = best_pre {
                *current = cand;
                true
            } else {
                false
            }
        },
        |current, best_score, _round, step_scale, eval| {
            if scope == TuneScope::KanaOnly {
                return false;
            }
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
            TuneScope::KanaBalance => "kana-balance".to_string(),
            TuneScope::KanaOnly => "kana-only".to_string(),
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

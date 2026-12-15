use std::fs::File;
use std::io::{BufReader, Read};
use std::path::Path;

use moji_kage_engine::{MinchoParams, ParamSpec, RenderOptions, render_strokes};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::EvalError;
use crate::corpus::{Corpus, CorpusEntry, IvsPair, SourceSet};
use crate::metrics::{
    EvalReport, RefDistanceField, chamfer_with_ref_dt, compute_ious, compute_ssim,
    count_enclosed_counters, evaluate_corpus,
};
use crate::quality::{PreparedRefTopology, resample_mask};
use crate::raster::rasterize_kage_path;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum TuneScope {
    #[default]
    Full,
    WeightDensity,
    KanaBalance,
    KanaOnly,
    MultiObjective,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TuneConfig {
    pub rounds: usize,
    pub eval_size: u32,
    pub remove_overlaps: bool,
    #[serde(default)]
    pub scope: TuneScope,
}

impl Default for TuneConfig {
    fn default() -> Self {
        Self {
            rounds: 4,
            eval_size: 128,
            remove_overlaps: false,
            scope: TuneScope::Full,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TuneProvenance {
    pub dump_path: String,
    pub dump_sha256: String,
    pub ipamj_path: String,
    pub ipamj_sha256: String,
    pub acgjm_path: Option<String>,
    pub acgjm_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scope: Option<String>,
    pub tuning_glyphs: usize,
    pub holdout_glyphs: usize,
    pub rounds: usize,
    pub objective_before: f64,
    pub objective_after: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TuneResult {
    pub initial_params: MinchoParams,
    pub tuned_params: MinchoParams,
    pub provenance: TuneProvenance,
    pub before: EvalReport,
    pub after: EvalReport,
}

#[derive(Debug, Clone, Copy)]
pub struct PatternSearchResult<P> {
    pub best: P,
    pub objective_before: f64,
    pub objective_after: f64,
    pub evaluations: usize,
}

/// Shared bounded pattern search combining coordinate probing, correlated pair diagonals,
/// and round-level Powell/Hooke-Jeeves pattern extrapolation.
#[allow(clippy::too_many_arguments, clippy::type_complexity)]
pub fn bounded_pattern_search<P, F, Pre, Post>(
    initial: &P,
    specs: &[ParamSpec<P>],
    coupled_pairs: &[(&str, &str)],
    rounds: usize,
    label: &str,
    mut evaluate: F,
    mut pre_round: Pre,
    mut post_round: Post,
) -> PatternSearchResult<P>
where
    P: Copy,
    F: FnMut(&P) -> f64,
    Pre: FnMut(&mut P, &mut f64, usize, f64, &mut dyn FnMut(&P) -> f64) -> bool,
    Post: FnMut(&mut P, &mut f64, usize, f64, &mut dyn FnMut(&P) -> f64) -> bool,
{
    let mut current = *initial;
    for spec in specs {
        let v = (spec.get)(&current);
        (spec.set)(&mut current, v);
    }

    let objective_before = evaluate(&current);
    let mut best_score = objective_before;
    let evals = std::cell::Cell::new(1usize);
    let mut eval_counted = |cand: &P| -> f64 {
        evals.set(evals.get() + 1);
        evaluate(cand)
    };

    let pair_indices: Vec<(usize, usize)> = coupled_pairs
        .iter()
        .filter_map(|&(na, nb)| {
            let ia = specs.iter().position(|s| s.name == na)?;
            let ib = specs.iter().position(|s| s.name == nb)?;
            Some((ia, ib))
        })
        .collect();

    let mut step_scale = 1.0_f64;

    for round in 0..rounds {
        let round_start: Vec<f64> = specs.iter().map(|s| (s.get)(&current)).collect();
        let mut improved = pre_round(
            &mut current,
            &mut best_score,
            round,
            step_scale,
            &mut eval_counted,
        );

        // 1. Coordinate search with opportunistic acceleration steps
        for spec in specs {
            let cur_val = (spec.get)(&current);
            let delta = spec.step * step_scale;
            let mut best_cand = None;
            let mut best_dir = 0.0_f64;
            for dir in [-1.0_f64, 1.0_f64] {
                let next_val = (cur_val + dir * delta).clamp(spec.min, spec.max);
                if (next_val - cur_val).abs() < 1e-9 {
                    continue;
                }
                let mut cand = current;
                (spec.set)(&mut cand, next_val);
                let sc = eval_counted(&cand);
                if sc > best_score + 1e-5 {
                    best_score = sc;
                    best_cand = Some(cand);
                    best_dir = dir;
                }
            }
            if let Some(cand) = best_cand {
                current = cand;
                improved = true;
                for _step in 0..3 {
                    let v = (spec.get)(&current);
                    let next_val = (v + best_dir * delta).clamp(spec.min, spec.max);
                    if (next_val - v).abs() < 1e-9 {
                        break;
                    }
                    let mut next_cand = current;
                    (spec.set)(&mut next_cand, next_val);
                    let sc = eval_counted(&next_cand);
                    if sc > best_score + 1e-5 {
                        best_score = sc;
                        current = next_cand;
                    } else {
                        break;
                    }
                }
            }
        }

        // 2. Coupled-pair diagonal search to break axis-aligned ridges
        for &(ia, ib) in &pair_indices {
            let sa = specs[ia];
            let sb = specs[ib];
            let cur_a = (sa.get)(&current);
            let cur_b = (sb.get)(&current);
            let da_mag = sa.step * 0.75 * step_scale;
            let db_mag = sb.step * 0.75 * step_scale;
            let mut best_cand = None;
            let mut best_signs = (0.0_f64, 0.0_f64);

            for (sa_sign, sb_sign) in [(-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0)] {
                let na = (cur_a + sa_sign * da_mag).clamp(sa.min, sa.max);
                let nb = (cur_b + sb_sign * db_mag).clamp(sb.min, sb.max);
                if (na - cur_a).abs() < 1e-9 || (nb - cur_b).abs() < 1e-9 {
                    continue;
                }
                let mut cand = current;
                (sa.set)(&mut cand, na);
                (sb.set)(&mut cand, nb);
                let sc = eval_counted(&cand);
                if sc > best_score + 1e-5 {
                    best_score = sc;
                    best_cand = Some(cand);
                    best_signs = (sa_sign, sb_sign);
                }
            }
            if let Some(cand) = best_cand {
                current = cand;
                improved = true;
                for _step in 0..2 {
                    let va = (sa.get)(&current);
                    let vb = (sb.get)(&current);
                    let na = (va + best_signs.0 * da_mag).clamp(sa.min, sa.max);
                    let nb = (vb + best_signs.1 * db_mag).clamp(sb.min, sb.max);
                    if (na - va).abs() < 1e-9 || (nb - vb).abs() < 1e-9 {
                        break;
                    }
                    let mut next_cand = current;
                    (sa.set)(&mut next_cand, na);
                    (sb.set)(&mut next_cand, nb);
                    let sc = eval_counted(&next_cand);
                    if sc > best_score + 1e-5 {
                        best_score = sc;
                        current = next_cand;
                    } else {
                        break;
                    }
                }
            }
        }

        // 3. Powell / Hooke-Jeeves multi-axis pattern extrapolation along the round displacement
        let dv: Vec<f64> = specs
            .iter()
            .enumerate()
            .map(|(i, s)| (s.get)(&current) - round_start[i])
            .collect();
        let moved_dims = dv.iter().filter(|&&d| d.abs() > 1e-9).count();
        if moved_dims >= 2 {
            let cur_vals: Vec<f64> = specs.iter().map(|s| (s.get)(&current)).collect();
            let mut best_extrap = None;
            for alpha in [0.5_f64, 1.0, 1.5] {
                let mut cand = current;
                let mut changed = false;
                for (i, spec) in specs.iter().enumerate() {
                    if dv[i].abs() > 1e-9 {
                        let nv = (cur_vals[i] + alpha * dv[i]).clamp(spec.min, spec.max);
                        if (nv - cur_vals[i]).abs() > 1e-9 {
                            (spec.set)(&mut cand, nv);
                            changed = true;
                        }
                    }
                }
                if changed {
                    let sc = eval_counted(&cand);
                    if sc > best_score + 1e-5 {
                        best_score = sc;
                        best_extrap = Some(cand);
                    }
                }
            }
            if let Some(cand) = best_extrap {
                current = cand;
                improved = true;
            }
        }

        if post_round(
            &mut current,
            &mut best_score,
            round,
            step_scale,
            &mut eval_counted,
        ) {
            improved = true;
        }

        eprintln!(
            "  {label} round {}/{} | step_scale={:.3} best_obj={:.5} evals={}",
            round + 1,
            rounds,
            step_scale,
            best_score,
            evals.get()
        );
        step_scale *= if improved { 0.65 } else { 0.5 };
    }

    PatternSearchResult {
        best: current,
        objective_before,
        objective_after: best_score,
        evaluations: evals.get(),
    }
}

struct FastTuneTarget<'a> {
    entry: &'a CorpusEntry,
    ref_mask: Vec<u8>,
    ref_24: Vec<u8>,
    ref_16: Vec<u8>,
    ref_field: RefDistanceField,
    ref_topo: Option<PreparedRefTopology>,
    ref_ink: f64,
    ref_counters: usize,
    ref_counters_24: usize,
}

struct FastIvsTarget<'a> {
    pair: &'a IvsPair,
    ref_pair_iou: f64,
}

fn mask_ink(mask: &[u8], side: usize) -> f64 {
    let sum: u64 = mask[..(side * side)].iter().map(|&v| u64::from(v)).sum();
    sum as f64 / (255.0 * (side * side) as f64)
}

fn score_params(targets: &[FastTuneTarget<'_>], params: &MinchoParams, size: u32) -> f64 {
    if targets.is_empty() {
        return 0.0;
    }
    let opts = RenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps: false,
    };
    let side = size as usize;
    let (
        sum_score,
        sum_ink_diff,
        dense_ink_diff,
        dense_count,
        very_dense_ink_diff,
        very_dense_count,
        sparse_ink_diff,
        sparse_count,
    ) = targets
        .par_iter()
        .map(|t| {
            let path = render_strokes(&t.entry.strokes, &opts).unwrap_or_default();
            let gen_mask = rasterize_kage_path(&path, size);
            let (iou, soft_iou) = compute_ious(&gen_mask, &t.ref_mask);
            let chamfer = chamfer_with_ref_dt(&gen_mask, &t.ref_field);
            let gen_ink = mask_ink(&gen_mask, side);
            let (gen_counters_128, _) = count_enclosed_counters(&gen_mask, side);
            let gen_24 = rasterize_kage_path(&path, 24);
            let (gen_counters_24, _) = count_enclosed_counters(&gen_24, 24);
            let pen_128 = if t.ref_counters > 0 {
                (t.ref_counters.saturating_sub(gen_counters_128)) as f64 / t.ref_counters as f64
            } else {
                0.0
            };
            let pen_24 = if t.ref_counters_24 > 0 {
                (t.ref_counters_24.saturating_sub(gen_counters_24)) as f64
                    / t.ref_counters_24 as f64
            } else {
                0.0
            };
            let counter_pen = 0.60 * pen_128 + 0.40 * pen_24;
            let ssim = compute_ssim(&gen_mask, &t.ref_mask, side);
            let ink_err = gen_ink - t.ref_ink;

            let glyph_score = 0.55 * iou + 0.45 * soft_iou + 0.18 * ssim
                - 1.5 * (chamfer / f64::from(size))
                - 0.45 * ink_err.abs()
                - 0.16 * counter_pen;
            let (di, dc) = if t.entry.stroke_count >= 14 {
                (ink_err, 1usize)
            } else {
                (0.0, 0usize)
            };
            let (vdi, vdc) = if t.entry.stroke_count >= 22 {
                (ink_err, 1usize)
            } else {
                (0.0, 0usize)
            };
            let (si, sc) = if t.entry.stroke_count <= 5 {
                (ink_err, 1usize)
            } else {
                (0.0, 0usize)
            };
            (glyph_score, ink_err, di, dc, vdi, vdc, si, sc)
        })
        .reduce(
            || {
                (
                    0.0_f64, 0.0_f64, 0.0_f64, 0usize, 0.0_f64, 0usize, 0.0_f64, 0usize,
                )
            },
            |a, b| {
                (
                    a.0 + b.0,
                    a.1 + b.1,
                    a.2 + b.2,
                    a.3 + b.3,
                    a.4 + b.4,
                    a.5 + b.5,
                    a.6 + b.6,
                    a.7 + b.7,
                )
            },
        );
    let n = targets.len() as f64;
    let mean_score = sum_score / n;
    let mean_ink_bias = sum_ink_diff / n;
    let excess_bias = (mean_ink_bias.abs() - 0.0030).max(0.0);
    let mean_ink_pen = 25.0 * mean_ink_bias * mean_ink_bias + 300.0 * excess_bias * excess_bias;
    let dense_pen = if dense_count > 0 {
        let db = dense_ink_diff / dense_count as f64;
        35.0 * db * db
    } else {
        0.0
    };
    let very_dense_pen = if very_dense_count > 0 {
        let vdb = very_dense_ink_diff / very_dense_count as f64;
        35.0 * vdb * vdb
    } else {
        0.0
    };
    let sparse_pen = if sparse_count > 0 {
        let sb = sparse_ink_diff / sparse_count as f64;
        35.0 * sb * sb
    } else {
        0.0
    };
    mean_score - mean_ink_pen - sparse_pen - dense_pen - very_dense_pen
}

fn score_params_multi_objective(
    targets: &[FastTuneTarget<'_>],
    ivs_targets: &[FastIvsTarget<'_>],
    params: &MinchoParams,
) -> f64 {
    if targets.is_empty() {
        return 0.0;
    }
    let opts = RenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps: false,
    };

    #[derive(Default)]
    struct Acc {
        sum_score: f64,
        sum_ink_diff: f64,
        b_1_6_ink: f64,
        b_1_6_cnt: usize,
        b_7_12_ink: f64,
        b_7_12_cnt: usize,
        b_13_18_ink: f64,
        b_13_18_cnt: usize,
        b_19_24_ink: f64,
        b_19_24_cnt: usize,
        b_25p_ink: f64,
        b_25p_cnt: usize,
        acgjm_ink: f64,
        acgjm_cnt: usize,
    }

    let acc = targets
        .par_iter()
        .map(|t| {
            let path = render_strokes(&t.entry.strokes, &opts).unwrap_or_default();
            let gen_128 = rasterize_kage_path(&path, 128);
            let gen_24 = rasterize_kage_path(&path, 24);
            let gen_16 = resample_mask(&gen_128, 16);

            let (iou_128, soft_iou_128) = compute_ious(&gen_128, &t.ref_mask);
            let (iou_24, soft_iou_24) = compute_ious(&gen_24, &t.ref_24);
            let (iou_16, soft_iou_16) = compute_ious(&gen_16, &t.ref_16);
            let chamfer = chamfer_with_ref_dt(&gen_128, &t.ref_field);
            let ssim = compute_ssim(&gen_128, &t.ref_mask, 128);
            let gen_ink = mask_ink(&gen_128, 128);
            let ink_err = gen_ink - t.ref_ink;

            let (gen_c128, _) = count_enclosed_counters(&gen_128, 128);
            let (gen_c24, _) = count_enclosed_counters(&gen_24, 24);
            let (missing_marks, opened_counters, new_counters) = t
                .ref_topo
                .as_ref()
                .expect("128px PreparedRefTopology required for MultiObjective")
                .count_errors(&gen_128);
            let pen_24 = if t.ref_counters_24 > 0 {
                (t.ref_counters_24.saturating_sub(gen_c24)) as f64 / t.ref_counters_24 as f64
            } else {
                0.0
            };
            let mc24_loss = if gen_c128 > 0 && gen_c24 == 0 {
                1.0
            } else {
                0.0
            };

            let glyph_score = 0.65 * iou_128 + 0.35 * soft_iou_128 + 0.14 * ssim
                - 1.35 * (chamfer / 128.0)
                + 0.06 * (0.5 * iou_24 + 0.5 * soft_iou_24)
                + 0.04 * (0.5 * iou_16 + 0.5 * soft_iou_16)
                - 0.075 * (missing_marks as f64)
                - 0.055 * (opened_counters as f64)
                - 0.008 * (new_counters as f64)
                - 0.07 * pen_24
                - 0.03 * mc24_loss
                - 0.35 * ink_err.abs();

            let mut item = Acc {
                sum_score: glyph_score,
                sum_ink_diff: ink_err,
                ..Default::default()
            };
            match t.entry.stroke_count {
                0..=6 => {
                    item.b_1_6_ink = ink_err;
                    item.b_1_6_cnt = 1;
                }
                7..=12 => {
                    item.b_7_12_ink = ink_err;
                    item.b_7_12_cnt = 1;
                }
                13..=18 => {
                    item.b_13_18_ink = ink_err;
                    item.b_13_18_cnt = 1;
                }
                19..=24 => {
                    item.b_19_24_ink = ink_err;
                    item.b_19_24_cnt = 1;
                }
                _ => {
                    item.b_25p_ink = ink_err;
                    item.b_25p_cnt = 1;
                }
            }
            if t.entry.source == SourceSet::Acgjm {
                item.acgjm_ink = ink_err;
                item.acgjm_cnt = 1;
            }
            item
        })
        .reduce(Acc::default, |mut a, b| {
            a.sum_score += b.sum_score;
            a.sum_ink_diff += b.sum_ink_diff;
            a.b_1_6_ink += b.b_1_6_ink;
            a.b_1_6_cnt += b.b_1_6_cnt;
            a.b_7_12_ink += b.b_7_12_ink;
            a.b_7_12_cnt += b.b_7_12_cnt;
            a.b_13_18_ink += b.b_13_18_ink;
            a.b_13_18_cnt += b.b_13_18_cnt;
            a.b_19_24_ink += b.b_19_24_ink;
            a.b_19_24_cnt += b.b_19_24_cnt;
            a.b_25p_ink += b.b_25p_ink;
            a.b_25p_cnt += b.b_25p_cnt;
            a.acgjm_ink += b.acgjm_ink;
            a.acgjm_cnt += b.acgjm_cnt;
            a
        });

    let n = targets.len() as f64;
    let mean_score = acc.sum_score / n;
    let mean_ink_bias = acc.sum_ink_diff / n;
    let mean_ink_pen = 18.0 * mean_ink_bias * mean_ink_bias;
    let band_pen = |sum: f64, cnt: usize, weight: f64| -> f64 {
        if cnt > 0 {
            let b = sum / cnt as f64;
            weight * b * b
        } else {
            0.0
        }
    };
    let total_band_pen = band_pen(acc.b_1_6_ink, acc.b_1_6_cnt, 15.0)
        + band_pen(acc.b_7_12_ink, acc.b_7_12_cnt, 20.0)
        + band_pen(acc.b_13_18_ink, acc.b_13_18_cnt, 20.0)
        + band_pen(acc.b_19_24_ink, acc.b_19_24_cnt, 20.0)
        + band_pen(acc.b_25p_ink, acc.b_25p_cnt, 15.0)
        + band_pen(acc.acgjm_ink, acc.acgjm_cnt, 20.0);

    let ivs_score = if !ivs_targets.is_empty() {
        let (sum_margin, confused_cnt, collapsed_cnt) = ivs_targets
            .par_iter()
            .map(|t| {
                let pa = render_strokes(&t.pair.strokes_a, &opts).unwrap_or_default();
                let pb = render_strokes(&t.pair.strokes_b, &opts).unwrap_or_default();
                let ga = rasterize_kage_path(&pa, 128);
                let gb = rasterize_kage_path(&pb, 128);
                let (own_a, _) = compute_ious(&ga, &t.pair.ref_a_128);
                let (own_b, _) = compute_ious(&gb, &t.pair.ref_b_128);
                let (cross_ab, _) = compute_ious(&ga, &t.pair.ref_b_128);
                let (cross_ba, _) = compute_ious(&gb, &t.pair.ref_a_128);
                let min_margin = (own_a - cross_ab).min(own_b - cross_ba);
                let (gen_pair_iou, _) = compute_ious(&ga, &gb);
                let confused = usize::from(min_margin <= 0.0);
                let collapsed = usize::from(t.ref_pair_iou < 0.92 && gen_pair_iou >= 0.96);
                (min_margin, confused, collapsed)
            })
            .reduce(
                || (0.0_f64, 0usize, 0usize),
                |a, b| (a.0 + b.0, a.1 + b.1, a.2 + b.2),
            );
        let ivs_n = ivs_targets.len() as f64;
        let mean_min_margin = sum_margin / ivs_n;
        let confused_rate = confused_cnt as f64 / ivs_n;
        let collapsed_rate = collapsed_cnt as f64 / ivs_n;
        0.10 * mean_min_margin - 0.04 * confused_rate - 0.12 * collapsed_rate
    } else {
        0.0
    };

    mean_score - mean_ink_pen - total_band_pen + ivs_score
}

fn scale_stem_weights(base: &MinchoParams, factor: f64) -> MinchoParams {
    let mut p = *base;
    p.vert_half_w = (p.vert_half_w * factor).clamp(4.5, 10.5);
    p.curve_half_w = (p.curve_half_w * factor).clamp(4.5, 10.5);
    p.right_sweep_max_w = (p.right_sweep_max_w * factor).clamp(5.0, 12.5);
    p.dot_end_w = (p.dot_end_w * factor).clamp(4.5, 11.0);
    p.uroko_w = (p.uroko_w * factor).clamp(6.0, 28.0);
    p.uroko_h = (p.uroko_h * factor).clamp(4.0, 15.0);
    p
}

const MINCHO_COUPLED_PAIRS: &[(&str, &str)] = &[
    ("vert_half_w", "density_strength"),
    ("density_strength", "density_global_thresh"),
    ("density_strength", "density_global_tau"),
    ("density_global_thresh", "density_global_tau"),
    ("vert_half_w", "horiz_half_w"),
    ("scale_x", "scale_y"),
    ("hook_left_dx", "hook_left_dy"),
    ("uroko_w", "uroko_h"),
    ("sweep_head_ratio", "sweep_taper_exp"),
    ("horiz_half_w", "horiz_density_ratio"),
    ("horiz_half_w", "horiz_enclosed_ratio"),
    ("horiz_enclosed_ratio", "horiz_density_ratio"),
    ("horiz_enclosed_ratio", "vert_half_w"),
    ("horiz_half_w", "density_strength"),
    ("horiz_half_w", "curve_half_w"),
    ("horiz_half_w", "uroko_h"),
    ("vert_half_w", "curve_half_w"),
    ("curve_half_w", "cubic_width_ratio"),
    ("curve_half_w", "flat_sweep_head_boost"),
    ("box_bottom_overhang", "box_bottom_right_ratio"),
    ("hook_left_dx", "hook_left_w"),
    ("hook_up_dy", "hook_up_w"),
    ("uroko_w", "uroko_short_threshold"),
    ("right_sweep_foot_len", "right_sweep_foot_drop"),
    ("dot_end_w", "dot_taper_exp"),
    ("offset_x", "offset_y"),
    ("hook_up_dx", "hook_up_dy"),
];

/// Optimize global `MinchoParams` on the `tuning` split using coupled pattern search,
/// then evaluate before/after across both `tuning` and `holdout` splits.
pub fn tune_params(
    corpus: &Corpus,
    initial: &MinchoParams,
    cfg: &TuneConfig,
    dump_path: &Path,
    ipamj_path: &Path,
    acgjm_path: Option<&Path>,
) -> Result<TuneResult, EvalError> {
    let eval_size = if cfg.scope == TuneScope::MultiObjective {
        128
    } else {
        cfg.eval_size
    };
    let side = eval_size as usize;
    let targets: Vec<FastTuneTarget<'_>> = corpus
        .entries
        .iter()
        .filter(|e| e.split == "tuning")
        .map(|entry| {
            let ref_mask = if eval_size == 96 {
                entry.ref_96.clone()
            } else {
                entry.ref_128.clone()
            };
            let ref_field = RefDistanceField::from_mask(&ref_mask, side);
            let ref_topo = if eval_size == 128 {
                Some(PreparedRefTopology::from_mask(&ref_mask))
            } else {
                None
            };
            let ref_ink = mask_ink(&ref_mask, side);
            let (ref_counters, _) = count_enclosed_counters(&ref_mask, side);
            let (ref_counters_24, _) = count_enclosed_counters(&entry.ref_24, 24);
            FastTuneTarget {
                entry,
                ref_mask,
                ref_24: entry.ref_24.clone(),
                ref_16: resample_mask(&entry.ref_128, 16),
                ref_field,
                ref_topo,
                ref_ink,
                ref_counters,
                ref_counters_24,
            }
        })
        .collect();

    let ivs_targets: Vec<FastIvsTarget<'_>> = corpus
        .ivs_pairs
        .iter()
        .enumerate()
        .filter(|(i, _)| i % 2 == 0)
        .map(|(_, pair)| FastIvsTarget {
            pair,
            ref_pair_iou: compute_ious(&pair.ref_a_128, &pair.ref_b_128).0,
        })
        .collect();

    let specs = match cfg.scope {
        TuneScope::Full | TuneScope::MultiObjective => MinchoParams::tunable_specs(),
        TuneScope::WeightDensity | TuneScope::KanaBalance | TuneScope::KanaOnly => {
            MinchoParams::tunable_weight_density_specs()
        }
    };

    let scope = cfg.scope;
    let search = bounded_pattern_search(
        initial,
        specs,
        MINCHO_COUPLED_PAIRS,
        cfg.rounds,
        "tune",
        |cand| {
            if scope == TuneScope::MultiObjective {
                score_params_multi_objective(&targets, &ivs_targets, cand)
            } else {
                score_params(&targets, cand, eval_size)
            }
        },
        |current, best_score, round, step_scale, eval| {
            if !matches!(scope, TuneScope::Full | TuneScope::MultiObjective) {
                return false;
            }
            let round_factors: Vec<f64> = if scope == TuneScope::MultiObjective {
                if round == 0 {
                    vec![0.985, 0.992, 1.008, 1.015]
                } else {
                    vec![1.0 - 0.015 * step_scale, 1.0 + 0.015 * step_scale]
                }
            } else if round == 0 {
                vec![0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 1.02]
            } else {
                vec![1.0 - 0.025 * step_scale, 1.0 + 0.025 * step_scale]
            };
            let mut best_scaled: Option<MinchoParams> = None;
            for factor in round_factors {
                let cand = scale_stem_weights(current, factor);
                let sc = eval(&cand);
                if sc > *best_score + 1e-5 {
                    *best_score = sc;
                    best_scaled = Some(cand);
                }
            }
            if let Some(cand) = best_scaled {
                *current = cand;
                true
            } else {
                false
            }
        },
        |current, best_score, _round, step_scale, eval| {
            if !matches!(scope, TuneScope::Full | TuneScope::MultiObjective) {
                return false;
            }
            let post_factors = [
                1.0 - 0.015 * step_scale,
                1.0 - 0.0075 * step_scale,
                1.0 + 0.0075 * step_scale,
                1.0 + 0.015 * step_scale,
            ];
            let mut best_post: Option<MinchoParams> = None;
            for factor in post_factors {
                let cand = scale_stem_weights(current, factor);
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

    let before = evaluate_corpus(corpus, initial, cfg.remove_overlaps);
    let after = evaluate_corpus(corpus, &search.best, cfg.remove_overlaps);

    let dump_sha256 = sha256_file(dump_path)?;
    let ipamj_sha256 = sha256_file(ipamj_path)?;
    let acgjm_sha256 = acgjm_path.map(sha256_file).transpose()?;

    let scope_name = match cfg.scope {
        TuneScope::Full => "full",
        TuneScope::WeightDensity => "weight-density",
        TuneScope::KanaBalance => "kana-balance",
        TuneScope::KanaOnly => "kana-only",
        TuneScope::MultiObjective => "multi-objective",
    };

    let provenance = TuneProvenance {
        dump_path: dump_path.display().to_string(),
        dump_sha256,
        ipamj_path: ipamj_path.display().to_string(),
        ipamj_sha256,
        acgjm_path: acgjm_path.map(|p| p.display().to_string()),
        acgjm_sha256,
        scope: Some(scope_name.to_string()),
        tuning_glyphs: before.tuning.count,
        holdout_glyphs: before.holdout.count,
        rounds: cfg.rounds,
        objective_before: search.objective_before,
        objective_after: search.objective_after,
    };

    Ok(TuneResult {
        initial_params: *initial,
        tuned_params: search.best,
        provenance,
        before,
        after,
    })
}

/// Pure-Rust streaming SHA-256 for provenance logging (zero external dependencies).
pub fn sha256_file(path: &Path) -> Result<String, EvalError> {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];

    let mut state: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
        0x5be0cd19,
    ];

    let compress = |state: &mut [u32; 8], block: &[u8; 64]| {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([
                block[i * 4],
                block[i * 4 + 1],
                block[i * 4 + 2],
                block[i * 4 + 3],
            ]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h] = *state;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let temp1 = h
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let temp2 = s0.wrapping_add(maj);

            h = g;
            g = f;
            f = e;
            e = d.wrapping_add(temp1);
            d = c;
            c = b;
            b = a;
            a = temp1.wrapping_add(temp2);
        }
        state[0] = state[0].wrapping_add(a);
        state[1] = state[1].wrapping_add(b);
        state[2] = state[2].wrapping_add(c);
        state[3] = state[3].wrapping_add(d);
        state[4] = state[4].wrapping_add(e);
        state[5] = state[5].wrapping_add(f);
        state[6] = state[6].wrapping_add(g);
        state[7] = state[7].wrapping_add(h);
    };

    let mut file = BufReader::with_capacity(256 * 1024, File::open(path)?);
    let mut buf = [0u8; 64];
    let mut buf_len = 0usize;
    let mut total_bits: u64 = 0;

    let mut read_chunk = [0u8; 64 * 1024];
    loop {
        let n = file.read(&mut read_chunk)?;
        if n == 0 {
            break;
        }
        total_bits = total_bits.wrapping_add((n as u64) * 8);
        let mut off = 0;
        while off < n {
            let take = (64 - buf_len).min(n - off);
            buf[buf_len..buf_len + take].copy_from_slice(&read_chunk[off..off + take]);
            buf_len += take;
            off += take;
            if buf_len == 64 {
                compress(&mut state, &buf);
                buf_len = 0;
            }
        }
    }

    buf[buf_len] = 0x80;
    buf_len += 1;
    if buf_len > 56 {
        buf[buf_len..64].fill(0);
        compress(&mut state, &buf);
        buf_len = 0;
    }
    buf[buf_len..56].fill(0);
    buf[56..64].copy_from_slice(&total_bits.to_be_bytes());
    compress(&mut state, &buf);

    let mut hex = String::with_capacity(64);
    for word in state {
        use std::fmt::Write;
        let _ = write!(hex, "{word:08x}");
    }
    Ok(hex)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Clone, Copy)]
    struct Vec2Params {
        x: f64,
        y: f64,
    }

    #[test]
    fn bounded_pattern_search_escapes_rotated_valley() {
        let specs = [
            ParamSpec {
                name: "x",
                min: 0.0,
                max: 2.0,
                step: 0.25,
                get: |p: &Vec2Params| p.x,
                set: |p: &mut Vec2Params, v| p.x = v.clamp(0.0, 2.0),
            },
            ParamSpec {
                name: "y",
                min: 0.0,
                max: 2.0,
                step: 0.25,
                get: |p: &Vec2Params| p.y,
                set: |p: &mut Vec2Params, v| p.y = v.clamp(0.0, 2.0),
            },
        ];
        let res = bounded_pattern_search(
            &Vec2Params { x: 0.0, y: 0.0 },
            &specs,
            &[("x", "y")],
            6,
            "valley-test",
            |p| -25.0 * (p.x - p.y).powi(2) - (p.x + p.y - 2.0).powi(2),
            |_, _, _, _, _| false,
            |_, _, _, _, _| false,
        );
        assert!(
            (res.best.x - 1.0).abs() < 0.05 && (res.best.y - 1.0).abs() < 0.05,
            "failed to escape ridge: ({}, {}) obj={}",
            res.best.x,
            res.best.y,
            res.objective_after
        );
    }

    #[test]
    fn score_params_multi_objective_penalizes_spurious_new_counters() {
        use crate::quality::compute_topology_summary;
        use moji_kage_format::{MemoryGlyphStore, expand_glyph};

        let mut store = MemoryGlyphStore::new();
        store.insert(
            "test-divided-box",
            "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154$1:2:2:42:100:158:100",
        );
        let strokes = expand_glyph(&store, "test-divided-box", 12).strokes;
        let params = MinchoParams::default();
        let opts = RenderOptions {
            params,
            max_depth: 12,
            remove_overlaps: false,
        };
        let path = render_strokes(&strokes, &opts).unwrap();
        let clean_128 = rasterize_kage_path(&path, 128);
        let clean_24 = rasterize_kage_path(&path, 24);

        // Open a narrow 8px gap at the middle of the inner divider bar so reference has 1 counter
        // while generated output closes it into 2 counters (triggering spurious new_counters = 1).
        let mut ref_128_single_counter = clean_128.clone();
        for y in 56..72 {
            for x in 60..68 {
                ref_128_single_counter[y * 128 + x] = 0;
            }
        }
        let topo_spurious = compute_topology_summary(&ref_128_single_counter, &clean_128);
        assert!(
            topo_spurious.new_counters >= 1,
            "expected at least 1 spurious new counter, got {:?}",
            topo_spurious
        );

        let make_entry = |ref_128: Vec<u8>| CorpusEntry {
            id: "test-divided-box".into(),
            ref_name: "U+53E3".into(),
            source: SourceSet::Ipamj,
            split: "tuning".into(),
            label: "test".into(),
            strokes: strokes.clone(),
            stroke_count: strokes.len(),
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            ref_96: resample_mask(&ref_128, 96),
            ref_24: clean_24.clone(),
            ref_128,
        };

        let entry_clean = make_entry(clean_128.clone());
        let entry_spurious = make_entry(ref_128_single_counter);

        fn make_target(entry: &CorpusEntry) -> FastTuneTarget<'_> {
            let ref_field = RefDistanceField::from_mask(&entry.ref_128, 128);
            let ref_topo = Some(PreparedRefTopology::from_mask(&entry.ref_128));
            let ref_ink = mask_ink(&entry.ref_128, 128);
            let (ref_counters, _) = count_enclosed_counters(&entry.ref_128, 128);
            let (ref_counters_24, _) = count_enclosed_counters(&entry.ref_24, 24);
            FastTuneTarget {
                entry,
                ref_mask: entry.ref_128.clone(),
                ref_24: entry.ref_24.clone(),
                ref_16: resample_mask(&entry.ref_128, 16),
                ref_field,
                ref_topo,
                ref_ink,
                ref_counters,
                ref_counters_24,
            }
        }

        let sc_clean = score_params_multi_objective(&[make_target(&entry_clean)], &[], &params);
        let sc_spurious =
            score_params_multi_objective(&[make_target(&entry_spurious)], &[], &params);
        assert!(
            sc_clean - sc_spurious > 0.008,
            "expected multi-objective score to strongly penalize spurious new_counters: clean={sc_clean:.5} spurious={sc_spurious:.5}"
        );
    }
}

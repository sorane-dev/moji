use std::fs::File;
use std::io::{BufReader, Read};
use std::path::Path;

use moji_kage_engine::{MinchoParams, RenderOptions, render_strokes};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::EvalError;
use crate::corpus::{Corpus, CorpusEntry};
use crate::metrics::{
    EvalReport, chamfer_and_hausdorff95, compute_ious, compute_ssim, count_enclosed_counters,
    evaluate_corpus,
};
use crate::raster::rasterize_kage_path;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum TuneScope {
    #[default]
    Full,
    WeightDensity,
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

struct FastTuneTarget<'a> {
    entry: &'a CorpusEntry,
    ref_mask: Vec<u8>,
    ref_ink: f64,
    ref_counters: usize,
    ref_w: f64,
    ref_h: f64,
}

fn ink_and_bbox(mask: &[u8], side: usize) -> (f64, f64, f64) {
    let mut sum = 0u64;
    let mut x0 = side;
    let mut y0 = side;
    let mut x1 = 0usize;
    let mut y1 = 0usize;
    for y in 0..side {
        for x in 0..side {
            let v = mask[y * side + x];
            sum += u64::from(v);
            if v >= 128 {
                x0 = x0.min(x);
                y0 = y0.min(y);
                x1 = x1.max(x);
                y1 = y1.max(y);
            }
        }
    }
    let ink = sum as f64 / (255.0 * (side * side) as f64);
    let bw = if x1 >= x0 {
        (x1 - x0 + 1) as f64 / side as f64
    } else {
        0.0
    };
    let bh = if y1 >= y0 {
        (y1 - y0 + 1) as f64 / side as f64
    } else {
        0.0
    };
    (ink, bw, bh)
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
    let (sum_score, sum_ink_diff, dense_ink_diff, dense_count) = targets
        .par_iter()
        .map(|t| {
            let path = render_strokes(&t.entry.strokes, &opts).unwrap_or_default();
            let gen_mask = rasterize_kage_path(&path, size);
            let (iou, soft_iou) = compute_ious(&gen_mask, &t.ref_mask);
            let blended_iou = 0.35 * iou + 0.65 * soft_iou;
            let (chamfer, _) = chamfer_and_hausdorff95(&gen_mask, &t.ref_mask, side);
            let (gen_ink, gen_w, gen_h) = ink_and_bbox(&gen_mask, side);
            let (gen_counters, _) = count_enclosed_counters(&gen_mask, side);
            let counter_pen = if t.ref_counters > 0 {
                (t.ref_counters.saturating_sub(gen_counters)) as f64 / t.ref_counters as f64
            } else {
                0.0
            };
            let bbox_pen = (gen_w - t.ref_w).abs() + (gen_h - t.ref_h).abs();
            let ssim = compute_ssim(&gen_mask, &t.ref_mask, side);
            let ink_err = gen_ink - t.ref_ink;

            let glyph_score = 0.70 * blended_iou
                + 0.30 * ssim
                - 3.0 * (chamfer / f64::from(size))
                - 1.8 * ink_err.abs()
                - 0.20 * counter_pen
                - 0.35 * bbox_pen;
            let (di, dc) = if t.entry.stroke_count >= 23 {
                (ink_err, 1usize)
            } else {
                (0.0, 0usize)
            };
            (glyph_score, ink_err, di, dc)
        })
        .reduce(
            || (0.0_f64, 0.0_f64, 0.0_f64, 0usize),
            |a, b| (a.0 + b.0, a.1 + b.1, a.2 + b.2, a.3 + b.3),
        );
    let n = targets.len() as f64;
    let mean_score = sum_score / n;
    let mean_ink_bias = sum_ink_diff / n;
    let dense_pen = if dense_count > 0 {
        let db = dense_ink_diff / dense_count as f64;
        120.0 * db * db
    } else {
        0.0
    };
    mean_score - 250.0 * mean_ink_bias * mean_ink_bias - dense_pen
}

fn scale_stem_weights(base: &MinchoParams, factor: f64) -> MinchoParams {
    let mut p = *base;
    p.vert_half_w = (p.vert_half_w * factor).clamp(4.5, 10.5);
    p.curve_half_w = (p.curve_half_w * factor).clamp(4.5, 10.5);
    p.right_sweep_max_w = (p.right_sweep_max_w * factor).clamp(5.0, 12.5);
    p.dot_end_w = (p.dot_end_w * factor).clamp(4.5, 11.0);
    p.uroko_w = (p.uroko_w * factor).clamp(6.0, 22.0);
    p.uroko_h = (p.uroko_h * factor).clamp(4.0, 15.0);
    p
}

/// Optimize global `MinchoParams` on the `tuning` split using parallel bounded pattern search,
/// then evaluate before/after across both `tuning` and `holdout` splits.
pub fn tune_params(
    corpus: &Corpus,
    initial: &MinchoParams,
    cfg: &TuneConfig,
    dump_path: &Path,
    ipamj_path: &Path,
    acgjm_path: Option<&Path>,
) -> Result<TuneResult, EvalError> {
    let side = cfg.eval_size as usize;
    let targets: Vec<FastTuneTarget<'_>> = corpus
        .entries
        .iter()
        .filter(|e| e.split == "tuning")
        .map(|entry| {
            let ref_mask = if cfg.eval_size == 96 {
                entry.ref_96.clone()
            } else {
                entry.ref_128.clone()
            };
            let (ref_ink, ref_w, ref_h) = ink_and_bbox(&ref_mask, side);
            let (ref_counters, _) = count_enclosed_counters(&ref_mask, side);
            FastTuneTarget {
                entry,
                ref_mask,
                ref_ink,
                ref_counters,
                ref_w,
                ref_h,
            }
        })
        .collect();

    let specs = match cfg.scope {
        TuneScope::Full => MinchoParams::tunable_specs(),
        TuneScope::WeightDensity => MinchoParams::tunable_weight_density_specs(),
    };
    let mut current = *initial;
    for spec in specs {
        let v = (spec.get)(&current);
        (spec.set)(&mut current, v);
    }
    let objective_before = score_params(&targets, &current, cfg.eval_size);
    let mut best_score = objective_before;

    let mut step_scale = 1.0_f64;

    for round in 0..cfg.rounds {
        let mut improved = false;
        let round_factors: Vec<f64> = match (cfg.scope, round) {
            (TuneScope::WeightDensity, _) => Vec::new(),
            (TuneScope::Full, 0) => vec![0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 1.02],
            (TuneScope::Full, _) => vec![1.0 - 0.025 * step_scale, 1.0 + 0.025 * step_scale],
        };
        let mut best_scaled: Option<MinchoParams> = None;
        for factor in round_factors {
            let cand = scale_stem_weights(&current, factor);
            let sc = score_params(&targets, &cand, cfg.eval_size);
            if sc > best_score + 1e-5 {
                best_score = sc;
                best_scaled = Some(cand);
            }
        }
        if let Some(cand) = best_scaled {
            current = cand;
            improved = true;
        }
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
                let sc = score_params(&targets, &cand, cfg.eval_size);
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
                    let sc = score_params(&targets, &next_cand, cfg.eval_size);
                    if sc > best_score + 1e-5 {
                        best_score = sc;
                        current = next_cand;
                    } else {
                        break;
                    }
                }
            }
        }
        if cfg.scope == TuneScope::Full {
            let post_factors = [
                1.0 - 0.015 * step_scale,
                1.0 - 0.0075 * step_scale,
                1.0 + 0.0075 * step_scale,
                1.0 + 0.015 * step_scale,
            ];
            let mut best_post: Option<MinchoParams> = None;
            for factor in post_factors {
                let cand = scale_stem_weights(&current, factor);
                let sc = score_params(&targets, &cand, cfg.eval_size);
                if sc > best_score + 1e-5 {
                    best_score = sc;
                    best_post = Some(cand);
                }
            }
            if let Some(cand) = best_post {
                current = cand;
                improved = true;
            }
        }
        eprintln!(
            "  tune round {}/{} | step_scale={:.3} best_obj={:.5}",
            round + 1,
            cfg.rounds,
            step_scale,
            best_score
        );
        if !improved {
            step_scale *= 0.5;
        } else {
            step_scale *= 0.65;
        }
    }

    let before = evaluate_corpus(corpus, initial, cfg.remove_overlaps);
    let after = evaluate_corpus(corpus, &current, cfg.remove_overlaps);

    let dump_sha256 = sha256_file(dump_path)?;
    let ipamj_sha256 = sha256_file(ipamj_path)?;
    let acgjm_sha256 = acgjm_path.map(sha256_file).transpose()?;

    let provenance = TuneProvenance {
        dump_path: dump_path.display().to_string(),
        dump_sha256,
        ipamj_path: ipamj_path.display().to_string(),
        ipamj_sha256,
        acgjm_path: acgjm_path.map(|p| p.display().to_string()),
        acgjm_sha256,
        tuning_glyphs: before.tuning.count,
        holdout_glyphs: before.holdout.count,
        rounds: cfg.rounds,
        objective_before,
        objective_after: best_score,
    };

    Ok(TuneResult {
        initial_params: *initial,
        tuned_params: current,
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

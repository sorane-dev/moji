use moji_glyph_io::{
    connected_components, downsample_ink_half, edt_2d, largest_blob_area, GlyphFeatures, TargetGlyph,
};
use moji_kage::{rasterize_glyph, ComponentStore, FontStyle, KageGlyph, StyleParams};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum TriageStatus {
    HighConfidence,
    NeedsReview,
    Abstain,
}

impl TriageStatus {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::HighConfidence => "high_confidence",
            Self::NeedsReview => "needs_review",
            Self::Abstain => "abstain",
        }
    }

    pub const fn label_ja(self) -> &'static str {
        match self {
            Self::HighConfidence => "自動承認候補",
            Self::NeedsReview => "要レビュー",
            Self::Abstain => "保留/要手修正",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct QualityReport {
    pub iou: f32,
    pub dice: f32,
    pub chamfer_kage: f32,
    pub max_missing_blob: usize,
    pub max_extra_blob: usize,
    pub cc_diff: isize,
    pub stroke_count: usize,
    pub component_count: usize,
    pub composite_score: f32,
    pub status: TriageStatus,
}

pub fn evaluate_kage(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> QualityReport {
    let rendered_128 = rasterize_glyph(glyph, store, StyleParams::for_style(style), 128);
    evaluate_rendered_128(
        target,
        &rendered_128,
        glyph.stroke_count(),
        glyph.component_count(),
    )
}

pub fn evaluate_rendered_128(
    target: &TargetGlyph,
    rendered_128: &[f32],
    stroke_count: usize,
    component_count: usize,
) -> QualityReport {
    let thr = 0.40f32;
    let t128 = &target.features_128.ink;
    let mut inter = 0usize;
    let mut union = 0usize;
    let mut t_sum = 0usize;
    let mut r_sum = 0usize;

    let mut r_bin_128 = vec![false; 128 * 128];
    let mut t_bin_128 = vec![false; 128 * 128];
    for i in 0..(128 * 128) {
        let tb = t128[i] >= thr;
        let rb = rendered_128[i] >= thr;
        t_bin_128[i] = tb;
        r_bin_128[i] = rb;
        if tb {
            t_sum += 1;
        }
        if rb {
            r_sum += 1;
        }
        if tb && rb {
            inter += 1;
        }
        if tb || rb {
            union += 1;
        }
    }

    let iou = if union == 0 {
        1.0
    } else {
        inter as f32 / union as f32
    };
    let dice = if t_sum + r_sum == 0 {
        1.0
    } else {
        (2 * inter) as f32 / (t_sum + r_sum) as f32
    };

    // Bidirectional Chamfer distance in KAGE [0..200] coordinates
    let chamfer_kage = if t_sum == 0 && r_sum == 0 {
        0.0
    } else if t_sum == 0 || r_sum == 0 {
        100.0
    } else {
        let t_dist_px = edt_2d(&t_bin_128, 128, 128, true);
        let r_dist_px = edt_2d(&r_bin_128, 128, 128, true);

        let mut sum_r_to_t = 0.0f32;
        for (i, &rb) in r_bin_128.iter().enumerate() {
            if rb {
                sum_r_to_t += t_dist_px[i];
            }
        }
        let mut sum_t_to_r = 0.0f32;
        for (i, &tb) in t_bin_128.iter().enumerate() {
            if tb {
                sum_t_to_r += r_dist_px[i];
            }
        }
        let px_mean = 0.5 * (sum_r_to_t / r_sum as f32 + sum_t_to_r / t_sum as f32);
        px_mean * (200.0 / 128.0)
    };

    // Connected components & residual blobs at 64x64 scale
    let r64 = downsample_ink_half(rendered_128, 128);
    let t64 = &target.features_64.ink;
    let mut missing_64 = vec![false; 64 * 64];
    let mut extra_64 = vec![false; 64 * 64];
    let mut r_bin_64 = vec![false; 64 * 64];
    for i in 0..(64 * 64) {
        let tb = t64[i] >= thr;
        let rb = r64[i] >= thr;
        r_bin_64[i] = rb;
        if tb && !rb {
            missing_64[i] = true;
        }
        if rb && !tb {
            extra_64[i] = true;
        }
    }

    let max_missing_blob = largest_blob_area(&missing_64, 64, 64);
    let max_extra_blob = largest_blob_area(&extra_64, 64, 64);
    let (_, r_cc) = connected_components(&r_bin_64, 64, 64);
    let cc_diff = r_cc as isize - target.features_64.cc_count as isize;

    let chamfer_score = (1.0 - chamfer_kage / 14.0).clamp(0.0, 1.0);
    let blob_penalty = ((max_missing_blob + max_extra_blob) as f32 / 140.0).clamp(0.0, 1.0);
    let composite_score = (0.62 * iou + 0.28 * chamfer_score + 0.10 * (1.0 - blob_penalty)).clamp(0.0, 1.0);

    let status = if iou >= 0.78 && max_missing_blob <= 18 && max_extra_blob <= 22 {
        TriageStatus::HighConfidence
    } else if iou >= 0.56 {
        TriageStatus::NeedsReview
    } else {
        TriageStatus::Abstain
    };

    QualityReport {
        iou,
        dice,
        chamfer_kage,
        max_missing_blob,
        max_extra_blob,
        cc_diff,
        stroke_count,
        component_count,
        composite_score,
        status,
    }
}

pub fn fast_energy_64(target64: &GlyphFeatures, cand64: &[f32]) -> f32 {
    let mut inter = 0.0f32;
    let mut union = 0.0f32;
    let mut sdf_out_pen = 0.0f32;
    let mut sdf_miss_pen = 0.0f32;
    let mut cand_mass = 0.0f32;
    let mut targ_mass = 0.0f32;

    for i in 0..cand64.len() {
        let t = target64.ink[i];
        let c = cand64[i];
        inter += t.min(c);
        union += t.max(c);
        let sdf = target64.sdf[i];
        if c > 0.05 && sdf > 0.0 {
            sdf_out_pen += c * sdf;
        }
        if t > 0.25 {
            sdf_miss_pen += t * (1.0 - c);
        }
        cand_mass += c;
        targ_mass += t;
    }

    let soft_iou = if union < 1e-4 { 1.0 } else { inter / union };
    let norm_out = sdf_out_pen / (cand_mass + 1.0);
    let norm_miss = sdf_miss_pen / (targ_mass + 1.0);
    (1.0 - soft_iou) + 0.45 * norm_out + 0.20 * norm_miss
}

pub fn compute_diff_rgba(target_128: &[f32], rendered_128: &[f32]) -> Vec<u8> {
    let n = target_128.len().min(rendered_128.len());
    let mut rgba = Vec::with_capacity(n * 4);
    for i in 0..n {
        let t = target_128[i] >= 0.38;
        let r = rendered_128[i] >= 0.38;
        let px: [u8; 4] = match (t, r) {
            (true, true) => [34, 197, 94, 190],   // Match: green
            (true, false) => [239, 68, 68, 225],  // Missing target: red
            (false, true) => [59, 130, 246, 225], // Extra KAGE: blue
            (false, false) => [0, 0, 0, 0],
        };
        rgba.extend_from_slice(&px);
    }
    rgba
}

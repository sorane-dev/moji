use moji_glyph_io::{
    GlyphFeatures, ScriptHint, TargetGlyph, connected_components, downsample_ink_half, edt_2d,
    largest_blob_area,
};
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph as rasterize_glyph};
use moji_kage_format::GlyphStore as ComponentStore;
use moji_kage_format::doc::{KageEntry, KageGlyph};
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

fn default_structural_score() -> f32 {
    1.0
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct QualityReport {
    pub iou: f32,
    pub dice: f32,
    pub chamfer_kage: f32,
    pub max_missing_blob: usize,
    pub max_extra_blob: usize,
    pub cc_diff: isize,
    #[serde(default)]
    pub topology: crate::Topology,
    #[serde(default)]
    pub landmarks: crate::LandmarkErrors,
    #[serde(default)]
    pub connectivity: crate::Connectivity,
    pub stroke_count: usize,
    pub component_count: usize,
    #[serde(default)]
    pub tiny_stroke_count: usize,
    #[serde(default = "default_structural_score")]
    pub structural_score: f32,
    pub composite_score: f32,
    #[serde(default)]
    pub local_worst_tile_err: f32,
    #[serde(default)]
    pub local_worst_extra_px: usize,
    #[serde(default)]
    pub naturalness: moji_kage_format::NaturalnessSummary,
    pub status: TriageStatus,
}

/// Slide a 16x16 window (stride 8) across 128x128 binary masks to catch localized
/// anomalies (e.g. a spurious uroko or spike) hidden inside a high global IoU.
pub fn compute_local_worst_tile_error(t_bin_128: &[bool], r_bin_128: &[bool]) -> (f32, usize) {
    if t_bin_128.len() < 128 * 128 || r_bin_128.len() < 128 * 128 {
        return (0.0, 0);
    }
    let mut max_tile_err = 0.0f32;
    let mut max_extra_px = 0usize;
    let mut y0 = 0usize;
    while y0 <= 112 {
        let mut x0 = 0usize;
        while x0 <= 112 {
            let mut t_px = 0usize;
            let mut r_px = 0usize;
            let mut miss_px = 0usize;
            let mut extra_px = 0usize;
            for dy in 0..16usize {
                let row = (y0 + dy) * 128 + x0;
                for dx in 0..16usize {
                    let tb = t_bin_128[row + dx];
                    let rb = r_bin_128[row + dx];
                    if tb {
                        t_px += 1;
                    }
                    if rb {
                        r_px += 1;
                    }
                    if tb && !rb {
                        miss_px += 1;
                    } else if rb && !tb {
                        extra_px += 1;
                    }
                }
            }
            if t_px + r_px >= 12 {
                let err = (miss_px + extra_px) as f32 / 256.0;
                if err > max_tile_err {
                    max_tile_err = err;
                }
            }
            if extra_px > max_extra_px {
                max_extra_px = extra_px;
            }
            x0 += 8;
        }
        y0 += 8;
    }
    (max_tile_err, max_extra_px)
}

pub fn count_tiny_strokes(glyph: &KageGlyph, max_chord_kage: f32) -> usize {
    glyph
        .entries
        .iter()
        .filter(|e| match e {
            KageEntry::Stroke(s) if s.points.len() >= 2 => {
                let chord = s.points[0].dist(*s.points.last().unwrap());
                let poly_len: f32 = s.points.windows(2).map(|w| w[0].dist(w[1])).sum();
                chord < max_chord_kage && poly_len < max_chord_kage * 1.35
            }
            _ => false,
        })
        .count()
}

#[cfg(feature = "native")]
pub fn bunsen_production_style_params(style: FontStyle) -> StyleParams {
    use std::sync::OnceLock;
    const PRESET_MINCHO_V10_JSON: &str =
        include_str!("../../../presets/mincho-v10-bunsen.json");
    const PRESET_GOTHIC_V7_JSON: &str =
        include_str!("../../../presets/gothic-v7-bunsen.json");

    fn parse_preset<T: serde::de::DeserializeOwned>(json: &str, label: &str) -> T {
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(json)
            && let Some(inner) = v.get("params")
        {
            return serde_json::from_value(inner.clone())
                .unwrap_or_else(|e| panic!("failed to parse {label} params: {e}"));
        }
        serde_json::from_str(json).unwrap_or_else(|e| panic!("failed to parse {label}: {e}"))
    }

    static MINCHO_PARAMS: OnceLock<moji_kage_engine::MinchoParams> = OnceLock::new();
    static GOTHIC_PARAMS: OnceLock<moji_kage_engine::GothicParams> = OnceLock::new();

    StyleParams {
        style,
        mincho: *MINCHO_PARAMS
            .get_or_init(|| parse_preset(PRESET_MINCHO_V10_JSON, "mincho-v10-bunsen")),
        gothic: *GOTHIC_PARAMS
            .get_or_init(|| parse_preset(PRESET_GOTHIC_V7_JSON, "gothic-v7-bunsen")),
        wireframe_half_width: 1.6,
    }
}

pub fn evaluate_kage_with_params(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    store: &dyn ComponentStore,
    params: StyleParams,
) -> QualityReport {
    let rendered_128 = rasterize_glyph(glyph, store, params, 128);
    let tiny = count_tiny_strokes(glyph, 9.0);
    let naturalness = moji_kage_format::analyze_kage_doc(glyph, store).summary;
    evaluate_rendered_128_with_naturalness(
        target,
        &rendered_128,
        glyph.stroke_count(),
        glyph.component_count(),
        tiny,
        naturalness,
    )
}

pub fn evaluate_kage(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> QualityReport {
    evaluate_kage_with_params(target, glyph, store, StyleParams::for_style(style))
}

pub fn evaluate_rendered_128(
    target: &TargetGlyph,
    rendered_128: &[f32],
    stroke_count: usize,
    component_count: usize,
) -> QualityReport {
    evaluate_rendered_128_with_naturalness(
        target,
        rendered_128,
        stroke_count,
        component_count,
        0,
        moji_kage_format::NaturalnessSummary::default(),
    )
}

/// Connectivity only, for rejecting local edits before computing the full score.
pub fn connectivity_128(target: &TargetGlyph, rendered: &[f32]) -> crate::Connectivity {
    let binary = |m: &[f32]| m.iter().map(|&v| v >= 0.40).collect::<Vec<_>>();
    crate::landmarks::connectivity(&binary(&target.features_128.ink), &binary(rendered))
}

pub fn evaluate_rendered_128_detailed(
    target: &TargetGlyph,
    rendered_128: &[f32],
    stroke_count: usize,
    component_count: usize,
    tiny_stroke_count: usize,
) -> QualityReport {
    evaluate_rendered_128_with_naturalness(
        target,
        rendered_128,
        stroke_count,
        component_count,
        tiny_stroke_count,
        moji_kage_format::NaturalnessSummary::default(),
    )
}

pub fn evaluate_rendered_128_with_naturalness(
    target: &TargetGlyph,
    rendered_128: &[f32],
    stroke_count: usize,
    component_count: usize,
    tiny_stroke_count: usize,
    naturalness: moji_kage_format::NaturalnessSummary,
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
    let target_bin: Vec<_> = t64.iter().map(|&v| v >= thr).collect();
    let cc_diff = r_cc as isize - connected_components(&target_bin, 64, 64).1 as isize;
    let topology = crate::topology::differences(t128, rendered_128).summary();

    let chamfer_score = (1.0 - chamfer_kage / 14.0).clamp(0.0, 1.0);
    let blob_penalty = ((max_missing_blob + max_extra_blob) as f32 / 140.0).clamp(0.0, 1.0);

    let budget = match target.script_hint {
        ScriptHint::Kana | ScriptHint::Kuzushiji => {
            (target.features_64.ink_ratio * 95.0).clamp(8.0, 24.0)
        }
        ScriptHint::Kanji | ScriptHint::Unknown => {
            (target.features_64.ink_ratio * 140.0).clamp(12.0, 42.0)
        }
    };
    let excess_pen = ((stroke_count as f32 - budget).max(0.0) / 40.0).clamp(0.0, 0.45);
    let tiny_pen = (tiny_stroke_count.saturating_sub(2) as f32 / 18.0).clamp(0.0, 0.35);
    let comp_bonus = if component_count > 0 { 0.08 } else { 0.0 };
    // Whole marks carry more weight than small changes in contact at 64 px.
    let topology_pen = 0.20 * topology.missing_marks as f32
        + 0.10 * (topology.opened_counters + topology.new_counters) as f32;
    let nat_pen = 1.0 - naturalness.naturalness_score;
    let structural_score = (0.92 - excess_pen - tiny_pen + comp_bonus
        - topology_pen
        - 0.55 * nat_pen
        - 0.01 * cc_diff.unsigned_abs().min(5) as f32)
        .clamp(0.0, 1.0);

    let (local_worst_tile_err, local_worst_extra_px) =
        compute_local_worst_tile_error(&t_bin_128, &r_bin_128);
    let local_pen = (local_worst_tile_err / 0.65).clamp(0.0, 1.0);

    let composite_score = (0.56 * iou
        + 0.19 * chamfer_score
        + 0.07 * (1.0 - blob_penalty)
        + 0.06 * (1.0 - local_pen)
        + 0.12 * structural_score)
        .clamp(0.0, 1.0);

    let status = if iou >= 0.78
        && max_missing_blob <= 18
        && max_extra_blob <= 22
        && stroke_count <= 45
        && tiny_stroke_count <= 4
        && topology.errors() == 0
        && naturalness.p0_count == 0
        && local_worst_tile_err <= 0.42
    {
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
        topology,
        connectivity: crate::landmarks::connectivity(&t_bin_128, &r_bin_128),
        landmarks: crate::landmarks::differences(&target.features_128.skeleton, rendered_128),
        stroke_count,
        component_count,
        tiny_stroke_count,
        structural_score,
        composite_score,
        local_worst_tile_err,
        local_worst_extra_px,
        naturalness,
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

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::build_target_glyph;
    use moji_kage_format::MemoryGlyphStore;
    use moji_kage_format::doc::parse_kage_doc;

    #[cfg(feature = "native")]
    #[test]
    fn bunsen_production_presets_load_and_evaluate() {
        let mincho = bunsen_production_style_params(FontStyle::Mincho);
        let gothic = bunsen_production_style_params(FontStyle::Gothic);
        assert_eq!(mincho.style, FontStyle::Mincho);
        assert_eq!(gothic.style, FontStyle::Gothic);
        // Wave 2 Kana params must be embedded via mincho-v10-bunsen.json
        assert_eq!(mincho.mincho.kana_chain_smooth, 1.0);
        assert_eq!(mincho.mincho.kana_dense_damp, 0.4);

        let store = MemoryGlyphStore::new();
        let glyph = parse_kage_doc(
            "1:12:13:50:30:50:170$1:2:2:50:30:150:30$1:22:23:150:30:150:170$1:2:2:50:100:150:100$1:2:2:50:170:150:170",
        )
        .unwrap();
        let ink = rasterize_glyph(&glyph, &store, mincho, 128);
        let target = build_target_glyph("bunsen-box", ink, ScriptHint::Kanji, 0.4, 1, false);
        let rep = evaluate_kage_with_params(&target, &glyph, &store, mincho);
        assert!(rep.iou > 0.99, "expected near-exact IoU, got {}", rep.iou);
        assert_eq!(rep.status, TriageStatus::HighConfidence);
    }
}

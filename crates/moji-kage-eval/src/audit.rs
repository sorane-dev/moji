use std::collections::{BTreeMap, HashMap};
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};

use moji_kage_engine::{MinchoParams, RenderOptions, render_strokes};
use moji_kage_format::{ExpandedStroke, GlyphStore, expand_glyph};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use skrifa::GlyphId;

use crate::EvalError;
use crate::corpus::{SourceSet, stroke_features};
use crate::metrics::{
    GapCause, chamfer_and_hausdorff95, compute_ious, compute_ssim, count_enclosed_counters,
};
use crate::raster::{ContactSheetRow, rasterize_kage_path, render_contact_sheet, write_png_rgba};
use crate::ref_font::RefFont;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FontCoverageSummary {
    pub source: String,
    pub cmap_cps: usize,
    pub ivs_mappings: usize,
    pub distinct_reachable_gids: usize,
    pub matched_total: usize,
    pub evaluated: usize,
    pub ref_empty: usize,
    pub kage_empty: usize,
    pub with_missing_refs: usize,
    pub unmatched: usize,
    pub match_kind_counts: BTreeMap<String, usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AuditCohortStats {
    pub count: usize,
    pub mean_iou: f64,
    pub p10_iou: f64,
    pub median_iou: f64,
    pub p90_iou: f64,
    pub mean_aligned_iou: f64,
    pub mean_chamfer_px: f64,
    pub mean_ink_diff: f64,
    pub mean_counter_preservation: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AuditSummaryReport {
    pub ipamj_total: AuditCohortStats,
    pub ipamj_kanji_clean: AuditCohortStats,
    pub acgjm_total: Option<AuditCohortStats>,
    pub acgjm_clean: Option<AuditCohortStats>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub acgjm_ai: Option<AuditCohortStats>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub acgjm_ai_review: Option<AuditCohortStats>,
    pub nonkanji_fullwidth: AuditCohortStats,
    pub nonkanji_halfwidth: AuditCohortStats,
    pub used_99_stretch: AuditCohortStats,
    pub used_box_transform: AuditCohortStats,
    pub data_defects_count: usize,
    pub data_defect_ids: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AuditCoverageReport {
    pub ipamj: FontCoverageSummary,
    pub acgjm: Option<FontCoverageSummary>,
    pub summary: AuditSummaryReport,
}

#[derive(Serialize)]
struct CoverageJson<'a> {
    ipamj: &'a FontCoverageSummary,
    acgjm: Option<&'a FontCoverageSummary>,
}

fn compute_cohort_stats(rows: &[&AuditRow]) -> AuditCohortStats {
    let n = rows.len();
    if n == 0 {
        return AuditCohortStats {
            count: 0,
            mean_iou: 0.0,
            p10_iou: 0.0,
            median_iou: 0.0,
            p90_iou: 0.0,
            mean_aligned_iou: 0.0,
            mean_chamfer_px: 0.0,
            mean_ink_diff: 0.0,
            mean_counter_preservation: 0.0,
        };
    }

    let mut ious: Vec<f64> = Vec::with_capacity(n);
    let mut sum_iou = 0.0;
    let mut sum_aln = 0.0;
    let mut sum_cham = 0.0;
    let mut sum_ink = 0.0;
    let mut sum_cp = 0.0;

    for r in rows {
        ious.push(r.iou);
        sum_iou += r.iou;
        sum_aln += r.aligned_iou;
        sum_cham += r.chamfer_px;
        sum_ink += r.ink_diff;
        sum_cp += r.counter_preservation;
    }
    ious.sort_by(f64::total_cmp);
    let q = |p: f64| -> f64 {
        let idx = ((p * (n - 1) as f64).round() as usize).min(n - 1);
        ious[idx]
    };

    let nf = n as f64;
    AuditCohortStats {
        count: n,
        mean_iou: sum_iou / nf,
        p10_iou: q(0.10),
        median_iou: q(0.50),
        p90_iou: q(0.90),
        mean_aligned_iou: sum_aln / nf,
        mean_chamfer_px: sum_cham / nf,
        mean_ink_diff: sum_ink / nf,
        mean_counter_preservation: sum_cp / nf,
    }
}

fn build_summary_report(rows: &[AuditRow], has_acgjm: bool) -> AuditSummaryReport {
    let is_clean = |r: &AuditRow| r.missing_ref_count == 0 && r.stroke_count > 0;
    let is_ipamj_kanji = |r: &AuditRow| {
        r.source == SourceSet::Ipamj && matches!(r.match_kind.as_str(), "post_jmj" | "ivs_post_jmj")
    };

    let ipamj_total_rows: Vec<&AuditRow> = rows
        .iter()
        .filter(|r| r.source == SourceSet::Ipamj)
        .collect();
    let ipamj_kanji_clean_rows: Vec<&AuditRow> = rows
        .iter()
        .filter(|r| is_ipamj_kanji(r) && is_clean(r))
        .collect();
    let nonkanji_fullwidth_rows: Vec<&AuditRow> = rows
        .iter()
        .filter(|r| {
            r.source == SourceSet::Ipamj
                && !is_ipamj_kanji(r)
                && is_clean(r)
                && r.ref_advance_width >= 1500
        })
        .collect();
    let nonkanji_halfwidth_rows: Vec<&AuditRow> = rows
        .iter()
        .filter(|r| {
            r.source == SourceSet::Ipamj
                && !is_ipamj_kanji(r)
                && is_clean(r)
                && r.ref_advance_width < 1500
        })
        .collect();
    let stretch_rows: Vec<&AuditRow> = rows
        .iter()
        .filter(|r| r.used_99_stretch && is_clean(r))
        .collect();
    let box_xform_rows: Vec<&AuditRow> = rows
        .iter()
        .filter(|r| r.used_box_transform && is_clean(r))
        .collect();

    let (acgjm_total, acgjm_clean, acgjm_ai, acgjm_ai_review) = if has_acgjm {
        let gj_total: Vec<&AuditRow> = rows
            .iter()
            .filter(|r| r.source == SourceSet::Acgjm)
            .collect();
        let gj_clean: Vec<&AuditRow> = rows
            .iter()
            .filter(|r| r.source == SourceSet::Acgjm && r.match_kind == "post_jgj" && is_clean(r))
            .collect();
        let gj_ai: Vec<&AuditRow> = rows
            .iter()
            .filter(|r| r.source == SourceSet::Acgjm && r.match_kind.starts_with("ai_jgj"))
            .collect();
        let gj_ai_rev: Vec<&AuditRow> = rows
            .iter()
            .filter(|r| r.source == SourceSet::Acgjm && r.match_kind == "ai_jgj_review")
            .collect();
        (
            Some(compute_cohort_stats(&gj_total)),
            Some(compute_cohort_stats(&gj_clean)),
            (!gj_ai.is_empty()).then(|| compute_cohort_stats(&gj_ai)),
            (!gj_ai_rev.is_empty()).then(|| compute_cohort_stats(&gj_ai_rev)),
        )
    } else {
        (None, None, None, None)
    };

    let mut data_defect_ids: Vec<String> = rows
        .iter()
        .filter(|r| !is_clean(r))
        .map(|r| {
            let src = match r.source {
                SourceSet::Ipamj => "IPAmj",
                SourceSet::Acgjm => "acgjm",
            };
            format!("{src}:{}", r.kage_name)
        })
        .collect();
    data_defect_ids.sort();

    AuditSummaryReport {
        ipamj_total: compute_cohort_stats(&ipamj_total_rows),
        ipamj_kanji_clean: compute_cohort_stats(&ipamj_kanji_clean_rows),
        acgjm_total,
        acgjm_clean,
        acgjm_ai,
        acgjm_ai_review,
        nonkanji_fullwidth: compute_cohort_stats(&nonkanji_fullwidth_rows),
        nonkanji_halfwidth: compute_cohort_stats(&nonkanji_halfwidth_rows),
        used_99_stretch: compute_cohort_stats(&stretch_rows),
        used_box_transform: compute_cohort_stats(&box_xform_rows),
        data_defects_count: data_defect_ids.len(),
        data_defect_ids,
    }
}

#[derive(Debug, Clone)]
pub(crate) struct AuditTarget {
    pub(crate) source: SourceSet,
    pub(crate) gid: GlyphId,
    pub(crate) ref_name: String,
    pub(crate) kage_name: String,
    pub(crate) match_kind: String,
    pub(crate) cp_str: String,
    pub(crate) unicode_block: String,
    pub(crate) is_ivs: bool,
    pub(crate) ref_advance_width: u16,
}

#[derive(Debug, Clone)]
pub struct AuditRow {
    pub source: SourceSet,
    pub gid: u32,
    pub ref_name: String,
    pub kage_name: String,
    pub match_kind: String,
    pub cp_str: String,
    pub unicode_block: String,
    pub is_ivs: bool,
    pub ref_advance_width: u16,
    pub stroke_count: usize,
    pub ref_count: usize,
    pub missing_ref_count: usize,
    pub truncated_depth: bool,
    pub used_99_stretch: bool,
    pub used_99_opt_stretch: bool,
    pub used_box_transform: bool,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub has_oob_coords: bool,
    pub iou: f64,
    pub soft_iou: f64,
    pub aligned_iou: f64,
    pub best_dx_kage: f64,
    pub best_dy_kage: f64,
    pub best_scale: f64,
    pub chamfer_px: f64,
    pub hausdorff95_px: f64,
    pub ssim: f64,
    pub ink_gen: f64,
    pub ink_ref: f64,
    pub ink_diff: f64,
    pub centroid_dx: f64,
    pub centroid_dy: f64,
    pub bbox_dw: f64,
    pub bbox_dh: f64,
    pub gen_bbox: [f64; 4],
    pub ref_bbox: [f64; 4],
    pub counters_gen_128: usize,
    pub counters_ref_128: usize,
    pub counters_gen_24: usize,
    pub counters_ref_24: usize,
    pub counter_preservation: f64,
    pub gap_cause: GapCause,
    pub naturalness_p0: u16,
    pub naturalness_p1: u16,
    pub naturalness_score: f64,
}

pub(crate) fn classify_block(ch: char) -> &'static str {
    let cp = ch as u32;
    if cp < 0x80 {
        "ASCII"
    } else if (0x3040..=0x30FF).contains(&cp) || (0x31F0..=0x31FF).contains(&cp) {
        "Kana"
    } else if (0x3000..=0x303F).contains(&cp) {
        "CJK_Sym"
    } else if (0x3400..=0x4DBF).contains(&cp) {
        "CJK_ExtA"
    } else if (0x4E00..=0x9FFF).contains(&cp) {
        "CJK_URO"
    } else if (0xF900..=0xFAFF).contains(&cp) || (0x2F800..=0x2FA1F).contains(&cp) {
        "CJK_Compat"
    } else if (0x20000..=0x3FFFF).contains(&cp) {
        "CJK_SIP_TIP"
    } else if (0xE000..=0xF8FF).contains(&cp) || cp >= 0xF0000 {
        "PUA"
    } else {
        "Other"
    }
}

struct GidReachability {
    base_cps: Vec<char>,
    ivs_pairs: Vec<(char, char)>,
}

pub(crate) fn collect_font_targets<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    source: SourceSet,
    ai_match_kinds: Option<&HashMap<String, String>>,
) -> (Vec<AuditTarget>, FontCoverageSummary) {
    let rev_post = ref_font.reverse_post_names();
    let mut by_gid: BTreeMap<u32, GidReachability> = BTreeMap::new();

    let mut cmap_cps = 0usize;
    for (ch, gid) in ref_font.codepoint_mappings() {
        cmap_cps += 1;
        by_gid
            .entry(gid.to_u32())
            .or_insert_with(|| GidReachability {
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
                .or_insert_with(|| GidReachability {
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
        let (cp_str, unicode_block, is_ivs) = if let Some(&cp) = reach.base_cps.first() {
            (
                format!("U+{:04X}", cp as u32),
                classify_block(cp).to_string(),
                false,
            )
        } else if let Some(&(b, vs)) = reach.ivs_pairs.first() {
            (
                format!("U+{:04X}_U+{:04X}", b as u32, vs as u32),
                classify_block(b).to_string(),
                true,
            )
        } else {
            continue;
        };

        let resolved: Option<(String, &str)> = match source {
            SourceSet::Ipamj => {
                if let Some(rest) = post_nm.strip_prefix("mj")
                    && rest.len() == 6
                    && rest.chars().all(|c| c.is_ascii_digit())
                    && store.get(&format!("jmj-{rest}")).is_some()
                {
                    let kind = if reach.base_cps.is_empty() {
                        "ivs_post_jmj"
                    } else {
                        "post_jmj"
                    };
                    Some((format!("jmj-{rest}"), kind))
                } else if let Some(kname) = reach.ivs_pairs.iter().find_map(|&(b, vs)| {
                    let cand = format!("u{:04x}-u{:04x}", b as u32, vs as u32);
                    store.get(&cand).map(|_| cand)
                }) {
                    Some((kname, "ivs_u_fallback"))
                } else if let Some(kname) = reach.base_cps.iter().find_map(|&cp| {
                    let plain = format!("u{:04x}", cp as u32);
                    if store.get(&plain).is_some() {
                        return Some(plain);
                    }
                    let j_var = format!("u{:04x}-j", cp as u32);
                    if store.get(&j_var).is_some() {
                        return Some(j_var);
                    }
                    None
                }) {
                    Some((kname, "ucp_fallback"))
                } else {
                    None
                }
            }
            SourceSet::Acgjm => {
                if let Some(rest) = post_nm.strip_prefix("gj")
                    && rest.len() == 6
                    && rest.chars().all(|c| c.is_ascii_digit())
                    && store.get(&format!("jgj-{rest}")).is_some()
                {
                    let kname = format!("jgj-{rest}");
                    let kind = ai_match_kinds
                        .and_then(|m| m.get(&kname).map(String::as_str))
                        .unwrap_or("post_jgj");
                    Some((kname, kind))
                } else if let Some(kname) = reach.base_cps.iter().find_map(|&cp| {
                    let plain = format!("u{:04x}", cp as u32);
                    store.get(&plain).map(|_| plain)
                }) {
                    Some((kname, "ucp_fallback"))
                } else {
                    None
                }
            }
        };

        if let Some((kage_name, kind)) = resolved {
            *match_kind_counts.entry(kind.to_string()).or_insert(0) += 1;
            targets.push(AuditTarget {
                source,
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
                ref_advance_width: ref_font.advance_width(gid),
            });
        } else {
            unmatched += 1;
            *match_kind_counts
                .entry("unmatched".to_string())
                .or_insert(0) += 1;
        }
    }

    let summary = FontCoverageSummary {
        source: match source {
            SourceSet::Ipamj => "IPAmj".to_string(),
            SourceSet::Acgjm => "acgjm".to_string(),
        },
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

pub(crate) fn mask_geometry_kage(mask: &[u8], side: usize) -> (f64, f64, f64, f64, f64, [f64; 4]) {
    let mut mass = 0.0;
    let mut sx = 0.0;
    let mut sy = 0.0;
    let mut x0 = side;
    let mut y0 = side;
    let mut x1 = 0usize;
    let mut y1 = 0usize;

    for y in 0..side {
        for x in 0..side {
            let m = mask[y * side + x];
            let v = f64::from(m) / 255.0;
            mass += v;
            sx += v * x as f64;
            sy += v * y as f64;
            if m >= 128 {
                x0 = x0.min(x);
                y0 = y0.min(y);
                x1 = x1.max(x);
                y1 = y1.max(y);
            }
        }
    }

    let ink = mass / (side * side) as f64;
    let scale = 200.0 / side as f64;
    let (cx, cy) = if mass > 1e-6 {
        ((sx / mass) * scale, (sy / mass) * scale)
    } else {
        (100.0, 100.0)
    };
    let (bw, bh, bbox) = if x1 >= x0 && y1 >= y0 {
        (
            (x1 - x0 + 1) as f64 / side as f64,
            (y1 - y0 + 1) as f64 / side as f64,
            [
                x0 as f64 * scale,
                y0 as f64 * scale,
                (x1 + 1) as f64 * scale,
                (y1 + 1) as f64 * scale,
            ],
        )
    } else {
        (0.0, 0.0, [0.0, 0.0, 0.0, 0.0])
    };
    (ink, cx, cy, bw, bh, bbox)
}

fn downsample_64(mask128: &[u8]) -> [bool; 64 * 64] {
    let mut out = [false; 64 * 64];
    for py in 0..64 {
        let y0 = py * 2;
        for px in 0..64 {
            let x0 = px * 2;
            let sum = u16::from(mask128[y0 * 128 + x0])
                + u16::from(mask128[y0 * 128 + x0 + 1])
                + u16::from(mask128[(y0 + 1) * 128 + x0])
                + u16::from(mask128[(y0 + 1) * 128 + x0 + 1]);
            if sum >= 512 {
                out[py * 64 + px] = true;
            }
        }
    }
    out
}

pub(crate) fn fast_aligned_iou_64(
    gen_128: &[u8],
    ref_128: &[u8],
    raw_iou: f64,
) -> (f64, f64, f64, f64) {
    if raw_iou >= 0.76 {
        return (raw_iou, 0.0, 0.0, 1.0);
    }
    let gen_64 = downsample_64(gen_128);
    let ref_64 = downsample_64(ref_128);

    let mut best_iou = raw_iou;
    let mut best_dx = 0_i32;
    let mut best_dy = 0_i32;
    let mut best_scale = 1.0_f64;

    let half = 32.0_f64;
    for &scale in &[0.95_f64, 1.0, 1.05] {
        for &dy in &[-4_i32, -2, 0, 2, 4] {
            for &dx in &[-4_i32, -2, 0, 2, 4] {
                let mut inter = 0u32;
                let mut union = 0u32;
                for y in 0..64 {
                    let sy = ((y as f64 - dy as f64 - half) / scale + half).round() as i32;
                    let sy_ok = (0..64).contains(&sy);
                    for x in 0..64 {
                        let sx = ((x as f64 - dx as f64 - half) / scale + half).round() as i32;
                        let gb = if sy_ok && (0..64).contains(&sx) {
                            gen_64[sy as usize * 64 + sx as usize]
                        } else {
                            false
                        };
                        let rb = ref_64[y * 64 + x];
                        if gb && rb {
                            inter += 1;
                        }
                        if gb || rb {
                            union += 1;
                        }
                    }
                }
                if union > 0 {
                    let cand = f64::from(inter) / f64::from(union);
                    if cand > best_iou {
                        best_iou = cand;
                        best_dx = dx;
                        best_dy = dy;
                        best_scale = scale;
                    }
                }
            }
        }
    }

    let kage_per_px64 = 200.0 / 64.0;
    (
        best_iou,
        f64::from(best_dx) * kage_per_px64,
        f64::from(best_dy) * kage_per_px64,
        best_scale,
    )
}

pub(crate) fn has_oob(strokes: &[ExpandedStroke]) -> bool {
    strokes.iter().any(|s| {
        s.all_points()
            .iter()
            .any(|p| p.x < -20.0 || p.x > 220.0 || p.y < -20.0 || p.y > 220.0)
    })
}

enum EvalOutcome {
    RefEmpty(SourceSet),
    Evaluated(Box<AuditRow>),
}

/// Use the editor's document expansion and per-stroke fill for AI glyphs.
/// Standard Fit-Gap IoU still uses the common 0.5 threshold for every cohort.
pub fn catalog_mask<S: GlyphStore>(
    store: &S,
    name: &str,
    params: MinchoParams,
    size: u32,
) -> Option<Vec<u8>> {
    let doc = moji_kage_format::doc::parse_kage_doc(store.get(name)?).ok()?;
    let mut style = moji_kage_engine::StyleParams::mincho();
    style.mincho = params;
    Some(
        moji_kage_engine::raster::rasterize_doc_glyph(&doc, store, style, size)
            .into_iter()
            .map(|v| (v * 255.).round() as u8)
            .collect(),
    )
}

/// Use the editor's document expansion and per-stroke fill for Gothic AI glyphs.
pub fn catalog_gothic_mask<S: GlyphStore>(
    store: &S,
    name: &str,
    params: moji_kage_engine::GothicParams,
    size: u32,
) -> Option<Vec<u8>> {
    let doc = moji_kage_format::doc::parse_kage_doc(store.get(name)?).ok()?;
    let mut style = moji_kage_engine::StyleParams::gothic();
    style.gothic = params;
    Some(
        moji_kage_engine::raster::rasterize_doc_glyph(&doc, store, style, size)
            .into_iter()
            .map(|v| (v * 255.).round() as u8)
            .collect(),
    )
}

/// The image-only part of a Mincho fit/gap audit, independent of KAGE structure.
#[derive(Debug, Clone, Serialize)]
pub struct MaskFit {
    pub iou: f64,
    pub soft_iou: f64,
    pub aligned_iou: f64,
    pub best_dx_kage: f64,
    pub best_dy_kage: f64,
    pub best_scale: f64,
    pub chamfer_px: f64,
    pub hausdorff95_px: f64,
    pub ssim: f64,
    pub ink_gen: f64,
    pub ink_ref: f64,
    pub ink_diff: f64,
    pub centroid_dx: f64,
    pub centroid_dy: f64,
    pub bbox_dw: f64,
    pub bbox_dh: f64,
    pub gen_bbox: [f64; 4],
    pub ref_bbox: [f64; 4],
    pub counters_gen_128: usize,
    pub counters_ref_128: usize,
    pub counters_gen_24: usize,
    pub counters_ref_24: usize,
    pub counter_preservation: f64,
    pub gap_cause: GapCause,
}

/// Use the same raster sizes, alignment and scoring for generated KAGE
/// contours and compiled fonts. A malformed raster is not a blank glyph.
pub fn compare_mincho_masks(
    gen_128: &[u8],
    ref_128: &[u8],
    gen_24: &[u8],
    ref_24: &[u8],
) -> Option<MaskFit> {
    if gen_128.len() != 128 * 128
        || ref_128.len() != 128 * 128
        || gen_24.len() != 24 * 24
        || ref_24.len() != 24 * 24
    {
        return None;
    }
    let (ink_ref, cx_r, cy_r, bw_r, bh_r, ref_bbox) = mask_geometry_kage(ref_128, 128);
    let (cr_128, _) = count_enclosed_counters(ref_128, 128);
    let (cr_24, _) = count_enclosed_counters(ref_24, 24);

    let (iou, soft_iou) = compute_ious(gen_128, ref_128);
    let (chamfer_px, hausdorff95_px) = chamfer_and_hausdorff95(gen_128, ref_128, 128);
    let ssim = compute_ssim(gen_128, ref_128, 128);
    let (ink_gen, cx_g, cy_g, bw_g, bh_g, gen_bbox) = mask_geometry_kage(gen_128, 128);
    let ink_diff = ink_gen - ink_ref;

    let (cg_128, _) = count_enclosed_counters(gen_128, 128);
    let (cg_24, _) = count_enclosed_counters(gen_24, 24);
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
        fast_aligned_iou_64(gen_128, ref_128, iou);

    let gap_cause = if iou >= 0.76 && chamfer_px <= 2.2 {
        GapCause::GoodFit
    } else if aligned_iou - iou >= 0.08 {
        GapCause::FrameOrPlacement
    } else if aligned_iou >= 0.68 && (ink_diff.abs() >= 0.035 || chamfer_px <= 3.0) {
        GapCause::StyleParameter
    } else if aligned_iou < 0.56 && chamfer_px > 4.2 {
        GapCause::KageStructure
    } else {
        GapCause::StrokeRendering
    };

    Some(MaskFit {
        iou,
        soft_iou,
        aligned_iou,
        best_dx_kage,
        best_dy_kage,
        best_scale,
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
        gen_bbox,
        ref_bbox,
        counters_gen_128: cg_128,
        counters_ref_128: cr_128,
        counters_gen_24: cg_24,
        counters_ref_24: cr_24,
        counter_preservation,
        gap_cause,
    })
}

fn evaluate_target<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    target: &AuditTarget,
    opts: &RenderOptions,
) -> Result<EvalOutcome, EvalError> {
    let ref_path = ref_font.extract_kage_outline(target.gid)?;
    if ref_path.elements().is_empty() {
        return Ok(EvalOutcome::RefEmpty(target.source));
    }

    let exp = expand_glyph(store, &target.kage_name, opts.max_depth);
    let ref_128 = rasterize_kage_path(&ref_path, 128);
    let ref_24 = rasterize_kage_path(&ref_path, 24);

    if exp.strokes.is_empty() {
        let (ink_ref, cx_r, cy_r, bw_r, bh_r, ref_bbox) = mask_geometry_kage(&ref_128, 128);
        let (cr_128, _) = count_enclosed_counters(&ref_128, 128);
        let (cr_24, _) = count_enclosed_counters(&ref_24, 24);

        return Ok(EvalOutcome::Evaluated(Box::new(AuditRow {
            source: target.source,
            gid: target.gid.to_u32(),
            ref_name: target.ref_name.clone(),
            kage_name: target.kage_name.clone(),
            match_kind: target.match_kind.clone(),
            cp_str: target.cp_str.clone(),
            unicode_block: target.unicode_block.clone(),
            is_ivs: target.is_ivs,
            ref_advance_width: target.ref_advance_width,
            stroke_count: 0,
            ref_count: exp.ref_count,
            missing_ref_count: exp.missing_refs.len(),
            truncated_depth: exp.truncated_depth,
            used_99_stretch: exp.used_99_stretch,
            used_99_opt_stretch: exp.used_99_opt_stretch,
            used_box_transform: exp.used_box_transform,
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            has_oob_coords: false,
            iou: 0.0,
            soft_iou: 0.0,
            aligned_iou: 0.0,
            best_dx_kage: 0.0,
            best_dy_kage: 0.0,
            best_scale: 1.0,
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
            gen_bbox: [0.0; 4],
            ref_bbox,
            counters_gen_128: 0,
            counters_ref_128: cr_128,
            counters_gen_24: 0,
            counters_ref_24: cr_24,
            counter_preservation: if cr_128 == 0 && cr_24 == 0 { 1.0 } else { 0.0 },
            gap_cause: GapCause::KageStructure,
            naturalness_p0: 0,
            naturalness_p1: 0,
            naturalness_score: 1.0,
        })));
    }

    let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
    let has_oob_coords = has_oob(&exp.strokes);

    let gen_path = render_strokes(&exp.strokes, opts).unwrap_or_default();
    let mask = |size| {
        if target.match_kind.starts_with("ai_jgj_")
            && let Some(ink) = catalog_mask(store, &target.kage_name, opts.params, size)
        {
            return ink;
        }
        rasterize_kage_path(&gen_path, size)
    };
    let gen_128 = mask(128);
    let gen_24 = mask(24);

    let fit = compare_mincho_masks(&gen_128, &ref_128, &gen_24, &ref_24)
        .expect("KAGE rasterizer returns the requested dimensions");
    let nat =
        moji_kage_format::analyze_expanded_strokes(&exp.strokes, exp.ref_count, false).summary;

    Ok(EvalOutcome::Evaluated(Box::new(AuditRow {
        source: target.source,
        gid: target.gid.to_u32(),
        ref_name: target.ref_name.clone(),
        kage_name: target.kage_name.clone(),
        match_kind: target.match_kind.clone(),
        cp_str: target.cp_str.clone(),
        unicode_block: target.unicode_block.clone(),
        is_ivs: target.is_ivs,
        ref_advance_width: target.ref_advance_width,
        stroke_count: exp.strokes.len(),
        ref_count: exp.ref_count,
        missing_ref_count: exp.missing_refs.len(),
        truncated_depth: exp.truncated_depth,
        used_99_stretch: exp.used_99_stretch,
        used_99_opt_stretch: exp.used_99_opt_stretch,
        used_box_transform: exp.used_box_transform,
        has_quad,
        has_bend_otsu,
        has_cubic,
        has_vert_sweep,
        has_oob_coords,
        iou: fit.iou,
        soft_iou: fit.soft_iou,
        aligned_iou: fit.aligned_iou,
        best_dx_kage: fit.best_dx_kage,
        best_dy_kage: fit.best_dy_kage,
        best_scale: fit.best_scale,
        chamfer_px: fit.chamfer_px,
        hausdorff95_px: fit.hausdorff95_px,
        ssim: fit.ssim,
        ink_gen: fit.ink_gen,
        ink_ref: fit.ink_ref,
        ink_diff: fit.ink_diff,
        centroid_dx: fit.centroid_dx,
        centroid_dy: fit.centroid_dy,
        bbox_dw: fit.bbox_dw,
        bbox_dh: fit.bbox_dh,
        gen_bbox: fit.gen_bbox,
        ref_bbox: fit.ref_bbox,
        counters_gen_128: fit.counters_gen_128,
        counters_ref_128: fit.counters_ref_128,
        counters_gen_24: fit.counters_gen_24,
        counters_ref_24: fit.counters_ref_24,
        counter_preservation: fit.counter_preservation,
        gap_cause: fit.gap_cause,
        naturalness_p0: nat.p0_count.min(u16::MAX as usize) as u16,
        naturalness_p1: nat.p1_count.min(u16::MAX as usize) as u16,
        naturalness_score: f64::from(nat.naturalness_score),
    })))
}

struct DiagnosticSheetArgs<'a, S: GlyphStore> {
    frozen: Option<&'a S>,
    store: &'a S,
    ipamj: &'a RefFont,
    acgjm: Option<&'a RefFont>,
    opts: &'a RenderOptions,
    out_dir: &'a Path,
    filename: &'a str,
    title: &'a str,
    selected: &'a [&'a AuditRow],
}

fn write_diagnostic_sheet<S: GlyphStore>(
    args: DiagnosticSheetArgs<'_, S>,
) -> Result<(), EvalError> {
    type SheetBuf = (String, Vec<u8>, Vec<u8>, Vec<u8>, Vec<u8>);
    let mut bufs: Vec<SheetBuf> = Vec::with_capacity(args.selected.len());

    for row in args.selected {
        let ref_font = match row.source {
            SourceSet::Ipamj => args.ipamj,
            SourceSet::Acgjm => match args.acgjm {
                Some(f) => f,
                None => continue,
            },
        };
        let ai = row.match_kind.starts_with("ai_jgj_");
        let store = if ai {
            args.frozen.unwrap_or(args.store)
        } else {
            args.store
        };
        let exp = expand_glyph(store, &row.kage_name, args.opts.max_depth);
        let gen_path = if exp.strokes.is_empty() {
            kurbo::BezPath::new()
        } else {
            render_strokes(&exp.strokes, args.opts).unwrap_or_default()
        };
        let ref_path = ref_font.extract_kage_outline(GlyphId::new(row.gid))?;
        let mask = |size| {
            if ai && let Some(ink) = catalog_mask(store, &row.kage_name, args.opts.params, size) {
                return ink;
            }
            rasterize_kage_path(&gen_path, size)
        };
        let g128 = mask(128);
        let r128 = rasterize_kage_path(&ref_path, 128);
        let g24 = mask(24);
        let r24 = rasterize_kage_path(&ref_path, 24);
        let label = format!(
            "{} ({})\nIOU={:.3} ALN={:.3}\n{}",
            row.kage_name,
            row.cp_str,
            row.iou,
            row.aligned_iou,
            row.gap_cause.as_str()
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
    let (w, h, rgba) = render_contact_sheet(&sheet_rows, args.title);
    write_png_rgba(&args.out_dir.join(args.filename), w, h, &rgba)?;
    Ok(())
}

/// Run a full-coverage audit across all codepoints and IVS mappings in `ipamj` and `acgjm`.
pub fn run_full_audit<S: GlyphStore + Sync>(
    store: &S,
    ipamj: &RefFont,
    acgjm: Option<&RefFont>,
    params: &MinchoParams,
    out_dir: &Path,
) -> Result<AuditCoverageReport, EvalError> {
    run_full_audit_with_ai_kinds(store, ipamj, acgjm, params, out_dir, None)
}

/// Run a full-coverage audit while tagging AI-overlaid `jgj-*` entries with their AI `match_kind`.
pub fn run_full_audit_with_ai_kinds<S: GlyphStore + Sync>(
    store: &S,
    ipamj: &RefFont,
    acgjm: Option<&RefFont>,
    params: &MinchoParams,
    out_dir: &Path,
    ai_match_kinds: Option<&HashMap<String, String>>,
) -> Result<AuditCoverageReport, EvalError> {
    run_full_audit_with_catalog(store, ipamj, acgjm, params, out_dir, ai_match_kinds, None)
}

/// Audits may also supply a frozen store for the AI entries alone.
pub fn run_full_audit_with_catalog<S: GlyphStore + Sync>(
    store: &S,
    ipamj: &RefFont,
    acgjm: Option<&RefFont>,
    params: &MinchoParams,
    out_dir: &Path,
    ai_match_kinds: Option<&HashMap<String, String>>,
    frozen: Option<&S>,
) -> Result<AuditCoverageReport, EvalError> {
    fs::create_dir_all(out_dir)?;

    let (ipamj_targets, mut ipamj_cov) = collect_font_targets(store, ipamj, SourceSet::Ipamj, None);
    let mut all_targets = ipamj_targets;

    let mut acgjm_cov = if let Some(gj) = acgjm {
        let (gj_targets, cov) = collect_font_targets(store, gj, SourceSet::Acgjm, ai_match_kinds);
        all_targets.extend(gj_targets);
        Some(cov)
    } else {
        None
    };

    let total = all_targets.len();
    eprintln!(
        "Full audit queued {} matched distinct glyphs (IPAmj={}, acgjm={})...",
        total,
        ipamj_cov.matched_total,
        acgjm_cov.as_ref().map(|c| c.matched_total).unwrap_or(0)
    );

    let opts = RenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps: false,
    };
    let done_counter = AtomicUsize::new(0);

    let outcomes: Vec<EvalOutcome> = all_targets
        .par_iter()
        .map(|t| {
            let ref_font = match t.source {
                SourceSet::Ipamj => ipamj,
                SourceSet::Acgjm => acgjm.expect("acgjm target requires acgjm RefFont"),
            };
            let source = if t.match_kind.starts_with("ai_jgj_") {
                frozen.unwrap_or(store)
            } else {
                store
            };
            let res = evaluate_target(source, ref_font, t, &opts);
            let done = done_counter.fetch_add(1, Ordering::Relaxed) + 1;
            if done.is_multiple_of(5000) || done == total {
                eprintln!("  audit progress: {done}/{total}");
            }
            res
        })
        .collect::<Result<Vec<_>, _>>()?;

    let mut rows = Vec::with_capacity(outcomes.len());
    for outcome in outcomes {
        match outcome {
            EvalOutcome::RefEmpty(src) => match src {
                SourceSet::Ipamj => ipamj_cov.ref_empty += 1,
                SourceSet::Acgjm => {
                    if let Some(cov) = acgjm_cov.as_mut() {
                        cov.ref_empty += 1;
                    }
                }
            },
            EvalOutcome::Evaluated(row) => {
                let cov = match row.source {
                    SourceSet::Ipamj => &mut ipamj_cov,
                    SourceSet::Acgjm => acgjm_cov.as_mut().unwrap(),
                };
                cov.evaluated += 1;
                if row.stroke_count == 0 {
                    cov.kage_empty += 1;
                }
                if row.missing_ref_count > 0 {
                    cov.with_missing_refs += 1;
                }
                rows.push(*row);
            }
        }
    }

    rows.sort_by_key(|r| (r.source, r.gid));

    // Write results.tsv
    let tsv_path = out_dir.join("results.tsv");
    let mut tsv = BufWriter::new(File::create(&tsv_path)?);
    writeln!(
        tsv,
        "source\tgid\tref_name\tkage_name\tmatch_kind\tcp\tunicode_block\tis_ivs\tref_advance_width\tstroke_count\tref_count\tmissing_ref_count\ttruncated_depth\tused_99_stretch\tused_99_opt_stretch\tused_box_transform\thas_quad\thas_bend_otsu\thas_cubic\thas_vert_sweep\thas_oob_coords\tiou\tsoft_iou\taligned_iou\tbest_dx_kage\tbest_dy_kage\tbest_scale\tchamfer_px\thausdorff95_px\tssim\tink_gen\tink_ref\tink_diff\tcentroid_dx\tcentroid_dy\tbbox_dw\tbbox_dh\tgen_x0\tgen_y0\tgen_x1\tgen_y1\tref_x0\tref_y0\tref_x1\tref_y1\tcounters_gen_128\tcounters_ref_128\tcounters_gen_24\tcounters_ref_24\tcounter_preservation\tgap_cause\tnaturalness_p0\tnaturalness_p1\tnaturalness_score"
    )?;
    for r in &rows {
        let src_str = match r.source {
            SourceSet::Ipamj => "IPAmj",
            SourceSet::Acgjm => "acgjm",
        };
        writeln!(
            tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.5}\t{:.5}\t{:.5}\t{:.2}\t{:.2}\t{:.2}\t{:.3}\t{:.3}\t{:.5}\t{:.5}\t{:.5}\t{:+.5}\t{:+.3}\t{:+.3}\t{:+.4}\t{:+.4}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{}\t{}\t{}\t{}\t{:.4}\t{}\t{}\t{}\t{:.4}",
            src_str,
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
            r.has_quad as u8,
            r.has_bend_otsu as u8,
            r.has_cubic as u8,
            r.has_vert_sweep as u8,
            r.has_oob_coords as u8,
            r.iou,
            r.soft_iou,
            r.aligned_iou,
            r.best_dx_kage,
            r.best_dy_kage,
            r.best_scale,
            r.chamfer_px,
            r.hausdorff95_px,
            r.ssim,
            r.ink_gen,
            r.ink_ref,
            r.ink_diff,
            r.centroid_dx,
            r.centroid_dy,
            r.bbox_dw,
            r.bbox_dh,
            r.gen_bbox[0],
            r.gen_bbox[1],
            r.gen_bbox[2],
            r.gen_bbox[3],
            r.ref_bbox[0],
            r.ref_bbox[1],
            r.ref_bbox[2],
            r.ref_bbox[3],
            r.counters_gen_128,
            r.counters_ref_128,
            r.counters_gen_24,
            r.counters_ref_24,
            r.counter_preservation,
            r.gap_cause.as_str(),
            r.naturalness_p0,
            r.naturalness_p1,
            r.naturalness_score,
        )?;
    }
    tsv.flush()?;

    let cov_json = CoverageJson {
        ipamj: &ipamj_cov,
        acgjm: acgjm_cov.as_ref(),
    };
    fs::write(
        out_dir.join("coverage.json"),
        serde_json::to_string_pretty(&cov_json)?,
    )?;

    let summary = build_summary_report(&rows, acgjm_cov.is_some());
    fs::write(
        out_dir.join("summary.json"),
        serde_json::to_string_pretty(&summary)?,
    )?;

    let cov_report = AuditCoverageReport {
        ipamj: ipamj_cov,
        acgjm: acgjm_cov,
        summary,
    };

    // Build 7 diagnostic contact sheets (up to 20 glyphs each)
    let pick_sorted = |filter_fn: &dyn Fn(&AuditRow) -> bool, by_aligned: bool| -> Vec<&AuditRow> {
        let mut matched: Vec<&AuditRow> = rows.iter().filter(|r| filter_fn(r)).collect();
        if by_aligned {
            matched.sort_by(|a, b| a.aligned_iou.total_cmp(&b.aligned_iou));
        } else {
            matched.sort_by(|a, b| a.iou.total_cmp(&b.iou));
        }
        matched.into_iter().take(20).collect()
    };

    let ipamj_kanji_worst = pick_sorted(
        &|r| {
            r.source == SourceSet::Ipamj
                && matches!(r.match_kind.as_str(), "post_jmj" | "ivs_post_jmj")
                && r.ref_advance_width >= 1500
                && r.stroke_count > 0
        },
        false,
    );
    write_diagnostic_sheet(DiagnosticSheetArgs {
        frozen,
        store,
        ipamj,
        acgjm,
        opts: &opts,
        out_dir,
        filename: "contact_worst_ipamj_kanji.png",
        title: "WORST IPAMJ KANJI (BY IOU)",
        selected: &ipamj_kanji_worst,
    })?;

    let ipamj_low_aligned = pick_sorted(
        &|r| {
            r.source == SourceSet::Ipamj
                && matches!(r.match_kind.as_str(), "post_jmj" | "ivs_post_jmj")
        },
        true,
    );
    write_diagnostic_sheet(DiagnosticSheetArgs {
        frozen,
        store,
        ipamj,
        acgjm,
        opts: &opts,
        out_dir,
        filename: "contact_worst_ipamj_low_aligned.png",
        title: "WORST IPAMJ KANJI (BY ALIGNED IOU)",
        selected: &ipamj_low_aligned,
    })?;

    let acgjm_worst = pick_sorted(
        &|r| r.source == SourceSet::Acgjm && r.match_kind == "post_jgj",
        false,
    );
    write_diagnostic_sheet(DiagnosticSheetArgs {
        frozen,
        store,
        ipamj,
        acgjm,
        opts: &opts,
        out_dir,
        filename: "contact_worst_acgjm.png",
        title: "WORST ACGJM (BY IOU)",
        selected: &acgjm_worst,
    })?;

    let acgjm_low_aligned = pick_sorted(
        &|r| r.source == SourceSet::Acgjm && r.match_kind == "post_jgj",
        true,
    );
    write_diagnostic_sheet(DiagnosticSheetArgs {
        frozen,
        store,
        ipamj,
        acgjm,
        opts: &opts,
        out_dir,
        filename: "contact_worst_acgjm_low_aligned.png",
        title: "WORST ACGJM (BY ALIGNED IOU)",
        selected: &acgjm_low_aligned,
    })?;

    let opt_stretch_worst = pick_sorted(&|r| r.used_99_opt_stretch, false);
    write_diagnostic_sheet(DiagnosticSheetArgs {
        frozen,
        store,
        ipamj,
        acgjm,
        opts: &opts,
        out_dir,
        filename: "contact_worst_99_opt_stretch.png",
        title: "WORST 99: OPT STRETCH",
        selected: &opt_stretch_worst,
    })?;

    let box_xform_worst = pick_sorted(&|r| r.used_box_transform, false);
    write_diagnostic_sheet(DiagnosticSheetArgs {
        frozen,
        store,
        ipamj,
        acgjm,
        opts: &opts,
        out_dir,
        filename: "contact_worst_box_transform.png",
        title: "WORST BOX TRANSFORM (0:99/98/97)",
        selected: &box_xform_worst,
    })?;

    let nonkanji_worst = pick_sorted(
        &|r| {
            r.source == SourceSet::Ipamj
                && (r.match_kind == "ucp_fallback"
                    || matches!(
                        r.unicode_block.as_str(),
                        "ASCII" | "Kana" | "CJK_Sym" | "Other"
                    ))
        },
        false,
    );
    write_diagnostic_sheet(DiagnosticSheetArgs {
        frozen,
        store,
        ipamj,
        acgjm,
        opts: &opts,
        out_dir,
        filename: "contact_worst_nonkanji.png",
        title: "WORST IPAMJ NON-KANJI / UCP FALLBACK",
        selected: &nonkanji_worst,
    })?;

    let acgjm_ai_worst = pick_sorted(
        &|r| r.source == SourceSet::Acgjm && r.match_kind.starts_with("ai_jgj"),
        false,
    );
    if !acgjm_ai_worst.is_empty() {
        write_diagnostic_sheet(DiagnosticSheetArgs {
            frozen,
            store,
            ipamj,
            acgjm,
            opts: &opts,
            out_dir,
            filename: "contact_worst_acgjm_ai.png",
            title: "WORST ACGJM AI-DERIVED (BY IOU)",
            selected: &acgjm_ai_worst,
        })?;
    }

    Ok(cov_report)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_audit_row(source: SourceSet, match_kind: &str, iou: f64) -> AuditRow {
        AuditRow {
            source,
            gid: 1,
            ref_name: "gj000001".to_string(),
            kage_name: "jgj-000001".to_string(),
            match_kind: match_kind.to_string(),
            cp_str: "U+100000".to_string(),
            unicode_block: "PUA".to_string(),
            is_ivs: false,
            ref_advance_width: 2048,
            stroke_count: 10,
            ref_count: 0,
            missing_ref_count: 0,
            truncated_depth: false,
            used_99_stretch: false,
            used_99_opt_stretch: false,
            used_box_transform: false,
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            has_oob_coords: false,
            iou,
            soft_iou: iou,
            aligned_iou: iou,
            best_dx_kage: 0.0,
            best_dy_kage: 0.0,
            best_scale: 1.0,
            chamfer_px: 1.0,
            hausdorff95_px: 2.0,
            ssim: 0.85,
            ink_gen: 0.2,
            ink_ref: 0.2,
            ink_diff: 0.0,
            centroid_dx: 0.0,
            centroid_dy: 0.0,
            bbox_dw: 0.0,
            bbox_dh: 0.0,
            gen_bbox: [10.0, 10.0, 190.0, 190.0],
            ref_bbox: [10.0, 10.0, 190.0, 190.0],
            counters_gen_128: 0,
            counters_ref_128: 0,
            counters_gen_24: 0,
            counters_ref_24: 0,
            counter_preservation: 1.0,
            gap_cause: GapCause::GoodFit,
            naturalness_p0: 0,
            naturalness_p1: 0,
            naturalness_score: 1.0,
        }
    }

    #[test]
    fn build_summary_report_separates_acgjm_clean_and_ai_cohorts() {
        let rows = vec![
            sample_audit_row(SourceSet::Acgjm, "post_jgj", 0.90),
            sample_audit_row(SourceSet::Acgjm, "ai_jgj_high", 0.80),
            sample_audit_row(SourceSet::Acgjm, "ai_jgj_review", 0.60),
        ];

        let sum = build_summary_report(&rows, true);
        let total = sum.acgjm_total.expect("acgjm_total");
        let clean = sum.acgjm_clean.expect("acgjm_clean");
        let ai = sum.acgjm_ai.expect("acgjm_ai");
        let ai_rev = sum.acgjm_ai_review.expect("acgjm_ai_review");

        assert_eq!(total.count, 3);
        assert_eq!(clean.count, 1);
        assert!((clean.mean_iou - 0.90).abs() < 1e-6);
        assert_eq!(ai.count, 2);
        assert!((ai.mean_iou - 0.70).abs() < 1e-6);
        assert_eq!(ai_rev.count, 1);
        assert!((ai_rev.mean_iou - 0.60).abs() < 1e-6);
    }
}

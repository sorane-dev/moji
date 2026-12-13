use std::collections::HashSet;

use moji_glyph_io::{
    ScriptHint, TargetGlyph, downsample_ink_half, extract_features_from_ink, largest_blob_area,
};
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph as rasterize_glyph};
use moji_kage_format::GlyphStore as ComponentStore;
use moji_kage_format::doc::{
    ComponentRef, KAGE_CANVAS_SIZE, KageEntry, KageGlyph, ResolvedStroke, expand_single_component,
    parse_kage_lossy, resolve_glyph,
};
use serde::{Deserialize, Serialize};

use crate::eval::{QualityReport, fast_energy_64};
use crate::index::GlyphIndex;
use crate::optimizer::{OptimizeConfig, optimize_kage};
use crate::skeleton_trace::{
    derive_skeleton_candidates, extract_strokes_from_mask, fill_residual_holes,
};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum DerivationStrategy {
    WholeGlyphEdit,
    ComponentCompose,
    SkeletonTrace,
    NeuralStroke,
}

impl DerivationStrategy {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::WholeGlyphEdit => "whole_glyph_edit",
            Self::ComponentCompose => "component_compose",
            Self::SkeletonTrace => "skeleton_trace",
            Self::NeuralStroke => "neural_stroke",
        }
    }

    pub const fn label_ja(self) -> &'static str {
        match self {
            Self::WholeGlyphEdit => "類似字形+差分外科",
            Self::ComponentCompose => "部品空間合成(99)",
            Self::SkeletonTrace => "骨格曲線トレース",
            Self::NeuralStroke => "Burn自己回帰推論",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DerivedCandidate {
    pub strategy: DerivationStrategy,
    pub kage: String,
    pub source_reference: Option<String>,
    pub quality: QualityReport,
}

pub fn fit_component_box_to_region(comp_tight_bbox: [f32; 4], target_box: [f32; 4]) -> [f32; 4] {
    let cw = (comp_tight_bbox[2] - comp_tight_bbox[0]).max(20.0);
    let ch = (comp_tight_bbox[3] - comp_tight_bbox[1]).max(20.0);
    let tw = (target_box[2] - target_box[0]).max(16.0);
    let th = (target_box[3] - target_box[1]).max(16.0);
    let sx = (tw / cw).clamp(0.25, 2.2);
    let sy = (th / ch).clamp(0.25, 2.2);
    let rx1 = (target_box[0] - comp_tight_bbox[0] * sx).clamp(-35.0, 190.0);
    let ry1 = (target_box[1] - comp_tight_bbox[1] * sy).clamp(-35.0, 190.0);
    let rx2 = (rx1 + KAGE_CANVAS_SIZE * sx).clamp(rx1 + 16.0, 235.0);
    let ry2 = (ry1 + KAGE_CANVAS_SIZE * sy).clamp(ry1 + 16.0, 235.0);
    [rx1, ry1, rx2, ry2]
}

/// Strategy 1: Whole-glyph retrieval + component-preserving / residual surgery + inverse optimization.
pub fn derive_whole_glyph_edit(
    target: &TargetGlyph,
    index: &GlyphIndex,
    store: &dyn ComponentStore,
    query_neural: Option<&[f32]>,
    region_embedder: Option<&dyn Fn(&moji_glyph_io::GlyphFeatures) -> Vec<f32>>,
    style: FontStyle,
) -> Vec<DerivedCandidate> {
    let top_k_raw = if index.entries.len() > 80_000 {
        120
    } else {
        80
    };
    let hits = index.search_union_by_features(&target.features_64, query_neural, top_k_raw, 40);
    let params = StyleParams::for_style(style);

    let mut reranked: Vec<(usize, f32, KageGlyph)> = hits
        .into_iter()
        .filter_map(|hit| {
            let (glyph, _) = parse_kage_lossy(&hit.kage);
            let mask64 = rasterize_glyph(&glyph, store, params, 64);
            let e = fast_energy_64(&target.features_64, &mask64);
            Some((hit.index, e, glyph))
        })
        .collect();
    reranked.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
    // Preserve the original diversity budget while also trying a close variant of
    // the best Unicode match. The discriminating stroke may be tiny at 64 px.
    let mut seen_bases = HashSet::new();
    let mut distinct: Vec<(usize, f32, KageGlyph)> = Vec::new();
    let mut variant = None;
    let best_energy = reranked.first().map(|item| item.1).unwrap_or_default();
    let mut best_base = None;
    let max_distinct = if index.entries.len() > 80_000 { 10 } else { 8 };
    for item in reranked {
        let name = &index.entries[item.0].name;
        if name.starts_with('u') && !name.starts_with("u2ff") {
            let base = name.split('-').next().unwrap_or(name);
            if distinct.is_empty() {
                best_base = Some(base);
            }
            if !seen_bases.insert(base) {
                if variant.is_none()
                    && best_base == Some(base)
                    && item.1 <= best_energy + 0.04
                    && distinct.first().is_some_and(|first| first.2 != item.2)
                {
                    variant = Some(item);
                }
                continue;
            }
        }
        if distinct.len() < max_distinct {
            distinct.push(item);
        }
    }
    if let Some(item) = variant {
        distinct.insert(1, item);
    }
    let reranked = distinct;

    let opt_cfg_clean = OptimizeConfig {
        style,
        max_rounds: 2,
        global_align: true,
        optimize_components: true,
        optimize_strokes: true,
        optimize_ornaments: false,
        prune_redundant_strokes: false,
    };
    let opt_cfg_surg = OptimizeConfig {
        style,
        max_rounds: 2,
        global_align: true,
        optimize_components: true,
        optimize_strokes: true,
        optimize_ornaments: false,
        prune_redundant_strokes: true,
    };

    let mut out = Vec::new();
    let mut best_comp_unfilled: Option<(KageGlyph, QualityReport, String)> = None;
    let mut best_stroke_unfilled: Option<(KageGlyph, QualityReport, String)> = None;
    let mut already_filled_refs: HashSet<String> = HashSet::new();
    let mut best_hc_iou = 0.0f32;
    let mut best_clean_iou = 0.0f32;

    for (hit_rank, (idx, _e, base_glyph)) in reranked.into_iter().enumerate() {
        if (hit_rank >= 3 && best_hc_iou >= 0.90) || (hit_rank >= 5 && best_hc_iou >= 0.84) {
            break;
        }
        let ref_name = index.entries[idx].name.clone();
        let unwrapped = unwrap_component_aliases(&base_glyph, store);
        // Option A: Keep component structure cleanly and optimize bounding box / strokes
        let (opt_clean, rep_clean) = optimize_kage(target, &unwrapped, store, &opt_cfg_clean);
        let opt_clean_iou = rep_clean.iou;
        let structural_mismatch = rep_clean.topology.errors() > 0;
        let strict_match =
            structural_mismatch || rep_clean.max_extra_blob > 22 || rep_clean.max_missing_blob > 18;
        best_clean_iou = best_clean_iou.max(opt_clean_iou);
        if rep_clean.status == crate::eval::TriageStatus::HighConfidence {
            best_hc_iou = best_hc_iou.max(rep_clean.iou);
        }
        if opt_clean.component_count() > 0 {
            if best_comp_unfilled
                .as_ref()
                .map_or(true, |b| rep_clean.composite_score > b.1.composite_score)
            {
                best_comp_unfilled = Some((opt_clean.clone(), rep_clean.clone(), ref_name.clone()));
            }
        } else if best_stroke_unfilled
            .as_ref()
            .map_or(true, |b| rep_clean.composite_score > b.1.composite_score)
        {
            best_stroke_unfilled = Some((opt_clean.clone(), rep_clean.clone(), ref_name.clone()));
        }
        out.push(DerivedCandidate {
            strategy: DerivationStrategy::WholeGlyphEdit,
            kage: opt_clean.to_kage_string(),
            source_reference: Some(ref_name.clone()),
            quality: rep_clean,
        });

        // Option A2: Component-preserving recursive surgery (+compswap / +partsurg)
        if opt_clean.component_count() >= 1
            && (hit_rank < 4 || (hit_rank < 6 && best_hc_iou < 0.85))
        {
            let allow_compswap = hit_rank < 3 && (opt_clean_iou < 0.88 || strict_match);
            let tree_cands = apply_component_preserving_surgery(
                target,
                &opt_clean,
                opt_clean_iou,
                index,
                store,
                region_embedder,
                style,
                &ref_name,
                allow_compswap,
                strict_match,
            );
            for tc in tree_cands {
                if tc.quality.status == crate::eval::TriageStatus::HighConfidence {
                    best_hc_iou = best_hc_iou.max(tc.quality.iou);
                }
                if let Some(src) = tc.source_reference.as_deref() {
                    if let Some(base_ref) = src.strip_suffix("+fill") {
                        already_filled_refs.insert(base_ref.to_string());
                    } else if tc.quality.component_count > 0 {
                        let (parsed_tc, _) = parse_kage_lossy(&tc.kage);
                        if best_comp_unfilled
                            .as_ref()
                            .map_or(true, |b| tc.quality.composite_score > b.1.composite_score)
                        {
                            best_comp_unfilled =
                                Some((parsed_tc, tc.quality.clone(), src.to_string()));
                        }
                    }
                }
                out.push(tc);
            }
        }

        // Option B: Residual stroke surgery (expand strokes, drop >65% extraneous, graft missing blobs)
        if !(hit_rank >= 2 && best_hc_iou >= 0.86 && opt_clean_iou + 0.05 < best_clean_iou) {
            let expanded = resolve_glyph(&opt_clean, store, 16);
            if expanded.len() <= 48 && !expanded.is_empty() {
                let surgeried = apply_residual_surgery(target, &expanded, store, style);
                if !surgeried.entries.is_empty() {
                    let (opt_surg, rep_surg) =
                        optimize_kage(target, &surgeried, store, &opt_cfg_surg);
                    if rep_surg.status == crate::eval::TriageStatus::HighConfidence {
                        best_hc_iou = best_hc_iou.max(rep_surg.iou);
                    }
                    let surg_ref = format!("{ref_name}+surgery");
                    if best_stroke_unfilled
                        .as_ref()
                        .map_or(true, |b| rep_surg.composite_score > b.1.composite_score)
                    {
                        best_stroke_unfilled =
                            Some((opt_surg.clone(), rep_surg.clone(), surg_ref.clone()));
                    }
                    out.push(DerivedCandidate {
                        strategy: DerivationStrategy::WholeGlyphEdit,
                        kage: opt_surg.to_kage_string(),
                        source_reference: Some(surg_ref),
                        quality: rep_surg,
                    });
                }
            }
        }
    }

    if let Some((bg, brep, bref)) = best_stroke_unfilled {
        if let Some((fg, fq)) = fill_residual_holes(target, &bg, &brep, store, style) {
            out.push(DerivedCandidate {
                strategy: DerivationStrategy::WholeGlyphEdit,
                kage: fg.to_kage_string(),
                source_reference: Some(format!("{bref}+fill")),
                quality: fq,
            });
        }
    }
    if let Some((bg, brep, bref)) = best_comp_unfilled {
        if !already_filled_refs.contains(&bref) {
            if let Some((fg, fq)) = fill_residual_holes(target, &bg, &brep, store, style) {
                out.push(DerivedCandidate {
                    strategy: DerivationStrategy::WholeGlyphEdit,
                    kage: fg.to_kage_string(),
                    source_reference: Some(format!("{bref}+fill")),
                    quality: fq,
                });
            }
        }
    }
    out
}

pub fn unwrap_component_aliases(glyph: &KageGlyph, store: &dyn ComponentStore) -> KageGlyph {
    let mut cur = glyph.clone();
    let mut visited = HashSet::new();
    for _ in 0..4 {
        if cur.entries.len() != 1 {
            break;
        }
        let KageEntry::Component(comp) = &cur.entries[0] else {
            break;
        };
        if !visited.insert(comp.name.clone()) {
            break;
        }
        let Some(entries) = expand_single_component(comp, store) else {
            break;
        };
        if entries.is_empty() {
            break;
        }
        cur = KageGlyph { entries };
    }
    cur
}

fn entry_outside_ratio_128(
    entry: &KageEntry,
    target: &TargetGlyph,
    store: &dyn ComponentStore,
    params: StyleParams,
) -> (f32, usize, Vec<f32>) {
    let single = KageGlyph {
        entries: vec![entry.clone()],
    };
    let mask128 = rasterize_glyph(&single, store, params, 128);
    let mut total_px = 0usize;
    let mut outside_px = 0usize;
    for (i, &v) in mask128.iter().enumerate() {
        if v >= 0.4 {
            total_px += 1;
            if target.features_128.sdf[i] > 0.14 {
                outside_px += 1;
            }
        }
    }
    let ratio = if total_px == 0 {
        1.0
    } else {
        outside_px as f32 / total_px as f32
    };
    (ratio, total_px, mask128)
}

fn entry_local_metrics_128(
    entry: &KageEntry,
    target: &TargetGlyph,
    store: &dyn ComponentStore,
    params: StyleParams,
) -> (f32, f32, usize, Vec<f32>) {
    let single = KageGlyph {
        entries: vec![entry.clone()],
    };
    let mask128 = rasterize_glyph(&single, store, params, 128);
    let t128 = &target.features_128.ink;
    let mut total_px = 0usize;
    let mut outside_px = 0usize;
    let mut min_x = 128usize;
    let mut max_x = 0usize;
    let mut min_y = 128usize;
    let mut max_y = 0usize;

    for y in 0..128usize {
        for x in 0..128usize {
            let i = y * 128 + x;
            if mask128[i] >= 0.4 {
                total_px += 1;
                min_x = min_x.min(x);
                max_x = max_x.max(x);
                min_y = min_y.min(y);
                max_y = max_y.max(y);
                if target.features_128.sdf[i] > 0.10 {
                    outside_px += 1;
                }
            }
        }
    }
    if total_px == 0 {
        return (1.0, 0.0, 0, mask128);
    }

    let x0 = min_x.saturating_sub(3);
    let y0 = min_y.saturating_sub(3);
    let x1 = (max_x + 3).min(127);
    let y1 = (max_y + 3).min(127);
    let mut inter = 0usize;
    let mut union = 0usize;
    for y in y0..=y1 {
        for x in x0..=x1 {
            let i = y * 128 + x;
            let tb = t128[i] >= 0.4;
            let cb = mask128[i] >= 0.4;
            if tb && cb {
                inter += 1;
            }
            if tb || cb {
                union += 1;
            }
        }
    }
    let outside_ratio = outside_px as f32 / total_px as f32;
    let local_iou = if union == 0 {
        0.0
    } else {
        inter as f32 / union as f32
    };
    (outside_ratio, local_iou, total_px, mask128)
}

fn decompose_matching_components(
    target: &TargetGlyph,
    entries: &[KageEntry],
    store: &dyn ComponentStore,
    style: FontStyle,
    depth: usize,
    strict_match: bool,
) -> (
    Vec<(KageEntry, f32, f32)>,
    Vec<(ComponentRef, [f32; 4], f32, f32)>,
) {
    let params = StyleParams::for_style(style);
    let mut kept = Vec::new();
    let mut mismatched_comps = Vec::new();
    let (max_outside, min_local_iou) = if strict_match {
        (0.14, 0.76)
    } else {
        (0.18, 0.72)
    };

    for entry in entries {
        match entry {
            KageEntry::Component(c) => {
                let (outside_ratio, local_iou, total_px, mask128) =
                    entry_local_metrics_128(entry, target, store, params);
                if total_px > 0 && outside_ratio <= max_outside && local_iou >= min_local_iou {
                    kept.push((KageEntry::Component(c.clone()), outside_ratio, local_iou));
                } else if depth < 2 {
                    if let Some(mapped) = expand_single_component(c, store) {
                        if mapped.len() >= 2
                            && mapped.iter().any(|e| matches!(e, KageEntry::Component(_)))
                        {
                            let (sub_kept, sub_mis) = decompose_matching_components(
                                target,
                                &mapped,
                                store,
                                style,
                                depth + 1,
                                strict_match,
                            );
                            kept.extend(sub_kept);
                            mismatched_comps.extend(sub_mis);
                            continue;
                        }
                    }
                    let mask64 = downsample_ink_half(&mask128, 128);
                    let bbox = tight_ink_bbox_kage(&mask64, 64).unwrap_or([c.x1, c.y1, c.x2, c.y2]);
                    mismatched_comps.push((c.clone(), bbox, outside_ratio, local_iou));
                } else {
                    let mask64 = downsample_ink_half(&mask128, 128);
                    let bbox = tight_ink_bbox_kage(&mask64, 64).unwrap_or([c.x1, c.y1, c.x2, c.y2]);
                    mismatched_comps.push((c.clone(), bbox, outside_ratio, local_iou));
                }
            }
            KageEntry::Stroke(s) => {
                let (outside_ratio, total_px, _) =
                    entry_outside_ratio_128(entry, target, store, params);
                if total_px > 0 && outside_ratio <= 0.65 {
                    kept.push((KageEntry::Stroke(s.clone()), outside_ratio, 1.0));
                }
            }
            KageEntry::Transform(_) => {}
        }
    }
    (kept, mismatched_comps)
}

#[allow(clippy::too_many_arguments)]
fn apply_component_preserving_surgery(
    target: &TargetGlyph,
    unwrapped: &KageGlyph,
    opt_clean_iou: f32,
    index: &GlyphIndex,
    store: &dyn ComponentStore,
    region_embedder: Option<&dyn Fn(&moji_glyph_io::GlyphFeatures) -> Vec<f32>>,
    style: FontStyle,
    ref_name: &str,
    allow_compswap: bool,
    strict_match: bool,
) -> Vec<DerivedCandidate> {
    let params = StyleParams::for_style(style);
    let (mut kept_meta, mut mismatched_comps) =
        decompose_matching_components(target, &unwrapped.entries, store, style, 0, strict_match);

    // Case A: All sub-components cleared the lenient match threshold, yet overall IoU < 0.92:
    // Force split on the single weakest-local-IoU component so we still try swapping/editing it.
    let kept_comp_indices: Vec<usize> = kept_meta
        .iter()
        .enumerate()
        .filter_map(|(i, (e, _, _))| matches!(e, KageEntry::Component(_)).then_some(i))
        .collect();
    if mismatched_comps.is_empty() && kept_comp_indices.len() >= 2 && opt_clean_iou < 0.92 {
        if let Some(&worst_idx) = kept_comp_indices.iter().min_by(|&&a, &&b| {
            kept_meta[a]
                .2
                .partial_cmp(&kept_meta[b].2)
                .unwrap_or(std::cmp::Ordering::Equal)
        }) {
            let (entry, out_r, loc_i) = kept_meta.remove(worst_idx);
            if let KageEntry::Component(c) = entry {
                let single = KageGlyph {
                    entries: vec![KageEntry::Component(c.clone())],
                };
                let mask64 = rasterize_glyph(&single, store, params, 64);
                let bbox = tight_ink_bbox_kage(&mask64, 64).unwrap_or([c.x1, c.y1, c.x2, c.y2]);
                mismatched_comps.push((c, bbox, out_r, loc_i));
            }
        }
    }

    // Case B: No component passed the strict check, yet there are >= 2 sub-components:
    // Promote the strongest-matching component if its outer overflow is tolerable (<= 0.42) & local_iou >= 0.50.
    let has_kept_comp = kept_meta
        .iter()
        .any(|(e, _, _)| matches!(e, KageEntry::Component(_)));
    if !has_kept_comp && mismatched_comps.len() >= 2 {
        if let Some((best_idx, _)) = mismatched_comps.iter().enumerate().max_by(|a, b| {
            a.1.3
                .partial_cmp(&b.1.3)
                .unwrap_or(std::cmp::Ordering::Equal)
        }) {
            if mismatched_comps[best_idx].2 <= 0.42 && mismatched_comps[best_idx].3 >= 0.50 {
                let (c, _bbox, out_r, loc_i) = mismatched_comps.remove(best_idx);
                kept_meta.push((KageEntry::Component(c), out_r, loc_i));
            }
        }
    }

    let kept_entries: Vec<KageEntry> = kept_meta.into_iter().map(|(e, _, _)| e).collect();
    let has_kept_comp = kept_entries
        .iter()
        .any(|e| matches!(e, KageEntry::Component(_)));
    if !has_kept_comp || mismatched_comps.is_empty() {
        return Vec::new();
    }

    let hint = target.script_hint;
    let opt_cfg = OptimizeConfig {
        style,
        max_rounds: 2,
        global_align: false,
        optimize_components: true,
        optimize_strokes: true,
        optimize_ornaments: false,
        prune_redundant_strokes: true,
    };

    let mut out = Vec::new();

    // Candidate 1: Swap 1-2 mismatched sub-components with best matching 99: components
    if allow_compswap && mismatched_comps.len() <= 2 {
        let kept_mask64 = rasterize_glyph(
            &KageGlyph {
                entries: kept_entries.clone(),
            },
            store,
            params,
            64,
        );
        let res_ink64: Vec<f32> = target
            .features_64
            .ink
            .iter()
            .zip(kept_mask64.iter())
            .map(|(&t, &k)| (t - k).max(0.0))
            .collect();

        let mut swapped_entries = kept_entries.clone();
        let mut all_swapped = true;
        for (orig_comp, bbox, _, _) in &mismatched_comps {
            let pbox = [
                (bbox[0] - 6.0).clamp(0.0, 196.0),
                (bbox[1] - 6.0).clamp(0.0, 196.0),
                (bbox[2] + 6.0).clamp(4.0, 200.0),
                (bbox[3] + 6.0).clamp(4.0, 200.0),
            ];
            let mut masked = mask_region_in_place(&res_ink64, 64, pbox);
            let mut masked_feat = extract_features_from_ink(&masked, 64);
            let use_target_fallback = masked_feat.ink_ratio < 0.005;
            if use_target_fallback {
                masked = mask_region_in_place(&target.features_64.ink, 64, pbox);
                masked_feat = extract_features_from_ink(&masked, 64);
            }
            if masked_feat.ink_ratio < 0.005 {
                all_swapped = false;
                break;
            }
            let tight_target_box = tight_ink_bbox_kage(&masked, 64).unwrap_or(pbox);
            let source_ink = if use_target_fallback {
                &target.features_64.ink
            } else {
                &res_ink64
            };
            let cropped = crop_and_normalize_region(source_ink, 64, tight_target_box);
            let sub_feat = extract_features_from_ink(&cropped, 64);
            let orig_base = orig_comp.name.split('@').next().unwrap_or(&orig_comp.name);
            let q_pos = region_embedder.map(|f| f(&masked_feat));
            let q_full = region_embedder.map(|f| f(&sub_feat));

            let mut candidates: Vec<(String, [f32; 4])> = Vec::new();
            for h in index.search_positional_components(&masked_feat, q_pos.as_deref(), 16) {
                let hbase = h.name.split('@').next().unwrap_or(&h.name);
                if hbase != orig_base {
                    candidates.push((h.name, [0.0f32, 0.0, 200.0, 200.0]));
                }
            }
            if sub_feat.ink_ratio >= 0.008 {
                for h in index.search_full_components(&sub_feat, q_full.as_deref(), 16) {
                    let hbase = h.name.split('@').next().unwrap_or(&h.name);
                    if hbase != orig_base && !candidates.iter().any(|(n, _)| n == &h.name) {
                        let (cg, _) = parse_kage_lossy(&h.kage);
                        let cmask = rasterize_glyph(&cg, store, params, 64);
                        let comp_bbox =
                            tight_ink_bbox_kage(&cmask, 64).unwrap_or([12.0, 12.0, 188.0, 188.0]);
                        let place = fit_component_box_to_region(comp_bbox, tight_target_box);
                        candidates.push((h.name, place));
                    }
                }
            }

            let mut best_pick: Option<(f32, ComponentRef)> = None;
            for (cname, place) in candidates {
                let comp = ComponentRef {
                    a1: 0,
                    a2: 0,
                    x1: place[0],
                    y1: place[1],
                    x2: place[2],
                    y2: place[3],
                    name: cname,
                    stretch: None,
                };
                let single = KageGlyph {
                    entries: vec![KageEntry::Component(comp.clone())],
                };
                let mask64 = rasterize_glyph(&single, store, params, 64);
                let e = if mismatched_comps.len() == 1 {
                    let comb: Vec<f32> = kept_mask64
                        .iter()
                        .zip(mask64.iter())
                        .map(|(&a, &b)| a.max(b))
                        .collect();
                    fast_energy_64(&target.features_64, &comb)
                } else {
                    fast_energy_64(&masked_feat, &mask64)
                };
                if best_pick.as_ref().map_or(true, |b| e < b.0) {
                    best_pick = Some((e, comp));
                }
            }
            if let Some((_, comp)) = best_pick {
                swapped_entries.push(KageEntry::Component(comp));
            } else {
                all_swapped = false;
                break;
            }
        }

        if all_swapped {
            let swap_glyph = KageGlyph {
                entries: swapped_entries,
            };
            let (opt_swap, rep_swap) = optimize_kage(target, &swap_glyph, store, &opt_cfg);
            let swap_ref = format!("{ref_name}+compswap");
            if let Some((fg, fq)) = fill_residual_holes(target, &opt_swap, &rep_swap, store, style)
            {
                out.push(DerivedCandidate {
                    strategy: DerivationStrategy::WholeGlyphEdit,
                    kage: fg.to_kage_string(),
                    source_reference: Some(format!("{swap_ref}+fill")),
                    quality: fq,
                });
            }
            out.push(DerivedCandidate {
                strategy: DerivationStrategy::WholeGlyphEdit,
                kage: opt_swap.to_kage_string(),
                source_reference: Some(swap_ref),
                quality: rep_swap,
            });
        }
    }

    // Candidate 2: Keep unstretched 99: components, expand & graft mismatched sub-components
    let mut part_entries = kept_entries;

    let mis_glyph = KageGlyph {
        entries: mismatched_comps
            .into_iter()
            .map(|(c, _, _, _)| KageEntry::Component(c))
            .collect(),
    };
    let expanded_mis = resolve_glyph(&mis_glyph, store, 16);
    for item in expanded_mis {
        let entry = KageEntry::Stroke(item.stroke);
        let (outside_ratio, total_px, _) = entry_outside_ratio_128(&entry, target, store, params);
        if total_px > 0 && outside_ratio <= 0.65 {
            part_entries.push(entry);
        }
    }

    let cur_glyph = KageGlyph {
        entries: part_entries.clone(),
    };
    let cur_mask = rasterize_glyph(&cur_glyph, store, params, 128);
    let t128 = &target.features_128.ink;
    let mut missing_128 = vec![0.0f32; 128 * 128];
    let mut missing_bin = vec![false; 128 * 128];
    for i in 0..(128 * 128) {
        if t128[i] >= 0.4 && cur_mask[i] < 0.3 {
            missing_128[i] = t128[i];
            missing_bin[i] = true;
        }
    }
    if largest_blob_area(&missing_bin, 128, 128) >= 24 {
        let grafted = extract_strokes_from_mask(&missing_128, &target.features_128.sdf, hint, 4);
        for s in grafted.into_iter().take(8) {
            part_entries.push(KageEntry::Stroke(s));
        }
    }

    let part_glyph = KageGlyph {
        entries: part_entries,
    };
    let (opt_part, rep_part) = optimize_kage(target, &part_glyph, store, &opt_cfg);
    let part_ref = format!("{ref_name}+partsurg");
    if let Some((fg, fq)) = fill_residual_holes(target, &opt_part, &rep_part, store, style) {
        out.push(DerivedCandidate {
            strategy: DerivationStrategy::WholeGlyphEdit,
            kage: fg.to_kage_string(),
            source_reference: Some(format!("{part_ref}+fill")),
            quality: fq,
        });
    }
    out.push(DerivedCandidate {
        strategy: DerivationStrategy::WholeGlyphEdit,
        kage: opt_part.to_kage_string(),
        source_reference: Some(part_ref),
        quality: rep_part,
    });

    out
}

fn apply_residual_surgery(
    target: &TargetGlyph,
    expanded: &[ResolvedStroke],
    store: &dyn ComponentStore,
    style: FontStyle,
) -> KageGlyph {
    let params = StyleParams::for_style(style);
    let t128 = &target.features_128.ink;

    // 1. Keep strokes with reasonable overlap against dilated target zone
    let mut kept_entries = Vec::new();
    for item in expanded {
        let single = KageGlyph {
            entries: vec![KageEntry::Stroke(item.stroke.clone())],
        };
        let smask = rasterize_glyph(&single, store, params, 128);
        let mut total_px = 0usize;
        let mut outside_px = 0usize;
        for (i, &v) in smask.iter().enumerate() {
            if v >= 0.4 {
                total_px += 1;
                // Target SDF <= 0.14 means within ~4.5 px (at 128x128) of true target ink
                if target.features_128.sdf[i] > 0.14 {
                    outside_px += 1;
                }
            }
        }
        if total_px > 0 && (outside_px as f32 / total_px as f32) <= 0.65 {
            kept_entries.push(KageEntry::Stroke(item.stroke.clone()));
        }
    }

    // 2. Compute residual missing mask at 128x128 and graft strokes for large blobs
    let current = KageGlyph {
        entries: kept_entries.clone(),
    };
    let cur_mask = rasterize_glyph(&current, store, params, 128);
    let mut missing_128 = vec![0.0f32; 128 * 128];
    let mut missing_bin = vec![false; 128 * 128];
    for i in 0..(128 * 128) {
        if t128[i] >= 0.4 && cur_mask[i] < 0.3 {
            missing_128[i] = t128[i];
            missing_bin[i] = true;
        }
    }

    // Only graft if there is a meaningful missing blob >= 28 px at 128x128 (~7 px at 64x64)
    if largest_blob_area(&missing_bin, 128, 128) >= 28 {
        let grafted = extract_strokes_from_mask(
            &missing_128,
            &target.features_128.sdf,
            target.script_hint,
            4,
        );
        for s in grafted.into_iter().take(8) {
            kept_entries.push(KageEntry::Stroke(s));
        }
    }

    KageGlyph {
        entries: kept_entries,
    }
}

fn tight_ink_bbox_kage(mask64: &[f32], s: usize) -> Option<[f32; 4]> {
    let mut min_x = s;
    let mut max_x = 0usize;
    let mut min_y = s;
    let mut max_y = 0usize;
    let mut any = false;
    for y in 0..s {
        for x in 0..s {
            if mask64[y * s + x] > 0.35 {
                any = true;
                min_x = min_x.min(x);
                max_x = max_x.max(x);
                min_y = min_y.min(y);
                max_y = max_y.max(y);
            }
        }
    }
    if !any || max_x <= min_x || max_y <= min_y {
        return None;
    }
    let scale = 200.0 / s as f32;
    Some([
        (min_x as f32 * scale - 2.0).max(0.0),
        (min_y as f32 * scale - 2.0).max(0.0),
        ((max_x + 1) as f32 * scale + 2.0).min(200.0),
        ((max_y + 1) as f32 * scale + 2.0).min(200.0),
    ])
}

fn mask_region_in_place(ink64: &[f32], s: usize, box_kage: [f32; 4]) -> Vec<f32> {
    let scale = 200.0 / s as f32;
    let mut out = vec![0.0f32; s * s];
    for y in 0..s {
        let ky = (y as f32 + 0.5) * scale;
        if ky < box_kage[1] || ky > box_kage[3] {
            continue;
        }
        for x in 0..s {
            let kx = (x as f32 + 0.5) * scale;
            if kx >= box_kage[0] && kx <= box_kage[2] {
                out[y * s + x] = ink64[y * s + x];
            }
        }
    }
    out
}

fn box_contains_approx(outer: [f32; 4], inner: [f32; 4]) -> bool {
    let ow = (outer[2] - outer[0]).max(1.0);
    let oh = (outer[3] - outer[1]).max(1.0);
    let iw = (inner[2] - inner[0]).max(1.0);
    let ih = (inner[3] - inner[1]).max(1.0);
    inner[0] >= outer[0] - 2.0
        && inner[1] >= outer[1] - 2.0
        && inner[2] <= outer[2] + 2.0
        && inner[3] <= outer[3] + 2.0
        && ow * oh > iw * ih * 1.25
}

fn search_region_picks(
    region_ink64: &[f32],
    box_kage: [f32; 4],
    index: &GlyphIndex,
    store: &dyn ComponentStore,
    params: StyleParams,
    region_embedder: Option<&dyn Fn(&moji_glyph_io::GlyphFeatures) -> Vec<f32>>,
) -> Vec<(String, [f32; 4])> {
    let mut region_hits: Vec<(f32, String, [f32; 4])> = Vec::new();

    // Path A: Positional `-01..-10` components live at native canvas [0, 0, 200, 200]
    let masked = mask_region_in_place(region_ink64, 64, box_kage);
    let masked_feat = extract_features_from_ink(&masked, 64);
    if masked_feat.ink_ratio >= 0.008 {
        let q_pos = region_embedder.map(|f| f(&masked_feat));
        for h in index.search_positional_components(&masked_feat, q_pos.as_deref(), 16) {
            let (cg, _) = parse_kage_lossy(&h.kage);
            let mask64 = rasterize_glyph(&cg, store, params, 64);
            let e = fast_energy_64(&masked_feat, &mask64);
            region_hits.push((e - 0.02, h.name, [0.0f32, 0.0, 200.0, 200.0]));
        }
    }

    // Path B: Full-canvas WholeKanji / `-rad` components margin-fitted into box_kage
    let cropped = crop_and_normalize_region(region_ink64, 64, box_kage);
    let sub_feat = extract_features_from_ink(&cropped, 64);
    if sub_feat.ink_ratio >= 0.01 {
        let q_full = region_embedder.map(|f| f(&sub_feat));
        for h in index.search_full_components(&sub_feat, q_full.as_deref(), 16) {
            let (cg, _) = parse_kage_lossy(&h.kage);
            let mask64 = rasterize_glyph(&cg, store, params, 64);
            let (norm64, place_box) = if let Some(bbox) = tight_ink_bbox_kage(&mask64, 64) {
                (
                    crop_and_normalize_region(&mask64, 64, bbox),
                    fit_component_box_to_region(bbox, box_kage),
                )
            } else {
                (mask64, box_kage)
            };
            let e = fast_energy_64(&sub_feat, &norm64);
            region_hits.push((e, h.name, place_box));
        }
    }

    if masked_feat.ink_ratio < 0.008 && sub_feat.ink_ratio < 0.01 {
        return Vec::new();
    }
    region_hits.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let mut picks: Vec<(String, [f32; 4])> = Vec::new();
    for (_score, name, pbox) in region_hits {
        if !picks.iter().any(|(n, _)| n == &name) {
            picks.push((name, pbox));
        }
        if picks.len() >= 3 {
            break;
        }
    }
    picks
}

/// Strategy 2: Spatial decomposition + positional component search (`99:...`).
pub fn derive_component_compose(
    target: &TargetGlyph,
    index: &GlyphIndex,
    store: &dyn ComponentStore,
    region_embedder: Option<&dyn Fn(&moji_glyph_io::GlyphFeatures) -> Vec<f32>>,
    style: FontStyle,
) -> Vec<DerivedCandidate> {
    if target.script_hint == ScriptHint::Kana {
        return Vec::new();
    }

    let regions = detect_structural_splits(&target.features_64.ink, 64);
    let params = StyleParams::for_style(style);
    let mut out = Vec::new();
    let mut best_composed: Option<(KageGlyph, crate::eval::QualityReport, String)> = None;

    for split_plan in regions {
        let mut region_candidates: Vec<Vec<(String, [f32; 4])>> = Vec::new();
        if split_plan.len() == 2 && box_contains_approx(split_plan[0], split_plan[1]) {
            let inner_picks = search_region_picks(
                &target.features_64.ink,
                split_plan[1],
                index,
                store,
                params,
                region_embedder,
            );
            if !inner_picks.is_empty() {
                let (core_name, core_box) = &inner_picks[0];
                let core_glyph = KageGlyph {
                    entries: vec![KageEntry::Component(ComponentRef {
                        a1: 0,
                        a2: 0,
                        x1: core_box[0],
                        y1: core_box[1],
                        x2: core_box[2],
                        y2: core_box[3],
                        name: core_name.clone(),
                        stretch: None,
                    })],
                };
                let core_mask = rasterize_glyph(&core_glyph, store, params, 64);
                let residual_outer: Vec<f32> = target
                    .features_64
                    .ink
                    .iter()
                    .zip(core_mask.iter())
                    .map(|(&t, &c)| (t - c).max(0.0))
                    .collect();
                let outer_picks = search_region_picks(
                    &residual_outer,
                    split_plan[0],
                    index,
                    store,
                    params,
                    region_embedder,
                );
                if !outer_picks.is_empty() {
                    region_candidates.push(outer_picks);
                    region_candidates.push(inner_picks);
                }
            }
        } else {
            for box_kage in &split_plan {
                let picks = search_region_picks(
                    &target.features_64.ink,
                    *box_kage,
                    index,
                    store,
                    params,
                    region_embedder,
                );
                if picks.is_empty() {
                    region_candidates.clear();
                    break;
                }
                region_candidates.push(picks);
            }
        }

        if region_candidates.len() != split_plan.len() {
            continue;
        }

        // Cartesian beam of component combinations (up to 9 combinations per split)
        let mut combos: Vec<Vec<(String, [f32; 4])>> = vec![Vec::new()];
        for choices in region_candidates {
            let mut next = Vec::new();
            for prefix in &combos {
                for choice in &choices {
                    let mut c = prefix.clone();
                    c.push(choice.clone());
                    next.push(c);
                }
            }
            next.truncate(9);
            combos = next;
        }

        let mut scored_combos = Vec::new();
        for combo in combos {
            let glyph = KageGlyph {
                entries: combo
                    .iter()
                    .map(|(name, b)| {
                        KageEntry::Component(ComponentRef {
                            a1: 0,
                            a2: 0,
                            x1: b[0],
                            y1: b[1],
                            x2: b[2],
                            y2: b[3],
                            name: name.clone(),
                            stretch: None,
                        })
                    })
                    .collect(),
            };
            let mask64 = rasterize_glyph(&glyph, store, params, 64);
            let e = fast_energy_64(&target.features_64, &mask64);
            scored_combos.push((e, glyph, combo));
        }
        scored_combos.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));

        let opt_cfg = OptimizeConfig {
            style,
            max_rounds: 2,
            global_align: true,
            optimize_components: true,
            optimize_strokes: false,
            optimize_ornaments: false,
            prune_redundant_strokes: false,
        };

        for (_, glyph, combo) in scored_combos.into_iter().take(2) {
            let (opt_glyph, opt_rep) = optimize_kage(target, &glyph, store, &opt_cfg);
            let names: Vec<_> = combo.iter().map(|(n, _)| n.as_str()).collect();
            let joined = names.join(" + ");
            if best_composed
                .as_ref()
                .map_or(true, |b| opt_rep.composite_score > b.1.composite_score)
            {
                best_composed = Some((opt_glyph.clone(), opt_rep.clone(), joined.clone()));
            }
            out.push(DerivedCandidate {
                strategy: DerivationStrategy::ComponentCompose,
                kage: opt_glyph.to_kage_string(),
                source_reference: Some(joined),
                quality: opt_rep,
            });
        }
    }

    // Hybrid refinement: keep 99: components and graft up to 6 clean strokes for large residual blobs
    if let Some((top_glyph, top_rep, top_names)) = best_composed {
        if top_rep.iou >= 0.55 && top_rep.max_missing_blob >= 18 {
            let cur_mask = rasterize_glyph(&top_glyph, store, params, 128);
            let t128 = &target.features_128.ink;
            let mut missing_128 = vec![0.0f32; 128 * 128];
            for i in 0..(128 * 128) {
                if t128[i] >= 0.4 && cur_mask[i] < 0.3 {
                    missing_128[i] = t128[i];
                }
            }
            let grafted = extract_strokes_from_mask(
                &missing_128,
                &target.features_128.sdf,
                target.script_hint,
                4,
            );
            if !grafted.is_empty() {
                let mut hybrid_glyph = top_glyph;
                for s in grafted.into_iter().take(6) {
                    hybrid_glyph.entries.push(KageEntry::Stroke(s));
                }
                let hybrid_cfg = OptimizeConfig {
                    style,
                    max_rounds: 2,
                    global_align: true,
                    optimize_components: true,
                    optimize_strokes: true,
                    optimize_ornaments: false,
                    prune_redundant_strokes: true,
                };
                let (opt_hybrid, rep_hybrid) =
                    optimize_kage(target, &hybrid_glyph, store, &hybrid_cfg);
                if rep_hybrid.composite_score > top_rep.composite_score {
                    out.push(DerivedCandidate {
                        strategy: DerivationStrategy::ComponentCompose,
                        kage: opt_hybrid.to_kage_string(),
                        source_reference: Some(format!("{top_names} +graft")),
                        quality: rep_hybrid,
                    });
                }
            }
        }
    }

    out
}

fn detect_structural_splits(ink64: &[f32], s: usize) -> Vec<Vec<[f32; 4]>> {
    // Compute horizontal & vertical ink projections + overall ink bounding box
    let mut col_sum = vec![0.0f32; s];
    let mut row_sum = vec![0.0f32; s];
    let mut min_x = s;
    let mut max_x = 0usize;
    let mut min_y = s;
    let mut max_y = 0usize;
    for y in 0..s {
        for x in 0..s {
            let v = ink64[y * s + x];
            col_sum[x] += v;
            row_sum[y] += v;
            if v > 0.35 {
                min_x = min_x.min(x);
                max_x = max_x.max(x);
                min_y = min_y.min(y);
                max_y = max_y.max(y);
            }
        }
    }
    if max_x <= min_x + 4 || max_y <= min_y + 4 {
        return Vec::new();
    }

    let scale = 200.0 / s as f32;
    let bx1 = (min_x as f32 * scale - 4.0).max(4.0);
    let by1 = (min_y as f32 * scale - 4.0).max(4.0);
    let bx2 = ((max_x + 1) as f32 * scale + 4.0).min(196.0);
    let by2 = ((max_y + 1) as f32 * scale + 4.0).min(196.0);

    let mut splits = Vec::new();

    // Vertical split valley (Left-Right ⿰)
    let x_lo = min_x + ((max_x - min_x) as f32 * 0.24) as usize;
    let x_hi = min_x + ((max_x - min_x) as f32 * 0.72) as usize;
    if x_hi > x_lo {
        let mut best_x = (x_lo + x_hi) / 2;
        let mut best_v = f32::INFINITY;
        for x in x_lo..=x_hi {
            if col_sum[x] < best_v {
                best_v = col_sum[x];
                best_x = x;
            }
        }
        let split_x = (best_x as f32 + 0.5) * scale;
        splits.push(vec![
            [bx1, by1, (split_x + 3.0).min(190.0), by2],
            [(split_x - 3.0).max(10.0), by1, bx2, by2],
        ]);
    }
    // Classic 35:65 left-right radical split fallback
    splits.push(vec![
        [bx1, by1, (bx1 + (bx2 - bx1) * 0.42), by2],
        [(bx1 + (bx2 - bx1) * 0.36), by1, bx2, by2],
    ]);

    // Horizontal split valley (Top-Bottom ⿱)
    let y_lo = min_y + ((max_y - min_y) as f32 * 0.22) as usize;
    let y_hi = min_y + ((max_y - min_y) as f32 * 0.75) as usize;
    if y_hi > y_lo {
        let mut best_y = (y_lo + y_hi) / 2;
        let mut best_v = f32::INFINITY;
        for y in y_lo..=y_hi {
            if row_sum[y] < best_v {
                best_v = row_sum[y];
                best_y = y;
            }
        }
        let split_y = (best_y as f32 + 0.5) * scale;
        splits.push(vec![
            [bx1, by1, bx2, (split_y + 3.0).min(190.0)],
            [bx1, (split_y - 3.0).max(10.0), bx2, by2],
        ]);
    }

    // Top crown + bottom body (艹 / ⺮ / 雨)
    let w = bx2 - bx1;
    let h = by2 - by1;
    splits.push(vec![
        [bx1, by1, bx2, (by1 + h * 0.34).min(190.0)],
        [bx1, (by1 + h * 0.24).max(10.0), bx2, by2],
    ]);

    // 3-way Left-Mid-Right (⿲) when two horizontal valleys exist
    let x1_lo = min_x + ((max_x - min_x) as f32 * 0.22) as usize;
    let x1_hi = min_x + ((max_x - min_x) as f32 * 0.46) as usize;
    let x2_lo = min_x + ((max_x - min_x) as f32 * 0.54) as usize;
    let x2_hi = min_x + ((max_x - min_x) as f32 * 0.78) as usize;
    if x1_hi > x1_lo && x2_hi > x2_lo {
        let bx_l = (x1_lo..=x1_hi)
            .min_by(|&a, &b| col_sum[a].total_cmp(&col_sum[b]))
            .unwrap_or(x1_lo);
        let bx_r = (x2_lo..=x2_hi)
            .min_by(|&a, &b| col_sum[a].total_cmp(&col_sum[b]))
            .unwrap_or(x2_lo);
        let sx1 = (bx_l as f32 + 0.5) * scale;
        let sx2 = (bx_r as f32 + 0.5) * scale;
        if sx2 > sx1 + 18.0 {
            splits.push(vec![
                [bx1, by1, (sx1 + 2.0).min(180.0), by2],
                [(sx1 - 2.0).max(8.0), by1, (sx2 + 2.0).min(192.0), by2],
                [(sx2 - 2.0).max(16.0), by1, bx2, by2],
            ]);
        }
    }

    // Enclosure / wrap splits: outer frame box_0 + inner core box_1
    // Left-bottom wrap (辶 / 廴)
    splits.push(vec![
        [bx1, by1, bx2, by2],
        [
            (bx1 + w * 0.28).min(180.0),
            by1,
            bx2,
            (by1 + h * 0.80).max(by1 + 18.0),
        ],
    ]);
    // Top-left wrap (广 / 尸 / 疒)
    splits.push(vec![
        [bx1, by1, bx2, by2],
        [
            (bx1 + w * 0.24).min(180.0),
            (by1 + h * 0.20).min(180.0),
            bx2,
            by2,
        ],
    ]);

    splits
}

fn crop_and_normalize_region(ink64: &[f32], s: usize, box_kage: [f32; 4]) -> Vec<f32> {
    let scale = s as f32 / 200.0;
    let x1 = (box_kage[0] * scale).max(0.0);
    let y1 = (box_kage[1] * scale).max(0.0);
    let x2 = (box_kage[2] * scale).min(s as f32);
    let y2 = (box_kage[3] * scale).min(s as f32);
    let rw = (x2 - x1).max(1.0);
    let rh = (y2 - y1).max(1.0);

    let mut out = vec![0.0f32; s * s];
    for dy in 0..s {
        for dx in 0..s {
            let sx = x1 + (dx as f32 + 0.5) / s as f32 * rw - 0.5;
            let sy = y1 + (dy as f32 + 0.5) / s as f32 * rh - 0.5;
            let ix = sx.round() as isize;
            let iy = sy.round() as isize;
            if ix >= 0 && iy >= 0 && (ix as usize) < s && (iy as usize) < s {
                out[dy * s + dx] = ink64[iy as usize * s + ix as usize];
            }
        }
    }
    out
}

/// Strategy 3: Medial-axis skeleton tracing + inverse-rendering optimization (Kanji/Kana/Kuzushiji).
pub fn derive_skeleton_trace(
    target: &TargetGlyph,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> Vec<DerivedCandidate> {
    derive_skeleton_candidates(target, store, style)
        .into_iter()
        .map(|(src, kage, quality)| DerivedCandidate {
            strategy: DerivationStrategy::SkeletonTrace,
            kage,
            source_reference: Some(src),
            quality,
        })
        .collect()
}

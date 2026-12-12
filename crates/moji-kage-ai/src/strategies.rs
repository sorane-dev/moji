use moji_glyph_io::{
    connected_components, extract_features_from_ink, largest_blob_area, ScriptHint, TargetGlyph,
};
use moji_kage::{
    parse_kage_lossy, rasterize_glyph, resolve_glyph, ComponentRef, ComponentStore, FontStyle,
    KageEntry, KageGlyph, StyleParams,
};
use serde::{Deserialize, Serialize};

use crate::eval::{evaluate_kage, fast_energy_64, QualityReport};
use crate::index::GlyphIndex;
use crate::optimizer::{optimize_kage, OptimizeConfig};
use crate::skeleton_trace::{extract_strokes_from_mask, trace_target_to_kage};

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

/// Strategy 1: Whole-glyph retrieval + residual stroke surgery + inverse optimization.
pub fn derive_whole_glyph_edit(
    target: &TargetGlyph,
    index: &GlyphIndex,
    store: &dyn ComponentStore,
    query_neural: Option<&[f32]>,
    style: FontStyle,
) -> Vec<DerivedCandidate> {
    let hits = index.search_by_features(&target.features_64, query_neural, 64, false);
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
    reranked.truncate(6);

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
    let mut best_cand: Option<(KageGlyph, QualityReport, String)> = None;
    for (idx, _e, base_glyph) in reranked {
        let ref_name = index.entries[idx].name.clone();
        // Option A: Keep component structure cleanly and optimize bounding box / strokes
        let (opt_clean, rep_clean) = optimize_kage(target, &base_glyph, store, &opt_cfg_clean);
        if best_cand
            .as_ref()
            .map_or(true, |b| rep_clean.composite_score > b.1.composite_score)
        {
            best_cand = Some((opt_clean.clone(), rep_clean.clone(), ref_name.clone()));
        }
        out.push(DerivedCandidate {
            strategy: DerivationStrategy::WholeGlyphEdit,
            kage: opt_clean.to_kage_string(),
            source_reference: Some(ref_name.clone()),
            quality: rep_clean,
        });

        // Option B: Residual stroke surgery (expand strokes, drop >65% extraneous, graft missing blobs)
        let expanded = resolve_glyph(&opt_clean, store, 16);
        if expanded.len() <= 48 && !expanded.is_empty() {
            let surgeried = apply_residual_surgery(target, &expanded, store, style);
            if !surgeried.entries.is_empty() {
                let (opt_surg, rep_surg) = optimize_kage(target, &surgeried, store, &opt_cfg_surg);
                let surg_ref = format!("{ref_name}+surgery");
                if best_cand
                    .as_ref()
                    .map_or(true, |b| rep_surg.composite_score > b.1.composite_score)
                {
                    best_cand = Some((opt_surg.clone(), rep_surg.clone(), surg_ref.clone()));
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
    if let Some((bg, brep, bref)) = best_cand {
        if let Some((fg, fq)) = fill_residual_holes(target, &bg, &brep, store, style) {
            out.push(DerivedCandidate {
                strategy: DerivationStrategy::WholeGlyphEdit,
                kage: fg.to_kage_string(),
                source_reference: Some(format!("{bref}+fill")),
                quality: fq,
            });
        }
    }
    out
}

fn apply_residual_surgery(
    target: &TargetGlyph,
    expanded: &[moji_kage::ExpandedStroke],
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

/// Strategy 2: Spatial decomposition + positional component search (`99:...`).
pub fn derive_component_compose(
    target: &TargetGlyph,
    index: &GlyphIndex,
    store: &dyn ComponentStore,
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
        for box_kage in &split_plan {
            let mut region_hits: Vec<(f32, String, [f32; 4])> = Vec::new();

            // Path A: Positional `-01..-10` components live at native canvas [0, 0, 200, 200]
            let masked = mask_region_in_place(&target.features_64.ink, 64, *box_kage);
            let masked_feat = extract_features_from_ink(&masked, 64);
            if masked_feat.ink_ratio >= 0.008 {
                for h in index.search_positional_components(&masked_feat, 12) {
                    let (cg, _) = parse_kage_lossy(&h.kage);
                    let mask64 = rasterize_glyph(&cg, store, params, 64);
                    let e = fast_energy_64(&masked_feat, &mask64);
                    region_hits.push((e - 0.02, h.name, [0.0f32, 0.0, 200.0, 200.0]));
                }
            }

            // Path B: Full-canvas WholeKanji / `-rad` components normalized into box_kage
            let cropped = crop_and_normalize_region(&target.features_64.ink, 64, *box_kage);
            let sub_feat = extract_features_from_ink(&cropped, 64);
            if sub_feat.ink_ratio >= 0.01 {
                for h in index.search_full_components(&sub_feat, 12) {
                    let (cg, _) = parse_kage_lossy(&h.kage);
                    let mask64 = rasterize_glyph(&cg, store, params, 64);
                    let norm64 = if let Some(bbox) = tight_ink_bbox_kage(&mask64, 64) {
                        crop_and_normalize_region(&mask64, 64, bbox)
                    } else {
                        mask64
                    };
                    let e = fast_energy_64(&sub_feat, &norm64);
                    region_hits.push((e, h.name, *box_kage));
                }
            }

            if masked_feat.ink_ratio < 0.008 && sub_feat.ink_ratio < 0.01 {
                continue;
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
            if picks.is_empty() {
                region_candidates.clear();
                break;
            }
            region_candidates.push(picks);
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

    // Hybrid refinement: keep 99: components and graft up to 4 clean strokes for large residual blobs
    if let Some((top_glyph, top_rep, top_names)) = best_composed {
        if top_rep.iou >= 0.55 && top_rep.max_missing_blob >= 20 {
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
                for s in grafted.into_iter().take(4) {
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
                let (opt_hybrid, rep_hybrid) = optimize_kage(target, &hybrid_glyph, store, &hybrid_cfg);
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

    // Connected-component check for Enclosure (⿸ / ⿺) or Left-Mid-Right (⿲)
    let bin: Vec<bool> = ink64.iter().map(|&v| v > 0.35).collect();
    let (_labels, cc_count) = connected_components(&bin, s, s);
    if cc_count >= 2 {
        // Enclosure top-left outer frame + inner core
        splits.push(vec![
            [bx1, by1, bx2, by2],
            [
                bx1 + (bx2 - bx1) * 0.25,
                by1 + (by2 - by1) * 0.22,
                bx2 - 4.0,
                by2 - 4.0,
            ],
        ]);
    }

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

fn fill_residual_holes(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> Option<(KageGlyph, QualityReport)> {
    if rep.max_missing_blob < 16 || rep.stroke_count > 34 {
        return None;
    }
    let params = StyleParams::for_style(style);
    let cur_mask = rasterize_glyph(glyph, store, params, 128);
    let t128 = &target.features_128.ink;
    let mut missing_128 = vec![0.0f32; 128 * 128];
    for i in 0..(128 * 128) {
        if t128[i] >= 0.4 && cur_mask[i] < 0.3 {
            missing_128[i] = t128[i];
        }
    }
    let extracted = extract_strokes_from_mask(
        &missing_128,
        &target.features_128.sdf,
        target.script_hint,
        3,
    );
    let mut cands: Vec<_> = extracted
        .into_iter()
        .filter(|s| s.points.len() >= 2 && s.points[0].dist(*s.points.last().unwrap()) >= 6.0)
        .collect();
    if cands.is_empty() {
        return None;
    }
    cands.sort_by(|a, b| {
        let ca = a.points[0].dist(*a.points.last().unwrap());
        let cb = b.points[0].dist(*b.points.last().unwrap());
        cb.partial_cmp(&ca).unwrap_or(std::cmp::Ordering::Equal)
    });

    let mut cand_glyph = glyph.clone();
    for s in cands.into_iter().take(4) {
        cand_glyph.entries.push(KageEntry::Stroke(s));
    }
    let opt_cfg = OptimizeConfig {
        style,
        max_rounds: 1,
        global_align: false,
        optimize_components: glyph.component_count() > 0,
        optimize_strokes: true,
        optimize_ornaments: false,
        prune_redundant_strokes: false,
    };
    let (filled, filled_rep) = optimize_kage(target, &cand_glyph, store, &opt_cfg);
    if filled_rep.composite_score > rep.composite_score + 0.002
        || (filled_rep.iou > rep.iou + 0.008 && filled_rep.composite_score >= rep.composite_score)
    {
        Some((filled, filled_rep))
    } else {
        None
    }
}

/// Strategy 3: Medial-axis skeleton tracing + inverse-rendering optimization (Kanji/Kana/Kuzushiji).
pub fn derive_skeleton_trace(
    target: &TargetGlyph,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> Vec<DerivedCandidate> {
    let traced = trace_target_to_kage(target);
    if traced.entries.is_empty() {
        return Vec::new();
    }
    let opt_cfg = OptimizeConfig {
        style,
        max_rounds: 2,
        global_align: true,
        optimize_components: false,
        optimize_strokes: true,
        optimize_ornaments: true,
        prune_redundant_strokes: true,
    };
    let (opt_glyph, opt_rep) = optimize_kage(target, &traced, store, &opt_cfg);
    let raw_rep = evaluate_kage(target, &traced, store, style);

    let mut out = Vec::new();
    if let Some((fg, fq)) = fill_residual_holes(target, &opt_glyph, &opt_rep, store, style) {
        out.push(DerivedCandidate {
            strategy: DerivationStrategy::SkeletonTrace,
            kage: fg.to_kage_string(),
            source_reference: Some("medial_axis+optimize+fill".into()),
            quality: fq,
        });
    }
    let opt_composite = opt_rep.composite_score;
    out.push(DerivedCandidate {
        strategy: DerivationStrategy::SkeletonTrace,
        kage: opt_glyph.to_kage_string(),
        source_reference: Some("medial_axis+optimize".into()),
        quality: opt_rep,
    });
    if raw_rep.composite_score > opt_composite {
        out.push(DerivedCandidate {
            strategy: DerivationStrategy::SkeletonTrace,
            kage: traced.to_kage_string(),
            source_reference: Some("medial_axis_raw".into()),
            quality: raw_rep,
        });
    }
    out
}

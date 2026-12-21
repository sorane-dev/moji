use moji_glyph_io::{GlyphFeatures, TargetGlyph, connected_components, largest_blob_area};
use moji_kage_engine::{
    FontStyle, StyleParams,
    raster::{StrokeRasterCache, rasterize_doc_glyph as rasterize_glyph},
};
use moji_kage_format::GlyphStore as ComponentStore;
use moji_kage_format::doc::{KageEntry, KageGlyph, KageStroke, Point, StrokeKind};
use serde::{Deserialize, Serialize};

use crate::eval::{QualityReport, TriageStatus, evaluate_kage, fast_energy_64};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct OptimizeConfig {
    pub style: FontStyle,
    pub max_rounds: usize,
    pub global_align: bool,
    pub optimize_components: bool,
    pub optimize_strokes: bool,
    pub optimize_ornaments: bool,
    #[serde(default = "default_prune")]
    pub prune_redundant_strokes: bool,
}

fn default_prune() -> bool {
    true
}

impl Default for OptimizeConfig {
    fn default() -> Self {
        Self {
            style: FontStyle::Mincho,
            max_rounds: 2,
            global_align: true,
            optimize_components: true,
            optimize_strokes: true,
            optimize_ornaments: true,
            prune_redundant_strokes: true,
        }
    }
}

pub fn optimize_kage(
    target: &TargetGlyph,
    initial: &KageGlyph,
    store: &dyn ComponentStore,
    config: &OptimizeConfig,
) -> (KageGlyph, QualityReport) {
    let mut glyph = initial.clone();
    if glyph.entries.is_empty() {
        let rep = evaluate_kage(target, &glyph, store, config.style);
        return (glyph, rep);
    }

    let params = StyleParams::for_style(config.style);
    let target64 = &target.features_64;

    // Phase A: Global shift & scale alignment on all top-level entries
    if config.global_align {
        let mut best_energy = fast_energy_64(target64, &rasterize_glyph(&glyph, store, params, 64));
        for &step in &[6.0f32, 3.0, 1.5] {
            for (dx, dy) in [(-step, 0.0), (step, 0.0), (0.0, -step), (0.0, step)] {
                let cand = transform_glyph_global(&glyph, dx, dy, 1.0, 1.0);
                let e = fast_energy_64(target64, &rasterize_glyph(&cand, store, params, 64));
                if e + 1e-4 < best_energy {
                    best_energy = e;
                    glyph = cand;
                }
            }
            let s_step = step / 100.0;
            for (sx, sy) in [
                (1.0 + s_step, 1.0 + s_step),
                (1.0 - s_step, 1.0 - s_step),
                (1.0 + s_step, 1.0),
                (1.0 - s_step, 1.0),
                (1.0, 1.0 + s_step),
                (1.0, 1.0 - s_step),
            ] {
                let cand = transform_glyph_global(&glyph, 0.0, 0.0, sx, sy);
                let e = fast_energy_64(target64, &rasterize_glyph(&cand, store, params, 64));
                if e + 1e-4 < best_energy {
                    best_energy = e;
                    glyph = cand;
                }
            }
        }
    }

    // Build incremental per-entry raster cache at 64x64 for fast local search
    let mut cache = StrokeRasterCache::build(&glyph, store, params, 64);
    let mut best_energy = fast_energy_64(target64, &cache.composite());

    let steps = [6.0f32, 3.0, 1.0];
    for _round in 0..config.max_rounds {
        if !polish_entries_round(
            &mut glyph,
            &mut cache,
            target64,
            store,
            config,
            &steps,
            &mut best_energy,
        ) {
            break;
        }
    }

    // Phase C: Greedy contribution-based stroke pruning (removes redundant tiny fragments)
    if config.prune_redundant_strokes && glyph.entries.len() > 1 {
        let mut candidates: Vec<(usize, f32)> = glyph
            .entries
            .iter()
            .enumerate()
            .filter_map(|(idx, e)| match e {
                KageEntry::Stroke(s) => {
                    let chord = if s.points.len() >= 2 {
                        s.points[0].dist(*s.points.last().unwrap())
                    } else {
                        0.0
                    };
                    Some((idx, chord))
                }
                _ => None,
            })
            .collect();
        candidates.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

        let mut initial_energy = best_energy;
        let empty_mask = vec![0.0f32; 64 * 64];
        let mut dropped = vec![false; glyph.entries.len()];
        let mut active_count = glyph.entries.len();
        let mut pruned_any = false;

        for (idx, chord) in candidates {
            if active_count <= 1 {
                break;
            }
            let comp = cache.composite_with_candidate(idx, &empty_mask);
            let e_without = fast_energy_64(target64, &comp);
            let (tol, max_drift) = if chord < 9.5 {
                (0.0040, 0.014)
            } else if chord < 15.0 {
                (0.0012, 0.010)
            } else {
                (0.0002, 0.008)
            };
            if e_without <= best_energy + tol && e_without <= initial_energy + max_drift {
                dropped[idx] = true;
                cache.clear_entry(idx);
                best_energy = e_without;
                if e_without < initial_energy {
                    initial_energy = e_without;
                }
                active_count -= 1;
                pruned_any = true;
            }
        }

        if pruned_any {
            let mut kept = Vec::with_capacity(active_count);
            for (i, entry) in glyph.entries.into_iter().enumerate() {
                if !dropped[i] {
                    kept.push(entry);
                }
            }
            glyph.entries = kept;
            cache = StrokeRasterCache::build(&glyph, store, params, 64);
            best_energy = fast_energy_64(target64, &cache.composite());
            if config.optimize_strokes {
                let _ = polish_entries_round(
                    &mut glyph,
                    &mut cache,
                    target64,
                    store,
                    config,
                    &[2.0f32, 1.0],
                    &mut best_energy,
                );
            }
        }
    }

    // Phase D: Discrete head/tail ornament polish on raw strokes
    if config.optimize_ornaments {
        polish_ornaments_pass(&mut glyph, &mut cache, target64, store, &mut best_energy);
    }

    let report = evaluate_kage(target, &glyph, store, config.style);
    (glyph, report)
}

/// Apply final `mincho-v2` residual trim and fine polish to a finished candidate:
/// - Pass 0: prune mutually-masking redundant duplicate raw strokes (`>= 82%` covered by other entries).
/// - Pass 1: prune spurious raw strokes (`outside_ratio >= 0.65`) and extra-blob culprits / overlapping pairs.
/// - Pass 2: targeted trim, shift, control-point pull, ornament slimming, and component edge adjust on `extra_64` culprits.
/// - Pass 3: PCA-fit single-stroke patching of concentrated `missing_64` blobs (`max_missing_blob > 18`).
/// - Pass 4: 1-round density-matched fine coordinate + paired-ornament polish.
/// - Pass 5: selective standard KAGE `narrow` (`101..107`) optical slimming for over-thick glyphs.
///   Strictly guarded against triage-status demotion or score regressions.
pub fn polish_final_mincho_v2(
    target: &TargetGlyph,
    initial: &KageGlyph,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let initial_rep = evaluate_kage(target, initial, store, style);
    if initial.entries.is_empty() {
        return (initial.clone(), initial_rep);
    }

    let mut glyph = initial.clone();
    let params = StyleParams::for_style(style);
    let target64 = &target.features_64;
    let t_bin_64: Vec<bool> = target64.ink.iter().map(|&v| v >= 0.4).collect();
    let mut cache = StrokeRasterCache::build(&glyph, store, params, 64);
    let mut comp = cache.composite();
    let mut cur_energy = fast_energy_64(target64, &comp);
    let (mut cur_miss, mut cur_extra) = mask_blob_stats_64(&t_bin_64, &comp);
    let empty_mask = vec![0.0f32; 64 * 64];
    let needs_repair = initial_rep.status != TriageStatus::HighConfidence;

    // Pass 0: Redundant / mutually-masking duplicate raw-stroke deduplication
    if needs_repair && glyph.entries.len() > 1 {
        let mut cover_count = vec![0u16; 64 * 64];
        for idx in 0..glyph.entries.len() {
            if let Some(m) = cache.entry_mask(idx) {
                for i in 0..(64 * 64) {
                    if m[i] >= 0.4 {
                        cover_count[i] = cover_count[i].saturating_add(1);
                    }
                }
            }
        }
        let mut dup_cands: Vec<(usize, f32)> = glyph
            .entries
            .iter()
            .enumerate()
            .filter_map(|(idx, e)| {
                if !matches!(e, KageEntry::Stroke(_)) {
                    return None;
                }
                let m = cache.entry_mask(idx)?;
                let mut total_px = 0usize;
                let mut covered_px = 0usize;
                for i in 0..(64 * 64) {
                    if m[i] >= 0.4 {
                        total_px += 1;
                        if cover_count[i] >= 2 {
                            covered_px += 1;
                        }
                    }
                }
                if total_px == 0 {
                    return Some((idx, 1.0));
                }
                let ratio = covered_px as f32 / total_px as f32;
                (ratio >= 0.82).then_some((idx, ratio))
            })
            .collect();
        dup_cands.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));

        let mut dropped = vec![false; glyph.entries.len()];
        let mut active_count = glyph.entries.len();
        let mut dropped_any = false;
        for (idx, _) in dup_cands {
            if active_count <= 1 {
                break;
            }
            let Some(m) = cache.entry_mask(idx) else {
                continue;
            };
            let mut total_px = 0usize;
            let mut covered_px = 0usize;
            for i in 0..(64 * 64) {
                if m[i] >= 0.4 {
                    total_px += 1;
                    if cover_count[i] >= 2 {
                        covered_px += 1;
                    }
                }
            }
            if total_px > 0 && (covered_px as f32 / total_px as f32) < 0.82 {
                continue;
            }
            let without = cache.composite_with_candidate(idx, &empty_mask);
            let e_without = fast_energy_64(target64, &without);
            let (miss_w, extra_w) = mask_blob_stats_64(&t_bin_64, &without);
            if e_without <= cur_energy + 0.0015
                && miss_w <= cur_miss.max(16) + 1
                && extra_w <= cur_extra
            {
                for i in 0..(64 * 64) {
                    if m[i] >= 0.4 {
                        cover_count[i] = cover_count[i].saturating_sub(1);
                    }
                }
                dropped[idx] = true;
                cache.clear_entry(idx);
                cur_energy = e_without;
                cur_miss = miss_w;
                cur_extra = extra_w;
                active_count -= 1;
                dropped_any = true;
            }
        }
        if dropped_any {
            let mut kept = Vec::with_capacity(active_count);
            for (i, entry) in glyph.entries.into_iter().enumerate() {
                if !dropped[i] {
                    kept.push(entry);
                }
            }
            glyph.entries = kept;
            cache = StrokeRasterCache::build(&glyph, store, params, 64);
            comp = cache.composite();
            cur_energy = fast_energy_64(target64, &comp);
            (cur_miss, cur_extra) = mask_blob_stats_64(&t_bin_64, &comp);
        }
    }

    // Pass 0B: Global affine alignment (small translations + mild anisotropic scale around center)
    if needs_repair && !glyph.entries.is_empty() {
        let mut cur_p0_0b = moji_kage_format::analyze_kage_doc(&glyph, store)
            .summary
            .p0_count;
        let mut cur_obj = blob_objective_64(cur_energy, cur_miss, cur_extra);
        let transforms: &[(f32, f32, f32, f32)] = &[
            (-4.0, 0.0, 1.0, 1.0),
            (4.0, 0.0, 1.0, 1.0),
            (0.0, -4.0, 1.0, 1.0),
            (0.0, 4.0, 1.0, 1.0),
            (-2.0, 0.0, 1.0, 1.0),
            (2.0, 0.0, 1.0, 1.0),
            (0.0, -2.0, 1.0, 1.0),
            (0.0, 2.0, 1.0, 1.0),
            (-1.0, 0.0, 1.0, 1.0),
            (1.0, 0.0, 1.0, 1.0),
            (0.0, -1.0, 1.0, 1.0),
            (0.0, 1.0, 1.0, 1.0),
            (0.0, 0.0, 1.02, 1.0),
            (0.0, 0.0, 0.98, 1.0),
            (0.0, 0.0, 1.0, 1.02),
            (0.0, 0.0, 1.0, 0.98),
            (0.0, 0.0, 1.02, 1.02),
            (0.0, 0.0, 0.98, 0.98),
            (0.0, 0.0, 1.035, 1.0),
            (0.0, 0.0, 1.0, 1.035),
            (0.0, 0.0, 0.965, 1.0),
            (0.0, 0.0, 1.0, 0.965),
        ];
        struct AlignTrial {
            glyph: KageGlyph,
            cache: StrokeRasterCache,
            comp: Vec<f32>,
            energy: f32,
            miss: usize,
            extra: usize,
            obj: f32,
            p0: usize,
        }
        for _round in 0..2 {
            let mut best_trial: Option<AlignTrial> = None;
            for &(dx, dy, sx, sy) in transforms {
                let mut trial = glyph.clone();
                let mut valid = true;
                for entry in &mut trial.entries {
                    match entry {
                        KageEntry::Stroke(s) => {
                            for p in &mut s.points {
                                p.x = (100.0 + (p.x - 100.0) * sx + dx).clamp(4.0, 196.0);
                                p.y = (100.0 + (p.y - 100.0) * sy + dy).clamp(4.0, 196.0);
                            }
                        }
                        KageEntry::Component(c) => {
                            let nx1 = (100.0 + (c.x1 - 100.0) * sx + dx).clamp(-10.0, 210.0);
                            let ny1 = (100.0 + (c.y1 - 100.0) * sy + dy).clamp(-10.0, 210.0);
                            let nx2 = (100.0 + (c.x2 - 100.0) * sx + dx).clamp(-10.0, 210.0);
                            let ny2 = (100.0 + (c.y2 - 100.0) * sy + dy).clamp(-10.0, 210.0);
                            if nx2 < nx1 + 8.0 || ny2 < ny1 + 8.0 {
                                valid = false;
                                break;
                            }
                            c.x1 = nx1;
                            c.y1 = ny1;
                            c.x2 = nx2;
                            c.y2 = ny2;
                        }
                        KageEntry::Transform(_) => {}
                    }
                }
                if !valid {
                    continue;
                }
                let tcache = StrokeRasterCache::build(&trial, store, params, 64);
                let tcomp = tcache.composite();
                let te = fast_energy_64(target64, &tcomp);
                if te > cur_energy + 0.004 {
                    continue;
                }
                let (tm, tx) = mask_blob_stats_64(&t_bin_64, &tcomp);
                let tobj = blob_objective_64(te, tm, tx);
                if tobj + 2e-4 >= cur_obj {
                    continue;
                }
                if best_trial.as_ref().is_some_and(|b| tobj >= b.obj) {
                    continue;
                }
                let tp0 = moji_kage_format::analyze_kage_doc(&trial, store)
                    .summary
                    .p0_count;
                if tp0 > cur_p0_0b {
                    continue;
                }
                best_trial = Some(AlignTrial {
                    glyph: trial,
                    cache: tcache,
                    comp: tcomp,
                    energy: te,
                    miss: tm,
                    extra: tx,
                    obj: tobj,
                    p0: tp0,
                });
            }
            if let Some(best) = best_trial {
                glyph = best.glyph;
                cache = best.cache;
                comp = best.comp;
                cur_energy = best.energy;
                cur_miss = best.miss;
                cur_extra = best.extra;
                cur_obj = best.obj;
                cur_p0_0b = best.p0;
            } else {
                break;
            }
        }
    }

    // Pass 1A: Spurious raw-stroke removal when most of a stroke lies outside target ink
    if glyph.entries.len() > 1 {
        let mut outside_candidates: Vec<(usize, f32)> = glyph
            .entries
            .iter()
            .enumerate()
            .filter_map(|(idx, e)| {
                if !matches!(e, KageEntry::Stroke(_)) {
                    return None;
                }
                let mask = cache.entry_mask(idx)?;
                let mut total_px = 0usize;
                let mut outside_px = 0usize;
                for i in 0..(64 * 64) {
                    if mask[i] >= 0.4 {
                        total_px += 1;
                        if !t_bin_64[i] {
                            outside_px += 1;
                        }
                    }
                }
                if total_px == 0 {
                    return Some((idx, 1.0));
                }
                let ratio = outside_px as f32 / total_px as f32;
                (ratio >= 0.65).then_some((idx, ratio))
            })
            .collect();
        outside_candidates
            .sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));

        let mut dropped = vec![false; glyph.entries.len()];
        let mut active_count = glyph.entries.len();
        let mut dropped_any = false;
        for (idx, _ratio) in outside_candidates {
            if active_count <= 1 {
                break;
            }
            let without = cache.composite_with_candidate(idx, &empty_mask);
            let e_without = fast_energy_64(target64, &without);
            let (miss_w, extra_w) = mask_blob_stats_64(&t_bin_64, &without);
            let improves_blob = extra_w + 2 <= cur_extra
                && miss_w <= cur_miss + 1
                && e_without <= cur_energy + 0.0025;
            if e_without + 1e-4 < cur_energy || improves_blob {
                dropped[idx] = true;
                cache.clear_entry(idx);
                cur_energy = e_without;
                cur_miss = miss_w;
                cur_extra = extra_w;
                active_count -= 1;
                dropped_any = true;
            }
        }
        if dropped_any {
            let mut kept = Vec::with_capacity(active_count);
            for (i, entry) in glyph.entries.into_iter().enumerate() {
                if !dropped[i] {
                    kept.push(entry);
                }
            }
            glyph.entries = kept;
            cache = StrokeRasterCache::build(&glyph, store, params, 64);
            comp = cache.composite();
            cur_energy = fast_energy_64(target64, &comp);
            (cur_miss, cur_extra) = mask_blob_stats_64(&t_bin_64, &comp);
        }
    }

    // Pass 1B: Largest extra-blob culprit single/pair pruning
    for _iter in 0..3 {
        if !needs_repair || cur_extra <= 18 || glyph.entries.len() <= 1 {
            break;
        }
        let extra_64 = extra_mask_64(&t_bin_64, &comp);
        let (eb_area, eb_mask) = largest_blob_mask_64(&extra_64);
        if eb_area <= 18 {
            break;
        }
        let mut culprits: Vec<(usize, usize, f32)> = glyph
            .entries
            .iter()
            .enumerate()
            .filter_map(|(idx, e)| {
                if !matches!(e, KageEntry::Stroke(_)) {
                    return None;
                }
                let m = cache.entry_mask(idx)?;
                let mut overlap_px = 0usize;
                let mut total_px = 0usize;
                let mut outside_px = 0usize;
                for i in 0..(64 * 64) {
                    if m[i] >= 0.4 {
                        total_px += 1;
                        if !t_bin_64[i] {
                            outside_px += 1;
                        }
                        if eb_mask[i] {
                            overlap_px += 1;
                        }
                    }
                }
                if overlap_px < 3 {
                    return None;
                }
                let out_ratio = outside_px as f32 / total_px.max(1) as f32;
                Some((idx, overlap_px, out_ratio))
            })
            .collect();
        culprits.sort_by(|a, b| {
            b.1.cmp(&a.1)
                .then_with(|| b.2.partial_cmp(&a.2).unwrap_or(std::cmp::Ordering::Equal))
        });

        let mut changed = false;
        for &(idx, _ov, out_ratio) in &culprits {
            if out_ratio < 0.30 {
                continue;
            }
            let without = cache.composite_with_candidate(idx, &empty_mask);
            let e_without = fast_energy_64(target64, &without);
            let (miss_w, extra_w) = mask_blob_stats_64(&t_bin_64, &without);
            if e_without + 1e-4 < cur_energy
                || (extra_w + 3 <= cur_extra
                    && miss_w <= cur_miss.max(16) + 2
                    && e_without <= cur_energy + 0.006)
            {
                glyph.entries.remove(idx);
                cache = StrokeRasterCache::build(&glyph, store, params, 64);
                comp = cache.composite();
                cur_energy = fast_energy_64(target64, &comp);
                (cur_miss, cur_extra) = mask_blob_stats_64(&t_bin_64, &comp);
                changed = true;
                break;
            }
        }

        if !changed && glyph.entries.len() > 2 {
            let pair_cands: Vec<usize> = culprits
                .iter()
                .filter(|&&(_, _, out_ratio)| out_ratio >= 0.45)
                .take(4)
                .map(|&(idx, _, _)| idx)
                .collect();
            'pair_search: for a in 0..pair_cands.len() {
                for b in (a + 1)..pair_cands.len() {
                    let c0 = pair_cands[a];
                    let c1 = pair_cands[b];
                    let mut without_pair = vec![0.0f32; 64 * 64];
                    for i in 0..glyph.entries.len() {
                        if i == c0 || i == c1 {
                            continue;
                        }
                        if let Some(m) = cache.entry_mask(i) {
                            for (dst, &src) in without_pair.iter_mut().zip(m.iter()) {
                                if src > *dst {
                                    *dst = src;
                                }
                            }
                        }
                    }
                    let e_without = fast_energy_64(target64, &without_pair);
                    let (miss_w, extra_w) = mask_blob_stats_64(&t_bin_64, &without_pair);
                    if extra_w + 4 <= cur_extra
                        && miss_w <= cur_miss.max(16) + 2
                        && e_without <= cur_energy + 0.008
                    {
                        let hi = c0.max(c1);
                        let lo = c0.min(c1);
                        glyph.entries.remove(hi);
                        glyph.entries.remove(lo);
                        cache = StrokeRasterCache::build(&glyph, store, params, 64);
                        comp = cache.composite();
                        cur_energy = fast_energy_64(target64, &comp);
                        (cur_miss, cur_extra) = mask_blob_stats_64(&t_bin_64, &comp);
                        changed = true;
                        break 'pair_search;
                    }
                }
            }
        }

        if !changed {
            break;
        }
    }

    // Pass 2: Symmetric blob-targeted culprit trim/extend, shift, control-point pull, narrow toggle, ornament slimming & component adjust
    for _pass in 0..3 {
        let low_quality = initial_rep.iou < 0.78 || initial_rep.local_worst_tile_err > 0.42;
        let need_extra_hint = initial_rep.max_extra_blob > 22 && cur_extra > 12;
        let need_miss_hint = initial_rep.max_missing_blob > 18 && cur_miss > 12;
        if !needs_repair
            || (cur_extra <= 18
                && cur_miss <= 18
                && !need_extra_hint
                && !need_miss_hint
                && !low_quality)
        {
            break;
        }
        let extra_64 = extra_mask_64(&t_bin_64, &comp);
        let (eb_area, eb_mask) = largest_blob_mask_64(&extra_64);
        let miss_64 = missing_mask_64(&t_bin_64, &comp);
        let (mb_area, mb_mask) = largest_blob_mask_64(&miss_64);
        let active_extra = (cur_extra > 18 && eb_area > 18)
            || (initial_rep.max_extra_blob > 22 && cur_extra > 12 && eb_area > 12);
        let active_miss = (cur_miss > 18 && mb_area > 18)
            || (initial_rep.max_missing_blob > 18 && cur_miss > 12 && mb_area > 12);
        if !active_extra && !active_miss && !low_quality {
            break;
        }
        let mb_dilated = if active_miss || low_quality {
            dilate_mask_64(&mb_mask, 4)
        } else {
            vec![false; 64 * 64]
        };
        let mut culprits: Vec<(usize, usize)> = glyph
            .entries
            .iter()
            .enumerate()
            .filter_map(|(idx, _)| {
                let m = cache.entry_mask(idx)?;
                let mut score = 0usize;
                for i in 0..(64 * 64) {
                    if m[i] >= 0.4 {
                        if active_extra && eb_mask[i] {
                            score += 2;
                        }
                        if (active_miss || low_quality) && mb_dilated[i] {
                            score += 2;
                        }
                        if low_quality && extra_64[i] {
                            score += 1;
                        }
                    }
                }
                (score >= 4).then_some((idx, score))
            })
            .collect();
        culprits.sort_by_key(|a| std::cmp::Reverse(a.1));
        culprits.truncate(10);

        let mut improved_in_pass = false;
        for (idx, _) in culprits {
            if cur_extra <= 18 && cur_miss <= 18 && !low_quality {
                break;
            }
            match glyph.entries[idx].clone() {
                KageEntry::Stroke(s) => {
                    let n_pts = s.points.len();
                    if n_pts >= 2 {
                        for p_idx in [0usize, n_pts - 1] {
                            let adj_idx = if p_idx == 0 { 1 } else { n_pts - 2 };
                            let ep = match &glyph.entries[idx] {
                                KageEntry::Stroke(cs) => cs.points[p_idx],
                                _ => break,
                            };
                            let adj = match &glyph.entries[idx] {
                                KageEntry::Stroke(cs) => cs.points[adj_idx],
                                _ => break,
                            };
                            let seg_len = ep.dist(adj);
                            if seg_len <= 10.0 {
                                continue;
                            }
                            let ux = (adj.x - ep.x) / seg_len;
                            let uy = (adj.y - ep.y) / seg_len;
                            if active_extra
                                && (is_near_extra_64(&extra_64, ep.x, ep.y)
                                    || is_near_extra_64(&eb_mask, ep.x, ep.y))
                            {
                                for &retract in &[3.0f32, 6.0, 10.0, 14.0] {
                                    if retract > seg_len - 6.0 {
                                        continue;
                                    }
                                    let mut cand_entry = glyph.entries[idx].clone();
                                    if let KageEntry::Stroke(cs) = &mut cand_entry {
                                        cs.points[p_idx].x = (ep.x + ux * retract).clamp(4.0, 196.0);
                                        cs.points[p_idx].y = (ep.y + uy * retract).clamp(4.0, 196.0);
                                    }
                                    if try_blob_entry_update(
                                        idx,
                                        cand_entry,
                                        &mut glyph,
                                        &mut cache,
                                        &t_bin_64,
                                        target64,
                                        store,
                                        &mut cur_energy,
                                        &mut cur_miss,
                                        &mut cur_extra,
                                        &mut comp,
                                    ) {
                                        improved_in_pass = true;
                                        break;
                                    }
                                }
                            }
                            if active_miss
                                && (is_near_extra_64(&miss_64, ep.x, ep.y)
                                    || is_near_extra_64(&mb_dilated, ep.x, ep.y))
                            {
                                for &ext in &[3.0f32, 6.0, 10.0] {
                                    let mut cand_entry = glyph.entries[idx].clone();
                                    if let KageEntry::Stroke(cs) = &mut cand_entry {
                                        cs.points[p_idx].x = (ep.x - ux * ext).clamp(4.0, 196.0);
                                        cs.points[p_idx].y = (ep.y - uy * ext).clamp(4.0, 196.0);
                                    }
                                    if try_blob_entry_update(
                                        idx,
                                        cand_entry,
                                        &mut glyph,
                                        &mut cache,
                                        &t_bin_64,
                                        target64,
                                        store,
                                        &mut cur_energy,
                                        &mut cur_miss,
                                        &mut cur_extra,
                                        &mut comp,
                                    ) {
                                        improved_in_pass = true;
                                        break;
                                    }
                                }
                            }
                        }

                        // Whole-stroke translation in KAGE space
                        for (dx, dy) in [
                            (-1.5f32, 0.0f32),
                            (1.5, 0.0),
                            (0.0, -1.5),
                            (0.0, 1.5),
                            (-3.0, 0.0),
                            (3.0, 0.0),
                            (0.0, -3.0),
                            (0.0, 3.0),
                            (-5.0, 0.0),
                            (5.0, 0.0),
                            (0.0, -5.0),
                            (0.0, 5.0),
                            (-8.0, 0.0),
                            (8.0, 0.0),
                            (0.0, -8.0),
                            (0.0, 8.0),
                        ] {
                            let mut cand_entry = glyph.entries[idx].clone();
                            if let KageEntry::Stroke(cs) = &mut cand_entry {
                                for p in &mut cs.points {
                                    p.x = (p.x + dx).clamp(4.0, 196.0);
                                    p.y = (p.y + dy).clamp(4.0, 196.0);
                                }
                            }
                            if try_blob_entry_update(
                                idx,
                                cand_entry,
                                &mut glyph,
                                &mut cache,
                                &t_bin_64,
                                target64,
                                store,
                                &mut cur_energy,
                                &mut cur_miss,
                                &mut cur_extra,
                                &mut comp,
                            ) {
                                improved_in_pass = true;
                            }
                        }

                        // Interior control-point nudge
                        for p_idx in 1..n_pts.saturating_sub(1) {
                            for axis in 0..2 {
                                for &delta in &[-4.0f32, 4.0, -8.0, 8.0] {
                                    let mut cand_entry = glyph.entries[idx].clone();
                                    if let KageEntry::Stroke(cs) = &mut cand_entry {
                                        if axis == 0 {
                                            cs.points[p_idx].x =
                                                (cs.points[p_idx].x + delta).clamp(4.0, 196.0);
                                        } else {
                                            cs.points[p_idx].y =
                                                (cs.points[p_idx].y + delta).clamp(4.0, 196.0);
                                        }
                                    }
                                    if try_blob_entry_update(
                                        idx,
                                        cand_entry,
                                        &mut glyph,
                                        &mut cache,
                                        &t_bin_64,
                                        target64,
                                        store,
                                        &mut cur_energy,
                                        &mut cur_miss,
                                        &mut cur_extra,
                                        &mut comp,
                                    ) {
                                        improved_in_pass = true;
                                    }
                                }
                            }
                        }
                    }

                    // Narrow toggle (slim on extra blob, un-slim on missing blob)
                    let toggle_narrow = if let KageEntry::Stroke(cs_now) = &glyph.entries[idx] {
                        (active_extra && cur_extra > 20 && !cs_now.narrow)
                            || (active_miss && cs_now.narrow)
                    } else {
                        false
                    };
                    if toggle_narrow {
                        let mut cand_entry = glyph.entries[idx].clone();
                        if let KageEntry::Stroke(cs) = &mut cand_entry {
                            cs.narrow = !cs.narrow;
                        }
                        if try_blob_entry_update(
                            idx,
                            cand_entry,
                            &mut glyph,
                            &mut cache,
                            &t_bin_64,
                            target64,
                            store,
                            &mut cur_energy,
                            &mut cur_miss,
                            &mut cur_extra,
                            &mut comp,
                        ) {
                            improved_in_pass = true;
                        }
                    }

                    // Blob-aware ornament slimming + Bend -> Curve flattening
                    let slim_pairs = [
                        (7u32, 7u32),
                        (7, 8),
                        (2, 2),
                        (2, 7),
                        (32, 7),
                        (0, 2),
                        (0, 7),
                    ];
                    for &(h, t) in &slim_pairs {
                        let mut cand_entry = glyph.entries[idx].clone();
                        if let KageEntry::Stroke(cs) = &mut cand_entry {
                            if cs.head == h && cs.tail == t {
                                continue;
                            }
                            cs.head = h;
                            cs.tail = t;
                        }
                        if try_blob_entry_update(
                            idx,
                            cand_entry,
                            &mut glyph,
                            &mut cache,
                            &t_bin_64,
                            target64,
                            store,
                            &mut cur_energy,
                            &mut cur_miss,
                            &mut cur_extra,
                            &mut comp,
                        ) {
                            improved_in_pass = true;
                        }
                    }
                    if let KageEntry::Stroke(cs_now) = &glyph.entries[idx]
                        && cs_now.kind == StrokeKind::Bend
                        && cs_now.points.len() == 3
                    {
                        let (cur_h, cur_t) = (cs_now.head, cs_now.tail);
                        for &(h, t) in &[(cur_h, cur_t), (2, 7), (7, 7), (7, 8)] {
                            let mut cand_entry = glyph.entries[idx].clone();
                            if let KageEntry::Stroke(cs) = &mut cand_entry {
                                cs.kind = StrokeKind::Curve;
                                cs.head = h;
                                cs.tail = t;
                            }
                            if try_blob_entry_update(
                                idx,
                                cand_entry,
                                &mut glyph,
                                &mut cache,
                                &t_bin_64,
                                target64,
                                store,
                                &mut cur_energy,
                                &mut cur_miss,
                                &mut cur_extra,
                                &mut comp,
                            ) {
                                improved_in_pass = true;
                                break;
                            }
                        }
                    }
                }
                KageEntry::Component(_) => {
                    // Whole-box translations preserve internal proportions
                    for &(dx, dy) in &[
                        (-6.0f32, 0.0f32),
                        (6.0, 0.0),
                        (0.0, -6.0),
                        (0.0, 6.0),
                        (-3.0, 0.0),
                        (3.0, 0.0),
                        (0.0, -3.0),
                        (0.0, 3.0),
                        (-1.5, 0.0),
                        (1.5, 0.0),
                        (0.0, -1.5),
                        (0.0, 1.5),
                    ] {
                        let mut cand_entry = glyph.entries[idx].clone();
                        if let KageEntry::Component(c) = &mut cand_entry {
                            let nx1 = (c.x1 + dx).clamp(-20.0, 220.0);
                            let nx2 = (c.x2 + dx).clamp(-20.0, 220.0);
                            let ny1 = (c.y1 + dy).clamp(-20.0, 220.0);
                            let ny2 = (c.y2 + dy).clamp(-20.0, 220.0);
                            if nx2 < nx1 + 12.0 || ny2 < ny1 + 12.0 {
                                continue;
                            }
                            c.x1 = nx1;
                            c.x2 = nx2;
                            c.y1 = ny1;
                            c.y2 = ny2;
                        }
                        if try_blob_entry_update(
                            idx,
                            cand_entry,
                            &mut glyph,
                            &mut cache,
                            &t_bin_64,
                            target64,
                            store,
                            &mut cur_energy,
                            &mut cur_miss,
                            &mut cur_extra,
                            &mut comp,
                        ) {
                            improved_in_pass = true;
                        }
                    }
                    // Individual box edges
                    for field in 0..4 {
                        for &delta in &[-1.5f32, 1.5, -3.0, 3.0, -6.0, 6.0] {
                            let mut cand_entry = glyph.entries[idx].clone();
                            if let KageEntry::Component(c) = &mut cand_entry {
                                match field {
                                    0 => {
                                        let hi = c.x2 - 12.0;
                                        let lo = (-20.0f32).min(hi);
                                        c.x1 = (c.x1 + delta).clamp(lo, hi);
                                    }
                                    1 => {
                                        let hi = c.y2 - 12.0;
                                        let lo = (-20.0f32).min(hi);
                                        c.y1 = (c.y1 + delta).clamp(lo, hi);
                                    }
                                    2 => {
                                        let lo = c.x1 + 12.0;
                                        let hi = 220.0f32.max(lo);
                                        c.x2 = (c.x2 + delta).clamp(lo, hi);
                                    }
                                    _ => {
                                        let lo = c.y1 + 12.0;
                                        let hi = 220.0f32.max(lo);
                                        c.y2 = (c.y2 + delta).clamp(lo, hi);
                                    }
                                }
                            }
                            if try_blob_entry_update(
                                idx,
                                cand_entry,
                                &mut glyph,
                                &mut cache,
                                &t_bin_64,
                                target64,
                                store,
                                &mut cur_energy,
                                &mut cur_miss,
                                &mut cur_extra,
                                &mut comp,
                            ) {
                                improved_in_pass = true;
                            }
                        }
                    }
                }
                KageEntry::Transform(_) => {}
            }
        }
        if !improved_in_pass {
            break;
        }
    }

    // Pass 3: Targeted single-missing-blob PCA stroke patching
    if needs_repair {
        for _patch_iter in 0..2 {
            if cur_miss <= 18 || glyph.entries.len() >= 43 {
                break;
            }
            let miss_64 = missing_mask_64(&t_bin_64, &comp);
            let (mb_area, mb_mask) = largest_blob_mask_64(&miss_64);
            if mb_area <= 18 {
                break;
            }
            let mut pts_kage = Vec::with_capacity(mb_area);
            for y in 0..64usize {
                for x in 0..64usize {
                    if mb_mask[y * 64 + x] {
                        pts_kage.push((
                            (x as f32 + 0.5) * 200.0 / 64.0,
                            (y as f32 + 0.5) * 200.0 / 64.0,
                        ));
                    }
                }
            }
            if pts_kage.is_empty() {
                break;
            }
            let (mut p0, mut p1) = principal_axis(&pts_kage);
            let pdx = p1.x - p0.x;
            let pdy = p1.y - p0.y;
            if (pdx < -8.0 && pdy.abs() < pdx.abs() * 0.7) || (pdx.abs() <= 6.0 && pdy < -8.0) {
                std::mem::swap(&mut p0, &mut p1);
            }
            if p0.dist(p1) < 14.0 {
                break;
            }
            let patch_is_horiz = (p1.y - p0.y).abs() <= 6.0;
            let cur_p0 = moji_kage_format::analyze_kage_doc(&glyph, store)
                .summary
                .p0_count;
            let mid = p0.lerp(p1, 0.5);

            let patch_cands: Vec<KageStroke> = if patch_is_horiz {
                vec![
                    KageStroke::new(StrokeKind::Straight, 0, 0, vec![p0, p1]),
                    KageStroke::new(StrokeKind::Straight, 0, 2, vec![p0, p1]),
                    KageStroke::new(StrokeKind::Straight, 2, 0, vec![p0, p1]),
                    KageStroke::new(StrokeKind::Straight, 2, 2, vec![p0, p1]),
                ]
            } else {
                vec![
                    KageStroke::new(StrokeKind::Straight, 0, 0, vec![p0, p1]),
                    KageStroke::new(StrokeKind::Straight, 2, 2, vec![p0, p1]),
                    KageStroke::new(StrokeKind::Curve, 7, 8, vec![p0, mid, p1]),
                    KageStroke::new(StrokeKind::Curve, 7, 7, vec![p0, mid, p1]),
                ]
            };
            let mut best_patch: Option<(f32, KageStroke)> = None;
            for cand_s in patch_cands {
                let cand_entry = KageEntry::Stroke(cand_s.clone());
                let single_mask = cache.rasterize_single_entry(&cand_entry, store);
                let mut cand_comp = comp.clone();
                for (dst, &src) in cand_comp.iter_mut().zip(single_mask.iter()) {
                    if src > *dst {
                        *dst = src;
                    }
                }
                let e = fast_energy_64(target64, &cand_comp);
                let (miss_w, extra_w) = mask_blob_stats_64(&t_bin_64, &cand_comp);
                let score = e
                    + 0.004 * miss_w.saturating_sub(18) as f32
                    + 0.005 * extra_w.saturating_sub(22) as f32;
                if best_patch.as_ref().is_none_or(|b| score < b.0) {
                    best_patch = Some((score, cand_s));
                }
            }
            let Some((_, chosen_patch)) = best_patch else {
                break;
            };

            let mut trial_glyph = glyph.clone();
            trial_glyph.entries.push(KageEntry::Stroke(chosen_patch));
            let mut trial_cache = StrokeRasterCache::build(&trial_glyph, store, params, 64);
            let last_idx = trial_glyph.entries.len() - 1;
            let mut trial_energy = fast_energy_64(target64, &trial_cache.composite());
            let n_patch_pts = match &trial_glyph.entries[last_idx] {
                KageEntry::Stroke(s) => s.points.len(),
                _ => 0,
            };
            for &step in &[3.0f32, 1.5] {
                for p_idx in 0..n_patch_pts {
                    for axis in 0..2 {
                        for &dir in &[-1.0f32, 1.0] {
                            let mut cand_entry = trial_glyph.entries[last_idx].clone();
                            if let KageEntry::Stroke(cs) = &mut cand_entry {
                                if axis == 0 {
                                    cs.points[p_idx].x =
                                        (cs.points[p_idx].x + dir * step).clamp(4.0, 196.0);
                                } else {
                                    cs.points[p_idx].y =
                                        (cs.points[p_idx].y + dir * step).clamp(4.0, 196.0);
                                }
                            }
                            let mask =
                                trial_cache.rasterize_candidate_entry(last_idx, &cand_entry, store);
                            let ccomp = trial_cache.composite_with_candidate(last_idx, &mask);
                            let e = fast_energy_64(target64, &ccomp);
                            if e + 1e-4 < trial_energy {
                                let _ = accept_density_verified_entry(
                                    last_idx,
                                    cand_entry,
                                    &mut trial_glyph,
                                    &mut trial_cache,
                                    target64,
                                    store,
                                    &mut trial_energy,
                                );
                            }
                        }
                    }
                }
            }
            let orn_choices: &[(u32, u32)] = if patch_is_horiz {
                &[(0, 0), (0, 2), (2, 0), (2, 2)]
            } else {
                &[
                    (0, 0),
                    (2, 2),
                    (0, 2),
                    (2, 0),
                    (7, 7),
                    (7, 8),
                    (32, 7),
                ]
            };
            for &(h, t) in orn_choices {
                let mut cand_entry = trial_glyph.entries[last_idx].clone();
                if let KageEntry::Stroke(cs) = &mut cand_entry {
                    if cs.head == h && cs.tail == t {
                        continue;
                    }
                    cs.head = h;
                    cs.tail = t;
                }
                let mask = trial_cache.rasterize_candidate_entry(last_idx, &cand_entry, store);
                let ccomp = trial_cache.composite_with_candidate(last_idx, &mask);
                let e = fast_energy_64(target64, &ccomp);
                if e + 1e-4 < trial_energy {
                    let _ = accept_density_verified_entry(
                        last_idx,
                        cand_entry,
                        &mut trial_glyph,
                        &mut trial_cache,
                        target64,
                        store,
                        &mut trial_energy,
                    );
                }
            }

            let trial_p0 = moji_kage_format::analyze_kage_doc(&trial_glyph, store)
                .summary
                .p0_count;
            let actual_comp = trial_cache.composite();
            let actual_e = fast_energy_64(target64, &actual_comp);
            let (actual_miss, actual_extra) = mask_blob_stats_64(&t_bin_64, &actual_comp);
            if trial_p0 <= cur_p0
                && (actual_miss <= 18 || actual_miss + 3 <= cur_miss)
                && actual_extra <= cur_extra.max(20) + 2
                && actual_e <= cur_energy + 0.004
            {
                glyph = trial_glyph;
                cache = trial_cache;
                comp = actual_comp;
                cur_energy = actual_e;
                cur_miss = actual_miss;
                cur_extra = actual_extra;
            } else {
                break;
            }
        }
    }

    // Pass 4: 1-round fine mincho-v2 coordinate + paired-ornament polish
    let has_comp = glyph
        .entries
        .iter()
        .any(|e| matches!(e, KageEntry::Component(_)));
    let fine_cfg = OptimizeConfig {
        style,
        max_rounds: 1,
        global_align: false,
        optimize_components: needs_repair || glyph.entries.len() <= 24,
        optimize_strokes: true,
        optimize_ornaments: true,
        prune_redundant_strokes: false,
    };
    let fine_steps: &[f32] = if needs_repair && (initial_rep.iou < 0.80 || has_comp) {
        &[3.0f32, 1.5, 0.75]
    } else {
        &[1.5f32, 0.75]
    };
    let _ = polish_entries_round(
        &mut glyph,
        &mut cache,
        target64,
        store,
        &fine_cfg,
        fine_steps,
        &mut cur_energy,
    );
    polish_ornaments_pass(&mut glyph, &mut cache, target64, store, &mut cur_energy);
    comp = cache.composite();
    (cur_miss, cur_extra) = mask_blob_stats_64(&t_bin_64, &comp);

    let (mut best_glyph, mut best_rep) = (initial.clone(), initial_rep.clone());
    let rep_after_p4 = evaluate_kage(target, &glyph, store, style);
    if is_better_polish_result(&best_rep, &rep_after_p4) {
        best_glyph = glyph.clone();
        best_rep = rep_after_p4;
    }

    // Pass 5: Selective standard KAGE `narrow` (101..107) optical slimming for over-thick glyphs
    let mut t_px = 0usize;
    let mut c_px = 0usize;
    let mut inter_px = 0usize;
    let mut union_px = 0usize;
    for i in 0..(64 * 64) {
        let tb = t_bin_64[i];
        let cb = comp[i] >= 0.4;
        if tb {
            t_px += 1;
        }
        if cb {
            c_px += 1;
        }
        if tb && cb {
            inter_px += 1;
        }
        if tb || cb {
            union_px += 1;
        }
    }
    let mass_ratio = c_px as f32 / t_px.max(1) as f32;
    let iou_64 = if union_px == 0 {
        1.0
    } else {
        inter_px as f32 / union_px as f32
    };
    let broad_narrow = mass_ratio >= 1.09 && (iou_64 < 0.81 || (needs_repair && cur_extra > 20));
    let targeted_narrow = needs_repair && cur_extra > 22;
    if broad_narrow || targeted_narrow {
        let extra_64_p5 = extra_mask_64(&t_bin_64, &comp);
        let (_, eb_mask_p5) = largest_blob_mask_64(&extra_64_p5);
        let mut narrow_cands: Vec<(usize, usize)> = glyph
            .entries
            .iter()
            .enumerate()
            .filter_map(|(idx, e)| {
                let KageEntry::Stroke(s) = e else {
                    return None;
                };
                if s.narrow {
                    return None;
                }
                let m = cache.entry_mask(idx)?;
                if !broad_narrow {
                    let ov_blob = (0..(64 * 64)).any(|i| m[i] >= 0.4 && eb_mask_p5[i]);
                    if !ov_blob {
                        return None;
                    }
                }
                let outside_px = (0..(64 * 64))
                    .filter(|&i| m[i] >= 0.4 && !t_bin_64[i])
                    .count();
                Some((idx, outside_px))
            })
            .collect();
        narrow_cands.sort_by_key(|a| std::cmp::Reverse(a.1));

        let mut flipped_any = false;
        for (idx, _) in &narrow_cands {
            let idx = *idx;
            let mut cand_entry = glyph.entries[idx].clone();
            if let KageEntry::Stroke(cs) = &mut cand_entry {
                cs.narrow = true;
            }
            let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
            let cand_comp = cache.composite_with_candidate(idx, &mask);
            let e = fast_energy_64(target64, &cand_comp);
            let (cand_miss, cand_extra) = mask_blob_stats_64(&t_bin_64, &cand_comp);
            let pred_ok = e + 0.0010 < cur_energy
                || (cur_extra > 20
                    && ((cand_extra + 2 <= cur_extra && e <= cur_energy + 0.0035)
                        || (cur_extra > 22 && cand_extra < cur_extra && e <= cur_energy + 0.0020))
                    && cand_miss <= cur_miss.max(17) + 1);
            if !pred_ok {
                continue;
            }
            let prev_entry = glyph.entries[idx].clone();
            glyph.entries[idx] = cand_entry;
            let trial = cache.updated(&glyph, store);
            let actual_comp = trial.composite();
            let actual_e = fast_energy_64(target64, &actual_comp);
            let (actual_miss, actual_extra) = mask_blob_stats_64(&t_bin_64, &actual_comp);
            let actual_ok = actual_e + 0.0010 < cur_energy
                || (cur_extra > 20
                    && ((actual_extra + 2 <= cur_extra && actual_e <= cur_energy + 0.0035)
                        || (cur_extra > 22
                            && actual_extra < cur_extra
                            && actual_e <= cur_energy + 0.0020))
                    && actual_miss <= cur_miss.max(17) + 1);
            if actual_ok {
                cache = trial;
                cur_energy = actual_e;
                cur_miss = actual_miss;
                cur_extra = actual_extra;
                flipped_any = true;
            } else {
                glyph.entries[idx] = prev_entry;
            }
        }
        // Pairwise narrow=true trial on top 5 remaining non-narrow culprits overlapping eb_mask_p5.
        if cur_extra > 22 {
            let cur_p0_p5 = moji_kage_format::analyze_kage_doc(&glyph, store)
                .summary
                .p0_count;
            let rem_extra = extra_mask_64(&t_bin_64, &cache.composite());
            let (_, rem_eb) = largest_blob_mask_64(&rem_extra);
            let mut pair_cands: Vec<(usize, usize)> = glyph
                .entries
                .iter()
                .enumerate()
                .filter_map(|(idx, e)| {
                    let KageEntry::Stroke(s) = e else {
                        return None;
                    };
                    if s.narrow {
                        return None;
                    }
                    let m = cache.entry_mask(idx)?;
                    let ov = (0..(64 * 64)).any(|i| m[i] >= 0.4 && rem_eb[i]);
                    if !ov {
                        return None;
                    }
                    let outside_px = (0..(64 * 64))
                        .filter(|&i| m[i] >= 0.4 && !t_bin_64[i])
                        .count();
                    Some((idx, outside_px))
                })
                .collect();
            pair_cands.sort_by_key(|a| std::cmp::Reverse(a.1));
            pair_cands.truncate(5);

            struct PairNarrowBest {
                glyph: KageGlyph,
                cache: StrokeRasterCache,
                energy: f32,
                miss: usize,
                extra: usize,
            }
            let mut best_pair: Option<PairNarrowBest> = None;
            for a in 0..pair_cands.len() {
                for b in (a + 1)..pair_cands.len() {
                    let (ia, ib) = (pair_cands[a].0, pair_cands[b].0);
                    let mut tg = glyph.clone();
                    if let KageEntry::Stroke(sa) = &mut tg.entries[ia] {
                        sa.narrow = true;
                    }
                    if let KageEntry::Stroke(sb) = &mut tg.entries[ib] {
                        sb.narrow = true;
                    }
                    let tcache = cache.updated(&tg, store);
                    let tcomp = tcache.composite();
                    let te = fast_energy_64(target64, &tcomp);
                    let (tm, tx) = mask_blob_stats_64(&t_bin_64, &tcomp);
                    if tx + 2 <= cur_extra
                        && tm <= cur_miss.max(17) + 1
                        && te <= cur_energy + 0.0045
                    {
                        let better = best_pair
                            .as_ref()
                            .is_none_or(|bp| tx < bp.extra || (tx == bp.extra && te < bp.energy));
                        if better
                            && moji_kage_format::analyze_kage_doc(&tg, store)
                                .summary
                                .p0_count
                                <= cur_p0_p5
                        {
                            best_pair = Some(PairNarrowBest {
                                glyph: tg,
                                cache: tcache,
                                energy: te,
                                miss: tm,
                                extra: tx,
                            });
                        }
                    }
                }
            }
            if let Some(bp) = best_pair {
                glyph = bp.glyph;
                cache = bp.cache;
                cur_energy = bp.energy;
                let _ = (bp.miss, bp.extra);
                flipped_any = true;
            }
        }
        if flipped_any {
            let _ = polish_entries_round(
                &mut glyph,
                &mut cache,
                target64,
                store,
                &fine_cfg,
                &[1.0f32],
                &mut cur_energy,
            );
            let rep_after_p5 = evaluate_kage(target, &glyph, store, style);
            if is_better_polish_result(&best_rep, &rep_after_p5) {
                best_glyph = glyph;
                best_rep = rep_after_p5;
            }
        }
    }

    let (canon_glyph, canon_rep) = if best_rep.naturalness.p0_count > 0
        || best_rep.naturalness.p1_count > 0
        || crate::canonicalize::count_kage_pathologies(&best_glyph).total() > 0
    {
        crate::canonicalize::canonicalize_if_acceptable(target, &best_glyph, store, style)
    } else {
        (best_glyph, best_rep)
    };
    let (mut fixed, mut report) =
        crate::repair::repair_topology(target, canon_glyph, canon_rep, store, style);
    if report.topology.errors() == 0 && report.status != TriageStatus::HighConfidence {
        (fixed, report) = crate::repair::repair_blobs_128(target, fixed, report, store, style);
    }
    if report.topology.errors() > 0 && initial_rep.topology.errors() > 0 {
        let (mut direct, mut direct_report) =
            crate::repair::repair_topology(target, initial.clone(), initial_rep, store, style);
        if direct_report.topology.errors() == 0
            && direct_report.status != TriageStatus::HighConfidence
        {
            (direct, direct_report) =
                crate::repair::repair_blobs_128(target, direct, direct_report, store, style);
        }
        if (direct_report.topology.errors() < report.topology.errors()
            && direct_report.composite_score > report.composite_score)
            || is_better_polish_result(&report, &direct_report)
        {
            return (direct, direct_report);
        }
    } else if report.status != TriageStatus::HighConfidence
        && initial_rep.topology.errors() == 0
        && initial_rep.status != TriageStatus::HighConfidence
    {
        let (direct, direct_report) =
            crate::repair::repair_blobs_128(target, initial.clone(), initial_rep, store, style);
        if is_better_polish_result(&report, &direct_report) {
            return (direct, direct_report);
        }
    }
    (fixed, report)
}

#[inline]
fn blob_objective_64(energy: f32, miss: usize, extra: usize) -> f32 {
    energy + 0.0035 * miss.saturating_sub(18) as f32 + 0.0035 * extra.saturating_sub(22) as f32
}

#[inline]
fn blob_excess(r: &QualityReport) -> usize {
    r.max_extra_blob.saturating_sub(22) + r.max_missing_blob.saturating_sub(18)
}

fn is_better_polish_result(base: &QualityReport, cand: &QualityReport) -> bool {
    if cand.topology.errors() > base.topology.errors()
        || cand.naturalness.p0_count > base.naturalness.p0_count
    {
        return false;
    }
    if cand.naturalness.p0_count < base.naturalness.p0_count && cand.iou + 0.015 >= base.iou {
        return true;
    }
    let base_rank = triage_rank(base.status);
    let cand_rank = triage_rank(cand.status);
    let promoted = cand_rank > base_rank && cand.iou + 0.015 >= base.iou;
    let blob_reduced = cand_rank >= base_rank
        && blob_excess(cand) < blob_excess(base)
        && cand.iou + 0.006 >= base.iou;
    let tile_reduced = cand_rank >= base_rank
        && base.local_worst_tile_err > 0.42
        && cand.local_worst_tile_err + 0.025 < base.local_worst_tile_err
        && blob_excess(cand) <= blob_excess(base)
        && cand.iou + 0.006 >= base.iou;
    let improved_score = cand_rank >= base_rank
        && cand.iou + 0.005 >= base.iou
        && (cand.composite_score > base.composite_score + 1e-5
            || (cand.composite_score >= base.composite_score
                && cand.max_extra_blob + cand.max_missing_blob
                    < base.max_extra_blob + base.max_missing_blob));
    promoted || blob_reduced || tile_reduced || improved_score
}

#[allow(clippy::too_many_arguments)]
fn try_blob_entry_update(
    idx: usize,
    cand_entry: KageEntry,
    glyph: &mut KageGlyph,
    cache: &mut StrokeRasterCache,
    t_bin_64: &[bool],
    target64: &GlyphFeatures,
    store: &dyn ComponentStore,
    cur_energy: &mut f32,
    cur_miss: &mut usize,
    cur_extra: &mut usize,
    comp: &mut Vec<f32>,
) -> bool {
    let cur_obj = blob_objective_64(*cur_energy, *cur_miss, *cur_extra);
    let cur_ex = (*cur_extra).saturating_sub(22) + (*cur_miss).saturating_sub(18);
    let ok_metrics = |e: f32, m: usize, x: usize| -> bool {
        if e + 1e-4 < *cur_energy && x <= (*cur_extra).max(22) && m <= (*cur_miss).max(18) {
            return true;
        }
        let next_obj = blob_objective_64(e, m, x);
        if next_obj + 5e-4 < cur_obj && e <= *cur_energy + 0.006 {
            let next_ex = x.saturating_sub(22) + m.saturating_sub(18);
            if next_ex < cur_ex {
                return true;
            }
            if m + x + 2 <= *cur_miss + *cur_extra
                && (x <= 22 || *cur_extra > 22)
                && (m <= 18 || *cur_miss > 18)
            {
                return true;
            }
        }
        false
    };
    let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
    let cand_comp = cache.composite_with_candidate(idx, &mask);
    let e = fast_energy_64(target64, &cand_comp);
    let (cand_miss, cand_extra) = mask_blob_stats_64(t_bin_64, &cand_comp);
    if !ok_metrics(e, cand_miss, cand_extra) {
        return false;
    }
    let prev_entry = glyph.entries[idx].clone();
    glyph.entries[idx] = cand_entry;
    let trial = cache.updated(glyph, store);
    let actual_comp = trial.composite();
    let actual_e = fast_energy_64(target64, &actual_comp);
    let (actual_miss, actual_extra) = mask_blob_stats_64(t_bin_64, &actual_comp);
    if ok_metrics(actual_e, actual_miss, actual_extra) {
        *cache = trial;
        *cur_energy = actual_e;
        *cur_miss = actual_miss;
        *cur_extra = actual_extra;
        *comp = actual_comp;
        true
    } else {
        glyph.entries[idx] = prev_entry;
        false
    }
}

fn dilate_mask_64(mask: &[bool], radius: isize) -> Vec<bool> {
    let mut out = vec![false; 64 * 64];
    for y in 0..64isize {
        for x in 0..64isize {
            if !mask[(y * 64 + x) as usize] {
                continue;
            }
            let y0 = (y - radius).max(0);
            let y1 = (y + radius).min(63);
            let x0 = (x - radius).max(0);
            let x1 = (x + radius).min(63);
            for yy in y0..=y1 {
                let row = (yy * 64) as usize;
                for xx in x0..=x1 {
                    out[row + xx as usize] = true;
                }
            }
        }
    }
    out
}

fn triage_rank(s: TriageStatus) -> u8 {
    match s {
        TriageStatus::HighConfidence => 2,
        TriageStatus::NeedsReview => 1,
        TriageStatus::Abstain => 0,
    }
}

fn largest_blob_mask_64(bin: &[bool]) -> (usize, Vec<bool>) {
    let (labels, cc) = connected_components(bin, 64, 64);
    if cc == 0 {
        return (0, vec![false; 64 * 64]);
    }
    let mut counts = vec![0usize; cc + 1];
    for &lbl in &labels {
        if lbl > 0 {
            counts[lbl as usize] += 1;
        }
    }
    let mut best_lbl = 0u32;
    let mut best_cnt = 0usize;
    for (lbl, &cnt) in counts.iter().enumerate().take(cc + 1).skip(1) {
        if cnt > best_cnt {
            best_cnt = cnt;
            best_lbl = lbl as u32;
        }
    }
    let mask = labels.into_iter().map(|l| l == best_lbl).collect();
    (best_cnt, mask)
}

fn mask_blob_stats_64(t_bin: &[bool], cand: &[f32]) -> (usize, usize) {
    let mut miss = [false; 64 * 64];
    let mut extra = [false; 64 * 64];
    for i in 0..(64 * 64) {
        let rb = cand[i] >= 0.4;
        if t_bin[i] && !rb {
            miss[i] = true;
        } else if rb && !t_bin[i] {
            extra[i] = true;
        }
    }
    (
        largest_blob_area(&miss, 64, 64),
        largest_blob_area(&extra, 64, 64),
    )
}

fn missing_mask_64(t_bin: &[bool], cand: &[f32]) -> Vec<bool> {
    let mut miss = vec![false; 64 * 64];
    for i in 0..(64 * 64) {
        miss[i] = t_bin[i] && cand[i] < 0.4;
    }
    miss
}

fn extra_mask_64(t_bin: &[bool], cand: &[f32]) -> Vec<bool> {
    let mut extra = vec![false; 64 * 64];
    for i in 0..(64 * 64) {
        extra[i] = cand[i] >= 0.4 && !t_bin[i];
    }
    extra
}

fn is_near_extra_64(extra: &[bool], px: f32, py: f32) -> bool {
    let gx = (px * 64.0 / 200.0).round() as isize;
    let gy = (py * 64.0 / 200.0).round() as isize;
    for dy in -1..=1 {
        for dx in -1..=1 {
            let x = gx + dx;
            let y = gy + dy;
            if (0..64).contains(&x) && (0..64).contains(&y) && extra[(y * 64 + x) as usize] {
                return true;
            }
        }
    }
    false
}

fn polish_ornaments_pass(
    glyph: &mut KageGlyph,
    cache: &mut StrokeRasterCache,
    target64: &GlyphFeatures,
    store: &dyn ComponentStore,
    best_energy: &mut f32,
) {
    let all_head_choices = [0u32, 2, 7, 12, 22, 32];
    let all_tail_choices = [0u32, 2, 4, 5, 7, 8, 13, 23, 32];
    let all_paired_curve_choices = [
        (7u32, 7u32),
        (7, 8),
        (32, 7),
        (32, 8),
        (2, 7),
        (7, 2),
        (2, 2),
        (0, 2),
    ];
    let right_sweep_curve_choices = [
        (7u32, 8u32),
        (0, 8),
        (2, 8),
        (32, 8),
        (7, 7),
        (32, 7),
        (2, 7),
        (7, 2),
        (2, 2),
        (0, 2),
    ];

    for idx in 0..glyph.entries.len() {
        let (kind, dx, dy, y_end) = match &glyph.entries[idx] {
            KageEntry::Stroke(s) if s.points.len() >= 2 => {
                let p0 = s.points[0];
                let p1 = s.points[s.points.len() - 1];
                (s.kind, p1.x - p0.x, p1.y - p0.y, p1.y)
            }
            KageEntry::Stroke(s) => (s.kind, 0.0, 0.0, 0.0),
            _ => continue,
        };
        let is_near_horiz = kind == StrokeKind::Straight && dy.abs() <= 6.0 && dx.abs() >= 10.0;
        let is_near_vert = kind == StrokeKind::Straight && dx.abs() <= 8.0 && dy.abs() >= 10.0;
        let head_choices: Vec<u32> = if is_near_horiz {
            vec![0, 2]
        } else if is_near_vert {
            vec![0, 2, 12, 22, 32]
        } else if kind == StrokeKind::Straight {
            vec![0, 2, 7]
        } else {
            all_head_choices.to_vec()
        };
        let tail_choices: Vec<u32> = if is_near_horiz {
            vec![0, 2]
        } else if is_near_vert {
            vec![0, 2, 4, 5, 7, 13, 23, 32]
        } else if kind == StrokeKind::Straight {
            vec![0, 2, 4, 5, 7, 8]
        } else {
            all_tail_choices.to_vec()
        };
        let paired_curve_choices: Vec<(u32, u32)> = if dx > 20.0 && dy > 20.0 && y_end >= 130.0 {
            right_sweep_curve_choices.to_vec()
        } else {
            all_paired_curve_choices.to_vec()
        };

        for &t in &tail_choices {
            let mut cand_entry = glyph.entries[idx].clone();
            if let KageEntry::Stroke(cs) = &mut cand_entry {
                if cs.tail == t {
                    continue;
                }
                cs.tail = t;
            }
            let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
            let comp = cache.composite_with_candidate(idx, &mask);
            let e = fast_energy_64(target64, &comp);
            let old_p0 = moji_kage_format::analyze_kage_doc(glyph, store)
                .summary
                .p0_count;
            let mut trial_g = glyph.clone();
            trial_g.entries[idx] = cand_entry.clone();
            let new_p0 = moji_kage_format::analyze_kage_doc(&trial_g, store)
                .summary
                .p0_count;
            let p0_clean = new_p0 < old_p0;
            if new_p0 <= old_p0 && (e + 1e-4 < *best_energy || (p0_clean && e <= *best_energy + 0.004)) {
                let tol = if p0_clean { -0.004 } else { 1e-4 };
                let _ = accept_density_verified_entry_tol(
                    idx,
                    cand_entry,
                    glyph,
                    cache,
                    target64,
                    store,
                    best_energy,
                    tol,
                );
            }
        }
        for &h in &head_choices {
            let mut cand_entry = glyph.entries[idx].clone();
            if let KageEntry::Stroke(cs) = &mut cand_entry {
                if cs.head == h {
                    continue;
                }
                cs.head = h;
            }
            let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
            let comp = cache.composite_with_candidate(idx, &mask);
            let e = fast_energy_64(target64, &comp);
            let old_p0 = moji_kage_format::analyze_kage_doc(glyph, store)
                .summary
                .p0_count;
            let mut trial_g = glyph.clone();
            trial_g.entries[idx] = cand_entry.clone();
            let new_p0 = moji_kage_format::analyze_kage_doc(&trial_g, store)
                .summary
                .p0_count;
            let p0_clean = new_p0 < old_p0;
            if new_p0 <= old_p0 && (e + 1e-4 < *best_energy || (p0_clean && e <= *best_energy + 0.004)) {
                let tol = if p0_clean { -0.004 } else { 1e-4 };
                let _ = accept_density_verified_entry_tol(
                    idx,
                    cand_entry,
                    glyph,
                    cache,
                    target64,
                    store,
                    best_energy,
                    tol,
                );
            }
        }

        if matches!(
            kind,
            StrokeKind::Curve | StrokeKind::Cubic | StrokeKind::VertCurve | StrokeKind::Otsu
        ) {
            for &(h, t) in &paired_curve_choices {
                let mut cand_entry = glyph.entries[idx].clone();
                if let KageEntry::Stroke(cs) = &mut cand_entry {
                    if cs.head == h && cs.tail == t {
                        continue;
                    }
                    cs.head = h;
                    cs.tail = t;
                }
                let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                let comp = cache.composite_with_candidate(idx, &mask);
                let e = fast_energy_64(target64, &comp);
                if e + 1e-4 < *best_energy {
                    let _ = accept_density_verified_entry(
                        idx,
                        cand_entry,
                        glyph,
                        cache,
                        target64,
                        store,
                        best_energy,
                    );
                }
            }
        }

        if kind == StrokeKind::Bend {
            let (cur_h, cur_t, n_pts) = match &glyph.entries[idx] {
                KageEntry::Stroke(s) => (s.head, s.tail, s.points.len()),
                _ => (0, 0, 0),
            };
            if n_pts == 3 {
                for &(h, t) in &[(cur_h, cur_t), (2u32, 7u32), (7u32, 7u32)] {
                    let mut cand_entry = glyph.entries[idx].clone();
                    if let KageEntry::Stroke(cs) = &mut cand_entry {
                        cs.kind = StrokeKind::Curve;
                        cs.head = h;
                        cs.tail = t;
                    }
                    let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                    let comp = cache.composite_with_candidate(idx, &mask);
                    let e = fast_energy_64(target64, &comp);
                    if e + 1e-4 < *best_energy
                        && accept_density_verified_entry(
                            idx,
                            cand_entry,
                            glyph,
                            cache,
                            target64,
                            store,
                            best_energy,
                        )
                    {
                        break;
                    }
                }
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn accept_density_verified_entry_tol(
    idx: usize,
    cand_entry: KageEntry,
    glyph: &mut KageGlyph,
    cache: &mut StrokeRasterCache,
    target64: &GlyphFeatures,
    store: &dyn ComponentStore,
    best_energy: &mut f32,
    min_gain: f32,
) -> bool {
    let old_p0 = moji_kage_format::analyze_kage_doc(glyph, store)
        .summary
        .p0_count;
    let prev_entry = glyph.entries[idx].clone();
    glyph.entries[idx] = cand_entry;
    let new_p0 = moji_kage_format::analyze_kage_doc(glyph, store)
        .summary
        .p0_count;
    if new_p0 > old_p0 {
        glyph.entries[idx] = prev_entry;
        return false;
    }
    let trial = cache.updated(glyph, store);
    let actual_e = fast_energy_64(target64, &trial.composite());
    if actual_e + min_gain < *best_energy {
        *cache = trial;
        *best_energy = actual_e;
        true
    } else {
        glyph.entries[idx] = prev_entry;
        false
    }
}

fn accept_density_verified_entry(
    idx: usize,
    cand_entry: KageEntry,
    glyph: &mut KageGlyph,
    cache: &mut StrokeRasterCache,
    target64: &GlyphFeatures,
    store: &dyn ComponentStore,
    best_energy: &mut f32,
) -> bool {
    accept_density_verified_entry_tol(
        idx,
        cand_entry,
        glyph,
        cache,
        target64,
        store,
        best_energy,
        1e-4,
    )
}

fn polish_entries_round(
    glyph: &mut KageGlyph,
    cache: &mut StrokeRasterCache,
    target64: &GlyphFeatures,
    store: &dyn ComponentStore,
    config: &OptimizeConfig,
    steps: &[f32],
    best_energy: &mut f32,
) -> bool {
    let mut improved_any = false;
    for idx in 0..glyph.entries.len() {
        match &glyph.entries[idx] {
            KageEntry::Component(_) if config.optimize_components => {
                for &step in steps {
                    for field in 0..4 {
                        for &dir in &[-1.0f32, 1.0] {
                            let mut cand_entry = glyph.entries[idx].clone();
                            if let KageEntry::Component(c) = &mut cand_entry {
                                match field {
                                    0 => {
                                        let hi = c.x2 - 12.0;
                                        let lo = (-20.0f32).min(hi);
                                        c.x1 = (c.x1 + dir * step).clamp(lo, hi);
                                    }
                                    1 => {
                                        let hi = c.y2 - 12.0;
                                        let lo = (-20.0f32).min(hi);
                                        c.y1 = (c.y1 + dir * step).clamp(lo, hi);
                                    }
                                    2 => {
                                        let lo = c.x1 + 12.0;
                                        let hi = 220.0f32.max(lo);
                                        c.x2 = (c.x2 + dir * step).clamp(lo, hi);
                                    }
                                    _ => {
                                        let lo = c.y1 + 12.0;
                                        let hi = 220.0f32.max(lo);
                                        c.y2 = (c.y2 + dir * step).clamp(lo, hi);
                                    }
                                }
                            }
                            let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                            let comp = cache.composite_with_candidate(idx, &mask);
                            let e = fast_energy_64(target64, &comp);
                            if e + 1e-4 < *best_energy
                                && accept_density_verified_entry(
                                    idx,
                                    cand_entry,
                                    glyph,
                                    cache,
                                    target64,
                                    store,
                                    best_energy,
                                )
                            {
                                improved_any = true;
                            }
                        }
                    }
                    for (dx, dy) in [(-step, 0.0), (step, 0.0), (0.0, -step), (0.0, step)] {
                        let mut cand_entry = glyph.entries[idx].clone();
                        if let KageEntry::Component(c) = &mut cand_entry {
                            c.x1 = (c.x1 + dx).clamp(-20.0, 210.0);
                            c.x2 = (c.x2 + dx).clamp(-10.0, 220.0);
                            c.y1 = (c.y1 + dy).clamp(-20.0, 210.0);
                            c.y2 = (c.y2 + dy).clamp(-10.0, 220.0);
                        }
                        let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                        let comp = cache.composite_with_candidate(idx, &mask);
                        let e = fast_energy_64(target64, &comp);
                        if e + 1e-4 < *best_energy
                            && accept_density_verified_entry(
                                idx,
                                cand_entry,
                                glyph,
                                cache,
                                target64,
                                store,
                                best_energy,
                            )
                        {
                            improved_any = true;
                        }
                    }
                }
            }
            KageEntry::Stroke(s) if config.optimize_strokes => {
                let kind = s.kind;
                let n_pts = s.points.len();
                let (is_horiz_bar, is_vert_stem) = if kind == StrokeKind::Straight && n_pts == 2 {
                    let dx = (s.points[1].x - s.points[0].x).abs();
                    let dy = (s.points[1].y - s.points[0].y).abs();
                    (dy <= 4.0 && dx >= 12.0, dx <= 4.0 && dy >= 12.0)
                } else {
                    (false, false)
                };

                for &step in steps {
                    if is_horiz_bar {
                        // 1. Parallel vertical shifts preserve horizontality
                        for &dir in &[-1.0f32, 1.0] {
                            let mut cand_entry = glyph.entries[idx].clone();
                            if let KageEntry::Stroke(cs) = &mut cand_entry {
                                cs.points[0].y = (cs.points[0].y + dir * step).clamp(4.0, 196.0);
                                cs.points[1].y = (cs.points[1].y + dir * step).clamp(4.0, 196.0);
                            }
                            let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                            let comp = cache.composite_with_candidate(idx, &mask);
                            let e = fast_energy_64(target64, &comp);
                            if e + 1e-4 < *best_energy
                                && accept_density_verified_entry(
                                    idx,
                                    cand_entry,
                                    glyph,
                                    cache,
                                    target64,
                                    store,
                                    best_energy,
                                )
                            {
                                improved_any = true;
                            }
                        }
                        // 2. Horizontal endpoint stretch / retract (keep left-to-right order)
                        for p_idx in 0..2 {
                            for &dir in &[-1.0f32, 1.0] {
                                let mut cand_entry = glyph.entries[idx].clone();
                                if let KageEntry::Stroke(cs) = &mut cand_entry {
                                    let nx = (cs.points[p_idx].x + dir * step).clamp(4.0, 196.0);
                                    cs.points[p_idx].x = nx;
                                    if cs.points[0].x + 4.0 > cs.points[1].x {
                                        continue;
                                    }
                                }
                                let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                                let comp = cache.composite_with_candidate(idx, &mask);
                                let e = fast_energy_64(target64, &comp);
                                if e + 1e-4 < *best_energy
                                    && accept_density_verified_entry(
                                        idx,
                                        cand_entry,
                                        glyph,
                                        cache,
                                        target64,
                                        store,
                                        best_energy,
                                    )
                                {
                                    improved_any = true;
                                }
                            }
                        }
                        // 3. Guarded micro-tilt only if clearly worthwhile and within <= 8 KAGE
                        for p_idx in 0..2 {
                            for &dir in &[-1.0f32, 1.0] {
                                let mut cand_entry = glyph.entries[idx].clone();
                                if let KageEntry::Stroke(cs) = &mut cand_entry {
                                    cs.points[p_idx].y =
                                        (cs.points[p_idx].y + dir * step).clamp(4.0, 196.0);
                                    if (cs.points[1].y - cs.points[0].y).abs() > 8.0 {
                                        continue;
                                    }
                                }
                                let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                                let comp = cache.composite_with_candidate(idx, &mask);
                                let e = fast_energy_64(target64, &comp);
                                if e + 0.0008 < *best_energy
                                    && accept_density_verified_entry_tol(
                                        idx,
                                        cand_entry,
                                        glyph,
                                        cache,
                                        target64,
                                        store,
                                        best_energy,
                                        0.0008,
                                    )
                                {
                                    improved_any = true;
                                }
                            }
                        }
                        continue;
                    }

                    if is_vert_stem {
                        // 1. Parallel horizontal shifts preserve verticality
                        for &dir in &[-1.0f32, 1.0] {
                            let mut cand_entry = glyph.entries[idx].clone();
                            if let KageEntry::Stroke(cs) = &mut cand_entry {
                                cs.points[0].x = (cs.points[0].x + dir * step).clamp(4.0, 196.0);
                                cs.points[1].x = (cs.points[1].x + dir * step).clamp(4.0, 196.0);
                            }
                            let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                            let comp = cache.composite_with_candidate(idx, &mask);
                            let e = fast_energy_64(target64, &comp);
                            if e + 1e-4 < *best_energy
                                && accept_density_verified_entry(
                                    idx,
                                    cand_entry,
                                    glyph,
                                    cache,
                                    target64,
                                    store,
                                    best_energy,
                                )
                            {
                                improved_any = true;
                            }
                        }
                        // 2. Vertical endpoint stretch / retract (keep top-to-bottom order)
                        for p_idx in 0..2 {
                            for &dir in &[-1.0f32, 1.0] {
                                let mut cand_entry = glyph.entries[idx].clone();
                                if let KageEntry::Stroke(cs) = &mut cand_entry {
                                    let ny = (cs.points[p_idx].y + dir * step).clamp(4.0, 196.0);
                                    cs.points[p_idx].y = ny;
                                    if cs.points[0].y + 4.0 > cs.points[1].y {
                                        continue;
                                    }
                                }
                                let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                                let comp = cache.composite_with_candidate(idx, &mask);
                                let e = fast_energy_64(target64, &comp);
                                if e + 1e-4 < *best_energy
                                    && accept_density_verified_entry(
                                        idx,
                                        cand_entry,
                                        glyph,
                                        cache,
                                        target64,
                                        store,
                                        best_energy,
                                    )
                                {
                                    improved_any = true;
                                }
                            }
                        }
                        // 3. Guarded micro-tilt only within <= 8 KAGE and strict gain
                        for p_idx in 0..2 {
                            for &dir in &[-1.0f32, 1.0] {
                                let mut cand_entry = glyph.entries[idx].clone();
                                if let KageEntry::Stroke(cs) = &mut cand_entry {
                                    cs.points[p_idx].x =
                                        (cs.points[p_idx].x + dir * step).clamp(4.0, 196.0);
                                    if (cs.points[1].x - cs.points[0].x).abs() > 8.0 {
                                        continue;
                                    }
                                }
                                let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                                let comp = cache.composite_with_candidate(idx, &mask);
                                let e = fast_energy_64(target64, &comp);
                                if e + 0.0008 < *best_energy
                                    && accept_density_verified_entry_tol(
                                        idx,
                                        cand_entry,
                                        glyph,
                                        cache,
                                        target64,
                                        store,
                                        best_energy,
                                        0.0008,
                                    )
                                {
                                    improved_any = true;
                                }
                            }
                        }
                        continue;
                    }

                    for p_idx in 0..n_pts {
                        for axis in 0..2 {
                            for &dir in &[-1.0f32, 1.0] {
                                let mut cand_entry = glyph.entries[idx].clone();
                                if let KageEntry::Stroke(cs) = &mut cand_entry {
                                    if axis == 0 {
                                        cs.points[p_idx].x =
                                            (cs.points[p_idx].x + dir * step).clamp(4.0, 196.0);
                                    } else {
                                        cs.points[p_idx].y =
                                            (cs.points[p_idx].y + dir * step).clamp(4.0, 196.0);
                                    }
                                }
                                let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                                let comp = cache.composite_with_candidate(idx, &mask);
                                let e = fast_energy_64(target64, &comp);
                                if e + 1e-4 < *best_energy
                                    && accept_density_verified_entry(
                                        idx,
                                        cand_entry,
                                        glyph,
                                        cache,
                                        target64,
                                        store,
                                        best_energy,
                                    )
                                {
                                    improved_any = true;
                                }
                            }
                        }
                    }
                }
            }
            _ => {}
        }
    }
    improved_any
}

fn transform_glyph_global(glyph: &KageGlyph, dx: f32, dy: f32, sx: f32, sy: f32) -> KageGlyph {
    let mut out = glyph.clone();
    for entry in &mut out.entries {
        match entry {
            KageEntry::Stroke(s) => {
                for p in &mut s.points {
                    p.x = (100.0 + (p.x - 100.0) * sx + dx).clamp(2.0, 198.0);
                    p.y = (100.0 + (p.y - 100.0) * sy + dy).clamp(2.0, 198.0);
                }
            }
            KageEntry::Component(c) => {
                c.x1 = 100.0 + (c.x1 - 100.0) * sx + dx;
                c.y1 = 100.0 + (c.y1 - 100.0) * sy + dy;
                c.x2 = 100.0 + (c.x2 - 100.0) * sx + dx;
                c.y2 = 100.0 + (c.y2 - 100.0) * sy + dy;
            }
            KageEntry::Transform(_) => {}
        }
    }
    out
}

pub(crate) fn principal_axis(pts_kage: &[(f32, f32)]) -> (Point, Point) {
    let inv_n = 1.0 / pts_kage.len() as f32;
    let mx = pts_kage.iter().map(|p| p.0).sum::<f32>() * inv_n;
    let my = pts_kage.iter().map(|p| p.1).sum::<f32>() * inv_n;
    let mut cxx = 0.0f32;
    let mut cxy = 0.0f32;
    let mut cyy = 0.0f32;
    for &(kx, ky) in pts_kage {
        let dx = kx - mx;
        let dy = ky - my;
        cxx += dx * dx;
        cxy += dx * dy;
        cyy += dy * dy;
    }
    let (vx, vy) = if (cxx - cyy).abs() < 1e-4 && cxy.abs() < 1e-4 {
        (1.0f32, 0.0f32)
    } else {
        let theta = 0.5 * (2.0 * cxy).atan2(cxx - cyy);
        (theta.cos(), theta.sin())
    };
    let mut t_min = f32::INFINITY;
    let mut t_max = f32::NEG_INFINITY;
    for &(kx, ky) in pts_kage {
        let proj = (kx - mx) * vx + (ky - my) * vy;
        t_min = t_min.min(proj);
        t_max = t_max.max(proj);
    }
    if t_max - t_min < 7.0 {
        let t_mid = 0.5 * (t_min + t_max);
        t_min = t_mid - 3.5;
        t_max = t_mid + 3.5;
    }
    let p0 = Point::new(
        (mx + vx * t_min).clamp(6.0, 194.0),
        (my + vy * t_min).clamp(6.0, 194.0),
    );
    let p1 = Point::new(
        (mx + vx * t_max).clamp(6.0, 194.0),
        (my + vy * t_max).clamp(6.0, 194.0),
    );
    (p0, p1)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::{ScriptHint, build_target_glyph};
    use moji_kage_format::MemoryGlyphStore;
    use moji_kage_format::doc::parse_kage_doc;

    #[test]
    fn polish_ornaments_never_injects_interior_uroko() {
        let store = MemoryGlyphStore::new();
        // Clean box with interior bar a2=2.
        let clean = parse_kage_doc(
            "1:12:13:50:30:50:170$1:2:2:50:30:150:30$1:22:23:150:30:150:170$1:2:2:50:90:145:90$1:2:2:50:170:150:170",
        )
        .unwrap();
        // Target intentionally has an interior uroko blob to tempt the optimizer.
        let tempted = parse_kage_doc(
            "1:12:13:50:30:50:170$1:2:2:50:30:150:30$1:22:23:150:30:150:170$1:2:0:50:90:145:90$1:2:2:50:170:150:170",
        )
        .unwrap();
        let params = StyleParams::for_style(FontStyle::Mincho);
        let target_ink = rasterize_glyph(&tempted, &store, params, 128);
        let target = build_target_glyph("uroko_guard", target_ink, ScriptHint::Kanji, 0.2, 1, false);

        let mut glyph = clean.clone();
        let mut cache = StrokeRasterCache::build(&glyph, &store, params, 64);
        let mut energy = fast_energy_64(&target.features_64, &cache.composite());
        polish_ornaments_pass(&mut glyph, &mut cache, &target.features_64, &store, &mut energy);

        let nat = moji_kage_format::analyze_kage_doc(&glyph, &store).summary;
        assert_eq!(
            nat.interior_uroko, 0,
            "polish_ornaments_pass injected interior uroko: {}",
            glyph.to_kage_string()
        );
        assert_eq!(nat.p0_count, 0, "got {nat:?}");
    }

    #[test]
    fn polish_final_mincho_v2_never_increases_p0_defects() {
        let store = MemoryGlyphStore::new();
        let clean = parse_kage_doc(
            "1:12:13:50:30:50:170$1:2:2:50:30:150:30$1:22:23:150:30:150:170$1:2:2:50:100:150:100$1:2:2:50:170:150:170",
        )
        .unwrap();
        let ink = rasterize_glyph(&clean, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("clean_guard", ink, ScriptHint::Kanji, 0.2, 1, false);
        let (out, rep) = polish_final_mincho_v2(&target, &clean, &store, FontStyle::Mincho);
        assert_eq!(
            rep.naturalness.p0_count, 0,
            "unexpected P0 after polish: {} ({:?})",
            out.to_kage_string(),
            rep.naturalness
        );
    }

    #[test]
    fn wave1_component_whole_box_shift_reduces_extra_blob_preserving_99() {
        let mut store = MemoryGlyphStore::new();
        store.insert("top_bar_part", "1:0:2:20:30:180:30$1:0:2:100:30:100:150");
        let desired = parse_kage_doc("99:0:0:20:10:180:180:top_bar_part").unwrap();
        let shifted = parse_kage_doc("99:0:0:20:16:180:186:top_bar_part").unwrap();
        let ink = rasterize_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("comp_shift_w1", ink, ScriptHint::Kanji, 0.4, 1, false);
        let base = evaluate_kage(&target, &shifted, &store, FontStyle::Mincho);
        assert!(base.max_extra_blob > 22 || base.max_missing_blob > 18);
        let (out, rep) = polish_final_mincho_v2(&target, &shifted, &store, FontStyle::Mincho);
        assert_eq!(out.component_count(), 1, "must preserve 99: component");
        assert!(rep.max_extra_blob <= 22 && rep.max_missing_blob <= 18, "got {:?}", rep);
        assert_eq!(rep.topology.errors(), 0);
        assert!(rep.iou > 0.94, "got iou={}", rep.iou);
    }
}

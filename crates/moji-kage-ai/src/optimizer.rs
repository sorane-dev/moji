use moji_glyph_io::{largest_blob_area, GlyphFeatures, TargetGlyph};
use moji_kage_engine::{
    FontStyle, StyleParams,
    raster::{StrokeRasterCache, rasterize_doc_glyph as rasterize_glyph},
};
use moji_kage_format::GlyphStore as ComponentStore;
use moji_kage_format::doc::{KageEntry, KageGlyph};
use serde::{Deserialize, Serialize};

use crate::eval::{evaluate_kage, fast_energy_64, QualityReport, TriageStatus};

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
            for (dx, dy) in [
                (-step, 0.0),
                (step, 0.0),
                (0.0, -step),
                (0.0, step),
            ] {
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
/// 1. Pass 1: prune spurious raw strokes (`outside_ratio >= 0.65`) when removal helps or cuts excess blobs.
/// 2. Pass 2: retract raw stroke endpoints intersecting `extra_64` overshoot blobs when beneficial.
/// 3. Pass 3: 1-round density-matched fine coordinate + ornament polish.
/// Strictly monotonic/safe: reverts cleanly if neither triage status nor composite score improves.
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

    // Pass 1: Spurious raw-stroke removal when most of a stroke lies outside target ink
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
                if ratio >= 0.65 {
                    Some((idx, ratio))
                } else {
                    None
                }
            })
            .collect();
        outside_candidates
            .sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));

        let empty_mask = vec![0.0f32; 64 * 64];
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

    // Pass 2: Retract raw-stroke endpoints that overshoot into `extra_64` blobs
    if cur_extra > 18 {
        let mut extra_64 = extra_mask_64(&t_bin_64, &comp);
        for idx in 0..glyph.entries.len() {
            let n_pts = match &glyph.entries[idx] {
                KageEntry::Stroke(s) if s.points.len() >= 2 => s.points.len(),
                _ => continue,
            };
            for p_idx in [0usize, n_pts - 1] {
                let adj_idx = if p_idx == 0 { 1 } else { n_pts - 2 };
                let (ep, adj) = match &glyph.entries[idx] {
                    KageEntry::Stroke(s) => (s.points[p_idx], s.points[adj_idx]),
                    _ => continue,
                };
                let seg_len = ep.dist(adj);
                if seg_len <= 10.0 || !is_near_extra_64(&extra_64, ep.x, ep.y) {
                    continue;
                }
                let ux = (adj.x - ep.x) / seg_len;
                let uy = (adj.y - ep.y) / seg_len;
                for &retract in &[3.0f32, 6.0, 10.0, 14.0] {
                    if retract > seg_len - 6.0 {
                        continue;
                    }
                    let mut cand_entry = glyph.entries[idx].clone();
                    if let KageEntry::Stroke(cs) = &mut cand_entry {
                        cs.points[p_idx].x = (ep.x + ux * retract).clamp(4.0, 196.0);
                        cs.points[p_idx].y = (ep.y + uy * retract).clamp(4.0, 196.0);
                    }
                    let mask = cache.rasterize_candidate_entry(idx, &cand_entry, store);
                    let cand_comp = cache.composite_with_candidate(idx, &mask);
                    let e = fast_energy_64(target64, &cand_comp);
                    let (cand_miss, cand_extra) = mask_blob_stats_64(&t_bin_64, &cand_comp);
                    let predicted_ok = (e + 1e-4 < cur_energy && cand_extra <= cur_extra)
                        || (cand_extra + 2 <= cur_extra
                            && e <= cur_energy + 0.0012
                            && cand_miss <= cur_miss + 1);
                    if !predicted_ok {
                        continue;
                    }
                    let prev_entry = glyph.entries[idx].clone();
                    let prev_mask = cache.entry_mask(idx).map(|m| m.to_vec());
                    glyph.entries[idx] = cand_entry;
                    cache.update_entry(idx, &glyph, store);
                    let actual_comp = cache.composite();
                    let actual_e = fast_energy_64(target64, &actual_comp);
                    let (actual_miss, actual_extra) = mask_blob_stats_64(&t_bin_64, &actual_comp);
                    let actual_ok = (actual_e + 1e-4 < cur_energy && actual_extra <= cur_extra)
                        || (actual_extra + 2 <= cur_extra
                            && actual_e <= cur_energy + 0.0012
                            && actual_miss <= cur_miss + 1);
                    if actual_ok {
                        cur_energy = actual_e;
                        cur_miss = actual_miss;
                        cur_extra = actual_extra;
                        extra_64 = extra_mask_64(&t_bin_64, &actual_comp);
                        break;
                    } else {
                        glyph.entries[idx] = prev_entry;
                        if let Some(pm) = prev_mask {
                            cache.restore_entry_mask(idx, pm);
                        } else {
                            cache.update_entry(idx, &glyph, store);
                        }
                    }
                }
            }
        }
    }

    // Pass 3: 1-round fine mincho-v2 coordinate + ornament polish
    let fine_cfg = OptimizeConfig {
        style,
        max_rounds: 1,
        global_align: false,
        optimize_components: glyph.entries.len() <= 24,
        optimize_strokes: true,
        optimize_ornaments: true,
        prune_redundant_strokes: false,
    };
    let _ = polish_entries_round(
        &mut glyph,
        &mut cache,
        target64,
        store,
        &fine_cfg,
        &[1.5f32, 0.75],
        &mut cur_energy,
    );
    polish_ornaments_pass(&mut glyph, &mut cache, target64, store, &mut cur_energy);

    let final_rep = evaluate_kage(target, &glyph, store, style);
    let init_rank = triage_rank(initial_rep.status);
    let final_rank = triage_rank(final_rep.status);
    let promoted = final_rank > init_rank && final_rep.iou + 0.01 >= initial_rep.iou;
    let improved_score = final_rank >= init_rank
        && final_rep.iou + 0.005 >= initial_rep.iou
        && (final_rep.composite_score > initial_rep.composite_score + 1e-5
            || (final_rep.composite_score >= initial_rep.composite_score
                && final_rep.max_extra_blob + final_rep.max_missing_blob
                    < initial_rep.max_extra_blob + initial_rep.max_missing_blob));
    if promoted || improved_score {
        (glyph, final_rep)
    } else {
        (initial.clone(), initial_rep)
    }
}

fn triage_rank(s: TriageStatus) -> u8 {
    match s {
        TriageStatus::HighConfidence => 2,
        TriageStatus::NeedsReview => 1,
        TriageStatus::Abstain => 0,
    }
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
    let head_choices = [0u32, 2, 7, 12, 22, 32];
    let tail_choices = [0u32, 2, 4, 5, 7, 8, 13, 23, 32];
    for idx in 0..glyph.entries.len() {
        if !matches!(glyph.entries[idx], KageEntry::Stroke(_)) {
            continue;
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
            if e + 1e-4 < *best_energy {
                let prev_entry = glyph.entries[idx].clone();
                let prev_mask = cache.entry_mask(idx).map(|m| m.to_vec());
                glyph.entries[idx] = cand_entry;
                cache.update_entry(idx, glyph, store);
                let actual_e = fast_energy_64(target64, &cache.composite());
                if actual_e + 1e-4 < *best_energy {
                    *best_energy = actual_e;
                } else {
                    glyph.entries[idx] = prev_entry;
                    if let Some(pm) = prev_mask {
                        cache.restore_entry_mask(idx, pm);
                    } else {
                        cache.update_entry(idx, glyph, store);
                    }
                }
            }
        }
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
            if e + 1e-4 < *best_energy {
                let prev_entry = glyph.entries[idx].clone();
                let prev_mask = cache.entry_mask(idx).map(|m| m.to_vec());
                glyph.entries[idx] = cand_entry;
                cache.update_entry(idx, glyph, store);
                let actual_e = fast_energy_64(target64, &cache.composite());
                if actual_e + 1e-4 < *best_energy {
                    *best_energy = actual_e;
                } else {
                    glyph.entries[idx] = prev_entry;
                    if let Some(pm) = prev_mask {
                        cache.restore_entry_mask(idx, pm);
                    } else {
                        cache.update_entry(idx, glyph, store);
                    }
                }
            }
        }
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
    let prev_entry = glyph.entries[idx].clone();
    let prev_mask = cache.entry_mask(idx).map(|m| m.to_vec());
    glyph.entries[idx] = cand_entry;
    cache.update_entry(idx, glyph, store);
    let actual_e = fast_energy_64(target64, &cache.composite());
    if actual_e + 1e-4 < *best_energy {
        *best_energy = actual_e;
        true
    } else {
        glyph.entries[idx] = prev_entry;
        if let Some(pm) = prev_mask {
            cache.restore_entry_mask(idx, pm);
        } else {
            cache.update_entry(idx, glyph, store);
        }
        false
    }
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
                let n_pts = s.points.len();
                for &step in steps {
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

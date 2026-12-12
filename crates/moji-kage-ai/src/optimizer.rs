use moji_glyph_io::{GlyphFeatures, TargetGlyph};
use moji_kage_engine::{
    FontStyle, StyleParams,
    raster::{StrokeRasterCache, rasterize_doc_glyph as rasterize_glyph},
};
use moji_kage_format::GlyphStore as ComponentStore;
use moji_kage_format::doc::{KageEntry, KageGlyph};
use serde::{Deserialize, Serialize};

use crate::eval::{evaluate_kage, fast_energy_64, QualityReport};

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
        let head_choices = [0u32, 2, 7, 12, 22, 32];
        let tail_choices = [0u32, 2, 4, 5, 6, 7, 8, 13, 23, 32];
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
                let mask = cache.rasterize_single_entry(&cand_entry, store);
                let comp = cache.composite_with_candidate(idx, &mask);
                let e = fast_energy_64(target64, &comp);
                if e + 3e-4 < best_energy {
                    best_energy = e;
                    glyph.entries[idx] = cand_entry;
                    cache.update_entry(idx, &glyph, store);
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
                let mask = cache.rasterize_single_entry(&cand_entry, store);
                let comp = cache.composite_with_candidate(idx, &mask);
                let e = fast_energy_64(target64, &comp);
                if e + 3e-4 < best_energy {
                    best_energy = e;
                    glyph.entries[idx] = cand_entry;
                    cache.update_entry(idx, &glyph, store);
                }
            }
        }
    }

    let report = evaluate_kage(target, &glyph, store, config.style);
    (glyph, report)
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
                                    0 => c.x1 = (c.x1 + dir * step).clamp(-20.0, c.x2 - 12.0),
                                    1 => c.y1 = (c.y1 + dir * step).clamp(-20.0, c.y2 - 12.0),
                                    2 => c.x2 = (c.x2 + dir * step).clamp(c.x1 + 12.0, 220.0),
                                    _ => c.y2 = (c.y2 + dir * step).clamp(c.y1 + 12.0, 220.0),
                                }
                            }
                            let mask = cache.rasterize_single_entry(&cand_entry, store);
                            let comp = cache.composite_with_candidate(idx, &mask);
                            let e = fast_energy_64(target64, &comp);
                            if e + 1e-4 < *best_energy {
                                *best_energy = e;
                                glyph.entries[idx] = cand_entry;
                                cache.update_entry(idx, glyph, store);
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
                        let mask = cache.rasterize_single_entry(&cand_entry, store);
                        let comp = cache.composite_with_candidate(idx, &mask);
                        let e = fast_energy_64(target64, &comp);
                        if e + 1e-4 < *best_energy {
                            *best_energy = e;
                            glyph.entries[idx] = cand_entry;
                            cache.update_entry(idx, glyph, store);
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
                                let mask = cache.rasterize_single_entry(&cand_entry, store);
                                let comp = cache.composite_with_candidate(idx, &mask);
                                let e = fast_energy_64(target64, &comp);
                                if e + 1e-4 < *best_energy {
                                    *best_energy = e;
                                    glyph.entries[idx] = cand_entry;
                                    cache.update_entry(idx, glyph, store);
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

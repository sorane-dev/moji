use std::collections::{BTreeMap, HashSet};

use kurbo::{BezPath, PathEl, Point, Shape};
use moji_kage_engine::remove_overlaps_checked;
use moji_kage_font::{GlyphEntry, VariableGlyphEntry, VerticalSubstitution};
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore, ProfiledGlyphStore, ResolvedPartProfile, expand_glyph,
};
use rayon::prelude::*;

use super::{
    MAX_ENTRIES_PER_TTF, StyleRenderConfig, VariableRenderConfig,
    targets::uses_versioned_history,
};

pub(super) const SYNTH_ROTATE90_VERT_CHARS: &[char] = &[
    '\u{3030}', // 〰 WAVY DASH (UAX #50 Tr)
    '\u{FF1B}', // ； FULLWIDTH SEMICOLON (UAX #50 Tr)
];

#[inline]
pub(super) fn is_excluded_uax50_rotated_vert(ch: char) -> bool {
    matches!(
        ch as u32,
        0x2010..=0x2014 // ‐ ‑ ‒ – — (Western hyphens/dashes, vo=R; keeps JIS U+2015 ―)
        | 0x2018..=0x201D // ‘ ’ ‚ ‛ “ ” (Western quotes, vo=R)
        | 0x239B..=0x23B1 // ⎛..⎱ math bracket/parenthesis pieces (vo=R)
    )
}

#[inline]
pub(super) fn entry_has_non_vertical_shared_cp(entry: &GlyphEntry) -> bool {
    // Never substitute a GID shared with ASCII, Latin modifier letters, or combining marks.
    entry.codepoints.iter().any(|&c| (c as u32) <= 0x036F)
}

pub(super) fn rotate_kage_path_90cw(path: &BezPath) -> BezPath {
    let rot = |p: Point| Point::new(200.0 - p.y, p.x);
    let mut out = BezPath::new();
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => out.move_to(rot(p)),
            PathEl::LineTo(p) => out.line_to(rot(p)),
            PathEl::QuadTo(p1, p2) => out.quad_to(rot(p1), rot(p2)),
            PathEl::CurveTo(p1, p2, p3) => out.curve_to(rot(p1), rot(p2), rot(p3)),
            PathEl::ClosePath => out.close_path(),
        }
    }
    out
}

pub(super) fn allocate_vert_post_name(base_post: &str, used_post_names: &mut HashSet<String>) -> String {
    let mut cand = format!("{base_post}.vert");
    if used_post_names.insert(cand.clone()) {
        return cand;
    }
    let mut n = 1usize;
    loop {
        cand = format!("{base_post}.vert_{n}");
        if used_post_names.insert(cand.clone()) {
            return cand;
        }
        n += 1;
    }
}

pub(super) struct VertKageCandidate {
    base_idx: usize,
    base_post: String,
    path: BezPath,
    has_overlaps: Option<bool>,
    overlap_removed: bool,
    overlap_fallback: bool,
    used_history: bool,
}

#[allow(clippy::too_many_arguments)]
pub(super) fn collect_vertical_alternates(
    store: &MemoryGlyphStore,
    active_profile: Option<&ResolvedPartProfile>,
    render_cfg: &StyleRenderConfig,
    upem: u16,
    remove_overlaps: bool,
    entries: &mut Vec<GlyphEntry>,
    used_post_names: &mut HashSet<String>,
    provenance_counts: &mut BTreeMap<String, usize>,
    fullwidth_glyphs: &mut usize,
    versioned_history_glyphs: &mut usize,
    overlap_removed_count: &mut usize,
    overlap_fallback_count: &mut usize,
    overlap_fallback_samples: &mut Vec<String>,
) -> (Vec<VerticalSubstitution>, usize) {
    let mut cp_to_entry: BTreeMap<char, (String, usize)> = BTreeMap::new();
    for (idx, entry) in entries.iter().enumerate() {
        for &ch in &entry.codepoints {
            cp_to_entry
                .entry(ch)
                .or_insert_with(|| (entry.name.clone(), idx));
        }
    }
    if cp_to_entry.is_empty() {
        return (Vec::new(), 0);
    }

    let mut vertical_subs: Vec<VerticalSubstitution> = Vec::new();
    let mut mapped_base_indices: HashSet<usize> = HashSet::new();
    let mut vertical_glyphs_added = 0usize;

    // Source A: GlyphWiki u{cp:04x}-vert KAGE definitions rendered through the active style
    // (UAX #50 Tu/Tr/U + the 4 JIS R exceptions U+2015/2025/2026/FF1D, guarding shared GIDs).
    let kage_candidates: Vec<(usize, String, String)> = {
        let gs = ProfiledGlyphStore::new(store, active_profile);
        cp_to_entry
            .iter()
            .filter_map(|(&ch, (base_post, base_idx))| {
                if is_excluded_uax50_rotated_vert(ch)
                    || entry_has_non_vertical_shared_cp(&entries[*base_idx])
                {
                    return None;
                }
                let kname = format!("u{:04x}-vert", ch as u32);
                gs.get(&kname)
                    .map(|_| (*base_idx, base_post.clone(), kname))
            })
            .collect()
    };

    let rendered_kage: Vec<VertKageCandidate> = kage_candidates
        .into_par_iter()
        .filter_map(|(base_idx, base_post, kname)| {
            let gs = ProfiledGlyphStore::new(store, active_profile);
            let exp = expand_glyph(&gs, &kname, 12);
            if !exp.missing_refs.is_empty() {
                return None;
            }
            let used_history = uses_versioned_history(&gs, &kname);
            let raw = render_cfg.render(&exp).ok()?;
            if raw.elements().is_empty() {
                return None;
            }
            let bb = raw.bounding_box();
            if bb.x0 < -25.0 || bb.x1 > 225.0 || bb.y0 < -25.0 || bb.y1 > 225.0 {
                return None;
            }
            let (path, has_overlaps, overlap_removed, overlap_fallback) = if remove_overlaps {
                let (cleaned, ok) = remove_overlaps_checked(&raw);
                if ok {
                    (cleaned, Some(false), true, false)
                } else {
                    (cleaned, Some(true), false, true)
                }
            } else {
                (raw, None, false, false)
            };
            if path.elements().is_empty() {
                return None;
            }
            Some(VertKageCandidate {
                base_idx,
                base_post,
                path,
                has_overlaps,
                overlap_removed,
                overlap_fallback,
                used_history,
            })
        })
        .collect();

    for cand in rendered_kage {
        if entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        if !mapped_base_indices.insert(cand.base_idx) {
            continue;
        }
        let vert_post = allocate_vert_post_name(&cand.base_post, used_post_names);
        if cand.used_history {
            *versioned_history_glyphs += 1;
        }
        if cand.overlap_removed {
            *overlap_removed_count += 1;
        }
        if cand.overlap_fallback {
            *overlap_fallback_count += 1;
            if overlap_fallback_samples.len() < 50 {
                overlap_fallback_samples.push(vert_post.clone());
            }
        }
        entries.push(GlyphEntry {
            name: vert_post.clone(),
            path: cand.path,
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: cand.has_overlaps,
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: cand.base_post,
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_kage".to_string())
            .or_insert(0) += 1;
    }

    // Source B: Synthesized 90 deg CW rotated Japanese fullwidth Tr symbols without uXXXX-vert.
    for &ch in SYNTH_ROTATE90_VERT_CHARS {
        if entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        let Some((base_post, base_idx)) = cp_to_entry.get(&ch) else {
            continue;
        };
        if mapped_base_indices.contains(base_idx)
            || entry_has_non_vertical_shared_cp(&entries[*base_idx])
        {
            continue;
        }
        let rot = rotate_kage_path_90cw(&entries[*base_idx].path);
        if rot.elements().is_empty() {
            continue;
        }
        mapped_base_indices.insert(*base_idx);
        let vert_post = allocate_vert_post_name(base_post, used_post_names);
        let base_overlaps = entries[*base_idx].has_overlaps;
        entries.push(GlyphEntry {
            name: vert_post.clone(),
            path: rot,
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: base_overlaps,
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: base_post.clone(),
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_rot90".to_string())
            .or_insert(0) += 1;
    }

    (vertical_subs, vertical_glyphs_added)
}

pub(super) struct VertVariableKageCandidate {
    base_idx: usize,
    base_post: String,
    master_paths: Vec<BezPath>,
    default_index: usize,
    incompatible_parts: usize,
    used_history: bool,
    finish_counts: [usize; 3],
}

#[allow(clippy::too_many_arguments)]
pub(super) fn collect_vertical_alternates_variable(
    store: &MemoryGlyphStore,
    active_profile: Option<&ResolvedPartProfile>,
    var_cfg: &VariableRenderConfig,
    upem: u16,
    var_entries: &mut Vec<VariableGlyphEntry>,
    default_entries: &mut Vec<GlyphEntry>,
    used_post_names: &mut HashSet<String>,
    provenance_counts: &mut BTreeMap<String, usize>,
    fullwidth_glyphs: &mut usize,
    versioned_history_glyphs: &mut usize,
    incompatible_parts: &mut usize,
) -> (Vec<VerticalSubstitution>, usize, [usize; 3]) {
    let mut cp_to_entry: BTreeMap<char, (String, usize)> = BTreeMap::new();
    for (idx, entry) in default_entries.iter().enumerate() {
        for &ch in &entry.codepoints {
            cp_to_entry
                .entry(ch)
                .or_insert_with(|| (entry.name.clone(), idx));
        }
    }
    if cp_to_entry.is_empty() {
        return (Vec::new(), 0, [0; 3]);
    }

    let mut vertical_subs: Vec<VerticalSubstitution> = Vec::new();
    let mut mapped_base_indices: HashSet<usize> = HashSet::new();
    let mut vertical_glyphs_added = 0usize;
    let mut finish_totals = [0usize; 3];

    let kage_candidates: Vec<(usize, String, String)> = {
        let gs = ProfiledGlyphStore::new(store, active_profile);
        cp_to_entry
            .iter()
            .filter_map(|(&ch, (base_post, base_idx))| {
                if is_excluded_uax50_rotated_vert(ch)
                    || entry_has_non_vertical_shared_cp(&default_entries[*base_idx])
                {
                    return None;
                }
                let kname = format!("u{:04x}-vert", ch as u32);
                gs.get(&kname)
                    .map(|_| (*base_idx, base_post.clone(), kname))
            })
            .collect()
    };

    let rendered_kage: Vec<VertVariableKageCandidate> = kage_candidates
        .into_par_iter()
        .filter_map(|(base_idx, base_post, kname)| {
            let gs = ProfiledGlyphStore::new(store, active_profile);
            let exp = expand_glyph(&gs, &kname, 12);
            if !exp.missing_refs.is_empty() {
                return None;
            }
            let used_history = uses_versioned_history(&gs, &kname);
            let mm = var_cfg.render_masters(&exp);
            let def_path = &mm.paths[mm.default_index];
            if def_path.elements().is_empty() {
                return None;
            }
            let bb = def_path.bounding_box();
            if bb.x0 < -25.0 || bb.x1 > 225.0 || bb.y0 < -25.0 || bb.y1 > 225.0 {
                return None;
            }
            Some(VertVariableKageCandidate {
                base_idx,
                base_post,
                master_paths: mm.paths,
                default_index: mm.default_index,
                incompatible_parts: mm.fallback_parts,
                used_history,
                finish_counts: [
                    mm.finish_terminals_changed,
                    mm.finish_feet_changed,
                    mm.finish_crossbar_changed,
                ],
            })
        })
        .collect();

    for cand in rendered_kage {
        if var_entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        if !mapped_base_indices.insert(cand.base_idx) {
            continue;
        }
        let vert_post = allocate_vert_post_name(&cand.base_post, used_post_names);
        if cand.used_history {
            *versioned_history_glyphs += 1;
        }
        *incompatible_parts += cand.incompatible_parts;
        for k in 0..3 {
            finish_totals[k] += cand.finish_counts[k];
        }
        let m_count = cand.master_paths.len();
        let def_entry = GlyphEntry {
            name: vert_post.clone(),
            path: cand.master_paths[cand.default_index].clone(),
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: Some(true),
        };
        default_entries.push(def_entry.clone());
        var_entries.push(VariableGlyphEntry {
            default_entry: def_entry,
            master_paths: cand.master_paths,
            master_advances: vec![upem; m_count],
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: cand.base_post,
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_kage".to_string())
            .or_insert(0) += 1;
    }

    for &ch in SYNTH_ROTATE90_VERT_CHARS {
        if var_entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        let Some((base_post, base_idx)) = cp_to_entry.get(&ch) else {
            continue;
        };
        if mapped_base_indices.contains(base_idx)
            || entry_has_non_vertical_shared_cp(&default_entries[*base_idx])
        {
            continue;
        }
        let rot_masters: Vec<BezPath> = var_entries[*base_idx]
            .master_paths
            .iter()
            .map(rotate_kage_path_90cw)
            .collect();
        let def_idx = moji_kage_engine::variable::DEFAULT_MASTER_INDEX.min(rot_masters.len() - 1);
        if rot_masters[def_idx].elements().is_empty() {
            continue;
        }
        mapped_base_indices.insert(*base_idx);
        let vert_post = allocate_vert_post_name(base_post, used_post_names);
        let m_count = rot_masters.len();
        let def_entry = GlyphEntry {
            name: vert_post.clone(),
            path: rot_masters[def_idx].clone(),
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: Some(true),
        };
        default_entries.push(def_entry.clone());
        var_entries.push(VariableGlyphEntry {
            default_entry: def_entry,
            master_paths: rot_masters,
            master_advances: vec![upem; m_count],
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: base_post.clone(),
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_rot90".to_string())
            .or_insert(0) += 1;
    }

    (vertical_subs, vertical_glyphs_added, finish_totals)
}

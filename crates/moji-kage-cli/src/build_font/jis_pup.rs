use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;

use moji_kage_font::VerticalSubstitution;
use moji_kage_format::{GlyphStore, MemoryGlyphStore};
use serde::Deserialize;

use super::GlyphTarget;

#[derive(Debug, Clone, Deserialize)]
pub(super) struct JisX0213Overrides {
    #[serde(default)]
    pub default_overrides: Vec<JisDefaultOverride>,
    #[serde(default)]
    pub jp90_substitutions: Vec<JisJp90Substitution>,
}

#[derive(Debug, Clone, Deserialize)]
pub(super) struct JisDefaultOverride {
    pub codepoint: String,
    pub from_post_name: String,
    #[serde(default)]
    pub from_ivs: Option<String>,
    pub to_post_name: String,
    #[serde(default)]
    pub to_ivs: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub(super) struct JisJp90Substitution {
    pub from_post_name: String,
    #[serde(default)]
    pub from_ivs: Option<String>,
    pub to_post_name: String,
    #[serde(default)]
    pub to_ivs: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub(super) struct BackwardCompatPup {
    #[serde(default)]
    pub mj_pup: Vec<MjPupEntry>,
    #[serde(default)]
    pub combining_pup: Vec<CombiningPupEntry>,
}

#[derive(Debug, Clone, Deserialize)]
pub(super) struct MjPupEntry {
    pub mj: String,
    pub pup: String,
    #[serde(default)]
    pub ivs: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub(super) struct CombiningPupEntry {
    pub pup: String,
    pub kage_name: String,
    #[serde(default)]
    pub ipamj_advance_2048: Option<u16>,
}

pub(super) fn load_jisx0213_overrides(
    path: &Path,
) -> Result<JisX0213Overrides, Box<dyn std::error::Error>> {
    let text = fs::read_to_string(path)?;
    let parsed: JisX0213Overrides = serde_json::from_str(&text)?;
    Ok(parsed)
}

pub(super) fn load_backward_compat_pup(
    path: &Path,
) -> Result<BackwardCompatPup, Box<dyn std::error::Error>> {
    let text = fs::read_to_string(path)?;
    let parsed: BackwardCompatPup = serde_json::from_str(&text)?;
    Ok(parsed)
}

fn parse_u_plus(s: &str) -> Option<char> {
    let hex = s
        .trim()
        .strip_prefix("U+")
        .or_else(|| s.trim().strip_prefix("u+"))
        .unwrap_or(s.trim());
    u32::from_str_radix(hex, 16).ok().and_then(char::from_u32)
}

fn parse_ivs_pair(s: &str) -> Option<(char, char)> {
    let mut it = s.split_whitespace();
    let base = parse_u_plus(it.next()?)?;
    let vs = parse_u_plus(it.next()?)?;
    if it.next().is_some() {
        return None;
    }
    Some((base, vs))
}

fn find_target_index(
    targets: &[GlyphTarget],
    post_name: &str,
    ivs: Option<&str>,
    by_post: &HashMap<String, usize>,
    by_ivs: &HashMap<(char, char), usize>,
) -> Option<usize> {
    if let Some(&idx) = by_post.get(post_name) {
        return Some(idx);
    }
    let lowered = post_name.to_ascii_lowercase();
    if let Some(&idx) = by_post.get(&lowered) {
        return Some(idx);
    }
    if let Some(ivs_str) = ivs
        && let Some(pair) = parse_ivs_pair(ivs_str)
        && let Some(&idx) = by_ivs.get(&pair)
    {
        return Some(idx);
    }
    let _ = targets;
    None
}

fn build_target_indexes(
    targets: &[GlyphTarget],
) -> (HashMap<String, usize>, HashMap<(char, char), usize>) {
    let mut by_post = HashMap::with_capacity(targets.len());
    let mut by_ivs = HashMap::with_capacity(targets.len());
    for (idx, t) in targets.iter().enumerate() {
        by_post.entry(t.post_name.clone()).or_insert(idx);
        by_post
            .entry(t.post_name.to_ascii_lowercase())
            .or_insert(idx);
        for &pair in &t.ivs_pairs {
            by_ivs.entry(pair).or_insert(idx);
        }
    }
    (by_post, by_ivs)
}

/// Apply JIS X 0213:2004 default glyph overrides to MJ targets while preserving all `ivs_pairs`.
/// Returns `(applied_overrides, jp90_substitutions)`.
pub(super) fn apply_jisx0213_overrides_to_mj_targets(
    targets: &mut [GlyphTarget],
    overrides: &JisX0213Overrides,
) -> (usize, Vec<VerticalSubstitution>) {
    let (by_post, by_ivs) = build_target_indexes(targets);
    let mut applied = 0usize;

    for ov in &overrides.default_overrides {
        let Some(cp) = parse_u_plus(&ov.codepoint) else {
            continue;
        };
        let Some(from_idx) = find_target_index(
            targets,
            &ov.from_post_name,
            ov.from_ivs.as_deref(),
            &by_post,
            &by_ivs,
        ) else {
            continue;
        };
        let Some(to_idx) = find_target_index(
            targets,
            &ov.to_post_name,
            ov.to_ivs.as_deref(),
            &by_post,
            &by_ivs,
        ) else {
            continue;
        };
        if from_idx == to_idx {
            continue;
        }
        // Move bare codepoint from old default target to JIS X 0213:2004 target.
        // Leave all ivs_pairs intact so Format 14 Default/NonDefault UVS updates automatically.
        for t in targets.iter_mut() {
            t.base_cps.retain(|&c| c != cp);
        }
        if !targets[to_idx].base_cps.contains(&cp) {
            targets[to_idx].base_cps.push(cp);
        }
        applied += 1;
    }

    let mut jp90_subs = Vec::with_capacity(overrides.jp90_substitutions.len());
    let mut seen_src = HashSet::new();
    for sub in &overrides.jp90_substitutions {
        let Some(from_idx) = find_target_index(
            targets,
            &sub.from_post_name,
            sub.from_ivs.as_deref(),
            &by_post,
            &by_ivs,
        ) else {
            continue;
        };
        let Some(to_idx) = find_target_index(
            targets,
            &sub.to_post_name,
            sub.to_ivs.as_deref(),
            &by_post,
            &by_ivs,
        ) else {
            continue;
        };
        if from_idx == to_idx || !seen_src.insert(from_idx) {
            continue;
        }
        jp90_subs.push(VerticalSubstitution {
            from_glyph: targets[from_idx].post_name.clone(),
            to_glyph: targets[to_idx].post_name.clone(),
        });
    }

    (applied, jp90_subs)
}

/// Map backward-compatible `mj_pup` Plane-16 codepoints (`U+101000..U+104295`) onto existing MJ targets.
/// Adds 0 new glyphs. Returns number of mappings applied.
pub(super) fn apply_mj_backward_compat_pup(
    targets: &mut [GlyphTarget],
    pup: &BackwardCompatPup,
) -> Result<usize, Box<dyn std::error::Error>> {
    let (by_post, by_ivs) = build_target_indexes(targets);
    let mut used_cps: HashSet<char> = targets
        .iter()
        .flat_map(|t| t.base_cps.iter().copied())
        .collect();
    let mut applied = 0usize;

    for entry in &pup.mj_pup {
        let Some(pup_ch) = parse_u_plus(&entry.pup) else {
            return Err(format!("invalid mj_pup codepoint: {}", entry.pup).into());
        };
        let Some(idx) = find_target_index(
            targets,
            &entry.mj,
            entry.ivs.as_deref(),
            &by_post,
            &by_ivs,
        ) else {
            continue;
        };
        if !used_cps.insert(pup_ch) {
            return Err(format!("duplicate mj_pup codepoint collision: {}", entry.pup).into());
        }
        targets[idx].base_cps.push(pup_ch);
        applied += 1;
    }

    Ok(applied)
}

/// Append backward-compatible `combining_pup` Plane-16 glyphs (`U+10022A..U+1002F3`) to GJ targets.
/// Returns `(added_count, missing_kage_count)`.
pub(super) fn append_combining_pup_to_gj_targets(
    store: &MemoryGlyphStore,
    gj_targets: &mut Vec<GlyphTarget>,
    pup: &BackwardCompatPup,
) -> Result<(usize, usize), Box<dyn std::error::Error>> {
    let mut used_cps: HashSet<char> = gj_targets
        .iter()
        .flat_map(|t| t.base_cps.iter().copied())
        .collect();
    let mut added = 0usize;
    let mut missing = 0usize;

    for entry in &pup.combining_pup {
        let Some(pup_ch) = parse_u_plus(&entry.pup) else {
            return Err(format!("invalid combining_pup codepoint: {}", entry.pup).into());
        };
        if !used_cps.insert(pup_ch) {
            return Err(format!(
                "combining_pup collision with existing GJ codepoint: {}",
                entry.pup
            )
            .into());
        }
        if store.get(&entry.kage_name).is_none() {
            missing += 1;
            continue;
        }
        gj_targets.push(GlyphTarget {
            post_name: format!("pup_{:06x}", pup_ch as u32),
            kage_name: entry.kage_name.clone(),
            provenance: "combining_pup".to_string(),
            base_cps: vec![pup_ch],
            ivs_pairs: Vec::new(),
            ref_advance_width: entry.ipamj_advance_2048.unwrap_or(2048),
        });
        added += 1;
    }

    Ok((added, missing))
}

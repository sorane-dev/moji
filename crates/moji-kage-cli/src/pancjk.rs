use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

use moji_kage_format::{GlyphStore, MemoryGlyphStore};
use serde::Serialize;

use crate::build_font::{GlyphTarget, MAX_ENTRIES_PER_TTF};

pub(crate) const MJ_VERT_HEADROOM: usize = 200;

const CJK_AUX_RANGES: &[(u32, u32)] = &[
    (0x2E80, 0x2EFF),   // CJK Radicals Supplement
    (0x2F00, 0x2FDF),   // Kangxi Radicals
    (0x2FF0, 0x2FFF),   // Ideographic Description Characters
    (0x3000, 0x303F),   // CJK Symbols and Punctuation
    (0x3190, 0x319F),   // Kanbun
    (0x31C0, 0x31EF),   // CJK Strokes
    (0x31F0, 0x31FF),   // Katakana Phonetic Extensions
    (0x1B000, 0x1B0FF), // Kana Supplement
    (0x1B100, 0x1B12F), // Kana Extended-A
    (0x1B130, 0x1B16F), // Small Kana Extension
];

const REGIONAL_SUFFIXES: &[&str] = &["j", "g", "t", "k", "h", "v", "kp", "s", "u"];

#[derive(Debug, Clone, Default)]
pub(crate) struct UnicodeCjkRepertoire {
    pub ideographs: Vec<char>,
    pub aux: Vec<char>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct SvsEntry {
    pub base: char,
    pub selector: char,
    pub compat_cp: char,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct IvdEntry {
    pub base: char,
    pub selector: char,
    pub collections: Vec<(String, String)>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct PanCjkCoverageSummary {
    pub unicode_cjk_ideographs_total: usize,
    pub unicode_cjk_ideographs_covered: usize,
    pub unicode_cjk_ideographs_unresolved: usize,
    pub unicode_aux_total: usize,
    pub unicode_aux_covered: usize,
    pub unicode_aux_unresolved: usize,
    pub svs_total: usize,
    pub svs_covered: usize,
    pub svs_unresolved: usize,
    pub ivd_total: usize,
    pub ivd_covered: usize,
    pub ivd_unresolved: usize,
    pub ivd_collections_covered: BTreeMap<String, usize>,
    pub mj_glyphs: usize,
    pub mj_uvs_zero_gid_reused: usize,
    pub mj_uvs_new_glyphs: usize,
    pub mj_uvs_overflow_to_ex: usize,
    pub gj_pup_glyphs: usize,
    pub ex_scalar_glyphs: usize,
    pub ex_uvs_zero_gid_reused: usize,
    pub ex_uvs_new_glyphs: usize,
    pub total_otc_character_glyphs: usize,
}

#[inline]
fn is_aux_cjk_codepoint(cp: u32) -> bool {
    CJK_AUX_RANGES
        .iter()
        .any(|&(lo, hi)| cp >= lo && cp <= hi)
}

pub(crate) fn parse_unicode_cjk_and_aux(
    text: &str,
) -> Result<UnicodeCjkRepertoire, Box<dyn std::error::Error>> {
    let mut ideographs = BTreeSet::new();
    let mut aux = BTreeSet::new();
    let mut range_start: Option<(u32, bool)> = None;

    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let mut fields = trimmed.split(';');
        let (Some(code_hex), Some(name)) = (fields.next(), fields.next()) else {
            continue;
        };
        let Ok(cp_u32) = u32::from_str_radix(code_hex.trim(), 16) else {
            continue;
        };
        let is_ideograph = name.starts_with("<CJK Ideograph")
            || name.starts_with("CJK COMPATIBILITY IDEOGRAPH-");

        if name.ends_with(", First>") {
            range_start = Some((cp_u32, is_ideograph));
            continue;
        }
        if name.ends_with(", Last>") {
            let Some((start_u32, start_is_ideo)) = range_start.take() else {
                return Err(format!("unmatched UnicodeData range end at U+{cp_u32:04X}").into());
            };
            if start_u32 > cp_u32 {
                return Err(format!(
                    "inverted UnicodeData range U+{start_u32:04X}..U+{cp_u32:04X}"
                )
                .into());
            }
            for c_u32 in start_u32..=cp_u32 {
                if let Some(ch) = char::from_u32(c_u32) {
                    if start_is_ideo {
                        ideographs.insert(ch);
                    } else if is_aux_cjk_codepoint(c_u32) {
                        aux.insert(ch);
                    }
                }
            }
            continue;
        }

        if let Some(ch) = char::from_u32(cp_u32) {
            if is_ideograph {
                ideographs.insert(ch);
            } else if is_aux_cjk_codepoint(cp_u32) {
                aux.insert(ch);
            }
        }
    }

    if range_start.is_some() {
        return Err("unclosed UnicodeData range".into());
    }

    Ok(UnicodeCjkRepertoire {
        ideographs: ideographs.into_iter().collect(),
        aux: aux.into_iter().collect(),
    })
}

pub(crate) fn parse_cjk_svs(text: &str) -> Vec<SvsEntry> {
    let mut out = Vec::new();
    let mut seen = HashSet::new();
    for line in text.lines() {
        let content = line.split('#').next().unwrap_or("").trim();
        if content.is_empty() {
            continue;
        }
        let mut cols = content.split(';');
        let (Some(seq), Some(desc)) = (cols.next(), cols.next()) else {
            continue;
        };
        let Some(rest) = desc.trim().split("CJK COMPATIBILITY IDEOGRAPH-").nth(1) else {
            continue;
        };
        let compat_hex = rest.split_whitespace().next().unwrap_or("");
        let Ok(compat_u32) = u32::from_str_radix(compat_hex, 16) else {
            continue;
        };
        let Some(compat_cp) = char::from_u32(compat_u32) else {
            continue;
        };

        let mut seq_it = seq.split_whitespace();
        let (Some(base_hex), Some(vs_hex)) = (seq_it.next(), seq_it.next()) else {
            continue;
        };
        if seq_it.next().is_some() {
            continue;
        }
        let (Ok(b_u32), Ok(vs_u32)) = (
            u32::from_str_radix(base_hex, 16),
            u32::from_str_radix(vs_hex, 16),
        ) else {
            continue;
        };
        let (Some(base), Some(selector)) = (char::from_u32(b_u32), char::from_u32(vs_u32)) else {
            continue;
        };
        if seen.insert((base, selector)) {
            out.push(SvsEntry {
                base,
                selector,
                compat_cp,
            });
        }
    }
    out
}

pub(crate) fn parse_ivd_sequences(text: &str) -> Vec<IvdEntry> {
    let mut by_pair: BTreeMap<(char, char), Vec<(String, String)>> = BTreeMap::new();
    for line in text.lines() {
        let content = line.split('#').next().unwrap_or("").trim();
        if content.is_empty() {
            continue;
        }
        let mut cols = content.split(';');
        let (Some(seq), Some(collection), Some(glyph_id)) =
            (cols.next(), cols.next(), cols.next())
        else {
            continue;
        };
        let mut seq_it = seq.split_whitespace();
        let (Some(base_hex), Some(vs_hex)) = (seq_it.next(), seq_it.next()) else {
            continue;
        };
        if seq_it.next().is_some() {
            continue;
        }
        let (Ok(b_u32), Ok(vs_u32)) = (
            u32::from_str_radix(base_hex, 16),
            u32::from_str_radix(vs_hex, 16),
        ) else {
            continue;
        };
        let (Some(base), Some(selector)) = (char::from_u32(b_u32), char::from_u32(vs_u32)) else {
            continue;
        };
        by_pair
            .entry((base, selector))
            .or_default()
            .push((collection.trim().to_string(), glyph_id.trim().to_string()));
    }
    by_pair
        .into_iter()
        .map(|((base, selector), collections)| IvdEntry {
            base,
            selector,
            collections,
        })
        .collect()
}

pub(crate) fn deref_kage_alias(store: &MemoryGlyphStore, name: &str) -> (String, String) {
    let mut cur = name.to_string();
    let mut cur_body = String::new();
    let mut visited = HashSet::new();

    for _ in 0..16 {
        if !visited.insert(cur.clone()) {
            break;
        }
        let Some((resolved_key, raw)) = store.get_resolved(&cur) else {
            break;
        };
        let trimmed = raw.trim();
        cur = resolved_key.to_string();
        cur_body = trimmed.to_string();

        if !trimmed.contains('$')
            && let Some(target) = trimmed.strip_prefix("99:0:0:0:0:200:200:")
        {
            let target = target.trim();
            if !target.is_empty() && store.get_resolved(target).is_some() {
                cur = target.to_string();
                continue;
            }
        }
        break;
    }

    (cur, cur_body)
}

pub(crate) fn resolve_scalar_kage(store: &MemoryGlyphStore, cp: char) -> Option<String> {
    let cp_u32 = cp as u32;
    let plain = format!("u{cp_u32:04x}");
    if store.get(&plain).is_some() {
        return Some(plain);
    }
    for suffix in REGIONAL_SUFFIXES {
        let cand = format!("u{cp_u32:04x}-{suffix}");
        if store.get(&cand).is_some() {
            return Some(cand);
        }
    }
    None
}

pub(crate) fn resolve_svs_kage(store: &MemoryGlyphStore, entry: &SvsEntry) -> Option<String> {
    let direct = format!("u{:04x}-u{:04x}", entry.base as u32, entry.selector as u32);
    if store.get(&direct).is_some() {
        return Some(direct);
    }
    resolve_scalar_kage(store, entry.compat_cp)
}

pub(crate) fn resolve_ivd_kage(store: &MemoryGlyphStore, entry: &IvdEntry) -> Option<String> {
    let direct = format!("u{:04x}-u{:04x}", entry.base as u32, entry.selector as u32);
    if store.get(&direct).is_some() {
        return Some(direct);
    }
    for (collection, gid) in &entry.collections {
        let cand = match collection.as_str() {
            "Moji_Joho" => gid.strip_prefix("MJ").map(|rest| format!("jmj-{rest}")),
            "Adobe-Japan1" => gid
                .strip_prefix("CID+")
                .and_then(|num| num.parse::<u32>().ok())
                .map(|n| format!("aj1-{n:05}")),
            "Hanyo-Denshi" => Some(format!("hdic-{}", gid.to_ascii_lowercase())),
            _ => None,
        };
        if let Some(kn) = cand
            && store.get(&kn).is_some()
        {
            return Some(kn);
        }
    }
    None
}

#[derive(Clone, Copy)]
enum UvsKind {
    Ivd,
    Svs,
}

struct PendingUvs {
    base: char,
    selector: char,
    kage_name: String,
    kind: UvsKind,
}

fn index_target(
    store: &MemoryGlyphStore,
    kage_name: &str,
    idx: usize,
    by_deref: &mut HashMap<String, usize>,
    by_body: &mut HashMap<String, usize>,
) -> (String, String) {
    let (deref_key, body) = deref_kage_alias(store, kage_name);
    by_deref.entry(deref_key.clone()).or_insert(idx);
    if !body.is_empty() {
        by_body.entry(body.clone()).or_insert(idx);
    }
    (deref_key, body)
}

pub(crate) fn collect_ex_only_targets(
    store: &MemoryGlyphStore,
    repertoire: &UnicodeCjkRepertoire,
    excluded_cps: &HashSet<char>,
    excluded_uvs: &HashSet<(char, char)>,
    svs: &[SvsEntry],
    ivd: &[IvdEntry],
) -> (Vec<GlyphTarget>, PanCjkCoverageSummary) {
    let mut summary = PanCjkCoverageSummary {
        unicode_cjk_ideographs_total: repertoire.ideographs.len(),
        unicode_aux_total: repertoire.aux.len(),
        svs_total: svs.len(),
        ivd_total: ivd.len(),
        ..Default::default()
    };

    let mut ex_targets: Vec<GlyphTarget> = Vec::new();
    let mut seen_cps: HashSet<char> = excluded_cps.clone();
    let mut seen_uvs: HashSet<(char, char)> = excluded_uvs.clone();
    let mut by_deref: HashMap<String, usize> = HashMap::new();
    let mut by_body: HashMap<String, usize> = HashMap::new();

    for &ch in &repertoire.ideographs {
        if excluded_cps.contains(&ch) {
            summary.unicode_cjk_ideographs_covered += 1;
            continue;
        }
        if !seen_cps.insert(ch) {
            summary.unicode_cjk_ideographs_covered += 1;
            continue;
        }
        if let Some(kn) = resolve_scalar_kage(store, ch) {
            let idx = ex_targets.len();
            index_target(store, &kn, idx, &mut by_deref, &mut by_body);
            ex_targets.push(GlyphTarget {
                post_name: format!("u{:04x}", ch as u32),
                kage_name: kn,
                provenance: "ex_cjk".to_string(),
                base_cps: vec![ch],
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
            summary.unicode_cjk_ideographs_covered += 1;
        } else {
            summary.unicode_cjk_ideographs_unresolved += 1;
        }
    }

    for &ch in &repertoire.aux {
        if excluded_cps.contains(&ch) {
            summary.unicode_aux_covered += 1;
            continue;
        }
        if !seen_cps.insert(ch) {
            summary.unicode_aux_covered += 1;
            continue;
        }
        if let Some(kn) = resolve_scalar_kage(store, ch) {
            let idx = ex_targets.len();
            index_target(store, &kn, idx, &mut by_deref, &mut by_body);
            ex_targets.push(GlyphTarget {
                post_name: format!("u{:04x}", ch as u32),
                kage_name: kn,
                provenance: "ex_aux".to_string(),
                base_cps: vec![ch],
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
            summary.unicode_aux_covered += 1;
        } else {
            summary.unicode_aux_unresolved += 1;
        }
    }

    summary.ex_scalar_glyphs = ex_targets.len();

    let mut attach_uvs = |base: char, selector: char, kn: &str, prov: &str| {
        if !seen_uvs.insert((base, selector)) {
            return;
        }
        let (deref_key, body) = deref_kage_alias(store, kn);
        let hit_idx = by_deref
            .get(&deref_key)
            .copied()
            .or_else(|| (!body.is_empty()).then(|| by_body.get(&body).copied()).flatten());
        if let Some(idx) = hit_idx {
            ex_targets[idx].ivs_pairs.push((base, selector));
            summary.ex_uvs_zero_gid_reused += 1;
        } else {
            let idx = ex_targets.len();
            by_deref.entry(deref_key).or_insert(idx);
            if !body.is_empty() {
                by_body.entry(body).or_insert(idx);
            }
            ex_targets.push(GlyphTarget {
                post_name: format!("u{:04x}_u{:04x}", base as u32, selector as u32),
                kage_name: kn.to_string(),
                provenance: prov.to_string(),
                base_cps: Vec::new(),
                ivs_pairs: vec![(base, selector)],
                ref_advance_width: 2048,
            });
            summary.ex_uvs_new_glyphs += 1;
        }
    };

    for e in ivd {
        if excluded_uvs.contains(&(e.base, e.selector)) {
            summary.ivd_covered += 1;
            for (col, _) in &e.collections {
                *summary.ivd_collections_covered.entry(col.clone()).or_insert(0) += 1;
            }
            continue;
        }
        if let Some(kn) = resolve_ivd_kage(store, e) {
            summary.ivd_covered += 1;
            for (col, _) in &e.collections {
                *summary.ivd_collections_covered.entry(col.clone()).or_insert(0) += 1;
            }
            attach_uvs(e.base, e.selector, &kn, "ivd_ex");
        } else {
            summary.ivd_unresolved += 1;
        }
    }

    for e in svs {
        if excluded_uvs.contains(&(e.base, e.selector)) {
            summary.svs_covered += 1;
            continue;
        }
        if let Some(kn) = resolve_svs_kage(store, e) {
            summary.svs_covered += 1;
            attach_uvs(e.base, e.selector, &kn, "svs_ex");
        } else {
            summary.svs_unresolved += 1;
        }
    }

    summary.total_otc_character_glyphs = ex_targets.len();
    (ex_targets, summary)
}

pub(crate) fn plan_pancjk_volumes(
    store: &MemoryGlyphStore,
    mj_targets: &mut Vec<GlyphTarget>,
    gj_pup_glyphs: usize,
    repertoire: &UnicodeCjkRepertoire,
    svs: &[SvsEntry],
    ivd: &[IvdEntry],
) -> (Vec<GlyphTarget>, PanCjkCoverageSummary) {
    let mut summary = PanCjkCoverageSummary {
        unicode_cjk_ideographs_total: repertoire.ideographs.len(),
        unicode_aux_total: repertoire.aux.len(),
        svs_total: svs.len(),
        ivd_total: ivd.len(),
        gj_pup_glyphs,
        ..Default::default()
    };

    let mut mj_cps: HashSet<char> = HashSet::with_capacity(mj_targets.len());
    let mut seen_uvs: HashSet<(char, char)> = HashSet::new();
    let mut mj_by_deref: HashMap<String, usize> = HashMap::with_capacity(mj_targets.len());
    let mut mj_by_body: HashMap<String, usize> = HashMap::with_capacity(mj_targets.len());

    for (idx, t) in mj_targets.iter().enumerate() {
        for &cp in &t.base_cps {
            mj_cps.insert(cp);
        }
        for &(b, s) in &t.ivs_pairs {
            seen_uvs.insert((b, s));
        }
        index_target(store, &t.kage_name, idx, &mut mj_by_deref, &mut mj_by_body);
    }

    let max_mj_targets = MAX_ENTRIES_PER_TTF.saturating_sub(MJ_VERT_HEADROOM);
    let mut overflow_or_ex_uvs: Vec<PendingUvs> = Vec::new();
    let mut queued_uvs: HashSet<(char, char)> = HashSet::new();

    for e in ivd {
        if seen_uvs.contains(&(e.base, e.selector)) {
            summary.ivd_covered += 1;
            for (col, _) in &e.collections {
                *summary.ivd_collections_covered.entry(col.clone()).or_insert(0) += 1;
            }
            continue;
        }
        let Some(kn) = resolve_ivd_kage(store, e) else {
            summary.ivd_unresolved += 1;
            continue;
        };
        summary.ivd_covered += 1;
        for (col, _) in &e.collections {
            *summary.ivd_collections_covered.entry(col.clone()).or_insert(0) += 1;
        }
        if !queued_uvs.insert((e.base, e.selector)) {
            continue;
        }
        if mj_cps.contains(&e.base) {
            let (deref_key, body) = deref_kage_alias(store, &kn);
            let hit_idx = mj_by_deref
                .get(&deref_key)
                .copied()
                .or_else(|| (!body.is_empty()).then(|| mj_by_body.get(&body).copied()).flatten());
            if let Some(idx) = hit_idx {
                mj_targets[idx].ivs_pairs.push((e.base, e.selector));
                seen_uvs.insert((e.base, e.selector));
                summary.mj_uvs_zero_gid_reused += 1;
            } else if mj_targets.len() < max_mj_targets {
                let idx = mj_targets.len();
                mj_by_deref.entry(deref_key).or_insert(idx);
                if !body.is_empty() {
                    mj_by_body.entry(body).or_insert(idx);
                }
                mj_targets.push(GlyphTarget {
                    post_name: format!("u{:04x}_u{:04x}", e.base as u32, e.selector as u32),
                    kage_name: kn,
                    provenance: "ivd_mj".to_string(),
                    base_cps: Vec::new(),
                    ivs_pairs: vec![(e.base, e.selector)],
                    ref_advance_width: 2048,
                });
                seen_uvs.insert((e.base, e.selector));
                summary.mj_uvs_new_glyphs += 1;
            } else {
                summary.mj_uvs_overflow_to_ex += 1;
                overflow_or_ex_uvs.push(PendingUvs {
                    base: e.base,
                    selector: e.selector,
                    kage_name: kn,
                    kind: UvsKind::Ivd,
                });
            }
        } else {
            overflow_or_ex_uvs.push(PendingUvs {
                base: e.base,
                selector: e.selector,
                kage_name: kn,
                kind: UvsKind::Ivd,
            });
        }
    }

    for e in svs {
        if seen_uvs.contains(&(e.base, e.selector)) {
            summary.svs_covered += 1;
            continue;
        }
        let Some(kn) = resolve_svs_kage(store, e) else {
            summary.svs_unresolved += 1;
            continue;
        };
        summary.svs_covered += 1;
        if !queued_uvs.insert((e.base, e.selector)) {
            continue;
        }
        if mj_cps.contains(&e.base) {
            let (deref_key, body) = deref_kage_alias(store, &kn);
            let hit_idx = mj_by_deref
                .get(&deref_key)
                .copied()
                .or_else(|| (!body.is_empty()).then(|| mj_by_body.get(&body).copied()).flatten());
            if let Some(idx) = hit_idx {
                mj_targets[idx].ivs_pairs.push((e.base, e.selector));
                seen_uvs.insert((e.base, e.selector));
                summary.mj_uvs_zero_gid_reused += 1;
            } else if mj_targets.len() < max_mj_targets {
                let idx = mj_targets.len();
                mj_by_deref.entry(deref_key).or_insert(idx);
                if !body.is_empty() {
                    mj_by_body.entry(body).or_insert(idx);
                }
                mj_targets.push(GlyphTarget {
                    post_name: format!("u{:04x}_u{:04x}", e.base as u32, e.selector as u32),
                    kage_name: kn,
                    provenance: "svs_mj".to_string(),
                    base_cps: Vec::new(),
                    ivs_pairs: vec![(e.base, e.selector)],
                    ref_advance_width: 2048,
                });
                seen_uvs.insert((e.base, e.selector));
                summary.mj_uvs_new_glyphs += 1;
            } else {
                summary.mj_uvs_overflow_to_ex += 1;
                overflow_or_ex_uvs.push(PendingUvs {
                    base: e.base,
                    selector: e.selector,
                    kage_name: kn,
                    kind: UvsKind::Svs,
                });
            }
        } else {
            overflow_or_ex_uvs.push(PendingUvs {
                base: e.base,
                selector: e.selector,
                kage_name: kn,
                kind: UvsKind::Svs,
            });
        }
    }

    summary.mj_glyphs = mj_targets.len();

    let mut ex_targets: Vec<GlyphTarget> = Vec::new();
    let mut seen_ex_cps: HashSet<char> = mj_cps;
    let mut ex_by_deref: HashMap<String, usize> = HashMap::new();
    let mut ex_by_body: HashMap<String, usize> = HashMap::new();

    for &ch in &repertoire.ideographs {
        if !seen_ex_cps.insert(ch) {
            summary.unicode_cjk_ideographs_covered += 1;
            continue;
        }
        if let Some(kn) = resolve_scalar_kage(store, ch) {
            let idx = ex_targets.len();
            index_target(store, &kn, idx, &mut ex_by_deref, &mut ex_by_body);
            ex_targets.push(GlyphTarget {
                post_name: format!("u{:04x}", ch as u32),
                kage_name: kn,
                provenance: "ex_cjk".to_string(),
                base_cps: vec![ch],
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
            summary.unicode_cjk_ideographs_covered += 1;
        } else {
            summary.unicode_cjk_ideographs_unresolved += 1;
        }
    }

    for &ch in &repertoire.aux {
        if !seen_ex_cps.insert(ch) {
            summary.unicode_aux_covered += 1;
            continue;
        }
        if let Some(kn) = resolve_scalar_kage(store, ch) {
            let idx = ex_targets.len();
            index_target(store, &kn, idx, &mut ex_by_deref, &mut ex_by_body);
            ex_targets.push(GlyphTarget {
                post_name: format!("u{:04x}", ch as u32),
                kage_name: kn,
                provenance: "ex_aux".to_string(),
                base_cps: vec![ch],
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
            summary.unicode_aux_covered += 1;
        } else {
            summary.unicode_aux_unresolved += 1;
        }
    }

    summary.ex_scalar_glyphs = ex_targets.len();

    for pending in overflow_or_ex_uvs {
        if !seen_uvs.insert((pending.base, pending.selector)) {
            continue;
        }
        let (deref_key, body) = deref_kage_alias(store, &pending.kage_name);
        let hit_idx = ex_by_deref
            .get(&deref_key)
            .copied()
            .or_else(|| (!body.is_empty()).then(|| ex_by_body.get(&body).copied()).flatten());
        if let Some(idx) = hit_idx {
            ex_targets[idx].ivs_pairs.push((pending.base, pending.selector));
            summary.ex_uvs_zero_gid_reused += 1;
        } else {
            let idx = ex_targets.len();
            ex_by_deref.entry(deref_key).or_insert(idx);
            if !body.is_empty() {
                ex_by_body.entry(body).or_insert(idx);
            }
            let prov = match pending.kind {
                UvsKind::Ivd => "ivd_ex",
                UvsKind::Svs => "svs_ex",
            };
            ex_targets.push(GlyphTarget {
                post_name: format!("u{:04x}_u{:04x}", pending.base as u32, pending.selector as u32),
                kage_name: pending.kage_name,
                provenance: prov.to_string(),
                base_cps: Vec::new(),
                ivs_pairs: vec![(pending.base, pending.selector)],
                ref_advance_width: 2048,
            });
            summary.ex_uvs_new_glyphs += 1;
        }
    }

    summary.total_otc_character_glyphs = mj_targets.len() + gj_pup_glyphs + ex_targets.len();
    (ex_targets, summary)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_unicode_ranges_compat_aux_svs_and_ivd() {
        let ucd = "\
31C0;CJK STROKE T;So;0;ON;;;;;N;;;;;
3400;<CJK Ideograph Extension A, First>;Lo;0;L;;;;;N;;;;;
3401;<CJK Ideograph Extension A, Last>;Lo;0;L;;;;;N;;;;;
4E00;<CJK Ideograph, First>;Lo;0;L;;;;;N;;;;;
4E01;<CJK Ideograph, Last>;Lo;0;L;;;;;N;;;;;
F900;CJK COMPATIBILITY IDEOGRAPH-F900;Lo;0;L;8C48;;;;N;;;;;
1B001;HIRAGANA LETTER ARCHAIC YE;Lo;0;L;;;;;N;;;;;
323B0;<CJK Ideograph Extension J, First>;Lo;0;L;;;;;N;;;;;
323B1;<CJK Ideograph Extension J, Last>;Lo;0;L;;;;;N;;;;;
";
        let rep = parse_unicode_cjk_and_aux(ucd).unwrap();
        assert_eq!(
            rep.ideographs,
            vec!['\u{3400}', '\u{3401}', '\u{4E00}', '\u{4E01}', '\u{F900}', '\u{323B0}', '\u{323B1}']
        );
        assert_eq!(rep.aux, vec!['\u{31C0}', '\u{1B001}']);

        let svs = parse_cjk_svs(
            "# comment\n8C48 FE00; CJK COMPATIBILITY IDEOGRAPH-F900; # 豈\n20000 FE00; CJK COMPATIBILITY IDEOGRAPH-2F800;\n",
        );
        assert_eq!(svs.len(), 2);
        assert_eq!(svs[0].base, '\u{8C48}');
        assert_eq!(svs[0].selector, '\u{FE00}');
        assert_eq!(svs[0].compat_cp, '\u{F900}');

        let ivd = parse_ivd_sequences(
            "4E00 E0100; Moji_Joho; MJ000001\n4E00 E0100; Hanyo-Denshi; KS0001\n323B0 E0100; KRName; K0001\n",
        );
        assert_eq!(ivd.len(), 2);
        assert_eq!(ivd[0].collections.len(), 2);
        assert_eq!(ivd[1].base, '\u{323B0}');
    }

    #[test]
    fn planner_shares_zero_gid_mj_bodies_and_routes_ex_colocated() {
        let mut store = MemoryGlyphStore::new();
        let body_one = "1:0:0:20:100:180:100";
        let body_var = "1:0:0:20:90:180:90$1:0:2:100:20:100:180";
        let body_extj = "1:0:2:40:20:40:180$1:0:0:40:20:160:20";
        store.insert("jmj-000001", body_one);
        // Existing MJ base u4e00 receives:
        // - u4e00-uE0100 already in MJ (preserved)
        // - u4e00-uE0101 alias to jmj-000001 -> 0-GID reuse!
        // - u4e00-uE0102 distinct body -> new GID in MJ!
        // - SVS u4e00-uFE00 distinct via compat uf900 matching body_one -> 0-GID reuse!
        store.insert("u4e00-ue0101", "99:0:0:0:0:200:200:jmj-000001");
        store.insert("u4e00-ue0102", body_var);
        store.insert("uf900", body_one);
        // EX scalar Ext J u323b0 + EX-base IVS sharing or adding glyph cleanly
        store.insert("u323b0-j", body_extj);
        store.insert("u323b0-ue0100", body_var);
        store.insert("u31c0", "1:0:0:30:100:170:100");

        let mut mj_targets = vec![GlyphTarget {
            post_name: "mj000001".into(),
            kage_name: "jmj-000001".into(),
            provenance: "post_jmj".into(),
            base_cps: vec!['\u{4E00}'],
            ivs_pairs: vec![('\u{4E00}', '\u{E0100}')],
            ref_advance_width: 2048,
        }];
        let rep = UnicodeCjkRepertoire {
            ideographs: vec!['\u{4E00}', '\u{F900}', '\u{323B0}'],
            aux: vec!['\u{31C0}'],
        };
        let svs = vec![SvsEntry {
            base: '\u{4E00}',
            selector: '\u{FE00}',
            compat_cp: '\u{F900}',
        }];
        let ivd = vec![
            IvdEntry {
                base: '\u{4E00}',
                selector: '\u{E0100}',
                collections: vec![("Moji_Joho".into(), "MJ000001".into())],
            },
            IvdEntry {
                base: '\u{4E00}',
                selector: '\u{E0101}',
                collections: vec![("Adobe-Japan1".into(), "CID+1".into())],
            },
            IvdEntry {
                base: '\u{4E00}',
                selector: '\u{E0102}',
                collections: vec![("Hanyo-Denshi".into(), "HD1".into())],
            },
            IvdEntry {
                base: '\u{323B0}',
                selector: '\u{E0100}',
                collections: vec![("CAAPH".into(), "C1".into())],
            },
        ];

        let (ex_targets, summary) =
            plan_pancjk_volumes(&store, &mut mj_targets, 5, &rep, &svs, &ivd);

        assert_eq!(summary.unicode_cjk_ideographs_covered, 3);
        assert_eq!(summary.unicode_aux_covered, 1);
        assert_eq!(summary.svs_covered, 1);
        assert_eq!(summary.ivd_covered, 4);
        assert_eq!(summary.mj_uvs_zero_gid_reused, 2); // u4e00-uE0101 + SVS u4e00-uFE00
        assert_eq!(summary.mj_uvs_new_glyphs, 1); // u4e00-uE0102
        assert_eq!(mj_targets.len(), 2);
        assert_eq!(mj_targets[0].ivs_pairs.len(), 3); // original E0100 + E0101 + FE00
        assert_eq!(mj_targets[1].ivs_pairs, vec![('\u{4E00}', '\u{E0102}')]);

        // EX holds f900, 323b0, 31c0 + EX-base IVS (323b0, E0100)
        assert_eq!(ex_targets.len(), 4);
        assert_eq!(summary.ex_scalar_glyphs, 3);
        assert_eq!(summary.ex_uvs_new_glyphs, 1);
        assert_eq!(summary.gj_pup_glyphs, 5);
        assert_eq!(summary.total_otc_character_glyphs, 2 + 5 + 4);
    }
}

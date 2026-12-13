use std::fs::File;
use std::io::{BufReader, BufWriter};
use std::path::Path;

use moji_glyph_io::{
    GlyphFeatures, GlyphWikiDataset, extract_features_from_ink, is_non_empty_kage,
};
use moji_kage_engine::{StyleParams, raster::rasterize_doc_glyph as rasterize_glyph};
use moji_kage_format::doc::{parse_kage_lossy, resolve_glyph};
use moji_kage_format::{GlyphStore as ComponentStore, MemoryGlyphStore as MemoryComponentStore};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum GlyphCategory {
    WholeKanji,
    Kana,
    Hentaigana,
    Component(String),
    GjExisting,
    MjExisting,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IndexEntry {
    pub name: String,
    pub category: GlyphCategory,
    pub kage: String,
    pub stroke_count: u16,
    pub ink_ratio: f32,
    pub descriptor_64: Vec<i8>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub neural_emb: Option<Vec<f32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub neural_emb_i8: Option<Vec<i8>>,
}

pub fn quantize_unit_emb(emb: &[f32]) -> Vec<i8> {
    emb.iter()
        .map(|&v| (v * 127.0).round().clamp(-127.0, 127.0) as i8)
        .collect()
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct GlyphIndex {
    pub entries: Vec<IndexEntry>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IndexSearchHit {
    pub index: usize,
    pub name: String,
    pub category: GlyphCategory,
    pub kage: String,
    pub score: f32,
}

pub fn compute_descriptor_64(feat: &GlyphFeatures) -> Vec<i8> {
    let s = feat.size as usize;
    let cell = (s / 4).max(1);
    let mut vec64 = Vec::with_capacity(64);

    // 4x4 grid x 4 channels: [ink_mean, orient_x_mean, orient_y_mean, sdf_inside_mean]
    for cy in 0..4 {
        for cx in 0..4 {
            let mut sum_ink = 0.0f32;
            let mut sum_ox = 0.0f32;
            let mut sum_oy = 0.0f32;
            let mut sum_sdf = 0.0f32;
            let mut cnt = 0.0f32;
            for y in (cy * cell)..((cy + 1) * cell).min(s) {
                for x in (cx * cell)..((cx + 1) * cell).min(s) {
                    let idx = y * s + x;
                    sum_ink += feat.ink[idx];
                    sum_ox += feat.orient_x[idx];
                    sum_oy += feat.orient_y[idx];
                    sum_sdf += (-feat.sdf[idx]).max(0.0);
                    cnt += 1.0;
                }
            }
            let c = cnt.max(1.0);
            vec64.push(sum_ink / c);
            vec64.push(sum_ox / c * 1.5);
            vec64.push(sum_oy / c * 1.5);
            vec64.push(sum_sdf / c * 1.2);
        }
    }

    let norm = vec64.iter().map(|v| v * v).sum::<f32>().sqrt().max(1e-5);
    vec64
        .into_iter()
        .map(|v| ((v / norm) * 127.0).round().clamp(-127.0, 127.0) as i8)
        .collect()
}

pub fn classify_glyphwiki_name(name: &str) -> Option<(GlyphCategory, u8)> {
    // Priority: 0 = highest (positional components & 4-hex radicals), 1 = kana/BMP kanji, 2.. = variants/Ext-A..F
    // Skip noisy user sandbox / bulk mirror prefixes by default
    const SKIP_PREFIXES: &[&str] = &[
        "lp_",
        "simch-",
        "wiriamu_",
        "hkcs_",
        "zihai-",
        "unstable-",
        "hs_",
        "ebag_",
        "sawn-",
        "fetche_",
        "bsp_",
        "hdic_",
        "hdic-",
        "sat_",
        "ka-",
        "akr-",
        "cangjie_",
        "a77uyh_",
        "abcabc_",
        "abyterus_",
    ];
    if SKIP_PREFIXES.iter().any(|p| name.starts_with(p)) {
        return None;
    }

    let base = name.split('-').next().unwrap_or(name);

    // Positional/structural components: e.g. u6728-01 .. u6728-10 (checked before codepoint ranges)
    if let Some((_b, suffix)) = name.rsplit_once('-') {
        if matches!(
            suffix,
            "01" | "02" | "03" | "04" | "05" | "06" | "07" | "08" | "09" | "10"
        ) {
            let prio = if name.starts_with('u') { 0 } else { 1 };
            return Some((GlyphCategory::Component(format!("-{suffix}")), prio));
        }
    }

    // Real 4-hex radicals ONLY (u2e80..u2fdf, excluding u2ff* IDC and 5-hex Ext-F/Compat Supp)
    if base.len() == 5
        && (base.starts_with("u2e") || base.starts_with("u2f"))
        && !base.starts_with("u2ff")
    {
        return Some((GlyphCategory::Component("-rad".into()), 0));
    }

    if base.len() == 6 && (base.starts_with("u1b0") || base.starts_with("u1b1")) {
        return Some((GlyphCategory::Hentaigana, 1));
    }
    if base.len() == 5
        && (base.starts_with("u304")
            || base.starts_with("u305")
            || base.starts_with("u306")
            || base.starts_with("u307")
            || base.starts_with("u308")
            || base.starts_with("u309")
            || base.starts_with("u30a")
            || base.starts_with("u30b")
            || base.starts_with("u30c")
            || base.starts_with("u30d")
            || base.starts_with("u30e")
            || base.starts_with("u30f"))
    {
        return Some((GlyphCategory::Kana, 1));
    }

    let is_bmp_4_9 = base.len() == 5 && matches!(base.as_bytes().get(1), Some(b'4'..=b'9'));

    // Bare BMP Kanji (u4e00..u9fff)
    if !name.contains('-') && is_bmp_4_9 {
        return Some((GlyphCategory::WholeKanji, 1));
    }

    // Bare CJK Ext-A (u3400..u4dbf; kana u304..u30f already returned above)
    if !name.contains('-') && base.len() == 5 && base.starts_with("u3") {
        return Some((GlyphCategory::WholeKanji, 1));
    }

    if name.starts_with("jgj-") {
        return Some((GlyphCategory::GjExisting, 1));
    }

    // BMP -j / -jv variants
    if let Some((_b, suffix)) = name.rsplit_once('-') {
        if is_bmp_4_9 && matches!(suffix, "j" | "jv") {
            return Some((GlyphCategory::WholeKanji, 2));
        }
    }

    if name.starts_with("jmj-") {
        return Some((GlyphCategory::MjExisting, 2));
    }

    if name.starts_with("koseki-") || name.starts_with("juki-") || name.starts_with("toki-") {
        return Some((GlyphCategory::WholeKanji, 2));
    }

    if name.starts_with("u2ff") {
        return Some((GlyphCategory::WholeKanji, 3));
    }

    // Other BMP kanji variants (-jr, -g, -k, -s, -var-*, Ext-A variants) and 5-hex Ext-B..G
    let is_ext_a_base = base.len() == 5
        && base.starts_with("u3")
        && matches!(base.as_bytes().get(2), Some(b'4'..=b'f'));
    if is_bmp_4_9 || is_ext_a_base {
        return Some((GlyphCategory::WholeKanji, 3));
    }
    if base.len() == 6
        && ((base.starts_with("u2")
            && matches!(base.as_bytes().get(2), Some(b'0'..=b'9' | b'a'..=b'f')))
            || base.starts_with("u3"))
    {
        return Some((GlyphCategory::WholeKanji, 3));
    }

    None
}

fn score_entry_pair(q64_f: &[f32], query_neural: &[f32], e: &IndexEntry) -> (f32, f32) {
    let mut dot = 0.0f32;
    for (a, &b) in q64_f.iter().zip(e.descriptor_64.iter()) {
        dot += a * (b as f32);
    }
    let cos64 = dot / (127.0 * 127.0);
    let blended = if let Some(qi8) = &e.neural_emb_i8 {
        if qi8.len() == query_neural.len() {
            let ndot: f32 = query_neural
                .iter()
                .zip(qi8.iter())
                .map(|(&x, &y)| x * (y as f32 / 127.0))
                .sum();
            0.72 * cos64 + 0.28 * ndot
        } else {
            cos64
        }
    } else if let Some(en) = &e.neural_emb {
        if en.len() == query_neural.len() {
            let ndot: f32 = query_neural.iter().zip(en.iter()).map(|(x, y)| x * y).sum();
            0.72 * cos64 + 0.28 * ndot
        } else {
            cos64
        }
    } else {
        cos64
    };
    (cos64, blended)
}

fn score_entry_sim(q64_f: &[f32], query_neural: Option<&[f32]>, e: &IndexEntry) -> f32 {
    match query_neural {
        Some(qn) => score_entry_pair(q64_f, qn, e).1,
        None => {
            let mut dot = 0.0f32;
            for (a, &b) in q64_f.iter().zip(e.descriptor_64.iter()) {
                dot += a * (b as f32);
            }
            dot / (127.0 * 127.0)
        }
    }
}

fn select_top_k(scored: &mut Vec<(usize, f32)>, top_k: usize) {
    if top_k == 0 {
        scored.clear();
        return;
    }
    let cmp_desc = |a: &(usize, f32), b: &(usize, f32)| {
        b.1.partial_cmp(&a.1)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.0.cmp(&b.0))
    };
    if scored.len() > top_k {
        scored.select_nth_unstable_by(top_k - 1, cmp_desc);
        scored.truncate(top_k);
    }
    scored.sort_by(cmp_desc);
}

pub fn merge_approved_into_dataset(
    gw: &mut GlyphWikiDataset,
    approved: &[(String, String)],
) -> usize {
    let mut existing: std::collections::HashSet<String> = gw.names.iter().cloned().collect();
    let mut merged = 0usize;
    for (name, kage) in approved {
        if !is_non_empty_kage(kage) {
            continue;
        }
        let clean_name = name.trim().to_string();
        if clean_name.is_empty() {
            continue;
        }
        gw.store.insert(clean_name.clone(), kage.trim().to_string());
        if existing.insert(clean_name.clone()) {
            gw.names.push(clean_name);
        }
        merged += 1;
    }
    merged
}

fn canonical_unwrapped_kage(kage: &str, gw: &GlyphWikiDataset) -> String {
    let mut cur = kage.trim();
    let mut seen = std::collections::HashSet::new();
    for _ in 0..4 {
        if cur.contains('$') {
            break;
        }
        let mut parts = cur.split(':');
        if matches!(
            (
                parts.next(),
                parts.next(),
                parts.next(),
                parts.next(),
                parts.next(),
                parts.next(),
                parts.next(),
                parts.next(),
                parts.next()
            ),
            (
                Some("99"),
                Some("0"),
                Some("0"),
                Some("0"),
                Some("0"),
                Some("200"),
                Some("200"),
                Some(_),
                None
            )
        ) && let Some(target_name) = cur.split(':').nth(7).map(str::trim)
            && !target_name.is_empty()
            && seen.insert(target_name.to_string())
            && let Some(next_kage) = gw.lookup(target_name)
            && is_non_empty_kage(next_kage)
        {
            cur = next_kage.trim();
            continue;
        }
        break;
    }
    cur.to_string()
}

impl GlyphIndex {
    pub fn build_from_dataset(
        gw: &GlyphWikiDataset,
        max_entries: Option<usize>,
        include_all: bool,
    ) -> Self {
        let mut raw_candidates: Vec<(u8, &String, GlyphCategory)> = Vec::new();
        for name in &gw.names {
            let Some(kage) = gw.lookup(name) else {
                continue;
            };
            if !is_non_empty_kage(kage) {
                continue;
            }
            if let Some((cat, prio)) = classify_glyphwiki_name(name) {
                raw_candidates.push((prio, name, cat));
            } else if include_all {
                raw_candidates.push((9, name, GlyphCategory::WholeKanji));
            }
        }
        raw_candidates.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(b.1)));

        let mut seen_kage: std::collections::HashSet<(u8, String)> =
            std::collections::HashSet::with_capacity(raw_candidates.len().min(260_000));
        let mut candidates: Vec<(u8, &String, GlyphCategory)> = Vec::new();
        for (prio, name, cat) in raw_candidates {
            if let Some(kage) = gw.lookup(name) {
                let bucket = u8::from(matches!(cat, GlyphCategory::Component(_)));
                let canon = canonical_unwrapped_kage(kage, gw);
                if !seen_kage.insert((bucket, canon)) && prio >= 2 {
                    continue;
                }
            }
            candidates.push((prio, name, cat));
            if max_entries.is_some_and(|limit| candidates.len() >= limit) {
                break;
            }
        }

        let params = StyleParams::mincho();
        let entries: Vec<IndexEntry> = candidates
            .into_par_iter()
            .filter_map(|(_, name, category)| {
                let kage = gw.lookup(name)?.to_string();
                let (parsed, _) = parse_kage_lossy(&kage);
                let expanded = resolve_glyph(&parsed, &gw.store, 12);
                if expanded.is_empty() {
                    return None;
                }
                let mask = rasterize_glyph(&parsed, &gw.store, params, 64);
                let feat = extract_features_from_ink(&mask, 64);
                if feat.ink_ratio < 0.005 {
                    return None;
                }
                let descriptor_64 = compute_descriptor_64(&feat);
                Some(IndexEntry {
                    name: name.clone(),
                    category,
                    kage,
                    stroke_count: expanded.len() as u16,
                    ink_ratio: feat.ink_ratio,
                    descriptor_64,
                    neural_emb: None,
                    neural_emb_i8: None,
                })
            })
            .collect();

        Self { entries }
    }

    pub fn search_by_features(
        &self,
        feat_64: &GlyphFeatures,
        query_neural: Option<&[f32]>,
        top_k: usize,
        components_only: bool,
    ) -> Vec<IndexSearchHit> {
        let q64 = compute_descriptor_64(feat_64);
        let q64_f: Vec<f32> = q64.iter().map(|&v| v as f32).collect();

        let mut scored: Vec<(usize, f32)> = self
            .entries
            .par_iter()
            .enumerate()
            .filter(|(_, e)| {
                if components_only {
                    matches!(
                        e.category,
                        GlyphCategory::Component(_) | GlyphCategory::WholeKanji
                    ) && !matches!(e.category, GlyphCategory::GjExisting)
                } else {
                    true
                }
            })
            .map(|(idx, e)| {
                let sim = score_entry_sim(&q64_f, query_neural, e);
                // Slight positional priority bonus when searching components
                let bonus = if components_only && matches!(e.category, GlyphCategory::Component(_))
                {
                    0.04
                } else {
                    0.0
                };
                (idx, sim + bonus)
            })
            .collect();

        select_top_k(&mut scored, top_k);
        scored
            .into_iter()
            .map(|(idx, score)| {
                let e = &self.entries[idx];
                IndexSearchHit {
                    index: idx,
                    name: e.name.clone(),
                    category: e.category.clone(),
                    kage: e.kage.clone(),
                    score,
                }
            })
            .collect()
    }

    pub fn search_union_by_features(
        &self,
        feat_64: &GlyphFeatures,
        query_neural: Option<&[f32]>,
        top_k_raw: usize,
        top_k_neural: usize,
    ) -> Vec<IndexSearchHit> {
        let Some(qn) = query_neural else {
            return self.search_by_features(feat_64, None, top_k_raw, false);
        };
        let q64 = compute_descriptor_64(feat_64);
        let q64_f: Vec<f32> = q64.iter().map(|&v| v as f32).collect();

        let pairs: Vec<(usize, f32, f32)> = self
            .entries
            .par_iter()
            .enumerate()
            .map(|(idx, e)| {
                let (raw, blended) = score_entry_pair(&q64_f, qn, e);
                (idx, raw, blended)
            })
            .collect();

        let mut raw_scores: Vec<(usize, f32)> =
            pairs.iter().map(|&(idx, raw, _)| (idx, raw)).collect();
        let mut neural_scores: Vec<(usize, f32)> = pairs
            .iter()
            .map(|&(idx, _, blended)| (idx, blended))
            .collect();
        select_top_k(&mut raw_scores, top_k_raw);
        select_top_k(&mut neural_scores, top_k_neural);

        let mut seen = std::collections::HashSet::with_capacity(top_k_raw + top_k_neural);
        let mut out = Vec::with_capacity(top_k_raw + top_k_neural);
        for (idx, score) in raw_scores.into_iter().chain(neural_scores) {
            if seen.insert(idx) {
                let e = &self.entries[idx];
                out.push(IndexSearchHit {
                    index: idx,
                    name: e.name.clone(),
                    category: e.category.clone(),
                    kage: e.kage.clone(),
                    score,
                });
            }
        }
        out
    }

    pub fn search_positional_components(
        &self,
        feat_64: &GlyphFeatures,
        query_neural: Option<&[f32]>,
        top_k: usize,
    ) -> Vec<IndexSearchHit> {
        let q64 = compute_descriptor_64(feat_64);
        let q64_f: Vec<f32> = q64.iter().map(|&v| v as f32).collect();

        let mut scored: Vec<(usize, f32)> = self
            .entries
            .par_iter()
            .enumerate()
            .filter(|(_, e)| matches!(&e.category, GlyphCategory::Component(tag) if tag != "-rad"))
            .map(|(idx, e)| (idx, score_entry_sim(&q64_f, query_neural, e)))
            .collect();

        select_top_k(&mut scored, top_k);
        scored
            .into_iter()
            .map(|(idx, score)| {
                let e = &self.entries[idx];
                IndexSearchHit {
                    index: idx,
                    name: e.name.clone(),
                    category: e.category.clone(),
                    kage: e.kage.clone(),
                    score,
                }
            })
            .collect()
    }

    pub fn search_full_components(
        &self,
        feat_64: &GlyphFeatures,
        query_neural: Option<&[f32]>,
        top_k: usize,
    ) -> Vec<IndexSearchHit> {
        let q64 = compute_descriptor_64(feat_64);
        let q64_f: Vec<f32> = q64.iter().map(|&v| v as f32).collect();

        let mut scored: Vec<(usize, f32)> = self
            .entries
            .par_iter()
            .enumerate()
            .filter(|(_, e)| {
                (matches!(e.category, GlyphCategory::WholeKanji) && e.stroke_count <= 18)
                    || matches!(&e.category, GlyphCategory::Component(tag) if tag == "-rad")
            })
            .map(|(idx, e)| {
                let sim = score_entry_sim(&q64_f, query_neural, e);
                let bonus = if matches!(&e.category, GlyphCategory::Component(tag) if tag == "-rad")
                {
                    0.03
                } else {
                    0.0
                };
                (idx, sim + bonus)
            })
            .collect();

        select_top_k(&mut scored, top_k);
        scored
            .into_iter()
            .map(|(idx, score)| {
                let e = &self.entries[idx];
                IndexSearchHit {
                    index: idx,
                    name: e.name.clone(),
                    category: e.category.clone(),
                    kage: e.kage.clone(),
                    score,
                }
            })
            .collect()
    }

    pub fn search_by_name(&self, query: &str, limit: usize) -> Vec<&IndexEntry> {
        let q = query.trim().to_lowercase();
        let mut exact = Vec::new();
        let mut prefix = Vec::new();
        let mut contains = Vec::new();
        for e in &self.entries {
            let nl = e.name.to_lowercase();
            if nl == q {
                exact.push(e);
            } else if nl.starts_with(&q) {
                prefix.push(e);
            } else if nl.contains(&q) {
                contains.push(e);
            }
            if exact.len() + prefix.len() >= limit * 2 {
                break;
            }
        }
        exact.extend(prefix);
        exact.extend(contains);
        exact.truncate(limit);
        exact
    }

    pub fn populate_component_store(&self, store: &mut MemoryComponentStore) {
        for e in &self.entries {
            if store.get(&e.name).is_none() {
                store.insert(e.name.clone(), e.kage.clone());
            }
        }
    }

    pub fn save_to_file(&self, path: &Path) -> Result<(), std::io::Error> {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)?;
        }
        let f = File::create(path)?;
        let writer = BufWriter::new(f);
        serde_json::to_writer(writer, self)
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::Other, e))
    }

    pub fn load_from_file(path: &Path) -> Result<Self, std::io::Error> {
        let f = File::open(path)?;
        let reader = BufReader::new(f);
        serde_json::from_reader(reader)
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::parse_glyphwiki_reader;

    #[test]
    fn build_from_dataset_deduplicates_unwrapped_aliases() {
        let dump = "\
name | related | data
-----+---------+-----
u5341 | u5341 | 1:0:0:20:100:180:100$1:0:0:100:20:100:180
koseki-000100 | u5341 | 99:0:0:0:0:200:200:u5341
u5341-01 | u5341 | 99:0:0:0:0:200:200:u5341
juki-0001 | u5341 | 1:0:0:24:100:176:100$1:0:0:100:24:100:176
";
        let ds = parse_glyphwiki_reader(dump.as_bytes()).unwrap();
        let idx = GlyphIndex::build_from_dataset(&ds, None, false);
        let names: Vec<&str> = idx.entries.iter().map(|e| e.name.as_str()).collect();
        assert!(names.contains(&"u5341"), "names={names:?}");
        assert!(names.contains(&"juki-0001"), "names={names:?}");
        assert!(
            names.contains(&"u5341-01"),
            "component bucket should stay distinct: {names:?}"
        );
        assert!(
            !names.contains(&"koseki-000100"),
            "identical unwrapped whole-kanji alias should be deduplicated: {names:?}"
        );
    }
}

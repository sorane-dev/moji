use std::fs::File;
use std::io::{BufReader, BufWriter};
use std::path::Path;

use moji_glyph_io::{extract_features_from_ink, is_non_empty_kage, GlyphFeatures, GlyphWikiDataset};
use moji_kage::{
    parse_kage_lossy, rasterize_glyph, resolve_glyph, ComponentStore, MemoryComponentStore,
    StyleParams,
};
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
    pub neural_emb: Option<Vec<f32>>,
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
    // Priority: 0 = highest (components/kana/canonical kanji), higher = lower priority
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

    if name.starts_with("jgj-") {
        return Some((GlyphCategory::GjExisting, 2));
    }
    if name.starts_with("jmj-") {
        return Some((GlyphCategory::MjExisting, 3));
    }
    if name.starts_with("u1b0") || name.starts_with("u1b1") {
        return Some((GlyphCategory::Hentaigana, 1));
    }
    if name.starts_with("u304")
        || name.starts_with("u305")
        || name.starts_with("u306")
        || name.starts_with("u307")
        || name.starts_with("u308")
        || name.starts_with("u309")
        || name.starts_with("u30a")
        || name.starts_with("u30b")
        || name.starts_with("u30c")
        || name.starts_with("u30d")
        || name.starts_with("u30e")
        || name.starts_with("u30f")
    {
        return Some((GlyphCategory::Kana, 1));
    }

    // Positional/structural components: e.g. u6728-01 .. u6728-09, u2e80..u2fdf, cdp-*
    if let Some((_base, suffix)) = name.rsplit_once('-') {
        if matches!(
            suffix,
            "01" | "02" | "03" | "04" | "05" | "06" | "07" | "08" | "09" | "10"
        ) {
            return Some((GlyphCategory::Component(format!("-{suffix}")), 0));
        }
        if matches!(suffix, "j" | "jv" | "jr" | "g") && name.starts_with('u') {
            return Some((GlyphCategory::WholeKanji, 1));
        }
    }

    if name.starts_with("u2e") || name.starts_with("u2f") && !name.starts_with("u2ff") {
        return Some((GlyphCategory::Component("-rad".into()), 0));
    }

    if name.starts_with("u4")
        || name.starts_with("u5")
        || name.starts_with("u6")
        || name.starts_with("u7")
        || name.starts_with("u8")
        || name.starts_with("u9")
        || name.starts_with("u34")
        || name.starts_with("u35")
        || name.starts_with("u36")
        || name.starts_with("u37")
        || name.starts_with("u38")
        || name.starts_with("u39")
        || name.starts_with("u20")
        || name.starts_with("u21")
        || name.starts_with("u22")
        || name.starts_with("u2ff")
    {
        return Some((GlyphCategory::WholeKanji, 2));
    }

    if name.starts_with("koseki-") || name.starts_with("juki-") || name.starts_with("toki-") {
        return Some((GlyphCategory::WholeKanji, 4));
    }

    None
}

impl GlyphIndex {
    pub fn build_from_dataset(
        gw: &GlyphWikiDataset,
        max_entries: Option<usize>,
        include_all: bool,
    ) -> Self {
        let mut candidates: Vec<(u8, &String, GlyphCategory)> = Vec::new();
        for name in &gw.names {
            let Some(kage) = gw.lookup(name) else {
                continue;
            };
            if !is_non_empty_kage(kage) {
                continue;
            }
            if let Some((cat, prio)) = classify_glyphwiki_name(name) {
                candidates.push((prio, name, cat));
            } else if include_all {
                candidates.push((9, name, GlyphCategory::WholeKanji));
            }
        }
        candidates.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(b.1)));
        if let Some(limit) = max_entries {
            candidates.truncate(limit);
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
                    matches!(e.category, GlyphCategory::Component(_) | GlyphCategory::WholeKanji)
                        && !matches!(e.category, GlyphCategory::GjExisting)
                } else {
                    true
                }
            })
            .map(|(idx, e)| {
                let mut dot = 0.0f32;
                for (a, &b) in q64_f.iter().zip(e.descriptor_64.iter()) {
                    dot += a * (b as f32);
                }
                let cos64 = dot / (127.0 * 127.0);
                let sim = match (query_neural, &e.neural_emb) {
                    (Some(qn), Some(en)) if qn.len() == en.len() => {
                        let ndot: f32 = qn.iter().zip(en.iter()).map(|(x, y)| x * y).sum();
                        0.45 * cos64 + 0.55 * ndot
                    }
                    _ => cos64,
                };
                // Slight positional priority bonus when searching components
                let bonus = if components_only && matches!(e.category, GlyphCategory::Component(_)) {
                    0.04
                } else {
                    0.0
                };
                (idx, sim + bonus)
            })
            .collect();

        scored.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
        scored.truncate(top_k);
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

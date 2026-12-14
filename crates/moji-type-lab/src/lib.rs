//! Character structure, optical measurements and neural drafting shared by the CLI and browser.
pub mod calibration;
pub mod contact;
pub mod draft;
pub mod features;
pub mod feedback;
pub mod layout;
pub mod measure;
pub mod model;
pub mod nib;
pub mod profile;
pub mod proof;
pub mod rhythm;
pub mod screen;
mod spacing;
#[cfg(target_arch = "wasm32")]
mod web;
use moji_kage_format::{ExpandResult, GlyphStore, MemoryGlyphStore, expand_kage, parse_kage};
use std::collections::BTreeMap;

pub type Dictionary = BTreeMap<String, String>;

pub fn store(dict: &Dictionary) -> MemoryGlyphStore {
    let mut db = MemoryGlyphStore::new();
    db.ignore_version = false;
    for (key, value) in dict {
        db.insert(key, value);
    }
    db
}

pub fn jp_name(db: &impl GlyphStore, ch: char) -> Option<String> {
    let base = format!("u{:04x}", ch as u32);
    [format!("{base}-j"), base]
        .into_iter()
        .find(|k| db.get(k).is_some())
}

/// Invalid or unresolved input must not turn into a plausible-looking partial draft.
pub fn expand(db: &impl GlyphStore, raw: &str) -> Result<ExpandResult, String> {
    if raw.len() > 16384 || raw.split('$').count() > 128 {
        return Err("KAGE 入力が長すぎます".into());
    }
    for line in raw.split('$').map(str::trim).filter(|s| !s.is_empty()) {
        let noop = (line.starts_with("0:0:0:") || line.starts_with("0:-1:-1:"))
            && line.split(':').all(|s| s.trim().parse::<i32>().is_ok());
        let fields: Vec<_> = line.split(':').map(str::trim).collect();
        let kind = fields[0].parse::<i32>().unwrap_or(-1);
        let valid_count = match kind % 100 {
            0 => noop || fields.len() == 7,
            1 => fields.len() == 7,
            2..=4 => fields.len() == 9,
            6 | 7 => fields.len() == 11,
            99 => (8..=11).contains(&fields.len()),
            _ => false,
        };
        let valid_args = fields.iter().enumerate().all(|(i, x)| {
            kind == 99 && i == 7 && !x.is_empty()
                || x.parse::<f64>().is_ok_and(|v| v.abs() <= 1_000_000.)
        });
        if !valid_count || !valid_args || (parse_kage(line).is_empty() && !noop) {
            return Err(format!(
                "不正な画指定 {}",
                line.chars().take(90).collect::<String>()
            ));
        }
    }
    let glyph = expand_kage(db, raw, 16);
    if glyph.truncated_depth || !glyph.missing_refs.is_empty() {
        return Err(format!(
            "部品の不足または再帰上限 {}",
            glyph.missing_refs.join(", ")
        ));
    }
    if glyph.strokes.is_empty() || glyph.strokes.len() > 96 {
        return Err("展開後の画は 1〜96 本にしてください".into());
    }
    if glyph
        .strokes
        .iter()
        .flat_map(|s| s.all_points())
        .any(|p| !(-100.0..=300.0).contains(&p.x) || !(-100.0..=300.0).contains(&p.y))
    {
        return Err("骨格が描画可能な範囲外です".into());
    }
    Ok(glyph)
}

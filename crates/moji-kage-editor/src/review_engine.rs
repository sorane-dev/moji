//! Bounded, single-glyph optimizer and comparison renderer for the review Worker.
use moji_glyph_io::{ScriptHint, build_target_glyph, encode_ink_to_png_data_url};
use moji_kage_ai::{OptimizeConfig, evaluate_kage, optimize_kage};
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph};
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore,
    doc::{KageEntry, KageGlyph, expand_doc_glyph, parse_kage_doc},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeMap;
use wasm_bindgen::prelude::*;

#[derive(Deserialize)]
struct Job {
    style: FontStyle,
    dependencies: BTreeMap<String, String>,
    original: String,
    candidate: Option<String>,
    config: Option<OptimizeConfig>,
}

// Budget the expanded tree, including repeated references, before rendering.
fn checked(
    raw: &str,
    store: &MemoryGlyphStore,
    depth: usize,
    budget: &mut usize,
) -> Option<KageGlyph> {
    if depth > 10 {
        return None;
    }
    let glyph = parse_kage_doc(raw).ok()?;
    *budget = budget.checked_sub(glyph.entries.len())?;
    for entry in &glyph.entries {
        if let KageEntry::Component(c) = entry {
            checked(store.get(&c.name)?, store, depth + 1, budget)?;
        }
    }
    Some(glyph)
}

fn run(job: Job, sheet: &[u8], slot: u32) -> Option<Value> {
    let mut store = MemoryGlyphStore::new();
    for (name, definition) in job.dependencies {
        store.insert(name, definition);
    }
    let parse = |raw: &str| {
        let glyph = checked(raw, &store, 0, &mut 128)?;
        let expanded = expand_doc_glyph(&glyph, &store, 12);
        (!expanded.strokes.is_empty()
            && expanded.missing_refs.is_empty()
            && !expanded.truncated_depth)
            .then_some(glyph)
    };
    let before = parse(&job.original)?;
    // Fit-Gap stores pairs of 128px grayscale tiles, generated on the left.
    let target = if sheet.is_empty() {
        None
    } else {
        let sprite = image::load_from_memory_with_format(sheet, image::ImageFormat::Png)
            .ok()?
            .into_luma8();
        if sprite.dimensions() != (1024, 1024) || slot >= 32 {
            return None;
        }
        let x = (slot % 4) * 256 + 128;
        let y = (slot / 4) * 128;
        let ink = image::imageops::crop_imm(&sprite, x, y, 128, 128)
            .to_image()
            .into_raw()
            .into_iter()
            .map(|v| (255 - v) as f32 / 255.0)
            .collect();
        Some(build_target_glyph(
            "reference",
            ink,
            ScriptHint::Kanji,
            0.4,
            1,
            false,
        ))
    };
    let candidate = if let Some(raw) = job.candidate {
        raw
    } else {
        let config = job.config?;
        if config.style != job.style
            || !(1..=3).contains(&config.max_rounds)
            || before.entries.len() > 64
        {
            return None;
        }
        optimize_kage(target.as_ref()?, &before, &store, &config)
            .0
            .to_kage_string()
    };
    // Evaluate the serialized proposal, including KAGE coordinate rounding.
    let after = parse(&candidate)?;
    let png = |ink: &[f32]| encode_ink_to_png_data_url(ink, 128, [26, 35, 32]);
    let render = |glyph: &KageGlyph| {
        let ink = rasterize_doc_glyph(glyph, &store, StyleParams::for_style(job.style), 128);
        let quality = target
            .as_ref()
            .map(|t| evaluate_kage(t, glyph, &store, job.style));
        (ink, quality)
    };
    let (old, old_quality) = render(&before);
    let (new, new_quality) = render(&after);
    if !new.iter().any(|v| *v > 0.1) {
        return None;
    }
    Some(json!({
        "kage": candidate, "changed": old != new,
        "before": old_quality, "after": new_quality,
        "images": { "before": png(&old), "after": png(&new),
          "reference": target.as_ref().map(|t| png(&t.features_128.ink)) }
    }))
}

#[wasm_bindgen]
pub fn compare(input: &str, sheet: &[u8], slot: u32) -> String {
    serde_json::from_str(input)
        .ok()
        .and_then(|job| run(job, sheet, slot))
        .map(|v| v.to_string())
        .unwrap_or_else(|| "null".to_owned())
}

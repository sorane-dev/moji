//! Batch renderer for scripts/gj_grass_reuse.py. Output is raw 8-bit ink.
use moji_kage_engine::{
    FontStyle, StyleParams, rasterize_doc_glyph,
    variable::{gothic_params_for_weight, mincho_params_for_weight},
};
use moji_kage_eval::{raster::rasterize_kage_path, ref_font::RefFont};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use serde::Deserialize;
use serde_json::Value;
use std::{
    collections::BTreeMap,
    io::{self, Write},
    path::PathBuf,
};

#[derive(Deserialize)]
struct Batch {
    dependencies: BTreeMap<String, String>,
    glyphs: BTreeMap<String, Vec<String>>,
    sizes: Vec<u32>,
    styles: Vec<(String, u16)>,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = PathBuf::from(std::env::args_os().nth(1).ok_or("expected acgjm path")?);
    let font = RefFont::load(&path, "acgjm")?;
    let input: Batch = serde_json::from_reader(io::stdin().lock())?;
    let mut store = MemoryGlyphStore::new();
    for (name, raw) in input.dependencies {
        store.insert(name, raw);
    }
    let mut base = StyleParams::for_style(FontStyle::Mincho);
    let m: Value = serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))?;
    let g: Value = serde_json::from_str(include_str!("../../../presets/gothic-v7-bunsen.json"))?;
    base.mincho = serde_json::from_value(m["params"].clone())?;
    base.gothic = serde_json::from_value(g["params"].clone())?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for (name, items) in input.glyphs {
        let gid = font
            .glyph_id_by_post_name(&name.to_lowercase())
            .ok_or("missing GJ")?;
        let path = font.extract_kage_outline(gid)?;
        for &size in &input.sizes {
            out.write_all(&rasterize_kage_path(&path, size))?;
        }
        for raw in items {
            let doc = parse_kage_doc(&raw)?;
            let e = expand_doc_glyph(&doc, &store, 12);
            if e.strokes.is_empty()
                || !e.missing_refs.is_empty()
                || !e.cycle_refs.is_empty()
                || e.truncated_depth
            {
                return Err(format!("incomplete expansion for {name}").into());
            }
            for (style, weight) in &input.styles {
                let mut p = base;
                p.style = match style.as_str() {
                    "mincho" => FontStyle::Mincho,
                    "gothic" => FontStyle::Gothic,
                    _ => return Err("unknown style".into()),
                };
                if *weight != 400 {
                    p.mincho = mincho_params_for_weight(&base.mincho, *weight);
                    p.gothic = gothic_params_for_weight(&base.gothic, *weight);
                }
                for &size in &input.sizes {
                    let mask: Vec<_> = rasterize_doc_glyph(&doc, &store, p, size)
                        .iter()
                        .map(|v| (v * 255.).round() as u8)
                        .collect();
                    out.write_all(&mask)?;
                }
            }
        }
    }
    out.flush()?;
    Ok(())
}

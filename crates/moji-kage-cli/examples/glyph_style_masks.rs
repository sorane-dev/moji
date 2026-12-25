//! Reproduce the two KAGE-only inputs of the Mincho to Gothic study.
//! The only input is a JSON array of expanded KAGE definitions, in order.
//! No reference fonts or images are opened by this program.
use moji_kage_engine::{FontStyle, StyleParams, rasterize_doc_glyph};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use rayon::prelude::*;
use serde_json::Value;
use std::io::{self, Write};

fn styles() -> Result<[StyleParams; 2], serde_json::Error> {
    let mincho: Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))?;
    let gothic: Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v7-bunsen.json"))?;
    let mut style = StyleParams::for_style(FontStyle::Mincho);
    style.mincho = serde_json::from_value(mincho["params"].clone())?;
    style.gothic = serde_json::from_value(gothic["params"].clone())?;
    Ok([
        style,
        StyleParams {
            style: FontStyle::Gothic,
            ..style
        },
    ])
}

fn paired(definition: &str, styles: [StyleParams; 2]) -> Result<Vec<u8>, String> {
    let doc = parse_kage_doc(definition).map_err(|e| e.to_string())?;
    let store = MemoryGlyphStore::new();
    let expanded = expand_doc_glyph(&doc, &store, 12);
    if expanded.strokes.is_empty()
        || expanded.truncated_depth
        || !expanded.missing_refs.is_empty()
        || !expanded.cycle_refs.is_empty()
    {
        return Err("expected a complete expanded KAGE definition".into());
    }
    let mut output = Vec::with_capacity(2 * (128 * 128 + 256 * 256));
    for style in styles {
        for size in [128, 256] {
            let mask = rasterize_doc_glyph(&doc, &store, style, size);
            if !mask.iter().any(|&v| v > 0.) {
                return Err("empty image".into());
            }
            output.extend(mask.iter().map(|v| (v * 255.).round() as u8));
        }
    }
    Ok(output)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let input: Vec<String> = serde_json::from_reader(io::stdin().lock())?;
    if input.is_empty() {
        return Err("empty KAGE batch".into());
    }
    let styles = styles()?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for chunk in input.chunks(64) {
        let images: Result<Vec<_>, _> = chunk.par_iter().map(|line| paired(line, styles)).collect();
        for data in images? {
            out.write_all(&data)?;
        }
    }
    out.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn two_styles_in_two_sizes() {
        let mut data =
            paired("1:0:2:130:20:130:180$1:0:0:30:50:170:50", styles().unwrap()).unwrap();
        let n = 128 * 128 + 256 * 256;
        assert_eq!(data.len(), 2 * n);
        let other = data.split_off(n);
        assert_ne!(data, other);
        for sample in [data, other] {
            assert!(sample[..128 * 128].contains(&255));
            assert!(sample[128 * 128..].contains(&255));
        }
    }
    #[test]
    fn references_are_rejected() {
        assert!(paired("99:0:0:0:0:200:200:no-such-glyph", styles().unwrap()).is_err());
    }
}

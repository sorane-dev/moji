//! Repeat the editor's GJ audit on explicit, read-only candidate definitions.
//! Measure the same identities before and after an intervention. The intrinsic
//! cohort must never be backfilled with a dependency or a representative glyph.
use clap::Parser;
use moji_glyph_io::{ScriptHint, build_target_glyph};
use moji_kage_ai::{bunsen_production_style_params, evaluate_kage_with_params};
use moji_kage_engine::{FontStyle, StyleParams};
use moji_kage_eval::{
    intrinsic::{IntrinsicConfig, IntrinsicTarget, evaluate_kage_intrinsic},
    raster::rasterize_kage_path,
    ref_font::RefFont,
};
use moji_kage_format::{
    MemoryGlyphStore, analyze_expanded_strokes,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, HashSet},
    io,
    path::PathBuf,
};

#[derive(Parser)]
struct Args {
    #[arg(long)]
    font: PathBuf,
    /// Run the seven-axis report on precisely the submitted identities.
    #[arg(long)]
    intrinsic: bool,
}

#[derive(Deserialize)]
struct Catalogue {
    items: Vec<Item>,
    dependencies: BTreeMap<String, String>,
}
#[derive(Deserialize)]
struct Item {
    figure_name: String,
    glyphwiki_name: String,
    provisional_codepoint_hex: String,
    kage: String,
}

fn code(s: &str) -> Result<char, String> {
    s.strip_prefix("U+")
        .and_then(|v| u32::from_str_radix(v, 16).ok())
        .and_then(char::from_u32)
        .ok_or_else(|| format!("bad provisional scalar {s}"))
}
fn match_worker(x: u8) -> f32 {
    let white = 255 - u16::from(x);
    let level = (white * 15 + 127) / 255;
    (255 - level * 17) as f32 / 255.
}

fn inspect(
    item: &Item,
    store: &MemoryGlyphStore,
    font: &RefFont,
    v6: StyleParams,
) -> Result<(Value, IntrinsicTarget), String> {
    let id = &item.glyphwiki_name;
    let cp = code(&item.provisional_codepoint_hex)?;
    let gid = font
        .glyph_id_by_char(cp)
        .ok_or_else(|| format!("missing {id}"))?;
    let reference = font.extract_kage_outline(gid).map_err(|e| e.to_string())?;
    let pixels = rasterize_kage_path(&reference, 128);
    let ink = pixels.into_iter().map(match_worker).collect();
    let target = build_target_glyph("reference", ink, ScriptHint::Kanji, 0.4, 1, false);
    let glyph = parse_kage_doc(&item.kage).map_err(|e| format!("invalid {id}: {e:?}"))?;
    let exp = expand_doc_glyph(&glyph, store, 12);
    if exp.strokes.is_empty()
        || exp.truncated_depth
        || !exp.missing_refs.is_empty()
        || !exp.cycle_refs.is_empty()
    {
        return Err(format!("incomplete program {id}"));
    }
    let before = evaluate_kage_with_params(&target, &glyph, store, v6);
    let mincho = evaluate_kage_with_params(
        &target,
        &glyph,
        store,
        bunsen_production_style_params(FontStyle::Mincho),
    );
    let gothic = evaluate_kage_with_params(
        &target,
        &glyph,
        store,
        bunsen_production_style_params(FontStyle::Gothic),
    );
    let intrinsic =
        analyze_expanded_strokes(&exp.strokes, exp.ref_count, item.kage.contains('.')).summary;
    let row = json!({"id":item.figure_name.to_lowercase(),"codepoint":item.provisional_codepoint_hex,
        "program":item.kage,"legacy":before,"mincho":mincho,"gothic":gothic,"expanded":intrinsic});
    let sample = IntrinsicTarget {
        id: id.to_owned(),
        label: format!("{id} {cp}"),
        codepoint: Some(cp),
        cohort: "GJ".into(),
        kage: item.kage.clone(),
        expanded: exp.strokes,
        component_count: exp.ref_count,
        used_box_transform: exp.used_box_transform,
        missing_ref_count: 0,
        depth_truncated: false,
    };
    Ok((row, sample))
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let opts = Args::parse();
    let inputs: Catalogue = serde_json::from_reader(io::stdin().lock())?;
    let n = inputs.items.len();
    if n == 0 {
        return Err("empty audit".into());
    }
    let mut store = MemoryGlyphStore::new();
    for (k, v) in inputs.dependencies {
        store.insert(k, v);
    }
    let font = RefFont::load(&opts.font, "acgjm")?;
    let v: Value = serde_json::from_str(include_str!("../../../presets/mincho-v6.json"))?;
    let mut legacy = StyleParams::for_style(FontStyle::Mincho);
    legacy.mincho = serde_json::from_value(v["params"].clone())?;
    let records = inputs
        .items
        .par_iter()
        .map(|r| inspect(r, &store, &font, legacy))
        .collect::<Result<Vec<_>, String>>()?;
    let (rows, targets): (Vec<_>, Vec<_>) = records.into_iter().unzip();
    let mut audits = BTreeMap::new();
    if opts.intrinsic {
        let ids: HashSet<_> = targets.iter().map(|t| &t.id).collect();
        let positions: HashSet<_> = targets.iter().map(|t| t.codepoint).collect();
        if ids.len() != n || positions.len() != n {
            return Err("duplicate audit target".into());
        }
        for (name, style) in [("mincho", FontStyle::Mincho), ("gothic", FontStyle::Gothic)] {
            let params = bunsen_production_style_params(style);
            let cfg = IntrinsicConfig {
                style,
                mincho: params.mincho,
                gothic: params.gothic,
                check_weights: true,
                aperture_limit: n,
                max_glyphs: n,
                ..Default::default()
            };
            let (report, _) = evaluate_kage_intrinsic(&targets, &cfg);
            if report.target_count != n {
                return Err("dropped intrinsic targets".into());
            }
            audits.insert(name, report);
        }
    }
    serde_json::to_writer(
        io::stdout().lock(),
        &json!({"rows":rows,"intrinsic":audits}),
    )?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reconstructed_four_bit_target_is_monotone() {
        assert_eq!(match_worker(0), 0.);
        assert_eq!(match_worker(255), 1.);
        for i in 1..=255 {
            assert!(match_worker(i) >= match_worker(i - 1));
            assert!((match_worker(i) - (i as f32 / 255.)).abs() <= 0.034);
        }
    }
    #[test]
    fn private_codes_are_validated() {
        assert_eq!(code("U+10030B").unwrap() as u32, 0x10030b);
        assert!(code("U+D800").is_err());
        assert!(code("U+ABCDEF0").is_err());
    }
}

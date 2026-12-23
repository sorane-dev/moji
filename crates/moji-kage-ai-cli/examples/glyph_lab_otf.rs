//! Build a temporary comparison OTF for the raster lab. Stdout is binary.
//! Temporary PUA order is strictly local and is not the administrative mapping.
use clap::Parser;
use kurbo::{Affine, BezPath};
use moji_kage_engine::{
    FontStyle, StyleParams, render_doc_glyph,
    variable::{gothic_params_for_weight, mincho_params_for_weight},
};
use moji_kage_eval::ref_font::RefFont;
use moji_kage_font::{FontBuildOptions, FontMetrics, GlyphEntry, build_otf, build_ttf};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use serde::Deserialize;
use std::{
    collections::BTreeMap,
    io::{self, Write},
};

#[derive(Deserialize)]
#[serde(untagged)]
enum Source {
    // Potrace path coordinates (tenths of a pixel, positive y up).
    Traced {
        paths: Vec<String>,
        side: u32,
    },
    Reference {
        names: Vec<String>,
    },
    Styled {
        #[serde(default)]
        gothic: bool,
        weight: Option<u16>,
        glyphs: Vec<String>,
        dependencies: BTreeMap<String, String>,
    },
}

#[derive(Parser)]
struct Options {
    #[arg(long, default_value_t = 1000)]
    upem: u16,
    #[arg(long)]
    no_simplify: bool,
    /// Isolate outline conversion loss using existing post names.
    #[arg(long)]
    reference: Option<std::path::PathBuf>,
    #[arg(long)]
    ttf: bool,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let opts = Options::parse();
    if !matches!(opts.upem, 1000 | 2048 | 4096) {
        return Err("unsupported em size".into());
    }
    let ascender = (f64::from(opts.upem) * 0.88).round() as i16;
    let src: Source = serde_json::from_reader(io::stdin().lock())?;
    let mut outlines = Vec::new();
    let overlaps = matches!(src, Source::Styled { .. });
    match src {
        Source::Traced { paths, side } => {
            if side == 0 {
                return Err("zero raster size".into());
            }
            let s = 20. / side as f64;
            let to_em = Affine::new([s, 0., 0., -s, 0., 200.]);
            for path in paths {
                outlines.push(to_em * BezPath::from_svg(&path)?);
            }
        }
        Source::Reference { names } => {
            let src = RefFont::load(
                opts.reference.as_deref().ok_or("expected --reference")?,
                "original",
            )?;
            for name in names {
                let gid = src
                    .glyph_id_by_post_name(&name)
                    .ok_or_else(|| format!("missing post name {name}"))?;
                outlines.push(src.extract_kage_outline(gid)?);
            }
        }
        Source::Styled {
            gothic,
            weight,
            glyphs,
            dependencies,
        } => {
            let mut store = MemoryGlyphStore::new();
            for (name, raw) in dependencies {
                store.insert(name, raw);
            }
            let mut params = StyleParams::for_style(FontStyle::Mincho);
            let preset: serde_json::Value =
                serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))?;
            params.mincho = serde_json::from_value(preset["params"].clone())?;
            if gothic {
                params.style = FontStyle::Gothic;
                let g: serde_json::Value =
                    serde_json::from_str(include_str!("../../../presets/gothic-v7-bunsen.json"))?;
                params.gothic = serde_json::from_value(g["params"].clone())?;
            }
            if let Some(w) = weight {
                if !(300..=700).contains(&w) {
                    return Err("expected a Bunsen weight in 300..=700".into());
                }
                if w != 400 {
                    params.mincho = mincho_params_for_weight(&params.mincho, w);
                    params.gothic = gothic_params_for_weight(&params.gothic, w);
                }
            }
            for glyph in glyphs {
                let doc = parse_kage_doc(&glyph)?;
                let expanded = expand_doc_glyph(&doc, &store, 16);
                if expanded.truncated_depth
                    || !expanded.missing_refs.is_empty()
                    || !expanded.cycle_refs.is_empty()
                {
                    return Err("incomplete expansion".into());
                }
                let mut path = BezPath::new();
                for stroke in render_doc_glyph(&doc, &store, params).strokes {
                    path.extend(stroke.outline);
                }
                outlines.push(path);
            }
        }
    }
    if outlines.is_empty() || outlines.len() > 65534 || outlines.iter().any(BezPath::is_empty) {
        return Err("empty or oversized glyph batch".into());
    }
    let entries: Vec<_> = outlines
        .into_iter()
        .enumerate()
        .map(|(i, path)| GlyphEntry {
            path,
            name: format!("g{i}"),
            codepoints: vec![char::from_u32(0xf0000 + i as u32).unwrap()],
            advance_width: None,
            advance_height: None,
            has_overlaps: Some(overlaps),
        })
        .collect();
    let options = FontBuildOptions {
        metrics: FontMetrics {
            units_per_em: opts.upem,
            ascender,
            descender: ascender - opts.upem as i16,
            line_gap: 0,
            default_advance_width: opts.upem,
            default_advance_height: opts.upem,
        },
        cff_simplify: !opts.no_simplify,
        family_name: "Local glyph audit".into(),
        copyright: String::new(),
        license_description: String::new(),
        license_url: None,
        designer: None,
        cff_subroutinize: false,
        ..Default::default()
    };
    let font = if opts.ttf {
        build_ttf(&entries, &[], &options)?
    } else {
        build_otf(&entries, &[], &options)?
    };
    io::stdout().lock().write_all(&font)?;
    Ok(())
}

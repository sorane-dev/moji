//! Independent CFF controls. Test design-grid resolution and contour direction
//! on image-derived paths, or hide one rendered stroke *after* KAGE layout.
//! Non-production sequential private-use mapping, identical to glyph_lab_otf.
use clap::Parser;
use kurbo::{Affine, BezPath};
use moji_kage_engine::{FontStyle, StyleParams, render_doc_glyph};
use moji_kage_font::{FontBuildOptions, FontMetrics, GlyphEntry, build_otf};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use serde::Deserialize;
use std::{
    collections::BTreeMap,
    io::{self, Write},
};

#[derive(Parser)]
struct Options {
    #[arg(long, default_value_t = 1000)]
    upem: u16,
    #[arg(long)]
    no_simplify: bool,
    /// Uniformly reverse all contours. Preserve the relationship of holes to ink.
    #[arg(long)]
    reverse: bool,
}

#[derive(Deserialize)]
#[serde(untagged)]
enum Request {
    Trace {
        paths: Vec<String>,
        side: u32,
    },
    Occlusion {
        glyphs: Vec<String>,
        dependencies: BTreeMap<String, String>,
        omit: Vec<Option<usize>>,
    },
}

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn hide(
    glyph: &str,
    store: &MemoryGlyphStore,
    params: StyleParams,
    omitted: Option<usize>,
) -> Result<BezPath> {
    let doc = parse_kage_doc(glyph)?;
    let expanded = expand_doc_glyph(&doc, store, 16);
    if expanded.truncated_depth
        || !expanded.missing_refs.is_empty()
        || !expanded.cycle_refs.is_empty()
    {
        return Err("incomplete expansion".into());
    }
    let mut path = BezPath::new();
    let mut count = 0;
    for stroke in render_doc_glyph(&doc, store, params).strokes {
        if omitted == Some(stroke.source_entry_idx) {
            count += 1;
        } else {
            path.extend(stroke.outline);
        }
    }
    if omitted.is_some() && count != 1 {
        return Err(format!("expected one resolved stroke at {omitted:?}, got {count}").into());
    }
    if path.is_empty() {
        return Err("empty remainder".into());
    }
    Ok(path)
}

fn outlines(req: Request) -> Result<(Vec<BezPath>, bool)> {
    match req {
        Request::Trace { side, paths } => {
            if side == 0 {
                return Err("invalid trace scale".into());
            }
            let s = 20. / f64::from(side);
            let view = Affine::new([s, 0., 0., -s, 0., 200.]);
            let mut out = Vec::with_capacity(paths.len());
            for p in paths {
                out.push(view * BezPath::from_svg(&p)?);
            }
            Ok((out, false))
        }
        Request::Occlusion {
            glyphs,
            dependencies,
            omit,
        } => {
            if glyphs.len() != omit.len() {
                return Err("one omission per glyph required".into());
            }
            let mut store = MemoryGlyphStore::new();
            for (name, glyph) in dependencies {
                store.insert(name, glyph);
            }
            let mut params = StyleParams::for_style(FontStyle::Mincho);
            let preset: serde_json::Value =
                serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))?;
            params.mincho = serde_json::from_value(preset["params"].clone())?;
            let mut paths = Vec::with_capacity(glyphs.len());
            for (g, i) in glyphs.iter().zip(omit) {
                paths.push(hide(g, &store, params, i)?);
            }
            Ok((paths, true))
        }
    }
}

fn main() -> Result<()> {
    let opts = Options::parse();
    if !matches!(
        opts.upem,
        1000 | 2048 | 4000 | 4096 | 8000 | 8192 | 16000 | 16384
    ) {
        return Err("unexpected design grid".into());
    }
    let (paths, overlap) = outlines(serde_json::from_reader(io::stdin().lock())?)?;
    if paths.is_empty()
        || paths.len() > 65534
        || paths.iter().any(|p| p.is_empty() || !p.is_finite())
    {
        return Err("empty or invalid CFF request".into());
    }
    let entries: Vec<_> = paths
        .into_iter()
        .enumerate()
        .map(|(i, path)| GlyphEntry {
            path: if opts.reverse {
                path.reverse_subpaths()
            } else {
                path
            },
            name: format!("g{i}"),
            codepoints: vec![char::from_u32(0xf0000 + i as u32).unwrap()],
            advance_width: None,
            advance_height: None,
            has_overlaps: Some(overlap),
        })
        .collect();
    let upem = opts.upem;
    let ascender = (f64::from(upem) * 0.88).round() as i16;
    let options = FontBuildOptions {
        metrics: FontMetrics {
            units_per_em: upem,
            ascender,
            descender: ascender - upem as i16,
            line_gap: 0,
            default_advance_width: upem,
            default_advance_height: upem,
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
    io::stdout()
        .lock()
        .write_all(&build_otf(&entries, &[], &options)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn example(i: Option<usize>) -> Result<BezPath> {
        hide(
            "1:0:0:20:40:180:40$1:0:0:20:150:180:150",
            &MemoryGlyphStore::new(),
            StyleParams::for_style(FontStyle::Mincho),
            i,
        )
    }
    #[test]
    fn removes_exactly_one_stroke_after_layout() {
        let original = example(None).unwrap();
        let mut left = example(Some(1)).unwrap();
        left.extend(example(Some(0)).unwrap());
        assert_eq!(left, original);
        assert!(example(Some(2)).is_err());
    }
    #[test]
    fn validates_occlusion_lengths() {
        let bad = Request::Occlusion {
            glyphs: vec!["1:0:0:20:40:180:40".into()],
            dependencies: BTreeMap::new(),
            omit: vec![],
        };
        assert!(outlines(bad).is_err());
    }
}

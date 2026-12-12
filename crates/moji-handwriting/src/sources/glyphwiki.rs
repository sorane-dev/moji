use std::collections::{BTreeSet, HashMap};
use std::fs::File;
use std::io::{self, BufRead, BufReader};
use std::path::Path;

use flate2::read::GzDecoder;
use kurbo::{BezPath, PathEl};
use moji_kage_engine::{RenderOptions, render_strokes};
use moji_kage_format::{GlyphStore, expand_glyph};
use tiny_skia::PathBuilder;

use crate::shape::Mask;

use super::{ImportResult, IndexBuilder, invalid_data, path_mask};

#[derive(Default, Debug, serde::Serialize)]
pub struct GlyphWikiCoverage {
    pub indexed: usize,
    pub existing: usize,
    pub regional: Vec<String>,
    pub recovered: Vec<String>,
    pub missing: Vec<String>,
    pub incomplete: Vec<String>,
}

/// Import the CJK Unified and Compatibility Ideographs assigned in UnicodeData.txt.
/// Keep any existing template for the same scalar, such as KanjiVG.
pub fn add_glyphwiki_cjk(
    builder: &mut IndexBuilder,
    store: &impl GlyphStore,
    unicode_data: &str,
    archive: Option<&Path>,
) -> ImportResult<GlyphWikiCoverage> {
    let mut coverage = GlyphWikiCoverage::default();
    let options = RenderOptions::default();
    let mut unresolved = Vec::new();
    let mut missing_components = BTreeSet::new();
    for ch in cjk_characters(unicode_data)? {
        let id = ch.to_string();
        if builder.glyphs.contains_key(&id) {
            coverage.existing += 1;
            continue;
        }
        let code = u32::from(ch);
        let name = format!("u{code:x}");
        if let Some(mask) = glyph_mask(store, &name, &options, Some(&mut missing_components))? {
            builder.add_mask(id, mask)?;
            coverage.indexed += 1;
        } else {
            unresolved.push((id, code, name));
        }
    }
    let history = match archive {
        Some(path) if !missing_components.is_empty() => load_history(path, missing_components)?,
        _ => HashMap::new(),
    };
    let fallback = HistoricalStore {
        current: store,
        history,
    };
    for (id, code, name) in unresolved {
        let code = format!("U+{code:04X}");
        if !fallback.history.is_empty()
            && let Some(mask) = glyph_mask(&fallback, &name, &options, None)?
        {
            builder.add_mask(id, mask)?;
            coverage.indexed += 1;
            coverage.recovered.push(code);
            continue;
        }
        // Regional GlyphWiki glyph IDs share this code point and carry their own outlines.
        let mut regional = None;
        for suffix in ["j", "g", "t", "k", "h", "v", "kp", "s", "u"] {
            let alternate = format!("{name}-{suffix}");
            if let Some(mask) = glyph_mask(&fallback, &alternate, &options, None)? {
                regional = Some((alternate, mask));
                break;
            }
        }
        if let Some((alternate, mask)) = regional {
            builder.add_mask(id, mask)?;
            coverage.indexed += 1;
            coverage.regional.push(alternate);
        } else if store.get(&name).is_some() {
            coverage.incomplete.push(code);
        } else {
            coverage.missing.push(code);
        }
    }
    Ok(coverage)
}

fn glyph_mask(
    store: &impl GlyphStore,
    name: &str,
    options: &RenderOptions,
    missing: Option<&mut BTreeSet<String>>,
) -> ImportResult<Option<Mask>> {
    let expanded = expand_glyph(store, name, options.max_depth);
    if expanded.truncated_depth || !expanded.missing_refs.is_empty() {
        if let Some(missing) = missing {
            missing.extend(
                expanded
                    .missing_refs
                    .into_iter()
                    .filter(|reference| reference.contains('@')),
            );
        }
        return Ok(None);
    }
    let rendered = render_strokes(&expanded.strokes, options)?;
    Ok(skia_path(&rendered).and_then(|path| path_mask(&path)))
}

struct HistoricalStore<'a, S> {
    current: &'a S,
    history: HashMap<String, String>,
}

impl<S: GlyphStore> GlyphStore for HistoricalStore<'_, S> {
    fn get(&self, name: &str) -> Option<&str> {
        self.history
            .get(name)
            .map(String::as_str)
            .or_else(|| self.current.get(name))
    }
}

fn load_history(path: &Path, needed: BTreeSet<String>) -> ImportResult<HashMap<String, String>> {
    let decoder = GzDecoder::new(BufReader::with_capacity(256 * 1024, File::open(path)?));
    let mut archive = tar::Archive::new(decoder);
    let mut history = HashMap::new();
    let mut escaped: HashMap<_, _> = needed
        .into_iter()
        .map(|id| (id.replace('@', "\\@"), id))
        .collect();
    for entry in archive.entries()? {
        let entry = entry?;
        if !entry.path()?.ends_with("dump_all_versions.txt") {
            continue;
        }
        let mut reader = BufReader::with_capacity(256 * 1024, entry);
        let mut line = String::new();
        while reader.read_line(&mut line)? != 0 {
            if let Some((name, rest)) = line.split_once('|')
                && let Some((_, data)) = rest.split_once('|')
                && let Some(id) = escaped.remove(name.trim())
            {
                history.insert(id, data.trim().into());
                if escaped.is_empty() {
                    break;
                }
            }
            line.clear();
        }
        break;
    }
    Ok(history)
}

fn cjk_characters(unicode_data: &str) -> io::Result<Vec<char>> {
    let mut chars = Vec::new();
    let mut first = None;
    for line in unicode_data.lines() {
        let mut fields = line.split(';');
        let (Some(code), Some(name)) = (fields.next(), fields.next()) else {
            continue;
        };
        if !name.starts_with("<CJK Ideograph") && !name.starts_with("CJK COMPATIBILITY IDEOGRAPH-")
        {
            continue;
        }
        let code = u32::from_str_radix(code, 16)
            .map_err(|_| invalid_data(format!("invalid UnicodeData.txt code point {code}")))?;
        if let Some(group) = name.strip_suffix(", First>") {
            first = Some((code, group));
            continue;
        }
        let start = if let Some(group) = name.strip_suffix(", Last>") {
            first
                .take()
                .filter(|(start, name)| *name == group && *start <= code)
                .map(|(start, _)| start)
                .ok_or_else(|| invalid_data("unmatched CJK range in UnicodeData.txt"))?
        } else {
            code
        };
        chars.extend((start..=code).filter_map(char::from_u32));
    }
    if first.is_some() || chars.is_empty() {
        return Err(invalid_data(
            "expected complete CJK ranges in UnicodeData.txt",
        ));
    }
    Ok(chars)
}

fn skia_path(path: &BezPath) -> Option<tiny_skia::Path> {
    let mut out = PathBuilder::new();
    for &element in path.elements() {
        match element {
            PathEl::MoveTo(p) => out.move_to(p.x as f32, p.y as f32),
            PathEl::LineTo(p) => out.line_to(p.x as f32, p.y as f32),
            PathEl::QuadTo(a, b) => out.quad_to(a.x as f32, a.y as f32, b.x as f32, b.y as f32),
            PathEl::CurveTo(a, b, c) => out.cubic_to(
                a.x as f32, a.y as f32, b.x as f32, b.y as f32, c.x as f32, c.y as f32,
            ),
            PathEl::ClosePath => out.close(),
        }
    }
    out.finish()
}

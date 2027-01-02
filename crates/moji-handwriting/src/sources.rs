//! Optional template importers for use at index build time.

use std::collections::BTreeSet;
use std::io;

#[cfg(feature = "handwriting-cli")]
use roxmltree::Document;
#[cfg(feature = "handwriting-cli")]
use svgtypes::{SimplePathSegment, SimplifyingPathParser};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};
use ttf_parser::{Face, GlyphId, OutlineBuilder};

use super::IndexBuilder;
#[cfg(feature = "handwriting-cli")]
use super::Point;
use super::shape::{Mask, SIDE, fit};

#[cfg(feature = "handwriting-kage")]
mod glyphwiki;
#[cfg(feature = "handwriting-kage")]
pub use glyphwiki::{GlyphWikiCoverage, add_glyphwiki_cjk};

type ImportResult<T> = Result<T, Box<dyn std::error::Error>>;

/// Import the aggregate KanjiVG XML release (after decompression).
#[cfg(feature = "handwriting-cli")]
pub fn add_kanjivg(builder: &mut IndexBuilder, xml: &str) -> ImportResult<usize> {
    let doc = Document::parse_with_options(
        xml,
        roxmltree::ParsingOptions {
            nodes_limit: 1_500_000,
            ..Default::default()
        },
    )?;
    let root = doc.root_element();
    if !root.has_tag_name("kanjivg") {
        return Err(invalid_data("expected an aggregate KanjiVG XML file").into());
    }
    let mut imported = 0;
    for glyph in root.children().filter(|node| node.has_tag_name("kanji")) {
        let id = glyph.attribute("id").unwrap_or_default();
        let code = id
            .strip_prefix("kvg:kanji_")
            .and_then(|hex| u32::from_str_radix(hex, 16).ok())
            .and_then(char::from_u32)
            .ok_or_else(|| invalid_data(format!("invalid KanjiVG glyph ID {id:?}")))?;
        let mut strokes = Vec::new();
        for path in glyph.descendants().filter(|node| node.has_tag_name("path")) {
            let data = path
                .attribute("d")
                .ok_or_else(|| invalid_data("SVG path missing d"))?;
            append_path(&mut strokes, data)
                .map_err(|error| invalid_data(format!("{id}: {error}")))?;
        }
        builder
            .add_strokes(code.to_string(), &strokes)
            .map_err(|error| invalid_data(format!("{id}: {error}")))?;
        imported += 1;
    }
    Ok(imported)
}

#[cfg(feature = "handwriting-cli")]
fn append_path(strokes: &mut Vec<Vec<Point>>, data: &str) -> ImportResult<()> {
    let mut current = Vec::<Point>::new();
    const STEPS: usize = 8;
    for segment in SimplifyingPathParser::from(data) {
        match segment? {
            SimplePathSegment::MoveTo { x, y } => {
                if !current.is_empty() {
                    strokes.push(std::mem::take(&mut current));
                }
                current.push([x as f32, y as f32]);
            }
            SimplePathSegment::LineTo { x, y } => current.push([x as f32, y as f32]),
            SimplePathSegment::CurveTo {
                x1,
                y1,
                x2,
                y2,
                x,
                y,
            } => {
                let start = current
                    .last()
                    .ok_or_else(|| invalid_data("missing curve start"))?
                    .map(f64::from);
                for i in 1..=STEPS {
                    let t = i as f64 / STEPS as f64;
                    let s = 1.0 - t;
                    current.push(std::array::from_fn(|axis| {
                        (s.powi(3) * start[axis]
                            + 3.0 * s * s * t * [x1, y1][axis]
                            + 3.0 * s * t * t * [x2, y2][axis]
                            + t.powi(3) * [x, y][axis]) as f32
                    }));
                }
            }
            SimplePathSegment::Quadratic { x1, y1, x, y } => {
                let start = current
                    .last()
                    .ok_or_else(|| invalid_data("missing curve start"))?
                    .map(f64::from);
                for i in 1..=STEPS {
                    let t = i as f64 / STEPS as f64;
                    let s = 1.0 - t;
                    current.push(std::array::from_fn(|axis| {
                        (s * s * start[axis] + 2.0 * s * t * [x1, y1][axis] + t * t * [x, y][axis])
                            as f32
                    }));
                }
            }
            SimplePathSegment::ClosePath => {
                if let Some(&first) = current.first() {
                    current.push(first);
                }
            }
        }
    }
    if !current.is_empty() {
        strokes.push(current);
    }
    Ok(())
}

#[derive(Clone, Copy)]
pub enum FontIds {
    /// Use Unicode cmap scalars as result IDs.
    Unicode,
    /// Use the font's MJ or GJ figure names, including unencoded glyphs.
    FigureNames,
}

/// Rasterize an OpenType face and reduce its glyphs to thin approximate skeletons.
pub fn add_font(
    builder: &mut IndexBuilder,
    data: &[u8],
    face_index: u32,
    ids: FontIds,
) -> ImportResult<usize> {
    let face = Face::parse(data, face_index)?;
    let mut imported = 0;
    match ids {
        FontIds::Unicode => {
            let mut chars = BTreeSet::new();
            if let Some(cmap) = face.tables().cmap {
                for table in cmap
                    .subtables
                    .into_iter()
                    .filter(|table| table.is_unicode())
                {
                    table.codepoints(|codepoint| {
                        if let Some(ch) = char::from_u32(codepoint)
                            && !ch.is_control()
                        {
                            chars.insert(ch);
                        }
                    });
                }
            }
            let mut masks = vec![None; usize::from(face.number_of_glyphs())];
            for ch in chars {
                if let Some(glyph) = face.glyph_index(ch)
                    && let Some(cache) = masks.get_mut(usize::from(glyph.0))
                    && let Some(mask) = *cache.get_or_insert_with(|| font_mask(&face, glyph))
                {
                    builder.add_mask(ch.to_string(), mask)?;
                    imported += 1;
                }
            }
        }
        FontIds::FigureNames => {
            for glyph in (1..face.number_of_glyphs()).map(GlyphId) {
                if let Some(name) = face.glyph_name(glyph)
                    && figure_name(name)
                {
                    let mask = font_mask(&face, glyph)
                        .ok_or_else(|| invalid_data(format!("no outline for {name}")))?;
                    builder.add_mask(name.to_ascii_uppercase(), mask)?;
                    imported += 1;
                }
            }
        }
    }
    Ok(imported)
}

fn figure_name(name: &str) -> bool {
    let bytes = name.as_bytes();
    bytes.len() == 8
        && (bytes[..2].eq_ignore_ascii_case(b"MJ") || bytes[..2].eq_ignore_ascii_case(b"GJ"))
        && bytes[2..].iter().all(u8::is_ascii_digit)
}

struct Outline(PathBuilder);

impl OutlineBuilder for Outline {
    fn move_to(&mut self, x: f32, y: f32) {
        self.0.move_to(x, -y);
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.0.line_to(x, -y);
    }
    fn quad_to(&mut self, x1: f32, y1: f32, x: f32, y: f32) {
        self.0.quad_to(x1, -y1, x, -y);
    }
    fn curve_to(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, x: f32, y: f32) {
        self.0.cubic_to(x1, -y1, x2, -y2, x, -y);
    }
    fn close(&mut self) {
        self.0.close();
    }
}

fn font_mask(face: &Face<'_>, glyph: GlyphId) -> Option<Mask> {
    let mut outline = Outline(PathBuilder::new());
    face.outline_glyph(glyph, &mut outline)?;
    let path = outline.0.finish()?;
    path_mask(&path)
}

fn path_mask(path: &tiny_skia::Path) -> Option<Mask> {
    let bounds = path.compute_tight_bounds()?;
    let min = [bounds.left().into(), bounds.top().into()];
    let max = [bounds.right().into(), bounds.bottom().into()];
    let map = fit(min, max);
    let from = map(min);
    let to = map(max);
    let [sx, sy] =
        std::array::from_fn(|axis| ((to[axis] - from[axis]) / (max[axis] - min[axis])) as f32);
    let transform = Transform::from_row(
        sx,
        0.0,
        0.0,
        sy,
        (from[0] - min[0] * f64::from(sx) + 0.5) as f32,
        (from[1] - min[1] * f64::from(sy) + 0.5) as f32,
    );
    let mut pixmap = Pixmap::new(SIDE as u32, SIDE as u32)?;
    pixmap.fill_path(path, &Paint::default(), FillRule::Winding, transform, None);
    let mut mask = Mask::empty();
    for (i, pixel) in pixmap.pixels().iter().enumerate() {
        if pixel.alpha() >= 48 {
            mask.0[i / SIDE] |= 1 << (i % SIDE);
        }
    }
    // Extremely fine outlines may occupy less than the first ink threshold.
    if mask.is_empty() {
        for (i, pixel) in pixmap.pixels().iter().enumerate() {
            if pixel.alpha() > 0 {
                mask.0[i / SIDE] |= 1 << (i % SIDE);
            }
        }
    }
    if mask.is_empty() {
        None
    } else {
        Some(thin(mask))
    }
}

#[cfg(feature = "handwriting-cli")]
pub(crate) fn thin_mask(mask: Mask) -> Mask {
    thin(mask)
}

// Guo–Hall thinning. Each half-pass removes only boundary pixels that preserve
// their neighborhood's connectivity, and applies all removals simultaneously.
fn thin(mut mask: Mask) -> Mask {
    loop {
        let before = mask;
        for second in [false, true] {
            let mut remove = Mask::empty();
            for y in 1..SIDE - 1 {
                let [north, center, south] = [mask.0[y - 1], mask.0[y], mask.0[y + 1]];
                let mut boundary = center & !(north & south & (center << 1) & (center >> 1));
                while boundary != 0 {
                    let x = boundary.trailing_zeros();
                    let p = 1 << x;
                    boundary &= boundary - 1;
                    let neighbors = [
                        north & p != 0,
                        north & (p << 1) != 0,
                        center & (p << 1) != 0,
                        south & (p << 1) != 0,
                        south & p != 0,
                        south & (p >> 1) != 0,
                        center & (p >> 1) != 0,
                        north & (p >> 1) != 0,
                    ];
                    let [n, ne, e, se, s, sw, w, nw] = neighbors;
                    let connectivity = [
                        !n && (ne || e),
                        !e && (se || s),
                        !s && (sw || w),
                        !w && (nw || n),
                    ];
                    let pairs = |offset: usize| {
                        (0..4)
                            .filter(|i| {
                                let i = (2 * i + offset) % 8;
                                neighbors[i] || neighbors[(i + 1) % 8]
                            })
                            .count()
                    };
                    let protected = if second {
                        (n || ne || !se) && e
                    } else {
                        (s || sw || !nw) && w
                    };
                    if !protected
                        && (2..=3).contains(&pairs(0).min(pairs(1)))
                        && connectivity.iter().filter(|&&edge| edge).count() == 1
                    {
                        remove.0[y] |= p;
                    }
                }
            }
            for (row, remove) in mask.0.iter_mut().zip(remove.0) {
                *row &= !remove;
            }
        }
        if mask == before {
            return mask;
        }
    }
}

fn invalid_data(message: impl Into<String>) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message.into())
}

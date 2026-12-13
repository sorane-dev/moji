use serde::{Deserialize, Serialize};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};
use ttf_parser::{Face, GlyphId, OutlineBuilder};

use crate::error::GlyphIoError;
use crate::target::{ScriptHint, TargetGlyph, build_target_glyph};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
pub enum FontAlignMode {
    /// Align using the font's em-square (ascender..descender, x=0..upem -> KAGE 0..200).
    #[default]
    EmBox,
    /// Tight-fit the glyph's actual ink bounding box into KAGE [16..184].
    TightInk,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FontGlyphCatalogEntry {
    pub codepoint: u32,
    pub codepoint_hex: String,
    pub glyph_id: u16,
    pub preview_char: Option<String>,
}

pub fn list_font_codepoints(
    font_bytes: &[u8],
    limit: usize,
) -> Result<Vec<FontGlyphCatalogEntry>, GlyphIoError> {
    let face = Face::parse(font_bytes, 0).map_err(|e| GlyphIoError::FontParse(e.to_string()))?;
    let mut entries = Vec::new();
    let mut seen = std::collections::HashSet::new();

    if let Some(cmap) = face.tables().cmap {
        for subtable in cmap.subtables {
            if !subtable.is_unicode() {
                continue;
            }
            subtable.codepoints(|cp| {
                if entries.len() >= limit || !seen.insert(cp) {
                    return;
                }
                if let Some(ch) = char::from_u32(cp) {
                    if let Some(gid) = subtable.glyph_index(cp) {
                        if gid.0 != 0 {
                            let preview_char = if !ch.is_control() && cp < 0xE000 {
                                Some(ch.to_string())
                            } else {
                                None
                            };
                            entries.push(FontGlyphCatalogEntry {
                                codepoint: cp,
                                codepoint_hex: format!("U+{cp:04X}"),
                                glyph_id: gid.0,
                                preview_char,
                            });
                        }
                    }
                }
            });
        }
    }
    entries.sort_by_key(|e| e.codepoint);
    Ok(entries)
}

#[derive(Debug, Clone)]
struct SegmentCollector {
    segments: Vec<Seg>,
    contours: usize,
    curves: usize,
    lines: usize,
}

#[derive(Debug, Clone, Copy)]
enum Seg {
    Move(f32, f32),
    Line(f32, f32),
    Quad(f32, f32, f32, f32),
    Cubic(f32, f32, f32, f32, f32, f32),
    Close,
}

impl SegmentCollector {
    fn new() -> Self {
        Self {
            segments: Vec::new(),
            contours: 0,
            curves: 0,
            lines: 0,
        }
    }
}

impl OutlineBuilder for SegmentCollector {
    fn move_to(&mut self, x: f32, y: f32) {
        self.contours += 1;
        self.segments.push(Seg::Move(x, y));
    }

    fn line_to(&mut self, x: f32, y: f32) {
        self.lines += 1;
        self.segments.push(Seg::Line(x, y));
    }

    fn quad_to(&mut self, x1: f32, y1: f32, x: f32, y: f32) {
        self.curves += 1;
        self.segments.push(Seg::Quad(x1, y1, x, y));
    }

    fn curve_to(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, x: f32, y: f32) {
        self.curves += 1;
        self.segments.push(Seg::Cubic(x1, y1, x2, y2, x, y));
    }

    fn close(&mut self) {
        self.segments.push(Seg::Close);
    }
}

pub fn extract_font_glyph_by_codepoint(
    id: &str,
    font_bytes: &[u8],
    codepoint: u32,
    align: FontAlignMode,
    script_override: Option<ScriptHint>,
) -> Result<TargetGlyph, GlyphIoError> {
    extract_font_glyph_by_codepoint_opts(id, font_bytes, codepoint, align, script_override, true)
}

pub fn extract_font_glyph_by_codepoint_opts(
    id: &str,
    font_bytes: &[u8],
    codepoint: u32,
    align: FontAlignMode,
    script_override: Option<ScriptHint>,
    with_preview_png: bool,
) -> Result<TargetGlyph, GlyphIoError> {
    let face = Face::parse(font_bytes, 0).map_err(|e| GlyphIoError::FontParse(e.to_string()))?;
    let ch = char::from_u32(codepoint)
        .ok_or_else(|| GlyphIoError::GlyphNotFound(format!("invalid scalar U+{codepoint:X}")))?;
    let gid = face
        .glyph_index(ch)
        .ok_or_else(|| GlyphIoError::GlyphNotFound(format!("U+{codepoint:X}")))?;
    extract_font_glyph_by_id_opts(
        id,
        &face,
        gid,
        align,
        script_override,
        Some(codepoint),
        with_preview_png,
    )
}

pub fn extract_font_glyph_by_id(
    id: &str,
    face: &Face<'_>,
    gid: GlyphId,
    align: FontAlignMode,
    script_override: Option<ScriptHint>,
    codepoint: Option<u32>,
) -> Result<TargetGlyph, GlyphIoError> {
    extract_font_glyph_by_id_opts(id, face, gid, align, script_override, codepoint, true)
}

fn rasterize_collector_mask(
    face: &Face<'_>,
    gid: GlyphId,
    collector: &SegmentCollector,
    align: FontAlignMode,
    bbox: Option<ttf_parser::Rect>,
    size: u32,
) -> Result<Vec<f32>, GlyphIoError> {
    let mut pixmap = Pixmap::new(size, size)
        .ok_or_else(|| GlyphIoError::Format("pixmap alloc failed".into()))?;

    let upem = (face.units_per_em() as f32).max(1.0);
    let asc = face.ascender() as f32;
    let desc = face.descender() as f32;
    let v_span = (asc - desc).max(upem);

    // Map font coordinates into 200x200 KAGE space first, then scale to size x size.
    let map_pt: Box<dyn Fn(f32, f32) -> (f32, f32)> = match (align, bbox) {
        (FontAlignMode::TightInk, Some(rect)) => {
            let bw = (rect.x_max as f32 - rect.x_min as f32).max(1.0);
            let bh = (rect.y_max as f32 - rect.y_min as f32).max(1.0);
            let pad = 16.0f32;
            let span = 200.0 - 2.0 * pad;
            let scale = (span / bw).min(span / bh);
            let ox = pad + (span - bw * scale) * 0.5;
            let oy = pad + (span - bh * scale) * 0.5;
            let xmin = rect.x_min as f32;
            let ymax = rect.y_max as f32;
            Box::new(move |x, y| (ox + (x - xmin) * scale, oy + (ymax - y) * scale))
        }
        _ => {
            let h_adv = face
                .glyph_hor_advance(gid)
                .map(|a| a as f32)
                .unwrap_or(upem);
            let x_offset = ((upem - h_adv) * 0.5).max(0.0);
            let kage_scale_x = 200.0 / upem;
            let kage_scale_y = 200.0 / v_span;
            Box::new(move |x, y| ((x + x_offset) * kage_scale_x, (asc - y) * kage_scale_y))
        }
    };

    let mut pb = PathBuilder::new();
    for seg in &collector.segments {
        match *seg {
            Seg::Move(x, y) => {
                let (kx, ky) = map_pt(x, y);
                pb.move_to(kx, ky);
            }
            Seg::Line(x, y) => {
                let (kx, ky) = map_pt(x, y);
                pb.line_to(kx, ky);
            }
            Seg::Quad(x1, y1, x, y) => {
                let (kx1, ky1) = map_pt(x1, y1);
                let (kx, ky) = map_pt(x, y);
                pb.quad_to(kx1, ky1, kx, ky);
            }
            Seg::Cubic(x1, y1, x2, y2, x, y) => {
                let (kx1, ky1) = map_pt(x1, y1);
                let (kx2, ky2) = map_pt(x2, y2);
                let (kx, ky) = map_pt(x, y);
                pb.cubic_to(kx1, ky1, kx2, ky2, kx, ky);
            }
            Seg::Close => pb.close(),
        }
    }

    if let Some(path) = pb.finish() {
        let mut paint = Paint::default();
        paint.set_color_rgba8(255, 255, 255, 255);
        paint.anti_alias = true;
        let px_scale = size as f32 / 200.0;
        // Try EvenOdd/Winding; TrueType outlines normally use non-zero winding.
        pixmap.fill_path(
            &path,
            &paint,
            FillRule::Winding,
            Transform::from_scale(px_scale, px_scale),
            None,
        );
    }

    Ok(pixmap
        .data()
        .iter()
        .skip(3)
        .step_by(4)
        .map(|&a| a as f32 / 255.0)
        .collect())
}

pub fn rasterize_font_glyph_by_codepoint(
    font_bytes: &[u8],
    codepoint: u32,
    align: FontAlignMode,
    size: u32,
) -> Result<Vec<f32>, GlyphIoError> {
    let face = Face::parse(font_bytes, 0).map_err(|e| GlyphIoError::FontParse(e.to_string()))?;
    let ch = char::from_u32(codepoint)
        .ok_or_else(|| GlyphIoError::GlyphNotFound(format!("invalid scalar U+{codepoint:X}")))?;
    let gid = face
        .glyph_index(ch)
        .ok_or_else(|| GlyphIoError::GlyphNotFound(format!("U+{codepoint:X}")))?;
    let mut collector = SegmentCollector::new();
    let bbox = face.outline_glyph(gid, &mut collector);
    rasterize_collector_mask(&face, gid, &collector, align, bbox, size)
}

pub fn extract_font_glyph_by_id_opts(
    id: &str,
    face: &Face<'_>,
    gid: GlyphId,
    align: FontAlignMode,
    script_override: Option<ScriptHint>,
    codepoint: Option<u32>,
    with_preview_png: bool,
) -> Result<TargetGlyph, GlyphIoError> {
    let mut collector = SegmentCollector::new();
    let bbox = face.outline_glyph(gid, &mut collector);

    let total_segs = (collector.curves + collector.lines).max(1) as f32;
    let curve_ratio = collector.curves as f32 / total_segs;
    let script_hint = script_override
        .unwrap_or_else(|| infer_script_hint(codepoint, curve_ratio, collector.contours));

    let ink_128 = rasterize_collector_mask(face, gid, &collector, align, bbox, 128)?;

    Ok(build_target_glyph(
        id,
        ink_128,
        script_hint,
        curve_ratio,
        collector.contours,
        with_preview_png,
    ))
}

fn infer_script_hint(codepoint: Option<u32>, _curve_ratio: f32, _contours: usize) -> ScriptHint {
    if let Some(cp) = codepoint {
        if (0x3040..=0x30FF).contains(&cp) || (0x1B000..=0x1B16F).contains(&cp) {
            return ScriptHint::Kana;
        }
    }
    ScriptHint::Kanji
}

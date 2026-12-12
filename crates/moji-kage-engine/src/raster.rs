use kurbo::{BezPath, PathEl};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{KageEntry, KageGlyph, expand_doc_glyph};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

use crate::mincho::{RenderOptions, render_strokes_for_source_entry};
use crate::style::{FontStyle, StyleParams};
use crate::styled::{RenderedGlyph, RenderedStroke, render_doc_glyph};

fn append_bez_path(pb: &mut PathBuilder, path: &BezPath) {
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => pb.move_to(p.x as f32, p.y as f32),
            PathEl::LineTo(p) => pb.line_to(p.x as f32, p.y as f32),
            PathEl::QuadTo(p1, p2) => {
                pb.quad_to(p1.x as f32, p1.y as f32, p2.x as f32, p2.y as f32)
            }
            PathEl::CurveTo(p1, p2, p3) => pb.cubic_to(
                p1.x as f32,
                p1.y as f32,
                p2.x as f32,
                p2.y as f32,
                p3.x as f32,
                p3.y as f32,
            ),
            PathEl::ClosePath => pb.close(),
        }
    }
}

/// Rasterize a KAGE-space `[0, 200]` `BezPath` into a `size x size` grayscale alpha buffer (`0..=255`).
pub fn rasterize_path_u8(path: &BezPath, size: u32) -> Vec<u8> {
    let len = (size as usize) * (size as usize);
    if path.elements().is_empty() || size == 0 {
        return vec![0; len];
    }

    let mut pb = PathBuilder::new();
    append_bez_path(&mut pb, path);

    let Some(skia_path) = pb.finish() else {
        return vec![0; len];
    };
    let Some(mut pixmap) = Pixmap::new(size, size) else {
        return vec![0; len];
    };

    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;

    let s = size as f32 / 200.0;
    pixmap.fill_path(
        &skia_path,
        &paint,
        FillRule::Winding,
        Transform::from_scale(s, s),
        None,
    );

    pixmap.data().iter().skip(3).step_by(4).copied().collect()
}

/// Rasterize a KAGE-space `[0, 200]` `BezPath` into a normalized `size x size` float buffer (`0.0..=1.0`).
pub fn rasterize_path_f32(path: &BezPath, size: u32) -> Vec<f32> {
    rasterize_path_u8(path, size)
        .into_iter()
        .map(|a| a as f32 / 255.0)
        .collect()
}

pub fn rasterize_doc_glyph<S: GlyphStore + ?Sized>(
    glyph: &KageGlyph,
    store: &S,
    params: StyleParams,
    size: u32,
) -> Vec<f32> {
    let rendered = render_doc_glyph(glyph, store, params);
    rasterize_rendered(&rendered, size)
}

pub fn rasterize_rendered(rendered: &RenderedGlyph, size: u32) -> Vec<f32> {
    rasterize_rendered_strokes(&rendered.strokes, size)
}

pub fn rasterize_rendered_strokes(strokes: &[RenderedStroke], size: u32) -> Vec<f32> {
    let len = (size as usize) * (size as usize);
    if size == 0 || strokes.is_empty() {
        return vec![0.0; len];
    }
    let Some(mut pixmap) = Pixmap::new(size, size) else {
        return vec![0.0; len];
    };
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;

    let scale = size as f32 / 200.0;
    let transform = Transform::from_scale(scale, scale);

    for stroke in strokes {
        if stroke.outline.elements().is_empty() {
            continue;
        }
        let mut pb = PathBuilder::new();
        append_bez_path(&mut pb, &stroke.outline);
        if let Some(skia_path) = pb.finish() {
            pixmap.fill_path(&skia_path, &paint, FillRule::Winding, transform, None);
        }
    }

    pixmap
        .data()
        .iter()
        .skip(3)
        .step_by(4)
        .map(|&a| a as f32 / 255.0)
        .collect()
}

pub fn iou_masks(a: &[f32], b: &[f32], threshold: f32) -> f32 {
    let mut inter = 0usize;
    let mut union = 0usize;
    for (&x, &y) in a.iter().zip(b.iter()) {
        let bx = x >= threshold;
        let by = y >= threshold;
        if bx && by {
            inter += 1;
        }
        if bx || by {
            union += 1;
        }
    }
    if union == 0 {
        1.0
    } else {
        inter as f32 / union as f32
    }
}

/// Incremental per-entry raster cache: mutating entry `idx` only re-rasterizes that entry's strokes.
#[derive(Debug, Clone)]
pub struct StrokeRasterCache {
    size: u32,
    params: StyleParams,
    entry_masks: Vec<Vec<f32>>,
}

impl StrokeRasterCache {
    pub fn build<S: GlyphStore + ?Sized>(
        glyph: &KageGlyph,
        store: &S,
        params: StyleParams,
        size: u32,
    ) -> Self {
        let rendered = render_doc_glyph(glyph, store, params);
        let len = glyph.entries.len();
        let mut grouped: Vec<Vec<RenderedStroke>> = vec![Vec::new(); len];
        for s in rendered.strokes {
            if s.source_entry_idx < len {
                grouped[s.source_entry_idx].push(s);
            }
        }
        let entry_masks = grouped
            .into_iter()
            .map(|strokes| rasterize_rendered_strokes(&strokes, size))
            .collect();
        Self {
            size,
            params,
            entry_masks,
        }
    }

    pub fn update_entry<S: GlyphStore + ?Sized>(
        &mut self,
        entry_idx: usize,
        glyph: &KageGlyph,
        store: &S,
    ) {
        if entry_idx >= self.entry_masks.len() {
            return;
        }
        if self.params.style == FontStyle::Mincho {
            let expanded = expand_doc_glyph(glyph, store, 16);
            let path = render_strokes_for_source_entry(
                &expanded.strokes,
                &expanded.source_entry_indices,
                entry_idx,
                &RenderOptions {
                    params: self.params.mincho,
                    max_depth: 16,
                    remove_overlaps: false,
                },
            );
            self.entry_masks[entry_idx] = rasterize_path_f32(&path, self.size);
        } else {
            let single = KageGlyph {
                entries: vec![glyph.entries[entry_idx].clone()],
            };
            let rendered = render_doc_glyph(&single, store, self.params);
            self.entry_masks[entry_idx] = rasterize_rendered_strokes(&rendered.strokes, self.size);
        }
    }

    pub fn clear_entry(&mut self, entry_idx: usize) {
        if let Some(mask) = self.entry_masks.get_mut(entry_idx) {
            mask.fill(0.0);
        }
    }

    pub fn composite(&self) -> Vec<f32> {
        let n = (self.size * self.size) as usize;
        let mut out = vec![0.0f32; n];
        for mask in &self.entry_masks {
            for (dst, &src) in out.iter_mut().zip(mask.iter()) {
                if src > *dst {
                    *dst = src;
                }
            }
        }
        out
    }

    pub fn composite_with_candidate(&self, entry_idx: usize, candidate_mask: &[f32]) -> Vec<f32> {
        let n = (self.size * self.size) as usize;
        let mut out = candidate_mask.to_vec();
        out.resize(n, 0.0);
        for (i, mask) in self.entry_masks.iter().enumerate() {
            if i == entry_idx {
                continue;
            }
            for (dst, &src) in out.iter_mut().zip(mask.iter()) {
                if src > *dst {
                    *dst = src;
                }
            }
        }
        out
    }

    pub fn rasterize_single_entry<S: GlyphStore + ?Sized>(
        &self,
        entry: &KageEntry,
        store: &S,
    ) -> Vec<f32> {
        let single = KageGlyph {
            entries: vec![entry.clone()],
        };
        let rendered = render_doc_glyph(&single, store, self.params);
        rasterize_rendered_strokes(&rendered.strokes, self.size)
    }
}

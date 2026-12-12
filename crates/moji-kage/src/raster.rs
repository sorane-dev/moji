use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

use crate::model::{KageGlyph, KAGE_CANVAS_SIZE};
use crate::render::{render_expanded_strokes, render_glyph, RenderedGlyph, RenderedStroke};
use crate::resolver::{resolve_glyph, ComponentStore};
use crate::style::StyleParams;

pub fn rasterize_glyph(
    glyph: &KageGlyph,
    store: &dyn ComponentStore,
    params: StyleParams,
    size: u32,
) -> Vec<f32> {
    let rendered = render_glyph(glyph, store, params);
    rasterize_rendered(&rendered, size)
}

pub fn rasterize_rendered(rendered: &RenderedGlyph, size: u32) -> Vec<f32> {
    rasterize_rendered_strokes(&rendered.strokes, size)
}

pub fn rasterize_rendered_strokes(strokes: &[RenderedStroke], size: u32) -> Vec<f32> {
    let mut pixmap = match Pixmap::new(size, size) {
        Some(p) => p,
        None => return vec![0.0; (size * size) as usize],
    };
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;

    let scale = size as f32 / KAGE_CANVAS_SIZE;
    let transform = Transform::from_scale(scale, scale);

    for stroke in strokes {
        draw_stroke_into(&mut pixmap, stroke, &paint, transform);
    }

    pixmap.data().iter().skip(3).step_by(4).map(|&a| a as f32 / 255.0).collect()
}

fn draw_stroke_into(pixmap: &mut Pixmap, stroke: &RenderedStroke, paint: &Paint, transform: Transform) {
    for poly in &stroke.contours {
        if poly.len() < 3 {
            continue;
        }
        let mut pb = PathBuilder::new();
        pb.move_to(poly[0].x, poly[0].y);
        for p in &poly[1..] {
            pb.line_to(p.x, p.y);
        }
        pb.close();
        if let Some(path) = pb.finish() {
            pixmap.fill_path(&path, paint, FillRule::Winding, transform, None);
        }
    }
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
    pub fn build(
        glyph: &KageGlyph,
        store: &dyn ComponentStore,
        params: StyleParams,
        size: u32,
    ) -> Self {
        let expanded = resolve_glyph(glyph, store, 16);
        let rendered = render_expanded_strokes(&expanded, params);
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

    pub fn update_entry(&mut self, entry_idx: usize, glyph: &KageGlyph, store: &dyn ComponentStore) {
        if entry_idx >= self.entry_masks.len() {
            return;
        }
        let single = KageGlyph {
            entries: vec![glyph.entries[entry_idx].clone()],
        };
        let expanded = resolve_glyph(&single, store, 16);
        let rendered = render_expanded_strokes(&expanded, self.params);
        self.entry_masks[entry_idx] = rasterize_rendered_strokes(&rendered.strokes, self.size);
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

    pub fn rasterize_single_entry(
        &self,
        entry: &crate::model::KageEntry,
        store: &dyn ComponentStore,
    ) -> Vec<f32> {
        let single = KageGlyph {
            entries: vec![entry.clone()],
        };
        let expanded = resolve_glyph(&single, store, 16);
        let rendered = render_expanded_strokes(&expanded, self.params);
        rasterize_rendered_strokes(&rendered.strokes, self.size)
    }
}

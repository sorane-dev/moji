use kurbo::{BezPath, PathEl};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{KageEntry, KageGlyph, expand_doc_glyph};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

use crate::analyze::{DensityConfig, analyze_strokes_with_global_thin};
use crate::style::{FontStyle, StyleParams};
use crate::styled::{RenderedGlyph, RenderedStroke, render_doc_glyph};
use std::sync::{Arc, OnceLock};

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
    rasterize_layers(strokes.iter().map(|s| &s.outline), size)
        .into_iter()
        .map(|v| v as f32 / 255.)
        .collect()
}

/// Fill each original stroke independently. This is the editor's AI
/// catalog convention, including at crossings and anti-aliased joins.
pub fn rasterize_layers<'a>(
    layers: impl ExactSizeIterator<Item = &'a BezPath>,
    size: u32,
) -> Vec<u8> {
    rasterize_layers_padded(layers, size, 0)
}

/// Keep the exact em scale. For a layout search, curves can start outside
/// the em. Clipping such a cubic on the image boundary can produce different
/// edge alpha on native and wasm, enough to change the next placement step.
/// Give the rasterizer room to finish it, then read the inner square only.
pub fn rasterize_layers_padded<'a>(
    layers: impl ExactSizeIterator<Item = &'a BezPath>,
    size: u32,
    padding: u32,
) -> Vec<u8> {
    let len = (size as usize) * (size as usize);
    if size == 0 || layers.len() == 0 {
        return vec![0; len];
    }
    let Some(n) = padding.checked_mul(2).and_then(|p| size.checked_add(p)) else {
        return vec![0; len];
    };
    let Some(mut pixmap) = Pixmap::new(n, n) else {
        return vec![0; len];
    };
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;

    let scale = size as f32 / 200.0;
    let offset = padding as f32;
    let transform = Transform::from_row(scale, 0., 0., scale, offset, offset);

    for path in layers {
        if path.elements().is_empty() {
            continue;
        }
        let mut pb = PathBuilder::new();
        append_bez_path(&mut pb, path);
        if let Some(skia_path) = pb.finish() {
            pixmap.fill_path(&skia_path, &paint, FillRule::Winding, transform, None);
        }
    }

    if padding == 0 {
        return pixmap.data().iter().skip(3).step_by(4).copied().collect();
    }
    let width = size as usize * 4;
    let start = padding as usize * 4;
    let mut out = Vec::with_capacity(len);
    for row in pixmap
        .data()
        .chunks_exact(n as usize * 4)
        .skip(padding as usize)
        .take(size as usize)
    {
        out.extend(row[start + 3..start + width].iter().step_by(4).copied());
    }
    out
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

fn compute_density_state<S: GlyphStore + ?Sized>(
    glyph: &KageGlyph,
    store: &S,
    params: StyleParams,
) -> (Vec<(f64, f64, f64)>, f64) {
    let len = glyph.entries.len();
    if !matches!(params.style, FontStyle::Mincho | FontStyle::Gothic) {
        return (vec![(1.0, 1.0, 1.0); len], 1.0);
    }
    let expanded = expand_doc_glyph(glyph, store, 16);
    compute_density_from_expanded(
        &expanded.strokes,
        &expanded.source_entry_indices,
        len,
        &params,
    )
}

fn compute_density_from_expanded(
    strokes: &[moji_kage_format::types::ExpandedStroke],
    source_entry_indices: &[usize],
    entry_count: usize,
    params: &StyleParams,
) -> (Vec<(f64, f64, f64)>, f64) {
    let cfg = match params.style {
        FontStyle::Mincho => DensityConfig::from_mincho(&params.mincho),
        FontStyle::Gothic => DensityConfig::from_gothic(&params.gothic),
        FontStyle::Wireframe => return (vec![(1.0, 1.0, 1.0); entry_count], 1.0),
    };
    let (analyzed, global_thin) = analyze_strokes_with_global_thin(strokes, &cfg);
    let mut sums = vec![(0.0f64, 0.0f64, 0.0f64, 0usize); entry_count];
    for (idx, a) in analyzed.iter().enumerate() {
        if let Some(&src_idx) = source_entry_indices.get(idx)
            && let Some(acc) = sums.get_mut(src_idx)
        {
            acc.0 += a.scale_h;
            acc.1 += a.scale_v;
            acc.2 += a.uroko_scale;
            acc.3 += 1;
        }
    }
    let entry_density = sums
        .into_iter()
        .map(|(sh, sv, us, cnt)| {
            if cnt > 0 {
                let c = cnt as f64;
                (sh / c, sv / c, us / c)
            } else {
                (global_thin, global_thin, global_thin)
            }
        })
        .collect();
    (entry_density, global_thin)
}

/// Retain masks only while their full-glyph outlines are identical.
#[derive(Debug, Clone)]
pub struct StrokeRasterCache {
    size: u32,
    params: StyleParams,
    entry_masks: Vec<Arc<Vec<f32>>>,
    outlines: Vec<Vec<RenderedStroke>>,
    backgrounds: Vec<OnceLock<Vec<f32>>>,
    entry_density: Vec<(f64, f64, f64)>,
    global_thin: f64,
}

impl StrokeRasterCache {
    pub fn build<S: GlyphStore + ?Sized>(
        glyph: &KageGlyph,
        store: &S,
        params: StyleParams,
        size: u32,
    ) -> Self {
        Self::render(glyph, store, params, size, None)
    }

    fn render<S: GlyphStore + ?Sized>(
        glyph: &KageGlyph,
        store: &S,
        params: StyleParams,
        size: u32,
        previous: Option<&Self>,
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
            .iter()
            .enumerate()
            .map(|(idx, strokes)| {
                if let Some(old) = previous
                    && old.outlines.get(idx) == Some(strokes)
                {
                    return old.entry_masks[idx].clone();
                }
                Arc::new(rasterize_rendered_strokes(strokes, size))
            })
            .collect();
        let (entry_density, global_thin) = compute_density_state(glyph, store, params);
        Self {
            size,
            params,
            entry_masks,
            outlines: grouped,
            backgrounds: vec![OnceLock::new(); len],
            entry_density,
            global_thin,
        }
    }

    /// A speculative edit can change neighbouring density and corner treatment.
    /// Commit the returned cache together with its glyph, or discard both.
    pub fn updated<S: GlyphStore + ?Sized>(&self, glyph: &KageGlyph, store: &S) -> Self {
        Self::render(glyph, store, self.params, self.size, Some(self))
    }

    pub fn update_entry<S: GlyphStore + ?Sized>(
        &mut self,
        entry_idx: usize,
        glyph: &KageGlyph,
        store: &S,
    ) {
        if entry_idx < self.entry_masks.len() {
            *self = self.updated(glyph, store);
        }
    }

    pub fn clear_entry(&mut self, entry_idx: usize) {
        if let Some(mask) = self.entry_masks.get_mut(entry_idx) {
            Arc::make_mut(mask).fill(0.0);
            self.outlines[entry_idx].clear();
            self.backgrounds.fill(OnceLock::new());
        }
    }

    pub fn entry_mask(&self, entry_idx: usize) -> Option<&[f32]> {
        self.entry_masks.get(entry_idx).map(|mask| mask.as_slice())
    }

    pub fn restore_entry_mask(&mut self, entry_idx: usize, mask: Vec<f32>) {
        if let Some(slot) = self.entry_masks.get_mut(entry_idx) {
            *slot = Arc::new(mask);
            self.outlines[entry_idx].clear();
            self.backgrounds.fill(OnceLock::new());
        }
    }

    pub fn global_thin(&self) -> f64 {
        self.global_thin
    }

    pub fn scaled_style_params(&self, scale_h: f64, scale_v: f64, uroko_scale: f64) -> StyleParams {
        let mut scaled = self.params;
        if scaled.style == FontStyle::Gothic {
            scaled.gothic.horiz_half_w *= scale_h;
            scaled.gothic.vert_half_w *= scale_v;
            scaled.gothic.curve_half_w *= scale_v;
            scaled.gothic.box_bottom_overhang *= scale_v;
            scaled.gothic.hook_left_dx *= scale_v;
            scaled.gothic.hook_left_dy *= scale_v;
            scaled.gothic.hook_up_dx *= scale_v;
            scaled.gothic.hook_up_dy *= scale_v;
            scaled.gothic.density_strength = 0.0;
            return scaled;
        }
        if scaled.style != FontStyle::Mincho {
            return scaled;
        }
        scaled.mincho.horiz_half_w *= scale_h;
        scaled.mincho.vert_half_w *= scale_v;
        scaled.mincho.curve_half_w *= scale_v;
        scaled.mincho.uroko_w *= uroko_scale;
        scaled.mincho.uroko_h *= uroko_scale;
        scaled.mincho.vert_head_extra_x *= scale_v;
        scaled.mincho.vert_head_extra_y *= scale_v;
        scaled.mincho.vert_head_slant *= scale_v;
        scaled.mincho.corner_tr_extra_x *= scale_v;
        scaled.mincho.corner_tr_extra_y *= scale_v;
        scaled.mincho.corner_tl_overhang *= scale_v;
        scaled.mincho.box_bottom_overhang *= scale_v;
        scaled.mincho.vert_tail_bulge *= scale_v;
        scaled.mincho.hook_left_dx *= scale_v;
        scaled.mincho.hook_left_dy *= scale_v;
        scaled.mincho.hook_up_dx *= scale_v;
        scaled.mincho.hook_up_dy *= scale_v;
        scaled.mincho.right_sweep_start_w *= scale_v;
        scaled.mincho.right_sweep_max_w *= scale_v;
        scaled.mincho.right_sweep_foot_len *= scale_v;
        scaled.mincho.right_sweep_foot_drop *= scale_v;
        scaled.mincho.dot_start_w *= scale_v;
        scaled.mincho.dot_end_w *= scale_v;
        scaled.mincho.density_strength = 0.0;
        scaled
    }

    fn composite_except(&self, excluded: usize) -> Vec<f32> {
        let mut out = vec![0.0f32; (self.size * self.size) as usize];
        for (idx, mask) in self.entry_masks.iter().enumerate() {
            if idx != excluded {
                for (dst, &src) in out.iter_mut().zip(mask.iter()) {
                    *dst = 1.0 - (1.0 - *dst) * (1.0 - src);
                }
            }
        }
        out
    }

    pub fn composite(&self) -> Vec<f32> {
        self.composite_except(usize::MAX)
    }

    pub fn composite_with_candidate(&self, entry_idx: usize, candidate_mask: &[f32]) -> Vec<f32> {
        let mut out = match self.backgrounds.get(entry_idx) {
            Some(slot) => slot
                .get_or_init(|| self.composite_except(entry_idx))
                .clone(),
            None => self.composite(),
        };
        for (dst, &src) in out.iter_mut().zip(candidate_mask) {
            *dst = 1.0 - (1.0 - *dst) * (1.0 - src);
        }
        out
    }

    pub fn rasterize_candidate_entry<S: GlyphStore + ?Sized>(
        &self,
        entry_idx: usize,
        entry: &KageEntry,
        store: &S,
    ) -> Vec<f32> {
        let (sh, sv, us) = self.entry_density.get(entry_idx).copied().unwrap_or((
            self.global_thin,
            self.global_thin,
            self.global_thin,
        ));
        let params = self.scaled_style_params(sh, sv, us);
        let single = KageGlyph {
            entries: vec![entry.clone()],
        };
        let rendered = render_doc_glyph(&single, store, params);
        rasterize_rendered_strokes(&rendered.strokes, self.size)
    }

    pub fn rasterize_single_entry<S: GlyphStore + ?Sized>(
        &self,
        entry: &KageEntry,
        store: &S,
    ) -> Vec<f32> {
        let params = self.scaled_style_params(self.global_thin, self.global_thin, self.global_thin);
        let single = KageGlyph {
            entries: vec![entry.clone()],
        };
        let rendered = render_doc_glyph(&single, store, params);
        rasterize_rendered_strokes(&rendered.strokes, self.size)
    }
}

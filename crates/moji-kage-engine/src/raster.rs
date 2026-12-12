use kurbo::{BezPath, PathEl};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{KageEntry, KageGlyph, expand_doc_glyph};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

use crate::analyze::{DensityConfig, analyze_strokes_with_density};
use crate::gothic::{GothicRenderOptions, render_gothic_strokes_for_source_entry};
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
    compute_density_from_expanded(&expanded.strokes, &expanded.source_entry_indices, len, &params)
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
    let n = strokes.len();
    let excess_strokes = (n as f64 - cfg.density_global_thresh).max(0.0);
    let effective_excess = excess_strokes / (1.0 + excess_strokes / 64.0);
    let global_thin = (1.0 - cfg.density_strength * 0.015 * effective_excess)
        .clamp(cfg.density_min_scale, 1.0);

    let analyzed = analyze_strokes_with_density(strokes, &cfg);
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

/// Incremental per-entry raster cache: mutating entry `idx` only re-rasterizes that entry's strokes.
#[derive(Debug, Clone)]
pub struct StrokeRasterCache {
    size: u32,
    params: StyleParams,
    entry_masks: Vec<Vec<f32>>,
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
        let (entry_density, global_thin) = compute_density_state(glyph, store, params);
        Self {
            size,
            params,
            entry_masks,
            entry_density,
            global_thin,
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
        if matches!(self.params.style, FontStyle::Mincho | FontStyle::Gothic) {
            let expanded = expand_doc_glyph(glyph, store, 16);
            let (entry_density, global_thin) = compute_density_from_expanded(
                &expanded.strokes,
                &expanded.source_entry_indices,
                self.entry_masks.len(),
                &self.params,
            );
            self.entry_density = entry_density;
            self.global_thin = global_thin;
            let path = match self.params.style {
                FontStyle::Mincho => render_strokes_for_source_entry(
                    &expanded.strokes,
                    &expanded.source_entry_indices,
                    entry_idx,
                    &RenderOptions {
                        params: self.params.mincho,
                        max_depth: 16,
                        remove_overlaps: false,
                    },
                ),
                FontStyle::Gothic => render_gothic_strokes_for_source_entry(
                    &expanded.strokes,
                    &expanded.source_entry_indices,
                    entry_idx,
                    &GothicRenderOptions {
                        params: self.params.gothic,
                        max_depth: 16,
                        remove_overlaps: false,
                    },
                ),
                FontStyle::Wireframe => unreachable!(),
            };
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

    pub fn entry_mask(&self, entry_idx: usize) -> Option<&[f32]> {
        self.entry_masks.get(entry_idx).map(Vec::as_slice)
    }

    pub fn restore_entry_mask(&mut self, entry_idx: usize, mask: Vec<f32>) {
        if let Some(slot) = self.entry_masks.get_mut(entry_idx) {
            *slot = mask;
        }
    }

    pub fn global_thin(&self) -> f64 {
        self.global_thin
    }

    pub fn scaled_mincho_params(
        &self,
        scale_h: f64,
        scale_v: f64,
        uroko_scale: f64,
    ) -> StyleParams {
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

    pub fn rasterize_candidate_entry<S: GlyphStore + ?Sized>(
        &self,
        entry_idx: usize,
        entry: &KageEntry,
        store: &S,
    ) -> Vec<f32> {
        let (sh, sv, us) = self
            .entry_density
            .get(entry_idx)
            .copied()
            .unwrap_or((self.global_thin, self.global_thin, self.global_thin));
        let params = self.scaled_mincho_params(sh, sv, us);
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
        let params = self.scaled_mincho_params(self.global_thin, self.global_thin, self.global_thin);
        let single = KageGlyph {
            entries: vec![entry.clone()],
        };
        let rendered = render_doc_glyph(&single, store, params);
        rasterize_rendered_strokes(&rendered.strokes, self.size)
    }
}

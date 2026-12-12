use std::collections::HashMap;

use crate::parser::parse_kage;
use crate::types::{ExpandedStroke, Point2, Stroke, TransformKind};

/// Lookup store for KAGE glyph definitions by name.
pub trait GlyphStore {
    fn get(&self, name: &str) -> Option<&str>;
}

/// Compact in-memory glyph store backed by a single contiguous UTF-8 buffer.
#[derive(Debug, Clone)]
pub struct MemoryGlyphStore {
    arena: String,
    index: HashMap<String, (usize, usize)>,
    pub ignore_version: bool,
}

impl Default for MemoryGlyphStore {
    fn default() -> Self {
        Self::new()
    }
}

impl MemoryGlyphStore {
    pub fn new() -> Self {
        Self {
            arena: String::new(),
            index: HashMap::new(),
            ignore_version: true,
        }
    }

    pub fn with_capacity(entries: usize, arena_bytes: usize) -> Self {
        Self {
            arena: String::with_capacity(arena_bytes),
            index: HashMap::with_capacity(entries),
            ignore_version: true,
        }
    }

    pub fn insert(&mut self, name: impl Into<String>, kage: &str) {
        let start = self.arena.len();
        self.arena.push_str(kage);
        let len = kage.len();
        self.index.insert(name.into(), (start, len));
    }

    pub fn len(&self) -> usize {
        self.index.len()
    }

    pub fn is_empty(&self) -> bool {
        self.index.is_empty()
    }

    pub fn names(&self) -> impl Iterator<Item = &str> {
        self.index.keys().map(String::as_str)
    }

    pub fn contains(&self, name: &str) -> bool {
        self.get(name).is_some()
    }
}

impl GlyphStore for MemoryGlyphStore {
    fn get(&self, name: &str) -> Option<&str> {
        if let Some(&(start, len)) = self.index.get(name) {
            return Some(&self.arena[start..start + len]);
        }
        if self.ignore_version
            && let Some((base, _ver)) = name.split_once('@')
            && let Some(&(start, len)) = self.index.get(base)
        {
            return Some(&self.arena[start..start + len]);
        }
        None
    }
}

/// Result of expanding a KAGE glyph definition into flat primitive strokes.
#[derive(Debug, Clone, Default)]
pub struct ExpandResult {
    pub strokes: Vec<ExpandedStroke>,
    pub missing_refs: Vec<String>,
    pub truncated_depth: bool,
    pub used_99_stretch: bool,
    pub used_99_opt_stretch: bool,
    pub used_box_transform: bool,
    pub ref_count: usize,
}

/// Expand a named glyph from a store into flattened 200x200 primitive strokes.
pub fn expand_glyph<S: GlyphStore + ?Sized>(
    store: &S,
    name: &str,
    max_depth: usize,
) -> ExpandResult {
    let mut out = ExpandResult::default();
    let Some(kage) = store.get(name) else {
        out.missing_refs.push(name.to_string());
        return out;
    };
    expand_into(store, kage, max_depth, 0, &mut out);
    out
}

/// Expand a raw KAGE definition string using a store for any `99:` component references.
pub fn expand_kage<S: GlyphStore + ?Sized>(
    store: &S,
    kage: &str,
    max_depth: usize,
) -> ExpandResult {
    let mut out = ExpandResult::default();
    expand_into(store, kage, max_depth, 0, &mut out);
    out
}

fn expand_into<S: GlyphStore + ?Sized>(
    store: &S,
    kage: &str,
    max_depth: usize,
    depth: usize,
    out: &mut ExpandResult,
) {
    if depth > max_depth {
        out.truncated_depth = true;
        return;
    }

    let start_idx = out.strokes.len();
    for stroke in parse_kage(kage) {
        match stroke {
            Stroke::Straight {
                modifier,
                head,
                tail,
                p1,
                p2,
            } => out.strokes.push(ExpandedStroke::Straight {
                modifier,
                head,
                tail,
                p1,
                p2,
            }),
            Stroke::QuadCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            } => out.strokes.push(ExpandedStroke::QuadCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            }),
            Stroke::Bend {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            } => out.strokes.push(ExpandedStroke::Bend {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            }),
            Stroke::OtsuCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            } => out.strokes.push(ExpandedStroke::OtsuCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            }),
            Stroke::CubicCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
                p4,
            } => out.strokes.push(ExpandedStroke::CubicCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
                p4,
            }),
            Stroke::VertSweep {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
                p4,
            } => out.strokes.push(ExpandedStroke::VertSweep {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
                p4,
            }),
            Stroke::ComponentRef {
                sx,
                sy,
                x1,
                y1,
                x2,
                y2,
                name,
                sx2,
                sy2,
                opt,
            } => {
                out.ref_count += 1;
                if sx != 0.0 || sy != 0.0 || sx2 != 0.0 || sy2 != 0.0 {
                    out.used_99_stretch = true;
                }
                if sx > 100.0 || sx2 != 0.0 || sy2 != 0.0 {
                    out.used_99_opt_stretch = true;
                }
                if let Some(sub_kage) = store.get(&name) {
                    let sub_start = out.strokes.len();
                    expand_into(store, sub_kage, max_depth, depth + 1, out);
                    let sub_slice = &mut out.strokes[sub_start..];
                    apply_component_mapping(sub_slice, sx, sy, x1, y1, x2, y2, sx2, sy2, opt);
                } else {
                    out.missing_refs.push(name);
                }
            }
            Stroke::Transform {
                kind,
                x1,
                y1,
                x2,
                y2,
            } => {
                out.used_box_transform = true;
                apply_box_transform(&mut out.strokes[start_idx..], kind, x1, y1, x2, y2);
            }
        }
    }
}

/// Piecewise-linear stretch helper for KAGE component references.
///
/// Maps coordinate `p` within `[min, max]` by warping pivot `sp` to `dp` while fixing endpoints.
fn piecewise_stretch(dp: f64, sp: f64, p: f64, min: f64, max: f64) -> f64 {
    if (dp - sp).abs() < 1e-6 || max - min < 1e-6 {
        return p;
    }
    if p < sp {
        let denom = sp - min;
        if denom.abs() < 1e-6 {
            p
        } else {
            min + (p - min) * ((dp - min) / denom)
        }
    } else {
        let denom = max - sp;
        if denom.abs() < 1e-6 {
            p
        } else {
            dp + (p - sp) * ((max - dp) / denom)
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn apply_component_mapping(
    strokes: &mut [ExpandedStroke],
    sx: f64,
    sy: f64,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    sx2: f64,
    sy2: f64,
    _opt: f64,
) {
    let dp_x = (if sx > 100.0 { sx - 200.0 } else { sx }) + 100.0;
    let dp_y = sy + 100.0;
    let sp_x = sx2 + 100.0;
    let sp_y = sy2 + 100.0;
    let warp_x = (dp_x - sp_x).abs() > 1e-6;
    let warp_y = (dp_y - sp_y).abs() > 1e-6;

    let (min_x, max_x, min_y, max_y) = if warp_x || warp_y {
        let mut bx0 = f64::INFINITY;
        let mut bx1 = f64::NEG_INFINITY;
        let mut by0 = f64::INFINITY;
        let mut by1 = f64::NEG_INFINITY;
        for s in strokes.iter() {
            for pt in s.all_points() {
                bx0 = bx0.min(pt.x);
                bx1 = bx1.max(pt.x);
                by0 = by0.min(pt.y);
                by1 = by1.max(pt.y);
            }
        }
        if bx0.is_finite() {
            (bx0, bx1, by0, by1)
        } else {
            (0.0, 200.0, 0.0, 200.0)
        }
    } else {
        (0.0, 200.0, 0.0, 200.0)
    };

    let (x_lo, x_hi) = if sp_x > min_x + 1.0 && sp_x < max_x - 1.0 {
        (min_x, max_x)
    } else {
        (min_x.min(0.0), max_x.max(200.0))
    };
    let (y_lo, y_hi) = if sp_y > min_y + 1.0 && sp_y < max_y - 1.0 {
        (min_y, max_y)
    } else {
        (min_y.min(0.0), max_y.max(200.0))
    };

    for stroke in strokes.iter_mut() {
        stroke.map_points(|mut pt| {
            if warp_x {
                pt.x = piecewise_stretch(dp_x, sp_x, pt.x, x_lo, x_hi);
            }
            if warp_y {
                pt.y = piecewise_stretch(dp_y, sp_y, pt.y, y_lo, y_hi);
            }
            Point2::new(
                x1 + (pt.x / 200.0) * (x2 - x1),
                y1 + (pt.y / 200.0) * (y2 - y1),
            )
        });
    }
}

fn apply_box_transform(
    strokes: &mut [ExpandedStroke],
    kind: TransformKind,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
) {
    let bx0 = x1.min(x2);
    let bx1 = x1.max(x2);
    let by0 = y1.min(y2);
    let by1 = y1.max(y2);
    let w = (bx1 - bx0).max(1e-6);
    let h = (by1 - by0).max(1e-6);

    for stroke in strokes.iter_mut() {
        let pts = stroke.all_points();
        let inside = pts.iter().all(|p| {
            p.x >= bx0 - 1e-6 && p.x <= bx1 + 1e-6 && p.y >= by0 - 1e-6 && p.y <= by1 + 1e-6
        });
        if !inside {
            continue;
        }
        stroke.map_points(|p| {
            let u = (p.x - bx0) / w;
            let v = (p.y - by0) / h;
            let (nu, nv) = match kind {
                TransformKind::Rotate90 => (1.0 - v, u),
                TransformKind::Rotate180 => (1.0 - u, 1.0 - v),
                TransformKind::Rotate270 => (v, 1.0 - u),
                TransformKind::FlipVertical => (u, 1.0 - v),
                TransformKind::FlipHorizontal => (1.0 - u, v),
            };
            Point2::new(bx0 + nu * w, by0 + nv * h)
        });
    }
}

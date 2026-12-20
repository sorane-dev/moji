use std::collections::{HashMap, HashSet};

use serde::{Deserialize, Serialize};

use crate::parser::parse_kage;
use crate::types::{ExpandedStroke, Point2, Stroke, TransformKind};

/// Recorded application (or missing-target hit) of a part substitution rule during expansion.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SubstitutionEvent {
    pub requested_ref: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_resolved_key: Option<String>,
    pub target_ref: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_resolved_key: Option<String>,
    pub rule_index: usize,
    pub depth: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub via_parent: Option<String>,
}

/// Resolution result for a `99:` component reference.
#[derive(Debug, Clone, Copy)]
pub enum ComponentLookup<'a> {
    Direct {
        resolved_key: &'a str,
        kage: &'a str,
    },
    Substituted {
        source_resolved_key: Option<&'a str>,
        target_ref: &'a str,
        target_resolved_key: &'a str,
        kage: &'a str,
        rule_index: usize,
    },
    MissingSubstitutionTarget {
        source_resolved_key: Option<&'a str>,
        target_ref: &'a str,
        rule_index: usize,
    },
    Missing,
}

/// Lookup store for KAGE glyph definitions by name.
pub trait GlyphStore {
    fn get(&self, name: &str) -> Option<&str>;

    /// Look up `name` and return both the key actually resolved in the store
    /// (e.g., `"foo@1"` when exact, or `"foo"` when falling back to latest)
    /// and its KAGE definition string.
    fn get_resolved<'a>(&self, name: &'a str) -> Option<(&'a str, &str)> {
        self.get(name).map(|kage| (name, kage))
    }

    /// Look up `name` strictly without `@N -> latest` fallback.
    fn get_exact(&self, name: &str) -> Option<&str> {
        self.get(name)
    }

    /// Resolve a `99:` component reference, allowing profiled wrappers to intercept
    /// before any base-store version fallback.
    fn resolve_component<'a>(&'a self, name: &'a str) -> ComponentLookup<'a> {
        match self.get_resolved(name) {
            Some((resolved_key, kage)) => ComponentLookup::Direct { resolved_key, kage },
            None => ComponentLookup::Missing,
        }
    }
}

impl<T: GlyphStore + ?Sized> GlyphStore for &T {
    fn get(&self, name: &str) -> Option<&str> {
        (**self).get(name)
    }

    fn get_resolved<'a>(&self, name: &'a str) -> Option<(&'a str, &str)> {
        (**self).get_resolved(name)
    }

    fn get_exact(&self, name: &str) -> Option<&str> {
        (**self).get_exact(name)
    }

    fn resolve_component<'a>(&'a self, name: &'a str) -> ComponentLookup<'a> {
        (**self).resolve_component(name)
    }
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

    pub fn insert(&mut self, name: impl Into<String>, kage: impl AsRef<str>) {
        let kage = kage.as_ref();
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

    pub fn iter(&self) -> impl Iterator<Item = (&str, &str)> {
        self.index
            .iter()
            .map(|(name, &(start, len))| (name.as_str(), &self.arena[start..start + len]))
    }

    pub fn contains(&self, name: &str) -> bool {
        self.get(name).is_some()
    }

    pub fn contains_exact(&self, name: &str) -> bool {
        self.index.contains_key(name)
    }

    pub fn get_exact(&self, name: &str) -> Option<&str> {
        self.index
            .get(name)
            .map(|&(start, len)| &self.arena[start..start + len])
    }
}

impl GlyphStore for MemoryGlyphStore {
    fn get(&self, name: &str) -> Option<&str> {
        self.get_resolved(name).map(|(_, kage)| kage)
    }

    fn get_resolved<'a>(&self, name: &'a str) -> Option<(&'a str, &str)> {
        if let Some(&(start, len)) = self.index.get(name) {
            return Some((name, &self.arena[start..start + len]));
        }
        if self.ignore_version
            && let Some((base, _ver)) = name.rsplit_once('@')
            && let Some(&(start, len)) = self.index.get(base)
        {
            return Some((base, &self.arena[start..start + len]));
        }
        None
    }

    fn get_exact(&self, name: &str) -> Option<&str> {
        MemoryGlyphStore::get_exact(self, name)
    }
}

/// Result of expanding a KAGE glyph definition into flat primitive strokes.
#[derive(Debug, Clone, Default)]
pub struct ExpandResult {
    pub strokes: Vec<ExpandedStroke>,
    /// Index of the top-level entry in the expanded root glyph that produced each stroke.
    pub source_entry_indices: Vec<usize>,
    pub missing_refs: Vec<String>,
    pub cycle_refs: Vec<String>,
    pub substitutions: Vec<SubstitutionEvent>,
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
    let Some((resolved_key, kage)) = store.get_resolved(name) else {
        out.missing_refs.push(name.to_string());
        return out;
    };
    let mut visiting = HashSet::new();
    visiting.insert(resolved_key.to_string());
    let parsed = parse_kage(kage);
    let indexed: Vec<(usize, Stroke)> = parsed.into_iter().enumerate().collect();
    expand_indexed_into(
        store,
        &indexed,
        max_depth,
        0,
        None,
        None,
        &mut visiting,
        &mut out,
    );
    out
}

/// Expand a raw KAGE definition string using a store for any `99:` component references.
pub fn expand_kage<S: GlyphStore + ?Sized>(
    store: &S,
    kage: &str,
    max_depth: usize,
) -> ExpandResult {
    let parsed = parse_kage(kage);
    expand_strokes(store, &parsed, max_depth)
}

/// Expand pre-parsed top-level KAGE entries into flattened primitive strokes.
pub fn expand_strokes<S: GlyphStore + ?Sized>(
    store: &S,
    strokes: &[Stroke],
    max_depth: usize,
) -> ExpandResult {
    let indexed: Vec<(usize, Stroke)> = strokes.iter().cloned().enumerate().collect();
    expand_indexed_strokes(store, &indexed, max_depth)
}

/// Expand `(source_entry_idx, Stroke)` pairs while preserving each entry's original top-level index.
pub fn expand_indexed_strokes<S: GlyphStore + ?Sized>(
    store: &S,
    strokes: &[(usize, Stroke)],
    max_depth: usize,
) -> ExpandResult {
    let mut out = ExpandResult::default();
    let mut visiting = HashSet::new();
    expand_indexed_into(
        store,
        strokes,
        max_depth,
        0,
        None,
        None,
        &mut visiting,
        &mut out,
    );
    out
}

fn push_expanded(out: &mut ExpandResult, expanded: ExpandedStroke, source_entry_idx: usize) {
    out.strokes.push(expanded);
    out.source_entry_indices.push(source_entry_idx);
}

#[allow(clippy::too_many_arguments)]
fn expand_indexed_into<S: GlyphStore + ?Sized>(
    store: &S,
    strokes: &[(usize, Stroke)],
    max_depth: usize,
    depth: usize,
    top_entry_override: Option<usize>,
    current_parent: Option<&str>,
    visiting: &mut HashSet<String>,
    out: &mut ExpandResult,
) {
    if depth > max_depth {
        out.truncated_depth = true;
        return;
    }

    let start_idx = out.strokes.len();
    for (idx, stroke) in strokes {
        let source_entry_idx = top_entry_override.unwrap_or(*idx);
        match stroke {
            Stroke::Straight {
                modifier,
                head,
                tail,
                p1,
                p2,
            } => push_expanded(
                out,
                ExpandedStroke::Straight {
                    modifier: *modifier,
                    head: *head,
                    tail: *tail,
                    p1: *p1,
                    p2: *p2,
                },
                source_entry_idx,
            ),
            Stroke::QuadCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            } => push_expanded(
                out,
                ExpandedStroke::QuadCurve {
                    modifier: *modifier,
                    head: *head,
                    tail: *tail,
                    p1: *p1,
                    p2: *p2,
                    p3: *p3,
                },
                source_entry_idx,
            ),
            Stroke::Bend {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            } => push_expanded(
                out,
                ExpandedStroke::Bend {
                    modifier: *modifier,
                    head: *head,
                    tail: *tail,
                    p1: *p1,
                    p2: *p2,
                    p3: *p3,
                },
                source_entry_idx,
            ),
            Stroke::OtsuCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
            } => push_expanded(
                out,
                ExpandedStroke::OtsuCurve {
                    modifier: *modifier,
                    head: *head,
                    tail: *tail,
                    p1: *p1,
                    p2: *p2,
                    p3: *p3,
                },
                source_entry_idx,
            ),
            Stroke::CubicCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
                p4,
            } => push_expanded(
                out,
                ExpandedStroke::CubicCurve {
                    modifier: *modifier,
                    head: *head,
                    tail: *tail,
                    p1: *p1,
                    p2: *p2,
                    p3: *p3,
                    p4: *p4,
                },
                source_entry_idx,
            ),
            Stroke::VertSweep {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3,
                p4,
            } => push_expanded(
                out,
                ExpandedStroke::VertSweep {
                    modifier: *modifier,
                    head: *head,
                    tail: *tail,
                    p1: *p1,
                    p2: *p2,
                    p3: *p3,
                    p4: *p4,
                },
                source_entry_idx,
            ),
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
                if *sx != 0.0 || *sy != 0.0 || *sx2 != 0.0 || *sy2 != 0.0 {
                    out.used_99_stretch = true;
                }
                if *sx > 100.0 || *sx2 != 0.0 || *sy2 != 0.0 {
                    out.used_99_opt_stretch = true;
                }
                enum LookupPlan {
                    Expand {
                        key: String,
                        parsed: Vec<(usize, Stroke)>,
                    },
                    Cycle(String),
                    Missing(String),
                }
                let plan = match store.resolve_component(name) {
                    ComponentLookup::Direct { resolved_key, kage } => {
                        if visiting.contains(resolved_key) {
                            LookupPlan::Cycle(resolved_key.to_string())
                        } else {
                            LookupPlan::Expand {
                                key: resolved_key.to_string(),
                                parsed: parse_kage(kage).into_iter().enumerate().collect(),
                            }
                        }
                    }
                    ComponentLookup::Substituted {
                        source_resolved_key,
                        target_ref,
                        target_resolved_key,
                        kage,
                        rule_index,
                    } => {
                        out.substitutions.push(SubstitutionEvent {
                            requested_ref: name.clone(),
                            source_resolved_key: source_resolved_key.map(str::to_string),
                            target_ref: target_ref.to_string(),
                            target_resolved_key: Some(target_resolved_key.to_string()),
                            rule_index,
                            depth,
                            via_parent: current_parent.map(str::to_string),
                        });
                        if visiting.contains(target_resolved_key) {
                            LookupPlan::Cycle(target_resolved_key.to_string())
                        } else {
                            LookupPlan::Expand {
                                key: target_resolved_key.to_string(),
                                parsed: parse_kage(kage).into_iter().enumerate().collect(),
                            }
                        }
                    }
                    ComponentLookup::MissingSubstitutionTarget {
                        source_resolved_key,
                        target_ref,
                        rule_index,
                    } => {
                        out.substitutions.push(SubstitutionEvent {
                            requested_ref: name.clone(),
                            source_resolved_key: source_resolved_key.map(str::to_string),
                            target_ref: target_ref.to_string(),
                            target_resolved_key: None,
                            rule_index,
                            depth,
                            via_parent: current_parent.map(str::to_string),
                        });
                        LookupPlan::Missing(target_ref.to_string())
                    }
                    ComponentLookup::Missing => LookupPlan::Missing(name.clone()),
                };

                match plan {
                    LookupPlan::Expand { key, parsed } => {
                        let sub_start = out.strokes.len();
                        visiting.insert(key.clone());
                        expand_indexed_into(
                            store,
                            &parsed,
                            max_depth,
                            depth + 1,
                            Some(source_entry_idx),
                            Some(key.as_str()),
                            visiting,
                            out,
                        );
                        visiting.remove(&key);
                        let sub_slice = &mut out.strokes[sub_start..];
                        apply_component_mapping(
                            sub_slice, *sx, *sy, *x1, *y1, *x2, *y2, *sx2, *sy2, *opt,
                        );
                    }
                    LookupPlan::Cycle(cycle_key) => {
                        out.truncated_depth = true;
                        out.cycle_refs.push(cycle_key);
                    }
                    LookupPlan::Missing(missing_name) => {
                        out.missing_refs.push(missing_name);
                    }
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
                apply_box_transform(&mut out.strokes[start_idx..], *kind, *x1, *y1, *x2, *y2);
            }
            Stroke::FillShape {
                kind,
                points,
                cutout,
            } => push_expanded(
                out,
                ExpandedStroke::FillShape {
                    kind: *kind,
                    points: points.clone(),
                    cutout: *cutout,
                },
                source_entry_idx,
            ),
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

pub(crate) struct ComponentMapper {
    dp_x: f64,
    dp_y: f64,
    sp_x: f64,
    sp_y: f64,
    warp_x: bool,
    warp_y: bool,
    x_lo: f64,
    x_hi: f64,
    y_lo: f64,
    y_hi: f64,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
}

impl ComponentMapper {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn from_bounds(
        sx: f64,
        sy: f64,
        x1: f64,
        y1: f64,
        x2: f64,
        y2: f64,
        sx2: f64,
        sy2: f64,
        child_bounds: Option<(f64, f64, f64, f64)>,
    ) -> Self {
        let dp_x = (if sx > 100.0 { sx - 200.0 } else { sx }) + 100.0;
        let dp_y = sy + 100.0;
        let sp_x = sx2 + 100.0;
        let sp_y = sy2 + 100.0;
        let warp_x = (dp_x - sp_x).abs() > 1e-6;
        let warp_y = (dp_y - sp_y).abs() > 1e-6;

        let (min_x, max_x, min_y, max_y) = if warp_x || warp_y {
            child_bounds.unwrap_or((0.0, 200.0, 0.0, 200.0))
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

        Self {
            dp_x,
            dp_y,
            sp_x,
            sp_y,
            warp_x,
            warp_y,
            x_lo,
            x_hi,
            y_lo,
            y_hi,
            x1,
            y1,
            x2,
            y2,
        }
    }

    pub(crate) fn map_point(&self, mut pt: Point2) -> Point2 {
        if self.warp_x {
            pt.x = piecewise_stretch(self.dp_x, self.sp_x, pt.x, self.x_lo, self.x_hi);
        }
        if self.warp_y {
            pt.y = piecewise_stretch(self.dp_y, self.sp_y, pt.y, self.y_lo, self.y_hi);
        }
        Point2::new(
            self.x1 + (pt.x / 200.0) * (self.x2 - self.x1),
            self.y1 + (pt.y / 200.0) * (self.y2 - self.y1),
        )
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
    let bounds = bx0.is_finite().then_some((bx0, bx1, by0, by1));
    let mapper = ComponentMapper::from_bounds(sx, sy, x1, y1, x2, y2, sx2, sy2, bounds);

    for stroke in strokes.iter_mut() {
        stroke.map_points(|pt| mapper.map_point(pt));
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

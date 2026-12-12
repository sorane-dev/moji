use std::collections::{HashMap, HashSet};

use crate::model::{
    ComponentRef, KageEntry, KageGlyph, KageStroke, Point, StrokeKind, TransformDirective,
    KAGE_CANVAS_SIZE,
};
use crate::parser::parse_kage_lossy;

pub trait ComponentStore {
    fn get(&self, name: &str) -> Option<&str>;
}

#[derive(Debug, Clone, Default)]
pub struct MemoryComponentStore {
    entries: HashMap<String, String>,
}

impl MemoryComponentStore {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn insert(&mut self, name: impl Into<String>, kage: impl Into<String>) {
        self.entries.insert(name.into(), kage.into());
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub fn contains(&self, name: &str) -> bool {
        self.get(name).is_some()
    }

    pub fn iter(&self) -> impl Iterator<Item = (&String, &String)> {
        self.entries.iter()
    }
}

impl ComponentStore for MemoryComponentStore {
    fn get(&self, name: &str) -> Option<&str> {
        if let Some(v) = self.entries.get(name) {
            return Some(v.as_str());
        }
        if let Some((base, _ver)) = name.rsplit_once('@') {
            return self.entries.get(base).map(|s| s.as_str());
        }
        None
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct ExpandedStroke {
    pub stroke: KageStroke,
    pub source_entry_idx: usize,
}

#[derive(Debug, Clone, Copy)]
struct AffineBox {
    x1: f32,
    y1: f32,
    x2: f32,
    y2: f32,
}

impl AffineBox {
    fn map_point(&self, p: Point) -> Point {
        let sx = (self.x2 - self.x1) / KAGE_CANVAS_SIZE;
        let sy = (self.y2 - self.y1) / KAGE_CANVAS_SIZE;
        Point::new(self.x1 + p.x * sx, self.y1 + p.y * sy)
    }

    fn compose(&self, inner: &AffineBox) -> AffineBox {
        let p1 = self.map_point(Point::new(inner.x1, inner.y1));
        let p2 = self.map_point(Point::new(inner.x2, inner.y2));
        AffineBox {
            x1: p1.x,
            y1: p1.y,
            x2: p2.x,
            y2: p2.y,
        }
    }
}

pub fn resolve_glyph(
    glyph: &KageGlyph,
    store: &dyn ComponentStore,
    max_depth: usize,
) -> Vec<ExpandedStroke> {
    let mut out = Vec::new();
    let mut visiting = HashSet::new();
    let root_box = AffineBox {
        x1: 0.0,
        y1: 0.0,
        x2: KAGE_CANVAS_SIZE,
        y2: KAGE_CANVAS_SIZE,
    };
    resolve_entries(
        &glyph.entries,
        store,
        root_box,
        None,
        0,
        max_depth,
        &mut visiting,
        &mut out,
    );
    out
}

#[allow(clippy::too_many_arguments)]
fn resolve_entries(
    entries: &[KageEntry],
    store: &dyn ComponentStore,
    bbox: AffineBox,
    top_entry_override: Option<usize>,
    depth: usize,
    max_depth: usize,
    visiting: &mut HashSet<String>,
    out: &mut Vec<ExpandedStroke>,
) {
    let start_idx = out.len();
    for (idx, entry) in entries.iter().enumerate() {
        let source_entry_idx = top_entry_override.unwrap_or(idx);
        match entry {
            KageEntry::Stroke(stroke) => {
                let mut mapped = stroke.clone();
                for p in &mut mapped.points {
                    *p = bbox.map_point(*p);
                }
                out.push(ExpandedStroke {
                    stroke: mapped,
                    source_entry_idx,
                });
            }
            KageEntry::Component(comp) => {
                if depth >= max_depth {
                    continue;
                }
                let base_name = comp.name.as_str();
                if visiting.contains(base_name) {
                    continue;
                }
                let Some(raw_comp) = store.get(base_name) else {
                    continue;
                };
                let (parsed, _) = parse_kage_lossy(raw_comp);
                let inner_box = AffineBox {
                    x1: comp.x1,
                    y1: comp.y1,
                    x2: comp.x2,
                    y2: comp.y2,
                };
                let combined_box = bbox.compose(&inner_box);
                visiting.insert(base_name.to_string());
                resolve_entries(
                    &parsed.entries,
                    store,
                    combined_box,
                    Some(source_entry_idx),
                    depth + 1,
                    max_depth,
                    visiting,
                    out,
                );
                visiting.remove(base_name);
            }
            KageEntry::Transform(t) => {
                if !t.is_marker_only {
                    apply_transform_directive(t, bbox, &mut out[start_idx..]);
                }
            }
        }
    }
}

fn apply_transform_directive(
    t: &TransformDirective,
    bbox: AffineBox,
    strokes: &mut [ExpandedStroke],
) {
    let p1 = bbox.map_point(Point::new(t.x1, t.y1));
    let p2 = bbox.map_point(Point::new(t.x2, t.y2));
    let min_x = p1.x.min(p2.x);
    let max_x = p1.x.max(p2.x);
    let min_y = p1.y.min(p2.y);
    let max_y = p1.y.max(p2.y);
    let cx = (min_x + max_x) * 0.5;
    let cy = (min_y + max_y) * 0.5;

    let transform_pt = |pt: Point| -> Point {
        if pt.x < min_x - 1.0 || pt.x > max_x + 1.0 || pt.y < min_y - 1.0 || pt.y > max_y + 1.0 {
            return pt;
        }
        match t.a1 {
            // 0:97 -> flip vertically around box Y center
            97 => Point::new(pt.x, 2.0 * cy - pt.y),
            // 0:98 -> flip horizontally around box X center
            98 => Point::new(2.0 * cx - pt.x, pt.y),
            // 0:99 -> rotate by 90 * a2 degrees clockwise around box center
            99 => {
                let turns = t.a2.rem_euclid(4);
                let dx = pt.x - cx;
                let dy = pt.y - cy;
                match turns {
                    1 => Point::new(cx - dy, cy + dx),
                    2 => Point::new(cx - dx, cy - dy),
                    3 => Point::new(cx + dy, cy - dx),
                    _ => pt,
                }
            }
            _ => pt,
        }
    };

    for item in strokes.iter_mut() {
        for p in &mut item.stroke.points {
            *p = transform_pt(*p);
        }
        // Swap head/tail orientation semantics conservatively only when rotating/flipping 180 deg
        if t.a1 == 98 && matches!(item.stroke.kind, StrokeKind::Straight) && item.stroke.points.len() == 2 {
            // Leave stroke direction intact unless explicitly needed; coordinates carry mirror.
        }
    }
}

pub fn expand_single_component(
    comp: &ComponentRef,
    store: &dyn ComponentStore,
) -> Option<Vec<KageEntry>> {
    let raw = store.get(&comp.name)?;
    let (parsed, _) = parse_kage_lossy(raw);
    let abox = AffineBox {
        x1: comp.x1,
        y1: comp.y1,
        x2: comp.x2,
        y2: comp.y2,
    };
    let mut expanded = Vec::with_capacity(parsed.entries.len());
    for entry in parsed.entries {
        match entry {
            KageEntry::Stroke(mut s) => {
                for p in &mut s.points {
                    *p = abox.map_point(*p);
                }
                expanded.push(KageEntry::Stroke(s));
            }
            KageEntry::Component(mut c) => {
                let p1 = abox.map_point(Point::new(c.x1, c.y1));
                let p2 = abox.map_point(Point::new(c.x2, c.y2));
                c.x1 = p1.x;
                c.y1 = p1.y;
                c.x2 = p2.x;
                c.y2 = p2.y;
                expanded.push(KageEntry::Component(c));
            }
            KageEntry::Transform(mut tr) => {
                if !tr.is_marker_only {
                    let p1 = abox.map_point(Point::new(tr.x1, tr.y1));
                    let p2 = abox.map_point(Point::new(tr.x2, tr.y2));
                    tr.x1 = p1.x;
                    tr.y1 = p1.y;
                    tr.x2 = p2.x;
                    tr.y2 = p2.y;
                }
                expanded.push(KageEntry::Transform(tr));
            }
        }
    }
    Some(expanded)
}

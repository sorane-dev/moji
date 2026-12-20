use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::expand::{
    ComponentLookup, ComponentMapper, ExpandResult, GlyphStore, expand_indexed_strokes,
};
use crate::types::{EndpointCode, ExpandedStroke, Point2, Stroke, TransformKind};

pub const KAGE_CANVAS_SIZE: f32 = 200.0;

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct Point {
    pub x: f32,
    pub y: f32,
}

impl Point {
    pub const fn new(x: f32, y: f32) -> Self {
        Self { x, y }
    }

    pub fn dist(self, other: Self) -> f32 {
        ((self.x - other.x).powi(2) + (self.y - other.y).powi(2)).sqrt()
    }

    pub fn lerp(self, other: Self, t: f32) -> Self {
        Self {
            x: self.x + (other.x - self.x) * t,
            y: self.y + (other.y - self.y) * t,
        }
    }

    #[inline]
    pub const fn to_point2(self) -> Point2 {
        Point2::new(self.x as f64, self.y as f64)
    }

    #[inline]
    pub const fn from_point2(pt: Point2) -> Self {
        Self {
            x: pt.x as f32,
            y: pt.y as f32,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[repr(u8)]
pub enum StrokeKind {
    Straight = 1,
    Curve = 2,
    Bend = 3,
    Otsu = 4,
    Cubic = 6,
    VertCurve = 7,
}

impl StrokeKind {
    pub fn from_raw(raw: u32) -> Option<(Self, bool)> {
        let narrow = raw >= 100;
        let base = raw % 100;
        let kind = match base {
            1 => Self::Straight,
            2 => Self::Curve,
            3 => Self::Bend,
            4 => Self::Otsu,
            6 => Self::Cubic,
            7 => Self::VertCurve,
            _ => return None,
        };
        Some((kind, narrow))
    }

    pub const fn point_count(self) -> usize {
        match self {
            Self::Straight => 2,
            Self::Curve | Self::Bend | Self::Otsu => 3,
            Self::Cubic | Self::VertCurve => 4,
        }
    }

    pub const fn label_ja(self) -> &'static str {
        match self {
            Self::Straight => "直線",
            Self::Curve => "曲線",
            Self::Bend => "折れ",
            Self::Otsu => "乙線",
            Self::Cubic => "複曲線",
            Self::VertCurve => "縦払い",
        }
    }

    pub const fn to_format_kind(self) -> crate::types::StrokeKind {
        match self {
            Self::Straight => crate::types::StrokeKind::Straight,
            Self::Curve => crate::types::StrokeKind::QuadCurve,
            Self::Bend => crate::types::StrokeKind::Bend,
            Self::Otsu => crate::types::StrokeKind::OtsuCurve,
            Self::Cubic => crate::types::StrokeKind::CubicCurve,
            Self::VertCurve => crate::types::StrokeKind::VertSweep,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct KageStroke {
    pub kind: StrokeKind,
    pub head: u32,
    pub tail: u32,
    pub points: Vec<Point>,
    #[serde(default)]
    pub narrow: bool,
}

impl KageStroke {
    pub fn new(kind: StrokeKind, head: u32, tail: u32, points: Vec<Point>) -> Self {
        Self {
            kind,
            head,
            tail,
            points,
            narrow: false,
        }
    }

    pub fn head_shape(&self) -> u32 {
        self.head % 100
    }

    pub fn tail_shape(&self) -> u32 {
        self.tail % 100
    }

    pub fn raw_kind(&self) -> u32 {
        (self.kind as u32) + if self.narrow { 100 } else { 0 }
    }

    pub fn to_format_stroke(&self) -> Option<Stroke> {
        let needed = self.kind.point_count();
        if self.points.len() < needed {
            return None;
        }
        let modifier = if self.narrow { 1 } else { 0 };
        let head = EndpointCode::from_raw(self.head as i32);
        let tail = EndpointCode::from_raw(self.tail as i32);
        let p1 = self.points[0].to_point2();
        let p2 = self.points[1].to_point2();
        Some(match self.kind {
            StrokeKind::Straight => Stroke::Straight {
                modifier,
                head,
                tail,
                p1,
                p2,
            },
            StrokeKind::Curve => Stroke::QuadCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
            },
            StrokeKind::Bend => Stroke::Bend {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
            },
            StrokeKind::Otsu => Stroke::OtsuCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
            },
            StrokeKind::Cubic => Stroke::CubicCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
                p4: self.points[3].to_point2(),
            },
            StrokeKind::VertCurve => Stroke::VertSweep {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
                p4: self.points[3].to_point2(),
            },
        })
    }

    pub fn to_expanded_stroke(&self) -> Option<ExpandedStroke> {
        let needed = self.kind.point_count();
        if self.points.len() < needed {
            return None;
        }
        let modifier = if self.narrow { 1 } else { 0 };
        let head = EndpointCode::from_raw(self.head as i32);
        let tail = EndpointCode::from_raw(self.tail as i32);
        let p1 = self.points[0].to_point2();
        let p2 = self.points[1].to_point2();
        Some(match self.kind {
            StrokeKind::Straight => ExpandedStroke::Straight {
                modifier,
                head,
                tail,
                p1,
                p2,
            },
            StrokeKind::Curve => ExpandedStroke::QuadCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
            },
            StrokeKind::Bend => ExpandedStroke::Bend {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
            },
            StrokeKind::Otsu => ExpandedStroke::OtsuCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
            },
            StrokeKind::Cubic => ExpandedStroke::CubicCurve {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
                p4: self.points[3].to_point2(),
            },
            StrokeKind::VertCurve => ExpandedStroke::VertSweep {
                modifier,
                head,
                tail,
                p1,
                p2,
                p3: self.points[2].to_point2(),
                p4: self.points[3].to_point2(),
            },
        })
    }

    pub fn try_from_expanded_stroke(expanded: &ExpandedStroke) -> Option<Self> {
        let narrow = expanded.modifier() > 0;
        let head = expanded.head().raw.max(0) as u32;
        let tail = expanded.tail().raw.max(0) as u32;
        let (kind, points) = match expanded {
            ExpandedStroke::Straight { p1, p2, .. } => (
                StrokeKind::Straight,
                vec![Point::from_point2(*p1), Point::from_point2(*p2)],
            ),
            ExpandedStroke::QuadCurve { p1, p2, p3, .. } => (
                StrokeKind::Curve,
                vec![
                    Point::from_point2(*p1),
                    Point::from_point2(*p2),
                    Point::from_point2(*p3),
                ],
            ),
            ExpandedStroke::Bend { p1, p2, p3, .. } => (
                StrokeKind::Bend,
                vec![
                    Point::from_point2(*p1),
                    Point::from_point2(*p2),
                    Point::from_point2(*p3),
                ],
            ),
            ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => (
                StrokeKind::Otsu,
                vec![
                    Point::from_point2(*p1),
                    Point::from_point2(*p2),
                    Point::from_point2(*p3),
                ],
            ),
            ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => (
                StrokeKind::Cubic,
                vec![
                    Point::from_point2(*p1),
                    Point::from_point2(*p2),
                    Point::from_point2(*p3),
                    Point::from_point2(*p4),
                ],
            ),
            ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => (
                StrokeKind::VertCurve,
                vec![
                    Point::from_point2(*p1),
                    Point::from_point2(*p2),
                    Point::from_point2(*p3),
                    Point::from_point2(*p4),
                ],
            ),
            ExpandedStroke::FillShape { .. } => return None,
        };
        Some(Self {
            kind,
            head,
            tail,
            points,
            narrow,
        })
    }

    pub fn from_expanded_stroke(expanded: &ExpandedStroke) -> Self {
        Self::try_from_expanded_stroke(expanded).unwrap_or_else(|| {
            Self::new(
                StrokeKind::Straight,
                0,
                0,
                vec![Point::new(0.0, 0.0), Point::new(0.0, 0.0)],
            )
        })
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ComponentRef {
    pub a1: i32,
    pub a2: i32,
    pub x1: f32,
    pub y1: f32,
    pub x2: f32,
    pub y2: f32,
    pub name: String,
    #[serde(default)]
    pub stretch: Option<[f32; 3]>,
}

impl ComponentRef {
    pub fn to_format_stroke(&self) -> Option<Stroke> {
        if self.name.trim().is_empty() {
            return None;
        }
        let (opt, sx2, sy2) = self
            .stretch
            .map(|[opt, sx2, sy2]| (f64::from(opt), f64::from(sx2), f64::from(sy2)))
            .unwrap_or((0.0, 0.0, 0.0));
        Some(Stroke::ComponentRef {
            sx: f64::from(self.a1),
            sy: f64::from(self.a2),
            x1: f64::from(self.x1),
            y1: f64::from(self.y1),
            x2: f64::from(self.x2),
            y2: f64::from(self.y2),
            name: self.name.clone(),
            sx2,
            sy2,
            opt,
        })
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct TransformDirective {
    pub a1: i32,
    pub a2: i32,
    pub x1: f32,
    pub y1: f32,
    pub x2: f32,
    pub y2: f32,
    pub is_marker_only: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub extra_points: Vec<Point>,
}

impl TransformDirective {
    pub fn to_format_stroke(&self) -> Option<Stroke> {
        if self.is_marker_only {
            return None;
        }
        if self.a1 == 96 || self.a1 == 94 {
            let kind = match self.a2 {
                0 => crate::types::FillShapeKind::Rect,
                1 => crate::types::FillShapeKind::Ellipse,
                2 => crate::types::FillShapeKind::Polygon,
                _ => return None,
            };
            let mut points = Vec::with_capacity(2 + self.extra_points.len());
            points.push(Point2::new(f64::from(self.x1), f64::from(self.y1)));
            points.push(Point2::new(f64::from(self.x2), f64::from(self.y2)));
            for p in &self.extra_points {
                points.push(p.to_point2());
            }
            if kind == crate::types::FillShapeKind::Polygon && points.len() < 3 {
                return None;
            }
            return Some(Stroke::FillShape {
                kind,
                points,
                cutout: self.a1 == 94,
            });
        }
        let kind = match self.a1 {
            97 => TransformKind::FlipVertical,
            98 => TransformKind::FlipHorizontal,
            99 => match self.a2.rem_euclid(4) {
                1 => TransformKind::Rotate90,
                2 => TransformKind::Rotate180,
                3 => TransformKind::Rotate270,
                _ => return None,
            },
            _ => return None,
        };
        Some(Stroke::Transform {
            kind,
            x1: f64::from(self.x1),
            y1: f64::from(self.y1),
            x2: f64::from(self.x2),
            y2: f64::from(self.y2),
        })
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum KageEntry {
    Stroke(KageStroke),
    Component(ComponentRef),
    Transform(TransformDirective),
}

impl KageEntry {
    pub fn to_format_stroke(&self) -> Option<Stroke> {
        match self {
            Self::Stroke(s) => s.to_format_stroke(),
            Self::Component(c) => c.to_format_stroke(),
            Self::Transform(t) => t.to_format_stroke(),
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct KageGlyph {
    pub entries: Vec<KageEntry>,
}

impl KageGlyph {
    pub fn to_kage_string(&self) -> String {
        self.entries
            .iter()
            .map(entry_to_string)
            .collect::<Vec<_>>()
            .join("$")
    }

    pub fn stroke_count(&self) -> usize {
        self.entries
            .iter()
            .filter(|e| matches!(e, KageEntry::Stroke(_)))
            .count()
    }

    pub fn component_count(&self) -> usize {
        self.entries
            .iter()
            .filter(|e| matches!(e, KageEntry::Component(_)))
            .count()
    }
}

fn fmt_num(v: f32) -> String {
    let rounded = v.round();
    if (v - rounded).abs() < 0.05 {
        format!("{}", rounded as i32)
    } else {
        format!("{v:.1}")
    }
}

pub fn entry_to_string(entry: &KageEntry) -> String {
    match entry {
        KageEntry::Stroke(s) => {
            let mut parts = Vec::with_capacity(3 + s.points.len() * 2);
            parts.push(s.raw_kind().to_string());
            parts.push(s.head.to_string());
            parts.push(s.tail.to_string());
            for p in &s.points {
                parts.push(fmt_num(p.x));
                parts.push(fmt_num(p.y));
            }
            parts.join(":")
        }
        KageEntry::Component(c) => {
            let mut parts = vec![
                "99".to_string(),
                c.a1.to_string(),
                c.a2.to_string(),
                fmt_num(c.x1),
                fmt_num(c.y1),
                fmt_num(c.x2),
                fmt_num(c.y2),
                c.name.clone(),
            ];
            if let Some([s1, s2, s3]) = c.stretch {
                parts.push(fmt_num(s1));
                parts.push(fmt_num(s2));
                parts.push(fmt_num(s3));
            }
            parts.join(":")
        }
        KageEntry::Transform(t) => {
            if t.is_marker_only {
                format!("0:{}:{}:{}", t.a1, t.a2, fmt_num(t.x1))
            } else {
                let mut s = format!(
                    "0:{}:{}:{}:{}:{}:{}",
                    t.a1,
                    t.a2,
                    fmt_num(t.x1),
                    fmt_num(t.y1),
                    fmt_num(t.x2),
                    fmt_num(t.y2)
                );
                for p in &t.extra_points {
                    s.push(':');
                    s.push_str(&fmt_num(p.x));
                    s.push(':');
                    s.push_str(&fmt_num(p.y));
                }
                s
            }
        }
    }
}

#[derive(Debug, Error)]
pub enum KageError {
    #[error("line {index}: invalid stroke type `{raw}`")]
    InvalidStrokeType { index: usize, raw: String },
    #[error("line {index}: expected at least {expected} fields, found {found}")]
    TooFewFields {
        index: usize,
        expected: usize,
        found: usize,
    },
    #[error("line {index}: invalid number `{value}`")]
    InvalidNumber { index: usize, value: String },
}

pub fn parse_kage_doc(input: &str) -> Result<KageGlyph, KageError> {
    let normalized = input.trim();
    if normalized.is_empty() {
        return Ok(KageGlyph::default());
    }
    let mut entries = Vec::new();
    for (idx, raw_line) in normalized.split(['$', '\n']).enumerate() {
        let line = raw_line.trim();
        if line.is_empty() {
            continue;
        }
        entries.push(parse_line(idx, line)?);
    }
    Ok(KageGlyph { entries })
}

pub fn parse_kage_lossy(input: &str) -> (KageGlyph, Vec<String>) {
    let mut entries = Vec::new();
    let mut diagnostics = Vec::new();
    for (idx, raw_line) in input.trim().split(['$', '\n']).enumerate() {
        let line = raw_line.trim();
        if line.is_empty() {
            continue;
        }
        match parse_line(idx, line) {
            Ok(entry) => entries.push(entry),
            Err(err) => diagnostics.push(err.to_string()),
        }
    }
    (KageGlyph { entries }, diagnostics)
}

fn parse_u32(idx: usize, field: &str) -> Result<u32, KageError> {
    if let Ok(v) = field.trim().parse::<u32>() {
        return Ok(v);
    }
    field
        .trim()
        .parse::<f32>()
        .ok()
        .filter(|v| v.is_finite() && *v >= 0.0)
        .map(|v| v.round() as u32)
        .ok_or_else(|| KageError::InvalidNumber {
            index: idx,
            value: field.to_string(),
        })
}

fn parse_i32(idx: usize, field: &str) -> Result<i32, KageError> {
    if let Ok(v) = field.trim().parse::<i32>() {
        return Ok(v);
    }
    field
        .trim()
        .parse::<f32>()
        .ok()
        .filter(|v| v.is_finite())
        .map(|v| v.round() as i32)
        .ok_or_else(|| KageError::InvalidNumber {
            index: idx,
            value: field.to_string(),
        })
}

fn parse_f32(idx: usize, field: &str) -> Result<f32, KageError> {
    field
        .trim()
        .parse::<f32>()
        .ok()
        .filter(|v| v.is_finite())
        .ok_or_else(|| KageError::InvalidNumber {
            index: idx,
            value: field.to_string(),
        })
}

fn parse_line(idx: usize, line: &str) -> Result<KageEntry, KageError> {
    let cols: Vec<&str> = line.split(':').collect();
    if cols.is_empty() {
        return Err(KageError::TooFewFields {
            index: idx,
            expected: 4,
            found: 0,
        });
    }

    let raw_type = cols[0].trim();
    let kind_code = parse_u32(idx, raw_type).map_err(|_| KageError::InvalidStrokeType {
        index: idx,
        raw: raw_type.to_string(),
    })?;

    if kind_code == 0 {
        if cols.len() == 4 {
            let a1 = parse_i32(idx, cols[1]).unwrap_or(-1);
            let a2 = parse_i32(idx, cols[2]).unwrap_or(-1);
            let x1 = parse_f32(idx, cols[3]).unwrap_or(-1.0);
            return Ok(KageEntry::Transform(TransformDirective {
                a1,
                a2,
                x1,
                y1: 0.0,
                x2: KAGE_CANVAS_SIZE,
                y2: KAGE_CANVAS_SIZE,
                is_marker_only: true,
                extra_points: Vec::new(),
            }));
        }
        if cols.len() < 7 {
            return Err(KageError::TooFewFields {
                index: idx,
                expected: 7,
                found: cols.len(),
            });
        }
        let mut extra_points = Vec::new();
        for pair in cols[7..].as_chunks::<2>().0 {
            extra_points.push(Point::new(parse_f32(idx, pair[0])?, parse_f32(idx, pair[1])?));
        }
        return Ok(KageEntry::Transform(TransformDirective {
            a1: parse_i32(idx, cols[1])?,
            a2: parse_i32(idx, cols[2])?,
            x1: parse_f32(idx, cols[3])?,
            y1: parse_f32(idx, cols[4])?,
            x2: parse_f32(idx, cols[5])?,
            y2: parse_f32(idx, cols[6])?,
            is_marker_only: false,
            extra_points,
        }));
    }

    if kind_code == 99 {
        if cols.len() < 8 {
            return Err(KageError::TooFewFields {
                index: idx,
                expected: 8,
                found: cols.len(),
            });
        }
        let stretch = if cols.len() >= 11 {
            Some([
                parse_f32(idx, cols[8])?,
                parse_f32(idx, cols[9])?,
                parse_f32(idx, cols[10])?,
            ])
        } else {
            None
        };
        return Ok(KageEntry::Component(ComponentRef {
            a1: parse_i32(idx, cols[1])?,
            a2: parse_i32(idx, cols[2])?,
            x1: parse_f32(idx, cols[3])?,
            y1: parse_f32(idx, cols[4])?,
            x2: parse_f32(idx, cols[5])?,
            y2: parse_f32(idx, cols[6])?,
            name: cols[7].trim().to_string(),
            stretch,
        }));
    }

    let Some((kind, narrow)) = StrokeKind::from_raw(kind_code) else {
        return Err(KageError::InvalidStrokeType {
            index: idx,
            raw: raw_type.to_string(),
        });
    };

    let n_pts = kind.point_count();
    let expected = 3 + n_pts * 2;
    if cols.len() < expected {
        return Err(KageError::TooFewFields {
            index: idx,
            expected,
            found: cols.len(),
        });
    }

    let head = parse_u32(idx, cols[1])?;
    let tail = parse_u32(idx, cols[2])?;
    let mut points = Vec::with_capacity(n_pts);
    for p in 0..n_pts {
        let x = parse_f32(idx, cols[3 + p * 2])?;
        let y = parse_f32(idx, cols[4 + p * 2])?;
        points.push(Point::new(x, y));
    }

    Ok(KageEntry::Stroke(KageStroke {
        kind,
        head,
        tail,
        points,
        narrow,
    }))
}

#[derive(Debug, Clone, PartialEq)]
pub struct ResolvedStroke {
    pub stroke: KageStroke,
    pub source_entry_idx: usize,
}

/// Expand an editable `KageGlyph` through the canonical KAGE expander while preserving source indices.
pub fn expand_doc_glyph<S: GlyphStore + ?Sized>(
    glyph: &KageGlyph,
    store: &S,
    max_depth: usize,
) -> ExpandResult {
    let indexed: Vec<(usize, Stroke)> = glyph
        .entries
        .iter()
        .enumerate()
        .filter_map(|(idx, entry)| entry.to_format_stroke().map(|s| (idx, s)))
        .collect();
    expand_indexed_strokes(store, &indexed, max_depth)
}

/// Resolve an editable `KageGlyph` into expanded editable strokes tagged by source entry index.
pub fn resolve_glyph<S: GlyphStore + ?Sized>(
    glyph: &KageGlyph,
    store: &S,
    max_depth: usize,
) -> Vec<ResolvedStroke> {
    let expanded = expand_doc_glyph(glyph, store, max_depth);
    expanded
        .strokes
        .iter()
        .zip(expanded.source_entry_indices.iter().copied())
        .filter_map(|(stroke, source_entry_idx)| {
            KageStroke::try_from_expanded_stroke(stroke).map(|s| ResolvedStroke {
                stroke: s,
                source_entry_idx,
            })
        })
        .collect()
}

/// Expand a single `ComponentRef` one level into mapped `KageEntry` values.
///
/// Applies full `99:` piecewise-linear stretch mapping before affine box scaling so interactive
/// component unfolding in the Web editor matches rendered outlines.
pub fn expand_single_component<S: GlyphStore + ?Sized>(
    comp: &ComponentRef,
    store: &S,
) -> Option<Vec<KageEntry>> {
    let raw = match store.resolve_component(&comp.name) {
        ComponentLookup::Direct { kage, .. } | ComponentLookup::Substituted { kage, .. } => kage,
        ComponentLookup::MissingSubstitutionTarget { .. } | ComponentLookup::Missing => {
            return None;
        }
    };
    let (parsed, _) = parse_kage_lossy(raw);

    let (opt, sx2, sy2) = comp
        .stretch
        .map(|[opt, sx2, sy2]| (f64::from(opt), f64::from(sx2), f64::from(sy2)))
        .unwrap_or((0.0, 0.0, 0.0));
    let _ = opt;

    let mut bx0 = f64::INFINITY;
    let mut bx1 = f64::NEG_INFINITY;
    let mut by0 = f64::INFINITY;
    let mut by1 = f64::NEG_INFINITY;
    let expanded_for_bounds = expand_doc_glyph(&parsed, store, 16);
    for s in &expanded_for_bounds.strokes {
        for pt in s.all_points() {
            bx0 = bx0.min(pt.x);
            bx1 = bx1.max(pt.x);
            by0 = by0.min(pt.y);
            by1 = by1.max(pt.y);
        }
    }
    let child_bounds = bx0.is_finite().then_some((bx0, bx1, by0, by1));

    let mapper = ComponentMapper::from_bounds(
        f64::from(comp.a1),
        f64::from(comp.a2),
        f64::from(comp.x1),
        f64::from(comp.y1),
        f64::from(comp.x2),
        f64::from(comp.y2),
        sx2,
        sy2,
        child_bounds,
    );

    let mut expanded = Vec::with_capacity(parsed.entries.len());
    for entry in parsed.entries {
        match entry {
            KageEntry::Stroke(mut s) => {
                for p in &mut s.points {
                    *p = Point::from_point2(mapper.map_point(p.to_point2()));
                }
                expanded.push(KageEntry::Stroke(s));
            }
            KageEntry::Component(mut c) => {
                let p1 =
                    Point::from_point2(mapper.map_point(Point2::new(c.x1 as f64, c.y1 as f64)));
                let p2 =
                    Point::from_point2(mapper.map_point(Point2::new(c.x2 as f64, c.y2 as f64)));
                c.x1 = p1.x;
                c.y1 = p1.y;
                c.x2 = p2.x;
                c.y2 = p2.y;
                expanded.push(KageEntry::Component(c));
            }
            KageEntry::Transform(mut tr) => {
                if !tr.is_marker_only {
                    let p1 = Point::from_point2(
                        mapper.map_point(Point2::new(tr.x1 as f64, tr.y1 as f64)),
                    );
                    let p2 = Point::from_point2(
                        mapper.map_point(Point2::new(tr.x2 as f64, tr.y2 as f64)),
                    );
                    tr.x1 = p1.x;
                    tr.y1 = p1.y;
                    tr.x2 = p2.x;
                    tr.y2 = p2.y;
                    for p in &mut tr.extra_points {
                        *p = Point::from_point2(mapper.map_point(p.to_point2()));
                    }
                }
                expanded.push(KageEntry::Transform(tr));
            }
        }
    }
    Some(expanded)
}

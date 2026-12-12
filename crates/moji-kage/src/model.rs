use serde::{Deserialize, Serialize};
use thiserror::Error;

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
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ComponentRef {
    pub a1: u32,
    pub a2: u32,
    pub x1: f32,
    pub y1: f32,
    pub x2: f32,
    pub y2: f32,
    pub name: String,
    #[serde(default)]
    pub stretch: Option<[f32; 3]>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct TransformDirective {
    pub a1: u32,
    pub a2: i32,
    pub x1: f32,
    pub y1: f32,
    pub x2: f32,
    pub y2: f32,
    pub is_marker_only: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum KageEntry {
    Stroke(KageStroke),
    Component(ComponentRef),
    Transform(TransformDirective),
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
                format!("0:{}:{}:{}", t.a1 as i32, t.a2, fmt_num(t.x1))
            } else {
                format!(
                    "0:{}:{}:{}:{}:{}:{}",
                    t.a1,
                    t.a2,
                    fmt_num(t.x1),
                    fmt_num(t.y1),
                    fmt_num(t.x2),
                    fmt_num(t.y2)
                )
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

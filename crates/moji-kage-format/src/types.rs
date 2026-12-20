use serde::{Deserialize, Serialize};

/// 2D point in the KAGE 200x200 coordinate space (origin top-left, +Y downward).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct Point2 {
    pub x: f64,
    pub y: f64,
}

impl Point2 {
    pub const fn new(x: f64, y: f64) -> Self {
        Self { x, y }
    }
}

/// Decoded KAGE stroke endpoint code (`a2` for head or `a3` for tail).
///
/// The low two decimal digits represent the primary endpoint shape (`base`),
/// while higher digits encode optional modifiers (`opt`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct EndpointCode {
    pub raw: i32,
    pub base: u16,
    pub opt: i32,
}

impl EndpointCode {
    pub fn from_raw(raw: i32) -> Self {
        let base = (raw.unsigned_abs() % 100) as u16;
        let opt = raw / 100;
        Self { raw, base, opt }
    }

    pub fn head_shape(self) -> HeadShape {
        match self.base {
            0 => HeadShape::Open,
            2 => HeadShape::ConnectHoriz,
            7 => HeadShape::ThinStart,
            12 => HeadShape::CornerTopLeft,
            22 => HeadShape::CornerTopRight,
            27 => HeadShape::ThinConnect,
            32 => HeadShape::ConnectVert,
            other => HeadShape::Other(other),
        }
    }

    pub fn tail_shape(self) -> TailShape {
        match self.base {
            0 => TailShape::Open,
            2 => TailShape::ConnectHoriz,
            4 => TailShape::HookLeft,
            5 => TailShape::HookUpRight,
            7 => TailShape::SweepSharp,
            8 => TailShape::DotStop,
            13 => TailShape::CornerBottomLeft,
            23 => TailShape::CornerBottomRight,
            24 => TailShape::CornerBottomRightAlt,
            32 => TailShape::ConnectVert,
            other => TailShape::Other(other),
        }
    }
}

/// Semantic classification of a stroke start endpoint (`a2 % 100`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum HeadShape {
    /// 0: open start (brush entry / standard serif start)
    Open,
    /// 2: horizontal connection (tucked into a vertical/diagonal stroke)
    ConnectHoriz,
    /// 7: thin tapered entry (dots, right sweeps, soft curves)
    ThinStart,
    /// 12: top-left enclosure corner
    CornerTopLeft,
    /// 22: top-right corner shoulder
    CornerTopRight,
    /// 27: thin connected start
    ThinConnect,
    /// 32: vertical/hidden connection
    ConnectVert,
    Other(u16),
}

/// Semantic classification of a stroke end endpoint (`a3 % 100`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum TailShape {
    /// 0: open end (horizontal uroko, vertical stop, or right-sweep flared foot)
    Open,
    /// 2: horizontal connection (no uroko)
    ConnectHoriz,
    /// 4: left-upward hook (はね)
    HookLeft,
    /// 5: upward/rightward hook (上はね)
    HookUpRight,
    /// 7: sharp tapered sweep (左払い / 払い)
    SweepSharp,
    /// 8: teardrop / bulbous stop (点止め)
    DotStop,
    /// 13: bottom-left enclosure corner (with opt=3,4 indicating extended corner)
    CornerBottomLeft,
    /// 23: bottom-right enclosure corner
    CornerBottomRight,
    /// 24: alternate bottom-right corner
    CornerBottomRightAlt,
    /// 32: vertical/hidden connection
    ConnectVert,
    Other(u16),
}

/// Box transform directive encoded as stroke type `0`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum TransformKind {
    /// `0:99:1`: rotate 90 degrees clockwise
    Rotate90,
    /// `0:99:2`: rotate 180 degrees
    Rotate180,
    /// `0:99:3`: rotate 270 degrees clockwise
    Rotate270,
    /// `0:97:*`: flip vertically inside box
    FlipVertical,
    /// `0:98:*`: flip horizontally inside box
    FlipHorizontal,
}

/// Filled geometric primitive kind for pure KAGE extensions `0:96:*` (add) and `0:94:*` (cutout).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum FillShapeKind {
    /// `0:96:0` / `0:94:0`: axis-aligned rectangle defined by two opposite corners
    Rect,
    /// `0:96:1` / `0:94:1`: axis-aligned ellipse inscribed in two opposite corners
    Ellipse,
    /// `0:96:2` / `0:94:2`: closed polygon defined by 3 or more vertices
    Polygon,
}

/// Primitive stroke category (after expanding references and transforms).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum StrokeKind {
    Straight,
    QuadCurve,
    Bend,
    OtsuCurve,
    CubicCurve,
    VertSweep,
    FillShape,
}

/// Parsed KAGE stroke or directive before component expansion.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum Stroke {
    Straight {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
    },
    QuadCurve {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
    },
    Bend {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
    },
    OtsuCurve {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
    },
    CubicCurve {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
        p4: Point2,
    },
    VertSweep {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
        p4: Point2,
    },
    ComponentRef {
        sx: f64,
        sy: f64,
        x1: f64,
        y1: f64,
        x2: f64,
        y2: f64,
        name: String,
        sx2: f64,
        sy2: f64,
        opt: f64,
    },
    Transform {
        kind: TransformKind,
        x1: f64,
        y1: f64,
        x2: f64,
        y2: f64,
    },
    FillShape {
        kind: FillShapeKind,
        points: Vec<Point2>,
        cutout: bool,
    },
}

/// Flattened primitive stroke in the final 200x200 glyph coordinate space.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum ExpandedStroke {
    Straight {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
    },
    QuadCurve {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
    },
    Bend {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
    },
    OtsuCurve {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
    },
    CubicCurve {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
        p4: Point2,
    },
    VertSweep {
        modifier: i32,
        head: EndpointCode,
        tail: EndpointCode,
        p1: Point2,
        p2: Point2,
        p3: Point2,
        p4: Point2,
    },
    FillShape {
        kind: FillShapeKind,
        points: Vec<Point2>,
        cutout: bool,
    },
}

impl ExpandedStroke {
    #[inline]
    pub fn is_fill_shape(&self) -> bool {
        matches!(self, Self::FillShape { .. })
    }

    #[inline]
    pub fn is_cutout(&self) -> bool {
        matches!(self, Self::FillShape { cutout: true, .. })
    }

    pub fn kind(&self) -> StrokeKind {
        match self {
            Self::Straight { .. } => StrokeKind::Straight,
            Self::QuadCurve { .. } => StrokeKind::QuadCurve,
            Self::Bend { .. } => StrokeKind::Bend,
            Self::OtsuCurve { .. } => StrokeKind::OtsuCurve,
            Self::CubicCurve { .. } => StrokeKind::CubicCurve,
            Self::VertSweep { .. } => StrokeKind::VertSweep,
            Self::FillShape { .. } => StrokeKind::FillShape,
        }
    }

    pub fn modifier(&self) -> i32 {
        match self {
            Self::Straight { modifier, .. }
            | Self::QuadCurve { modifier, .. }
            | Self::Bend { modifier, .. }
            | Self::OtsuCurve { modifier, .. }
            | Self::CubicCurve { modifier, .. }
            | Self::VertSweep { modifier, .. } => *modifier,
            Self::FillShape { .. } => 0,
        }
    }

    pub fn head(&self) -> EndpointCode {
        match self {
            Self::Straight { head, .. }
            | Self::QuadCurve { head, .. }
            | Self::Bend { head, .. }
            | Self::OtsuCurve { head, .. }
            | Self::CubicCurve { head, .. }
            | Self::VertSweep { head, .. } => *head,
            Self::FillShape { .. } => EndpointCode::from_raw(0),
        }
    }

    pub fn tail(&self) -> EndpointCode {
        match self {
            Self::Straight { tail, .. }
            | Self::QuadCurve { tail, .. }
            | Self::Bend { tail, .. }
            | Self::OtsuCurve { tail, .. }
            | Self::CubicCurve { tail, .. }
            | Self::VertSweep { tail, .. } => *tail,
            Self::FillShape { .. } => EndpointCode::from_raw(0),
        }
    }

    pub fn start_point(&self) -> Point2 {
        match self {
            Self::Straight { p1, .. }
            | Self::QuadCurve { p1, .. }
            | Self::Bend { p1, .. }
            | Self::OtsuCurve { p1, .. }
            | Self::CubicCurve { p1, .. }
            | Self::VertSweep { p1, .. } => *p1,
            Self::FillShape { points, .. } => points.first().copied().unwrap_or(Point2::new(0.0, 0.0)),
        }
    }

    pub fn end_point(&self) -> Point2 {
        match self {
            Self::Straight { p2, .. } => *p2,
            Self::QuadCurve { p3, .. } | Self::Bend { p3, .. } | Self::OtsuCurve { p3, .. } => *p3,
            Self::CubicCurve { p4, .. } | Self::VertSweep { p4, .. } => *p4,
            Self::FillShape { points, .. } => points.last().copied().unwrap_or(Point2::new(0.0, 0.0)),
        }
    }

    pub fn all_points(&self) -> Vec<Point2> {
        match self {
            Self::Straight { p1, p2, .. } => vec![*p1, *p2],
            Self::QuadCurve { p1, p2, p3, .. }
            | Self::Bend { p1, p2, p3, .. }
            | Self::OtsuCurve { p1, p2, p3, .. } => vec![*p1, *p2, *p3],
            Self::CubicCurve { p1, p2, p3, p4, .. } | Self::VertSweep { p1, p2, p3, p4, .. } => {
                vec![*p1, *p2, *p3, *p4]
            }
            Self::FillShape { points, .. } => points.clone(),
        }
    }

    pub fn map_points(&mut self, mut f: impl FnMut(Point2) -> Point2) {
        match self {
            Self::Straight { p1, p2, .. } => {
                *p1 = f(*p1);
                *p2 = f(*p2);
            }
            Self::QuadCurve { p1, p2, p3, .. }
            | Self::Bend { p1, p2, p3, .. }
            | Self::OtsuCurve { p1, p2, p3, .. } => {
                *p1 = f(*p1);
                *p2 = f(*p2);
                *p3 = f(*p3);
            }
            Self::CubicCurve { p1, p2, p3, p4, .. } | Self::VertSweep { p1, p2, p3, p4, .. } => {
                *p1 = f(*p1);
                *p2 = f(*p2);
                *p3 = f(*p3);
                *p4 = f(*p4);
            }
            Self::FillShape { points, .. } => {
                for p in points {
                    *p = f(*p);
                }
            }
        }
    }
}

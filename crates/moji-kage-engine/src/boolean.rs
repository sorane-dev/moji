use kurbo::{BezPath, PathEl, Shape};
#[cfg(feature = "boolean-ops")]
use linesweeper::topology::Topology;

use crate::EngineError;

/// Summary metrics for an outline's topology and cleanliness.
#[derive(Debug, Clone, Copy, Default)]
pub struct OutlineStats {
    pub contour_count: usize,
    pub element_count: usize,
    pub outer_contours: usize,
    pub hole_contours: usize,
    pub non_finite_coords: usize,
}

/// Inspect basic contour and segment counts of a glyph outline.
pub fn inspect_outline(path: &BezPath) -> OutlineStats {
    let mut stats = OutlineStats::default();
    let mut sub = BezPath::new();

    for el in path.elements() {
        stats.element_count += 1;
        match el {
            PathEl::MoveTo(p) => {
                if !p.x.is_finite() || !p.y.is_finite() {
                    stats.non_finite_coords += 1;
                }
                if !sub.elements().is_empty() {
                    classify_sub(&sub, &mut stats);
                    sub = BezPath::new();
                }
                sub.move_to(*p);
            }
            PathEl::LineTo(p) => {
                if !p.x.is_finite() || !p.y.is_finite() {
                    stats.non_finite_coords += 1;
                }
                sub.line_to(*p);
            }
            PathEl::QuadTo(p1, p2) => {
                if !p1.x.is_finite() || !p1.y.is_finite() || !p2.x.is_finite() || !p2.y.is_finite()
                {
                    stats.non_finite_coords += 1;
                }
                sub.quad_to(*p1, *p2);
            }
            PathEl::CurveTo(p1, p2, p3) => {
                if !p1.x.is_finite()
                    || !p1.y.is_finite()
                    || !p2.x.is_finite()
                    || !p2.y.is_finite()
                    || !p3.x.is_finite()
                    || !p3.y.is_finite()
                {
                    stats.non_finite_coords += 1;
                }
                sub.curve_to(*p1, *p2, *p3);
            }
            PathEl::ClosePath => {
                sub.close_path();
                classify_sub(&sub, &mut stats);
                sub = BezPath::new();
            }
        }
    }
    if !sub.elements().is_empty() {
        classify_sub(&sub, &mut stats);
    }
    stats
}

fn classify_sub(sub: &BezPath, stats: &mut OutlineStats) {
    stats.contour_count += 1;
    if sub.area() >= 0.0 {
        stats.outer_contours += 1;
    } else {
        stats.hole_contours += 1;
    }
}

/// Remove self-overlaps across closed subpaths using `linesweeper`'s non-zero union.
///
/// Outer contours are emitted with positive area and inner hole contours with negative area.
pub fn remove_overlaps(path: &BezPath) -> Result<BezPath, EngineError> {
    #[cfg(not(feature = "boolean-ops"))]
    {
        let _ = path;
        Err(EngineError::BooleanOp(
            "boolean-ops feature is disabled".into(),
        ))
    }

    #[cfg(feature = "boolean-ops")]
    {
        if path.elements().is_empty() {
            return Ok(BezPath::new());
        }
        let bbox = path.bounding_box();
        let max_abs = bbox
            .min_x()
            .abs()
            .max(bbox.min_y().abs())
            .max(bbox.max_x().abs())
            .max(bbox.max_y().abs());
        if !max_abs.is_finite() {
            return Err(EngineError::BooleanOp(
                "non-finite coordinates in input".into(),
            ));
        }
        let eps = (max_abs * 1e-6).max(1e-4);

        let topology = Topology::<i32>::from_path(path, eps)
            .map_err(|e| EngineError::BooleanOp(format!("{e:?}")))?;
        let contours = topology.contours(|&w| w != 0);

        let mut out = BezPath::new();
        for contour in contours.contours() {
            let mut p = contour.path.clone();
            let is_outer = contour.parent.is_none();
            let area = p.area();
            if (is_outer && area < 0.0) || (!is_outer && area > 0.0) {
                p = p.reverse_subpaths();
            }
            for el in p.elements() {
                out.push(*el);
            }
        }

        Ok(out)
    }
}

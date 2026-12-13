use kurbo::{Affine, BezPath, CubicBez, PathEl, Point, Shape, Vec2};
use write_fonts::tables::glyf::{Glyph, SimpleGlyph};

use crate::FontBuildError;
use crate::metrics::FontMetrics;

#[inline]
fn is_finite_point(p: Point) -> bool {
    p.x.is_finite() && p.y.is_finite()
}

/// Convert a KAGE-space `BezPath` (cubic/quadratic/line, y-down) into a TrueType `Glyph`
/// (quadratic-only, y-up EM coordinates, TrueType CW outer / CCW hole winding).
pub fn bezpath_to_simple_glyph(
    name: &str,
    path: &BezPath,
    metrics: &FontMetrics,
    quad_tolerance_em: f64,
    has_overlaps: bool,
) -> Result<Glyph, FontBuildError> {
    if path.elements().is_empty() {
        return Ok(Glyph::Empty);
    }

    let scale = f64::from(metrics.units_per_em) / 200.0;
    let to_em = Affine::translate(Vec2::new(0.0, f64::from(metrics.ascender)))
        * Affine::scale_non_uniform(scale, -scale);

    let mut em_path = path.clone();
    em_path.apply_affine(to_em);

    // Split subpaths, drop degenerate contours, convert cubics to quadratics.
    let mut quad_path = BezPath::new();
    let mut sub_els: Vec<PathEl> = Vec::new();
    let mut cursor = Point::ZERO;
    let mut sub_start = Point::ZERO;
    let mut in_sub = false;

    let flush_sub = |els: &mut Vec<PathEl>, start: Point, out: &mut BezPath| {
        while matches!(els.last(), Some(PathEl::LineTo(p)) if (*p - start).hypot() < 0.5) {
            els.pop();
        }
        if els.len() < 3 {
            els.clear();
            return;
        }
        let mut sub = BezPath::new();
        for el in els.iter() {
            sub.push(*el);
        }
        sub.close_path();
        let area = sub.area();
        if !area.is_finite() || area.abs() < 4.0 {
            els.clear();
            return;
        }
        let bb = sub.bounding_box();
        if !bb.width().is_finite()
            || !bb.height().is_finite()
            || (bb.width() < 0.5 && bb.height() < 0.5)
        {
            els.clear();
            return;
        }
        for el in sub.elements() {
            out.push(*el);
        }
        els.clear();
    };

    for el in em_path.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                if in_sub {
                    flush_sub(&mut sub_els, sub_start, &mut quad_path);
                }
                if !is_finite_point(p) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite MoveTo coordinate".into(),
                    });
                }
                sub_els.push(PathEl::MoveTo(p));
                cursor = p;
                sub_start = p;
                in_sub = true;
            }
            PathEl::LineTo(p) => {
                if !is_finite_point(p) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite LineTo coordinate".into(),
                    });
                }
                if !in_sub {
                    sub_els.push(PathEl::MoveTo(p));
                    sub_start = p;
                    cursor = p;
                    in_sub = true;
                } else if (p - cursor).hypot() >= 0.5 {
                    sub_els.push(PathEl::LineTo(p));
                    cursor = p;
                }
            }
            PathEl::QuadTo(p1, p2) => {
                if !is_finite_point(p1) || !is_finite_point(p2) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite QuadTo coordinate".into(),
                    });
                }
                if !in_sub {
                    sub_els.push(PathEl::MoveTo(p2));
                    sub_start = p2;
                    in_sub = true;
                } else {
                    sub_els.push(PathEl::QuadTo(p1, p2));
                }
                cursor = p2;
            }
            PathEl::CurveTo(p1, p2, p3) => {
                if !is_finite_point(p1) || !is_finite_point(p2) || !is_finite_point(p3) {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite CurveTo coordinate".into(),
                    });
                }
                if !in_sub {
                    sub_els.push(PathEl::MoveTo(p3));
                    sub_start = p3;
                    in_sub = true;
                } else {
                    let cb = CubicBez::new(cursor, p1, p2, p3);
                    for (_, _, qp) in cb.to_quads(quad_tolerance_em.max(0.1)) {
                        sub_els.push(PathEl::QuadTo(qp.p1, qp.p2));
                    }
                }
                cursor = p3;
            }
            PathEl::ClosePath => {
                if in_sub {
                    flush_sub(&mut sub_els, sub_start, &mut quad_path);
                    in_sub = false;
                }
            }
        }
    }
    if in_sub {
        flush_sub(&mut sub_els, sub_start, &mut quad_path);
    }

    if quad_path.elements().is_empty() {
        return Ok(Glyph::Empty);
    }

    let mut simple =
        SimpleGlyph::from_bezpath(&quad_path).map_err(|e| FontBuildError::InvalidGlyph {
            name: name.to_string(),
            reason: format!("{e:?}"),
        })?;
    simple.overlaps = has_overlaps;
    Ok(Glyph::Simple(simple))
}

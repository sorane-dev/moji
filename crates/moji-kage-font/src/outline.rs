use kurbo::{Affine, BezPath, CubicBez, PathEl, Point, Shape, Vec2};
use write_fonts::tables::glyf::{Glyph, SimpleGlyph};

use crate::FontBuildError;
use crate::metrics::FontMetrics;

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
    let mut current_sub = BezPath::new();
    let mut cursor = Point::ZERO;
    let mut sub_start = Point::ZERO;
    let mut in_sub = false;

    let flush_sub = |sub: &BezPath, out: &mut BezPath| {
        if sub.elements().len() < 3 {
            return;
        }
        let area = sub.area();
        if !area.is_finite() || area.abs() < 4.0 {
            return;
        }
        for el in sub.elements() {
            out.push(*el);
        }
    };

    for el in em_path.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                if in_sub {
                    current_sub.close_path();
                    flush_sub(&current_sub, &mut quad_path);
                    current_sub = BezPath::new();
                }
                if !p.x.is_finite() || !p.y.is_finite() {
                    return Err(FontBuildError::InvalidGlyph {
                        name: name.to_string(),
                        reason: "non-finite MoveTo coordinate".into(),
                    });
                }
                current_sub.move_to(p);
                cursor = p;
                sub_start = p;
                in_sub = true;
            }
            PathEl::LineTo(p) => {
                if !in_sub {
                    current_sub.move_to(p);
                    sub_start = p;
                    in_sub = true;
                } else if (p - cursor).hypot() >= 0.5 {
                    current_sub.line_to(p);
                }
                cursor = p;
            }
            PathEl::QuadTo(p1, p2) => {
                if !in_sub {
                    current_sub.move_to(p2);
                    sub_start = p2;
                    in_sub = true;
                } else {
                    current_sub.quad_to(p1, p2);
                }
                cursor = p2;
            }
            PathEl::CurveTo(p1, p2, p3) => {
                if !in_sub {
                    current_sub.move_to(p3);
                    sub_start = p3;
                    in_sub = true;
                } else {
                    let cb = CubicBez::new(cursor, p1, p2, p3);
                    for (_, _, qp) in cb.to_quads(quad_tolerance_em.max(0.1)) {
                        current_sub.quad_to(qp.p1, qp.p2);
                    }
                }
                cursor = p3;
            }
            PathEl::ClosePath => {
                if in_sub {
                    if (cursor - sub_start).hypot() < 0.5 {
                        // Drop near-zero closing segment cleanly by relying on ClosePath.
                    }
                    current_sub.close_path();
                    flush_sub(&current_sub, &mut quad_path);
                    current_sub = BezPath::new();
                    in_sub = false;
                }
            }
        }
    }
    if in_sub {
        current_sub.close_path();
        flush_sub(&current_sub, &mut quad_path);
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

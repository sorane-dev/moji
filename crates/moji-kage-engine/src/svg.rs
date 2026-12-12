use std::fmt::Write;

use kurbo::{BezPath, PathEl};

/// Convert a `kurbo::BezPath` into an SVG `d` attribute string.
pub fn to_svg_path(path: &BezPath) -> String {
    let mut out = String::new();
    for el in path.elements() {
        match el {
            PathEl::MoveTo(p) => {
                let _ = write!(out, "M{:.2},{:.2} ", p.x, p.y);
            }
            PathEl::LineTo(p) => {
                let _ = write!(out, "L{:.2},{:.2} ", p.x, p.y);
            }
            PathEl::QuadTo(p1, p2) => {
                let _ = write!(out, "Q{:.2},{:.2} {:.2},{:.2} ", p1.x, p1.y, p2.x, p2.y);
            }
            PathEl::CurveTo(p1, p2, p3) => {
                let _ = write!(
                    out,
                    "C{:.2},{:.2} {:.2},{:.2} {:.2},{:.2} ",
                    p1.x, p1.y, p2.x, p2.y, p3.x, p3.y
                );
            }
            PathEl::ClosePath => {
                out.push_str("Z ");
            }
        }
    }
    out.trim_end().to_string()
}

/// Wrap a `kurbo::BezPath` (in 200x200 KAGE space) into a standalone SVG document.
pub fn to_svg_document(path: &BezPath, pixel_size: f64) -> String {
    let d = to_svg_path(path);
    format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="{pixel_size}" height="{pixel_size}">
  <path d="{d}" fill="black" fill-rule="nonzero"/>
</svg>
"#
    )
}

use std::fmt::Write;

use crate::model::Point;
use crate::render::{RenderedGlyph, RenderedStroke};

pub fn contours_to_svg_path(contours: &[Vec<Point>]) -> String {
    let mut d = String::new();
    for poly in contours {
        if poly.len() < 3 {
            continue;
        }
        let _ = write!(d, "M{:.2},{:.2}", poly[0].x, poly[0].y);
        for p in &poly[1..] {
            let _ = write!(d, " L{:.2},{:.2}", p.x, p.y);
        }
        d.push('Z');
    }
    d
}

pub fn stroke_to_svg_path(stroke: &RenderedStroke) -> String {
    contours_to_svg_path(&stroke.contours)
}

pub fn centerline_to_svg_path(stroke: &RenderedStroke) -> String {
    if stroke.centerline.len() < 2 {
        return String::new();
    }
    let mut d = String::new();
    let _ = write!(d, "M{:.2},{:.2}", stroke.centerline[0].x, stroke.centerline[0].y);
    for p in &stroke.centerline[1..] {
        let _ = write!(d, " L{:.2},{:.2}", p.x, p.y);
    }
    d
}

pub fn to_svg(rendered: &RenderedGlyph, size_px: u32) -> String {
    let mut svg = format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="{size_px}" height="{size_px}">"#
    );
    for stroke in &rendered.strokes {
        let d = stroke_to_svg_path(stroke);
        if !d.is_empty() {
            let _ = write!(
                svg,
                r#"<path d="{d}" fill="currentColor" data-entry="{}"/>"#,
                stroke.source_entry_idx
            );
        }
    }
    svg.push_str("</svg>");
    svg
}

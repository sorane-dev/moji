//! Context for a terminal. The pen never gets a glyph index or the
//! location or contours of the target printed letter.
use super::cut::{AXES, Cut};
use crate::AnalyzedStroke;
use kurbo::{Point, Vec2};
use moji_kage_format::ExpandedStroke;

pub struct Center {
    points: Vec<Point>,
    length: f64,
    horizontal: f64,
}
pub struct Neighbors {
    strokes: Vec<Center>,
    length: f64,
    horizontal: f64,
}

impl Neighbors {
    pub fn new(items: &[AnalyzedStroke]) -> Self {
        let mut length = 0.;
        let mut horizontal = 0.;
        let strokes = items
            .iter()
            .map(|a| {
                let points: Vec<_> = a
                    .stroke
                    .all_points()
                    .iter()
                    .map(|v| Point::new(5. * v.x, 5. * v.y))
                    .collect();
                let mut len = 0.;
                let mut horiz = 0.;
                for p in points.windows(2) {
                    let delta = p[1] - p[0];
                    let d = delta.hypot();
                    len += d;
                    horiz += delta.x * delta.x / d.max(0.01);
                }
                length += len;
                horizontal += horiz;
                Center {
                    points,
                    length: len,
                    horizontal: horiz,
                }
            })
            .collect();
        Self {
            strokes,
            length,
            horizontal,
        }
    }

    pub fn cues(&self, a: &AnalyzedStroke, i: usize, cut: &Cut, weight: f64) -> Vec<f32> {
        let s = &self.strokes[i];
        let p = &s.points;
        let n = p.len();
        let dx = p[n - 1] - p[0];
        let tail = p[n - 1] - p[n - 2];
        let dir = tail / tail.hypot().max(0.1);
        let axis = Vec2::from(AXES[cut.kind]);
        let side = Vec2::new(-axis.y, axis.x);
        let at = cut.origin + axis * cut.depth;
        let bias = p[n - 1] - at;
        let mut values = vec![
            weight,
            at.x,
            at.y,
            cut.depth,
            cut.width,
            cut.dir[0].y,
            cut.dir[1].y,
            bias.dot(axis),
            bias.dot(side),
            self.length,
            self.horizontal / self.length.max(1.),
            self.strokes.len() as f64,
            s.length,
            s.horizontal / s.length.max(1.),
            dx.x,
            dx.y,
            dir.x,
            dir.y,
            tail.hypot(),
            a.scale_h,
            a.scale_v,
            a.uroko_scale,
            a.modifier_scale,
            a.stroke.head().raw.rem_euclid(100) as f64,
            f64::from(matches!(a.stroke, ExpandedStroke::Straight { .. })),
            f64::from(matches!(a.stroke, ExpandedStroke::Bend { .. })),
            f64::from(matches!(a.stroke, ExpandedStroke::QuadCurve { .. })),
            f64::from(a.dot_tail_chained),
        ];
        // Distance to the surrounding control polygons at 25 fixed probes.
        // Position them before replacing any tip: order of inference is immaterial.
        let mut probes = [Point::ZERO; 25];
        for (j, pos) in probes.iter_mut().enumerate() {
            *pos =
                at + axis * (-181. + (j % 5) as f64 * 76.) + side * ((j / 5) as f64 * 94. - 188.);
        }
        let mut distance = [172_f64.powi(2); 25];
        for (idx, item) in self.strokes.iter().enumerate() {
            if i == idx {
                continue;
            }
            for seg in item.points.windows(2) {
                let d = seg[1] - seg[0];
                let norm = d.hypot2().max(0.01);
                let projected = seg[0] + d * ((at - seg[0]).dot(d) / norm).clamp(0., 1.);
                if at.distance_squared(projected) > 450. * 450. {
                    continue;
                }
                for (j, q) in probes.iter().enumerate() {
                    let v = *q - seg[0];
                    let delta = v - d * (v.dot(d) / norm).clamp(0., 1.);
                    distance[j] = distance[j].min(delta.hypot2());
                }
            }
        }
        values.extend(distance.map(f64::sqrt));
        values.into_iter().map(|v| v as f32).collect()
    }
}

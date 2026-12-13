//! Optional round-nib model for cursive fitting. Coordinates and radii are in
//! 200-unit KAGE space. No extra fields are read by the KAGE parser.
use moji_kage_format::doc::{KageEntry, KageGlyph, KageStroke, Point, StrokeKind};
use serde::{Deserialize, Serialize};

/// A pen-down run. Adjacent curves share a position and radius by construction.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct BrushPath {
    pub start: Point,
    pub radius: f32,
    pub curves: Vec<BrushCurve>,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct BrushCurve {
    pub c1: Point,
    pub c2: Point,
    pub end: Point,
    pub mid_radius: f32,
    pub end_radius: f32,
}

impl BrushCurve {
    pub fn sample(&self, start: Point, radius: f32, t: f32) -> (Point, f32) {
        let a = start.lerp(self.c1, t);
        let b = self.c1.lerp(self.c2, t);
        let c = self.c2.lerp(self.end, t);
        let p = a.lerp(b, t).lerp(b.lerp(c, t), t);
        let (r0, r1, u) = if t < 0.5 {
            (radius, self.mid_radius, t * 2.)
        } else {
            (self.mid_radius, self.end_radius, t * 2. - 1.)
        };
        (p, r0 + (r1 - r0) * u * u * (3. - 2. * u))
    }
}

/// Ordinary 6:7:8 and 6:32:8 entries, preserving the cubic centerline.
/// Their widths and caps are determined by the receiving renderer.
pub fn centerline_kage(paths: &[BrushPath]) -> KageGlyph {
    let mut entries = Vec::new();
    for path in paths {
        let mut p = path.start;
        for (i, c) in path.curves.iter().enumerate() {
            entries.push(KageEntry::Stroke(KageStroke::new(
                StrokeKind::Cubic,
                if i == 0 { 7 } else { 32 },
                8,
                vec![p, c.c1, c.c2, c.end],
            )));
            p = c.end;
        }
    }
    KageGlyph { entries }
}

/// Composite variable-radius sweeps into a square alpha mask (ink = 255).
/// Sampling depends on control-polygon length and output resolution.
pub fn paint(paths: &[BrushPath], size: usize, ink: &mut [u8]) -> Result<(), &'static str> {
    if size == 0 || size > 4096 || ink.len() != size * size {
        return Err("invalid brush mask dimensions");
    }
    let scale = size as f32 / 200.;
    let point_ok = |p: Point| p.x.abs() <= 800. && p.y.abs() <= 800.;
    let width_ok = |r: f32| r > 0. && r <= 32.;
    for path in paths {
        let (mut start, mut radius) = (path.start, path.radius);
        if !point_ok(start) || !width_ok(radius) || path.curves.is_empty() {
            return Err("invalid brush start");
        }
        for c in &path.curves {
            if ![c.c1, c.c2, c.end].into_iter().all(point_ok)
                || !width_ok(c.mid_radius)
                || !width_ok(c.end_radius)
            {
                return Err("invalid brush curve");
            }
            let length = start.dist(c.c1) + c.c1.dist(c.c2) + c.c2.dist(c.end);
            let n = (length * scale * 2.).ceil().max(8.) as usize;
            for j in 0..=n {
                let (p, r) = c.sample(start, radius, j as f32 / n as f32);
                let (x, y, w) = (p.x * scale - 0.5, p.y * scale - 0.5, r * scale + 0.5);
                let right = ((x + w + 1.) as usize).min(size);
                let bottom = ((y + w + 1.) as usize).min(size);
                let left = (x - w) as usize;
                if left >= right {
                    continue;
                }
                for v in (y - w) as usize..bottom {
                    let dy2 = (v as f32 - y).powi(2);
                    let row = &mut ink[v * size + left..v * size + right];
                    for (i, dst) in row.iter_mut().enumerate() {
                        let d = (((left + i) as f32 - x).powi(2) + dy2).sqrt();
                        let value = ((w - d) * 255.).round() as u8;
                        *dst = (*dst).max(value);
                    }
                }
            }
            (start, radius) = (c.end, c.end_radius);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn width_changes_ink_but_not_kage() {
        let mut paths = vec![BrushPath {
            start: Point::new(10., 100.),
            radius: 2.,
            curves: vec![BrushCurve {
                c1: Point::new(40., 100.),
                c2: Point::new(60., 100.),
                end: Point::new(90., 100.),
                mid_radius: 2.,
                end_radius: 2.,
            }],
        }];
        let raw = centerline_kage(&paths).to_kage_string();
        let mut thin = vec![0; 200 * 200];
        paint(&paths, 200, &mut thin).unwrap();
        paths[0].curves[0].mid_radius = 8.;
        let mut wide = vec![0; 200 * 200];
        paint(&paths, 200, &mut wide).unwrap();
        assert_eq!(thin[105 * 200 + 50], 0);
        assert_eq!(wide[105 * 200 + 50], 255);
        assert_eq!(raw, centerline_kage(&paths).to_kage_string());
        assert_eq!(
            moji_kage_format::doc::parse_kage_doc(&raw).unwrap(),
            centerline_kage(&paths)
        );
        paths[0].radius = f32::NAN;
        assert!(paint(&paths, 200, &mut wide).is_err());
        assert!(paint(&paths, 0, &mut []).is_err());
    }
}

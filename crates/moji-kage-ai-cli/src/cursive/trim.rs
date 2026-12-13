//! Reinspection candidate for unwanted hairlines. Cut the brush paths,
//! never the rendered pixels or the standard KAGE definition.
use super::*;
use moji_kage_format::doc::Point;

pub(super) const SIZE: usize = 384;

// The inner control points of the cubic restricted to [a,b] are the
// polar form evaluated at (a,a,b) and (a,b,b).
pub(super) fn section(start: Point, radius: f32, c: BrushCurve, a: f32, b: f32) -> BrushCurve {
    let blossom = |u, v, w| {
        let p = start.lerp(c.c1, u);
        let q = c.c1.lerp(c.c2, u);
        let r = c.c2.lerp(c.end, u);
        p.lerp(q, v).lerp(q.lerp(r, v), w)
    };
    let (end, end_radius) = c.sample(start, radius, b);
    BrushCurve {
        c1: blossom(a, a, b),
        c2: blossom(a, b, b),
        end,
        mid_radius: c.sample(start, radius, (a + b) * 0.5).1,
        end_radius,
    }
}

pub(super) fn split(paths: &[BrushPath], reference: &[u8]) -> Vec<BrushPath> {
    let supported = |p: Point| {
        let x = (p.x * SIZE as f32 / 200.).floor() as isize;
        let y = (p.y * SIZE as f32 / 200.).floor() as isize;
        (0..SIZE as isize).contains(&x)
            && (0..SIZE as isize).contains(&y)
            && reference[y as usize * SIZE + x as usize] >= 128
    };
    let mut out: Vec<BrushPath> = Vec::new();
    for p in paths {
        let (mut start, mut radius) = (p.start, p.radius);
        let mut connected = false;
        for &c in &p.curves {
            let length = start.dist(c.c1) + c.c1.dist(c.c2) + c.c2.dist(c.end);
            let n = ((4. * length).ceil() as usize).max(8);
            let continues = connected;
            connected = false;
            let mut first = None;
            for j in 0..=n + 1 {
                if j <= n && supported(c.sample(start, radius, j as f32 / n as f32).0) {
                    first.get_or_insert(j);
                    continue;
                }
                let Some(i) = first.take() else { continue };
                if j <= i + 1 {
                    continue;
                }
                let (a, b) = (i as f32 / n as f32, (j - 1) as f32 / n as f32);
                let (point, r) = c.sample(start, radius, a);
                if !continues || i != 0 {
                    out.push(BrushPath {
                        start: point,
                        radius: r,
                        curves: vec![],
                    });
                }
                out.last_mut()
                    .unwrap()
                    .curves
                    .push(section(start, radius, c, a, b));
                connected = j == n + 1;
            }
            start = c.end;
            radius = c.end_radius;
        }
    }
    out
}

pub(super) fn run(paths: &[BrushPath], reference: &[u8]) -> Option<Vec<BrushPath>> {
    let mut candidate = split(paths, reference);
    if candidate.is_empty() {
        return None;
    }
    pen::adjust(&mut candidate, reference, false, &[1.2, 0.7, 0.4, 0.2, 0.1]);
    // If extra subdivision exceeds the editor limits, retry the same fit
    // with longer segments. Never drop a stroke to fit the storage budget.
    for length in [14., 28., f32::INFINITY] {
        let mut trial = candidate.clone();
        for path in &mut trial {
            pen::subdivide(path, length);
        }
        pen::adjust(&mut trial, reference, false, &[0.9, 0.5, 0.3, 0.2, 0.1]);
        let mut trimmed = split(&trial, reference);
        if !trimmed.is_empty()
            && trimmed.len() <= 64
            && trimmed.iter().map(|p| p.curves.len()).sum::<usize>() <= 128
        {
            quantize(&mut trimmed);
            return Some(trimmed);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line() -> BrushPath {
        BrushPath {
            start: Point::new(10., 100.),
            radius: 1.,
            curves: vec![BrushCurve {
                c1: Point::new(70., 100.),
                c2: Point::new(130., 100.),
                end: Point::new(190., 100.),
                mid_radius: 1.,
                end_radius: 1.,
            }],
        }
    }

    #[test]
    fn cut_only_the_unsupported_run() {
        let original = [line()];
        let mut reference = pen::draw(&original, SIZE);
        assert_eq!(split(&original, &reference), original);
        for row in reference.chunks_mut(SIZE) {
            row[SIZE / 2 - 15..SIZE / 2 + 15].fill(0);
        }
        let parts = split(&original, &reference);
        assert_eq!(parts.len(), 2);
        let ink = pen::draw(&parts, SIZE);
        let middle = &ink[SIZE / 2 * SIZE..][..SIZE];
        assert_eq!(middle[SIZE / 2], 0);
        assert_eq!(middle[SIZE / 4], 255);
        assert_eq!(middle[SIZE * 3 / 4], 255);
        assert!(split(&original, &vec![0; SIZE * SIZE]).is_empty());
    }

    #[test]
    fn preserve_the_cubic_when_trimming_ends() {
        let mut path = line();
        path.curves[0].c1.y = 25.;
        path.curves[0].c2.y = 160.;
        let c = path.curves[0];
        let (start, r) = c.sample(path.start, path.radius, 0.25);
        let cut = section(path.start, path.radius, c, 0.25, 0.75);
        for t in [0., 0.2, 0.5, 0.8, 1.] {
            let want = c.sample(path.start, path.radius, 0.25 + 0.5 * t).0;
            assert!(want.dist(cut.sample(start, r, t).0) < 0.0001);
        }
    }
}

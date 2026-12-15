//! Width constraints between nonadjacent points of a narrow passage.
//! Cast a short normal through a spatial index. Use the first intersection
//! on each side, even when we later reject it as part of the same corner.
use super::kana_lens::Loops;
use super::proof_shift::P;

#[derive(Clone, Copy)]
struct Edge {
    start: P,
    delta: P,
    seg: usize,
    t: f64,
    dt: f64,
    arc: f64,
    len: f64,
    ring: usize,
}

fn sample(g: &Loops, x: &[f64]) -> (Vec<Edge>, Vec<f64>) {
    let mut edges = vec![];
    let mut lengths = vec![];
    let mut first = 0;
    for (ring, &len) in g.lengths.iter().enumerate() {
        let mut arc = 0.;
        for i in first..first + len {
            let a = P::at(x, 6 * i);
            let b = P::at(x, 6 * i + 2);
            let c = P::at(x, 6 * i + 4);
            let d = P::at(x, 6 * g.next[i]);
            let approx = (b - a).norm() + (c - b).norm() + (d - c).norm();
            let count = (approx / 1.25).ceil().clamp(2., 64.) as usize;
            let mut start = a;
            for j in 0..count {
                let t = (j + 1) as f64 / count as f64;
                let h = 1. - t;
                let end =
                    a * (h * h * h) + b * (3. * t * h * h) + c * (3. * h * t * t) + d * (t * t * t);
                let delta = end - start;
                let len = delta.norm();
                if len > 1e-6 {
                    edges.push(Edge {
                        start,
                        delta,
                        seg: i,
                        t: j as f64 / count as f64,
                        dt: 1. / count as f64,
                        arc,
                        len,
                        ring,
                    });
                    arc += len;
                }
                start = end;
            }
        }
        lengths.push(arc);
        first += len;
    }
    (edges, lengths)
}

#[derive(Clone, Copy)]
struct Site {
    seg: usize,
    t: f64,
}
impl Site {
    fn pull(&self, g: &Loops, d: P, u: &mut [P]) {
        let i = self.seg;
        let j = g.next[i];
        let a = self.t * self.t * (3. - 2. * self.t);
        u[i] = u[i] + d * (1. - a);
        u[j] = u[j] + d * a;
    }
}
pub struct Neck {
    a: Site,
    b: Site,
    normal: P,
    pub gap: f64,
    pub weight: f64,
}
impl Neck {
    pub fn gradient(&self, g: &Loops) -> Vec<P> {
        let mut u = vec![P::default(); g.next.len()];
        self.b.pull(g, self.normal, &mut u);
        self.a.pull(g, self.normal * (-1.), &mut u);
        u
    }
}

const DIM: usize = 36;
fn index(v: f64) -> usize {
    ((v + 8.) / 4.).floor().clamp(0., DIM as f64 - 1.) as usize
}
fn tiles(a: P, b: P, mut add: impl FnMut(usize)) {
    for j in index(a.1.min(b.1))..=index(a.1.max(b.1)) {
        for i in index(a.0.min(b.0))..=index(a.0.max(b.0)) {
            add(j * DIM + i)
        }
    }
}
fn cross(a: P, b: P) -> f64 {
    a.0 * b.1 - a.1 * b.0
}

pub fn inspect(g: &Loops, x: &[f64], width: f64) -> Vec<Neck> {
    if width < 0.01 {
        return vec![];
    }
    let (edges, lengths) = sample(g, x);
    if edges.len() > 8192 {
        return vec![];
    }
    let mut grid = vec![vec![]; DIM * DIM];
    for (i, e) in edges.iter().enumerate() {
        tiles(e.start, e.start + e.delta, |q| grid[q].push(i));
    }
    let mut out = vec![];
    let radius = 1.24 * width;
    for a in &edges {
        let normal = P(-a.delta.1, a.delta.0) * (1. / a.len);
        let center = a.start + a.delta * 0.5;
        let mut nearest = [None, None];
        let mut dist = [radius; 2];
        tiles(center - normal * radius, center + normal * radius, |q| {
            for &i in &grid[q] {
                let b = &edges[i];
                let det = cross(normal, b.delta);
                if det.abs() < 1e-10 {
                    continue;
                }
                let r = b.start - center;
                let h = cross(r, normal) / det;
                if !(0.0..=1.).contains(&h) {
                    continue;
                }
                let t = cross(r, b.delta) / det;
                let side = usize::from(t > 0.);
                if t.abs() < 1e-6 || t.abs() >= dist[side] {
                    continue;
                }
                nearest[side] = Some((b, h));
                dist[side] = t.abs();
            }
        });
        for (side, hit) in nearest.into_iter().enumerate() {
            let Some((b, h)) = hit else { continue };
            let d = dist[side];
            let align = -a.delta.dot(b.delta) / (a.len * b.len);
            if align < 0.58 {
                continue;
            }
            if a.ring == b.ring {
                let arc = (a.arc + 0.5 * a.len - b.arc - h * b.len).abs();
                if arc.min(lengths[a.ring] - arc) < (2.4 * d).max(3.2) {
                    continue;
                }
            }
            let sign = if side == 0 { -1. } else { 1. };
            // A diagonal gap between two strokes is especially susceptible
            // to an eight-connected ink bridge above half coverage.
            let diag = (2. * normal.0 * normal.1).abs();
            let target = width
                * if side == 1 {
                    1. + 0.21 * diag
                } else {
                    0.94 - 0.13 * diag
                };
            if d >= target {
                continue;
            }
            out.push(Neck {
                a: Site {
                    seg: a.seg,
                    t: a.t + a.dt * 0.5,
                },
                b: Site {
                    seg: b.seg,
                    t: b.t + b.dt * h,
                },
                normal: normal * sign,
                gap: target - d,
                weight: a.len.min(1.2) * align.powi(3),
            });
        }
    }
    out.sort_by(|a, b| (b.gap * b.weight).total_cmp(&(a.gap * a.weight)));
    out.truncate(160);
    out
}

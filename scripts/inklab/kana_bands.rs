//! Changes of local thickness across a closed curve define a quadratic
//! regularizer. Work in the space of meaningful perturbations so that
//! translations cost zero regardless of the number of samples.
use super::{D, Feature, Loops, Span};

#[derive(Clone, Copy, Default)]
struct Point(f64, f64);
impl Point {
    fn sub(self, r: Self) -> Self {
        Self(self.0 - r.0, self.1 - r.1)
    }
    fn add(self, r: Self) -> Self {
        Self(self.0 + r.0, self.1 + r.1)
    }
    fn scale(self, v: f64) -> Self {
        Self(self.0 * v, self.1 * v)
    }
    fn dot(self, r: Self) -> f64 {
        self.0 * r.0 + self.1 * r.1
    }
    fn cross(self, r: Self) -> f64 {
        self.0 * r.1 - self.1 * r.0
    }
    fn norm(self) -> f64 {
        self.dot(self).sqrt()
    }
}
fn blend(t: f64) -> [f64; 4] {
    let u = 1. - t;
    [u * u * u, 3. * u * u * t, 3. * u * t * t, t * t * t]
}
fn path(curve: [Point; 4], t: f64) -> Point {
    curve
        .into_iter()
        .zip(blend(t))
        .fold(Point::default(), |s, (p, w)| s.add(p.scale(w)))
}
struct Edge {
    segment: usize,
    t: f64,
    dt: f64,
    a: Point,
    b: Point,
    normal: Point,
    length: f64,
}
impl Edge {
    fn add(&self, grid: &Loops, weight: &mut [Point], t: f64, n: Point) {
        let t = self.t + t * self.dt;
        for (z, w) in blend(t).iter().enumerate() {
            let k = if z < 3 {
                3 * self.segment + z
            } else {
                3 * grid.next[self.segment]
            };
            weight[k] = weight[k].add(n.scale(*w));
        }
    }
}
fn edges(g: &Loops, x: &[f64]) -> Vec<Edge> {
    let at = |i: usize| Point(x[i], x[i + 1]);
    let mut v = vec![];
    for (i, &k) in g.next.iter().enumerate() {
        let a = 6 * i;
        let p = [at(a), at(a + 2), at(a + 4), at(6 * k)];
        let length = p.windows(2).map(|w| w[1].sub(w[0]).norm()).sum::<f64>();
        let n = (length / 2.1).ceil().clamp(1., 32.) as usize;
        let mut start = p[0];
        for j in 0..n {
            let end = path(p, (j + 1) as f64 / n as f64);
            let tangent = end.sub(start);
            let size = tangent.norm();
            if size > 1e-5 {
                let normal = Point(-tangent.1, tangent.0).scale(1. / size);
                v.push(Edge {
                    segment: i,
                    t: j as f64 / n as f64,
                    dt: 1. / n as f64,
                    a: start,
                    b: tangent,
                    normal,
                    length: size,
                });
            }
            start = end;
        }
    }
    v
}

pub struct Metric {
    n: usize,
    root: Vec<f64>,
}

impl Metric {
    pub fn form(grid: &Loops, x: &[f64], table: &[Span], strength: f64) -> Option<Self> {
        if strength == 0. {
            return Some(Self { n: 0, root: vec![] });
        }
        let e = edges(grid, x);
        let n = table.len();
        if e.len() > 2500 || n > 620 {
            return None;
        }
        let mut gram = vec![0.; n * n];
        for i in 0..n {
            gram[i * n + i] = 1.;
        }
        let mut columns = vec![vec![]; x.len()];
        for (i, d) in table.iter().enumerate() {
            for &(j, v) in &d.0 {
                columns[j].push((i, v));
            }
        }
        let mut feature = vec![0.; n];
        let mut sparse = Vec::with_capacity(48);
        let mut nodes = vec![Point::default(); x.len() / 2];
        for a in &e {
            let p = a.a.add(a.b.scale(0.5));
            let mut nearest = [(22., None), (10., None)];
            for b in &e {
                let det = a.normal.cross(b.b);
                if det.abs() < 1e-9 {
                    continue;
                }
                let u = b.a.sub(p);
                let t = u.cross(a.normal) / det;
                if !(0.0..=1.0).contains(&t) {
                    continue;
                }
                let r = u.cross(b.b) / det;
                let j = usize::from(r > 0.);
                if r.abs() > 1e-5 && r.abs() < nearest[j].0 {
                    nearest[j] = (r.abs(), Some((b, t)));
                }
            }
            for (side, (w, result)) in nearest.into_iter().enumerate() {
                let Some((b, t)) = result else {
                    continue;
                };
                let opposite = -a.normal.dot(b.normal);
                if opposite < 0.12 || w < 0.08 {
                    continue;
                }
                // Regularize relative changes. Protect especially thin
                // positive strokes. Distant whitespace is weak evidence.
                let sigma = if side == 0 {
                    0.07 + 0.145 * w
                } else {
                    0.16 + 0.31 * w
                };
                let scale = (a.length / 3.6).sqrt() * strength * (0.25 + 0.75 * opposite) / sigma;
                let v = a.normal.scale(scale);
                nodes.fill(Point::default());
                a.add(grid, &mut nodes, 0.5, v);
                b.add(grid, &mut nodes, t, v.scale(-1.));
                feature.fill(0.);
                for (i, d) in nodes.iter().enumerate() {
                    if d.0 == 0. && d.1 == 0. {
                        continue;
                    }
                    for (j, q) in [(2 * i, d.0), (2 * i + 1, d.1)] {
                        for &(k, basis) in &columns[j] {
                            feature[k] += basis * q;
                        }
                    }
                }
                sparse.clear();
                for (j, &z) in feature.iter().enumerate() {
                    if z.abs() > 1e-10 {
                        sparse.push((j, z));
                    }
                }
                for (i, &(u, h)) in sparse.iter().enumerate() {
                    for &(j, w) in &sparse[..=i] {
                        gram[u * n + j] += h * w;
                    }
                }
            }
        }
        for i in 0..n {
            let start = i * n;
            for j in 0..=i {
                let mut value = gram[start + j];
                for k in 0..j {
                    value -= gram[start + k] * gram[j * n + k];
                }
                if j == i {
                    if value <= 0. {
                        return None;
                    }
                    gram[start + j] = value.sqrt();
                } else {
                    gram[start + j] = value / gram[j * n + j];
                }
            }
        }
        Some(Self { n, root: gram })
    }
    pub fn transform(&self, input: &mut [Feature]) {
        let n = self.n;
        for i in 0..n {
            let mut row = input[i];
            for (k, u) in input[..i].iter().enumerate() {
                let w = self.root[i * n + k];
                if w == 0. {
                    continue;
                }
                for j in 0..D {
                    row[j] -= w * u[j];
                }
            }
            let w = 1. / self.root[i * n + i];
            input[i] = row.map(|x| x * w);
        }
    }
    pub fn backwards(&self, v: &mut [f64]) {
        let n = self.n;
        for i in (0..n).rev() {
            let z = v[i] / self.root[i * n + i];
            v[i] = z;
            for (k, q) in v[..i].iter_mut().enumerate() {
                *q -= z * self.root[i * n + k];
            }
        }
    }
}

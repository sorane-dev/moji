//! Inspect crossings on the actual 16.16 CFF grid. A coarse polygonal
//! test on a 1000-unit grid can miss loops smaller than a display pixel.
//! Subdivide only overlapping convex hulls and exempt the shared endpoint
//! of consecutive segments. Conservative at unresolved near tangencies.

use super::{kana_lens::Loops, proof_shift::P};
type Arc = [P; 4];
const UNIT: f64 = 1000. / 128. * 65536.;
const MIN: f64 = 0.00002;

#[derive(Clone, Copy)]
struct Box2 {
    lo: P,
    hi: P,
}
impl Box2 {
    fn new(c: Arc) -> Self {
        let mut lo = c[0];
        let mut hi = c[0];
        for a in &c[1..] {
            lo = P(lo.0.min(a.0), lo.1.min(a.1));
            hi = P(hi.0.max(a.0), hi.1.max(a.1));
        }
        Self { lo, hi }
    }
    fn touches(self, b: Self) -> bool {
        self.lo.0 <= b.hi.0 && b.lo.0 <= self.hi.0 && self.lo.1 <= b.hi.1 && b.lo.1 <= self.hi.1
    }
    fn size(self) -> f64 {
        let d = self.hi - self.lo;
        d.0.max(d.1)
    }
}
fn split([a, b, c, d]: Arc) -> (Arc, Arc) {
    let (l, m, n) = ((a + b) * 0.5, (b + c) * 0.5, (c + d) * 0.5);
    let (u, v) = ((l + m) * 0.5, (m + n) * 0.5);
    let p = (u + v) * 0.5;
    ([a, l, u, p], [p, v, n, d])
}

fn side(c: Arc, p: P, axis: P) -> bool {
    let mut distinct = false;
    for a in c {
        let d = a - p;
        if d.dot(d) < 1e-27 {
            continue;
        }
        if d.dot(axis) <= 0. {
            return false;
        }
        distinct = true;
    }
    distinct
}
fn isolated(a: Arc, b: Arc) -> bool {
    // The inner control polygons must be strictly on different
    // sides of a line through the shared knot.
    let p = a[3];
    let head = |v: [P; 3]| -> P {
        for q in v {
            let l = (q - p).norm();
            if l > 1e-14 {
                return (q - p) * (1. / l);
            }
        }
        P::default()
    };
    let axis = head([a[2], a[1], a[0]]) - head([b[1], b[2], b[3]]);
    if side(a, p, axis) && side(b, p, axis * (-1.)) {
        return true;
    }
    // A tangent cusp can have a supporting line even when the two rays
    // coincide. An entire arc strictly departing into one half-plane
    // (except at the shared knot) suffices.
    let d = head([a[2], a[1], a[0]]);
    let perp = P(-d.1, d.0);
    for n in [perp, perp * (-1.)] {
        if ((a[0] - p).dot(n) > 0. || (b[3] - p).dot(n) < 0.)
            && a.iter().all(|v| (*v - p).dot(n) >= 0.)
            && b.iter().all(|v| (*v - p).dot(n) <= 0.)
        {
            return true;
        }
    }
    false
}

fn contact(a: Arc, b: Arc, joint: bool, fuel: &mut usize) -> bool {
    let left = Box2::new(a);
    let right = Box2::new(b);
    if !left.touches(right) || joint && isolated(a, b) {
        return false;
    }
    if *fuel == 0 {
        return true;
    }
    *fuel -= 1;
    let (x, y) = (left.size(), right.size());
    if x.max(y) < MIN {
        return !joint;
    }
    if x >= y {
        let (l, r) = split(a);
        contact(l, b, false, fuel) || contact(r, b, joint, fuel)
    } else {
        let (l, r) = split(b);
        contact(a, l, joint, fuel) || contact(a, r, false, fuel)
    }
}

fn fold(c: Arc, fuel: &mut usize) -> bool {
    let chord = c[3] - c[0];
    let a = chord.dot(c[1] - c[0]);
    let b = chord.dot(c[2] - c[1]);
    let d = chord.dot(c[3] - c[2]);
    if chord.dot(chord) > 1e-24 && a >= 0. && d >= 0. && b + (a * d).max(0.).sqrt() >= 0. {
        return false;
    }
    if Box2::new(c).size() < MIN {
        return false;
    }
    if *fuel == 0 {
        return true;
    }
    *fuel -= 1;
    let (l, r) = split(c);
    contact(l, r, true, fuel) || fold(l, fuel) || fold(r, fuel)
}

fn cubic(g: &Loops, x: &[f64], i: usize) -> Arc {
    let snap = |v: f64| (v * UNIT).round() * (1. / UNIT);
    let at = |j| P(snap(x[j]), snap(x[j + 1]));
    [at(6 * i), at(6 * i + 2), at(6 * i + 4), at(6 * g.next[i])]
}

fn risk(g: &Loops, i: usize, a: Arc, j: usize, b: Arc) -> bool {
    let mut fuel = 4096;
    if i == j {
        return fold(a, &mut fuel);
    }
    if g.next[j] == i {
        return contact(b, a, true, &mut fuel);
    }
    contact(a, b, g.next[i] == j, &mut fuel)
}

pub fn conflicts(g: &Loops, x: &[f64]) -> Vec<(usize, usize)> {
    let all: Vec<_> = (0..g.next.len())
        .map(|i| {
            let a = cubic(g, x, i);
            (a, Box2::new(a))
        })
        .collect();
    let mut out = vec![];
    for (i, &(a, rect)) in all.iter().enumerate() {
        for (j, &(b, other)) in all.iter().enumerate().skip(i) {
            if rect.touches(other) && risk(g, i, a, j, b) {
                out.push((i, j));
                if out.len() >= 32 {
                    return out;
                }
            }
        }
    }
    out
}

pub fn uncross(
    g: &Loops,
    x: &[f64],
    limit: f64,
    clean: impl Fn(&[f64]) -> bool,
) -> Option<Vec<f64>> {
    use super::proof_shift::apply;
    let mut y = x.to_vec();
    let mut list = conflicts(g, &y);
    if list.len() > 10 {
        return None;
    }
    while let Some(&(i, j)) = list.first() {
        let mut options = vec![];
        for k in [i, g.next[i], j, g.next[j]] {
            if !options.contains(&k) {
                options.push(k)
            }
        }
        let mut best = None;
        let mut v = vec![P::default(); g.next.len()];
        'trial: for step in [
            0.019, 0.041, 0.078, 0.126, 0.19, 0.28, 0.41, 0.59, 0.82, 1.0, 1.25,
        ] {
            if step > limit + 1e-6 {
                break;
            }
            for w in 0..24 {
                let phi = std::f64::consts::TAU * w as f64 / 24.;
                let d = P(phi.cos(), phi.sin()) * step;
                for &k in &options {
                    if (P::at(&y, 6 * k) + d - P::at(x, 6 * k)).norm() > limit + 1e-6 {
                        continue;
                    }
                    v[k] = d;
                    let p = apply(g, &y, &v, 1.);
                    v[k] = P::default();
                    if risk(g, i, cubic(g, &p, i), j, cubic(g, &p, j)) {
                        continue;
                    }
                    let next = conflicts(g, &p);
                    if next.len() >= list.len()
                        || next.iter().any(|b| !list.contains(b))
                        || !clean(&p)
                    {
                        continue;
                    }
                    best = Some((p, next));
                    break 'trial;
                }
            }
        }
        // When an almost cusp folds onto its own previous edge,
        // translation may not separate the two rays. Rotate only one
        // handle at a sharp corner, retaining its length. Never use
        // this step to fix a defect introduced by print compensation.
        if best.is_none() && (g.next[i] == j || g.next[j] == i) {
            let k = if g.next[i] == j { j } else { i };
            let p = P::at(&y, 6 * k);
            let mut handles = [6 * k + 2, 6 * g.prev[k] + 4];
            handles.sort_by(|a, b| {
                (P::at(&y, *a) - p)
                    .norm()
                    .total_cmp(&(P::at(&y, *b) - p).norm())
            });
            let u = P::at(&y, handles[0]) - p;
            let v = P::at(&y, handles[1]) - p;
            if u.dot(v) > 0.7 * u.norm() * v.norm() {
                // Search the entire range at quarter-degree increments.
                // A long handle can exhaust the displacement budget
                // within a fraction of a degree of a feasible direction.
                'turn: for step in 1..=80 {
                    let angle = step as f64 * 0.25;
                    for &a in &handles {
                        let h = P::at(&y, a) - p;
                        for phi in [angle.to_radians(), -angle.to_radians()] {
                            let delta = P(
                                h.0 * phi.cos() - h.1 * phi.sin(),
                                h.1 * phi.cos() + h.0 * phi.sin(),
                            ) - h;
                            if delta.norm() > 0.12 {
                                continue;
                            }
                            let mut z = y.clone();
                            delta.write(&mut z, a);
                            let next = conflicts(g, &z);
                            if next.len() < list.len()
                                && !next.iter().any(|v| !list.contains(v))
                                && clean(&z)
                            {
                                best = Some((z, next));
                                break 'turn;
                            }
                        }
                    }
                }
            }
        }
        (y, list) = best?;
    }
    Some(y)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn neighbors() {
        let a = [P(-3., 0.), P(-2., 0.), P(-1., 0.), P(0., 0.)];
        let b = [a[3], P(-1., 0.), P(-2., -0.3), P(-3., -1.)];
        let c = [a[3], P(-1., 0.05), P(-2., -0.3), P(-3., -1.)];
        assert!(!contact(a, b, true, &mut 4096));
        assert!(contact(a, c, true, &mut 4096));
    }
    #[test]
    fn little_loop() {
        let a = [P(0., 0.), P(1., 1.3), P(-1., 1.3), P(0.38, 0.)];
        assert!(fold(a, &mut 4096));
        assert!(!fold(
            [P(0., 0.), P(0., 0.), P(1., 1.), P(1., 1.)],
            &mut 4096
        ));
    }
    #[test]
    fn local_repair() {
        let g = Loops::new(&[5.]).unwrap();
        let x = [
            0., 0., 0., 2., 0., 4., 0., 6., 2., 6., 4., 6., 6., 6., 5.8, 5.98, 5.6, 6.2, 5.4, 6.2,
            6., 5.8, 6., 3., 6., 0., 4., 0., 2., 0.,
        ];
        assert!(!conflicts(&g, &x).is_empty());
        let z = uncross(&g, &x, 1.25, |_| true).unwrap();
        assert!(conflicts(&g, &z).is_empty());
    }
}

//! Print simulation with correction of critical pixels in outline space.
//! Build this as a separate crate so older editable masters stay reproducible.
pub mod ink_saddles;
pub mod kana_lens;
pub mod kana_pressure;
pub mod proof_guard;
pub mod proof_neck;
pub mod proof_shift;

use ink_saddles::Proof;
use kana_lens::{Film, Loops};
use proof_shift::{Kernel, P, apply, dot, jacobian};
use std::cell::RefCell;

#[derive(Clone, Copy)]
struct Plate {
    scale: f64,
    offset: P,
    weight: f64,
}

impl Plate {
    fn transform(&self, p: &[f64]) -> Vec<f64> {
        let center = 64. * (1. - self.scale);
        let shift = [center + self.offset.0, center + self.offset.1];
        p.iter()
            .enumerate()
            .map(|(i, &v)| v * self.scale + shift[i & 1])
            .collect()
    }
}

// Work on a larger sheet for an overhanging mark, without shifting the
// pen position in the font. Each tile starts on an integer pixel boundary.
fn develop(g: &Loops, p: &mut [f64]) -> Vec<f64> {
    if p.iter().all(|v| (0.0..=128.).contains(v)) {
        return Film::paint(g, p, false).alpha;
    }
    wide(g, p)
}

fn wide(g: &Loops, p: &mut [f64]) -> Vec<f64> {
    for v in p.iter_mut() {
        *v += 32.
    }
    let mut image = vec![0.; 192 * 192];
    for y in [0, 96] {
        for x in [0, 96] {
            let off = [x as f64, y as f64];
            let z: Vec<f64> = p.iter().enumerate().map(|(i, &v)| v - off[i & 1]).collect();
            let tile = Film::paint(g, &z, false);
            for j in 0..96 {
                let k = (j + y) * 192 + x;
                image[k..k + 96].copy_from_slice(&tile.alpha[j * 128..j * 128 + 96]);
            }
        }
    }
    image
}

struct Exposure {
    paper: Vec<(Plate, Vec<f64>, Proof, usize)>,
    widths: Vec<proof_neck::Neck>,
    errors: usize,
    primary: usize,
    cost: f64,
}
struct Desk {
    paths: Loops,
    black: usize,
    white: usize,
    plates: Vec<Plate>,
    margin: f64,
    radius: f64,
    limit: f64,
    damping: f64,
    width: f64,
    guard: f64,
    steps: usize,
}
struct Row {
    g: Vec<P>,
    v: Vec<P>,
    demand: f64,
    inv: f64,
    ridge: f64,
    price: f64,
}

impl Desk {
    fn scan(&self, x: &[f64]) -> Exposure {
        let mut out = Exposure {
            paper: vec![],
            widths: proof_neck::inspect(&self.paths, x, self.width),
            errors: 0,
            primary: 0,
            cost: 0.,
        };
        out.cost += out
            .widths
            .iter()
            .map(|w| 0.17 * w.weight * w.gap * w.gap)
            .sum::<f64>();
        for (i, p) in self.plates.iter().enumerate() {
            let mut y = p.transform(x);
            let alpha = develop(&self.paths, &mut y);
            let mut proof = Proof::analyze(&alpha, self.black, self.white, self.margin);
            proof.vents(&alpha, self.guard);
            let count = proof.count(self.black, self.white);
            if i == 0 {
                out.primary = count
            }
            out.errors += count;
            out.cost += p.weight * (proof.residual() + 0.03 * count as f64);
            out.paper.push((*p, y, proof, ink_saddles::frame(&alpha)));
        }
        out
    }
    fn clean(&self, x: &[f64]) -> bool {
        let ids = &self.paths.lengths;
        let data = kana_pressure::reserve(7 + ids.len() + x.len());
        if data.is_null() {
            return false;
        }
        // SAFETY: reserve and solve access a private buffer on this
        // thread. Its length is checked and the pointer is never retained.
        unsafe {
            data.write_bytes(0, 7);
            for (i, &n) in ids.iter().enumerate() {
                data.add(7 + i).write(n as f64)
            }
            data.add(7 + ids.len())
                .copy_from_nonoverlapping(x.as_ptr(), x.len());
            let r = kana_pressure::solve(ids.len(), self.black, 6, 0);
            !r.is_null() && r.read() == 1.
        }
    }
    fn correct(&self, e: &Exposure, k: &Kernel) -> Option<Vec<P>> {
        let mut rows: Vec<Row> = vec![];
        for (p, y, proof, side) in &e.paper {
            for t in &proof.signals {
                let g = jacobian(&self.paths, y, t.pixel, p.scale * t.change.signum(), *side);
                let v = k.smooth(&g);
                let ridge = self.damping / p.weight;
                let norm = dot(&g, &v);
                if norm <= 1.0e-9 {
                    continue;
                }
                rows.push(Row {
                    g,
                    v,
                    demand: t.change.abs(),
                    inv: 1. / (norm + ridge),
                    ridge,
                    price: 0.,
                });
                if rows.len() >= 256 {
                    break;
                }
            }
            if rows.len() >= 256 {
                break;
            }
        }
        for q in &e.widths {
            let g = q.gradient(&self.paths);
            let v = k.smooth(&g);
            let ridge = self.damping / (0.17 * q.weight).max(0.001);
            let norm = dot(&g, &v);
            if norm <= 1.0e-9 {
                continue;
            }
            rows.push(Row {
                g,
                v,
                demand: q.gap,
                inv: 1. / (norm + ridge),
                ridge,
                price: 0.,
            });
        }
        if rows.is_empty() {
            return None;
        }
        // Dual coordinate descent for a minimum displacement field with
        // soft, one-sided constraints on coverage. Reversing traversal
        // reduces order bias when incompatible phases share a knot.
        let mut u = vec![P::default(); self.paths.next.len()];
        for it in 0..12 {
            let mut peak: f64 = 0.;
            for j in 0..rows.len() {
                let i = if it % 2 == 0 { j } else { rows.len() - 1 - j };
                let r = &mut rows[i];
                let error = r.demand - dot(&r.g, &u) - r.ridge * r.price;
                let d = (error * r.inv).max(-r.price);
                peak = peak.max(d.abs());
                r.price += d;
                for (a, &b) in u.iter_mut().zip(&r.v) {
                    *a = *a + b * d
                }
            }
            if peak < 1e-6 {
                break;
            }
        }
        Some(u)
    }
    fn optimize(&self, x: &[f64], relaxed: bool) -> Vec<f64> {
        let mut e = self.scan(x);
        let mut out = vec![e.primary as f64, e.errors as f64, e.cost];
        let mut v = vec![P::default(); self.paths.next.len()];
        let mut shape = x.to_vec();
        let mut steps = 0; // Opening a thin continuous slit may temporarily produce *more*
        // separate islands. Keep the best clean step even if reaching
        // the next one requires passing through a worse intermediate.
        let mut best = (e.primary, e.errors, e.cost, v.clone(), 0);
        if self.steps > 0 && e.cost > 1e-8 {
            let kernel = Kernel::new(&self.paths, x, self.radius);
            for _ in 0..self.steps {
                if e.cost < 1e-8 {
                    break;
                }
                let Some(delta) = self.correct(&e, &kernel) else {
                    break;
                };
                let peak = delta.iter().map(|u| u.norm()).fold(0., f64::max);
                if peak < 2e-5 {
                    break;
                }
                let mut rate = (0.34 / peak).min(1.);
                let mut changed = false;
                for _ in 0..6 {
                    let q: Vec<P> = v
                        .iter()
                        .zip(&delta)
                        .map(|(&a, &d)| {
                            let p = a + d * rate;
                            p * (self.limit / p.norm().max(self.limit))
                        })
                        .collect();
                    let y = apply(&self.paths, x, &q, 1.);
                    rate *= 0.5;
                    if !self.clean(&y) {
                        continue;
                    }
                    let next = self.scan(&y);
                    if relaxed || next.primary <= e.primary && next.cost < e.cost - 1e-9 {
                        v = q;
                        shape = y;
                        e = next;
                        steps += 1;
                        if relaxed && (e.primary, e.errors, e.cost) < (best.0, best.1, best.2) {
                            best = (e.primary, e.errors, e.cost, v.clone(), steps)
                        }
                        changed = true;
                        break;
                    }
                }
                if !changed {
                    break;
                }
            }
        }
        if relaxed && best.4 != steps {
            v = best.3;
            steps = best.4;
            shape = apply(&self.paths, x, &v, 1.);
            e.primary = best.0;
            e.errors = best.1;
            e.cost = best.2;
        }
        out.extend([
            e.primary as f64,
            e.errors as f64,
            e.cost,
            steps as f64,
            v.iter().map(|u| u.norm()).fold(0., f64::max),
            (dot(&v, &v) / v.len() as f64).sqrt(),
        ]);
        out.extend(shape);
        out
    }
    fn run(&self, x: &[f64], retry: bool) -> Vec<f64> {
        let mut out = self.optimize(x, retry);
        if !retry || self.steps == 0 || out[3] == 0. {
            return out;
        }
        let mut pass = Desk {
            paths: self.paths.clone(),
            black: self.black,
            white: self.white,
            plates: vec![self.plates[0]],
            margin: 0.14,
            guard: 0.,
            radius: 1.,
            limit: self.limit,
            damping: self.damping,
            steps: 12,
            width: 0.,
        };
        // The smallest plate can dominate. Retry a failed primary plate
        // independently, first from the current shape and then from the
        // original with different regularity and width. The displacement
        // budget always refers to the original control points.
        for (warm, radius, width) in [
            (true, 0.85, 0.),
            (false, 1., 1.82),
            (false, 4., 1.45),
            (false, 5., 0.),
        ] {
            pass.radius = radius;
            pass.width = width;
            let cand = pass.optimize(if warm { &out[9..] } else { x }, true);
            if cand[3] >= out[3] {
                continue;
            }
            let y = &cand[9..];
            let mut peak: f64 = 0.;
            let mut sum = 0.;
            for i in 0..self.paths.next.len() {
                let v = P::at(y, 6 * i) - P::at(x, 6 * i);
                sum += v.dot(v);
                peak = peak.max(v.norm());
            }
            if peak > self.limit + 1e-8 {
                continue;
            }
            let q = self.scan(y);
            if q.errors > out[1] as usize {
                continue;
            }
            out[3] = q.primary as f64;
            out[4] = q.errors as f64;
            out[5] = q.cost;
            out[6] += cand[6];
            out[7] = peak;
            out[8] = (sum / self.paths.next.len() as f64).sqrt();
            out[9..].copy_from_slice(y);
            if out[3] == 0. {
                break;
            }
        }
        out
    }
}

// The first nine diagnostics describe the actual original and output.
// Extra columns count suspect segment pairs and record the largest change
// in any handle vector. The editor can preserve the untouched original.
fn deliver(d: &Desk, x: &[f64], repair: bool) -> Vec<f64> {
    let g = &d.paths;
    let initial = proof_guard::conflicts(g, x).len();
    let clean = if repair && initial > 0 {
        proof_guard::uncross(g, x, d.limit, |y| d.clean(y))
    } else {
        None
    };
    let start = clean.as_deref().unwrap_or(x);
    let mut result = d.run(start, repair);
    let mut left = proof_guard::conflicts(g, &result[9..]).len();
    let stats = |y: &[f64]| {
        let mut peak: f64 = 0.;
        let mut energy = 0.;
        let mut twist: f64 = 0.;
        let change = |i| P::at(y, i) - P::at(x, i);
        for i in 0..g.next.len() {
            let v = change(6 * i);
            peak = peak.max(v.norm());
            energy += v.dot(v);
            for k in [6 * i + 2, 6 * g.prev[i] + 4] {
                twist = twist.max((change(k) - v).norm());
            }
        }
        (peak, (energy / g.next.len() as f64).sqrt(), twist)
    };
    if repair && (left > 0 || stats(&result[9..]).0 > d.limit + 1e-8) {
        // Back off from an unsafe compensation. Do not rotate handles
        // to accommodate a newly introduced contact.
        let mut best = None;
        for j in (0..16).rev() {
            let q = j as f64 / 16.;
            let z: Vec<f64> = start
                .iter()
                .zip(&result[9..])
                .map(|(&a, &b)| a + q * (b - a))
                .collect();
            if stats(&z).0 > d.limit + 1e-8
                || !d.clean(&z)
                || !proof_guard::conflicts(g, &z).is_empty()
            {
                continue;
            }
            let e = d.scan(&z);
            let score = (e.primary, e.errors, e.cost);
            if best.as_ref().is_none_or(|(old, _)| score < *old) {
                best = Some((score, z))
            }
        }
        if let Some(((a, b, c), z)) = best {
            result[3..6].copy_from_slice(&[a as f64, b as f64, c]);
            result[9..].copy_from_slice(&z);
            left = 0;
        } else {
            result[9..].copy_from_slice(x);
            result.copy_within(0..3, 3);
            result[6] = 0.;
            left = initial;
        }
    }
    if clean.is_some() {
        let prior = d.scan(x);
        result[..3].copy_from_slice(&[prior.primary as f64, prior.errors as f64, prior.cost]);
    }
    let (peak, rms, twist) = stats(&result[9..]);
    result[7] = peak;
    result[8] = rms;
    result.splice(9..9, [initial as f64, left as f64, twist]);
    result
}

fn compute(data: &[f64], rings: usize, b: usize, n: usize, steps: usize) -> Option<Vec<f64>> {
    if !(1..=128).contains(&rings)
        || !(1..=rings).contains(&b)
        || !(1..=32).contains(&n)
        || steps > 16
        || data.len() < 7 + 4 * n + rings + 6
        || !data.iter().all(|v| v.is_finite() && v.abs() <= 250.)
    {
        return None;
    }
    let paths = Loops::new(&data[7 + 4 * n..7 + 4 * n + rings])?;
    let x = &data[7 + 4 * n + rings..];
    let width = data[4];
    let guard = data[6];
    if !(0.0..=0.25).contains(&guard) {
        return None;
    }
    if data[5] != 0. && data[5] != 1. {
        return None;
    }
    let (margin, radius, limit, damping) = (data[0], data[1], data[2], data[3]);
    if x.len() != 6 * paths.next.len()
        || !(0.0..=3.5).contains(&width)
        || !(0.001..=0.4).contains(&margin)
        || !(0.0..=32.).contains(&radius)
        || !(0.01..=2.).contains(&limit)
        || !(1e-6..=1.).contains(&damping)
    {
        return None;
    }
    let mut plates = vec![];
    for s in data[7..7 + 4 * n].chunks_exact(4) {
        if !(0.125..=1.).contains(&s[0])
            || s[1].abs() > 1.
            || s[2].abs() > 1.
            || !(0.01..=64.).contains(&s[3])
        {
            return None;
        }
        plates.push(Plate {
            scale: s[0],
            offset: P(s[1], s[2]),
            weight: s[3],
        })
    }
    let desk = Desk {
        paths,
        black: b,
        white: rings - b,
        plates,
        margin,
        radius,
        limit,
        damping,
        width,
        guard,
        steps,
    };
    let out = deliver(&desk, x, data[5] == 1.);
    out.iter().all(|v| v.is_finite()).then_some(out)
}

thread_local! {
    static BUFFER: RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
}

#[unsafe(no_mangle)]
pub extern "C" fn proofs(length: usize) -> *mut f64 {
    if length > 13000 {
        return std::ptr::null_mut();
    }
    BUFFER.with_borrow_mut(|s| {
        s.resize(length, 0.);
        s.as_mut_ptr()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn refine(rings: usize, b: usize, n: usize, steps: usize) -> *const f64 {
    BUFFER.with_borrow_mut(|s| {
        let Some(out) = compute(s, rings, b, n, steps) else {
            return std::ptr::null();
        };
        *s = out;
        s.as_ptr()
    })
}

// A fixed 192-square print for the editor. 32 pixels of extra paper
// allow viewing an overhang on either side of a 128 square em.
fn card(data: &[f64], rings: usize, b: usize) -> Option<Vec<f64>> {
    if !(1..=128).contains(&rings)
        || !(1..=rings).contains(&b)
        || data.len() < 3 + rings + 6
        || !data.iter().all(|v| v.is_finite() && v.abs() <= 250.)
        || !(0.125..=1.).contains(&data[0])
        || data[1].abs() > 1.
        || data[2].abs() > 1.
    {
        return None;
    }
    let g = Loops::new(&data[3..3 + rings])?;
    if 3 + rings + 6 * g.next.len() != data.len() {
        return None;
    }
    let plate = Plate {
        scale: data[0],
        offset: P(data[1], data[2]),
        weight: 1.,
    };
    let mut p = plate.transform(&data[3 + rings..]);
    let alpha = wide(&g, &mut p);
    let q = Proof::analyze(&alpha, b, rings - b, 0.10);
    let mut result = vec![q.ink as f64, q.counters as f64, q.signals.len() as f64];
    result.extend(alpha);
    Some(result)
}
#[unsafe(no_mangle)]
pub extern "C" fn inkcard(rings: usize, b: usize) -> *const f64 {
    BUFFER.with_borrow_mut(|s| {
        let Some(out) = card(s, rings, b) else {
            return std::ptr::null();
        };
        *s = out;
        s.as_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn rect(p: &mut Vec<f64>, x: f64, y: f64, w: f64, h: f64) {
        let v = [P(x, y), P(x, y + h), P(x + w, y + h), P(x + w, y)];
        for i in 0..4 {
            let a = v[i];
            let d = v[(i + 1) % 4] - a;
            for j in 0..3 {
                let q = a + d * (j as f64 / 3.);
                p.extend([q.0, q.1]);
            }
        }
    }
    #[test]
    fn overhang() {
        let mut p = vec![1., 0., 0., 4.];
        rect(&mut p, 58., -10., 80., 100.);
        let q = card(&p, 1, 1).unwrap();
        assert_eq!(&q[0..2], &[1., 0.]);
        assert!((q[3..].iter().sum::<f64>() - 8000.).abs() < 1e-7);
        assert!((q[3 + 96 * 192 + 96] - 1.).abs() < 1e-10);
    }
    #[test]
    fn diagonal_speck() {
        let mut a = vec![0.; 128 * 128];
        let p = 128 * 8 + 8;
        for j in [p - 128, p + 128, p - 1, p + 1, p] {
            a[j] = 0.93
        }
        a[p] = 0.59;
        a[p + 1] = 0.56;
        let mut q = Proof::default();
        q.vents(&a, 0.17);
        assert_eq!(q.signals.len(), 1);
        assert_eq!(q.signals[0].pixel, p);
        assert!(q.signals[0].change > 0.);
    }
    #[test]
    fn diagonal_bridge() {
        let mut p = vec![0.08, 1.9, 1., 0.012, 1.2, 1., 0.12, 1., 0., 0., 1., 4., 4.];
        rect(&mut p, 18., 34., 20.1, 50.);
        rect(&mut p, 38.34, 34., 26., 50.);
        let q = compute(&p, 2, 2, 1, 9).unwrap();
        assert_eq!(q[0], 1.);
        assert_eq!(q[3], 0.);
        assert!(q[7] <= 1. && q[7] > 0.);
        assert_eq!(q.len(), 12 + 48);
        let input = &p[13..];
        for (i, c) in q[12..].chunks_exact(6).enumerate() {
            for j in 0..2 {
                let before = input[6 * i + j + 2] - input[6 * i + j];
                assert!((c[j + 2] - c[j] - before).abs() < 1e-9);
            }
        }
    }
    #[test]
    fn invalid_arguments() {
        assert!(proofs(13500).is_null());
        assert!(compute(&[], 0, 0, 0, 0).is_none());
        assert!(compute(&[f64::NAN; 60], 1, 1, 1, 1).is_none());
        assert!(card(&[1.; 48], 0, 1).is_none());
        assert!(card(&[1.; 48], 1, 8).is_none());
        assert!(refine(5, 3, 1, 0).is_null());
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn crossings(rings: usize) -> *const f64 {
    BUFFER.with_borrow_mut(|s| {
        if rings >= s.len() || !s.iter().all(|v| v.is_finite() && v.abs() <= 250.) {
            return std::ptr::null();
        }
        let Some(g) = Loops::new(&s[..rings]) else {
            return std::ptr::null();
        };
        let p = &s[rings..];
        if p.len() != g.next.len() * 6 {
            return std::ptr::null();
        }
        let risks = proof_guard::conflicts(&g, p);
        s.clear();
        s.push(risks.len() as f64);
        for (i, j) in risks {
            s.extend([i as f64, j as f64]);
        }
        s.as_ptr()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn relieve(rings: usize, b: usize) -> *const f64 {
    BUFFER.with_borrow_mut(|s| {
        if !(1..=rings).contains(&b)
            || rings >= s.len()
            || !s.iter().all(|v| v.is_finite() && v.abs() <= 250.)
        {
            return std::ptr::null();
        }
        let Some(g) = Loops::new(&s[..rings]) else {
            return std::ptr::null();
        };
        let p = &s[rings..];
        if p.len() != g.next.len() * 6 {
            return std::ptr::null();
        }
        let d = Desk {
            paths: g,
            black: b,
            white: rings - b,
            plates: vec![],
            margin: 0.,
            radius: 0.,
            limit: 1.,
            damping: 0.,
            steps: 0,
            width: 0.,
            guard: 0.,
        };
        let Some(y) = proof_guard::uncross(&d.paths, p, 1.25, |q| d.clean(q)) else {
            return std::ptr::null();
        };
        *s = y;
        s.as_ptr()
    })
}

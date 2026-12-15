//! Box filtered, signed winding coverage and its derivative on the CPU.
//! A cubic is flattened at fixed parameter values. Split each chord at
//! every grid line. In one pixel the covered strip has linear width:
//! one midpoint is exact for both the area and normal flux. The tail of
//! the strip to the right is constant, accumulated by a row prefix sum.
//!
//! Units are fractions of the em square. Closed paths only. Low flag
//! bits: present, anchor, final (close to first) respectively.

type P = [f32; 2];

fn at(a: P, b: P, t: f32) -> P {
    [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]
}

fn add(a: &mut P, b: P, t: f32) {
    a[0] += b[0] * t;
    a[1] += b[1] * t;
}

fn first(x: f32, dx: f32) -> (f32, f32) {
    if dx.abs() < 1e-7 {
        return (2., 2.);
    }
    let dt = 1. / dx.abs();
    let dist = if dx > 0. {
        x.floor() + 1. - x
    } else {
        x - x.ceil() + 1.
    };
    (dist * dt, dt)
}

#[inline]
fn segment<const BACK: bool>(v: &mut [f32], tail: &mut [f32], n: usize, p: P, q: P) -> [P; 2] {
    let mut grad = [[0.; 2]; 2];
    let [dx, dy] = [q[0] - p[0], q[1] - p[1]];
    if !BACK && dy == 0. {
        return grad;
    }
    let (mut x, tx) = first(p[0], dx);
    let (mut y, ty) = first(p[1], dy);
    let mut t = 0.;
    loop {
        let b = x.min(y).min(1.);
        let middle = (t + b) * 0.5;
        let dt = b - t;
        let [px, py] = at(p, q, middle);
        if py >= 0. && py < (n as f32) {
            let row = (py as usize) * n;
            if px < 0. {
                if !BACK {
                    tail[row] += dy * dt;
                }
            } else if px < (n as f32) {
                let i = row + px as usize;
                if BACK {
                    // Variation of ∮ H(u - x) dy, after integration by
                    // parts on the closed path, gives (-dy, dx) dot dp.
                    let s = v[i] * dt;
                    let g = [-dy * s, dx * s];
                    add(&mut grad[0], g, 1. - middle);
                    add(&mut grad[1], g, middle);
                } else {
                    let a = dy * dt;
                    v[i] += (px.floor() + 1. - px) * a;
                    if (px as usize) + 1 < n {
                        tail[i + 1] += a;
                    }
                }
            }
        }
        if b >= 1. {
            break;
        }
        if x <= b {
            x += tx;
        }
        if y <= b {
            y += ty;
        }
        t = b;
    }
    grad
}

fn bern(t: f32) -> [f32; 4] {
    let u = 1. - t;
    [u * u * u, 3. * u * u * t, 3. * u * t * t, t * t * t]
}

fn draw<const BACK: bool>(
    v: &mut [f32],
    tail: &mut [f32],
    n: usize,
    pts: &[P],
    flags: &[u8],
    grad: &mut [P],
    steps: usize,
) -> bool {
    let mut p = Vec::with_capacity(pts.len());
    let scale = n as f32;
    for (&pt, &bits) in pts.iter().zip(flags.iter()) {
        if bits == 0 {
            break;
        }
        if !pt.iter().all(|z| z.abs() < 16.) {
            return false;
        }
        p.push([pt[0] * scale, pt[1] * scale]);
    }
    let mut i = 0;
    let mut start = 0;
    while i < p.len() {
        if flags[i] & 3 != 3 {
            return false;
        }
        let mut end = i;
        loop {
            if flags[end] & 4 != 0 {
                break;
            }
            end += 1;
            if end >= p.len() {
                return false;
            }
            if flags[end] & 2 != 0 {
                break;
            }
        }
        // An anchor with the final bit ends the NEXT edge, unless
        // this is already that final anchor. Handles can also end a loop.
        let close = flags[end] & 4 != 0 && (end == i || flags[end] & 2 == 0);
        let j = if close { start } else { end };
        let span = end - i + usize::from(close);
        if span == 1 {
            let g = segment::<BACK>(v, tail, n, p[i], p[j]);
            if BACK {
                add(&mut grad[i], g[0], scale);
                add(&mut grad[j], g[1], scale);
            }
        } else if span == 3 {
            let ix = [i, i + 1, i + 2, j];
            let mut a = p[i];
            let mut w = [1., 0., 0., 0.];
            for k in 1..=steps {
                let u = bern((k as f32) / (steps as f32));
                let mut b = [0.; 2];
                for r in 0..4 {
                    add(&mut b, p[ix[r]], u[r]);
                }
                let g = segment::<BACK>(v, tail, n, a, b);
                if BACK {
                    for r in 0..4 {
                        add(&mut grad[ix[r]], g[0], scale * w[r]);
                        add(&mut grad[ix[r]], g[1], scale * u[r]);
                    }
                }
                w = u;
                a = b;
            }
        } else {
            return false;
        }
        if close {
            i = end + 1;
            start = i;
        } else {
            i = end;
        }
    }
    if !BACK {
        for (row, step) in v.chunks_exact_mut(n).zip(tail.chunks_exact(n)) {
            let mut total = 0.;
            for (z, t) in row.iter_mut().zip(step.iter()) {
                total += *t;
                *z += total;
            }
        }
    }
    true
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn contour_flux(
    batch: usize,
    len: usize,
    n: usize,
    steps: usize,
    xy: *const P,
    op: *const u8,
    image: *mut f32,
    adj: *mut P,
) -> i32 {
    if len == 0 || n == 0 || steps == 0 {
        return 0;
    }
    let mut tmp = vec![0.; n * n];
    for b in 0..batch {
        let p = unsafe { std::slice::from_raw_parts(xy.add(b * len), len) };
        let f = unsafe { std::slice::from_raw_parts(op.add(b * len), len) };
        let v = unsafe { std::slice::from_raw_parts_mut(image.add(b * n * n), n * n) };
        let ok = if adj.is_null() {
            tmp.fill(0.);
            v.fill(0.);
            draw::<false>(v, &mut tmp, n, p, f, &mut [], steps)
        } else {
            let g = unsafe { std::slice::from_raw_parts_mut(adj.add(b * len), len) };
            g.fill([0.; 2]);
            draw::<true>(v, &mut [], n, p, f, g, steps)
        };
        if !ok {
            return 0;
        }
    }
    1
}

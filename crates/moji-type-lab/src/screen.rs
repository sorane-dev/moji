//! Size-specific proofing. Probe contrast of thin cross sections at four
//! subpixel origins. The input is a draft's ink, never the reference font.
use serde::Serialize;
const EM: usize = 200;
const SIDE: usize = EM + 1;

#[derive(Default, Debug, Clone, Copy, Serialize)]
pub struct Contrast {
    /// Black runs, then bounded white runs. Four observations per probe.
    pub tested: [usize; 2],
    pub low: [usize; 2],
}

impl Contrast {
    pub fn rates(&self) -> [f32; 2] {
        std::array::from_fn(|k| self.low[k] as f32 / self.tested[k].max(1) as f32)
    }
}

#[derive(Serialize)]
pub struct Screen {
    pub size: usize,
    pub contrast: Contrast,
    /// Sample locations in the em, marked for low contrast in at least 3 phases.
    pub marks: Vec<[u8; 3]>,
    /// Each grid is (size + 1) squared to include the shifted final row/column.
    pub grids: [Vec<u8>; 4],
}

/// A fractional sum in the integral image is the exact area integral of
/// piecewise constant pixels. The image is extended with white outside the em.
fn integral(data: &[u32], x: f64, y: f64) -> f64 {
    let x = x.clamp(0., EM as f64);
    let y = y.clamp(0., EM as f64);
    let a = x as usize;
    let b = y as usize;
    let at = |i: usize, j: usize| data[j.min(EM) * SIDE + i.min(EM)] as f64;
    let row = |j| at(a, j) + (at(a + 1, j) - at(a, j)) * (x - a as f64);
    row(b) + (row(b + 1) - row(b)) * (y - b as f64)
}

fn samples(pixels: &[u8], n: usize) -> [Vec<u8>; 4] {
    let mut data = vec![0; SIDE * SIDE];
    for (y, row) in pixels.as_chunks::<EM>().0.iter().enumerate() {
        let mut line = 0;
        for (x, &v) in row.iter().enumerate() {
            line += v as u32;
            data[(y + 1) * SIDE + x + 1] = data[y * SIDE + x + 1] + line;
        }
    }
    let d = EM as f64 / n as f64;
    std::array::from_fn(|phase| {
        let (dx, dy) = ((phase & 1) as f64 * 0.5, (phase >> 1) as f64 * 0.5);
        let mut grid = vec![0; (n + 1) * (n + 1)];
        for (i, v) in grid.iter_mut().enumerate() {
            let x = ((i % (n + 1)) as f64 - dx) * d;
            let y = ((i / (n + 1)) as f64 - dy) * d;
            let mass = integral(&data, x + d, y + d)
                - integral(&data, x, y + d)
                - integral(&data, x + d, y)
                + integral(&data, x, y);
            *v = (mass / (d * d)).round() as u8;
        }
        grid
    })
}

pub fn inspect(pixels: &[u8], size: usize) -> Result<Screen, String> {
    if !(8..=64).contains(&size) || pixels.len() != EM * EM {
        return Err("小サイズの検査は全角 8〜64 px です".into());
    }
    let grids = samples(pixels, size);
    let mut contrast = Contrast::default();
    let mut marks = vec![];
    for transpose in [false, true] {
        let xy = |a, b| if transpose { (b, a) } else { (a, b) };
        let black = |i, j| {
            let (x, y) = xy(i, j);
            pixels[y * EM + x] >= 128
        };
        let mut runs = vec![];
        for line in (1..EM - 1).step_by(2) {
            runs.clear();
            let mut start = 0;
            for i in 1..=EM {
                if i == EM || black(i, line) != black(start, line) {
                    runs.push((start, i));
                    start = i;
                }
            }
            for (i, &(lo, hi)) in runs.iter().enumerate() {
                let ink = black(lo, line);
                let k = usize::from(!ink);
                let outer = i == 0 || i + 1 == runs.len();
                // Ignore isolated flecks, exterior white, and end-on sections.
                if (!ink && outer) || hi - lo < 2 || hi - lo > 60 {
                    continue;
                }
                let mid = (lo + hi) / 2;
                if black(mid, line - 1) != ink || black(mid, line + 1) != ink {
                    continue;
                }
                let mut missed = 0;
                for (phase, grid) in grids.iter().enumerate() {
                    // Double the coordinates so half-unit midpoints and half-
                    // pixel translations are represented without rounding.
                    let sample = |r: usize| -> i32 {
                        let Some(&(a, b)) = runs.get(r) else { return 0 };
                        let (x, y) = xy(a + b, 2 * line + 1);
                        let col = (size * x + (phase & 1) * EM) / (2 * EM);
                        let row = (size * y + (phase >> 1) * EM) / (2 * EM);
                        i32::from(grid[row * (size + 1) + col])
                    };
                    let l = sample(i.wrapping_sub(1));
                    let c = sample(i);
                    let r = sample(i + 1);
                    let delta = if ink { c - l.max(r) } else { l.min(r) - c };
                    missed += usize::from(delta < 32);
                }
                contrast.tested[k] += 4;
                contrast.low[k] += missed;
                if missed >= 3 {
                    let (x, y) = xy(mid, line);
                    marks.push([x as u8, y as u8, k as u8]);
                }
            }
        }
    }
    Ok(Screen {
        size,
        contrast,
        marks,
        grids,
    })
}

use crate::{
    draft::{Controls, Mode, Proposal, combine},
    measure::{Metrics, topology},
    spacing,
};
use moji_kage_engine::rasterize_path_u8;

#[derive(Serialize)]
pub struct Trial {
    pub before: Screen,
    pub after: Option<Screen>,
    pub chosen: Option<Controls>,
    pub ink: [f32; 2],
}

fn alternatives(base: &Controls) -> impl Iterator<Item = Controls> + '_ {
    // The same small, reversible adjustments are available in the UI.
    [
        (0, 0, 0, 3),
        (0, 0, 25, 0),
        (0, 0, -25, 0),
        (0, 0, 20, 3),
        (8, 0, 0, 0),
        (15, -4, 0, 0),
        (12, -5, 20, 2),
        (-6, -6, 0, 0),
        (0, -8, 0, 2),
        (-6, -4, 20, 3),
        (0, 0, -20, 3),
        (10, 0, -20, 2),
    ]
    .into_iter()
    .map(move |(h, v, a, s)| {
        let bump =
            |x: f32, k: i32, lo: f32, hi: f32| ((x * 100.).round() + k as f32).clamp(lo, hi) / 100.;
        let mut ctl = base.clone();
        ctl.horizontal = bump(ctl.horizontal, h, 55., 155.);
        ctl.vertical = bump(ctl.vertical, v, 55., 155.);
        ctl.aperture = bump(ctl.aperture, a, -100., 100.);
        ctl.size = bump(ctl.size, s, 82., 112.);
        ctl
    })
}

/// Search conservatively, preserving counts of ink components and enclosed
/// white regions. No OCR labels are involved in ranking.
pub fn trial(prop: &Proposal<'_>, ctl: &Controls, size: usize) -> Result<Trial, String> {
    let d = prop.draft(Mode::Flow, ctl)?;
    let pixels = rasterize_path_u8(&combine(&d.paths), 200);
    let start = Metrics::measure(&pixels);
    let mut result = Trial {
        before: inspect(&pixels, size)?,
        after: None,
        chosen: None,
        ink: [start.ink; 2],
    };
    let initial = result.before.contrast;
    let low = initial.rates();
    if low[0].max(low[1]) < 0.025 {
        return Ok(result);
    }
    let counts = topology(&pixels);
    let risks = spacing::contacts(&d.paths, &prop.connections);
    let mut best_gain = 0.015;
    for c in alternatives(ctl) {
        let candidate = prop.draft(Mode::Flow, &c)?;
        if candidate.plan.fit + 0.0001 < d.plan.fit
            || candidate.plan.applied_offsets != d.plan.applied_offsets
        {
            continue;
        }
        let pixels = rasterize_path_u8(&combine(&candidate.paths), 200);
        let m = Metrics::measure(&pixels);
        let ink = (m.ink - start.ink).abs();
        let shift = (m.center[0] - start.center[0]).hypot(m.center[1] - start.center[1]);
        if ink > 1.8
            || shift > 4.
            || (0..2).any(|i| (m.span[i] - start.span[i]).abs() > 7.)
            || topology(&pixels) != counts
        {
            continue;
        }
        let after = inspect(&pixels, size)?;
        let rates = after.contrast.rates();
        if (0..2).any(|i| {
            after.contrast.tested[i] * 100 < initial.tested[i] * 95 || rates[i] > low[i] + 0.005
        }) {
            continue;
        }
        let gain = low[0] + low[1] - rates[0] - rates[1] - 0.004 * ink - 0.002 * shift;
        if gain <= best_gain {
            continue;
        }
        if spacing::contacts(&candidate.paths, &prop.connections)
            .iter()
            .any(|t| !risks.contains(t))
        {
            continue;
        }
        best_gain = gain;
        result.after = Some(after);
        result.ink[1] = m.ink;
        result.chosen = Some(c);
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn projection_preserves_mass_and_resolves_a_white_band() {
        let mut pixels = vec![0; EM * EM];
        for x in 10..190 {
            for y in (60..70).chain(76..86) {
                pixels[y * EM + x] = 255;
            }
        }
        let small = inspect(&pixels, 12).unwrap();
        let large = inspect(&pixels, 64).unwrap();
        for s in [&small, &large] {
            for grid in &s.grids {
                let mass =
                    grid.iter().map(|&v| v as f64 / 255.).sum::<f64>() / (s.size * s.size) as f64;
                assert!((mass - 0.09).abs() < 0.001);
            }
        }
        assert!(small.contrast.rates()[1] > large.contrast.rates()[1]);
        assert_eq!(large.contrast.low, [0, 0]);
        assert!(inspect(&pixels, 0).is_err());
    }
}

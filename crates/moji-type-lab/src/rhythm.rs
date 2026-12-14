//! Learn corrections to the strips of white at the two ends of a glyph.
//! Full-width advance remains fixed. The neighbour can be a real character
//! from the designer's typeface. Only its facing edge enters the network.
use crate::features::GLOBAL;

pub type Edge = [u8; 200];
pub type Edges = [Edge; 4];

/// Left, right, top, bottom. A missing intersection contributes half an em.
/// Stop at the middle of the em because the same bound applies to the sum.
pub fn edges(ink: &[u8]) -> Edges {
    assert_eq!(ink.len(), 40000);
    let mut sides = [[100; 200]; 4];
    for (side, edge) in sides.iter_mut().enumerate() {
        for (i, value) in edge.iter_mut().enumerate() {
            let (origin, step) = match side {
                0 => (i * 200, 1),
                1 => (i * 200 + 199, -1),
                2 => (i, 200),
                _ => (39800 + i, -200),
            };
            if let Some(at) = (0..100).find(|&j| ink[(origin as i32 + step * j) as usize] >= 128) {
                *value = at as u8;
            }
        }
    }
    sides
}

fn joint(a: &Edge, b: &Edge) -> Edge {
    std::array::from_fn(|i| (a[i] + b[i]).min(100))
}
fn near(d: &Edge) -> f32 {
    d[..50].iter().map(|&n| n as u16).sum::<u16>() as f32 / 50.
}
pub fn gap(a: &Edge, b: &Edge) -> f32 {
    let mut d = joint(a, b);
    d.select_nth_unstable(50);
    near(&d)
}

pub const WIDTH: usize = 160;

/// For each side, distinguish straight borders from protruding terminals,
/// and measure how recesses or protrusions face those of the neighbour.
pub fn features(cond: &[f32; GLOBAL], side: usize, a: &Edge, b: &Edge) -> [f32; WIDTH] {
    let mut v = [0.; WIDTH];
    v[..GLOBAL].copy_from_slice(cond);
    v[GLOBAL + side] = 1.;
    let pair = joint(a, b);
    for (j, mut d) in [*a, *b, pair].into_iter().enumerate() {
        d.sort_unstable();
        let idx = 45 + j * 5;
        v[idx..idx + 5].copy_from_slice(&[
            d[0] as f32 / 10.,
            d[19] as f32 / 10.,
            d[49] as f32 / 20.,
            d[99] as f32 / 30.,
            near(&d) / 10.,
        ]);
    }
    for i in 0..20 {
        let bin = |d: &Edge| {
            let chunk = &d[i * 10..i * 10 + 10];
            [
                *chunk.iter().min().unwrap() as f32 / 20.,
                chunk.iter().map(|&v| v as u16).sum::<u16>() as f32 / 300.,
            ]
        };
        let idx = 60 + 5 * i;
        v[idx..idx + 2].copy_from_slice(&bin(a));
        v[idx + 2..idx + 4].copy_from_slice(&bin(b));
        v[idx + 4] = bin(&pair)[0];
    }
    v.map(|x| x.clamp(-5., 5.))
}

use crate::{
    draft::combine,
    measure::Metrics,
    model::{Linear, silu},
};
use kurbo::{Affine, BezPath, Shape};
use moji_kage_engine::rasterize_path_u8;
use safetensors::SafeTensors;
use serde::{Deserialize, Serialize};

pub struct Rhythm {
    first: Linear<WIDTH, 128>,
    second: Linear<128, 64>,
    head: Linear<64, 1>,
}

/// A *local* edit to the two sides of the actual ink box in a single axis.
/// Positive values leave more white at that end of the line.
#[derive(Clone, Copy, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fitting {
    pub vertical: bool,
    pub inset: [f32; 2],
}

impl Fitting {
    pub fn valid(self) -> bool {
        self.inset.iter().all(|v| (-3.0..=3.).contains(v))
    }

    /// A single bounded affine change to the finished ink and skeleton.
    /// The imposed limit on the change of span also caps the change to ink area.
    pub fn transform(self, paths: &[BezPath]) -> Affine {
        let bounds = combine(paths).bounding_box();
        let (lo, hi) = if self.vertical {
            (bounds.y0, bounds.y1)
        } else {
            (bounds.x0, bounds.x1)
        };
        let span = hi - lo;
        if span < 60. {
            return Affine::IDENTITY;
        }
        let a = (self.inset[0] as f64).max((0.5 - lo).min(0.));
        let b = (self.inset[1] as f64).max((hi - 199.5).min(0.));
        let strength = (0.02 * span / (a + b).abs().max(0.01)).min(1.);
        let scale = 1. - (a + b) * strength / span;
        let offset = lo * (1. - scale) + a * strength;
        if self.vertical {
            Affine::new([1., 0., 0., scale, 0., offset])
        } else {
            Affine::new([scale, 0., 0., 1., offset, 0.])
        }
    }
}

#[derive(Serialize)]
pub struct Suggestion {
    pub before: [f32; 2],
    pub after: [f32; 2],
    pub estimate: [f32; 2],
    pub ink: [f32; 2],
    pub change: Option<Fitting>,
}

impl Rhythm {
    pub fn load(bytes: &[u8]) -> Result<Self, String> {
        let weights = SafeTensors::deserialize(bytes).map_err(|e| e.to_string())?;
        Ok(Self {
            first: Linear::load(&weights, "0")?,
            second: Linear::load(&weights, "2")?,
            head: Linear::load(&weights, "4")?,
        })
    }

    fn predict(&self, x: &[f32; WIDTH]) -> f32 {
        self.head
            .apply(&self.second.apply(&self.first.apply(x).map(silu)).map(silu))[0]
    }

    pub fn suggest(
        &self,
        condition: &[f32; GLOBAL],
        paths: &[BezPath],
        outline: &Edges,
        vertical: bool,
        neighbors: [&Edge; 2],
    ) -> Suggestion {
        let start = 2 * usize::from(vertical);
        let read = |e: &Edges| std::array::from_fn(|i| gap(&e[start + i], neighbors[i]));
        let before = read(outline);
        let estimate = std::array::from_fn(|i| {
            let side = start + i;
            let x = features(condition, side, &outline[side], neighbors[i]);
            (3. * self.predict(&x)).clamp(-6., 6.)
        });
        let ink = Metrics::of(&combine(paths)).ink;
        let mut trial = Suggestion {
            before,
            after: before,
            estimate,
            ink: [ink; 2],
            change: None,
        };
        let inset = estimate.map(|v| (v * 0.8 * 4.).round().clamp(-12., 12.) / 4.);
        if inset.iter().all(|v| v.abs() < 0.5) {
            return trial;
        }
        let fitting = Fitting { vertical, inset };
        let candidate = fitting.transform(paths) * combine(paths);
        let mask = rasterize_path_u8(&candidate, 200);
        let got = read(&edges(&mask));
        let loss = |v: [f32; 2]| {
            (0..2)
                .map(|i| (before[i] + estimate[i] - v[i]).abs())
                .sum::<f32>()
        };
        if (0..2).any(|i| got[i] < before[i].min(4.)) || loss(got) + 0.25 >= loss(before) {
            return trial;
        }
        trial.change = Some(fitting);
        trial.after = got;
        trial.ink[1] = Metrics::measure(&mask).ink;
        trial
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn edge_projection_and_axes_agree() {
        let mut pixels = vec![0; 40000];
        for row in pixels
            .as_chunks_mut::<200>()
            .0
            .iter_mut()
            .skip(10)
            .take(160)
        {
            row[12..190].fill(255);
        }
        let a = edges(&pixels);
        assert_eq!(gap(&a[1], &a[0]), 22.);
        assert_eq!(gap(&a[2], &a[3]), 40.);
        assert_eq!(gap(&a[2], &[100; 200]), 100.);
    }

    #[test]
    fn saved_rhythm_validation_examples_match_pytorch() {
        let data: serde_json::Value = serde_json::from_str(include_str!(
            "../../../presets/type-lab/rhythm-training.json"
        ))
        .unwrap();
        let net = Rhythm::load(include_bytes!(
            "../../../presets/type-lab/rhythm.safetensors"
        ))
        .unwrap();
        let parity = &data["parity"];
        for (i, x) in parity["x"].as_array().unwrap().iter().enumerate() {
            let v: Vec<f32> = serde_json::from_value(x.clone()).unwrap();
            assert!(
                (net.predict(&v.try_into().unwrap()) as f64 - parity["y"][i].as_f64().unwrap())
                    .abs()
                    < 1e-4
            );
        }
    }
}

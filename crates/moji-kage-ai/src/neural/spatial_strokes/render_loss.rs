//! Differentiable proxy for rasterizing a set of centerlines. Evaluation
//! continues to use the real KAGE engine at the exported coordinates.
use burn::prelude::*;

use super::{ANCHORS, MAX_STROKE_STEPS, SpatialToken};

pub const SIDE: usize = 20;
const STEPS: usize = 9;
const PIXELS: usize = SIDE * SIDE;

pub(super) struct RenderTargets {
    pub indices: Vec<i64>,
    pub valid: Vec<f32>,
    pub weights: Vec<f32>,
}

impl RenderTargets {
    pub fn new(batch_size: usize) -> Self {
        let n = batch_size * MAX_STROKE_STEPS;
        Self {
            indices: vec![0; n],
            valid: vec![0.; n],
            weights: vec![0.; n * STEPS * 4],
        }
    }

    pub fn set(&mut self, sample: usize, position: usize, anchor: usize, token: &SpatialToken) {
        let slot = sample * MAX_STROKE_STEPS + position;
        self.indices[slot] = anchor as i64;
        self.valid[slot] = 1.;
        for i in 0..STEPS {
            let t = i as f32 / (STEPS - 1) as f32;
            let u = 1. - t;
            let coefficients = match token.kind {
                0 => [u, t, 0., 0.],
                1 | 3 => [u * u, 2. * u * t, t * t, 0.],
                2 if t < 0.5 => [1. - 2. * t, 2. * t, 0., 0.],
                2 => [0., 2. * u, 2. * t - 1., 0.],
                _ => [u * u * u, 3. * u * u * t, 3. * u * t * t, t * t * t],
            };
            let base = (slot * STEPS + i) * 4;
            self.weights[base..base + 4].copy_from_slice(&coefficients);
        }
    }
}

pub(super) fn soft_render_loss(
    coordinates: Tensor<3>,
    labels: RenderTargets,
    teacher_ink: &[&[f32]],
    device: &Device,
) -> Tensor<1> {
    let b = teacher_ink.len();
    let indices = Tensor::<1, Int>::from_ints(labels.indices.as_slice(), device);
    let selected = coordinates
        .reshape([b * ANCHORS, 8])
        .select(0, indices)
        .reshape([b, MAX_STROKE_STEPS, 4, 2]);
    let weights = Tensor::<1>::from_floats(labels.weights.as_slice(), device).reshape([
        b,
        MAX_STROKE_STEPS,
        STEPS,
        4,
    ]);
    let paths = weights.matmul(selected);
    let x = paths
        .clone()
        .slice([0..b, 0..MAX_STROKE_STEPS, 0..STEPS, 0..1]);
    let y = paths.slice([0..b, 0..MAX_STROKE_STEPS, 0..STEPS, 1..2]);
    let pixels: Vec<_> = (0..PIXELS)
        .map(|i| {
            (
                ((i % SIDE) as f32 + 0.5) / SIDE as f32,
                ((i / SIDE) as f32 + 0.5) / SIDE as f32,
            )
        })
        .collect();
    let (px, py): (Vec<_>, Vec<_>) = pixels.into_iter().unzip();
    let px = Tensor::<1>::from_floats(px.as_slice(), device).reshape([1, 1, 1, PIXELS]);
    let py = Tensor::<1>::from_floats(py.as_slice(), device).reshape([1, 1, 1, PIXELS]);
    let distance = (x - px).powf_scalar(2.) + (y - py).powf_scalar(2.);
    let active = Tensor::<1>::from_floats(labels.valid.as_slice(), device).reshape([
        b,
        MAX_STROKE_STEPS,
        1,
        1,
    ]);
    let rendered = ((distance / -0.0009).exp() * active)
        .reshape([b, MAX_STROKE_STEPS * STEPS, PIXELS])
        .max_dim(1)
        .reshape([b, PIXELS]);
    let reference: Vec<_> = teacher_ink
        .iter()
        .flat_map(|mask| mask.iter().copied())
        .collect();
    let reference = Tensor::<1>::from_floats(reference.as_slice(), device).reshape([b, PIXELS]);
    let overlap = (rendered.clone() * reference.clone()).sum_dim(1);
    let area = (rendered + reference).sum_dim(1);
    ((overlap * 2. + 1e-4) / (area + 1e-4)).mean().neg() + 1.
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::doc::{KageStroke, Point, StrokeKind};

    #[test]
    fn proxy_prefers_the_aligned_stroke() {
        let device = Device::flex();
        let token = SpatialToken::stroke(&KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(50., 100.), Point::new(150., 100.)],
        ));
        let mut ink = [0f32; PIXELS];
        for x in 5..15 {
            ink[9 * SIDE + x] = 0.7;
            ink[10 * SIDE + x] = 0.7;
        }
        let loss = |y| {
            let mut labels = RenderTargets::new(1);
            labels.set(0, 0, 0, &token);
            let mut data = vec![0f32; ANCHORS * 8];
            data[..4].copy_from_slice(&[0.25, y, 0.75, y]);
            soft_render_loss(
                Tensor::<1>::from_floats(data.as_slice(), &device).reshape([1, ANCHORS, 8]),
                labels,
                &[ink.as_slice()],
                &device,
            )
            .into_scalar::<f32>()
        };
        assert!(loss(0.5) < loss(0.7));
    }
}

//! Predict threshold crossings when resampling a native 512px drawing.
//!
//! The independent-fragment control sums over spatial positions. This model
//! passes messages between adjacent fragments first, letting one curve span
//! multiple patches. The skip path still integrates coverage on straight runs.
use burn::{
    nn::{
        Linear, LinearConfig, PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
    },
    prelude::*,
    tensor::activation::silu,
};
#[path = "glyph_micro/runner.rs"]
mod runner;
use runner::FEATURES;

const HIDDEN: usize = 32;

#[derive(Module, Debug)]
struct Reader {
    features: Linear,
    encode: Linear,
    near: Conv2d,
    far: Conv2d,
    projection: Linear,
    mix: Linear,
    decode: Linear,
}
impl Reader {
    fn new(device: &Device) -> Self {
        let fc = |a, b| LinearConfig::new(a, b).init(device);
        let conv = || {
            Conv2dConfig::new([HIDDEN, HIDDEN], [3, 3])
                .with_padding(PaddingConfig2d::Same)
                .init(device)
        };
        Self {
            features: fc(FEATURES, 96),
            encode: fc(96, HIDDEN),
            near: conv(),
            far: conv(),
            projection: fc(2 * HIDDEN, 24),
            mix: fc(49, 48),
            decode: fc(48, 3),
        }
    }
    fn forward(&self, x: Tensor<2>, valid: Tensor<3>, base: Tensor<2>) -> Tensor<2> {
        let [n, count, _] = valid.dims();
        let grid = match count {
            36 => 6,
            9 => 3,
            _ => panic!("unexpected patch grid"),
        };
        let local = silu(self.encode.forward(silu(self.features.forward(x))));
        let v = local.clone().reshape([n, count, HIDDEN]) * valid.clone();
        let v = v.reshape([n, grid, grid, HIDDEN]).permute([0, 3, 1, 2]);
        let v = v.clone() + silu(self.near.forward(v));
        let v = silu(self.far.forward(v))
            .permute([0, 2, 3, 1])
            .reshape([n * count, HIDDEN]);
        let out = self
            .projection
            .forward(Tensor::cat(vec![local, v], 1))
            .reshape([n, count, 24])
            * valid;
        let raw = Tensor::cat(vec![out.clone(), out.clone() * out], 2)
            .sum_dim(1)
            .reshape([n, 48])
            / (count as f32).sqrt();
        let mu = base + raw.clone().slice([0..n, 0..1]);
        let code = self.decode.forward(silu(
            self.mix.forward(Tensor::cat(vec![raw, mu.clone()], 1)),
        ));
        let col = |j: usize| code.clone().slice([0..n, j..j + 1]);
        let mean = mu + col(0);
        let confidence = col(1).clamp(-4., 4.).exp() + 0.07;
        Tensor::cat(
            vec![mean.clone(), mean.clone() / confidence, mean + col(2)],
            1,
        )
    }
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    runner::run()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn both_fragment_grids_are_finite() {
        let device = Device::flex();
        let model = Reader::new(&device);
        for k in [9, 36] {
            let z = model.forward(
                Tensor::zeros([2 * k, FEATURES], &device),
                Tensor::ones([2, k, 1], &device),
                Tensor::zeros([2, 1], &device),
            );
            assert_eq!(z.dims(), [2, 3]);
            assert!(
                z.into_data()
                    .try_to_vec::<f32>()
                    .unwrap()
                    .iter()
                    .all(|a| a.is_finite())
            );
        }
    }
}

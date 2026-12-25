//! Residual rasterizer for predicting a 24 or 48 px view of a 512 px image.
//!
//! Encode a target pixel by adding learned contributions of 4x4 image
//! fragments, each with a two-pixel halo. The head predicts coverage and
//! uncertainty. The labels are never passed to either feature function.
use burn::{
    nn::{Linear, LinearConfig},
    prelude::*,
    tensor::activation::silu,
};
#[path = "glyph_micro/runner.rs"]
mod runner;
use runner::FEATURES;
const EMBED: usize = 24;

#[derive(Module, Debug)]
struct Reader {
    fragment: Linear,
    local: Linear,
    projection: Linear,
    body: Linear,
    head: Linear,
}
impl Reader {
    fn new(dev: &Device) -> Self {
        let fc = |a, b| LinearConfig::new(a, b).init(dev);
        Self {
            fragment: fc(FEATURES, 80),
            local: fc(80, 48),
            projection: fc(48, EMBED),
            body: fc(EMBED + 1, 32),
            head: fc(32, 3),
        }
    }
    fn forward(&self, x: Tensor<2>, valid: Tensor<3>, base: Tensor<2>) -> Tensor<2> {
        let [n, count, _] = valid.dims();
        let x = silu(self.fragment.forward(x));
        let x = silu(self.local.forward(x));
        let x = self.projection.forward(x).reshape([n, count, EMBED]);
        let fields = (x * valid).sum_dim(1).reshape([n, EMBED]) / (count as f32).sqrt();
        let mu = base + fields.clone().slice([0..n, 0..1]);
        let shape = Tensor::cat(vec![fields, mu.clone()], 1);
        let y = self.head.forward(silu(self.body.forward(shape)));
        let col = |i: usize| y.clone().slice([0..n, i..i + 1]);
        let mean = mu + col(0);
        let scale = col(1).clamp(-4., 4.).exp() + 0.07;
        Tensor::cat(vec![mean.clone(), mean.clone() / scale, mean + col(2)], 1)
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    runner::run()
}

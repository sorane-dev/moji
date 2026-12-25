//! A high resolution skip keeps stroke corners accessible during decoding.
//! All spatial dimensions are dynamic. Training can use patches and inference
//! can use the full em without tiling or interpolating the input.
use super::*;

#[derive(Module, Debug)]
struct Residual {
    first: Conv2d,
    second: Conv2d,
}

fn conv(input: usize, output: usize, stride: usize, kernel: usize, device: &Device) -> Conv2d {
    Conv2dConfig::new([input, output], [kernel; 2])
        .with_stride([stride; 2])
        .with_padding(PaddingConfig2d::Same)
        .init(device)
}

impl Residual {
    fn new(width: usize, device: &Device) -> Self {
        Self {
            first: conv(width, width, 1, 3, device),
            second: conv(width, width, 1, 3, device),
        }
    }

    fn forward(&self, x: Tensor<4>) -> Tensor<4> {
        x.clone() + self.second.forward(gelu(self.first.forward(x))) * 0.3
    }
}

#[derive(Module, Debug)]
pub(super) struct Detail {
    entry: Conv2d,
    context: Conv2d,
    mid: Residual,
    down: Conv2d,
    low: Residual,
    up: Conv2d,
    decode: Residual,
    enlarge: Conv2d,
    merge: Conv2d,
    exit: Conv2d,
}

impl Detail {
    pub(super) fn new(channels: usize, wide: bool, quad: bool, device: &Device) -> Self {
        let features = if quad { 16 } else { 4 };
        let (local, mid, low, merge) = if wide {
            (32, 80, 128, 48)
        } else if quad {
            (24, 48, 64, 32)
        } else {
            (16, 48, 64, 24)
        };
        Self {
            entry: conv(channels * features, local, 1, 3, device),
            context: conv(local, mid, 2, 3, device),
            mid: Residual::new(mid, device),
            down: conv(mid, low, 2, 3, device),
            low: Residual::new(low, device),
            up: conv(low, mid * 4, 1, 1, device),
            decode: Residual::new(mid, device),
            enlarge: conv(mid, local * 4, 1, 1, device),
            merge: conv(local * 2, merge, 1, 3, device),
            exit: conv(merge, features, 1, 3, device),
        }
    }
}

impl Predictor for Detail {
    fn forward(&self, input: Tensor<4>) -> Tensor<4> {
        let [b, _, h, w] = input.dims();
        let local = gelu(self.entry.forward(input.clone()));
        let mid = self.mid.forward(gelu(self.context.forward(local.clone())));
        let low = self.low.forward(gelu(self.down.forward(mid.clone())));
        let decoded = self.decode.forward(mid + unpack::<2>(self.up.forward(low)));
        let high = unpack::<2>(self.enlarge.forward(decoded));
        let features = gelu(self.merge.forward(Tensor::cat(vec![local, high], 1)));
        let logits = self.exit.forward(features);
        let prior = input.slice([0..b, 0..logits.dims()[1], 0..h, 0..w]);
        sigmoid(logits + (prior - 0.5) * 2.0)
    }
}

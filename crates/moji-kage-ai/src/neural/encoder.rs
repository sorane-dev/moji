use burn::nn::{
    conv::{Conv2d, Conv2dConfig},
    loss::CrossEntropyLossConfig,
    Linear, LinearConfig, PaddingConfig2d,
};
use burn::prelude::*;
use burn::tensor::activation::gelu;

#[derive(Module, Debug)]
pub struct GlyphEncoderNet {
    conv1: Conv2d,
    conv2: Conv2d,
    conv3: Conv2d,
    conv4: Conv2d,
    proj1: Linear,
    proj2: Linear,
}

impl GlyphEncoderNet {
    pub fn new(device: &Device) -> Self {
        let conv1 = Conv2dConfig::new([5, 24], [3, 3])
            .with_stride([2, 2])
            .with_padding(PaddingConfig2d::Same)
            .init(device);
        let conv2 = Conv2dConfig::new([24, 48], [3, 3])
            .with_stride([2, 2])
            .with_padding(PaddingConfig2d::Same)
            .init(device);
        let conv3 = Conv2dConfig::new([48, 64], [3, 3])
            .with_stride([2, 2])
            .with_padding(PaddingConfig2d::Same)
            .init(device);
        let conv4 = Conv2dConfig::new([64, 128], [3, 3])
            .with_stride([2, 2])
            .with_padding(PaddingConfig2d::Same)
            .init(device);
        let proj1 = LinearConfig::new(128, 128).init(device);
        let proj2 = LinearConfig::new(128, 128).init(device);
        Self {
            conv1,
            conv2,
            conv3,
            conv4,
            proj1,
            proj2,
        }
    }

    /// Input: `[B, 5, 64, 64]` -> Output: `[B, 128]` L2-normalized embedding.
    pub fn forward(&self, x: Tensor<4>) -> Tensor<2> {
        let [b, _, _, _] = x.dims();
        let x = gelu(self.conv1.forward(x));
        let x = gelu(self.conv2.forward(x));
        let x = gelu(self.conv3.forward(x));
        let x = gelu(self.conv4.forward(x));
        // Global average pooling over 4x4 spatial feature map
        let x = x.mean_dim(2).mean_dim(3).reshape([b, 128]);
        let x = gelu(self.proj1.forward(x));
        let z = self.proj2.forward(x);
        l2_normalize(z)
    }

    pub fn embed_to_vec(&self, x: Tensor<4>) -> Vec<f32> {
        let emb = self.forward(x);
        emb.into_data().try_to_vec::<f32>().unwrap_or_default()
    }

    pub fn embed_batch(&self, x: Tensor<4>) -> Vec<Vec<f32>> {
        let [b, _, _, _] = x.dims();
        let emb = self.forward(x);
        let data = emb.into_data().try_to_vec::<f32>().unwrap_or_default();
        data.chunks(128).take(b).map(|c| c.to_vec()).collect()
    }
}

pub fn l2_normalize(x: Tensor<2>) -> Tensor<2> {
    let norm = (x.clone().powf_scalar(2.0).sum_dim(1) + 1e-6).sqrt();
    x / norm
}

pub fn nt_xent_loss(z1: Tensor<2>, z2: Tensor<2>, temperature: f32) -> Tensor<1> {
    let [b, _] = z1.dims();
    let device = z1.device();
    let logits = z1.matmul(z2.transpose()) / temperature;
    let targets: Vec<i64> = (0..b as i64).collect();
    let target_tensor = Tensor::<1, Int>::from_ints(targets.as_slice(), &device);
    let ce = CrossEntropyLossConfig::new().init(&device);
    let l12 = ce.forward(logits.clone(), target_tensor.clone());
    let l21 = ce.forward(logits.transpose(), target_tensor);
    (l12 + l21) * 0.5
}

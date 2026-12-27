//! Raster packing, aligned inputs, and losses shared by both Gothic learners.
use burn::prelude::*;

pub(super) trait Predictor: Module {
    fn forward(&self, input: Tensor<4>) -> Tensor<4>;
}

pub(super) fn unpack<const FACTOR: usize>(x: Tensor<4>) -> Tensor<4> {
    let [b, c, h, w] = x.dims();
    let channels = c / (FACTOR * FACTOR);
    x.reshape([b, channels, FACTOR, FACTOR, h, w])
        .permute([0, 1, 4, 2, 5, 3])
        .reshape([b, channels, h * FACTOR, w * FACTOR])
}

pub(super) fn pack(raw: Tensor<4>, factor: usize) -> Tensor<4> {
    let [b, c, h, w] = raw.dims();
    raw.reshape([b, c, h / factor, factor, w / factor, factor])
        .permute([0, 1, 3, 5, 2, 4])
        .reshape([b, c * factor * factor, h / factor, w / factor])
}

pub(super) struct Batch<'a> {
    pub(super) ids: &'a [usize],
    pub(super) size: usize,
    pub(super) crop: usize,
    pub(super) seed: u64,
    pub(super) balanced: bool,
}

pub(super) fn crop_position(id: usize, seed: u64, travel: usize, balanced: bool) -> (usize, usize) {
    if balanced {
        // Uniform random origins almost never show the corners of the em.
        let position = (seed % 5 + (id % 5) as u64) % 5;
        if position < 4 {
            return (
                (position as usize & 1) * travel,
                (position as usize >> 1) * travel,
            );
        }
    }
    let mut state = (id as u64).wrapping_add(seed.wrapping_mul(0x9e3779b97f4a7c15));
    state = (state ^ (state >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    state = (state ^ (state >> 27)).wrapping_mul(0x94d049bb133111eb);
    let range = travel + 1;
    (state as usize % range, (state >> 32) as usize % range)
}

impl Batch<'_> {
    pub(super) fn tensor(&self, images: &[&[u8]], device: &Device) -> Tensor<4> {
        let Self {
            size: s, crop: c, ..
        } = *self;
        let mut buf = Vec::with_capacity(self.ids.len() * images.len() * c * c);
        for &id in self.ids {
            let (dx, dy) = crop_position(id, self.seed, s - c, self.balanced);
            for image in images {
                for y in dy..dy + c {
                    let start = (id * s + y) * s + dx;
                    buf.extend(image[start..start + c].iter().map(|&v| f32::from(v) / 255.));
                }
            }
        }
        Tensor::<1>::from_floats(buf.as_slice(), device).reshape([
            self.ids.len(),
            images.len(),
            c,
            c,
        ])
    }
}

pub(super) fn gradient_loss(error: Tensor<4>) -> Tensor<1> {
    let [b, c, h, w] = error.dims();
    let mut dx = error.clone().slice([0..b, 0..c, 0..h, 1..w]);
    dx = dx - error.clone().slice([0..b, 0..c, 0..h, 0..w - 1]);
    let dy =
        error.clone().slice([0..b, 0..c, 1..h, 0..w]) - error.slice([0..b, 0..c, 0..h - 1, 0..w]);
    (dx.abs().mean() + dy.abs().mean()) * 0.5
}

pub(super) fn extrema_loss(pred: Tensor<4>, truth: Tensor<4>) -> Tensor<1> {
    let p = pack(pred, 4);
    let t = pack(truth, 4);
    let bright = p.clone().max_dim(1) - t.clone().max_dim(1);
    let dark = p.min_dim(1) - t.min_dim(1);
    (bright.powf_scalar(2.) + dark.powf_scalar(2.)).mean() * 0.5
}

pub(super) fn reduction_loss(error: Tensor<4>) -> Tensor<1> {
    let local = pack(error.clone(), 2).mean_dim(1);
    let small = pack(error, 4).mean_dim(1);
    local.powf_scalar(2.).mean() + small.powf_scalar(2.).mean()
}

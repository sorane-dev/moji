pub mod dataset;
pub mod encoder;
pub mod spatial_strokes;
pub mod stroke_net;
pub mod train;

use std::path::Path;

use burn::prelude::*;
use burn::store::{BurnpackStore, ModuleSnapshot};
use moji_glyph_io::GlyphFeatures;

pub use encoder::{GlyphEncoderNet, nt_xent_loss};
pub use stroke_net::{KageStrokeNet, MAX_STROKE_STEPS, StrokeBatch};
pub use train::{
    StrokeTrainingOptions, TrainConfig, TrainMetrics, train_encoder, train_stroke_net,
    train_stroke_samples, train_stroke_samples_with_options,
};

pub fn resolve_burn_device(name: &str) -> Device {
    match name.trim().to_lowercase().as_str() {
        #[cfg(feature = "wgpu")]
        "wgpu" => Device::wgpu(burn::tensor::DeviceKind::DiscreteGpu(0)),
        #[cfg(feature = "cuda")]
        "cuda" => Device::cuda(0),
        #[cfg(feature = "metal")]
        "metal" => Device::metal(0),
        _ => Device::flex(),
    }
}

pub fn features_to_tensor(feat: &GlyphFeatures, device: &Device) -> Tensor<4> {
    batch_features_to_tensor(&[feat], device)
}

pub fn batch_features_to_tensor(feats: &[&GlyphFeatures], device: &Device) -> Tensor<4> {
    let b = feats.len();
    let s = 64usize;
    let hw = s * s;
    let mut flat = Vec::with_capacity(b * 5 * hw);
    for f in feats {
        assert_eq!(f.size, 64, "neural models expect 64x64 GlyphFeatures");
        flat.extend_from_slice(&f.ink);
        flat.extend_from_slice(&f.sdf);
        flat.extend_from_slice(&f.skeleton);
        flat.extend_from_slice(&f.orient_x);
        flat.extend_from_slice(&f.orient_y);
    }
    Tensor::<1>::from_floats(flat.as_slice(), device).reshape([b, 5, s, s])
}

pub fn save_module_bpk<M: ModuleSnapshot>(model: &M, path: &Path) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let mut store = BurnpackStore::from_file(path).overwrite(true);
    model.save_into(&mut store).map_err(|e| format!("{e:?}"))?;
    Ok(())
}

pub fn load_module_bpk<M: ModuleSnapshot>(model: &mut M, path: &Path) -> Result<(), String> {
    let mut store = BurnpackStore::from_file(path);
    model.load_from(&mut store).map_err(|e| format!("{e:?}"))?;
    Ok(())
}

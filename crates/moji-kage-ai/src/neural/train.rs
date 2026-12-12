use std::path::Path;

use burn::optim::{AdamWConfig, GradientsParams};
use burn::prelude::*;
use moji_glyph_io::{is_non_empty_kage, GlyphWikiDataset};
use serde::{Deserialize, Serialize};

use crate::index::classify_glyphwiki_name;
use crate::neural::dataset::{
    build_multi_script_samples, collate_stroke_batch, make_contrastive_views, StrokeTrainingSample,
};
use crate::neural::encoder::{nt_xent_loss, GlyphEncoderNet};
use crate::neural::stroke_net::KageStrokeNet;
use crate::neural::{resolve_burn_device, save_module_bpk};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TrainConfig {
    pub epochs: usize,
    pub batch_size: usize,
    pub max_samples: usize,
    pub learning_rate: f64,
    pub device_name: String,
    pub seed: u64,
}

impl Default for TrainConfig {
    fn default() -> Self {
        Self {
            epochs: 3,
            batch_size: 8,
            max_samples: 256,
            learning_rate: 1e-3,
            device_name: "flex".to_string(),
            seed: 42,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TrainMetrics {
    pub model_kind: String,
    pub device: String,
    pub num_samples: usize,
    pub epoch_losses: Vec<f32>,
    pub checkpoint_path: String,
}

pub fn train_encoder(
    gw: &GlyphWikiDataset,
    cfg: &TrainConfig,
    out_path: &Path,
) -> Result<TrainMetrics, String> {
    let device = resolve_burn_device(&cfg.device_name);
    device.seed(cfg.seed);
    let autodiff_device = device.clone().autodiff();

    let mut names: Vec<String> = Vec::new();
    for name in &gw.names {
        let Some(kage) = gw.lookup(name) else {
            continue;
        };
        if !is_non_empty_kage(kage) {
            continue;
        }
        if let Some((_, prio)) = classify_glyphwiki_name(name) {
            if prio <= 2 {
                names.push(name.clone());
                if names.len() >= cfg.max_samples {
                    break;
                }
            }
        }
    }
    if names.len() < 4 {
        return Err("insufficient GlyphWiki entries to train encoder".into());
    }

    let mut model = GlyphEncoderNet::new(&autodiff_device);
    let mut optim = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut epoch_losses = Vec::with_capacity(cfg.epochs);

    for epoch in 0..cfg.epochs {
        let mut total_loss = 0.0f32;
        let mut steps = 0usize;
        for (bi, chunk) in names.chunks(cfg.batch_size.max(2)).enumerate() {
            if chunk.len() < 2 {
                continue;
            }
            let (va, vb) = make_contrastive_views(
                gw,
                chunk,
                &autodiff_device,
                cfg.seed + (epoch * 1000 + bi) as u64,
            );
            let z1 = model.forward(va);
            let z2 = model.forward(vb);
            let loss = nt_xent_loss(z1, z2, 0.15);
            let loss_val = loss.clone().into_scalar::<f32>();
            let grads = loss.backward();
            let grads = GradientsParams::from_grads(grads, &model);
            model = optim.step(cfg.learning_rate, model, grads);
            total_loss += loss_val;
            steps += 1;
        }
        let avg = total_loss / steps.max(1) as f32;
        epoch_losses.push(avg);
        eprintln!(
            "[Burn Encoder] epoch {}/{} loss={:.4}",
            epoch + 1,
            cfg.epochs,
            avg
        );
    }

    let valid_model = model.valid();
    save_module_bpk(&valid_model, out_path)?;
    Ok(TrainMetrics {
        model_kind: "encoder".to_string(),
        device: cfg.device_name.clone(),
        num_samples: names.len(),
        epoch_losses,
        checkpoint_path: out_path.display().to_string(),
    })
}

pub fn train_stroke_net(
    gw: &GlyphWikiDataset,
    cfg: &TrainConfig,
    out_path: &Path,
) -> Result<TrainMetrics, String> {
    let device = resolve_burn_device(&cfg.device_name);
    device.seed(cfg.seed);
    let autodiff_device = device.clone().autodiff();

    let samples = build_multi_script_samples(gw, cfg.max_samples, true);
    if samples.is_empty() {
        return Err("no stroke training samples found".into());
    }

    let mut model = KageStrokeNet::new(&autodiff_device);
    let mut optim = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut epoch_losses = Vec::with_capacity(cfg.epochs);

    for epoch in 0..cfg.epochs {
        let mut total_loss = 0.0f32;
        let mut steps = 0usize;
        let refs: Vec<&StrokeTrainingSample> = samples.iter().collect();
        for chunk in refs.chunks(cfg.batch_size.max(1)) {
            let batch = collate_stroke_batch(chunk, &autodiff_device);
            let loss = model.forward_loss(batch);
            let loss_val = loss.clone().into_scalar::<f32>();
            let grads = loss.backward();
            let grads = GradientsParams::from_grads(grads, &model);
            model = optim.step(cfg.learning_rate, model, grads);
            total_loss += loss_val;
            steps += 1;
        }
        let avg = total_loss / steps.max(1) as f32;
        epoch_losses.push(avg);
        eprintln!(
            "[Burn KageStrokeNet] epoch {}/{} loss={:.4}",
            epoch + 1,
            cfg.epochs,
            avg
        );
    }

    let valid_model = model.valid();
    save_module_bpk(&valid_model, out_path)?;
    Ok(TrainMetrics {
        model_kind: "stroke".to_string(),
        device: cfg.device_name.clone(),
        num_samples: samples.len(),
        epoch_losses,
        checkpoint_path: out_path.display().to_string(),
    })
}

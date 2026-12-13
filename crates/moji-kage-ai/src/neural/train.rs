use std::path::Path;

use burn::optim::{AdamWConfig, GradientsParams};
use burn::prelude::*;
use moji_glyph_io::{GlyphWikiDataset, is_non_empty_kage};
use serde::{Deserialize, Serialize};

use crate::index::{GlyphCategory, classify_glyphwiki_name};
use crate::neural::dataset::{
    StrokeTrainingSample, build_multi_script_samples_with_priority, collate_stroke_batch,
    make_contrastive_views, sample_strided, shuffle_deterministic,
};
use crate::neural::encoder::{GlyphEncoderNet, nt_xent_loss};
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
    #[serde(default)]
    pub priority_names: Vec<String>,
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
            priority_names: Vec::new(),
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

fn cosine_lr(base_lr: f64, epoch: usize, epochs: usize) -> f64 {
    let frac = epoch as f64 / epochs.max(1) as f64;
    base_lr * (0.1 + 0.9 * 0.5 * (1.0 + (std::f64::consts::PI * frac).cos()))
}

pub fn train_encoder(
    gw: &GlyphWikiDataset,
    cfg: &TrainConfig,
    out_path: &Path,
) -> Result<TrainMetrics, String> {
    let device = resolve_burn_device(&cfg.device_name);
    device.seed(cfg.seed);
    let autodiff_device = device.clone().autodiff();

    let mut bmp_kanji = Vec::new();
    let mut components = Vec::new();
    let mut kana_hentaigana = Vec::new();
    let mut gj_existing = Vec::new();

    for name in &gw.names {
        let Some(kage) = gw.lookup(name) else {
            continue;
        };
        if !is_non_empty_kage(kage) {
            continue;
        }
        if let Some((cat, prio)) = classify_glyphwiki_name(name) {
            match cat {
                GlyphCategory::Component(_) => components.push(name.clone()),
                GlyphCategory::Kana | GlyphCategory::Hentaigana => {
                    kana_hentaigana.push(name.clone())
                }
                GlyphCategory::GjExisting => gj_existing.push(name.clone()),
                GlyphCategory::WholeKanji if prio <= 2 => bmp_kanji.push(name.clone()),
                _ => {}
            }
        }
    }

    let mut names = Vec::with_capacity(cfg.max_samples);
    let valid_priority: Vec<String> = cfg
        .priority_names
        .iter()
        .filter(|name| gw.lookup(name).is_some_and(is_non_empty_kage))
        .cloned()
        .collect();
    if !valid_priority.is_empty() && cfg.max_samples > 0 {
        let prio_cap = (cfg.max_samples / 4).max(1);
        'outer: for _round in 0..3 {
            for pname in &valid_priority {
                if names.len() >= prio_cap {
                    break 'outer;
                }
                names.push(pname.clone());
            }
        }
    }

    let rem_samples = cfg.max_samples.saturating_sub(names.len());
    let k_cap = (rem_samples * 55) / 100;
    let c_cap = (rem_samples * 20) / 100;
    let h_cap = (rem_samples * 15) / 100;
    let g_cap = rem_samples.saturating_sub(k_cap + c_cap + h_cap);
    names.extend(sample_strided(bmp_kanji, k_cap));
    names.extend(sample_strided(components, c_cap));
    names.extend(sample_strided(kana_hentaigana, h_cap));
    names.extend(sample_strided(gj_existing, g_cap));

    if names.len() < 4 {
        return Err("insufficient GlyphWiki entries to train encoder".into());
    }

    let mut model = GlyphEncoderNet::new(&autodiff_device);
    let mut optim = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut epoch_losses = Vec::with_capacity(cfg.epochs);

    for epoch in 0..cfg.epochs {
        let lr = cosine_lr(cfg.learning_rate, epoch, cfg.epochs);
        shuffle_deterministic(&mut names, cfg.seed.wrapping_add(epoch as u64 + 1));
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
            model = optim.step(lr, model, grads);
            total_loss += loss_val;
            steps += 1;
        }
        let avg = total_loss / steps.max(1) as f32;
        epoch_losses.push(avg);
        eprintln!(
            "[Burn Encoder] epoch {}/{} loss={:.4} lr={:.5}",
            epoch + 1,
            cfg.epochs,
            avg,
            lr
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

    let samples =
        build_multi_script_samples_with_priority(gw, cfg.max_samples, true, &cfg.priority_names);
    if samples.is_empty() {
        return Err("no stroke training samples found".into());
    }

    let mut model = KageStrokeNet::new(&autodiff_device);
    let mut optim = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut epoch_losses = Vec::with_capacity(cfg.epochs);
    let mut indices: Vec<usize> = (0..samples.len()).collect();

    for epoch in 0..cfg.epochs {
        let lr = cosine_lr(cfg.learning_rate, epoch, cfg.epochs);
        shuffle_deterministic(&mut indices, cfg.seed.wrapping_add(epoch as u64 + 101));
        let mut total_loss = 0.0f32;
        let mut steps = 0usize;
        for idx_chunk in indices.chunks(cfg.batch_size.max(1)) {
            let chunk: Vec<&StrokeTrainingSample> =
                idx_chunk.iter().map(|&i| &samples[i]).collect();
            let batch = collate_stroke_batch(&chunk, &autodiff_device);
            let loss = model.forward_loss(batch);
            let loss_val = loss.clone().into_scalar::<f32>();
            let grads = loss.backward();
            let grads = GradientsParams::from_grads(grads, &model);
            model = optim.step(lr, model, grads);
            total_loss += loss_val;
            steps += 1;
        }
        let avg = total_loss / steps.max(1) as f32;
        epoch_losses.push(avg);
        eprintln!(
            "[Burn KageStrokeNet] epoch {}/{} loss={:.4} lr={:.5}",
            epoch + 1,
            cfg.epochs,
            avg,
            lr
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

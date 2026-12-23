//! Spatial stroke detection experiment. All coordinates, stroke attributes and
//! counts are predicted from pixels. Grid slots replace autoregressive history.
mod joint_loss;
mod render_loss;
pub use render_loss::SIDE as RENDER_LOSS_SIZE;
use render_loss::{RenderTargets, soft_render_loss};
use std::{fs, path::Path};

use burn::{
    nn::{
        Linear, LinearConfig, PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
        loss::CrossEntropyLossConfig,
    },
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::{gelu, sigmoid},
};
use moji_glyph_io::GlyphFeatures;
use moji_kage_format::doc::{ComponentRef, KageEntry, KageGlyph, KageStroke, Point};

use super::{
    TrainConfig, TrainMetrics, batch_features_to_tensor,
    dataset::{StrokeTrainingSample, canonicalize_stroke_order, shuffle_deterministic},
    load_module_bpk, resolve_burn_device, save_module_bpk,
    stroke_net::{
        HEAD_CLASSES, KIND_CLASSES, MAX_STROKE_STEPS, TAIL_CLASSES, argmax, head_to_idx,
        kind_to_idx, masked_ce_3d, stroke_entry, tail_to_idx,
    },
};

const SIDE: usize = 16;
const SLOTS: usize = 3;
const ANCHORS: usize = SIDE * SIDE * SLOTS;
const STROKE_WIDTH: usize = 2 + KIND_CLASSES + HEAD_CLASSES + TAIL_CLASSES + 8;

/// Ground-truth component ID and affine placement, or a geometric primitive.
#[derive(Clone, Debug)]
pub struct SpatialToken {
    anchor: Point,
    kind: usize,
    head: usize,
    tail: usize,
    points: Vec<Point>,
}

impl SpatialToken {
    pub fn stroke(stroke: &KageStroke) -> Self {
        Self {
            anchor: stroke.points[0],
            kind: kind_to_idx(stroke.kind),
            head: head_to_idx(stroke.head),
            tail: tail_to_idx(stroke.tail),
            points: stroke.points.clone(),
        }
    }

    pub fn component(class: usize, reference: &ComponentRef, anchor: Point) -> Self {
        Self {
            anchor,
            kind: KIND_CLASSES + class,
            head: 0,
            tail: 0,
            points: vec![
                Point::new(reference.x1, reference.y1),
                Point::new(reference.x2, reference.y2),
            ],
        }
    }
}

#[derive(Module, Debug)]
pub struct SpatialStrokeNet {
    conv1: Conv2d,
    conv2: Conv2d,
    conv3: Conv2d,
    conv4: Conv2d,
    slots: Conv2d,
    count: Linear,
    component_classes: usize,
}

fn conv(input: usize, output: usize, stride: usize, device: &Device) -> Conv2d {
    Conv2dConfig::new([input, output], [3, 3])
        .with_stride([stride; 2])
        .with_padding(PaddingConfig2d::Same)
        .init(device)
}

impl SpatialStrokeNet {
    pub fn new(device: &Device) -> Self {
        Self::with_components(device, 0)
    }

    pub fn with_components(device: &Device, component_classes: usize) -> Self {
        Self {
            conv1: conv(5, 32, 2, device),
            conv2: conv(32, 64, 2, device),
            conv3: conv(64, 96, 1, device),
            conv4: conv(96, 96, 1, device),
            slots: Conv2dConfig::new([96, SLOTS * (STROKE_WIDTH + component_classes)], [1, 1])
                .init(device),
            count: LinearConfig::new(96, MAX_STROKE_STEPS).init(device),
            component_classes,
        }
    }

    fn forward(&self, images: Tensor<4>) -> (Tensor<3>, Tensor<2>) {
        let device = images.device();
        let width = STROKE_WIDTH + self.component_classes;
        let x = gelu(self.conv1.forward(images));
        let x = gelu(self.conv2.forward(x));
        let x = gelu(self.conv3.forward(x));
        let x = gelu(self.conv4.forward(x.clone()) + x);
        let [b, channels, _, _] = x.dims();
        let count = self
            .count
            .forward(x.clone().mean_dim(2).mean_dim(3).reshape([b, channels]));
        let slots = self
            .slots
            .forward(x)
            .permute([0, 2, 3, 1])
            .reshape([b, ANCHORS, width]);
        let fields = slots.clone().slice([0..b, 0..ANCHORS, 0..width - 8]);
        let offsets = slots.slice([0..b, 0..ANCHORS, width - 8..width]);
        let centers: Vec<f32> = (0..SIDE * SIDE)
            .flat_map(|i| {
                let x = ((i % SIDE) as f32 + 0.5) / SIDE as f32;
                let y = ((i / SIDE) as f32 + 0.5) / SIDE as f32;
                (0..SLOTS).flat_map(move |_| [x, y, x, y, x, y, x, y])
            })
            .collect();
        let centers =
            Tensor::<1>::from_floats(centers.as_slice(), &device).reshape([1, ANCHORS, 8]);
        let coordinates = centers + (sigmoid(offsets) * 2. - 1.);
        (Tensor::cat(vec![fields, coordinates], 2), count)
    }

    fn loss(
        &self,
        features: &[&GlyphFeatures],
        samples: &[&[SpatialToken]],
        render: Option<(&[&[f32]], f32)>,
        joints: Option<(&[&[joint_loss::Joint]], f32)>,
        device: &Device,
    ) -> Tensor<1> {
        let b = samples.len();
        let width = STROKE_WIDTH + self.component_classes;
        let (output, count) = self.forward(batch_features_to_tensor(features, device));
        let mut codes = [
            vec![0i64; b * ANCHORS],
            vec![0; b * ANCHORS],
            vec![0; b * ANCHORS],
            vec![0; b * ANCHORS],
        ];
        let mut active = vec![0f32; b * ANCHORS];
        let mut primitive = active.clone();
        let mut coordinates = vec![0f32; b * ANCHORS * 8];
        let mut mask = coordinates.clone();
        let mut counts = Vec::with_capacity(b);
        let mut render_targets = render.map(|_| RenderTargets::new(b));
        let mut assigned = joints.map(|_| {
            samples
                .iter()
                .map(|tokens| vec![None; tokens.len()])
                .collect::<Vec<_>>()
        });
        for (sample_idx, sample) in samples.iter().enumerate() {
            let mut occupied = [0; SIDE * SIDE];
            let mut included = 0;
            for (index, token) in sample.iter().enumerate() {
                let p = token.anchor;
                let grid =
                    |coordinate: f32| ((coordinate / 200. * SIDE as f32) as usize).min(SIDE - 1);
                let cell = grid(p.y) * SIDE + grid(p.x);
                if occupied[cell] == SLOTS {
                    continue;
                }
                let anchor = sample_idx * ANCHORS + cell * SLOTS + occupied[cell];
                occupied[cell] += 1;
                if let Some(assigned) = assigned.as_mut() {
                    assigned[sample_idx][index] = Some(anchor);
                }
                if let Some(labels) = render_targets.as_mut() {
                    labels.set(sample_idx, included as usize, anchor, token);
                }
                included += 1;
                codes[0][anchor] = 1;
                codes[1][anchor] = token.kind as i64;
                codes[2][anchor] = token.head as i64;
                codes[3][anchor] = token.tail as i64;
                active[anchor] = 1.;
                primitive[anchor] = if token.kind < KIND_CLASSES { 1. } else { 0. };
                for (index, point) in token.points.iter().enumerate() {
                    let base = anchor * 8 + index * 2;
                    coordinates[base] = point.x / 200.;
                    coordinates[base + 1] = point.y / 200.;
                    mask[base..base + 2].fill(1.);
                }
            }
            counts.push(included);
        }
        let float = |values: &[f32]| Tensor::<1>::from_floats(values, device).reshape([b, ANCHORS]);
        let active = float(&active);
        let inactive = active.clone().neg() + 1.;
        let primitive = float(&primitive);
        let int =
            |values: &[i64]| Tensor::<1, Int>::from_ints(values, device).reshape([b, ANCHORS]);
        let slice = |start, end| output.clone().slice([0..b, 0..ANCHORS, start..end]);
        let ce = |start, width, targets: &[i64], mask| {
            masked_ce_3d(
                slice(start, start + width),
                int(targets),
                mask,
                b,
                ANCHORS,
                width,
            )
        };
        let kind_start = 2;
        let kind_classes = KIND_CLASSES + self.component_classes;
        let head_start = kind_start + kind_classes;
        let tail_start = head_start + HEAD_CLASSES;
        let points_start = tail_start + TAIL_CLASSES;
        let count_loss = CrossEntropyLossConfig::new().init(device).forward(
            count,
            Tensor::<1, Int>::from_ints(counts.as_slice(), device),
        );
        let targets =
            Tensor::<1>::from_floats(coordinates.as_slice(), device).reshape([b, ANCHORS, 8]);
        let weights = Tensor::<1>::from_floats(mask.as_slice(), device).reshape([b, ANCHORS, 8]);
        let distance = ((slice(points_start, width) - targets).abs() * weights.clone()).sum()
            / (weights.sum() + 1e-4);
        let supervised = ce(0, 2, &codes[0], active.clone())
            + ce(0, 2, &codes[0], inactive)
            + ce(kind_start, kind_classes, &codes[1], active)
            + 0.5 * ce(head_start, HEAD_CLASSES, &codes[2], primitive.clone())
            + 0.5 * ce(tail_start, TAIL_CLASSES, &codes[3], primitive)
            + 12. * distance
            + count_loss;
        let prediction = slice(points_start, width);
        let mut total = supervised;
        if let (Some(labels), Some((masks, weight))) = (render_targets, render) {
            total = total + soft_render_loss(prediction.clone(), labels, masks, device) * weight;
        }
        if let (Some(slots), Some((relations, weight))) = (assigned, joints)
            && let Some(loss) = joint_loss::loss(prediction, relations, &slots, device)
        {
            total = total + loss * weight;
        }
        total
    }

    pub fn decode(&self, features: &[&GlyphFeatures], device: &Device) -> Vec<KageGlyph> {
        self.decode_program(features, &[], device)
    }

    pub fn decode_program(
        &self,
        features: &[&GlyphFeatures],
        components: &[String],
        device: &Device,
    ) -> Vec<KageGlyph> {
        assert_eq!(self.component_classes, components.len());
        let width = STROKE_WIDTH + self.component_classes;
        let (output, counts) = self.forward(batch_features_to_tensor(features, device));
        let output = output
            .into_data()
            .try_to_vec::<f32>()
            .expect("stroke slots are FP32");
        let counts = counts
            .into_data()
            .try_to_vec::<f32>()
            .expect("stroke count is FP32");
        output
            .chunks_exact(ANCHORS * width)
            .zip(counts.as_chunks::<MAX_STROKE_STEPS>().0)
            .map(|(output, count)| {
                let mut slots: Vec<_> = output.chunks_exact(width).collect();
                slots.sort_by(|a, b| (b[1] - b[0]).total_cmp(&(a[1] - a[0])));
                let mut entries: Vec<_> = slots
                    .iter()
                    .take(argmax(count).max(1))
                    .filter_map(|row| {
                        let (kind, row) = row[2..].split_at(KIND_CLASSES + self.component_classes);
                        let (head, row) = row.split_at(HEAD_CLASSES);
                        let (tail, coords) = row.split_at(TAIL_CLASSES);
                        let kind = argmax(kind);
                        if kind < KIND_CLASSES {
                            return Some(stroke_entry(kind, argmax(head), argmax(tail), coords));
                        }
                        let [x1, y1, x2, y2] = [coords[0], coords[1], coords[2], coords[3]]
                            .map(|value| (value * 200.).clamp(0., 200.));
                        if x2 - x1 < 0.5 || y2 - y1 < 0.5 {
                            return None;
                        }
                        Some(KageEntry::Component(ComponentRef {
                            a1: 0,
                            a2: 0,
                            x1,
                            y1,
                            x2,
                            y2,
                            name: components[kind - KIND_CLASSES].clone(),
                            stretch: None,
                        }))
                    })
                    .collect();
                if self.component_classes == 0 {
                    let mut strokes: Vec<_> = entries
                        .into_iter()
                        .filter_map(|entry| match entry {
                            KageEntry::Stroke(stroke) => Some(stroke),
                            _ => None,
                        })
                        .collect();
                    canonicalize_stroke_order(&mut strokes);
                    entries = strokes.into_iter().map(KageEntry::Stroke).collect();
                } else {
                    // Stable paint order for mixed programs. Component expansion
                    // itself retains the dictionary component's internal order.
                    let origin = |entry: &KageEntry| match entry {
                        KageEntry::Stroke(stroke) => stroke.points[0],
                        KageEntry::Component(part) => Point::new(part.x1, part.y1),
                        KageEntry::Transform(_) => unreachable!(),
                    };
                    entries.sort_by(|a, b| {
                        let (a, b) = (origin(a), origin(b));
                        a.y.total_cmp(&b.y).then_with(|| a.x.total_cmp(&b.x))
                    });
                }
                KageGlyph { entries }
            })
            .collect()
    }
}

pub fn train_spatial_stroke_net(
    views: &[Vec<&StrokeTrainingSample>],
    config: &TrainConfig,
    initial: Option<&Path>,
    path: &Path,
) -> Result<TrainMetrics, String> {
    let targets: Vec<_> = views
        .first()
        .into_iter()
        .flatten()
        .map(|sample| sample.strokes.iter().map(SpatialToken::stroke).collect())
        .collect();
    let features: Vec<Vec<_>> = views
        .iter()
        .map(|view| view.iter().map(|sample| &sample.features).collect())
        .collect();
    train_spatial_program_net(
        &features,
        &targets,
        0,
        config,
        initial,
        path,
        SpatialSupervision::default(),
    )
}

#[derive(Debug, Default, Clone, Copy)]
pub struct SpatialSupervision<'a> {
    pub raster: Option<(&'a [Vec<f32>], f32)>,
    pub joint_weight: f32,
}

pub fn train_spatial_program_net(
    views: &[Vec<&GlyphFeatures>],
    targets: &[Vec<SpatialToken>],
    component_classes: usize,
    config: &TrainConfig,
    initial: Option<&Path>,
    path: &Path,
    supervision: SpatialSupervision<'_>,
) -> Result<TrainMetrics, String> {
    let SpatialSupervision {
        raster: raster_supervision,
        joint_weight,
    } = supervision;
    let n = views.first().map_or(0, Vec::len);
    if n == 0
        || targets.len() != n
        || config.epochs == 0
        || config.batch_size == 0
        || views.iter().any(|view| view.len() != n)
    {
        return Err(
            "spatial training requires compatible views and positive batch and epoch counts".into(),
        );
    }
    if targets.iter().any(|program| {
        program.is_empty()
            || program.len() >= MAX_STROKE_STEPS
            || program
                .iter()
                .any(|token| token.kind >= KIND_CLASSES + component_classes)
    }) {
        return Err("spatial targets must fit the entry budget and component vocabulary".into());
    }
    if let Some((masks, weight)) = raster_supervision
        && (component_classes != 0
            || masks.len() != n
            || masks
                .iter()
                .any(|mask| mask.len() != RENDER_LOSS_SIZE * RENDER_LOSS_SIZE)
            || !weight.is_finite()
            || weight <= 0.)
    {
        return Err(
            "raster supervision requires one matching primitive teacher raster per glyph".into(),
        );
    }
    if !joint_weight.is_finite()
        || joint_weight < 0.
        || (joint_weight > 0. && component_classes != 0)
    {
        return Err("joint supervision requires primitives and a finite nonnegative weight".into());
    }
    let joints: Option<Vec<_>> = (joint_weight > 0.).then(|| {
        targets
            .iter()
            .map(|tokens| joint_loss::teacher_joints(tokens))
            .collect()
    });
    let device = resolve_burn_device(&config.device_name);
    device.seed(config.seed);
    let device = device.autodiff();
    let mut model = SpatialStrokeNet::with_components(&device, component_classes);
    if let Some(initial) = initial {
        load_module_bpk(&mut model, initial)?;
    }
    let mut optimizer = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut indices: Vec<_> = (0..n).collect();
    let mut losses = Vec::with_capacity(config.epochs);
    let checkpoint_tmp = path.with_extension("epoch-tmp.bpk");
    for epoch in 0..config.epochs {
        shuffle_deterministic(&mut indices, config.seed + epoch as u64);
        let lr = super::train::cosine_lr(config.learning_rate, epoch, config.epochs);
        let mut sum = 0.;
        let mut count = 0;
        for chunk in indices.chunks(config.batch_size) {
            let samples: Vec<_> = chunk
                .iter()
                .map(|&i| views[(epoch + i) % views.len()][i])
                .collect();
            let labels: Vec<_> = chunk.iter().map(|&i| targets[i].as_slice()).collect();
            let masks = raster_supervision.map(|(masks, weight)| {
                let masks: Vec<_> = chunk.iter().map(|&i| masks[i].as_slice()).collect();
                (masks, weight)
            });
            let joints_in_batch = joints.as_ref().map(|joints| {
                chunk
                    .iter()
                    .map(|&i| joints[i].as_slice())
                    .collect::<Vec<_>>()
            });
            let loss = model.loss(
                &samples,
                &labels,
                masks
                    .as_ref()
                    .map(|(masks, weight)| (masks.as_slice(), *weight)),
                joints_in_batch
                    .as_deref()
                    .map(|joints| (joints, joint_weight)),
                &device,
            );
            let batch_loss = loss.clone().into_scalar::<f32>();
            if !batch_loss.is_finite() {
                return Err(format!("nonfinite spatial loss in epoch {}", epoch + 1));
            }
            let grads = GradientsParams::from_grads(loss.backward(), &model);
            model = optimizer.step(lr, model, grads);
            sum += batch_loss;
            count += 1;
        }
        let loss = sum / count as f32;
        losses.push(loss);
        eprintln!(
            "[Burn SpatialStrokeNet] epoch {}/{} loss={loss:.4} lr={lr:.5}",
            epoch + 1,
            config.epochs
        );
        save_module_bpk(&model.valid(), &checkpoint_tmp)?;
        fs::rename(&checkpoint_tmp, path).map_err(|err| err.to_string())?;
    }
    Ok(TrainMetrics {
        model_kind: if component_classes == 0 {
            "spatial-stroke"
        } else {
            "spatial-program"
        }
        .into(),
        device: config.device_name.clone(),
        num_samples: n,
        epoch_losses: losses,
        checkpoint_path: path.display().to_string(),
    })
}

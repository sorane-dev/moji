use burn::nn::{
    Embedding, EmbeddingConfig, LayerNorm, LayerNormConfig, Linear, LinearConfig, PaddingConfig2d,
    conv::{Conv2d, Conv2dConfig},
};
use burn::prelude::*;
use burn::tensor::activation::{gelu, log_softmax, sigmoid, softmax};
use moji_glyph_io::GlyphFeatures;
use moji_kage_format::doc::{KageEntry, KageGlyph, KageStroke, Point, StrokeKind};

use super::encoder::{l2_normalize, nt_xent_loss};
use crate::neural::{batch_features_to_tensor, features_to_tensor};

pub const MAX_STROKE_STEPS: usize = 24;
pub const KIND_CLASSES: usize = 6;
pub const HEAD_CLASSES: usize = 6;
pub const TAIL_CLASSES: usize = 10;

pub const HEAD_VOCAB: [u32; HEAD_CLASSES] = [0, 2, 7, 12, 22, 32];
pub const TAIL_VOCAB: [u32; TAIL_CLASSES] = [0, 2, 4, 5, 6, 7, 8, 13, 23, 32];
pub const KIND_VOCAB: [StrokeKind; KIND_CLASSES] = [
    StrokeKind::Straight,
    StrokeKind::Curve,
    StrokeKind::Bend,
    StrokeKind::Otsu,
    StrokeKind::Cubic,
    StrokeKind::VertCurve,
];

pub fn kind_to_idx(k: StrokeKind) -> usize {
    match k {
        StrokeKind::Straight => 0,
        StrokeKind::Curve => 1,
        StrokeKind::Bend => 2,
        StrokeKind::Otsu => 3,
        StrokeKind::Cubic => 4,
        StrokeKind::VertCurve => 5,
    }
}

pub fn head_to_idx(h: u32) -> usize {
    let base = h % 100;
    HEAD_VOCAB.iter().position(|&v| v == base).unwrap_or(0)
}

pub fn tail_to_idx(t: u32) -> usize {
    let base = t % 100;
    TAIL_VOCAB.iter().position(|&v| v == base).unwrap_or(0)
}

#[derive(Debug, Clone)]
pub struct StrokeBatch {
    pub images: Tensor<4>,
    pub prev_kind: Tensor<2, Int>,
    pub prev_head: Tensor<2, Int>,
    pub prev_tail: Tensor<2, Int>,
    pub prev_coords: Tensor<3>,
    pub tgt_stop: Tensor<2, Int>,
    pub tgt_kind: Tensor<2, Int>,
    pub tgt_head: Tensor<2, Int>,
    pub tgt_tail: Tensor<2, Int>,
    pub tgt_coords: Tensor<3>,
    pub step_valid_mask: Tensor<2>,
    pub stroke_active_mask: Tensor<2>,
    pub coord_mask: Tensor<3>,
}

pub(super) fn stroke_queries(
    batch: usize,
    steps: usize,
    device: &Device,
) -> (Tensor<2, Int>, Tensor<2, Int>, Tensor<2, Int>, Tensor<3>) {
    (
        Tensor::full([batch, steps], 6, device),
        Tensor::full([batch, steps], HEAD_CLASSES as i64, device),
        Tensor::full([batch, steps], TAIL_CLASSES as i64, device),
        Tensor::zeros([batch, steps, 8], device),
    )
}

#[derive(Module, Debug)]
struct MultiHeadAttn {
    wq: Linear,
    wk: Linear,
    wv: Linear,
    wo: Linear,
    n_heads: usize,
    d_head: usize,
}

impl MultiHeadAttn {
    fn new(d_model: usize, n_heads: usize, device: &Device) -> Self {
        Self {
            wq: LinearConfig::new(d_model, d_model).init(device),
            wk: LinearConfig::new(d_model, d_model).init(device),
            wv: LinearConfig::new(d_model, d_model).init(device),
            wo: LinearConfig::new(d_model, d_model).init(device),
            n_heads,
            d_head: d_model / n_heads,
        }
    }

    fn forward(
        &self,
        q_in: Tensor<3>,
        k_in: Tensor<3>,
        v_in: Tensor<3>,
        attn_bias: Option<Tensor<4>>,
    ) -> Tensor<3> {
        let [b, tq, dm] = q_in.dims();
        let [_, tk, _] = k_in.dims();
        let q = self
            .wq
            .forward(q_in)
            .reshape([b, tq, self.n_heads, self.d_head])
            .swap_dims(1, 2);
        let k = self
            .wk
            .forward(k_in)
            .reshape([b, tk, self.n_heads, self.d_head])
            .swap_dims(1, 2);
        let v = self
            .wv
            .forward(v_in)
            .reshape([b, tk, self.n_heads, self.d_head])
            .swap_dims(1, 2);

        let scale = (self.d_head as f32).sqrt();
        let mut scores = q.matmul(k.swap_dims(2, 3)) / scale;
        if let Some(bias) = attn_bias {
            scores = scores + bias;
        }
        let probs = softmax(scores, 3);
        let ctx = probs.matmul(v).swap_dims(1, 2).reshape([b, tq, dm]);
        self.wo.forward(ctx)
    }
}

#[derive(Module, Debug)]
struct DecoderLayer {
    ln1: LayerNorm,
    self_attn: MultiHeadAttn,
    ln2: LayerNorm,
    cross_attn: MultiHeadAttn,
    ln3: LayerNorm,
    ff1: Linear,
    ff2: Linear,
}

impl DecoderLayer {
    fn new(d_model: usize, n_heads: usize, device: &Device) -> Self {
        Self {
            ln1: LayerNormConfig::new(d_model).init(device),
            self_attn: MultiHeadAttn::new(d_model, n_heads, device),
            ln2: LayerNormConfig::new(d_model).init(device),
            cross_attn: MultiHeadAttn::new(d_model, n_heads, device),
            ln3: LayerNormConfig::new(d_model).init(device),
            ff1: LinearConfig::new(d_model, d_model * 2).init(device),
            ff2: LinearConfig::new(d_model * 2, d_model).init(device),
        }
    }

    fn forward(&self, x: Tensor<3>, memory: Tensor<3>, causal_bias: Tensor<4>) -> Tensor<3> {
        let q1 = self.ln1.forward(x.clone());
        let x = x + self
            .self_attn
            .forward(q1.clone(), q1.clone(), q1, Some(causal_bias));
        let q2 = self.ln2.forward(x.clone());
        let x = x + self.cross_attn.forward(q2, memory.clone(), memory, None);
        let h = self.ln3.forward(x.clone());
        let h = self.ff2.forward(gelu(self.ff1.forward(h)));
        x + h
    }
}

#[derive(Module, Debug)]
pub struct KageStrokeNet {
    conv1: Conv2d,
    conv2: Conv2d,
    conv3: Conv2d,
    conv4: Conv2d,
    vis_pos: Embedding,
    prev_kind_emb: Embedding,
    prev_head_emb: Embedding,
    prev_tail_emb: Embedding,
    prev_coord_proj: Linear,
    step_pos_emb: Embedding,
    layer1: DecoderLayer,
    layer2: DecoderLayer,
    out_ln: LayerNorm,
    stop_head: Linear,
    kind_head: Linear,
    head_head: Linear,
    tail_head: Linear,
    coord_head: Linear,
}

#[derive(Debug, Clone)]
pub struct StrokeNetOutputs {
    pub stop_logits: Tensor<3>,
    pub kind_logits: Tensor<3>,
    pub head_logits: Tensor<3>,
    pub tail_logits: Tensor<3>,
    pub coords: Tensor<3>,
}

impl KageStrokeNet {
    pub fn new(device: &Device) -> Self {
        let d_model = 128usize;
        let n_heads = 4usize;

        let conv1 = Conv2dConfig::new([5, 32], [3, 3])
            .with_stride([2, 2])
            .with_padding(PaddingConfig2d::Same)
            .init(device);
        let conv2 = Conv2dConfig::new([32, 64], [3, 3])
            .with_stride([2, 2])
            .with_padding(PaddingConfig2d::Same)
            .init(device);
        let conv3 = Conv2dConfig::new([64, d_model], [3, 3])
            .with_stride([2, 2])
            .with_padding(PaddingConfig2d::Same)
            .init(device);
        let conv4 = Conv2dConfig::new([d_model, d_model], [3, 3])
            .with_stride([1, 1])
            .with_padding(PaddingConfig2d::Same)
            .init(device);

        Self {
            conv1,
            conv2,
            conv3,
            conv4,
            vis_pos: EmbeddingConfig::new(64, d_model).init(device),
            prev_kind_emb: EmbeddingConfig::new(8, d_model).init(device),
            prev_head_emb: EmbeddingConfig::new(HEAD_CLASSES + 1, d_model).init(device),
            prev_tail_emb: EmbeddingConfig::new(TAIL_CLASSES + 1, d_model).init(device),
            prev_coord_proj: LinearConfig::new(8, d_model).init(device),
            step_pos_emb: EmbeddingConfig::new(MAX_STROKE_STEPS + 2, d_model).init(device),
            layer1: DecoderLayer::new(d_model, n_heads, device),
            layer2: DecoderLayer::new(d_model, n_heads, device),
            out_ln: LayerNormConfig::new(d_model).init(device),
            stop_head: LinearConfig::new(d_model, 2).init(device),
            kind_head: LinearConfig::new(d_model, KIND_CLASSES).init(device),
            head_head: LinearConfig::new(d_model, HEAD_CLASSES).init(device),
            tail_head: LinearConfig::new(d_model, TAIL_CLASSES).init(device),
            coord_head: LinearConfig::new(d_model, 8).init(device),
        }
    }

    pub fn encode_visual(&self, images: Tensor<4>) -> Tensor<3> {
        let [b, _, _, _] = images.dims();
        let device = images.device();
        let x = gelu(self.conv1.forward(images));
        let x = gelu(self.conv2.forward(x));
        let x = gelu(self.conv3.forward(x));
        let x = gelu(self.conv4.forward(x));
        // [B, 128, 8, 8] -> [B, 64, 128]
        let tokens = x.reshape([b, 128, 64]).swap_dims(1, 2);
        let pos_ids: Vec<i64> = (0..64i64).collect();
        let pos = Tensor::<1, Int>::from_ints(pos_ids.as_slice(), &device).reshape([1, 64]);
        let pos_emb = self.vis_pos.forward(pos);
        tokens + pos_emb
    }

    pub fn forward_steps(
        &self,
        visual_memory: Tensor<3>,
        prev_kind: Tensor<2, Int>,
        prev_head: Tensor<2, Int>,
        prev_tail: Tensor<2, Int>,
        prev_coords: Tensor<3>,
    ) -> StrokeNetOutputs {
        let [_, t] = prev_kind.dims();
        let device = prev_kind.device();
        let pos_ids: Vec<i64> = (0..t as i64).collect();
        let pos = Tensor::<1, Int>::from_ints(pos_ids.as_slice(), &device).reshape([1, t]);

        let x = self.prev_kind_emb.forward(prev_kind)
            + self.prev_head_emb.forward(prev_head)
            + self.prev_tail_emb.forward(prev_tail)
            + self.prev_coord_proj.forward(prev_coords)
            + self.step_pos_emb.forward(pos);

        let causal_bias = make_causal_bias(t, &device);
        let x = self
            .layer1
            .forward(x, visual_memory.clone(), causal_bias.clone());
        let x = self.layer2.forward(x, visual_memory, causal_bias);
        let x = self.out_ln.forward(x);

        StrokeNetOutputs {
            stop_logits: self.stop_head.forward(x.clone()),
            kind_logits: self.kind_head.forward(x.clone()),
            head_logits: self.head_head.forward(x.clone()),
            tail_logits: self.tail_head.forward(x.clone()),
            coords: sigmoid(self.coord_head.forward(x)),
        }
    }

    pub fn forward_loss(&self, batch: StrokeBatch) -> Tensor<1> {
        self.forward_loss_paired(batch, None)
    }

    pub(super) fn forward_loss_paired(
        &self,
        batch: StrokeBatch,
        paired: Option<(Tensor<4>, f32)>,
    ) -> Tensor<1> {
        let [b, t] = batch.prev_kind.dims();
        let mem = self.encode_visual(batch.images);
        let paired_loss = paired.map(|(input, weight)| {
            let embedding = |memory: Tensor<3>| {
                let [batch, _, channels] = memory.dims();
                l2_normalize(memory.mean_dim(1).reshape([batch, channels]))
            };
            let other = self.encode_visual(input);
            nt_xent_loss(embedding(mem.clone()), embedding(other), 0.1) * weight
        });
        let out = self.forward_steps(
            mem,
            batch.prev_kind,
            batch.prev_head,
            batch.prev_tail,
            batch.prev_coords,
        );

        let stop_loss = masked_ce_3d(
            out.stop_logits,
            batch.tgt_stop,
            batch.step_valid_mask,
            b,
            t,
            2,
        );
        let kind_loss = masked_ce_3d(
            out.kind_logits,
            batch.tgt_kind,
            batch.stroke_active_mask.clone(),
            b,
            t,
            KIND_CLASSES,
        );
        let head_loss = masked_ce_3d(
            out.head_logits,
            batch.tgt_head,
            batch.stroke_active_mask.clone(),
            b,
            t,
            HEAD_CLASSES,
        );
        let tail_loss = masked_ce_3d(
            out.tail_logits,
            batch.tgt_tail,
            batch.stroke_active_mask,
            b,
            t,
            TAIL_CLASSES,
        );

        let diff = (out.coords - batch.tgt_coords) * batch.coord_mask.clone();
        let abs_diff = diff.abs();
        let beta = 0.05f32;
        let smooth_l1 = (abs_diff.clone() - beta * 0.5).clamp(0.0, 10.0)
            + (abs_diff.clamp(0.0, beta).powf_scalar(2.0) / (2.0 * beta));
        let coord_denom = batch.coord_mask.sum() + 1e-4;
        let coord_loss = smooth_l1.sum() / coord_denom;

        let supervised =
            stop_loss + kind_loss + head_loss * 0.5 + tail_loss * 0.5 + coord_loss * 12.0;
        if let Some(paired_loss) = paired_loss {
            supervised + paired_loss
        } else {
            supervised
        }
    }

    pub fn decode_kage(&self, feat: &GlyphFeatures, max_strokes: usize) -> KageGlyph {
        let device = Device::flex();
        let img = features_to_tensor(feat, &device);
        let mem = self.encode_visual(img);
        let steps = max_strokes.min(MAX_STROKE_STEPS);

        let mut pk_hist = vec![6i64]; // BOS token = 6
        let mut ph_hist = vec![HEAD_CLASSES as i64]; // BOS head
        let mut pt_hist = vec![TAIL_CLASSES as i64]; // BOS tail
        let mut pc_hist = vec![0.0f32; 8];

        let mut entries = Vec::new();
        for t in 0..steps {
            let cur_len = t + 1;
            let pk = Tensor::<1, Int>::from_ints(pk_hist.as_slice(), &device).reshape([1, cur_len]);
            let ph = Tensor::<1, Int>::from_ints(ph_hist.as_slice(), &device).reshape([1, cur_len]);
            let pt = Tensor::<1, Int>::from_ints(pt_hist.as_slice(), &device).reshape([1, cur_len]);
            let pc = Tensor::<1>::from_floats(pc_hist.as_slice(), &device).reshape([1, cur_len, 8]);

            let out = self.forward_steps(mem.clone(), pk, ph, pt, pc);
            let stop_v = softmax(out.stop_logits, 2)
                .into_data()
                .try_to_vec::<f32>()
                .unwrap_or_default();
            let stop_prob = stop_v[t * 2 + 1];
            if t >= 1 && stop_prob > 0.55 {
                break;
            }

            let kind_v = out
                .kind_logits
                .into_data()
                .try_to_vec::<f32>()
                .unwrap_or_default();
            let head_v = out
                .head_logits
                .into_data()
                .try_to_vec::<f32>()
                .unwrap_or_default();
            let tail_v = out
                .tail_logits
                .into_data()
                .try_to_vec::<f32>()
                .unwrap_or_default();
            let coord_v = out
                .coords
                .into_data()
                .try_to_vec::<f32>()
                .unwrap_or_default();

            let k_idx = argmax(&kind_v[t * KIND_CLASSES..(t + 1) * KIND_CLASSES]);
            let h_idx = argmax(&head_v[t * HEAD_CLASSES..(t + 1) * HEAD_CLASSES]);
            let tail_idx = argmax(&tail_v[t * TAIL_CLASSES..(t + 1) * TAIL_CLASSES]);
            let c_slice = &coord_v[t * 8..(t + 1) * 8];

            let kind = KIND_VOCAB[k_idx];
            let head = HEAD_VOCAB[h_idx];
            let tail = TAIL_VOCAB[tail_idx];
            let n_pts = kind.point_count();
            let mut points = Vec::with_capacity(n_pts);
            for p in 0..n_pts {
                points.push(Point::new(
                    (c_slice[p * 2] * 200.0).clamp(4.0, 196.0),
                    (c_slice[p * 2 + 1] * 200.0).clamp(4.0, 196.0),
                ));
            }
            entries.push(KageEntry::Stroke(KageStroke::new(kind, head, tail, points)));

            pk_hist.push(k_idx as i64);
            ph_hist.push(h_idx as i64);
            pt_hist.push(tail_idx as i64);
            pc_hist.extend_from_slice(c_slice);
        }

        KageGlyph { entries }
    }

    /// Greedy decoding for offline cross-font evaluation. Read back the
    /// last step of all five heads together to avoid per-glyph GPU fences.
    pub fn decode_kage_batch(
        &self,
        features: &[&GlyphFeatures],
        max_strokes: usize,
        device: &Device,
    ) -> Vec<KageGlyph> {
        if features.is_empty() {
            return Vec::new();
        }
        let b = features.len();
        let visual = self.encode_visual(batch_features_to_tensor(features, device));
        let mut kinds = vec![vec![6i64]; b];
        let mut heads = vec![vec![HEAD_CLASSES as i64]; b];
        let mut tails = vec![vec![TAIL_CLASSES as i64]; b];
        let mut coords = vec![vec![0f32; 8]; b];
        let mut finished = vec![false; b];
        let mut glyphs = vec![KageGlyph::default(); b];
        for step in 0..max_strokes.min(MAX_STROKE_STEPS) {
            let n = step + 1;
            let ids = |histories: &[Vec<i64>]| {
                let flat: Vec<_> = histories.iter().flatten().copied().collect();
                Tensor::<1, Int>::from_ints(flat.as_slice(), device).reshape([b, n])
            };
            let points: Vec<_> = coords.iter().flatten().copied().collect();
            let output = self.forward_steps(
                visual.clone(),
                ids(&kinds),
                ids(&heads),
                ids(&tails),
                Tensor::<1>::from_floats(points.as_slice(), device).reshape([b, n, 8]),
            );
            let data = output
                .packed()
                .slice([0..b, step..n, 0..OUTPUT_WIDTH])
                .into_data()
                .try_to_vec::<f32>()
                .expect("stroke decoder outputs FP32");
            for (i, row) in data.as_chunks::<OUTPUT_WIDTH>().0.iter().enumerate() {
                let (stop, kind, head, tail, coords_row) = unpack_row(row);
                finished[i] |= step > 0 && stop;
                if !finished[i] {
                    glyphs[i]
                        .entries
                        .push(stroke_entry(kind, head, tail, coords_row));
                }
                kinds[i].push(kind as i64);
                heads[i].push(head as i64);
                tails[i].push(tail as i64);
                coords[i].extend_from_slice(coords_row);
            }
            if finished.iter().all(|done| *done) {
                break;
            }
        }
        glyphs
    }

    /// One forward pass with learned position queries and no decoded prefix.
    pub fn decode_kage_queries(
        &self,
        features: &[&GlyphFeatures],
        device: &Device,
    ) -> Vec<KageGlyph> {
        if features.is_empty() {
            return Vec::new();
        }
        let (kind, head, tail, coordinates) =
            stroke_queries(features.len(), MAX_STROKE_STEPS, device);
        let visual = self.encode_visual(batch_features_to_tensor(features, device));
        let predictions = self
            .forward_steps(visual, kind, head, tail, coordinates)
            .packed()
            .into_data()
            .try_to_vec::<f32>()
            .expect("stroke decoder outputs FP32");
        predictions
            .as_chunks::<{ MAX_STROKE_STEPS * OUTPUT_WIDTH }>()
            .0
            .iter()
            .map(|sequence| {
                let mut glyph = KageGlyph::default();
                for (index, row) in sequence.as_chunks::<OUTPUT_WIDTH>().0.iter().enumerate() {
                    let (stop, kind, head, tail, coords) = unpack_row(row);
                    if (index > 0 && stop) || index == MAX_STROKE_STEPS - 1 {
                        break;
                    }
                    glyph.entries.push(stroke_entry(kind, head, tail, coords));
                }
                glyph
            })
            .collect()
    }
}

const OUTPUT_WIDTH: usize = 2 + KIND_CLASSES + HEAD_CLASSES + TAIL_CLASSES + 8;

impl StrokeNetOutputs {
    fn packed(self) -> Tensor<3> {
        Tensor::cat(
            vec![
                self.stop_logits,
                self.kind_logits,
                self.head_logits,
                self.tail_logits,
                self.coords,
            ],
            2,
        )
    }
}

fn unpack_row(row: &[f32]) -> (bool, usize, usize, usize, &[f32]) {
    let (stop, row) = row.split_at(2);
    let (kind, row) = row.split_at(KIND_CLASSES);
    let (head, row) = row.split_at(HEAD_CLASSES);
    let (tail, coords) = row.split_at(TAIL_CLASSES);
    (
        stop[1] - stop[0] > (0.55f32 / 0.45).ln(),
        argmax(kind),
        argmax(head),
        argmax(tail),
        coords,
    )
}

pub(super) fn stroke_entry(kind: usize, head: usize, tail: usize, coords: &[f32]) -> KageEntry {
    let points = coords
        .as_chunks::<2>()
        .0
        .iter()
        .take(KIND_VOCAB[kind].point_count())
        .map(|point| {
            Point::new(
                (point[0] * 200.).clamp(4., 196.),
                (point[1] * 200.).clamp(4., 196.),
            )
        })
        .collect();
    KageEntry::Stroke(KageStroke::new(
        KIND_VOCAB[kind],
        HEAD_VOCAB[head],
        TAIL_VOCAB[tail],
        points,
    ))
}
pub(super) fn argmax(slice: &[f32]) -> usize {
    let mut best_i = 0;
    let mut best_v = f32::NEG_INFINITY;
    for (i, &v) in slice.iter().enumerate() {
        if v > best_v {
            best_v = v;
            best_i = i;
        }
    }
    best_i
}

fn make_causal_bias(t: usize, device: &Device) -> Tensor<4> {
    let mut data = vec![0.0f32; t * t];
    for r in 0..t {
        for c in (r + 1)..t {
            data[r * t + c] = -1e4;
        }
    }
    Tensor::<1>::from_floats(data.as_slice(), device).reshape([1, 1, t, t])
}

pub(super) fn masked_ce_3d(
    logits: Tensor<3>,
    targets: Tensor<2, Int>,
    mask: Tensor<2>,
    b: usize,
    t: usize,
    num_classes: usize,
) -> Tensor<1> {
    let flat_logits = logits.reshape([b * t, num_classes]);
    let log_probs = log_softmax(flat_logits, 1);
    let flat_targets = targets.reshape([b * t, 1]);
    let picked = log_probs.gather(1, flat_targets).reshape([b, t]);
    let denom = mask.clone().sum() + 1e-4;
    -(picked * mask).sum() / denom
}

#[cfg(test)]
mod decode_tests {
    use super::*;
    use moji_glyph_io::extract_features_from_ink;

    #[test]
    fn greedy_batch_matches_single_image_decoding() {
        let device = Device::flex();
        let model = KageStrokeNet::new(&device);
        let mut ink = vec![0.; 64 * 64];
        ink[16 * 64..20 * 64].fill(1.);
        let horizontal = extract_features_from_ink(&ink, 64);
        ink.fill(0.);
        for row in ink.as_chunks_mut::<64>().0 {
            row[20..25].fill(1.);
        }
        let vertical = extract_features_from_ink(&ink, 64);

        let inputs = [&horizontal, &vertical];
        let batch = model.decode_kage_batch(&inputs, 4, &device);
        for (feature, decoded) in inputs.into_iter().zip(batch) {
            let expected = model.decode_kage(feature, 4);
            assert_eq!(expected.entries.len(), decoded.entries.len());
            for (a, b) in expected.entries.iter().zip(&decoded.entries) {
                let (KageEntry::Stroke(a), KageEntry::Stroke(b)) = (a, b) else {
                    panic!("decoder should emit direct strokes");
                };
                assert_eq!((a.kind, a.head, a.tail), (b.kind, b.head, b.tail));
                assert_eq!(a.points.len(), b.points.len());
                assert!(
                    a.points
                        .iter()
                        .zip(&b.points)
                        .all(|(p, q)| p.dist(*q) < 0.01)
                );
            }
        }
    }
}

use burn::prelude::*;
use moji_glyph_io::{
    GlyphFeatures, GlyphWikiDataset, extract_features_from_ink, is_non_empty_kage,
};
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph as rasterize_glyph};
use moji_kage_format::doc::{
    KageEntry, KageGlyph, KageStroke, Point, parse_kage_lossy, resolve_glyph,
};

use crate::index::classify_glyphwiki_name;
use crate::neural::batch_features_to_tensor;
use crate::neural::stroke_net::{
    HEAD_CLASSES, MAX_STROKE_STEPS, StrokeBatch, TAIL_CLASSES, head_to_idx, kind_to_idx,
    tail_to_idx,
};

#[derive(Debug, Clone)]
pub struct StrokeTrainingSample {
    pub name: String,
    pub features: GlyphFeatures,
    pub strokes: Vec<KageStroke>,
}

pub fn shuffle_deterministic<T>(items: &mut [T], seed: u64) {
    if items.len() <= 1 {
        return;
    }
    let mut x = seed ^ 0x9E37_79B9_7F4A_7C15;
    if x == 0 {
        x = 0x517c_c1b7_2722_0a95;
    }
    for i in (1..items.len()).rev() {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        let j = (x as usize) % (i + 1);
        items.swap(i, j);
    }
}

pub fn sample_strided<T>(items: Vec<T>, limit: usize) -> Vec<T> {
    if limit == 0 || items.is_empty() {
        return Vec::new();
    }
    if items.len() <= limit {
        return items;
    }
    let n = items.len();
    let mut picked = Vec::with_capacity(limit);
    let mut keep = vec![false; n];
    for k in 0..limit {
        let idx = (k * n) / limit;
        keep[idx] = true;
    }
    for (item, flag) in items.into_iter().zip(keep) {
        if flag {
            picked.push(item);
        }
    }
    picked
}

pub fn build_multi_script_samples(
    gw: &GlyphWikiDataset,
    max_samples: usize,
    include_kuzushiji_aug: bool,
) -> Vec<StrokeTrainingSample> {
    build_multi_script_samples_with_priority(gw, max_samples, include_kuzushiji_aug, &[])
}

pub fn build_multi_script_samples_with_priority(
    gw: &GlyphWikiDataset,
    max_samples: usize,
    include_kuzushiji_aug: bool,
    priority_names: &[String],
) -> Vec<StrokeTrainingSample> {
    let mut selected_names = Vec::new();
    let valid_priority: Vec<String> = priority_names
        .iter()
        .filter(|name| gw.lookup(name).is_some_and(is_non_empty_kage))
        .cloned()
        .collect();
    if !valid_priority.is_empty() && max_samples > 0 {
        let prio_cap = (max_samples / 4).max(1);
        'outer: for _round in 0..3 {
            for name in &valid_priority {
                if selected_names.len() >= prio_cap {
                    break 'outer;
                }
                selected_names.push(name.clone());
            }
        }
    }

    let mut kana_names = Vec::new();
    let mut kanji_names = Vec::new();

    for name in &gw.names {
        let Some(kage) = gw.lookup(name) else {
            continue;
        };
        if !is_non_empty_kage(kage) {
            continue;
        }
        if let Some((cat, prio)) = classify_glyphwiki_name(name) {
            match cat {
                moji_kage_ai_cat @ (crate::index::GlyphCategory::Kana
                | crate::index::GlyphCategory::Hentaigana) => {
                    let _ = moji_kage_ai_cat;
                    kana_names.push(name.clone());
                }
                _ if prio <= 2 => {
                    kanji_names.push(name.clone());
                }
                _ => {}
            }
        }
    }

    // Balance Kana/Hentaigana (~25% of remaining budget) and Kanji/Components via strided sampling
    let rem_budget = max_samples.saturating_sub(selected_names.len());
    let kana_cap = (rem_budget / 4).min(kana_names.len());
    selected_names.extend(sample_strided(kana_names, kana_cap));
    let rem = max_samples.saturating_sub(selected_names.len());
    selected_names.extend(sample_strided(kanji_names, rem));

    let mut samples = Vec::new();
    for (idx, name) in selected_names.into_iter().enumerate() {
        let Some(kage) = gw.lookup(&name) else {
            continue;
        };
        let (parsed, _) = parse_kage_lossy(kage);
        let expanded = resolve_glyph(&parsed, &gw.store, 12);
        if expanded.is_empty() || expanded.len() > MAX_STROKE_STEPS {
            continue;
        }
        let mut strokes: Vec<KageStroke> = expanded.into_iter().map(|e| e.stroke).collect();
        canonicalize_stroke_order(&mut strokes);

        // Alternate clean Mincho, Gothic, and optional Kuzushiji elastic warp
        let style = match idx % 3 {
            1 => StyleParams::gothic(),
            2 if include_kuzushiji_aug => {
                apply_elastic_kuzushiji_warp(&mut strokes, idx as u64);
                let mut p = StyleParams::mincho();
                p.mincho.horiz_half_w = 3.2;
                p.mincho.vert_half_w = 7.4;
                p
            }
            _ => StyleParams::mincho(),
        };

        let glyph = KageGlyph {
            entries: strokes.iter().cloned().map(KageEntry::Stroke).collect(),
        };
        let mask64 = rasterize_glyph(&glyph, &gw.store, style, 64);
        let features = extract_features_from_ink(&mask64, 64);
        if features.ink_ratio < 0.01 {
            continue;
        }
        samples.push(StrokeTrainingSample {
            name,
            features,
            strokes,
        });
    }
    samples
}

pub fn canonicalize_stroke_order(strokes: &mut [KageStroke]) {
    strokes.sort_by(|a, b| {
        let pa = a.points.first().copied().unwrap_or(Point::new(0.0, 0.0));
        let pb = b.points.first().copied().unwrap_or(Point::new(0.0, 0.0));
        let ya = (pa.y / 12.0).round() as i32;
        let yb = (pb.y / 12.0).round() as i64 as i32;
        ya.cmp(&yb)
            .then_with(|| pa.x.partial_cmp(&pb.x).unwrap_or(std::cmp::Ordering::Equal))
    });
}

pub fn apply_elastic_kuzushiji_warp(strokes: &mut [KageStroke], seed: u64) {
    let phase_x = (seed % 17) as f32 * 0.37;
    let phase_y = ((seed / 17) % 19) as f32 * 0.41;
    for s in strokes.iter_mut() {
        for p in &mut s.points {
            let dx = 5.5 * ((p.y / 42.0) + phase_x).sin();
            let dy = 4.5 * ((p.x / 46.0) + phase_y).cos();
            p.x = (p.x + dx).clamp(4.0, 196.0);
            p.y = (p.y + dy).clamp(4.0, 196.0);
        }
    }
}

pub fn make_contrastive_views(
    gw: &GlyphWikiDataset,
    names: &[String],
    device: &Device,
    seed: u64,
) -> (Tensor<4>, Tensor<4>) {
    let mut feats_a = Vec::with_capacity(names.len());
    let mut feats_b = Vec::with_capacity(names.len());
    for (i, name) in names.iter().enumerate() {
        let raw = gw.lookup(name).unwrap_or("1:0:0:20:100:180:100");
        let (parsed, _) = parse_kage_lossy(raw);
        let m_a = rasterize_glyph(
            &parsed,
            &gw.store,
            StyleParams::for_style(FontStyle::Mincho),
            64,
        );

        let expanded = resolve_glyph(&parsed, &gw.store, 12);
        let mut strokes: Vec<KageStroke> = expanded.into_iter().map(|e| e.stroke).collect();
        apply_elastic_kuzushiji_warp(&mut strokes, seed + i as u64);
        let warped = KageGlyph {
            entries: strokes.into_iter().map(KageEntry::Stroke).collect(),
        };
        let p_b = if i % 2 == 0 {
            StyleParams::for_style(FontStyle::Gothic)
        } else {
            let mut p = StyleParams::mincho();
            p.mincho.vert_half_w = 7.4;
            p
        };
        let m_b = rasterize_glyph(&warped, &gw.store, p_b, 64);
        feats_a.push(extract_features_from_ink(&m_a, 64));
        feats_b.push(extract_features_from_ink(&m_b, 64));
    }
    let refs_a: Vec<&GlyphFeatures> = feats_a.iter().collect();
    let refs_b: Vec<&GlyphFeatures> = feats_b.iter().collect();
    (
        batch_features_to_tensor(&refs_a, device),
        batch_features_to_tensor(&refs_b, device),
    )
}

pub fn collate_stroke_batch(samples: &[&StrokeTrainingSample], device: &Device) -> StrokeBatch {
    let b = samples.len();
    let max_n = samples
        .iter()
        .map(|s| s.strokes.len())
        .max()
        .unwrap_or(1)
        .min(MAX_STROKE_STEPS);
    let t = (max_n + 1).min(MAX_STROKE_STEPS);

    let feats: Vec<&GlyphFeatures> = samples.iter().map(|s| &s.features).collect();
    let images = batch_features_to_tensor(&feats, device);

    let mut prev_kind = vec![7i64; b * t];
    let mut prev_head = vec![HEAD_CLASSES as i64; b * t];
    let mut prev_tail = vec![TAIL_CLASSES as i64; b * t];
    let mut prev_coords = vec![0.0f32; b * t * 8];

    let mut tgt_stop = vec![1i64; b * t];
    let mut tgt_kind = vec![0i64; b * t];
    let mut tgt_head = vec![0i64; b * t];
    let mut tgt_tail = vec![0i64; b * t];
    let mut tgt_coords = vec![0.0f32; b * t * 8];

    let mut step_valid_mask = vec![0.0f32; b * t];
    let mut stroke_active_mask = vec![0.0f32; b * t];
    let mut coord_mask = vec![0.0f32; b * t * 8];

    for (bi, sample) in samples.iter().enumerate() {
        let n = sample.strokes.len().min(t - 1);
        // Step 0 starts with BOS
        prev_kind[bi * t] = 6;

        for si in 0..t {
            let flat_bt = bi * t + si;
            if si < n {
                let s = &sample.strokes[si];
                let k_idx = kind_to_idx(s.kind) as i64;
                let h_idx = head_to_idx(s.head) as i64;
                let t_idx = tail_to_idx(s.tail) as i64;

                tgt_stop[flat_bt] = 0;
                tgt_kind[flat_bt] = k_idx;
                tgt_head[flat_bt] = h_idx;
                tgt_tail[flat_bt] = t_idx;
                step_valid_mask[flat_bt] = 1.0;
                stroke_active_mask[flat_bt] = 1.0;

                for (pi, pt) in s.points.iter().enumerate().take(4) {
                    let c_base = flat_bt * 8 + pi * 2;
                    let nx = (pt.x / 200.0).clamp(0.0, 1.0);
                    let ny = (pt.y / 200.0).clamp(0.0, 1.0);
                    tgt_coords[c_base] = nx;
                    tgt_coords[c_base + 1] = ny;
                    coord_mask[c_base] = 1.0;
                    coord_mask[c_base + 1] = 1.0;
                }

                if si + 1 < t {
                    let next_bt = bi * t + si + 1;
                    prev_kind[next_bt] = k_idx;
                    prev_head[next_bt] = h_idx;
                    prev_tail[next_bt] = t_idx;
                    for (pi, pt) in s.points.iter().enumerate().take(4) {
                        let c_base = next_bt * 8 + pi * 2;
                        prev_coords[c_base] = (pt.x / 200.0).clamp(0.0, 1.0);
                        prev_coords[c_base + 1] = (pt.y / 200.0).clamp(0.0, 1.0);
                    }
                }
            } else if si == n {
                // EOS stop step
                tgt_stop[flat_bt] = 1;
                step_valid_mask[flat_bt] = 1.0;
            }
        }
    }

    StrokeBatch {
        images,
        prev_kind: Tensor::<1, Int>::from_ints(prev_kind.as_slice(), device).reshape([b, t]),
        prev_head: Tensor::<1, Int>::from_ints(prev_head.as_slice(), device).reshape([b, t]),
        prev_tail: Tensor::<1, Int>::from_ints(prev_tail.as_slice(), device).reshape([b, t]),
        prev_coords: Tensor::<1>::from_floats(prev_coords.as_slice(), device).reshape([b, t, 8]),
        tgt_stop: Tensor::<1, Int>::from_ints(tgt_stop.as_slice(), device).reshape([b, t]),
        tgt_kind: Tensor::<1, Int>::from_ints(tgt_kind.as_slice(), device).reshape([b, t]),
        tgt_head: Tensor::<1, Int>::from_ints(tgt_head.as_slice(), device).reshape([b, t]),
        tgt_tail: Tensor::<1, Int>::from_ints(tgt_tail.as_slice(), device).reshape([b, t]),
        tgt_coords: Tensor::<1>::from_floats(tgt_coords.as_slice(), device).reshape([b, t, 8]),
        step_valid_mask: Tensor::<1>::from_floats(step_valid_mask.as_slice(), device)
            .reshape([b, t]),
        stroke_active_mask: Tensor::<1>::from_floats(stroke_active_mask.as_slice(), device)
            .reshape([b, t]),
        coord_mask: Tensor::<1>::from_floats(coord_mask.as_slice(), device).reshape([b, t, 8]),
    }
}

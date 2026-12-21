use crate::{
    QualityReport, TriageStatus, evaluate_kage, optimizer::principal_axis, topology::differences,
};
use moji_glyph_io::{TargetGlyph, connected_components, downsample_ink_half};
use moji_kage_engine::{FontStyle, StyleParams, rasterize_doc_glyph};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{
    ComponentRef, KageEntry, KageGlyph, KageStroke, Point, StrokeKind, parse_kage_doc,
    resolve_glyph,
};
use std::collections::VecDeque;

/// Try one edit at a time. Score the serialized glyph, including density changes
/// in neighbouring strokes. Never edit a shared GlyphWiki definition in place.
pub(crate) fn repair_topology(
    target: &TargetGlyph,
    mut glyph: KageGlyph,
    mut quality: QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let params = StyleParams::for_style(style);
    let reference = &target.features_128.ink;
    for _ in 0..5 {
        if quality.topology.errors() == 0 {
            break;
        }
        let rendered = rasterize_doc_glyph(&glyph, store, params, 128);
        let diff = differences(reference, &rendered);
        let mut best: Option<(KageGlyph, QualityReport)> = None;
        let mut consider = |trial: KageGlyph| {
            let Ok(candidate) = parse_kage_doc(&trial.to_kage_string()) else {
                return;
            };
            let q = evaluate_kage(target, &candidate, store, style);
            let old = quality.topology;
            let new = q.topology;
            let iou_ok = (q.iou >= quality.iou && q.composite_score > quality.composite_score)
                || (q.iou + 0.008 >= quality.iou && q.iou >= 0.78);
            let blob_ok = q.status == TriageStatus::HighConfidence
                || (q.max_extra_blob <= quality.max_extra_blob.max(22)
                    && q.max_missing_blob <= quality.max_missing_blob.max(18));
            if new.errors() < old.errors()
                && new.missing_marks <= old.missing_marks
                && new.opened_counters <= old.opened_counters
                && new.new_counters <= old.new_counters
                && q.naturalness.p0_count <= quality.naturalness.p0_count
                && iou_ok
                && (q.iou >= quality.iou || blob_ok)
                && best.as_ref().is_none_or(|(_, prev)| {
                    new.errors() < prev.topology.errors()
                        || (new.errors() == prev.topology.errors()
                            && q.composite_score > prev.composite_score)
                })
            {
                best = Some((candidate, q));
            }
        };
        for mark in diff.marks.iter().take(4) {
            let pts: Vec<_> = mark
                .iter()
                .map(|&i| {
                    (
                        ((i % 128) as f32 + 0.5) * 200.0 / 128.0,
                        ((i / 128) as f32 + 0.5) * 200.0 / 128.0,
                    )
                })
                .collect();
            let (mut a, mut b) = principal_axis(&pts);
            let dx = b.x - a.x;
            let dy = b.y - a.y;
            if (dx < -8.0 && dy.abs() < dx.abs() * 0.7) || (dx.abs() <= 6.0 && dy < -8.0) {
                std::mem::swap(&mut a, &mut b);
            }
            for (start, end) in [(a, b), (b, a)] {
                let mid = start.lerp(end, 0.5);
                for (head, tail) in [(7, 8), (7, 0), (0, 7)] {
                    let mut trial = glyph.clone();
                    trial.entries.push(KageEntry::Stroke(KageStroke::new(
                        StrokeKind::Curve,
                        head,
                        tail,
                        vec![start, mid, end],
                    )));
                    consider(trial);
                }
            }
            let mut trial = glyph.clone();
            trial.entries.push(KageEntry::Stroke(KageStroke::new(
                StrokeKind::Straight,
                0,
                0,
                vec![a, b],
            )));
            consider(trial);
        }
        if !diff.opened.is_empty() || !diff.closed.is_empty() {
            let mut edits = Vec::new();
            for (regions, extend) in [(&diff.opened, true), (&diff.closed, false)] {
                if regions.is_empty() {
                    continue;
                }
                let residual = counter_residual(regions, reference, &rendered, extend);
                if !residual.is_empty() {
                    edits.extend(counter_edits(&glyph, store, params, &residual, extend));
                    edits.extend(blob_targeted_edits(
                        &glyph,
                        &regions[..regions.len().min(2)],
                        &residual,
                        store,
                        params,
                        extend,
                    ));
                }
            }
            edits.sort_by_key(|(gain, _)| std::cmp::Reverse(*gain));
            let mut seen = std::collections::HashSet::new();
            let mut evaluated = 0usize;
            for (_, trial) in edits {
                let serialized = trial.to_kage_string();
                if seen.insert(serialized) {
                    consider(trial);
                    evaluated += 1;
                    if evaluated >= 32 {
                        break;
                    }
                }
            }
        }
        let Some((next, q)) = best else { break };
        glyph = next;
        quality = q;
    }
    (glyph, quality)
}

/// Eliminate isolated extra-ink and missing-ink 128px blobs after topology is clean.
pub(crate) fn repair_blobs_128(
    target: &TargetGlyph,
    glyph: KageGlyph,
    quality: QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    repair_blobs_128_inner(target, glyph, quality, store, style, 8, true)
}

fn repair_blobs_128_inner(
    target: &TargetGlyph,
    mut glyph: KageGlyph,
    mut quality: QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
    max_iters: usize,
    allow_unwrap: bool,
) -> (KageGlyph, QualityReport) {
    let params = StyleParams::for_style(style);
    let reference = &target.features_128.ink;
    let excess = |r: &QualityReport| {
        r.max_extra_blob.saturating_sub(22) + r.max_missing_blob.saturating_sub(18)
    };
    for iter in 0..max_iters {
        if quality.topology.errors() > 0 || quality.status == TriageStatus::HighConfidence {
            break;
        }
        let rendered = rasterize_doc_glyph(&glyph, store, params, 128);
        let mut best: Option<(KageGlyph, QualityReport)> = None;
        let mut consider = |trial: KageGlyph| {
            let Ok(candidate) = parse_kage_doc(&trial.to_kage_string()) else {
                return;
            };
            let q = evaluate_kage(target, &candidate, store, style);
            if q.topology.errors() > quality.topology.errors()
                || q.topology.missing_marks > quality.topology.missing_marks
                || q.topology.opened_counters > quality.topology.opened_counters
                || q.topology.new_counters > quality.topology.new_counters
                || q.naturalness.p0_count > quality.naturalness.p0_count
            {
                return;
            }
            let promoted = q.status == TriageStatus::HighConfidence
                && quality.status != TriageStatus::HighConfidence
                && (q.iou + 0.015 >= quality.iou
                    || (q.iou >= 0.82 && q.iou + 0.032 >= quality.iou));
            let blob_sum_new = q.max_extra_blob + q.max_missing_blob;
            let blob_sum_old = quality.max_extra_blob + quality.max_missing_blob;
            let excess_new = excess(&q);
            let excess_old = excess(&quality);
            let blob_improved = excess_new < excess_old
                || (excess_new == excess_old && blob_sum_new < blob_sum_old);
            let tile_improved = quality.local_worst_tile_err > 0.42
                && q.local_worst_tile_err + 0.02 < quality.local_worst_tile_err
                && excess_new <= excess_old
                && q.iou + 0.008 >= quality.iou;
            let low_iou_improved = quality.iou < 0.78
                && q.iou > quality.iou + 0.002
                && excess_new <= excess_old;
            let iou_ok = (q.iou + 0.006 >= quality.iou
                && (q.iou >= 0.78 || q.iou >= quality.iou - 0.002))
                || (excess_new + 2 <= excess_old
                    && q.iou >= 0.82
                    && q.iou + 0.011 >= quality.iou)
                || (q.iou >= quality.iou && q.composite_score >= quality.composite_score);
            if !(promoted || tile_improved || low_iou_improved || (blob_improved && iou_ok)) {
                return;
            }
            let better_than_prev = best.as_ref().is_none_or(|(prev_g, prev)| {
                let cand_hc = q.status == TriageStatus::HighConfidence;
                let prev_hc = prev.status == TriageStatus::HighConfidence;
                if cand_hc != prev_hc {
                    return cand_hc;
                }
                let excess_cand = excess(&q);
                let excess_prev = excess(prev);
                if excess_cand != excess_prev {
                    return excess_cand < excess_prev;
                }
                if quality.local_worst_tile_err > 0.42 {
                    let cand_tile_ok = q.local_worst_tile_err <= 0.42;
                    let prev_tile_ok = prev.local_worst_tile_err <= 0.42;
                    if cand_tile_ok != prev_tile_ok {
                        return cand_tile_ok;
                    }
                    if (q.local_worst_tile_err - prev.local_worst_tile_err).abs() > 0.005 {
                        return q.local_worst_tile_err < prev.local_worst_tile_err;
                    }
                }
                if quality.iou < 0.78 && (q.iou - prev.iou).abs() > 0.002 {
                    return q.iou > prev.iou;
                }
                let max_cand = q.max_extra_blob.max(q.max_missing_blob);
                let max_prev = prev.max_extra_blob.max(prev.max_missing_blob);
                let sum_cand = q.max_extra_blob + q.max_missing_blob;
                let sum_prev = prev.max_extra_blob + prev.max_missing_blob;
                max_cand < max_prev
                    || (max_cand == max_prev && sum_cand < sum_prev)
                    || (max_cand == max_prev
                        && sum_cand == sum_prev
                        && (q.composite_score > prev.composite_score + 1e-5
                            || ((q.composite_score - prev.composite_score).abs() <= 1e-5
                                && candidate.component_count() > prev_g.component_count())))
            });
            if better_than_prev {
                best = Some((candidate, q));
            }
        };

        let mut edits = Vec::new();
        let target64 = &target.features_64.ink;
        let mut extra_gate_px: Option<Vec<usize>> = None;
        let mut miss_gate_px: Option<Vec<usize>> = None;

        if quality.max_extra_blob > 22 {
            let mut extra_blobs = large_diff_blobs(reference, &rendered, true, 18);
            if let Some(gate_px) = gate_blob_pixels_128(reference, &rendered, target64, true) {
                extra_gate_px = Some(gate_px.clone());
                extra_blobs.insert(0, gate_px);
            }
            if !extra_blobs.is_empty() {
                let top_len = extra_blobs.len().min(3);
                let residual =
                    counter_residual(&extra_blobs[..top_len], reference, &rendered, false);
                if !residual.is_empty() {
                    edits.extend(counter_edits(&glyph, store, params, &residual, false));
                }
                let targeted_count = extra_blobs.len().min(2);
                let mut blob_pixels: Vec<usize> = extra_blobs[..targeted_count]
                    .iter()
                    .flat_map(|b| b.iter().copied())
                    .collect();
                blob_pixels.sort_unstable();
                blob_pixels.dedup();
                if !blob_pixels.is_empty() {
                    edits.extend(blob_targeted_edits(
                        &glyph,
                        &extra_blobs[..targeted_count],
                        &blob_pixels,
                        store,
                        params,
                        false,
                    ));
                }
            }
            // Single/pairwise/triple narrow=true, spurious delete, pairwise ornament slim, cluster shift,
            // and independent endpoint X/Y nudges on raw strokes overlapping gate_px (ranked by real 128px overlap).
            if let Some(ref gpx) = extra_gate_px {
                let (bx0, by0, bx1, by1, _, _) = blob_bbox_and_centroid(gpx);
                let gpx_set: std::collections::HashSet<usize> = gpx.iter().copied().collect();
                let mut scored_raw: Vec<(usize, usize, usize, usize, bool)> = Vec::new();
                for (idx, e) in glyph.entries.iter().enumerate() {
                    let KageEntry::Stroke(s) = e else {
                        continue;
                    };
                    if s.points.is_empty() {
                        continue;
                    }
                    let mut sx0 = f32::INFINITY;
                    let mut sy0 = f32::INFINITY;
                    let mut sx1 = f32::NEG_INFINITY;
                    let mut sy1 = f32::NEG_INFINITY;
                    for p in &s.points {
                        sx0 = sx0.min(p.x);
                        sy0 = sy0.min(p.y);
                        sx1 = sx1.max(p.x);
                        sy1 = sy1.max(p.y);
                    }
                    if !boxes_within_margin([sx0, sy0, sx1, sy1], [bx0, by0, bx1, by1], 10.0) {
                        continue;
                    }
                    let mask = rasterize_doc_glyph(
                        &KageGlyph {
                            entries: vec![e.clone()],
                        },
                        store,
                        params,
                        128,
                    );
                    let mut total_px = 0usize;
                    let mut out_px = 0usize;
                    let mut ov_px = 0usize;
                    for (i, &v) in mask.iter().enumerate() {
                        if v >= 0.4 {
                            total_px += 1;
                            if reference[i] < 0.4 {
                                out_px += 1;
                            }
                            if gpx_set.contains(&i) {
                                ov_px += 1;
                            }
                        }
                    }
                    if ov_px > 0 {
                        scored_raw.push((ov_px, out_px, total_px, idx, s.narrow));
                    }
                }
                scored_raw.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| b.1.cmp(&a.1)));
                let overlap_raw: Vec<usize> = scored_raw.iter().map(|x| x.3).collect();
                let cands: Vec<usize> = scored_raw
                    .iter()
                    .filter(|x| !x.4)
                    .take(6)
                    .map(|x| x.3)
                    .collect();

                // 1. Spurious raw-stroke deletion (>= 35% outside target, overlapping extra blob)
                if glyph.entries.len() > 1 {
                    for &(ov_px, out_px, total_px, idx, _) in scored_raw.iter().take(6) {
                        if ov_px >= 4 && total_px > 0 && out_px * 100 >= total_px * 35 {
                            let mut trial = glyph.clone();
                            trial.entries.remove(idx);
                            consider(trial);
                        }
                    }
                }
                // 2. Single / pairwise / triple / all-culprit narrow=true
                for &ci in &cands {
                    let mut trial = glyph.clone();
                    if let KageEntry::Stroke(s) = &mut trial.entries[ci] {
                        s.narrow = true;
                    }
                    consider(trial);
                }
                for a in 0..cands.len().min(5) {
                    for b in (a + 1)..cands.len().min(5) {
                        let mut trial = glyph.clone();
                        if let KageEntry::Stroke(sa) = &mut trial.entries[cands[a]] {
                            sa.narrow = true;
                        }
                        if let KageEntry::Stroke(sb) = &mut trial.entries[cands[b]] {
                            sb.narrow = true;
                        }
                        consider(trial);
                    }
                }
                if cands.len() >= 3 {
                    let mut all_t = glyph.clone();
                    for &ci in &cands {
                        if let KageEntry::Stroke(s) = &mut all_t.entries[ci] {
                            s.narrow = true;
                        }
                    }
                    consider(all_t);
                    for a in 0..cands.len().min(4) {
                        for b in (a + 1)..cands.len().min(4) {
                            for c in (b + 1)..cands.len().min(4) {
                                let mut trial = glyph.clone();
                                for &ci in &[cands[a], cands[b], cands[c]] {
                                    if let KageEntry::Stroke(s) = &mut trial.entries[ci] {
                                        s.narrow = true;
                                    }
                                }
                                consider(trial);
                            }
                        }
                    }
                }
                // 3. Pairwise ornament slimming on top 4 raw strokes overlapping gate_px
                let pair_orn = overlap_raw.iter().copied().take(4).collect::<Vec<_>>();
                for &(h, t) in &[(2u32, 2u32), (7, 7), (7, 8), (0, 2)] {
                    for a in 0..pair_orn.len() {
                        for b in (a + 1)..pair_orn.len() {
                            let mut trial = glyph.clone();
                            for &ci in &[pair_orn[a], pair_orn[b]] {
                                if let KageEntry::Stroke(s) = &mut trial.entries[ci] {
                                    s.head = h;
                                    s.tail = t;
                                }
                            }
                            consider(trial);
                        }
                    }
                }
                // 4. Local multi-stroke cluster shift (when 2..=12 raw strokes touch extra_gate_px)
                let cluster: Vec<usize> = glyph
                    .entries
                    .iter()
                    .enumerate()
                    .filter_map(|(idx, e)| {
                        let KageEntry::Stroke(s) = e else {
                            return None;
                        };
                        if s.points.is_empty() {
                            return None;
                        }
                        let (mut sx0, mut sy0, mut sx1, mut sy1) =
                            (f32::INFINITY, f32::INFINITY, f32::NEG_INFINITY, f32::NEG_INFINITY);
                        for p in &s.points {
                            sx0 = sx0.min(p.x);
                            sy0 = sy0.min(p.y);
                            sx1 = sx1.max(p.x);
                            sy1 = sy1.max(p.y);
                        }
                        boxes_within_margin([sx0, sy0, sx1, sy1], [bx0, by0, bx1, by1], 8.0)
                            .then_some(idx)
                    })
                    .collect();
                if (2..=12).contains(&cluster.len()) {
                    for &(dx, dy) in &[
                        (-1.5f32, 0.0f32),
                        (1.5, 0.0),
                        (0.0, -1.5),
                        (0.0, 1.5),
                        (-3.0, 0.0),
                        (3.0, 0.0),
                        (0.0, -3.0),
                        (0.0, 3.0),
                        (-4.5, 0.0),
                        (4.5, 0.0),
                        (0.0, -4.5),
                        (0.0, 4.5),
                    ] {
                        let mut trial = glyph.clone();
                        for &ci in &cluster {
                            if let KageEntry::Stroke(s) = &mut trial.entries[ci] {
                                for p in &mut s.points {
                                    p.x = (p.x + dx).clamp(2.0, 198.0);
                                    p.y = (p.y + dy).clamp(2.0, 198.0);
                                }
                            }
                        }
                        consider(trial);
                    }
                }
                // 5. Independent endpoint X/Y nudges on raw strokes near gate_px
                for &idx in overlap_raw.iter().take(5) {
                    let n_pts = match &glyph.entries[idx] {
                        KageEntry::Stroke(s) => s.points.len(),
                        _ => continue,
                    };
                    if n_pts < 2 {
                        continue;
                    }
                    for p_idx in [0usize, n_pts - 1] {
                        let ep = match &glyph.entries[idx] {
                            KageEntry::Stroke(s) => s.points[p_idx],
                            _ => continue,
                        };
                        if !boxes_within_margin(
                            [ep.x, ep.y, ep.x, ep.y],
                            [bx0, by0, bx1, by1],
                            10.0,
                        ) {
                            continue;
                        }
                        for &d in &[-6.0f32, -4.0, -2.0, 2.0, 4.0, 6.0] {
                            let mut tx = glyph.clone();
                            if let KageEntry::Stroke(s) = &mut tx.entries[idx] {
                                s.points[p_idx].x = (ep.x + d).clamp(2.0, 198.0);
                            }
                            consider(tx);
                            let mut ty = glyph.clone();
                            if let KageEntry::Stroke(s) = &mut ty.entries[idx] {
                                s.points[p_idx].y = (ep.y + d).clamp(2.0, 198.0);
                            }
                            consider(ty);
                        }
                    }
                }
            }
        }
        if quality.max_missing_blob > 18 {
            let mut missing_blobs = large_diff_blobs(reference, &rendered, false, 14);
            if let Some(gate_px) = gate_blob_pixels_128(reference, &rendered, target64, false) {
                miss_gate_px = Some(gate_px.clone());
                missing_blobs.insert(0, gate_px);
            }
            if !missing_blobs.is_empty() {
                let top_len = missing_blobs.len().min(3);
                let residual =
                    counter_residual(&missing_blobs[..top_len], reference, &rendered, true);
                if !residual.is_empty() {
                    edits.extend(counter_edits(&glyph, store, params, &residual, true));
                }
                let targeted_count = missing_blobs.len().min(2);
                let mut blob_pixels: Vec<usize> = missing_blobs[..targeted_count]
                    .iter()
                    .flat_map(|b| b.iter().copied())
                    .collect();
                blob_pixels.sort_unstable();
                blob_pixels.dedup();
                if !blob_pixels.is_empty() {
                    edits.extend(blob_targeted_edits(
                        &glyph,
                        &missing_blobs[..targeted_count],
                        &blob_pixels,
                        store,
                        params,
                        true,
                    ));
                }
                for blob in missing_blobs.iter().take(2) {
                    let pts: Vec<_> = blob
                        .iter()
                        .map(|&i| {
                            (
                                ((i % 128) as f32 + 0.5) * 200.0 / 128.0,
                                ((i / 128) as f32 + 0.5) * 200.0 / 128.0,
                            )
                        })
                        .collect();
                    let (a, b) = principal_axis(&pts);
                    if a.dist(b) >= 4.0 {
                        for (start, end) in [(a, b), (b, a)] {
                            let mid = start.lerp(end, 0.5);
                            for (head, tail) in [(7, 8), (7, 0), (0, 2)] {
                                let mut trial = glyph.clone();
                                trial.entries.push(KageEntry::Stroke(KageStroke::new(
                                    StrokeKind::Curve,
                                    head,
                                    tail,
                                    vec![start, mid, end],
                                )));
                                consider(trial);
                            }
                        }
                        let mut trial = glyph.clone();
                        trial.entries.push(KageEntry::Stroke(KageStroke::new(
                            StrokeKind::Straight,
                            0,
                            0,
                            vec![a, b],
                        )));
                        consider(trial);
                    }
                }
                if let Some(ref gpx) = miss_gate_px {
                    let (bx0, by0, bx1, by1, cx, cy) = blob_bbox_and_centroid(gpx);
                    let cluster: Vec<usize> = glyph
                        .entries
                        .iter()
                        .enumerate()
                        .filter_map(|(idx, e)| {
                            let KageEntry::Stroke(s) = e else {
                                return None;
                            };
                            if s.points.is_empty() {
                                return None;
                            }
                            let (mut sx0, mut sy0, mut sx1, mut sy1) = (
                                f32::INFINITY,
                                f32::INFINITY,
                                f32::NEG_INFINITY,
                                f32::NEG_INFINITY,
                            );
                            for p in &s.points {
                                sx0 = sx0.min(p.x);
                                sy0 = sy0.min(p.y);
                                sx1 = sx1.max(p.x);
                                sy1 = sy1.max(p.y);
                            }
                            boxes_within_margin([sx0, sy0, sx1, sy1], [bx0, by0, bx1, by1], 10.0)
                                .then_some(idx)
                        })
                        .collect();
                    if (2..=12).contains(&cluster.len()) {
                        for &(dx, dy) in &[
                            (-2.0f32, 0.0f32),
                            (2.0, 0.0),
                            (0.0, -2.0),
                            (0.0, 2.0),
                            (-4.0, 0.0),
                            (4.0, 0.0),
                            (0.0, -4.0),
                            (0.0, 4.0),
                        ] {
                            let mut trial = glyph.clone();
                            for &ci in &cluster {
                                if let KageEntry::Stroke(s) = &mut trial.entries[ci] {
                                    for p in &mut s.points {
                                        p.x = (p.x + dx).clamp(2.0, 198.0);
                                        p.y = (p.y + dy).clamp(2.0, 198.0);
                                    }
                                }
                            }
                            consider(trial);
                        }
                    }
                    for &idx in cluster.iter().take(6) {
                        let n_pts = match &glyph.entries[idx] {
                            KageEntry::Stroke(s) => s.points.len(),
                            _ => continue,
                        };
                        if n_pts < 2 {
                            continue;
                        }
                        for p_idx in [0usize, n_pts - 1] {
                            let ep = match &glyph.entries[idx] {
                                KageEntry::Stroke(s) => s.points[p_idx],
                                _ => continue,
                            };
                            let dcx = cx - ep.x;
                            let dcy = cy - ep.y;
                            let dist = dcx.hypot(dcy);
                            if (1.0..=30.0).contains(&dist) {
                                let (ux, uy) = (dcx / dist, dcy / dist);
                                for &ext in &[3.0f32, 6.0, 10.0] {
                                    let step = ext.min(dist);
                                    let mut trial = glyph.clone();
                                    if let KageEntry::Stroke(s) = &mut trial.entries[idx] {
                                        s.points[p_idx].x = (ep.x + ux * step).clamp(2.0, 198.0);
                                        s.points[p_idx].y = (ep.y + uy * step).clamp(2.0, 198.0);
                                    }
                                    consider(trial);
                                }
                            }
                        }
                    }
                }
            }
        }
        if quality.local_worst_tile_err > 0.42 || quality.iou < 0.78 {
            let (tile_extra, tile_miss) = worst_tile_diff_pixels_128(reference, &rendered);
            if !tile_extra.is_empty() {
                let blobs = [tile_extra.clone()];
                edits.extend(blob_targeted_edits(
                    &glyph,
                    &blobs,
                    &tile_extra,
                    store,
                    params,
                    false,
                ));
            }
            if !tile_miss.is_empty() {
                let blobs = [tile_miss.clone()];
                edits.extend(blob_targeted_edits(
                    &glyph,
                    &blobs,
                    &tile_miss,
                    store,
                    params,
                    true,
                ));
            }
            // Full-glyph component box alignment when IoU < 0.78.
            if quality.iou < 0.78 {
                for (idx, entry) in glyph.entries.iter().enumerate() {
                    let KageEntry::Component(comp) = entry else {
                        continue;
                    };
                    for &delta in &[-10.0f32, -8.0, -5.0, -3.0, -1.5, 1.5, 3.0, 5.0, 8.0, 10.0] {
                        let mut sx = comp.clone();
                        sx.x1 = (sx.x1 + delta).clamp(-15.0, 215.0);
                        sx.x2 = (sx.x2 + delta).clamp(-15.0, 215.0);
                        if sx.x2 > sx.x1 + 8.0 {
                            let mut t = glyph.clone();
                            t.entries[idx] = KageEntry::Component(sx);
                            consider(t);
                        }
                        let mut sy = comp.clone();
                        sy.y1 = (sy.y1 + delta).clamp(-15.0, 215.0);
                        sy.y2 = (sy.y2 + delta).clamp(-15.0, 215.0);
                        if sy.y2 > sy.y1 + 8.0 {
                            let mut t = glyph.clone();
                            t.entries[idx] = KageEntry::Component(sy);
                            consider(t);
                        }
                        for edge in 0..4 {
                            let mut ce = comp.clone();
                            match edge {
                                0 => ce.x1 = (ce.x1 + delta).clamp(-15.0, ce.x2 - 8.1),
                                1 => ce.y1 = (ce.y1 + delta).clamp(-15.0, ce.y2 - 8.1),
                                2 => ce.x2 = (ce.x2 + delta).clamp(ce.x1 + 8.1, 215.0),
                                _ => ce.y2 = (ce.y2 + delta).clamp(ce.y1 + 8.1, 215.0),
                            }
                            if ce.x2 > ce.x1 + 8.0 && ce.y2 > ce.y1 + 8.0 {
                                let mut t = glyph.clone();
                                t.entries[idx] = KageEntry::Component(ce);
                                consider(t);
                            }
                        }
                    }
                }
            }
            // Targeted worst-tile stroke prune & PCA add when tile error > 0.42.
            if quality.local_worst_tile_err > 0.42 {
                if tile_extra.len() >= 12 && glyph.entries.len() > 1 {
                    let tile_extra_set: std::collections::HashSet<usize> =
                        tile_extra.iter().copied().collect();
                    for (idx, entry) in glyph.entries.iter().enumerate() {
                        if !matches!(entry, KageEntry::Stroke(_)) {
                            continue;
                        }
                        let mask = rasterize_doc_glyph(
                            &KageGlyph {
                                entries: vec![entry.clone()],
                            },
                            store,
                            params,
                            128,
                        );
                        let mut total_px = 0usize;
                        let mut out_px = 0usize;
                        let mut tile_ov = 0usize;
                        for (i, &v) in mask.iter().enumerate() {
                            if v >= 0.4 {
                                total_px += 1;
                                if reference[i] < 0.4 {
                                    out_px += 1;
                                }
                                if tile_extra_set.contains(&i) {
                                    tile_ov += 1;
                                }
                            }
                        }
                        if tile_ov >= 4 && total_px > 0 && out_px * 100 >= total_px * 45 {
                            let mut trial = glyph.clone();
                            trial.entries.remove(idx);
                            consider(trial);
                        }
                    }
                }
                if tile_miss.len() >= 12 && glyph.entries.len() < 43 {
                    let pts: Vec<_> = tile_miss
                        .iter()
                        .map(|&i| {
                            (
                                ((i % 128) as f32 + 0.5) * 200.0 / 128.0,
                                ((i / 128) as f32 + 0.5) * 200.0 / 128.0,
                            )
                        })
                        .collect();
                    let (a, b) = principal_axis(&pts);
                    if a.dist(b) >= 4.0 {
                        let mut ts = glyph.clone();
                        ts.entries.push(KageEntry::Stroke(KageStroke::new(
                            StrokeKind::Straight,
                            0,
                            0,
                            vec![a, b],
                        )));
                        consider(ts);
                        for (start, end) in [(a, b), (b, a)] {
                            let mid = start.lerp(end, 0.5);
                            for (head, tail) in [(7, 8), (0, 2)] {
                                let mut tc = glyph.clone();
                                tc.entries.push(KageEntry::Stroke(KageStroke::new(
                                    StrokeKind::Curve,
                                    head,
                                    tail,
                                    vec![start, mid, end],
                                )));
                                consider(tc);
                            }
                        }
                    }
                }
            }
        }

        edits.sort_by_key(|(gain, _)| std::cmp::Reverse(*gain));
        let mut seen = std::collections::HashSet::new();
        let mut evaluated = 0usize;
        for (_, trial) in edits {
            let serialized = trial.to_kage_string();
            if seen.insert(serialized) {
                consider(trial);
                evaluated += 1;
                if evaluated >= 64 {
                    break;
                }
            }
        }

        // Outer-frame scaling & fine global affine alignment on iter 0 or when blob edits stall.
        let mut extra_global_trials = Vec::new();
        if quality.max_missing_blob > 18 || quality.max_extra_blob > 22 || quality.iou < 0.78 {
            for gpx in [&miss_gate_px, &extra_gate_px].into_iter().flatten() {
                for &s in &[1.012f32, 1.022, 1.032, 0.988, 0.978] {
                    if let Some(trial) = scale_outer_frame_trial(&glyph, gpx, s) {
                        extra_global_trials.push(trial);
                    }
                }
            }
            extra_global_trials.extend(global_fine_affine_trials(&glyph));
        }
        if quality.iou < 0.78 {
            for (idx, e) in glyph.entries.iter().enumerate() {
                if let KageEntry::Stroke(s) = e {
                    let mut trial = glyph.clone();
                    if let KageEntry::Stroke(ts) = &mut trial.entries[idx] {
                        ts.narrow = !s.narrow;
                    }
                    consider(trial);
                }
            }
        }
        if iter == 0 {
            for trial in extra_global_trials.drain(..) {
                consider(trial);
            }
        }
        drop(consider);
        if best.is_none() && !extra_global_trials.is_empty() {
            for trial in extra_global_trials {
                let Ok(candidate) = parse_kage_doc(&trial.to_kage_string()) else {
                    continue;
                };
                let q = evaluate_kage(target, &candidate, store, style);
                if q.topology.errors() > quality.topology.errors()
                    || q.topology.missing_marks > quality.topology.missing_marks
                    || q.topology.opened_counters > quality.topology.opened_counters
                    || q.topology.new_counters > quality.topology.new_counters
                    || q.naturalness.p0_count > quality.naturalness.p0_count
                {
                    continue;
                }
                let promoted = q.status == TriageStatus::HighConfidence
                    && quality.status != TriageStatus::HighConfidence
                    && q.iou + 0.015 >= quality.iou;
                let excess_new = excess(&q);
                let excess_old = excess(&quality);
                let blob_improved = excess_new < excess_old
                    || (excess_new == excess_old
                        && q.max_extra_blob + q.max_missing_blob
                            < quality.max_extra_blob + quality.max_missing_blob);
                let iou_ok = (q.iou + 0.006 >= quality.iou
                    && (q.iou >= 0.78 || q.iou >= quality.iou - 0.002))
                    || (q.iou >= quality.iou && q.composite_score >= quality.composite_score);
                if !(promoted || (blob_improved && iou_ok)) {
                    continue;
                }
                let better = best.as_ref().is_none_or(|(_, prev)| {
                    (q.status == TriageStatus::HighConfidence
                        && prev.status != TriageStatus::HighConfidence)
                        || ((q.status == TriageStatus::HighConfidence)
                            == (prev.status == TriageStatus::HighConfidence)
                            && (excess_new < excess(prev)
                                || (excess_new == excess(prev)
                                    && q.composite_score > prev.composite_score + 1e-5)))
                });
                if better {
                    best = Some((candidate, q));
                }
            }
        }

        // Selective single-99: unwrap fallback when stuck on a component-bearing NeedsReview glyph.
        if best.is_none()
            && allow_unwrap
            && quality.status != TriageStatus::HighConfidence
            && glyph.component_count() > 0
        {
            let active_px: Vec<usize> = if let Some(ref gpx) = extra_gate_px {
                gpx.clone()
            } else if let Some(ref gpx) = miss_gate_px {
                gpx.clone()
            } else {
                let (te, tm) = worst_tile_diff_pixels_128(reference, &rendered);
                te.into_iter().chain(tm).collect()
            };
            if !active_px.is_empty() {
                let (bx0, by0, bx1, by1, _, _) = blob_bbox_and_centroid(&active_px);
                for (idx, entry) in glyph.entries.iter().enumerate() {
                    let KageEntry::Component(comp) = entry else {
                        continue;
                    };
                    if !boxes_within_margin(
                        [comp.x1, comp.y1, comp.x2, comp.y2],
                        [bx0, by0, bx1, by1],
                        12.0,
                    ) {
                        continue;
                    }
                    let single = KageGlyph {
                        entries: vec![entry.clone()],
                    };
                    let expanded = moji_kage_format::doc::expand_doc_glyph(&single, store, 12);
                    if expanded.truncated_depth
                        || !expanded.missing_refs.is_empty()
                        || expanded.strokes.is_empty()
                        || expanded.strokes.len() > 20
                        || glyph.entries.len() - 1 + expanded.strokes.len() > 80
                    {
                        continue;
                    }
                    let mut unwrapped = glyph.clone();
                    unwrapped.entries.splice(
                        idx..=idx,
                        expanded
                            .strokes
                            .iter()
                            .map(|s| KageEntry::Stroke(KageStroke::from_expanded_stroke(s))),
                    );
                    let Ok(uw_parsed) = parse_kage_doc(&unwrapped.to_kage_string()) else {
                        break;
                    };
                    let uw_q = evaluate_kage(target, &uw_parsed, store, style);
                    let (cand_g, cand_q) =
                        repair_blobs_128_inner(target, uw_parsed, uw_q, store, style, 4, false);
                    let major_gain = cand_q.status == TriageStatus::HighConfidence
                        || excess(&cand_q) + 10 <= excess(&quality)
                        || (quality.iou < 0.78 && cand_q.iou >= 0.78)
                        || (quality.local_worst_tile_err > 0.42
                            && cand_q.local_worst_tile_err <= 0.42);
                    if major_gain
                        && cand_q.topology.errors() <= quality.topology.errors()
                        && cand_q.naturalness.p0_count <= quality.naturalness.p0_count
                        && cand_q.iou + 0.010 >= quality.iou
                    {
                        return (cand_g, cand_q);
                    }
                    break;
                }
            }
        }

        let Some((next, q)) = best else { break };
        glyph = next;
        quality = q;
    }
    (glyph, quality)
}

fn scale_outer_frame_trial(glyph: &KageGlyph, blob_px: &[usize], scale: f32) -> Option<KageGlyph> {
    if blob_px.is_empty() {
        return None;
    }
    let (bx0, by0, bx1, by1, _, _) = blob_bbox_and_centroid(blob_px);
    let mut outer_indices: Vec<usize> = Vec::new();
    for (idx, entry) in glyph.entries.iter().enumerate() {
        let KageEntry::Stroke(s) = entry else {
            continue;
        };
        if s.points.is_empty() {
            continue;
        }
        let is_outer = s
            .points
            .iter()
            .any(|p| p.x <= 46.0 || p.x >= 154.0 || p.y <= 46.0 || p.y >= 154.0);
        if !is_outer {
            continue;
        }
        let mut sx0 = f32::INFINITY;
        let mut sy0 = f32::INFINITY;
        let mut sx1 = f32::NEG_INFINITY;
        let mut sy1 = f32::NEG_INFINITY;
        for p in &s.points {
            sx0 = sx0.min(p.x);
            sy0 = sy0.min(p.y);
            sx1 = sx1.max(p.x);
            sy1 = sy1.max(p.y);
        }
        if boxes_within_margin([sx0, sy0, sx1, sy1], [bx0, by0, bx1, by1], 14.0) {
            outer_indices.push(idx);
        }
    }
    if outer_indices.len() < 2 {
        return None;
    }
    // Snapshot original outer straight segments to co-move attached non-outer endpoints.
    let outer_segs: Vec<(Point, Point)> = outer_indices
        .iter()
        .filter_map(|&idx| match &glyph.entries[idx] {
            KageEntry::Stroke(s) if s.kind == StrokeKind::Straight && s.points.len() == 2 => {
                Some((s.points[0], s.points[1]))
            }
            _ => None,
        })
        .collect();
    let mut trial = glyph.clone();
    for &idx in &outer_indices {
        if let KageEntry::Stroke(s) = &mut trial.entries[idx] {
            for p in &mut s.points {
                p.x = (100.0 + (p.x - 100.0) * scale).clamp(4.0, 196.0);
                p.y = (100.0 + (p.y - 100.0) * scale).clamp(4.0, 196.0);
            }
        }
    }
    for (idx, entry) in trial.entries.iter_mut().enumerate() {
        if outer_indices.contains(&idx) {
            continue;
        }
        let KageEntry::Stroke(s) = entry else {
            continue;
        };
        let n = s.points.len();
        if n < 2 {
            continue;
        }
        for ep_idx in [0usize, n - 1] {
            let ep = s.points[ep_idx];
            if outer_segs.iter().any(|&(a, b)| dist_to_segment(ep, a, b) <= 6.5) {
                let adj = s.points[if ep_idx == 0 { 1 } else { n - 2 }];
                let np = Point::new(
                    (100.0 + (ep.x - 100.0) * scale).clamp(4.0, 196.0),
                    (100.0 + (ep.y - 100.0) * scale).clamp(4.0, 196.0),
                );
                if np.dist(adj) >= 6.0 {
                    s.points[ep_idx] = np;
                }
            }
        }
    }
    Some(trial)
}

fn global_fine_affine_trials(glyph: &KageGlyph) -> Vec<KageGlyph> {
    const TRANSFORMS: &[(f32, f32, f32, f32)] = &[
        (-0.75, 0.0, 1.0, 1.0),
        (0.75, 0.0, 1.0, 1.0),
        (0.0, -0.75, 1.0, 1.0),
        (0.0, 0.75, 1.0, 1.0),
        (-1.5, 0.0, 1.0, 1.0),
        (1.5, 0.0, 1.0, 1.0),
        (0.0, -1.5, 1.0, 1.0),
        (0.0, 1.5, 1.0, 1.0),
        (0.0, 0.0, 1.01, 1.0),
        (0.0, 0.0, 0.99, 1.0),
        (0.0, 0.0, 1.0, 1.01),
        (0.0, 0.0, 1.0, 0.99),
        (0.0, 0.0, 1.015, 1.015),
        (0.0, 0.0, 0.985, 0.985),
        (0.0, 0.0, 1.02, 1.0),
        (0.0, 0.0, 1.0, 1.02),
    ];
    let mut out = Vec::with_capacity(TRANSFORMS.len());
    for &(dx, dy, sx, sy) in TRANSFORMS {
        let mut trial = glyph.clone();
        let mut valid = true;
        for entry in &mut trial.entries {
            match entry {
                KageEntry::Stroke(s) => {
                    for p in &mut s.points {
                        p.x = (100.0 + (p.x - 100.0) * sx + dx).clamp(4.0, 196.0);
                        p.y = (100.0 + (p.y - 100.0) * sy + dy).clamp(4.0, 196.0);
                    }
                }
                KageEntry::Component(c) => {
                    let nx1 = (100.0 + (c.x1 - 100.0) * sx + dx).clamp(-15.0, 215.0);
                    let ny1 = (100.0 + (c.y1 - 100.0) * sy + dy).clamp(-15.0, 215.0);
                    let nx2 = (100.0 + (c.x2 - 100.0) * sx + dx).clamp(-15.0, 215.0);
                    let ny2 = (100.0 + (c.y2 - 100.0) * sy + dy).clamp(-15.0, 215.0);
                    if nx2 < nx1 + 8.0 || ny2 < ny1 + 8.0 {
                        valid = false;
                        break;
                    }
                    c.x1 = nx1;
                    c.y1 = ny1;
                    c.x2 = nx2;
                    c.y2 = ny2;
                }
                KageEntry::Transform(_) => {}
            }
        }
        if valid {
            out.push(trial);
        }
    }
    out
}

fn blob_bbox_and_centroid(blob: &[usize]) -> (f32, f32, f32, f32, f32, f32) {
    let mut x0 = f32::INFINITY;
    let mut y0 = f32::INFINITY;
    let mut x1 = f32::NEG_INFINITY;
    let mut y1 = f32::NEG_INFINITY;
    let mut sx = 0.0f32;
    let mut sy = 0.0f32;
    for &idx in blob {
        let kx = ((idx % 128) as f32 + 0.5) * 200.0 / 128.0;
        let ky = ((idx / 128) as f32 + 0.5) * 200.0 / 128.0;
        x0 = x0.min(kx);
        y0 = y0.min(ky);
        x1 = x1.max(kx);
        y1 = y1.max(ky);
        sx += kx;
        sy += ky;
    }
    let n = blob.len().max(1) as f32;
    (x0, y0, x1, y1, sx / n, sy / n)
}

#[inline]
fn boxes_within_margin(a: [f32; 4], b: [f32; 4], margin: f32) -> bool {
    a[0].min(a[2]) <= b[0].max(b[2]) + margin
        && a[0].max(a[2]) + margin >= b[0].min(b[2])
        && a[1].min(a[3]) <= b[1].max(b[3]) + margin
        && a[1].max(a[3]) + margin >= b[1].min(b[3])
}

fn gate_blob_pixels_128(
    reference: &[f32],
    rendered: &[f32],
    target64: &[f32],
    extra: bool,
) -> Option<Vec<usize>> {
    let r64 = downsample_ink_half(rendered, 128);
    let mut mask64 = vec![false; 64 * 64];
    for i in 0..(64 * 64) {
        let tb = target64[i] >= 0.4;
        let rb = r64[i] >= 0.4;
        mask64[i] = if extra { rb && !tb } else { tb && !rb };
    }
    let (labels, cc) = connected_components(&mask64, 64, 64);
    if cc == 0 {
        return None;
    }
    let mut counts = vec![0usize; cc + 1];
    for &lbl in &labels {
        if lbl > 0 {
            counts[lbl as usize] += 1;
        }
    }
    let mut best_lbl = 0u32;
    let mut best_cnt = 0usize;
    for (lbl, &cnt) in counts.iter().enumerate().take(cc + 1).skip(1) {
        if cnt > best_cnt {
            best_cnt = cnt;
            best_lbl = lbl as u32;
        }
    }
    if best_lbl == 0 || best_cnt < 4 {
        return None;
    }
    let mut px = Vec::with_capacity(best_cnt * 4);
    let mut fallback_px = Vec::with_capacity(best_cnt * 4);
    for y in 0..64usize {
        for x in 0..64usize {
            if labels[y * 64 + x] != best_lbl {
                continue;
            }
            for dy in 0..2usize {
                for dx in 0..2usize {
                    let idx = (y * 2 + dy) * 128 + (x * 2 + dx);
                    fallback_px.push(idx);
                    let is_diff = if extra {
                        rendered[idx] >= 0.4 && reference[idx] < 0.4
                    } else {
                        reference[idx] >= 0.4 && rendered[idx] < 0.4
                    };
                    if is_diff {
                        px.push(idx);
                    }
                }
            }
        }
    }
    if px.len() >= 4 {
        Some(px)
    } else if !fallback_px.is_empty() {
        Some(fallback_px)
    } else {
        None
    }
}

fn worst_tile_diff_pixels_128(reference: &[f32], rendered: &[f32]) -> (Vec<usize>, Vec<usize>) {
    let mut best_err = 0usize;
    let mut best_tile = (0usize, 0usize);
    for ty in 0..8usize {
        for tx in 0..8usize {
            let mut err = 0usize;
            for dy in 0..16usize {
                let row = (ty * 16 + dy) * 128 + tx * 16;
                for dx in 0..16usize {
                    let tb = reference[row + dx] >= 0.4;
                    let rb = rendered[row + dx] >= 0.4;
                    if tb != rb {
                        err += 1;
                    }
                }
            }
            if err > best_err {
                best_err = err;
                best_tile = (tx, ty);
            }
        }
    }
    if best_err == 0 {
        return (Vec::new(), Vec::new());
    }
    let x0 = (best_tile.0 * 16).saturating_sub(4);
    let y0 = (best_tile.1 * 16).saturating_sub(4);
    let x1 = ((best_tile.0 + 1) * 16 + 4).min(128);
    let y1 = ((best_tile.1 + 1) * 16 + 4).min(128);
    let mut extra_px = Vec::new();
    let mut miss_px = Vec::new();
    for y in y0..y1 {
        let row = y * 128;
        for x in x0..x1 {
            let idx = row + x;
            let tb = reference[idx] >= 0.4;
            let rb = rendered[idx] >= 0.4;
            if rb && !tb {
                extra_px.push(idx);
            } else if tb && !rb {
                miss_px.push(idx);
            }
        }
    }
    (extra_px, miss_px)
}

fn dist_to_segment(p: Point, a: Point, b: Point) -> f32 {
    let abx = b.x - a.x;
    let aby = b.y - a.y;
    let len2 = abx * abx + aby * aby;
    if len2 <= 1e-4 {
        return p.dist(a);
    }
    let t = (((p.x - a.x) * abx + (p.y - a.y) * aby) / len2).clamp(0.0, 1.0);
    let proj = Point::new(a.x + t * abx, a.y + t * aby);
    p.dist(proj)
}

fn comoved_straight_shift_trial(
    glyph: &KageGlyph,
    idx: usize,
    stroke: &KageStroke,
    dx: f32,
    dy: f32,
) -> Option<KageGlyph> {
    if stroke.kind != StrokeKind::Straight || stroke.points.len() != 2 {
        return None;
    }
    let (a, b) = (stroke.points[0], stroke.points[1]);
    let mut trial = glyph.clone();
    if let KageEntry::Stroke(cs) = &mut trial.entries[idx] {
        for p in &mut cs.points {
            p.x = (p.x + dx).clamp(2.0, 198.0);
            p.y = (p.y + dy).clamp(2.0, 198.0);
        }
    }
    let mut moved_any = false;
    for (j, entry) in trial.entries.iter_mut().enumerate() {
        if j == idx {
            continue;
        }
        let KageEntry::Stroke(other) = entry else {
            continue;
        };
        let n = other.points.len();
        if n < 2 {
            continue;
        }
        for ep_idx in [0usize, n - 1] {
            let ep = other.points[ep_idx];
            if dist_to_segment(ep, a, b) <= 6.5 {
                let adj = other.points[if ep_idx == 0 { 1 } else { n - 2 }];
                let np = Point::new((ep.x + dx).clamp(2.0, 198.0), (ep.y + dy).clamp(2.0, 198.0));
                if np.dist(adj) >= 6.0 {
                    other.points[ep_idx] = np;
                    moved_any = true;
                }
            }
        }
    }
    moved_any.then_some(trial)
}

fn blob_targeted_edits(
    glyph: &KageGlyph,
    blobs: &[Vec<usize>],
    residual: &[usize],
    store: &dyn GlyphStore,
    params: StyleParams,
    extend: bool,
) -> Vec<(usize, KageGlyph)> {
    let Some(top_blob) = blobs.first() else {
        return Vec::new();
    };
    let blob_infos: Vec<_> = blobs.iter().map(|b| blob_bbox_and_centroid(b)).collect();
    let (_, _, _, _, top_cx, top_cy) = blob_bbox_and_centroid(top_blob);
    let mut out = Vec::new();

    for (idx, entry) in glyph.entries.iter().enumerate() {
        match entry {
            KageEntry::Component(comp) => {
                let near_blob = blob_infos.iter().any(|&(bx0, by0, bx1, by1, _, _)| {
                    boxes_within_margin(
                        [comp.x1, comp.y1, comp.x2, comp.y2],
                        [bx0, by0, bx1, by1],
                        14.0,
                    )
                });
                if !near_blob {
                    continue;
                }
                let render_comp = |c: &ComponentRef| {
                    rasterize_doc_glyph(
                        &KageGlyph {
                            entries: vec![KageEntry::Component(c.clone())],
                        },
                        store,
                        params,
                        128,
                    )
                };
                let original = render_comp(comp);
                let mut candidates = Vec::new();
                for delta in [-9.0f32, -6.0, -3.0, -1.5, -0.75, 0.75, 1.5, 3.0, 6.0, 9.0] {
                    // Whole-box shifts
                    let mut sx = comp.clone();
                    sx.x1 = (sx.x1 + delta).clamp(-10.0, 210.0);
                    sx.x2 = (sx.x2 + delta).clamp(-10.0, 210.0);
                    if sx.x2 > sx.x1 + 8.0 {
                        candidates.push(sx);
                    }
                    let mut sy = comp.clone();
                    sy.y1 = (sy.y1 + delta).clamp(-10.0, 210.0);
                    sy.y2 = (sy.y2 + delta).clamp(-10.0, 210.0);
                    if sy.y2 > sy.y1 + 8.0 {
                        candidates.push(sy);
                    }
                    // Individual edge shifts (x1, y1, x2, y2)
                    for edge in 0..4 {
                        let mut ce = comp.clone();
                        match edge {
                            0 => ce.x1 = (ce.x1 + delta).clamp(-10.0, ce.x2 - 8.1),
                            1 => ce.y1 = (ce.y1 + delta).clamp(-10.0, ce.y2 - 8.1),
                            2 => ce.x2 = (ce.x2 + delta).clamp(ce.x1 + 8.1, 210.0),
                            _ => ce.y2 = (ce.y2 + delta).clamp(ce.y1 + 8.1, 210.0),
                        }
                        if ce.x2 > ce.x1 + 8.0 && ce.y2 > ce.y1 + 8.0 {
                            candidates.push(ce);
                        }
                    }
                }
                for &(dx, dy) in &[(-3.0f32, -3.0f32), (-3.0, 3.0), (3.0, -3.0), (3.0, 3.0)] {
                    let mut sd = comp.clone();
                    sd.x1 = (sd.x1 + dx).clamp(-10.0, 210.0);
                    sd.x2 = (sd.x2 + dx).clamp(-10.0, 210.0);
                    sd.y1 = (sd.y1 + dy).clamp(-10.0, 210.0);
                    sd.y2 = (sd.y2 + dy).clamp(-10.0, 210.0);
                    if sd.x2 > sd.x1 + 8.0 && sd.y2 > sd.y1 + 8.0 {
                        candidates.push(sd);
                    }
                }
                for next_comp in candidates {
                    let updated = render_comp(&next_comp);
                    let gain = residual
                        .iter()
                        .filter(|&&i| {
                            (updated[i] >= 0.4) == extend && (original[i] >= 0.4) != extend
                        })
                        .count();
                    if gain > 0 {
                        let mut trial = glyph.clone();
                        trial.entries[idx] = KageEntry::Component(next_comp);
                        out.push((gain + 4, trial));
                    }
                }
            }
            KageEntry::Stroke(stroke) if stroke.points.len() >= 2 => {
                let mut sx0 = f32::INFINITY;
                let mut sy0 = f32::INFINITY;
                let mut sx1 = f32::NEG_INFINITY;
                let mut sy1 = f32::NEG_INFINITY;
                for p in &stroke.points {
                    sx0 = sx0.min(p.x);
                    sy0 = sy0.min(p.y);
                    sx1 = sx1.max(p.x);
                    sy1 = sy1.max(p.y);
                }
                let matched_blob = blob_infos
                    .iter()
                    .find(|&&(bx0, by0, bx1, by1, _, _)| {
                        boxes_within_margin([sx0, sy0, sx1, sy1], [bx0, by0, bx1, by1], 14.0)
                    })
                    .copied();
                let Some((_, _, _, _, cx, cy)) = matched_blob else {
                    continue;
                };
                let render_stroke = |s: &KageStroke| {
                    rasterize_doc_glyph(
                        &KageGlyph {
                            entries: vec![KageEntry::Stroke(s.clone())],
                        },
                        store,
                        params,
                        128,
                    )
                };
                let original = render_stroke(stroke);
                let mut candidates = Vec::new();
                for &(dx, dy) in &[
                    (-6.0f32, 0.0f32),
                    (-3.0, 0.0),
                    (-1.5, 0.0),
                    (-0.75, 0.0),
                    (0.75, 0.0),
                    (1.5, 0.0),
                    (3.0, 0.0),
                    (6.0, 0.0),
                    (0.0, -6.0),
                    (0.0, -3.0),
                    (0.0, -1.5),
                    (0.0, -0.75),
                    (0.0, 0.75),
                    (0.0, 1.5),
                    (0.0, 3.0),
                    (0.0, 6.0),
                    (-2.0, -2.0),
                    (-2.0, 2.0),
                    (2.0, -2.0),
                    (2.0, 2.0),
                ] {
                    let mut next = stroke.clone();
                    for pt in &mut next.points {
                        pt.x = (pt.x + dx).clamp(0.0, 200.0);
                        pt.y = (pt.y + dy).clamp(0.0, 200.0);
                    }
                    candidates.push((next, None));
                }

                // Co-moved junction translation for near-horizontal / near-vertical straight strokes
                if stroke.kind == StrokeKind::Straight && stroke.points.len() == 2 {
                    let (a, b) = (stroke.points[0], stroke.points[1]);
                    if (b.y - a.y).abs() <= 4.0 {
                        for &dy in &[
                            -6.0f32, -4.5, -3.0, -2.5, -1.5, -0.75, 0.75, 1.5, 2.5, 3.0, 4.5, 6.0,
                        ] {
                            if let Some(co_trial) =
                                comoved_straight_shift_trial(glyph, idx, stroke, 0.0, dy)
                            {
                                let mut next = stroke.clone();
                                for pt in &mut next.points {
                                    pt.y = (pt.y + dy).clamp(2.0, 198.0);
                                }
                                candidates.push((next, Some(co_trial)));
                            }
                        }
                    } else if (b.x - a.x).abs() <= 4.0 {
                        for &dx in &[
                            -6.0f32, -4.5, -3.0, -2.5, -1.5, -0.75, 0.75, 1.5, 2.5, 3.0, 4.5, 6.0,
                        ] {
                            if let Some(co_trial) =
                                comoved_straight_shift_trial(glyph, idx, stroke, dx, 0.0)
                            {
                                let mut next = stroke.clone();
                                for pt in &mut next.points {
                                    pt.x = (pt.x + dx).clamp(2.0, 198.0);
                                }
                                candidates.push((next, Some(co_trial)));
                            }
                        }
                    }
                }

                // Single-endpoint axial extend/retract
                let n_pts = stroke.points.len();
                for ep_idx in [0usize, n_pts - 1] {
                    let adj_idx = if ep_idx == 0 { 1 } else { n_pts - 2 };
                    let ep = stroke.points[ep_idx];
                    let adj = stroke.points[adj_idx];
                    let seg_len = ep.dist(adj);
                    if seg_len <= 8.0 {
                        continue;
                    }
                    let ux = (ep.x - adj.x) / seg_len;
                    let uy = (ep.y - adj.y) / seg_len;
                    for &delta in &[-10.0f32, -6.0, -3.0, 3.0, 6.0, 10.0] {
                        let nx = (ep.x + ux * delta).clamp(2.0, 198.0);
                        let ny = (ep.y + uy * delta).clamp(2.0, 198.0);
                        if Point::new(nx, ny).dist(adj) < 8.0 {
                            continue;
                        }
                        let mut next = stroke.clone();
                        next.points[ep_idx] = Point::new(nx, ny);
                        candidates.push((next, None));
                    }
                }

                // Narrow toggle
                if (!extend && !stroke.narrow) || (extend && stroke.narrow) {
                    let mut next = stroke.clone();
                    next.narrow = !next.narrow;
                    candidates.push((next, None));
                }

                if matches!(
                    stroke.kind,
                    StrokeKind::Curve | StrokeKind::Cubic | StrokeKind::Bend
                ) && stroke.points.len() >= 3
                {
                    let (bcx, bcy) = if cx.is_finite() && cy.is_finite() {
                        (cx, cy)
                    } else {
                        (top_cx, top_cy)
                    };
                    for pidx in 1..(stroke.points.len() - 1) {
                        let pt = stroke.points[pidx];
                        let vx = bcx - pt.x;
                        let vy = bcy - pt.y;
                        let vlen = (vx * vx + vy * vy).sqrt();
                        if vlen > 1e-3 {
                            let ux = vx / vlen;
                            let uy = vy / vlen;
                            for sign in [-3.0f32, 3.0] {
                                let mut next = stroke.clone();
                                next.points[pidx].x = (pt.x + sign * ux).clamp(0.0, 200.0);
                                next.points[pidx].y = (pt.y + sign * uy).clamp(0.0, 200.0);
                                candidates.push((next, None));
                            }
                        }
                        for &(nx, ny) in &[(-3.0f32, 0.0f32), (3.0, 0.0), (0.0, -3.0), (0.0, 3.0)] {
                            let mut next = stroke.clone();
                            next.points[pidx].x = (pt.x + nx).clamp(0.0, 200.0);
                            next.points[pidx].y = (pt.y + ny).clamp(0.0, 200.0);
                            candidates.push((next, None));
                        }
                    }
                }
                for (next_stroke, co_trial) in candidates {
                    let updated = render_stroke(&next_stroke);
                    let gain = residual
                        .iter()
                        .filter(|&&i| {
                            (updated[i] >= 0.4) == extend && (original[i] >= 0.4) != extend
                        })
                        .count();
                    if gain > 0 {
                        if let Some(trial) = co_trial {
                            // Slightly prioritize sealed co-moved shifts over lone shifts.
                            out.push((gain + 2, trial));
                        } else {
                            let mut trial = glyph.clone();
                            trial.entries[idx] = KageEntry::Stroke(next_stroke);
                            out.push((gain, trial));
                        }
                    }
                }
            }
            _ => {}
        }
    }
    out
}

fn large_diff_blobs(
    reference: &[f32],
    rendered: &[f32],
    extra: bool,
    min_area: usize,
) -> Vec<Vec<usize>> {
    let mut visited = vec![false; 128 * 128];
    let mut blobs = Vec::new();
    let mut q = VecDeque::new();
    let is_target = |i: usize| {
        if extra {
            rendered[i] >= 0.40 && reference[i] < 0.40
        } else {
            reference[i] >= 0.40 && rendered[i] < 0.40
        }
    };
    for start in 0..128 * 128 {
        if visited[start] || !is_target(start) {
            continue;
        }
        visited[start] = true;
        q.push_back(start);
        let mut comp = Vec::new();
        while let Some(cur) = q.pop_front() {
            comp.push(cur);
            let x = cur % 128;
            let y = cur / 128;
            for (nx, ny) in [
                (x.wrapping_sub(1), y),
                (x + 1, y),
                (x, y.wrapping_sub(1)),
                (x, y + 1),
            ] {
                if nx < 128 && ny < 128 {
                    let ni = ny * 128 + nx;
                    if !visited[ni] && is_target(ni) {
                        visited[ni] = true;
                        q.push_back(ni);
                    }
                }
            }
        }
        if comp.len() >= min_area {
            blobs.push(comp);
        }
    }
    blobs.sort_by_key(|b| std::cmp::Reverse(b.len()));
    blobs
}

/// Restrict changes to the six-pixel band around a mismatched white region.
fn counter_residual(
    regions: &[Vec<usize>],
    reference: &[f32],
    rendered: &[f32],
    extend: bool,
) -> Vec<usize> {
    let mut near = vec![false; 128 * 128];
    for &pixel in regions.iter().flatten() {
        let (x, y) = (pixel % 128, pixel / 128);
        for row in y.saturating_sub(6)..=(y + 6).min(127) {
            near[row * 128 + x.saturating_sub(6)..=row * 128 + (x + 6).min(127)].fill(true);
        }
    }
    (0..near.len())
        .filter(|&i| near[i] && (reference[i] >= 0.40) == extend && (rendered[i] >= 0.40) != extend)
        .collect()
}

fn component_box_edits(
    glyph: &KageGlyph,
    idx: usize,
    comp: &ComponentRef,
    store: &dyn GlyphStore,
    params: StyleParams,
    residual: &[usize],
    extend: bool,
) -> Vec<(usize, KageGlyph)> {
    let x1_px = ((comp.x1.min(comp.x2) - 10.0) * 0.64).floor() as i32;
    let x2_px = ((comp.x1.max(comp.x2) + 10.0) * 0.64).ceil() as i32;
    let y1_px = ((comp.y1.min(comp.y2) - 10.0) * 0.64).floor() as i32;
    let y2_px = ((comp.y1.max(comp.y2) + 10.0) * 0.64).ceil() as i32;
    if !residual.iter().any(|&i| {
        let px = (i % 128) as i32;
        let py = (i / 128) as i32;
        px >= x1_px && px <= x2_px && py >= y1_px && py <= y2_px
    }) {
        return Vec::new();
    }

    let render_comp = |c: &ComponentRef| {
        rasterize_doc_glyph(
            &KageGlyph {
                entries: vec![KageEntry::Component(c.clone())],
            },
            store,
            params,
            128,
        )
    };
    let original = render_comp(comp);
    let mut out = Vec::new();
    let mut candidates: Vec<ComponentRef> = Vec::with_capacity(24);

    for delta in [-6.0f32, -3.0, 3.0, 6.0] {
        // Whole-box axis shifts
        let mut sx = comp.clone();
        sx.x1 = (sx.x1 + delta).clamp(0.0, 200.0);
        sx.x2 = (sx.x2 + delta).clamp(0.0, 200.0);
        if sx.x2 >= sx.x1 + 8.0 {
            candidates.push(sx);
        }
        let mut sy = comp.clone();
        sy.y1 = (sy.y1 + delta).clamp(0.0, 200.0);
        sy.y2 = (sy.y2 + delta).clamp(0.0, 200.0);
        if sy.y2 >= sy.y1 + 8.0 {
            candidates.push(sy);
        }
        // Individual box edges
        for edge in 0..4 {
            let mut ce = comp.clone();
            match edge {
                0 => ce.x1 = (ce.x1 + delta).clamp(0.0, ce.x2 - 8.0),
                1 => ce.y1 = (ce.y1 + delta).clamp(0.0, ce.y2 - 8.0),
                2 => ce.x2 = (ce.x2 + delta).clamp(ce.x1 + 8.0, 200.0),
                _ => ce.y2 = (ce.y2 + delta).clamp(ce.y1 + 8.0, 200.0),
            }
            candidates.push(ce);
        }
    }

    for next_comp in candidates {
        let updated = render_comp(&next_comp);
        let gain = residual
            .iter()
            .filter(|&&i| (updated[i] >= 0.4) == extend && (original[i] >= 0.4) != extend)
            .count();
        if gain > 0 {
            let mut trial = glyph.clone();
            trial.entries[idx] = KageEntry::Component(next_comp);
            // Bias slightly toward preserving structured 99: references over flattening them.
            out.push((gain + 4, trial));
        }
    }
    out
}

fn counter_edits(
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
    params: StyleParams,
    residual: &[usize],
    extend: bool,
) -> Vec<(usize, KageGlyph)> {
    let expanded = resolve_glyph(glyph, store, 16);
    let mut edits = Vec::new();
    let all_strokes: Vec<KageStroke> = expanded.iter().map(|s| s.stroke.clone()).collect();
    let mut expanded_offset = 0usize;

    for (idx, entry) in glyph.entries.iter().enumerate() {
        if let KageEntry::Component(comp) = entry {
            edits.extend(component_box_edits(
                glyph, idx, comp, store, params, residual, extend,
            ));
        }
        let strokes: Vec<_> = match entry {
            KageEntry::Stroke(s) => vec![s.clone()],
            KageEntry::Component(_) => expanded
                .iter()
                .filter(|s| s.source_entry_idx == idx)
                .map(|s| s.stroke.clone())
                .collect(),
            KageEntry::Transform(_) => continue,
        };
        for (sub, stroke) in strokes.iter().enumerate() {
            let abs_idx = expanded_offset + sub;
            let other_strokes: Vec<&KageStroke> = all_strokes
                .iter()
                .enumerate()
                .filter_map(|(k, s)| (k != abs_idx).then_some(s))
                .collect();
            for (gain, replacement) in
                stroke_edits(stroke, &other_strokes, store, params, residual, extend)
            {
                let mut trial = glyph.clone();
                let mut entries = strokes.clone();
                entries.splice(sub..=sub, replacement);
                trial
                    .entries
                    .splice(idx..=idx, entries.into_iter().map(KageEntry::Stroke));
                edits.push((gain, trial));
            }
        }
        expanded_offset += strokes.len();
    }
    edits
}

fn nearest_point_on_strokes(p: Point, others: &[&KageStroke]) -> Option<Point> {
    let mut best_d = 18.0f32;
    let mut best_pt = None;
    for s in others {
        for w in s.points.windows(2) {
            let (a, b) = (w[0], w[1]);
            let abx = b.x - a.x;
            let aby = b.y - a.y;
            let len2 = abx * abx + aby * aby;
            if len2 <= 1e-4 {
                let d = p.dist(a);
                if d > 1.0 && d <= best_d {
                    best_d = d;
                    best_pt = Some(a);
                }
                continue;
            }
            let t = (((p.x - a.x) * abx + (p.y - a.y) * aby) / len2).clamp(0.0, 1.0);
            let proj = Point::new(a.x + t * abx, a.y + t * aby);
            let d = p.dist(proj);
            if d > 1.0 && d <= best_d {
                best_d = d;
                best_pt = Some(proj);
            }
        }
    }
    best_pt
}

/// Estimate local ink gain before paying for full-glyph rendering and comparison.
fn stroke_edits(
    stroke: &KageStroke,
    other_strokes: &[&KageStroke],
    store: &dyn GlyphStore,
    params: StyleParams,
    residual: &[usize],
    extend: bool,
) -> Vec<(usize, Vec<KageStroke>)> {
    let mut edits = Vec::new();
    if stroke.points.len() < 2 {
        return edits;
    }
    let mask = |s: &KageStroke| {
        rasterize_doc_glyph(
            &KageGlyph {
                entries: vec![KageEntry::Stroke(s.clone())],
            },
            store,
            params,
            128,
        )
    };
    let original = mask(stroke);
    let touches_residual = original
        .iter()
        .enumerate()
        .any(|(i, &v)| v >= 0.4 && residual.binary_search(&i).is_ok())
        || stroke.points.iter().any(|p| {
            residual.iter().any(|&i| {
                (p.x * 0.64 - (i % 128) as f32).abs() < 16.0
                    && (p.y * 0.64 - (i / 128) as f32).abs() < 16.0
            })
        });
    if !touches_residual {
        return edits;
    }

    if !extend {
        let covered = residual.iter().filter(|&&i| original[i] >= 0.4).count();
        if covered >= 3 {
            edits.push((covered, Vec::new()));
        }

        // Ornament slimming & narrow modifier when clogging white counters/blobs
        let mut slim_variants = Vec::new();
        if !stroke.narrow {
            let mut v = stroke.clone();
            v.narrow = true;
            slim_variants.push(v);
        }
        if stroke.head == 0 {
            let mut v = stroke.clone();
            v.head = 2;
            slim_variants.push(v.clone());
            if !v.narrow {
                v.narrow = true;
                slim_variants.push(v);
            }
        }
        if stroke.tail == 0 {
            let mut v = stroke.clone();
            v.tail = 2;
            slim_variants.push(v.clone());
            if !v.narrow {
                v.narrow = true;
                slim_variants.push(v);
            }
        }
        if stroke.head == 0 && stroke.tail == 0 {
            let mut v = stroke.clone();
            v.head = 2;
            v.tail = 2;
            v.narrow = true;
            slim_variants.push(v);
        }
        for next in slim_variants {
            let updated = mask(&next);
            let gain = residual
                .iter()
                .filter(|&&i| updated[i] < 0.4 && original[i] >= 0.4)
                .count();
            if gain > 0 {
                edits.push((gain, vec![next]));
            }
        }

        // Mid-stroke split when an unwanted ink bridge crosses an interior section of a long bar
        if stroke.kind == StrokeKind::Straight && stroke.points.len() == 2 {
            let (a, b) = (stroke.points[0], stroke.points[1]);
            let abx = b.x - a.x;
            let aby = b.y - a.y;
            let len = (abx * abx + aby * aby).sqrt();
            if len >= 24.0 {
                let len2 = abx * abx + aby * aby;
                let mut interior_ts: Vec<f32> = residual
                    .iter()
                    .filter(|&&i| original[i] >= 0.4)
                    .filter_map(|&i| {
                        let px = ((i % 128) as f32 + 0.5) * 200.0 / 128.0;
                        let py = ((i / 128) as f32 + 0.5) * 200.0 / 128.0;
                        let t = ((px - a.x) * abx + (py - a.y) * aby) / len2;
                        (t * len >= 6.0 && (1.0 - t) * len >= 6.0).then_some(t)
                    })
                    .collect();
                if interior_ts.len() >= 3 {
                    interior_ts.sort_by(|x, y| x.total_cmp(y));
                    let t_mid = interior_ts[interior_ts.len() / 2];
                    for half_gap in [6.0f32, 10.0] {
                        let dt = half_gap / len;
                        let t_left = t_mid - dt;
                        let t_right = t_mid + dt;
                        if t_left * len >= 5.0 && (1.0 - t_right) * len >= 5.0 {
                            let mut left = KageStroke::new(
                                StrokeKind::Straight,
                                stroke.head,
                                0,
                                vec![a, a.lerp(b, t_left)],
                            );
                            left.narrow = stroke.narrow;
                            let mut right = KageStroke::new(
                                StrokeKind::Straight,
                                0,
                                stroke.tail,
                                vec![a.lerp(b, t_right), b],
                            );
                            right.narrow = stroke.narrow;
                            let split_mask = rasterize_doc_glyph(
                                &KageGlyph {
                                    entries: vec![
                                        KageEntry::Stroke(left.clone()),
                                        KageEntry::Stroke(right.clone()),
                                    ],
                                },
                                store,
                                params,
                                128,
                            );
                            let gain = residual
                                .iter()
                                .filter(|&&i| split_mask[i] < 0.4 && original[i] >= 0.4)
                                .count();
                            if gain > 0 {
                                edits.push((gain, vec![left, right]));
                            }
                        }
                    }
                }
            }
        }
    } else {
        // Missing ink: undo slimming / corner-chop flags and restore Mincho ornaments
        let mut restore_variants = Vec::new();
        if stroke.narrow {
            let mut v = stroke.clone();
            v.narrow = false;
            restore_variants.push(v);
        }
        if stroke.head == 2 {
            let mut v = stroke.clone();
            v.head = 0;
            restore_variants.push(v);
        }
        if stroke.tail == 2 {
            let mut v = stroke.clone();
            v.tail = 0;
            restore_variants.push(v);
        }
        if matches!(
            stroke.kind,
            StrokeKind::Curve | StrokeKind::Bend | StrokeKind::VertCurve
        ) && stroke.tail == 0
        {
            let mut v = stroke.clone();
            v.tail = 8;
            restore_variants.push(v);
        }
        for next in restore_variants {
            let updated = mask(&next);
            let gain = residual
                .iter()
                .filter(|&&i| updated[i] >= 0.4 && original[i] < 0.4)
                .count();
            if gain > 0 {
                edits.push((gain, vec![next]));
            }
        }
    }

    // Parallel shifts
    let (p0, p1) = (stroke.points[0], *stroke.points.last().unwrap());
    let dx = (p1.x - p0.x).abs();
    let dy = (p1.y - p0.y).abs();
    let shift_offsets: &[(f32, f32)] =
        if stroke.kind == StrokeKind::Straight && dy <= 8.0 && dx >= 10.0 {
            &[(0.0, -6.0), (0.0, -3.0), (0.0, 3.0), (0.0, 6.0)]
        } else if stroke.kind == StrokeKind::Straight && dx <= 8.0 && dy >= 10.0 {
            &[(-6.0, 0.0), (-3.0, 0.0), (3.0, 0.0), (6.0, 0.0)]
        } else {
            &[(-4.0, 0.0), (4.0, 0.0), (0.0, -4.0), (0.0, 4.0)]
        };
    for &(sx, sy) in shift_offsets {
        let mut next = stroke.clone();
        for pt in &mut next.points {
            pt.x = (pt.x + sx).clamp(0.0, 200.0);
            pt.y = (pt.y + sy).clamp(0.0, 200.0);
        }
        let updated = mask(&next);
        let gain = residual
            .iter()
            .filter(|&&i| (updated[i] >= 0.4) == extend && (original[i] >= 0.4) != extend)
            .count();
        if gain > 0 {
            edits.push((gain, vec![next]));
        }
    }

    // Endpoint extend/retract + 2D nudges + corner snap extension
    for end in [0, stroke.points.len() - 1] {
        let p = stroke.points[end];
        if !residual.iter().any(|&i| {
            (p.x * 0.64 - (i % 128) as f32).abs() < 16.0
                && (p.y * 0.64 - (i / 128) as f32).abs() < 16.0
        }) {
            continue;
        }
        if extend && let Some(snap) = nearest_point_on_strokes(p, other_strokes) {
            let mut next = stroke.clone();
            next.points[end] = snap;
            if end == 0 && matches!(next.head % 100, 0 | 7) {
                next.head = 2;
            } else if end + 1 == stroke.points.len() && matches!(next.tail % 100, 0 | 7) {
                next.tail = 2;
            }
            let updated = mask(&next);
            let gain = residual
                .iter()
                .filter(|&&i| updated[i] >= 0.4 && original[i] < 0.4)
                .count();
            if gain > 0 {
                edits.push((gain, vec![next]));
            }
        }
        let other = stroke.points[if end == 0 { 1 } else { end - 1 }];
        for &(nx, ny) in &[
            (-6.0f32, 0.0f32),
            (-3.0, 0.0),
            (3.0, 0.0),
            (6.0, 0.0),
            (0.0, -6.0),
            (0.0, -3.0),
            (0.0, 3.0),
            (0.0, 6.0),
        ] {
            let moved = Point::new((p.x + nx).clamp(0.0, 200.0), (p.y + ny).clamp(0.0, 200.0));
            if moved.dist(other) < 1.0 {
                continue;
            }
            let mut next = stroke.clone();
            next.points[end] = moved;
            let updated = mask(&next);
            let gain = residual
                .iter()
                .filter(|&&i| (updated[i] >= 0.4) == extend && (original[i] >= 0.4) != extend)
                .count();
            if gain > 0 {
                edits.push((gain, vec![next]));
            }
        }
        let distance = p.dist(other);
        if distance < 1.0 {
            continue;
        }
        for step in [3.0, 6.0, 10.0, 15.0, 20.0] {
            if !extend && step + 2.0 >= distance {
                continue;
            }
            let mut next = stroke.clone();
            let delta = if extend { -step } else { step };
            next.points[end] = p.lerp(other, delta / distance);
            let updated = mask(&next);
            let gain = residual
                .iter()
                .filter(|&&i| (updated[i] >= 0.4) == extend && (original[i] >= 0.4) != extend)
                .count();
            if gain > 0 {
                edits.push((gain, vec![next]));
            }
        }
    }

    // Interior control-point shifts for curves, bends, and cubics
    if matches!(
        stroke.kind,
        StrokeKind::Curve | StrokeKind::Bend | StrokeKind::Cubic
    ) && stroke.points.len() >= 3
    {
        for pidx in 1..(stroke.points.len() - 1) {
            let p = stroke.points[pidx];
            if !residual.iter().any(|&i| {
                (p.x * 0.64 - (i % 128) as f32).abs() < 16.0
                    && (p.y * 0.64 - (i / 128) as f32).abs() < 16.0
            }) {
                continue;
            }
            for &(nx, ny) in &[
                (-6.0f32, 0.0f32),
                (-3.0, 0.0),
                (3.0, 0.0),
                (6.0, 0.0),
                (0.0, -6.0),
                (0.0, -3.0),
                (0.0, 3.0),
                (0.0, 6.0),
            ] {
                let mut next = stroke.clone();
                next.points[pidx].x = (p.x + nx).clamp(0.0, 200.0);
                next.points[pidx].y = (p.y + ny).clamp(0.0, 200.0);
                let updated = mask(&next);
                let gain = residual
                    .iter()
                    .filter(|&&i| (updated[i] >= 0.4) == extend && (original[i] >= 0.4) != extend)
                    .count();
                if gain > 0 {
                    edits.push((gain, vec![next]));
                }
            }
        }
    }
    edits
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::{ScriptHint, build_target_glyph};
    use moji_kage_format::MemoryGlyphStore;

    #[test]
    fn remove_extra_crossbar_without_modifying_a_shared_component() {
        let mut store = MemoryGlyphStore::new();
        let open = "1:0:0:30:30:30:130$1:0:0:30:30:75:30$1:0:0:75:30:75:130";
        let closed = format!("{open}$1:0:0:30:130:75:130");
        store.insert("box", &closed);
        let other = "1:0:0:105:80:180:80";
        let desired = parse_kage_doc(&format!("{open}${other}")).unwrap();
        let trial = parse_kage_doc(&format!("99:0:0:0:0:200:200:box${other}")).unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("open", mask, ScriptHint::Kanji, 0., 1, false);
        let base = evaluate_kage(&target, &trial, &store, FontStyle::Mincho);
        assert_eq!(base.topology.new_counters, 1);
        let (_, fixed) = repair_topology(&target, trial, base, &store, FontStyle::Mincho);
        assert_eq!(fixed.topology.errors(), 0);
        assert!(fixed.iou > 0.99);
        assert_eq!(store.get("box"), Some(closed.as_str()));
    }

    #[test]
    fn repair_blobs_128_removes_isolated_extra_blob() {
        let store = MemoryGlyphStore::new();
        let desired_kage = "1:32:7:100:20:100:180";
        let extra_kage = format!("{desired_kage}$1:0:0:148:145:178:145");
        let desired = parse_kage_doc(desired_kage).unwrap();
        let trial = parse_kage_doc(&extra_kage).unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("blob", mask, ScriptHint::Kanji, 0., 1, false);
        let base = evaluate_kage(&target, &trial, &store, FontStyle::Mincho);
        assert_eq!(base.topology.errors(), 0);
        assert!(base.max_extra_blob > 22);
        let (_, fixed) = repair_blobs_128(&target, trial, base, &store, FontStyle::Mincho);
        assert!(fixed.max_extra_blob <= 22);
        assert!(fixed.iou > 0.98);
    }

    #[test]
    fn repair_topology_prefers_component_box_adjustment_over_flattening() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "leftbox",
            "1:0:2:30:30:30:130$1:0:2:30:30:80:30$1:0:2:30:130:80:130",
        );
        let desired =
            parse_kage_doc("99:0:0:22:0:142:200:leftbox$1:0:0:74:30:74:130$1:0:0:150:20:150:180")
                .unwrap();
        let shifted =
            parse_kage_doc("99:0:0:16:0:136:200:leftbox$1:0:0:74:30:74:130$1:0:0:150:20:150:180")
                .unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("compbox", mask, ScriptHint::Kanji, 0., 1, false);
        let base = evaluate_kage(&target, &shifted, &store, FontStyle::Mincho);
        assert_eq!(base.topology.opened_counters, 1);
        let (out, fixed) = repair_topology(&target, shifted, base, &store, FontStyle::Mincho);
        assert_eq!(fixed.topology.errors(), 0);
        assert!(fixed.iou > 0.95);
        assert_eq!(out.component_count(), 1);
    }

    #[test]
    fn repair_blobs_128_adjusts_shifted_component_box() {
        let mut store = MemoryGlyphStore::new();
        store.insert("leftbar", "1:0:2:40:20:40:180$1:0:2:40:100:140:100");
        let desired = parse_kage_doc("99:0:0:20:10:150:190:leftbar").unwrap();
        let shifted = parse_kage_doc("99:0:0:24:10:154:190:leftbar").unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("compblob", mask, ScriptHint::Kanji, 0., 1, false);
        let base = evaluate_kage(&target, &shifted, &store, FontStyle::Mincho);
        assert_eq!(base.topology.errors(), 0);
        assert!(base.max_extra_blob > 22 || base.max_missing_blob > 18);
        let (out, fixed) = repair_blobs_128(&target, shifted, base, &store, FontStyle::Mincho);
        assert_eq!(out.component_count(), 1);
        assert!(fixed.max_extra_blob <= 22 && fixed.max_missing_blob <= 18);
        assert!(fixed.iou > 0.97);
    }

    #[test]
    fn repair_blobs_128_shifts_misaligned_stroke() {
        let store = MemoryGlyphStore::new();
        let desired = parse_kage_doc("1:0:0:30:50:170:50$1:32:7:100:25:100:180").unwrap();
        let shifted = parse_kage_doc("1:0:0:30:54:170:54$1:32:7:100:25:100:180").unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("strokeblob", mask, ScriptHint::Kanji, 0., 1, false);
        let base = evaluate_kage(&target, &shifted, &store, FontStyle::Mincho);
        assert_eq!(base.topology.errors(), 0);
        assert!(base.max_extra_blob > 22 || base.max_missing_blob > 18);
        let (_, fixed) = repair_blobs_128(&target, shifted, base, &store, FontStyle::Mincho);
        assert!(fixed.max_extra_blob <= 22 && fixed.max_missing_blob <= 18);
        assert!(fixed.iou > 0.97);
    }

    #[test]
    fn wave1_comoved_enclosure_shift_reduces_missing_blob_without_opening_counter() {
        let store = MemoryGlyphStore::new();
        let desired = parse_kage_doc(
            "1:12:13:40:30:40:170$1:22:23:160:30:160:170$1:2:2:40:30:160:30$1:2:2:40:170:160:170$1:2:2:40:100:160:100",
        )
        .unwrap();
        let shifted = parse_kage_doc(
            "1:12:13:40:30:40:170$1:22:23:160:30:160:170$1:2:2:40:30:160:30$1:2:2:40:162:160:162$1:2:2:40:100:160:100",
        )
        .unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("enc_comove", mask, ScriptHint::Kanji, 0.4, 1, false);
        let base = evaluate_kage(&target, &shifted, &store, FontStyle::Mincho);
        assert!(base.max_missing_blob > 18 || base.max_extra_blob > 22);
        let (_, fixed) = repair_blobs_128(&target, shifted, base, &store, FontStyle::Mincho);
        assert_eq!(fixed.topology.opened_counters, 0);
        assert_eq!(fixed.topology.errors(), 0);
        assert!(
            fixed.max_missing_blob <= 18 && fixed.max_extra_blob <= 22,
            "got mb={} eb={} iou={}",
            fixed.max_missing_blob,
            fixed.max_extra_blob,
            fixed.iou
        );
    }

    #[test]
    fn wave1_repair_blobs_128_targets_64x64_blob_and_low_iou() {
        let store = MemoryGlyphStore::new();
        let desired =
            parse_kage_doc("1:0:0:30:45:170:45$1:0:0:30:155:170:155$1:32:7:100:25:100:180").unwrap();
        let drifted =
            parse_kage_doc("1:0:0:30:55:170:55$1:0:0:30:145:170:145$1:32:7:100:25:100:180").unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("low_iou_w1", mask, ScriptHint::Kanji, 0.4, 1, false);
        let base = evaluate_kage(&target, &drifted, &store, FontStyle::Mincho);
        assert!(base.iou < 0.78 || base.max_extra_blob > 22 || base.max_missing_blob > 18);
        let (_, fixed) = repair_blobs_128(&target, drifted, base.clone(), &store, FontStyle::Mincho);
        assert_eq!(fixed.topology.errors(), 0);
        assert!(
            fixed.iou > base.iou + 0.05,
            "expected IoU gain: {} -> {}",
            base.iou,
            fixed.iou
        );
    }

    #[test]
    fn wave3_repair_blobs_128_slims_connected_extra_blob_with_narrow() {
        let store = MemoryGlyphStore::new();
        // Target uses narrow strokes on a dense grid; candidate uses full-width strokes -> extra_blob > 22.
        let desired = parse_kage_doc(
            "101:2:2:18:55:182:55$101:2:2:18:100:182:100$101:2:2:18:145:182:145$101:12:13:60:20:60:180$101:12:13:140:20:140:180",
        )
        .unwrap();
        let thick = parse_kage_doc(
            "1:2:2:18:55:182:55$1:2:2:18:100:182:100$1:2:2:18:145:182:145$1:12:13:60:20:60:180$1:12:13:140:20:140:180",
        )
        .unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w3_narrow", mask, ScriptHint::Kanji, 0.4, 4, false);
        let base = evaluate_kage(&target, &thick, &store, FontStyle::Mincho);
        assert!(base.max_extra_blob > 22, "expected extra_blob > 22, got {}", base.max_extra_blob);
        let (_, fixed) = repair_blobs_128(&target, thick, base.clone(), &store, FontStyle::Mincho);
        assert!(
            fixed.max_extra_blob < base.max_extra_blob,
            "expected extra_blob drop: {} -> {}",
            base.max_extra_blob,
            fixed.max_extra_blob
        );
        assert_eq!(fixed.topology.errors(), 0);
    }

    #[test]
    fn wave3_repair_blobs_128_scales_outer_enclosure_frame() {
        let store = MemoryGlyphStore::new();
        let desired = parse_kage_doc(
            "1:12:13:26:26:26:174$1:2:2:26:26:174:26$1:22:23:174:26:174:174$1:2:2:26:174:174:174$1:0:0:26:100:174:100",
        )
        .unwrap();
        let small = parse_kage_doc(
            "1:12:13:28.5:28.5:28.5:171.5$1:2:2:28.5:28.5:171.5:28.5$1:22:23:171.5:28.5:171.5:171.5$1:2:2:28.5:171.5:171.5:171.5$1:0:0:28.5:100:171.5:100",
        )
        .unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w3_outer_scale", mask, ScriptHint::Kanji, 0.4, 2, false);
        let base = evaluate_kage(&target, &small, &store, FontStyle::Mincho);
        let (_, fixed) = repair_blobs_128(&target, small, base.clone(), &store, FontStyle::Mincho);
        assert_eq!(fixed.topology.errors(), 0);
        assert!(
            fixed.max_missing_blob < base.max_missing_blob || fixed.iou > base.iou + 0.01,
            "expected outer-frame improvement: mb {}->{}, iou {}->{}",
            base.max_missing_blob,
            fixed.max_missing_blob,
            base.iou,
            fixed.iou
        );
    }

    #[test]
    fn wave3_repair_blobs_128_aligns_low_iou_component_box() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "comp-right",
            "1:0:0:30:30:170:30$1:0:0:100:30:100:170$1:0:0:30:170:170:170",
        );
        let desired = parse_kage_doc("99:0:0:95:20:185:180:comp-right$1:0:0:35:30:35:170").unwrap();
        let shifted = parse_kage_doc("99:0:0:85:20:175:180:comp-right$1:0:0:35:30:35:170").unwrap();
        let mask = rasterize_doc_glyph(&desired, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w3_low_iou_comp", mask, ScriptHint::Kanji, 0.4, 0, false);
        let base = evaluate_kage(&target, &shifted, &store, FontStyle::Mincho);
        let (out, fixed) =
            repair_blobs_128(&target, shifted, base.clone(), &store, FontStyle::Mincho);
        assert_eq!(fixed.topology.errors(), 0);
        assert!(
            out.component_count() == 1 && fixed.iou > base.iou + 0.05,
            "expected component preserved & IoU gain: c={} iou {}->{}",
            out.component_count(),
            base.iou,
            fixed.iou
        );
    }
}

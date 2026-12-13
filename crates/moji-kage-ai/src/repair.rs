use crate::{QualityReport, evaluate_kage, optimizer::principal_axis, topology::differences};
use moji_glyph_io::TargetGlyph;
use moji_kage_engine::{FontStyle, StyleParams, rasterize_doc_glyph};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{
    KageEntry, KageGlyph, KageStroke, StrokeKind, parse_kage_doc, resolve_glyph,
};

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
    for _ in 0..3 {
        if quality.topology.errors() == 0 {
            break;
        }
        let rendered = rasterize_doc_glyph(&glyph, store, params, 128);
        let diff = differences(reference, &rendered);
        let mut best = None;
        let mut consider = |trial: KageGlyph| {
            let Ok(candidate) = parse_kage_doc(&trial.to_kage_string()) else {
                return;
            };
            let q = evaluate_kage(target, &candidate, store, style);
            let old = quality.topology;
            let new = q.topology;
            if new.errors() < old.errors()
                && new.missing_marks <= old.missing_marks
                && new.opened_counters <= old.opened_counters
                && new.new_counters <= old.new_counters
                && q.iou >= quality.iou
                && q.composite_score > quality.composite_score
                && best.as_ref().is_none_or(|(_, prev): &(_, QualityReport)| {
                    q.composite_score > prev.composite_score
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
            let (a, b) = principal_axis(&pts);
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
                }
            }
            edits.sort_by_key(|(gain, _)| std::cmp::Reverse(*gain));
            for (_, trial) in edits.into_iter().take(12) {
                consider(trial);
            }
        }
        let Some((next, q)) = best else { break };
        glyph = next;
        quality = q;
    }
    (glyph, quality)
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

fn counter_edits(
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
    params: StyleParams,
    residual: &[usize],
    extend: bool,
) -> Vec<(usize, KageGlyph)> {
    let expanded = resolve_glyph(glyph, store, 16);
    let mut edits = Vec::new();
    for (idx, entry) in glyph.entries.iter().enumerate() {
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
            for (gain, replacement) in stroke_edits(stroke, store, params, residual, extend) {
                let mut trial = glyph.clone();
                let mut entries = strokes.clone();
                if let Some(s) = replacement {
                    entries[sub] = s;
                } else {
                    entries.remove(sub);
                }
                trial
                    .entries
                    .splice(idx..=idx, entries.into_iter().map(KageEntry::Stroke));
                edits.push((gain, trial));
            }
        }
    }
    edits
}

/// Estimate local ink gain before paying for full-glyph rendering and comparison.
fn stroke_edits(
    stroke: &KageStroke,
    store: &dyn GlyphStore,
    params: StyleParams,
    residual: &[usize],
    extend: bool,
) -> Vec<(usize, Option<KageStroke>)> {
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
    if !extend {
        let covered = residual.iter().filter(|&&i| original[i] >= 0.4).count();
        if covered >= 3 {
            edits.push((covered, None));
        }
    }
    for end in [0, stroke.points.len() - 1] {
        let p = stroke.points[end];
        if !residual.iter().any(|&i| {
            (p.x * 0.64 - (i % 128) as f32).abs() < 16.0
                && (p.y * 0.64 - (i / 128) as f32).abs() < 16.0
        }) {
            continue;
        }
        let other = stroke.points[if end == 0 { 1 } else { end - 1 }];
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
                edits.push((gain, Some(next)));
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
}

//! Transfer a component observed in another character to a fitted draft.
//! Use measured ink bounds, including the original component's own padding.
use super::*;
use moji_glyph_io::TargetGlyph;

#[derive(Deserialize)]
pub(super) struct Transfer {
    // None replaces everything below the crown, Some(i) replaces one child.
    index: Option<usize>,
    // The control trial uses the same optimizer on the original parts.
    entry: Option<String>,
}

pub(super) fn bounds(ink: &[f32]) -> Option<[f32; 4]> {
    let (mut x, mut y, mut r, mut b) = (128, 128, 0, 0);
    for (k, &v) in ink.iter().enumerate() {
        if v >= 0.4 {
            x = x.min(k % 128);
            y = y.min(k / 128);
            r = r.max(k % 128 + 1);
            b = b.max(k / 128 + 1);
        }
    }
    (x < r && y < b).then_some([x, y, r, b].map(|v| v as f32 * 200. / 128.))
}

// Scale the component canvas, not just the ink, to preserve its side bearings.
pub(super) fn ink_axis(from: [f32; 2], to: [f32; 2]) -> Option<(f32, f32)> {
    if !(0. <= to[0] && to[0] < to[1] && to[1] <= 200. && from[0] < from[1]) {
        return None;
    }
    let scale = (to[1] - to[0]) / (from[1] - from[0]);
    let lo = to[0] - from[0] * scale;
    let hi = to[1] + (200. - from[1]) * scale;
    (lo >= -250. && hi <= 450.).then_some((lo, hi))
}

pub(super) fn mapped(lo: f32, hi: f32, from: [f32; 2], to: [f32; 2]) -> Option<(f32, f32)> {
    let scale = (to[1] - to[0]) / (from[1] - from[0]);
    if !(0.45..=2.5).contains(&scale) {
        return None;
    }
    let a = to[0] + (lo - from[0]) * scale;
    let b = to[0] + (hi - from[0]) * scale;
    (a >= -250. && b <= 450. && b > a).then_some((a, b))
}

pub(super) fn fit(
    job: &Transfer,
    prior: &str,
    target: &TargetGlyph,
    store: &MemoryGlyphStore,
) -> Option<Value> {
    let original = parse_kage_doc(prior).ok()?;
    if original.component_count() != original.entries.len() || original.entries.len() < 2 {
        return None;
    }
    let start = job.index.unwrap_or(1);
    let stop = if job.index.is_some() {
        start.checked_add(1)?
    } else {
        original.entries.len()
    };
    if start == 0 || stop > original.entries.len() {
        return None;
    }
    let source = KageGlyph {
        entries: original.entries[start..stop].to_vec(),
    };
    let render = |g: &KageGlyph| {
        rasterize_doc_glyph(g, store, StyleParams::for_style(FontStyle::Mincho), 128)
    };
    let expand = |g: &KageGlyph| {
        let e = expand_doc_glyph(g, store, 12);
        (!e.truncated_depth && e.missing_refs.is_empty() && !e.strokes.is_empty())
            .then_some(e.strokes.len())
    };
    let previous_count = expand(&source)?;
    let mut initial = original.clone();
    let (count, end) = if let Some(entry) = &job.entry {
        let mut transfer = parse_kage_doc(entry).ok()?;
        let count = expand(&transfer)?;
        let from = bounds(&render(&transfer))?;
        let to = bounds(&render(&source))?;
        let [KageEntry::Component(c)] = transfer.entries.as_mut_slice() else {
            return None;
        };
        (c.x1, c.x2) = mapped(c.x1, c.x2, [from[0], from[2]], [to[0], to[2]])?;
        (c.y1, c.y2) = mapped(c.y1, c.y2, [from[1], from[3]], [to[1], to[3]])?;
        initial.entries.splice(start..stop, transfer.entries);
        (count, start + 1)
    } else {
        (previous_count, stop)
    };
    let cfg = OptimizeConfig {
        global_align: false,
        optimize_strokes: false,
        optimize_ornaments: false,
        prune_redundant_strokes: false,
        ..Default::default()
    };
    let (adjusted, _) = optimize_kage(target, &initial, store, &cfg);
    // Retain the original placement of every other component.
    let mut aligned = initial.clone();
    aligned.entries[start..end].clone_from_slice(&adjusted.entries[start..end]);
    let reference = spacing::labels(&target.features_128.ink);
    let links = spacing::conflicts(&reference, &spacing::labels(&render(&original)));
    let assess = |g: &KageGlyph| {
        let kage = g.to_kage_string();
        let saved = parse_kage_doc(&kage).ok()?;
        let ink = render(&saved);
        let q = moji_kage_ai::evaluate_rendered_128(target, &ink, 0, saved.component_count());
        let next = spacing::conflicts(&reference, &spacing::labels(&ink));
        let subset = next.is_subset(&links) && next.len() < links.len();
        Some((q, kage, ink, subset))
    };
    let mut trials = vec![assess(&initial)?, assess(&aligned)?];
    let floor = trials.iter().map(|t| t.0.iou).fold(0., f32::max) - 0.06;
    let best = trials
        .drain(..)
        .filter(|t| t.0.iou >= floor)
        .min_by(|a, b| {
            (!a.3, errors(&a.0))
                .cmp(&(!b.3, errors(&b.0)))
                .then_with(|| b.0.iou.total_cmp(&a.0.iou))
        })?;
    Some(json!({"quality":best.0,"kage":best.1,
        "image":encode_ink_to_png_data_url(&best.2,128,[26,35,32]),
        "subset":best.3,"strokes":[previous_count,count]}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn padded_lower_part() {
        assert_eq!(
            mapped(0., 200., [80., 180.], [50., 180.]),
            Some((-54., 206.))
        );
        assert!(mapped(0., 200., [0., 0.], [50., 180.]).is_none());
        assert!(bounds(&vec![0.; 128 * 128]).is_none());
    }
}

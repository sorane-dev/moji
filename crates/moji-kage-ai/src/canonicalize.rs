//! Canonicalize raw KAGE strokes (orientation, collinear merges, ornament hygiene,
//! wild-cubic guards, and duplicate removal) and detect syntax pathologies.
use crate::{QualityReport, TriageStatus, evaluate_kage};
use moji_glyph_io::TargetGlyph;
use moji_kage_engine::FontStyle;
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{KageEntry, KageGlyph, KageStroke, Point, StrokeKind, parse_kage_doc};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct KagePathologies {
    pub degenerate_strokes: usize,
    pub backward_axis_strokes: usize,
    pub collinear_overlaps: usize,
    pub invalid_horiz_ornaments: usize,
    pub wild_cubics: usize,
}

impl KagePathologies {
    pub fn total(self) -> usize {
        self.degenerate_strokes
            + self.backward_axis_strokes
            + self.collinear_overlaps
            + self.invalid_horiz_ornaments
            + self.wild_cubics
    }
}

fn polyline_length(pts: &[Point]) -> f32 {
    pts.windows(2).map(|w| w[0].dist(w[1])).sum()
}

fn perp_dist_to_segment(p: Point, a: Point, b: Point) -> (f32, f32) {
    let abx = b.x - a.x;
    let aby = b.y - a.y;
    let len2 = abx * abx + aby * aby;
    if len2 <= 1e-4 {
        return (p.dist(a), 0.0);
    }
    let t = ((p.x - a.x) * abx + (p.y - a.y) * aby) / len2;
    let proj = Point::new(a.x + t.clamp(0.0, 1.0) * abx, a.y + t.clamp(0.0, 1.0) * aby);
    (p.dist(proj), t)
}

fn dist_to_stroke(p: Point, other: &KageStroke) -> f32 {
    other
        .points
        .windows(2)
        .map(|w| perp_dist_to_segment(p, w[0], w[1]).0)
        .fold(f32::INFINITY, f32::min)
}

fn stroke_sample_points(s: &KageStroke) -> Vec<Point> {
    let mut pts = Vec::new();
    match s.kind {
        StrokeKind::Straight if s.points.len() >= 2 => {
            let (a, b) = (s.points[0], s.points[1]);
            for k in 0..=4 {
                pts.push(a.lerp(b, k as f32 / 4.0));
            }
        }
        StrokeKind::Curve if s.points.len() >= 3 => {
            let (p0, p1, p2) = (s.points[0], s.points[1], s.points[2]);
            for k in 0..=4 {
                let t = k as f32 / 4.0;
                let omt = 1.0 - t;
                pts.push(Point::new(
                    omt * omt * p0.x + 2.0 * omt * t * p1.x + t * t * p2.x,
                    omt * omt * p0.y + 2.0 * omt * t * p1.y + t * t * p2.y,
                ));
            }
        }
        StrokeKind::Cubic if s.points.len() >= 4 => {
            let (p0, p1, p2, p3) = (s.points[0], s.points[1], s.points[2], s.points[3]);
            for k in 0..=4 {
                let t = k as f32 / 4.0;
                let omt = 1.0 - t;
                let b0 = omt * omt * omt;
                let b1 = 3.0 * omt * omt * t;
                let b2 = 3.0 * omt * t * t;
                let b3 = t * t * t;
                pts.push(Point::new(
                    b0 * p0.x + b1 * p1.x + b2 * p2.x + b3 * p3.x,
                    b0 * p0.y + b1 * p1.y + b2 * p2.y + b3 * p3.y,
                ));
            }
        }
        _ => {
            for w in s.points.windows(2) {
                pts.push(w[0]);
                pts.push(w[0].lerp(w[1], 0.5));
            }
            if let Some(&last) = s.points.last() {
                pts.push(last);
            }
        }
    }
    pts
}

pub fn is_valid_horiz_ornament(code: u32) -> bool {
    matches!(code, 0 | 2) || code >= 1000
}

fn sanitize_horiz_ornament(code: u32) -> u32 {
    match code {
        0 | 2 => code,
        c if c >= 1000 => c,
        12 | 22 | 32 | 13 | 23 => 2,
        _ => 0,
    }
}

pub fn count_kage_pathologies(glyph: &KageGlyph) -> KagePathologies {
    let mut out = KagePathologies::default();
    let mut h_segs: Vec<(f32, f32, f32)> = Vec::new();
    let mut v_segs: Vec<(f32, f32, f32)> = Vec::new();

    for entry in &glyph.entries {
        let KageEntry::Stroke(s) = entry else {
            continue;
        };
        if s.points.len() < 2 || polyline_length(&s.points) < 4.0 {
            out.degenerate_strokes += 1;
            continue;
        }
        let p0 = s.points[0];
        let p1 = *s.points.last().unwrap();
        let dx = p1.x - p0.x;
        let dy = p1.y - p0.y;
        match s.kind {
            StrokeKind::Straight => {
                if (dy.abs() <= 6.0 && dx < -8.0) || (dx.abs() <= 6.0 && dy < -8.0) {
                    out.backward_axis_strokes += 1;
                }
                if dy.abs() <= 6.0 && dx.abs() >= 8.0 {
                    if !is_valid_horiz_ornament(s.head) || !is_valid_horiz_ornament(s.tail) {
                        out.invalid_horiz_ornaments += 1;
                    }
                    h_segs.push((p0.x.min(p1.x), p0.x.max(p1.x), 0.5 * (p0.y + p1.y)));
                } else if dx.abs() <= 6.0 && dy.abs() >= 8.0 {
                    v_segs.push((p0.y.min(p1.y), p0.y.max(p1.y), 0.5 * (p0.x + p1.x)));
                }
            }
            StrokeKind::Cubic if s.points.len() >= 4 => {
                let min_x = p0.x.min(p1.x);
                let max_x = p0.x.max(p1.x);
                let min_y = p0.y.min(p1.y);
                let max_y = p0.y.max(p1.y);
                for &c in &s.points[1..3] {
                    if c.x < min_x - 35.0
                        || c.x > max_x + 35.0
                        || c.y < min_y - 35.0
                        || c.y > max_y + 35.0
                    {
                        out.wild_cubics += 1;
                        break;
                    }
                }
            }
            _ => {}
        }
    }

    for segs in [&mut h_segs, &mut v_segs] {
        segs.sort_by(|a, b| a.2.total_cmp(&b.2).then_with(|| a.0.total_cmp(&b.0)));
        for i in 0..segs.len() {
            for j in (i + 1)..segs.len() {
                if (segs[i].2 - segs[j].2).abs() > 4.0 {
                    break;
                }
                if segs[j].0 <= segs[i].1 + 8.0 && segs[i].0 <= segs[j].1 + 8.0 {
                    out.collinear_overlaps += 1;
                    break;
                }
            }
        }
    }
    out
}

fn canonicalize_stroke(mut s: KageStroke) -> Option<KageStroke> {
    if s.points.len() < 2 || polyline_length(&s.points) < 4.0 {
        return None;
    }
    if s.kind == StrokeKind::Curve && s.points.len() >= 3 {
        let p0 = s.points[0];
        let c = s.points[1];
        let p2 = s.points[2];
        let adx = (p2.x - p0.x).abs();
        let ady = (p2.y - p0.y).abs();
        let (d, t) = perp_dist_to_segment(c, p0, p2);
        if adx >= 18.0 && ady <= 5.0 && d <= 3.5 && (-0.15..=1.15).contains(&t) {
            s.kind = StrokeKind::Straight;
            s.points = vec![p0, p2];
        }
    }

    if s.kind == StrokeKind::Cubic && s.points.len() >= 4 {
        let p0 = s.points[0];
        let p3 = s.points[3];
        let chord = p0.dist(p3);
        let margin = (chord * 0.75).max(28.0);
        let x_lo = (p0.x.min(p3.x) - margin).max(0.0);
        let x_hi = (p0.x.max(p3.x) + margin).min(200.0);
        let y_lo = (p0.y.min(p3.y) - margin).max(0.0);
        let y_hi = (p0.y.max(p3.y) + margin).min(200.0);
        for c in &mut s.points[1..3] {
            c.x = c.x.clamp(x_lo, x_hi);
            c.y = c.y.clamp(y_lo, y_hi);
        }
    }

    if s.kind == StrokeKind::Straight && s.points.len() >= 2 {
        let mut p0 = s.points[0];
        let mut p1 = s.points[1];
        let adx = (p1.x - p0.x).abs();
        let ady = (p1.y - p0.y).abs();

        if ady <= 6.0 && adx >= 6.0 {
            if p1.x < p0.x {
                std::mem::swap(&mut p0, &mut p1);
                std::mem::swap(&mut s.head, &mut s.tail);
            }
            if ady <= 2.5 && adx >= 14.0 {
                let mid_y = 0.5 * (p0.y + p1.y);
                p0.y = mid_y;
                p1.y = mid_y;
            }
            if adx >= 10.0 && (p1.y - p0.y).abs() <= 8.0 {
                s.head = sanitize_horiz_ornament(s.head);
                s.tail = sanitize_horiz_ornament(s.tail);
            }
        } else if adx <= 6.0 && ady >= 6.0 {
            if p1.y < p0.y {
                std::mem::swap(&mut p0, &mut p1);
                std::mem::swap(&mut s.head, &mut s.tail);
            }
            if adx <= 2.0 && ady >= 16.0 {
                let mid_x = 0.5 * (p0.x + p1.x);
                p0.x = mid_x;
                p1.x = mid_x;
            }
        }
        s.points = vec![p0, p1];
    }

    Some(s)
}

fn try_merge_collinear_pair(a: &KageStroke, b: &KageStroke) -> Option<KageStroke> {
    if a.kind != StrokeKind::Straight
        || b.kind != StrokeKind::Straight
        || a.narrow != b.narrow
        || a.points.len() < 2
        || b.points.len() < 2
    {
        return None;
    }
    let (a0, a1) = (a.points[0], a.points[1]);
    let (b0, b1) = (b.points[0], b.points[1]);
    let (adx, ady) = (a1.x - a0.x, a1.y - a0.y);
    let (bdx, bdy) = (b1.x - b0.x, b1.y - b0.y);

    // Collinear horizontal bars (already oriented x0 <= x1)
    if ady.abs() <= 3.5 && bdy.abs() <= 3.5 && adx >= 6.0 && bdx >= 6.0 {
        let ay = 0.5 * (a0.y + a1.y);
        let by = 0.5 * (b0.y + b1.y);
        if (ay - by).abs() <= 3.5 {
            let gap = a0.x.max(b0.x) - a1.x.min(b1.x);
            if gap <= 5.0 {
                let y = (ay * adx + by * bdx) / (adx + bdx).max(1.0);
                let (x0, head) = if a0.x <= b0.x {
                    (a0.x, a.head)
                } else {
                    (b0.x, b.head)
                };
                let (x1, tail) = if a1.x >= b1.x {
                    (a1.x, a.tail)
                } else {
                    (b1.x, b.tail)
                };
                let mut merged = KageStroke::new(
                    StrokeKind::Straight,
                    sanitize_horiz_ornament(head),
                    sanitize_horiz_ornament(tail),
                    vec![Point::new(x0, y), Point::new(x1, y)],
                );
                merged.narrow = a.narrow;
                return Some(merged);
            }
        }
    }

    // Collinear vertical stems (already oriented y0 <= y1)
    if adx.abs() <= 3.5 && bdx.abs() <= 3.5 && ady >= 6.0 && bdy >= 6.0 {
        let ax = 0.5 * (a0.x + a1.x);
        let bx = 0.5 * (b0.x + b1.x);
        if (ax - bx).abs() <= 3.5 {
            let gap = a0.y.max(b0.y) - a1.y.min(b1.y);
            if gap <= 5.0 {
                let x = (ax * ady + bx * bdy) / (ady + bdy).max(1.0);
                let (y0, head) = if a0.y <= b0.y {
                    (a0.y, a.head)
                } else {
                    (b0.y, b.head)
                };
                let (y1, tail) = if a1.y >= b1.y {
                    (a1.y, a.tail)
                } else {
                    (b1.y, b.tail)
                };
                let mut merged = KageStroke::new(
                    StrokeKind::Straight,
                    head,
                    tail,
                    vec![Point::new(x, y0), Point::new(x, y1)],
                );
                merged.narrow = a.narrow;
                return Some(merged);
            }
        }
    }

    None
}

pub fn canonicalize_kage_glyph(glyph: &KageGlyph) -> KageGlyph {
    let mut entries = Vec::with_capacity(glyph.entries.len());
    for entry in &glyph.entries {
        match entry {
            KageEntry::Stroke(s) => {
                if let Some(canon) = canonicalize_stroke(s.clone()) {
                    entries.push(KageEntry::Stroke(canon));
                }
            }
            _ => entries.push(entry.clone()),
        }
    }

    // Iteratively merge collinear overlapping / split axis-aligned straight strokes
    loop {
        let mut merged_any = false;
        'outer: for i in 0..entries.len() {
            let KageEntry::Stroke(sa) = &entries[i] else {
                continue;
            };
            for j in (i + 1)..entries.len() {
                let KageEntry::Stroke(sb) = &entries[j] else {
                    continue;
                };
                if let Some(joined) = try_merge_collinear_pair(sa, sb) {
                    entries[i] = KageEntry::Stroke(joined);
                    entries.remove(j);
                    merged_any = true;
                    break 'outer;
                }
            }
        }
        if !merged_any {
            break;
        }
    }

    // Drop raw strokes completely covered by a longer raw stroke
    let mut keep = vec![true; entries.len()];
    let lengths: Vec<f32> = entries
        .iter()
        .map(|e| match e {
            KageEntry::Stroke(s) => polyline_length(&s.points),
            _ => 0.0,
        })
        .collect();
    for i in 0..entries.len() {
        let KageEntry::Stroke(si) = &entries[i] else {
            continue;
        };
        let samples = stroke_sample_points(si);
        for j in 0..entries.len() {
            if i == j || !keep[j] {
                continue;
            }
            let KageEntry::Stroke(sj) = &entries[j] else {
                continue;
            };
            if lengths[j] + 1e-3 < lengths[i] * 0.95
                || ((lengths[j] - lengths[i]).abs() < 1e-3 && j > i)
            {
                continue;
            }
            if samples.iter().all(|&pt| dist_to_stroke(pt, sj) <= 4.5) {
                keep[i] = false;
                break;
            }
        }
    }

    let kept_entries: Vec<KageEntry> = entries
        .into_iter()
        .zip(keep)
        .filter_map(|(e, k)| k.then_some(e))
        .collect();

    if kept_entries.is_empty() {
        glyph.clone()
    } else {
        KageGlyph {
            entries: kept_entries,
        }
    }
}

fn canonicalize_axis_and_ornaments(glyph: &KageGlyph) -> KageGlyph {
    let mut entries = Vec::with_capacity(glyph.entries.len());
    for entry in &glyph.entries {
        match entry {
            KageEntry::Stroke(orig) => {
                let mut s = orig.clone();
                if s.points.len() < 2 || polyline_length(&s.points) < 4.0 {
                    continue;
                }
                if s.kind == StrokeKind::Straight && s.points.len() >= 2 {
                    let mut p0 = s.points[0];
                    let mut p1 = s.points[1];
                    let adx = (p1.x - p0.x).abs();
                    let ady = (p1.y - p0.y).abs();
                    if ady <= 6.0 && adx >= 6.0 {
                        if p1.x < p0.x {
                            std::mem::swap(&mut p0, &mut p1);
                            std::mem::swap(&mut s.head, &mut s.tail);
                        }
                        if ady <= 2.5 && adx >= 14.0 {
                            let mid_y = 0.5 * (p0.y + p1.y);
                            p0.y = mid_y;
                            p1.y = mid_y;
                        }
                        if adx >= 10.0 && (p1.y - p0.y).abs() <= 8.0 {
                            s.head = sanitize_horiz_ornament(s.head);
                            s.tail = sanitize_horiz_ornament(s.tail);
                        }
                    } else if adx <= 6.0 && ady >= 6.0 {
                        if p1.y < p0.y {
                            std::mem::swap(&mut p0, &mut p1);
                            std::mem::swap(&mut s.head, &mut s.tail);
                        }
                        if adx <= 2.0 && ady >= 16.0 {
                            let mid_x = 0.5 * (p0.x + p1.x);
                            p0.x = mid_x;
                            p1.x = mid_x;
                        }
                    }
                    s.points = vec![p0, p1];
                }
                entries.push(KageEntry::Stroke(s));
            }
            _ => entries.push(entry.clone()),
        }
    }
    if entries.is_empty() {
        glyph.clone()
    } else {
        KageGlyph { entries }
    }
}

fn canonicalize_merges_and_dups(glyph: &KageGlyph) -> KageGlyph {
    let mut entries = Vec::with_capacity(glyph.entries.len());
    for entry in &glyph.entries {
        match entry {
            KageEntry::Stroke(orig) => {
                let mut s = orig.clone();
                if s.kind == StrokeKind::Curve && s.points.len() >= 3 {
                    let p0 = s.points[0];
                    let c = s.points[1];
                    let p2 = s.points[2];
                    let adx = (p2.x - p0.x).abs();
                    let ady = (p2.y - p0.y).abs();
                    let (d, t) = perp_dist_to_segment(c, p0, p2);
                    if adx >= 18.0 && ady <= 5.0 && d <= 3.5 && (-0.15..=1.15).contains(&t) {
                        s.kind = StrokeKind::Straight;
                        s.points = vec![p0, p2];
                        if p2.x < p0.x {
                            s.points = vec![p2, p0];
                            std::mem::swap(&mut s.head, &mut s.tail);
                        }
                        s.head = sanitize_horiz_ornament(s.head);
                        s.tail = sanitize_horiz_ornament(s.tail);
                    }
                }
                entries.push(KageEntry::Stroke(s));
            }
            _ => entries.push(entry.clone()),
        }
    }

    loop {
        let mut merged_any = false;
        'outer: for i in 0..entries.len() {
            let KageEntry::Stroke(sa) = &entries[i] else {
                continue;
            };
            for j in (i + 1)..entries.len() {
                let KageEntry::Stroke(sb) = &entries[j] else {
                    continue;
                };
                if let Some(joined) = try_merge_collinear_pair(sa, sb) {
                    entries[i] = KageEntry::Stroke(joined);
                    entries.remove(j);
                    merged_any = true;
                    break 'outer;
                }
            }
        }
        if !merged_any {
            break;
        }
    }

    let mut keep = vec![true; entries.len()];
    let lengths: Vec<f32> = entries
        .iter()
        .map(|e| match e {
            KageEntry::Stroke(s) => polyline_length(&s.points),
            _ => 0.0,
        })
        .collect();
    for i in 0..entries.len() {
        let KageEntry::Stroke(si) = &entries[i] else {
            continue;
        };
        let samples = stroke_sample_points(si);
        for j in 0..entries.len() {
            if i == j || !keep[j] {
                continue;
            }
            let KageEntry::Stroke(sj) = &entries[j] else {
                continue;
            };
            if lengths[j] + 1e-3 < lengths[i] * 0.95
                || ((lengths[j] - lengths[i]).abs() < 1e-3 && j > i)
            {
                continue;
            }
            if samples.iter().all(|&pt| dist_to_stroke(pt, sj) <= 4.5) {
                keep[i] = false;
                break;
            }
        }
    }

    let kept_entries: Vec<KageEntry> = entries
        .into_iter()
        .zip(keep)
        .filter_map(|(e, k)| k.then_some(e))
        .collect();
    if kept_entries.is_empty() {
        glyph.clone()
    } else {
        KageGlyph {
            entries: kept_entries,
        }
    }
}

fn canonicalize_wild_cubics(glyph: &KageGlyph) -> KageGlyph {
    let entries = glyph
        .entries
        .iter()
        .map(|entry| match entry {
            KageEntry::Stroke(orig) if orig.kind == StrokeKind::Cubic && orig.points.len() >= 4 => {
                let mut s = orig.clone();
                let p0 = s.points[0];
                let p3 = s.points[3];
                let chord = p0.dist(p3);
                let margin = (chord * 0.75).max(28.0);
                let x_lo = (p0.x.min(p3.x) - margin).max(0.0);
                let x_hi = (p0.x.max(p3.x) + margin).min(200.0);
                let y_lo = (p0.y.min(p3.y) - margin).max(0.0);
                let y_hi = (p0.y.max(p3.y) + margin).min(200.0);
                for c in &mut s.points[1..3] {
                    c.x = c.x.clamp(x_lo, x_hi);
                    c.y = c.y.clamp(y_lo, y_hi);
                }
                KageEntry::Stroke(s)
            }
            _ => entry.clone(),
        })
        .collect();
    KageGlyph { entries }
}

pub fn canonicalize_if_acceptable(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = evaluate_kage(target, &cur_glyph, store, style);
    if cur_glyph.entries.is_empty() {
        return (cur_glyph, cur_rep);
    }

    for stage in [
        canonicalize_axis_and_ornaments,
        canonicalize_merges_and_dups,
        canonicalize_wild_cubics,
    ] {
        let staged = stage(&cur_glyph);
        if staged == cur_glyph {
            continue;
        }
        let Ok(parsed) = parse_kage_doc(&staged.to_kage_string()) else {
            continue;
        };
        let stage_rep = evaluate_kage(target, &parsed, store, style);
        let no_demotion = !matches!(
            (cur_rep.status, stage_rep.status),
            (
                TriageStatus::HighConfidence,
                TriageStatus::NeedsReview | TriageStatus::Abstain
            ) | (TriageStatus::NeedsReview, TriageStatus::Abstain)
        );
        let old_p = count_kage_pathologies(&cur_glyph).total();
        let new_p = count_kage_pathologies(&parsed).total();
        let clean_gain = new_p < old_p || parsed.entries.len() < cur_glyph.entries.len();
        let topo_ok = stage_rep.topology.errors() <= cur_rep.topology.errors()
            && stage_rep.topology.missing_marks <= cur_rep.topology.missing_marks
            && stage_rep.topology.opened_counters <= cur_rep.topology.opened_counters
            && stage_rep.topology.new_counters <= cur_rep.topology.new_counters;
        let iou_slack = if new_p < old_p { 0.006 } else { 0.004 };
        let iou_ok = stage_rep.iou >= cur_rep.iou - iou_slack
            || (stage_rep.topology.errors() < cur_rep.topology.errors()
                && stage_rep.iou >= cur_rep.iou - 0.008);
        if no_demotion
            && topo_ok
            && iou_ok
            && (clean_gain || stage_rep.composite_score >= cur_rep.composite_score)
        {
            cur_glyph = parsed;
            cur_rep = stage_rep;
        }
    }

    (cur_glyph, cur_rep)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::{ScriptHint, build_target_glyph};
    use moji_kage_engine::{StyleParams, rasterize_doc_glyph};
    use moji_kage_format::MemoryGlyphStore;

    #[test]
    fn canonicalize_fixes_backward_collinear_horiz_ornaments_and_subsumed_dups() {
        let raw = "2:0:0:40:60:100:60.5:160:60$\
                   1:12:4:150:100:40:100.8$\
                   1:2:0:146:101:180:100.5$\
                   1:0:0:90:100:130:100.2$\
                   1:0:0:120:140:120.2:140.4";
        let glyph = parse_kage_doc(raw).unwrap();
        let p0 = count_kage_pathologies(&glyph);
        assert!(p0.total() >= 3);

        let canon = canonicalize_kage_glyph(&glyph);
        let p1 = count_kage_pathologies(&canon);
        assert_eq!(
            p1.total(),
            0,
            "remaining pathologies: {p1:?} in {}",
            canon.to_kage_string()
        );
        assert_eq!(
            canon.entries.len(),
            2,
            "expected 1 flattened curve + 1 merged horiz: {}",
            canon.to_kage_string()
        );
    }

    #[test]
    fn staged_canonicalize_cleans_safe_axis_even_when_wild_cubic_is_skipped() {
        let store = MemoryGlyphStore::new();
        let clean_target_glyph =
            parse_kage_doc("1:2:0:40:60:160:60$6:0:7:70:90:100:190:140:190:130:90").unwrap();
        let ink = rasterize_doc_glyph(&clean_target_glyph, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("staged", ink, ScriptHint::Kanji, 0.5, 1, false);
        let dirty =
            parse_kage_doc("1:12:4:160:60:40:60$6:0:7:70:90:100:190:140:190:130:90").unwrap();
        let (out, q) = canonicalize_if_acceptable(&target, &dirty, &store, FontStyle::Mincho);
        assert!(q.iou > 0.85, "iou={}", q.iou);
        let p = count_kage_pathologies(&out);
        assert_eq!(p.backward_axis_strokes, 0);
        assert_eq!(p.invalid_horiz_ornaments, 0);
        assert_eq!(p.wild_cubics, 1);
    }
}

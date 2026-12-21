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
        let dx = p1.x - p0.x;
        let dy = p1.y - p0.y;
        let adx = dx.abs();
        let ady = dy.abs();
        let chord = adx.hypot(ady);

        // Full orientation normalization: shallow backward or upward vertical straight strokes.
        if (dx < -8.0 && ady < adx * 0.7) || (adx <= 6.0 && dy < -8.0) {
            std::mem::swap(&mut p0, &mut p1);
            std::mem::swap(&mut s.head, &mut s.tail);
        }

        let adx = (p1.x - p0.x).abs();
        let ady = (p1.y - p0.y).abs();
        if ady <= 6.0 && adx >= 6.0 {
            if p1.x < p0.x {
                std::mem::swap(&mut p0, &mut p1);
                std::mem::swap(&mut s.head, &mut s.tail);
            }
            let ang_deg = ady.atan2(adx).to_degrees();
            if (ady <= 2.5 && adx >= 14.0) || (chord >= 25.0 && (ang_deg <= 4.5 || ady <= 4.0)) {
                let mid_y = 0.5 * (p0.y + p1.y);
                p0.y = mid_y;
                p1.y = mid_y;
            }
            if adx >= 10.0 && (p1.y - p0.y).abs() <= 6.0 {
                s.head = sanitize_horiz_ornament(s.head);
                s.tail = sanitize_horiz_ornament(s.tail);
            }
        } else if adx <= 6.0 && ady >= 6.0 {
            if p1.y < p0.y {
                std::mem::swap(&mut p0, &mut p1);
                std::mem::swap(&mut s.head, &mut s.tail);
            }
            let ang_deg = adx.atan2(ady).to_degrees();
            if (adx <= 2.0 && ady >= 16.0) || (chord >= 25.0 && (ang_deg <= 4.5 || adx <= 4.0)) {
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
                    let dx = p1.x - p0.x;
                    let dy = p1.y - p0.y;
                    let adx = dx.abs();
                    let ady = dy.abs();
                    let chord = adx.hypot(ady);
                    if (dx < -8.0 && ady < adx * 0.7) || (adx <= 6.0 && dy < -8.0) {
                        std::mem::swap(&mut p0, &mut p1);
                        std::mem::swap(&mut s.head, &mut s.tail);
                    }
                    let adx = (p1.x - p0.x).abs();
                    let ady = (p1.y - p0.y).abs();
                    if ady <= 6.0 && adx >= 6.0 {
                        if p1.x < p0.x {
                            std::mem::swap(&mut p0, &mut p1);
                            std::mem::swap(&mut s.head, &mut s.tail);
                        }
                        let ang_deg = ady.atan2(adx).to_degrees();
                        if (ady <= 2.5 && adx >= 14.0)
                            || (chord >= 25.0 && (ang_deg <= 4.5 || ady <= 4.0))
                        {
                            let mid_y = 0.5 * (p0.y + p1.y);
                            p0.y = mid_y;
                            p1.y = mid_y;
                        }
                        if adx >= 10.0 && (p1.y - p0.y).abs() <= 6.0 {
                            s.head = sanitize_horiz_ornament(s.head);
                            s.tail = sanitize_horiz_ornament(s.tail);
                        }
                    } else if adx <= 6.0 && ady >= 6.0 {
                        if p1.y < p0.y {
                            std::mem::swap(&mut p0, &mut p1);
                            std::mem::swap(&mut s.head, &mut s.tail);
                        }
                        let ang_deg = adx.atan2(ady).to_degrees();
                        if (adx <= 2.0 && ady >= 16.0)
                            || (chord >= 25.0 && (ang_deg <= 4.5 || adx <= 4.0))
                        {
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
                let margin = 33.0f32;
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

fn unwrap_single_component_entry(
    glyph: &KageGlyph,
    entry_idx: usize,
    store: &dyn GlyphStore,
) -> Option<KageGlyph> {
    if !matches!(glyph.entries.get(entry_idx), Some(KageEntry::Component(_))) {
        return None;
    }
    let single = KageGlyph {
        entries: vec![glyph.entries[entry_idx].clone()],
    };
    let expanded = moji_kage_format::doc::expand_doc_glyph(&single, store, 12);
    if expanded.truncated_depth
        || !expanded.missing_refs.is_empty()
        || expanded.strokes.is_empty()
        || expanded.strokes.len() > 20
    {
        return None;
    }
    if glyph.entries.len() - 1 + expanded.strokes.len() > 96 {
        return None;
    }
    let mut out = glyph.clone();
    out.entries.splice(
        entry_idx..=entry_idx,
        expanded
            .strokes
            .iter()
            .map(|s| KageEntry::Stroke(KageStroke::from_expanded_stroke(s))),
    );
    Some(out)
}

fn check_turn_vec(d: kurbo::Vec2, acute: &mut usize, prev: &mut Option<kurbo::Vec2>) {
    let len = d.hypot();
    if len < 1e-4 {
        return;
    }
    let u = d / len;
    if let Some(p) = *prev
        && p.dot(u) < -0.92
    {
        *acute += 1;
    }
    *prev = Some(u);
}

/// WASM-safe Gothic outline check returning `(acute_reversals, is_valid_nonempty)`.
pub fn gothic_acute_and_valid(glyph: &KageGlyph, store: &dyn GlyphStore) -> (usize, bool) {
    gothic_acute_and_valid_with_params(glyph, store, moji_kage_engine::StyleParams::gothic())
}

/// Parameterized Gothic outline check returning `(acute_reversals, is_valid_nonempty)`.
pub fn gothic_acute_and_valid_with_params(
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
    gothic_params: moji_kage_engine::StyleParams,
) -> (usize, bool) {
    let expanded = moji_kage_format::doc::expand_doc_glyph(glyph, store, 12);
    let opts = moji_kage_engine::GothicRenderOptions {
        params: gothic_params.gothic,
        remove_overlaps: false,
        max_depth: 12,
    };
    match moji_kage_engine::render_gothic_strokes(&expanded.strokes, &opts) {
        Ok(path) => {
            let mut acute = 0usize;
            let mut cur = kurbo::Point::ZERO;
            let mut start = kurbo::Point::ZERO;
            let mut prev: Option<kurbo::Vec2> = None;
            for el in path.elements() {
                match *el {
                    kurbo::PathEl::MoveTo(p) => {
                        cur = p;
                        start = p;
                        prev = None;
                    }
                    kurbo::PathEl::LineTo(p) => {
                        check_turn_vec(p - cur, &mut acute, &mut prev);
                        cur = p;
                    }
                    kurbo::PathEl::QuadTo(p1, p2) => {
                        check_turn_vec(p1 - cur, &mut acute, &mut prev);
                        check_turn_vec(p2 - p1, &mut acute, &mut prev);
                        cur = p2;
                    }
                    kurbo::PathEl::CurveTo(p1, p2, p3) => {
                        check_turn_vec(p1 - cur, &mut acute, &mut prev);
                        check_turn_vec(p3 - p2, &mut acute, &mut prev);
                        cur = p3;
                    }
                    kurbo::PathEl::ClosePath => {
                        if (cur - start).hypot() > 1e-4 {
                            check_turn_vec(start - cur, &mut acute, &mut prev);
                        }
                        cur = start;
                        prev = None;
                    }
                }
            }
            (acute, !path.elements().is_empty())
        }
        Err(_) => (0, false),
    }
}

fn canonicalize_connected_ornaments(glyph: &KageGlyph, store: &dyn GlyphStore) -> KageGlyph {
    let mut out = glyph.clone();
    let mut raw_strokes: Vec<(usize, KageStroke)> = out
        .entries
        .iter()
        .enumerate()
        .filter_map(|(i, e)| match e {
            KageEntry::Stroke(s) => Some((i, s.clone())),
            _ => None,
        })
        .collect();
    if !raw_strokes.is_empty() {
        let mut only_strokes: Vec<KageStroke> =
            raw_strokes.iter().map(|(_, s)| s.clone()).collect();
        crate::skeleton_trace::refine_connected_endpoints(&mut only_strokes);
        for ((entry_idx, _), updated) in raw_strokes.drain(..).zip(only_strokes) {
            out.entries[entry_idx] = KageEntry::Stroke(updated);
        }
    }

    // Use expanded naturalness report to fix raw strokes flagged against 99: components too,
    // without ever mutating shared component definitions.
    let expanded = moji_kage_format::doc::expand_doc_glyph(&out, store, 12);
    let nat = moji_kage_format::analyze_kage_doc(&out, store);
    for d in nat.defects {
        let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
            continue;
        };
        let Some(KageEntry::Stroke(s)) = out.entries.get_mut(entry_idx) else {
            continue;
        };
        match d.kind {
            moji_kage_format::DefectKind::InteriorUroko
            | moji_kage_format::DefectKind::SplitBarUroko
                if s.kind == StrokeKind::Straight && s.points.len() >= 2 =>
            {
                if s.points[0].x <= s.points[1].x {
                    s.tail = 2;
                } else {
                    s.head = 2;
                }
            }
            moji_kage_format::DefectKind::UnconnectedVertTop
                if s.kind == StrokeKind::Straight && s.points.len() >= 2 =>
            {
                if s.points[0].y <= s.points[1].y {
                    s.head = 2;
                } else {
                    s.tail = 2;
                }
            }
            _ => {}
        }
    }
    out
}

fn canonicalize_integer_coords(glyph: &KageGlyph) -> KageGlyph {
    let entries = glyph
        .entries
        .iter()
        .map(|entry| match entry {
            KageEntry::Stroke(orig) => {
                let mut s = orig.clone();
                for p in &mut s.points {
                    p.x = p.x.round();
                    p.y = p.y.round();
                }
                KageEntry::Stroke(s)
            }
            _ => entry.clone(),
        })
        .collect();
    KageGlyph { entries }
}

fn gothic_counter_count(glyph: &KageGlyph, store: &dyn GlyphStore) -> (usize, bool) {
    let mask = moji_kage_engine::rasterize_doc_glyph(
        glyph,
        store,
        moji_kage_engine::StyleParams::for_style(FontStyle::Gothic),
        128,
    );
    let bin: Vec<u8> = mask
        .iter()
        .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
        .collect();
    let (cnt, _) = crate::cross_style_repair::count_enclosed_counters_128(&bin);
    let (_, valid) = gothic_acute_and_valid(glyph, store);
    (cnt, valid)
}

fn expanded_stroke_points(stroke: &moji_kage_format::ExpandedStroke) -> Vec<Point> {
    let mut pts = Vec::new();
    for p in stroke.all_points() {
        pts.push(Point::new(p.x as f32, p.y as f32));
    }
    pts
}

fn min_dist_to_polyline(p: Point, poly: &[Point]) -> f32 {
    if poly.len() == 1 {
        return p.dist(poly[0]);
    }
    poly.windows(2)
        .map(|w| perp_dist_to_segment(p, w[0], w[1]).0)
        .fold(f32::INFINITY, f32::min)
}

fn try_absorb_patch_into_host(
    glyph: &KageGlyph,
    patch_idx: usize,
    patch: &KageStroke,
) -> Vec<KageGlyph> {
    let mut trials = Vec::new();
    if patch.points.len() < 2 {
        return trials;
    }
    let p_a = patch.points[0];
    let p_b = *patch.points.last().unwrap();
    let patch_pts = [p_a, p_b];

    for (j, entry) in glyph.entries.iter().enumerate() {
        if j == patch_idx {
            continue;
        }
        let KageEntry::Stroke(host) = entry else {
            continue;
        };
        if !matches!(host.kind, StrokeKind::Straight | StrokeKind::Curve) || host.points.len() < 2 {
            continue;
        }
        let h_start = host.points[0];
        let h_end = *host.points.last().unwrap();
        let mut best: Option<(f32, bool, Point)> = None;
        for &pp in &patch_pts {
            let d_s = pp.dist(h_start);
            let d_e = pp.dist(h_end);
            let (d, move_start) = if d_s <= d_e { (d_s, true) } else { (d_e, false) };
            if (0.5..=14.0).contains(&d) && best.is_none_or(|b| d < b.0) {
                // Only extend outward along the patch, moving away from host interior.
                let inner = if move_start { h_end } else { h_start };
                let cur_ep = if move_start { h_start } else { h_end };
                if pp.dist(inner) > cur_ep.dist(inner) + 0.3 {
                    best = Some((d, move_start, pp));
                }
            }
        }
        if let Some((_, move_start, new_ep)) = best {
            let mut updated = host.clone();
            if move_start {
                updated.points[0] = new_ep;
            } else {
                let last = updated.points.len() - 1;
                updated.points[last] = new_ep;
            }
            if updated.kind == StrokeKind::Straight {
                let dx = updated.points[1].x - updated.points[0].x;
                let dy = updated.points[1].y - updated.points[0].y;
                if dy.abs() <= 4.0 && dx >= 10.0 {
                    let mid_y = 0.5 * (updated.points[0].y + updated.points[1].y);
                    updated.points[0].y = mid_y;
                    updated.points[1].y = mid_y;
                } else if dx.abs() <= 4.0 && dy >= 10.0 {
                    let mid_x = 0.5 * (updated.points[0].x + updated.points[1].x);
                    updated.points[0].x = mid_x;
                    updated.points[1].x = mid_x;
                }
            }
            let mut trial = glyph.clone();
            trial.entries[j] = KageEntry::Stroke(updated);
            trial.entries.remove(patch_idx);
            trials.push(trial);
        }
    }
    trials.truncate(6);
    trials
}

fn try_trim_raw_straight_from_comp(
    glyph: &KageGlyph,
    entry_idx: usize,
    comp_poly: &[Point],
) -> Vec<KageGlyph> {
    let mut trials = Vec::new();
    let Some(KageEntry::Stroke(orig)) = glyph.entries.get(entry_idx) else {
        return trials;
    };
    if orig.kind != StrokeKind::Straight || orig.points.len() < 2 {
        return trials;
    }
    let p0 = orig.points[0];
    let p1 = orig.points[1];
    let len = p0.dist(p1);
    if len < 28.0 {
        return trials;
    }
    let d0 = min_dist_to_polyline(p0, comp_poly);
    let d1 = min_dist_to_polyline(p1, comp_poly);
    let mut new_p0 = p0;
    let mut new_p1 = p1;
    let mut changed = false;

    if d0 <= 6.5 {
        let mut step = 0.0f32;
        while step < len - 10.0 {
            let cand = p0.lerp(p1, step / len);
            if min_dist_to_polyline(cand, comp_poly) >= 7.0 {
                new_p0 = cand;
                changed = step > 0.5;
                break;
            }
            step += 1.0;
        }
    }
    if d1 <= 6.5 {
        let mut step = 0.0f32;
        while step < len - 10.0 {
            let cand = p1.lerp(p0, step / len);
            if min_dist_to_polyline(cand, comp_poly) >= 7.0 {
                new_p1 = cand;
                changed |= step > 0.5;
                break;
            }
            step += 1.0;
        }
    }
    if changed && new_p0.dist(new_p1) >= 10.0 {
        let mut updated = orig.clone();
        updated.points[0] = new_p0;
        updated.points[1] = new_p1;
        let mut trial = glyph.clone();
        trial.entries[entry_idx] = KageEntry::Stroke(updated);
        trials.push(trial);
    }
    trials
}

fn prune_p0_patch_strokes(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    prune_p0_patch_strokes_inner(target, glyph, rep, store, style, false)
}

fn prune_p0_patch_strokes_inner(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
    relaxed_topo: bool,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    let orig_topo = cur_rep.topology.errors();
    let ref_bin: Vec<u8> = target
        .features_128
        .ink
        .iter()
        .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
        .collect();
    let (ref_gc, _) = crate::cross_style_repair::count_enclosed_counters_128(&ref_bin);
    let mut cur_gothic = if style == FontStyle::Mincho {
        Some(gothic_counter_count(&cur_glyph, store))
    } else {
        None
    };

    for _round in 0..16 {
        if cur_glyph.entries.len() <= 1 || cur_rep.naturalness.p0_count == 0 {
            break;
        }
        let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
        let mut cands: Vec<(u8, usize)> = Vec::new();
        let mut comp_polys_for_raw: std::collections::HashMap<usize, Vec<Vec<Point>>> =
            std::collections::HashMap::new();
        let mut push_cand = |prio: u8, idx: usize| {
            if let Some(slot) = cands.iter_mut().find(|(_, i)| *i == idx) {
                if prio < slot.0 {
                    slot.0 = prio;
                }
            } else {
                cands.push((prio, idx));
            }
        };

        for d in &nat.defects {
            let prio = match d.kind {
                moji_kage_format::DefectKind::BuriedPatchStroke => 0u8,
                moji_kage_format::DefectKind::MicroPatch => 1u8,
                moji_kage_format::DefectKind::HairpinOrLoop => 2u8,
                _ => continue,
            };
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            match cur_glyph.entries.get(entry_idx) {
                Some(KageEntry::Stroke(_)) => {
                    push_cand(prio, entry_idx);
                }
                Some(KageEntry::Component(_))
                    if d.kind == moji_kage_format::DefectKind::BuriedPatchStroke =>
                {
                    // Check if a raw top-level stroke overlaps the buried component stroke.
                    if let Some(exp_s) = expanded.strokes.get(d.stroke_index) {
                        let comp_poly = expanded_stroke_points(exp_s);
                        if !comp_poly.is_empty() {
                            for (j, entry) in cur_glyph.entries.iter().enumerate() {
                                if let KageEntry::Stroke(rs) = entry
                                    && polyline_length(&rs.points) < 120.0
                                    && rs.points.len() >= 2
                                {
                                    let p0 = rs.points[0];
                                    let pm = rs.points[rs.points.len() / 2];
                                    let p1 = *rs.points.last().unwrap();
                                    let hit = min_dist_to_polyline(p0, &comp_poly) <= 6.5
                                        || min_dist_to_polyline(pm, &comp_poly) <= 6.5
                                        || min_dist_to_polyline(p1, &comp_poly) <= 6.5;
                                    if hit {
                                        push_cand(0, j);
                                        comp_polys_for_raw
                                            .entry(j)
                                            .or_default()
                                            .push(comp_poly.clone());
                                    }
                                }
                            }
                        }
                    }
                    // Also consider pruning the component itself if it expands to a single tiny dot (< 25u).
                    let comp_strokes: Vec<usize> = expanded
                        .source_entry_indices
                        .iter()
                        .enumerate()
                        .filter_map(|(si, &ei)| (ei == entry_idx).then_some(si))
                        .collect();
                    if comp_strokes.len() == 1
                        && let Some(exp_s) = expanded.strokes.get(comp_strokes[0])
                        && polyline_length(&expanded_stroke_points(exp_s)) < 25.0
                    {
                        push_cand(3, entry_idx);
                    }
                }
                _ => {}
            }
        }
        cands.sort_by_key(|&(p, idx)| (p, std::cmp::Reverse(idx)));

        let mut removed_any = false;
        for (prio, entry_idx) in cands {
            if cur_glyph.entries.len() <= 1 {
                break;
            }
            let is_comp = matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Component(_)));
            let iou_slack = if relaxed_topo {
                0.045
            } else if is_comp {
                0.015
            } else {
                0.032
            };
            let tile_limit = if relaxed_topo {
                (cur_rep.local_worst_tile_err + 0.14).max(0.42)
            } else {
                (cur_rep.local_worst_tile_err + 0.08).max(0.35)
            };
            let mut trial = cur_glyph.clone();
            trial.entries.remove(entry_idx);
            let mut trials: Vec<KageGlyph> = Vec::new();
            if prio == 0
                && let Some(polys) = comp_polys_for_raw.get(&entry_idx)
            {
                for cp in polys {
                    trials.extend(try_trim_raw_straight_from_comp(
                        &cur_glyph, entry_idx, cp,
                    ));
                }
            }
            trials.push(trial);

            if prio == 0
                && let Some(KageEntry::Stroke(patch)) = cur_glyph.entries.get(entry_idx)
            {
                trials.extend(try_absorb_patch_into_host(&cur_glyph, entry_idx, patch));
            }

            for cand_trial in trials {
                let Ok(parsed) = parse_kage_doc(&cand_trial.to_kage_string()) else {
                    continue;
                };
                let cand_rep = evaluate_kage(target, &parsed, store, style);
                if cand_rep.naturalness.p0_count >= cur_rep.naturalness.p0_count {
                    continue;
                }
                let topo_ok = if relaxed_topo {
                    cand_rep.topology.errors() <= orig_topo + 2
                } else {
                    cand_rep.topology.errors() <= cur_rep.topology.errors()
                        && cand_rep.topology.missing_marks <= cur_rep.topology.missing_marks
                        && cand_rep.topology.opened_counters <= cur_rep.topology.opened_counters
                        && cand_rep.topology.new_counters <= cur_rep.topology.new_counters
                };
                if !topo_ok {
                    continue;
                }
                if cand_rep.iou + iou_slack < cur_rep.iou
                    || cand_rep.local_worst_tile_err > tile_limit
                {
                    continue;
                }
                if let Some((cur_gc, _)) = cur_gothic {
                    let (cand_gc, cand_valid) = gothic_counter_count(&parsed, store);
                    if !cand_valid
                        || (!relaxed_topo
                            && ((cur_gc > 0 && cand_gc == 0)
                                || cand_gc.min(ref_gc) < cur_gc.min(ref_gc)))
                    {
                        continue;
                    }
                    cur_gothic = Some((cand_gc, cand_valid));
                }
                cur_glyph = parsed;
                cur_rep = cand_rep;
                removed_any = true;
                break;
            }
            if removed_any {
                break;
            }
        }
        if !removed_any {
            break;
        }
    }

    (cur_glyph, cur_rep)
}

fn unfold_hairpin_stroke(orig: &KageStroke) -> Vec<KageStroke> {
    let mut trials = Vec::new();
    if orig.points.len() < 3 {
        return trials;
    }
    let p0 = orig.points[0];
    let p_last = *orig.points.last().unwrap();
    let chord = p0.dist(p_last);

    // Special 3-point Bend handling: direct Bend->Curve and folded-leg replacement without chord cap.
    if orig.kind == StrokeKind::Bend && orig.points.len() == 3 {
        let p1 = orig.points[1];
        let p2 = orig.points[2];
        let l1 = p0.dist(p1);
        let l2 = p1.dist(p2);
        let plen = l1 + l2;
        if plen >= 16.0 && chord / plen >= 0.36 {
            trials.push(orient_curve_if_needed(KageStroke::new(
                StrokeKind::Curve,
                orig.head,
                orig.tail,
                vec![p0, p1, p2],
            )));
        }
        if l1 > 1.0 && l2 > 1.0 {
            let (v1x, v1y) = (p1.x - p0.x, p1.y - p0.y);
            let (v2x, v2y) = (p2.x - p1.x, p2.y - p1.y);
            let cos_a = (v1x * v2x + v1y * v2y) / (l1 * l2);
            if cos_a < -0.55 {
                let (la, lb, l_head, l_tail, leg_len) = if l1 >= l2 {
                    (p0, p1, orig.head, 0, l1)
                } else {
                    (p1, p2, 0, orig.tail, l2)
                };
                if leg_len >= 10.0 {
                    trials.push(orient_straight_if_needed(la, lb, l_head, l_tail));
                    trials.push(orient_straight_if_needed(la, lb, orig.head, orig.tail));
                }
                let mut best_pair = (p0, p2);
                let mut best_d = chord;
                for (a, b) in [(p0, p1), (p1, p2)] {
                    let d = a.dist(b);
                    if d > best_d {
                        best_d = d;
                        best_pair = (a, b);
                    }
                }
                let same_as_leg = (best_pair.0.dist(la) < 1e-3 && best_pair.1.dist(lb) < 1e-3)
                    || (best_pair.0.dist(lb) < 1e-3 && best_pair.1.dist(la) < 1e-3);
                if best_d >= 10.0 && !same_as_leg {
                    trials.push(orient_straight_if_needed(
                        best_pair.0,
                        best_pair.1,
                        orig.head,
                        orig.tail,
                    ));
                }
            }
        }
    }

    // Trial A: pull intermediate control point(s) toward the chord.
    if orig.points.len() == 3 {
        let mid = p0.lerp(p_last, 0.5);
        if orig.kind == StrokeKind::Bend {
            for alpha in [0.5f32, 0.75, 1.0] {
                let ctrl = orig.points[1].lerp(mid, alpha);
                let l1 = p0.dist(ctrl);
                let l2 = ctrl.dist(p_last);
                let plen = l1 + l2;
                let chord_ok = plen <= 1e-3 || chord / plen >= 0.72;
                if !chord_ok {
                    continue;
                }
                let cos_ok = if l1 > 1e-3 && l2 > 1e-3 {
                    let v1x = p0.x - ctrl.x;
                    let v1y = p0.y - ctrl.y;
                    let v2x = p_last.x - ctrl.x;
                    let v2y = p_last.y - ctrl.y;
                    (v1x * v2x + v1y * v2y) / (l1 * l2) <= 0.60
                } else {
                    false
                };
                if cos_ok && plen >= 20.0 {
                    let mut unfolded = orig.clone();
                    unfolded.points[1] = ctrl;
                    trials.push(unfolded);
                }
                let curve_tail = if orig.tail == 0 && plen < 16.0 {
                    8
                } else {
                    orig.tail
                };
                trials.push(KageStroke::new(
                    StrokeKind::Curve,
                    orig.head,
                    curve_tail,
                    vec![p0, ctrl, p_last],
                ));
                break;
            }
        } else {
            let mut pushed = 0usize;
            for alpha in [0.15f32, 0.30, 0.50, 0.75, 1.0] {
                let ctrl = orig.points[1].lerp(mid, alpha);
                let plen = p0.dist(ctrl) + ctrl.dist(p_last);
                if plen <= 1e-3 || chord / plen >= 0.38 {
                    let mut unfolded = orig.clone();
                    unfolded.points[1] = ctrl;
                    trials.push(unfolded);
                    pushed += 1;
                    if pushed >= 2 {
                        break;
                    }
                }
            }
        }
    } else if orig.points.len() == 4 {
        let t1 = p0.lerp(p_last, 1.0 / 3.0);
        let t2 = p0.lerp(p_last, 2.0 / 3.0);
        let min_x = p0.x.min(p_last.x) - 33.0;
        let max_x = p0.x.max(p_last.x) + 33.0;
        let min_y = p0.y.min(p_last.y) - 33.0;
        let max_y = p0.y.max(p_last.y) + 33.0;
        let clamp_pt = |p: Point| Point::new(p.x.clamp(min_x, max_x), p.y.clamp(min_y, max_y));
        let mut pushed = 0usize;
        for alpha in [0.0f32, 0.20, 0.40, 0.60, 0.80, 1.0] {
            let c1 = clamp_pt(orig.points[1].lerp(t1, alpha));
            let c2 = clamp_pt(orig.points[2].lerp(t2, alpha));
            let plen = p0.dist(c1) + c1.dist(c2) + c2.dist(p_last);
            if plen <= 1e-3 || chord / plen >= 0.38 {
                let mut unfolded = orig.clone();
                unfolded.points[1] = c1;
                unfolded.points[2] = c2;
                trials.push(unfolded);
                pushed += 1;
                if pushed >= 2 {
                    break;
                }
            }
        }
    }

    // Trial B: straighten if endpoints are well separated.
    if chord >= 12.0 {
        let mut head = orig.head;
        let mut tail = orig.tail;
        let (mut a, mut b) = (p0, p_last);
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let is_horiz = dx.abs() >= 10.0 && dy.abs() <= 6.0;
        let reversed =
            (dx < -8.0 && dy.abs() < dx.abs() * 0.7) || (dx.abs() <= 6.0 && dy < -8.0);
        if reversed {
            std::mem::swap(&mut a, &mut b);
            std::mem::swap(&mut head, &mut tail);
        }
        if is_horiz {
            if !is_valid_horiz_ornament(head) {
                head = 0;
            }
            if !is_valid_horiz_ornament(tail) {
                tail = 0;
            }
        }
        trials.push(KageStroke::new(StrokeKind::Straight, head, tail, vec![a, b]));
    }

    // Trial C: longest-span / apex replacement for short folded strokes where endpoints are close.
    if chord < 16.0 {
        if orig.kind == StrokeKind::Curve && orig.points.len() == 3 {
            let c = orig.points[1];
            let q_mid = Point::new(
                0.25 * p0.x + 0.5 * c.x + 0.25 * p_last.x,
                0.25 * p0.y + 0.5 * c.y + 0.25 * p_last.y,
            );
            let ep_mid = p0.lerp(p_last, 0.5);
            if ep_mid.dist(q_mid) >= 8.0 {
                trials.push(orient_straight_if_needed(
                    ep_mid, q_mid, orig.head, orig.tail,
                ));
                trials.push(orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    7,
                    8,
                    vec![ep_mid, ep_mid.lerp(q_mid, 0.5), q_mid],
                )));
            }
        }
        let mut best_pair = (p0, p_last);
        let mut best_d = 0.0f32;
        for i in 0..orig.points.len() {
            for j in (i + 1)..orig.points.len() {
                let d = orig.points[i].dist(orig.points[j]);
                if d > best_d {
                    best_d = d;
                    best_pair = (orig.points[i], orig.points[j]);
                }
            }
        }
        let (mut a, mut b) = best_pair;
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let is_horiz = dx.abs() >= 10.0 && dy.abs() <= 6.0;
        let reversed =
            (dx < -8.0 && dy.abs() < dx.abs() * 0.7) || (dx.abs() <= 6.0 && dy < -8.0);
        let mut head = orig.head;
        let mut tail = orig.tail;
        if reversed {
            std::mem::swap(&mut a, &mut b);
            std::mem::swap(&mut head, &mut tail);
        }
        if best_d >= 14.0 {
            if is_horiz {
                if !is_valid_horiz_ornament(head) {
                    head = 0;
                }
                if !is_valid_horiz_ornament(tail) {
                    tail = 0;
                }
            }
            trials.push(KageStroke::new(StrokeKind::Straight, head, tail, vec![a, b]));
        } else if best_d >= 10.0 {
            let mid = a.lerp(b, 0.5);
            trials.push(KageStroke::new(StrokeKind::Curve, 7, 8, vec![a, mid, b]));
        }
    }
    trials
}

fn clamp_to_bbox(p: Point, a: Point, b: Point, margin: f32) -> Point {
    let min_x = a.x.min(b.x) - margin;
    let max_x = a.x.max(b.x) + margin;
    let min_y = a.y.min(b.y) - margin;
    let max_y = a.y.max(b.y) + margin;
    Point::new(p.x.clamp(min_x, max_x), p.y.clamp(min_y, max_y))
}

fn orient_straight_if_needed(mut a: Point, mut b: Point, mut head: u32, mut tail: u32) -> KageStroke {
    let dx = b.x - a.x;
    let dy = b.y - a.y;
    let reversed = (dx < -8.0 && dy.abs() < dx.abs() * 0.7) || (dx.abs() <= 6.0 && dy < -8.0);
    if reversed {
        std::mem::swap(&mut a, &mut b);
        std::mem::swap(&mut head, &mut tail);
    }
    let adx = (b.x - a.x).abs();
    let ady = (b.y - a.y).abs();
    if adx >= 10.0 && ady <= 6.0 {
        if !is_valid_horiz_ornament(head) {
            head = 0;
        }
        if !is_valid_horiz_ornament(tail) {
            tail = 0;
        }
    }
    KageStroke::new(StrokeKind::Straight, head, tail, vec![a, b])
}

fn orient_curve_if_needed(mut s: KageStroke) -> KageStroke {
    if s.points.len() >= 2 {
        let a = s.points[0];
        let b = *s.points.last().unwrap();
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let reversed = (dx < -8.0 && dy.abs() < dx.abs() * 0.7) || (dx.abs() <= 6.0 && dy < -8.0);
        if reversed {
            s.points.reverse();
            std::mem::swap(&mut s.head, &mut s.tail);
        }
    }
    s
}

fn split_hairpin_stroke(orig: &KageStroke) -> Vec<Vec<KageStroke>> {
    let mut splits: Vec<Vec<KageStroke>> = Vec::new();
    match orig.kind {
        StrokeKind::Curve if orig.points.len() == 3 => {
            let [p0, c, p2] = [orig.points[0], orig.points[1], orig.points[2]];
            for t in [0.5f32, 0.35, 0.65] {
                let q0 = p0.lerp(c, t);
                let q1 = c.lerp(p2, t);
                let mid = q0.lerp(q1, t);
                let l1 = p0.dist(q0) + q0.dist(mid);
                let l2 = mid.dist(q1) + q1.dist(p2);
                let tail1 = if l1 < 16.0 { 8 } else { 32 };
                let tail2 = if l2 < 16.0 && orig.tail == 0 {
                    8
                } else {
                    orig.tail
                };
                splits.push(vec![
                    orient_curve_if_needed(KageStroke::new(
                        StrokeKind::Curve,
                        orig.head,
                        tail1,
                        vec![p0, q0, mid],
                    )),
                    orient_curve_if_needed(KageStroke::new(
                        StrokeKind::Curve,
                        32,
                        tail2,
                        vec![mid, q1, p2],
                    )),
                ]);
                if l1 >= 8.0 && l2 >= 8.0 {
                    splits.push(vec![
                        orient_straight_if_needed(p0, mid, orig.head, 2),
                        orient_straight_if_needed(mid, p2, 32, orig.tail),
                    ]);
                }
            }
        }
        StrokeKind::Cubic if orig.points.len() == 4 => {
            let [p0, c1, c2, p3] = [
                orig.points[0],
                orig.points[1],
                orig.points[2],
                orig.points[3],
            ];
            for t in [0.5f32, 0.35, 0.65] {
                let a = p0.lerp(c1, t);
                let b = c1.lerp(c2, t);
                let c = c2.lerp(p3, t);
                let d = a.lerp(b, t);
                let e = b.lerp(c, t);
                let mid = d.lerp(e, t);
                let a_c = clamp_to_bbox(a, p0, mid, 33.0);
                let d_c = clamp_to_bbox(d, p0, mid, 33.0);
                let e_c = clamp_to_bbox(e, mid, p3, 33.0);
                let c_c = clamp_to_bbox(c, mid, p3, 33.0);
                splits.push(vec![
                    orient_curve_if_needed(KageStroke::new(
                        StrokeKind::Cubic,
                        orig.head,
                        32,
                        vec![p0, a_c, d_c, mid],
                    )),
                    orient_curve_if_needed(KageStroke::new(
                        StrokeKind::Cubic,
                        32,
                        orig.tail,
                        vec![mid, e_c, c_c, p3],
                    )),
                ]);
                let q1_ctrl = a_c.lerp(d_c, 0.5);
                let q2_ctrl = e_c.lerp(c_c, 0.5);
                let l1 = p0.dist(q1_ctrl) + q1_ctrl.dist(mid);
                let l2 = mid.dist(q2_ctrl) + q2_ctrl.dist(p3);
                let t1 = if l1 < 16.0 { 8 } else { 32 };
                let t2 = if l2 < 16.0 && orig.tail == 0 {
                    8
                } else {
                    orig.tail
                };
                splits.push(vec![
                    orient_curve_if_needed(KageStroke::new(
                        StrokeKind::Curve,
                        orig.head,
                        t1,
                        vec![p0, q1_ctrl, mid],
                    )),
                    orient_curve_if_needed(KageStroke::new(
                        StrokeKind::Curve,
                        32,
                        t2,
                        vec![mid, q2_ctrl, p3],
                    )),
                ]);
            }
            // 3-way De Casteljau split (t = 1/3, then right half at 0.5) for severe looped cubics.
            let t = 1.0f32 / 3.0;
            let a = p0.lerp(c1, t);
            let b = c1.lerp(c2, t);
            let c = c2.lerp(p3, t);
            let d = a.lerp(b, t);
            let e = b.lerp(c, t);
            let m1 = d.lerp(e, t);
            let ra = m1.lerp(e, 0.5);
            let rb = e.lerp(c, 0.5);
            let rc = c.lerp(p3, 0.5);
            let rd = ra.lerp(rb, 0.5);
            let re = rb.lerp(rc, 0.5);
            let m2 = rd.lerp(re, 0.5);
            let s1_c1 = clamp_to_bbox(a, p0, m1, 33.0);
            let s1_c2 = clamp_to_bbox(d, p0, m1, 33.0);
            let s2_c1 = clamp_to_bbox(ra, m1, m2, 33.0);
            let s2_c2 = clamp_to_bbox(rd, m1, m2, 33.0);
            let s3_c1 = clamp_to_bbox(re, m2, p3, 33.0);
            let s3_c2 = clamp_to_bbox(rc, m2, p3, 33.0);
            splits.push(vec![
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Cubic,
                    orig.head,
                    32,
                    vec![p0, s1_c1, s1_c2, m1],
                )),
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Cubic,
                    32,
                    32,
                    vec![m1, s2_c1, s2_c2, m2],
                )),
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Cubic,
                    32,
                    orig.tail,
                    vec![m2, s3_c1, s3_c2, p3],
                )),
            ]);
            let q1 = s1_c1.lerp(s1_c2, 0.5);
            let q2 = s2_c1.lerp(s2_c2, 0.5);
            let q3 = s3_c1.lerp(s3_c2, 0.5);
            let qt1 = if p0.dist(q1) + q1.dist(m1) < 16.0 {
                8
            } else {
                32
            };
            let qt2 = if m1.dist(q2) + q2.dist(m2) < 16.0 {
                8
            } else {
                32
            };
            let qt3 = if m2.dist(q3) + q3.dist(p3) < 16.0 && orig.tail == 0 {
                8
            } else {
                orig.tail
            };
            splits.push(vec![
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    orig.head,
                    qt1,
                    vec![p0, q1, m1],
                )),
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    32,
                    qt2,
                    vec![m1, q2, m2],
                )),
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    32,
                    qt3,
                    vec![m2, q3, p3],
                )),
            ]);
            // Rounded-join (7/8) 3-way De Casteljau Curve split (avoids Gothic acute reversals).
            splits.push(vec![
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    orig.head,
                    8,
                    vec![p0, q1, m1],
                )),
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    7,
                    8,
                    vec![m1, q2, m2],
                )),
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    7,
                    orig.tail,
                    vec![m2, q3, p3],
                )),
            ]);
            // Smooth sampled quadratic Bezier refits (3-way and 2-way) for severe looped cubics.
            let eval_cubic = |u: f32| -> Point {
                let mu = 1.0 - u;
                let w0 = mu * mu * mu;
                let w1 = 3.0 * mu * mu * u;
                let w2 = 3.0 * mu * u * u;
                let w3 = u * u * u;
                Point::new(
                    w0 * p0.x + w1 * c1.x + w2 * c2.x + w3 * p3.x,
                    w0 * p0.y + w1 * c1.y + w2 * c2.y + w3 * p3.y,
                )
            };
            let fit_quad_seg = |t0: f32, tm: f32, t1: f32, head: u32, tail: u32| -> KageStroke {
                let a_pt = eval_cubic(t0);
                let m_pt = eval_cubic(tm);
                let b_pt = eval_cubic(t1);
                let raw_c = Point::new(
                    2.0 * m_pt.x - 0.5 * (a_pt.x + b_pt.x),
                    2.0 * m_pt.y - 0.5 * (a_pt.y + b_pt.y),
                );
                let ctrl = clamp_to_bbox(raw_c, a_pt, b_pt, 33.0);
                let plen = a_pt.dist(ctrl) + ctrl.dist(b_pt);
                let eff_tail = if plen < 16.0 && tail == 0 { 8 } else { tail };
                orient_curve_if_needed(KageStroke::new(
                    StrokeKind::Curve,
                    head,
                    eff_tail,
                    vec![a_pt, ctrl, b_pt],
                ))
            };
            let push_quad_safe = |out: &mut Vec<KageStroke>,
                                  t0: f32,
                                  t1: f32,
                                  head: u32,
                                  tail: u32| {
                let mut stack = vec![(t0, t1, head, tail, 0u8)];
                while let Some((s0, s1, h, tl, depth)) = stack.pop() {
                    let sm = 0.5 * (s0 + s1);
                    let a_pt = eval_cubic(s0);
                    let m_pt = eval_cubic(sm);
                    let b_pt = eval_cubic(s1);
                    let raw_c = Point::new(
                        2.0 * m_pt.x - 0.5 * (a_pt.x + b_pt.x),
                        2.0 * m_pt.y - 0.5 * (a_pt.y + b_pt.y),
                    );
                    let raw_ctrl = clamp_to_bbox(raw_c, a_pt, b_pt, 33.0);
                    let chord = a_pt.dist(b_pt);
                    let raw_plen = a_pt.dist(raw_ctrl) + raw_ctrl.dist(b_pt);
                    let v1x = raw_ctrl.x - a_pt.x;
                    let v1y = raw_ctrl.y - a_pt.y;
                    let v2x = b_pt.x - raw_ctrl.x;
                    let v2y = b_pt.y - raw_ctrl.y;
                    let l1 = v1x.hypot(v1y);
                    let l2 = v2x.hypot(v2y);
                    let cos_a = if l1 > 1.0 && l2 > 1.0 {
                        (v1x * v2x + v1y * v2y) / (l1 * l2)
                    } else {
                        1.0
                    };
                    if depth < 2 && ((raw_plen >= 8.0 && chord / raw_plen < 0.38) || cos_a < -0.30) {
                        stack.push((sm, s1, 32, tl, depth + 1));
                        stack.push((s0, sm, h, 32, depth + 1));
                        continue;
                    }
                    let abx = b_pt.x - a_pt.x;
                    let aby = b_pt.y - a_pt.y;
                    let ab_len2 = abx * abx + aby * aby;
                    let ctrl = if ab_len2 > 1e-3 {
                        let dot_a = (raw_ctrl.x - a_pt.x) * abx + (raw_ctrl.y - a_pt.y) * aby;
                        let dot_b = (b_pt.x - raw_ctrl.x) * abx + (b_pt.y - raw_ctrl.y) * aby;
                        if dot_a < 0.0 || dot_b < 0.0 {
                            a_pt.lerp(b_pt, 0.5)
                        } else {
                            raw_ctrl
                        }
                    } else {
                        raw_ctrl
                    };
                    let plen = a_pt.dist(ctrl) + ctrl.dist(b_pt);
                    if plen >= 6.0 {
                        let eff_tail = if plen < 16.0 && tl == 0 { 8 } else { tl };
                        let mut st = orient_curve_if_needed(KageStroke::new(
                            StrokeKind::Curve,
                            h,
                            eff_tail,
                            vec![a_pt, ctrl, b_pt],
                        ));
                        if st.tail == 12 {
                            st.tail = if plen < 16.0 { 8 } else { 0 };
                        }
                        out.push(st);
                    }
                }
            };
            fn dedup_retraced_substrokes(strokes: Vec<KageStroke>) -> Vec<KageStroke> {
                let lengths: Vec<f32> =
                    strokes.iter().map(|s| polyline_length(&s.points)).collect();
                let mut keep = vec![true; strokes.len()];
                for i in 0..strokes.len() {
                    if lengths[i] >= 42.0 {
                        continue;
                    }
                    let samples = stroke_sample_points(&strokes[i]);
                    for j in 0..strokes.len() {
                        if i == j || !keep[j] {
                            continue;
                        }
                        if lengths[j] + 1.0 < lengths[i]
                            || ((lengths[j] - lengths[i]).abs() < 1e-3 && j > i)
                        {
                            continue;
                        }
                        if samples
                            .iter()
                            .all(|&pt| dist_to_stroke(pt, &strokes[j]) <= 5.2)
                        {
                            keep[i] = false;
                            break;
                        }
                    }
                }
                strokes
                    .into_iter()
                    .zip(keep)
                    .filter_map(|(s, k)| k.then_some(s))
                    .collect()
            }
            let push_cubic_safe = |out: &mut Vec<KageStroke>,
                                   c: [Point; 4],
                                   head: u32,
                                   tail: u32| {
                let mut stack = vec![(c, head, tail, 0u8)];
                while let Some(([a, c1_p, c2_p, b], h, tl, depth)) = stack.pop() {
                    let chord = a.dist(b);
                    let plen = a.dist(c1_p) + c1_p.dist(c2_p) + c2_p.dist(b);
                    let min_x = a.x.min(b.x) - 35.0;
                    let max_x = a.x.max(b.x) + 35.0;
                    let min_y = a.y.min(b.y) - 35.0;
                    let max_y = a.y.max(b.y) + 35.0;
                    let wild = [c1_p, c2_p]
                        .iter()
                        .any(|pt| pt.x < min_x || pt.x > max_x || pt.y < min_y || pt.y > max_y);
                    if depth < 2 && ((plen >= 8.0 && chord / plen < 0.42) || wild) {
                        let ab = a.lerp(c1_p, 0.5);
                        let bc = c1_p.lerp(c2_p, 0.5);
                        let cd = c2_p.lerp(b, 0.5);
                        let abc = ab.lerp(bc, 0.5);
                        let bcd = bc.lerp(cd, 0.5);
                        let mid = abc.lerp(bcd, 0.5);
                        stack.push(([mid, bcd, cd, b], 32, tl, depth + 1));
                        stack.push(([a, ab, abc, mid], h, 32, depth + 1));
                        continue;
                    }
                    if plen >= 6.0 {
                        let mut st = orient_curve_if_needed(KageStroke::new(
                            StrokeKind::Cubic,
                            h,
                            tl,
                            vec![
                                a,
                                clamp_to_bbox(c1_p, a, b, 33.0),
                                clamp_to_bbox(c2_p, a, b, 33.0),
                                b,
                            ],
                        ));
                        if st.tail == 12 && tl != 12 && h != 12 {
                            st.tail = 0;
                        }
                        out.push(st);
                    }
                }
            };
            let split_cubic_at = |c: [Point; 4], t: f32| -> ([Point; 4], [Point; 4]) {
                let ab = c[0].lerp(c[1], t);
                let bc = c[1].lerp(c[2], t);
                let cd = c[2].lerp(c[3], t);
                let abc = ab.lerp(bc, t);
                let bcd = bc.lerp(cd, t);
                let mid = abc.lerp(bcd, t);
                ([c[0], ab, abc, mid], [mid, bcd, cd, c[3]])
            };
            let (c_left2, c_right2) = split_cubic_at([p0, c1, c2, p3], 0.5);
            let mut safe_c2 = Vec::new();
            push_cubic_safe(&mut safe_c2, c_left2, orig.head, 32);
            push_cubic_safe(&mut safe_c2, c_right2, 32, orig.tail);
            let safe_c2_dedup = dedup_retraced_substrokes(safe_c2.clone());
            if !safe_c2.is_empty() {
                splits.push(safe_c2);
            }
            if !safe_c2_dedup.is_empty() {
                splits.push(safe_c2_dedup);
            }
            let (c_s1, c_rest) = split_cubic_at([p0, c1, c2, p3], 1.0 / 3.0);
            let (c_s2, c_s3) = split_cubic_at(c_rest, 0.5);
            let mut safe_c3 = Vec::new();
            push_cubic_safe(&mut safe_c3, c_s1, orig.head, 32);
            push_cubic_safe(&mut safe_c3, c_s2, 32, 32);
            push_cubic_safe(&mut safe_c3, c_s3, 32, orig.tail);
            let safe_c3_dedup = dedup_retraced_substrokes(safe_c3.clone());
            if !safe_c3.is_empty() {
                splits.push(safe_c3);
            }
            if !safe_c3_dedup.is_empty() {
                splits.push(safe_c3_dedup);
            }
            let mut safe_3 = Vec::new();
            push_quad_safe(&mut safe_3, 0.0, 1.0 / 3.0, orig.head, 32);
            push_quad_safe(&mut safe_3, 1.0 / 3.0, 2.0 / 3.0, 32, 32);
            push_quad_safe(&mut safe_3, 2.0 / 3.0, 1.0, 32, orig.tail);
            let safe_3 = dedup_retraced_substrokes(safe_3);
            if !safe_3.is_empty() {
                let full_32_3: Vec<KageStroke> = safe_3
                    .iter()
                    .cloned()
                    .map(|mut s| {
                        let plen = polyline_length(&s.points);
                        s.head = 32;
                        s.tail = if plen < 16.0 { 8 } else { 32 };
                        s
                    })
                    .collect();
                let plain_0_3: Vec<KageStroke> = safe_3
                    .iter()
                    .cloned()
                    .map(|mut s| {
                        let plen = polyline_length(&s.points);
                        s.head = 0;
                        s.tail = if plen < 16.0 { 8 } else { 0 };
                        s
                    })
                    .collect();
                let rounded_3: Vec<KageStroke> = safe_3
                    .iter()
                    .cloned()
                    .map(|mut s| {
                        s.head = 7;
                        s.tail = 8;
                        s
                    })
                    .collect();
                splits.push(safe_3);
                splits.push(full_32_3);
                splits.push(plain_0_3);
                splits.push(rounded_3);
            }
            let mut safe_2 = Vec::new();
            push_quad_safe(&mut safe_2, 0.0, 0.5, orig.head, 32);
            push_quad_safe(&mut safe_2, 0.5, 1.0, 32, orig.tail);
            let safe_2 = dedup_retraced_substrokes(safe_2);
            if !safe_2.is_empty() {
                splits.push(safe_2);
            }
            // Also keep direct 3-way and 2-way smooth fits for non-reversing wild cubics.
            splits.push(vec![
                fit_quad_seg(0.0, 1.0 / 6.0, 1.0 / 3.0, orig.head, 8),
                fit_quad_seg(1.0 / 3.0, 0.5, 2.0 / 3.0, 7, 8),
                fit_quad_seg(2.0 / 3.0, 5.0 / 6.0, 1.0, 7, orig.tail),
            ]);
            splits.push(vec![
                fit_quad_seg(0.0, 0.25, 0.5, orig.head, 8),
                fit_quad_seg(0.5, 0.75, 1.0, 7, orig.tail),
            ]);
        }
        StrokeKind::Bend if orig.points.len() == 3 => {
            let [p0, p1, p2] = [orig.points[0], orig.points[1], orig.points[2]];
            if p0.dist(p1) >= 6.0 && p1.dist(p2) >= 6.0 {
                splits.push(vec![
                    orient_straight_if_needed(p0, p1, orig.head, 2),
                    orient_straight_if_needed(p1, p2, 22, orig.tail),
                ]);
                splits.push(vec![
                    orient_straight_if_needed(p0, p1, orig.head, 2),
                    orient_straight_if_needed(p1, p2, 32, orig.tail),
                ]);
                splits.push(vec![
                    orient_straight_if_needed(p0, p1, orig.head, 0),
                    orient_straight_if_needed(p1, p2, 0, orig.tail),
                ]);
                splits.push(vec![
                    orient_straight_if_needed(p0, p1, orig.head, 32),
                    orient_straight_if_needed(p1, p2, 32, orig.tail),
                ]);
            }
        }
        _ => {}
    }
    splits
}

fn repair_hairpin_strokes(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    if cur_rep.naturalness.hairpin_or_loops == 0 {
        return (cur_glyph, cur_rep);
    }
    let mut cur_gothic = if style == FontStyle::Mincho {
        Some(gothic_counter_count(&cur_glyph, store))
    } else {
        None
    };
    let (mut cur_ga, _) = if style == FontStyle::Mincho {
        gothic_acute_and_valid(&cur_glyph, store)
    } else {
        (0, true)
    };

    for _round in 0..8 {
        if cur_rep.naturalness.hairpin_or_loops == 0 {
            break;
        }
        let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
        let mut target_indices: Vec<usize> = Vec::new();
        for d in &nat.defects {
            if d.kind != moji_kage_format::DefectKind::HairpinOrLoop {
                continue;
            }
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            if matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Stroke(_)))
                && !target_indices.contains(&entry_idx)
            {
                target_indices.push(entry_idx);
            }
        }
        let mut repaired_any = false;
        for entry_idx in target_indices {
            let Some(KageEntry::Stroke(orig)) = cur_glyph.entries.get(entry_idx) else {
                continue;
            };
            let mut candidates: Vec<Vec<KageStroke>> = unfold_hairpin_stroke(orig)
                .into_iter()
                .map(|s| vec![s])
                .collect();
            if cur_glyph.entries.len() < 64 {
                candidates.extend(split_hairpin_stroke(orig));
            }

            let mut best: Option<(KageGlyph, QualityReport, usize, (usize, bool))> = None;
            for repl in candidates {
                let mut trial = cur_glyph.clone();
                trial.entries.splice(
                    entry_idx..=entry_idx,
                    repl.into_iter().map(KageEntry::Stroke),
                );
                let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                    continue;
                };
                let cand_rep = evaluate_kage(target, &parsed, store, style);
                let hp_drop =
                    cand_rep.naturalness.hairpin_or_loops < cur_rep.naturalness.hairpin_or_loops;
                let buried_only_tradeoff = hp_drop
                    && cand_rep.naturalness.p0_count == cur_rep.naturalness.p0_count
                    && cand_rep.naturalness.buried_patches > cur_rep.naturalness.buried_patches;
                if cand_rep.naturalness.p0_count >= cur_rep.naturalness.p0_count
                    && !buried_only_tradeoff
                {
                    continue;
                }
                if !topo_non_regression(&cand_rep, &cur_rep)
                    || !no_triage_demotion(cur_rep.status, cand_rep.status)
                {
                    continue;
                }
                if cand_rep.iou + 0.030 < cur_rep.iou {
                    continue;
                }
                let (cand_ga, cand_gothic_info) = if let Some((cur_gc, _)) = cur_gothic {
                    let (cand_gc, cand_valid) = gothic_counter_count(&parsed, store);
                    if !cand_valid || (cur_gc > 0 && cand_gc == 0) {
                        continue;
                    }
                    let (ga, ga_valid) = gothic_acute_and_valid(&parsed, store);
                    if !ga_valid || ga > cur_ga {
                        continue;
                    }
                    (ga, (cand_gc, cand_valid))
                } else {
                    (0, (0, true))
                };
                let better = best.as_ref().is_none_or(|(_, br, _, _)| {
                    cand_rep.naturalness.p0_count < br.naturalness.p0_count
                        || (cand_rep.naturalness.p0_count == br.naturalness.p0_count
                            && cand_rep.naturalness.hairpin_or_loops
                                < br.naturalness.hairpin_or_loops)
                        || (cand_rep.naturalness.p0_count == br.naturalness.p0_count
                            && cand_rep.naturalness.hairpin_or_loops
                                == br.naturalness.hairpin_or_loops
                            && cand_rep.iou > br.iou + 1e-4)
                });
                if better {
                    best = Some((parsed, cand_rep, cand_ga, cand_gothic_info));
                }
            }
            if let Some((parsed, cand_rep, cand_ga, cand_gothic_info)) = best {
                cur_glyph = parsed;
                cur_rep = cand_rep;
                cur_ga = cand_ga;
                if cur_gothic.is_some() {
                    cur_gothic = Some(cand_gothic_info);
                }
                repaired_any = true;
                break;
            }
        }
        if !repaired_any {
            break;
        }
    }

    (cur_glyph, cur_rep)
}

fn repair_micro_patches_per_stroke(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    if cur_rep.naturalness.micro_patches == 0 {
        return (cur_glyph, cur_rep);
    }
    let mut cur_gothic = if style == FontStyle::Mincho {
        Some(gothic_counter_count(&cur_glyph, store))
    } else {
        None
    };
    let (mut cur_ga, _) = if style == FontStyle::Mincho {
        gothic_acute_and_valid(&cur_glyph, store)
    } else {
        (0, true)
    };

    for _round in 0..8 {
        if cur_rep.naturalness.micro_patches == 0 {
            break;
        }
        let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
        let mut target_indices: Vec<usize> = Vec::new();
        for d in &nat.defects {
            if d.kind != moji_kage_format::DefectKind::MicroPatch {
                continue;
            }
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            if matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Stroke(_)))
                && !target_indices.contains(&entry_idx)
            {
                target_indices.push(entry_idx);
            }
        }
        let mut improved = false;
        for entry_idx in target_indices {
            let Some(KageEntry::Stroke(orig)) = cur_glyph.entries.get(entry_idx) else {
                continue;
            };
            let mut candidates: Vec<Vec<KageStroke>> = Vec::new();
            match orig.kind {
                StrokeKind::Curve if orig.points.len() == 3 => {
                    let [p0, _c, p2] = [orig.points[0], orig.points[1], orig.points[2]];
                    for t in [8u32, 7, 2] {
                        let mut s = orig.clone();
                        s.tail = t;
                        candidates.push(vec![s]);
                    }
                    for t in [8u32, 0, 2] {
                        candidates.push(vec![orient_straight_if_needed(p0, p2, orig.head, t)]);
                    }
                }
                StrokeKind::Bend if orig.points.len() == 3 => {
                    let [p0, p1, p2] = [orig.points[0], orig.points[1], orig.points[2]];
                    let tail_non0 = if orig.tail == 0 { 8 } else { orig.tail };
                    candidates.push(vec![KageStroke::new(
                        StrokeKind::Curve,
                        orig.head,
                        tail_non0,
                        vec![p0, p1, p2],
                    )]);
                    candidates.push(vec![orient_straight_if_needed(p0, p2, orig.head, tail_non0)]);
                    candidates.push(vec![orient_straight_if_needed(p0, p2, orig.head, 0)]);
                    if cur_glyph.entries.len() < 64 {
                        candidates.push(vec![
                            orient_straight_if_needed(p0, p1, orig.head, 2),
                            orient_straight_if_needed(p1, p2, 22, orig.tail),
                        ]);
                        candidates.push(vec![
                            orient_straight_if_needed(p0, p1, orig.head, 2),
                            orient_straight_if_needed(p1, p2, 32, orig.tail),
                        ]);
                    }
                }
                _ => continue,
            }

            let mut best: Option<(KageGlyph, QualityReport, usize, (usize, bool))> = None;
            for repl in candidates {
                let mut trial = cur_glyph.clone();
                trial.entries.splice(
                    entry_idx..=entry_idx,
                    repl.into_iter().map(KageEntry::Stroke),
                );
                let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                    continue;
                };
                let cand_rep = evaluate_kage(target, &parsed, store, style);
                if cand_rep.naturalness.p0_count >= cur_rep.naturalness.p0_count {
                    continue;
                }
                if !topo_non_regression(&cand_rep, &cur_rep)
                    || !no_triage_demotion(cur_rep.status, cand_rep.status)
                    || cand_rep.iou + 0.025 < cur_rep.iou
                {
                    continue;
                }
                let (cand_ga, cand_gothic_info) = if let Some((cur_gc, _)) = cur_gothic {
                    let (cand_gc, cand_valid) = gothic_counter_count(&parsed, store);
                    if !cand_valid || (cur_gc > 0 && cand_gc == 0) {
                        continue;
                    }
                    let (ga, ga_valid) = gothic_acute_and_valid(&parsed, store);
                    if !ga_valid || ga > cur_ga {
                        continue;
                    }
                    (ga, (cand_gc, cand_valid))
                } else {
                    (0, (0, true))
                };
                let better = best.as_ref().is_none_or(|(_, br, _, _)| {
                    cand_rep.naturalness.p0_count < br.naturalness.p0_count
                        || (cand_rep.naturalness.p0_count == br.naturalness.p0_count
                            && cand_rep.iou > br.iou + 1e-4)
                });
                if better {
                    best = Some((parsed, cand_rep, cand_ga, cand_gothic_info));
                }
            }
            if let Some((parsed, cand_rep, cand_ga, cand_gothic_info)) = best {
                cur_glyph = parsed;
                cur_rep = cand_rep;
                cur_ga = cand_ga;
                if cur_gothic.is_some() {
                    cur_gothic = Some(cand_gothic_info);
                }
                improved = true;
                break;
            }
        }
        if !improved {
            break;
        }
    }

    (cur_glyph, cur_rep)
}

fn repair_syntax_p0_per_stroke(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    if cur_rep.naturalness.reversed_strokes == 0
        && cur_rep.naturalness.illegal_horiz_ornaments == 0
    {
        return (cur_glyph, cur_rep);
    }

    let (mut cur_ga, _) = if style == FontStyle::Mincho {
        gothic_acute_and_valid(&cur_glyph, store)
    } else {
        (0, true)
    };
    let mut cur_gothic = if style == FontStyle::Mincho {
        Some(gothic_counter_count(&cur_glyph, store))
    } else {
        None
    };

    let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
    let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
    let mut target_jobs: Vec<(usize, moji_kage_format::DefectKind)> = Vec::new();
    for d in &nat.defects {
        if !matches!(
            d.kind,
            moji_kage_format::DefectKind::ReversedStroke
                | moji_kage_format::DefectKind::IllegalHorizOrnament
        ) {
            continue;
        }
        let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
            continue;
        };
        if matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Stroke(_)))
            && !target_jobs.iter().any(|&(i, _)| i == entry_idx)
        {
            target_jobs.push((entry_idx, d.kind));
        }
    }

    for (entry_idx, kind) in target_jobs {
        let Some(KageEntry::Stroke(orig)) = cur_glyph.entries.get(entry_idx).cloned() else {
            continue;
        };
        let mut candidates: Vec<KageStroke> = Vec::new();
        if let Some(fixed_single) = canonicalize_axis_and_ornaments(&KageGlyph {
            entries: vec![KageEntry::Stroke(orig.clone())],
        })
        .entries
        .into_iter()
        .next()
            && let KageEntry::Stroke(s) = fixed_single
            && s != orig
        {
            candidates.push(s);
        }
        if kind == moji_kage_format::DefectKind::IllegalHorizOrnament
            && orig.kind == StrokeKind::Straight
            && orig.points.len() >= 2
        {
            let mut p0 = orig.points[0];
            let mut p1 = orig.points[1];
            if p1.x < p0.x {
                std::mem::swap(&mut p0, &mut p1);
            }
            let mid_y = 0.5 * (p0.y + p1.y);
            let y_variants = [
                (p0.y, p1.y),
                (mid_y, mid_y),
            ];
            for (y0, y1) in y_variants {
                for (h, t) in [(0u32, 2u32), (2, 2), (2, 0), (0, 0), (0, 8)] {
                    let cand = KageStroke::new(
                        StrokeKind::Straight,
                        h,
                        t,
                        vec![Point::new(p0.x, y0), Point::new(p1.x, y1)],
                    );
                    if cand != orig {
                        candidates.push(cand);
                    }
                }
            }
        }

        let mut best: Option<(KageGlyph, QualityReport, usize, (usize, bool))> = None;
        for fixed_stroke in candidates {
            let mut trial = cur_glyph.clone();
            trial.entries[entry_idx] = KageEntry::Stroke(fixed_stroke);
            let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                continue;
            };
            let cand_rep = evaluate_kage(target, &parsed, store, style);
            if cand_rep.naturalness.p0_count >= cur_rep.naturalness.p0_count
                || !topo_non_regression(&cand_rep, &cur_rep)
                || cand_rep.iou + 0.025 < cur_rep.iou
            {
                continue;
            }
            let (cand_ga, cand_gothic_info) = if let Some((cur_gc, _)) = cur_gothic {
                let (cand_gc, cand_valid) = gothic_counter_count(&parsed, store);
                if !cand_valid || (cur_gc > 0 && cand_gc == 0) {
                    continue;
                }
                let (ga, ga_valid) = gothic_acute_and_valid(&parsed, store);
                if !ga_valid || ga > cur_ga {
                    continue;
                }
                (ga, (cand_gc, cand_valid))
            } else {
                (0, (0, true))
            };
            let better = best.as_ref().is_none_or(|(_, br, _, _)| {
                cand_rep.naturalness.p0_count < br.naturalness.p0_count
                    || (cand_rep.naturalness.p0_count == br.naturalness.p0_count
                        && cand_rep.iou > br.iou + 1e-4)
            });
            if better {
                best = Some((parsed, cand_rep, cand_ga, cand_gothic_info));
            }
        }
        if let Some((parsed, cand_rep, cand_ga, cand_gothic_info)) = best {
            cur_glyph = parsed;
            cur_rep = cand_rep;
            cur_ga = cand_ga;
            if cur_gothic.is_some() {
                cur_gothic = Some(cand_gothic_info);
            }
        }
    }

    (cur_glyph, cur_rep)
}

#[inline]
fn topo_non_regression(cand: &QualityReport, cur: &QualityReport) -> bool {
    cand.topology.errors() <= cur.topology.errors()
        && cand.topology.missing_marks <= cur.topology.missing_marks
        && cand.topology.opened_counters <= cur.topology.opened_counters
        && cand.topology.new_counters <= cur.topology.new_counters
}

#[inline]
fn no_triage_demotion(cur: TriageStatus, cand: TriageStatus) -> bool {
    !matches!(
        (cur, cand),
        (
            TriageStatus::HighConfidence,
            TriageStatus::NeedsReview | TriageStatus::Abstain
        ) | (TriageStatus::NeedsReview, TriageStatus::Abstain)
    )
}

/// Pass A: Fix InteriorUroko, SplitBarUroko, and UnconnectedVertTop one top-level stroke at a time.
fn repair_uroko_and_vert_top_per_stroke(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let (mut cur_glyph, mut cur_rep) =
        repair_uroko_and_vert_top_raw_only(target, glyph, rep, store, style);

    let cur_uroko = cur_rep.naturalness.interior_uroko + cur_rep.naturalness.split_bar_uroko;
    if cur_uroko == 0 {
        return (cur_glyph, cur_rep);
    }

    let (cur_ga, _) = if style == FontStyle::Mincho {
        gothic_acute_and_valid(&cur_glyph, store)
    } else {
        (0, true)
    };

    let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
    let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
    let mut comp_indices: Vec<usize> = Vec::new();
    for d in &nat.defects {
        if !matches!(
            d.kind,
            moji_kage_format::DefectKind::InteriorUroko
                | moji_kage_format::DefectKind::SplitBarUroko
        ) {
            continue;
        }
        let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
            continue;
        };
        if matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Component(_)))
            && !comp_indices.contains(&entry_idx)
        {
            comp_indices.push(entry_idx);
            if comp_indices.len() >= 2 {
                break;
            }
        }
    }

    for entry_idx in comp_indices {
        let Some(unwrapped) = unwrap_single_component_entry(&cur_glyph, entry_idx, store) else {
            continue;
        };
        let Ok(unwrapped_parsed) = parse_kage_doc(&unwrapped.to_kage_string()) else {
            continue;
        };
        let unwrapped_rep = evaluate_kage(target, &unwrapped_parsed, store, style);
        let (cand_g, cand_rep) =
            repair_uroko_and_vert_top_raw_only(target, &unwrapped_parsed, &unwrapped_rep, store, style);
        let cand_uroko = cand_rep.naturalness.interior_uroko + cand_rep.naturalness.split_bar_uroko;
        let prev_uroko = cur_rep.naturalness.interior_uroko + cur_rep.naturalness.split_bar_uroko;
        if cand_uroko >= prev_uroko
            || cand_rep.naturalness.p0_count >= cur_rep.naturalness.p0_count
            || !topo_non_regression(&cand_rep, &cur_rep)
            || !no_triage_demotion(cur_rep.status, cand_rep.status)
            || cand_rep.iou + 0.025 < cur_rep.iou
        {
            continue;
        }
        if style == FontStyle::Mincho {
            let (ga, valid) = gothic_acute_and_valid(&cand_g, store);
            if !valid || ga > cur_ga {
                continue;
            }
        }
        cur_glyph = cand_g;
        cur_rep = cand_rep;
        if cur_rep.naturalness.interior_uroko + cur_rep.naturalness.split_bar_uroko == 0 {
            break;
        }
    }

    (cur_glyph, cur_rep)
}

fn repair_uroko_and_vert_top_raw_only(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    if cur_rep.naturalness.interior_uroko == 0
        && cur_rep.naturalness.split_bar_uroko == 0
        && cur_rep.naturalness.unconnected_vert_tops == 0
    {
        return (cur_glyph, cur_rep);
    }

    let (mut cur_ga, _) = if style == FontStyle::Mincho {
        gothic_acute_and_valid(&cur_glyph, store)
    } else {
        (0, true)
    };

    for _round in 0..8 {
        if cur_rep.naturalness.interior_uroko == 0
            && cur_rep.naturalness.split_bar_uroko == 0
            && cur_rep.naturalness.unconnected_vert_tops == 0
        {
            break;
        }
        let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
        let mut jobs: Vec<(usize, moji_kage_format::DefectKind)> = Vec::new();
        for d in &nat.defects {
            if !matches!(
                d.kind,
                moji_kage_format::DefectKind::InteriorUroko
                    | moji_kage_format::DefectKind::SplitBarUroko
                    | moji_kage_format::DefectKind::UnconnectedVertTop
            ) {
                continue;
            }
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            if matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Stroke(_)))
                && !jobs.iter().any(|&(i, k)| i == entry_idx && k == d.kind)
            {
                jobs.push((entry_idx, d.kind));
            }
        }
        if jobs.is_empty() {
            break;
        }

        let mut improved = false;
        for (entry_idx, kind) in jobs {
            let Some(KageEntry::Stroke(orig)) = cur_glyph.entries.get(entry_idx).cloned() else {
                continue;
            };
            if orig.kind != StrokeKind::Straight || orig.points.len() < 2 {
                continue;
            }
            let mut trials: Vec<KageGlyph> = Vec::new();
            match kind {
                moji_kage_format::DefectKind::InteriorUroko => {
                    let mut s = orig.clone();
                    let right_idx = if s.points[0].x <= s.points[1].x {
                        s.tail = 2;
                        1
                    } else {
                        s.head = 2;
                        0
                    };
                    if s != orig {
                        let mut t = cur_glyph.clone();
                        t.entries[entry_idx] = KageEntry::Stroke(s.clone());
                        trials.push(t);
                    }
                    // Wall-snapping: extend right endpoint to nearest vertical wall within 14u.
                    let rx = orig.points[right_idx].x;
                    let bar_y = orig.points[right_idx].y;
                    let mut best_wall: Option<(f32, f32)> = None;
                    for exp_s in &expanded.strokes {
                        let pts = expanded_stroke_points(exp_s);
                        for w in pts.windows(2) {
                            let (a, b) = (w[0], w[1]);
                            if (b.x - a.x).abs() > 10.0 || (b.y - a.y).abs() < 14.0 {
                                continue;
                            }
                            let (ymin, ymax) = (a.y.min(b.y), a.y.max(b.y));
                            if bar_y < ymin - 5.0 || bar_y > ymax + 5.0 {
                                continue;
                            }
                            let frac = ((bar_y - a.y) / (b.y - a.y)).clamp(0.0, 1.0);
                            let wx = a.x + frac * (b.x - a.x);
                            let gap = wx - rx;
                            if (0.0..=14.0).contains(&gap)
                                && best_wall.is_none_or(|bw| gap < bw.0)
                            {
                                best_wall = Some((gap, wx));
                            }
                        }
                    }
                    if let Some((_, wx)) = best_wall {
                        let mut snapped = s;
                        snapped.points[right_idx].x = wx;
                        let mut t = cur_glyph.clone();
                        t.entries[entry_idx] = KageEntry::Stroke(snapped);
                        trials.push(t);
                    }
                }
                moji_kage_format::DefectKind::SplitBarUroko => {
                    let mut s = orig.clone();
                    let (left_idx, right_idx) = if s.points[0].x <= s.points[1].x {
                        s.tail = 2;
                        (0, 1)
                    } else {
                        s.head = 2;
                        (1, 0)
                    };
                    if s != orig {
                        let mut t = cur_glyph.clone();
                        t.entries[entry_idx] = KageEntry::Stroke(s.clone());
                        trials.push(t);
                    }
                    let rx = orig.points[right_idx].x;
                    let ry = orig.points[right_idx].y;
                    for (si, exp_s) in expanded.strokes.iter().enumerate() {
                        let Some(&other_idx) = expanded.source_entry_indices.get(si) else {
                            continue;
                        };
                        if other_idx == entry_idx {
                            continue;
                        }
                        let pts = expanded_stroke_points(exp_s);
                        if pts.len() < 2 {
                            continue;
                        }
                        let (op0, op1) = (pts[0], *pts.last().unwrap());
                        let (ox0, oy0, ox1, _oy1) = if op0.x <= op1.x {
                            (op0.x, op0.y, op1.x, op1.y)
                        } else {
                            (op1.x, op1.y, op0.x, op0.y)
                        };
                        if (oy0 - ry).abs() <= 8.0 && ox1 > rx + 4.0 {
                            let gap = ox0 - rx;
                            if (-6.0..=16.0).contains(&gap) {
                                let mut ext = s.clone();
                                ext.points[right_idx].x = ox0.max(rx);
                                let mut t = cur_glyph.clone();
                                t.entries[entry_idx] = KageEntry::Stroke(ext);
                                trials.push(t);
                                if let Some(KageEntry::Stroke(rs)) = cur_glyph.entries.get(other_idx)
                                    && rs.kind == StrokeKind::Straight
                                    && rs.points.len() >= 2
                                {
                                    let (lp0, l_head) = (orig.points[left_idx], if left_idx == 0 { orig.head } else { orig.tail });
                                    let (rp1, r_tail) = if rs.points[0].x <= rs.points[1].x {
                                        (rs.points[1], rs.tail)
                                    } else {
                                        (rs.points[0], rs.head)
                                    };
                                    let merged = KageStroke::new(
                                        StrokeKind::Straight,
                                        l_head,
                                        r_tail,
                                        vec![lp0, Point::new(rp1.x, lp0.y)],
                                    );
                                    let mut tm = cur_glyph.clone();
                                    tm.entries[entry_idx] = KageEntry::Stroke(merged);
                                    tm.entries.remove(other_idx);
                                    trials.push(tm);
                                }
                            }
                        }
                    }
                }
                moji_kage_format::DefectKind::UnconnectedVertTop => {
                    let mut s = orig.clone();
                    if s.points[0].y <= s.points[1].y {
                        s.head = 2;
                    } else {
                        s.tail = 2;
                    }
                    if s != orig {
                        let mut t = cur_glyph.clone();
                        t.entries[entry_idx] = KageEntry::Stroke(s);
                        trials.push(t);
                    }
                }
                _ => continue,
            }

            let mut best: Option<(KageGlyph, QualityReport, usize)> = None;
            for trial in trials {
                let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                    continue;
                };
                let cand_rep = evaluate_kage(target, &parsed, store, style);
                if cand_rep.naturalness.p0_count > cur_rep.naturalness.p0_count
                    || !topo_non_regression(&cand_rep, &cur_rep)
                    || !no_triage_demotion(cur_rep.status, cand_rep.status)
                {
                    continue;
                }
                let p0_drop = cand_rep.naturalness.p0_count < cur_rep.naturalness.p0_count;
                let p1_drop = cand_rep.naturalness.p0_count == cur_rep.naturalness.p0_count
                    && cand_rep.naturalness.p1_count < cur_rep.naturalness.p1_count;
                let ok_gain = (p0_drop && cand_rep.iou + 0.025 >= cur_rep.iou)
                    || (p1_drop && cand_rep.iou + 0.008 >= cur_rep.iou);
                if !ok_gain {
                    continue;
                }
                let cand_ga = if style == FontStyle::Mincho {
                    let (ga, valid) = gothic_acute_and_valid(&parsed, store);
                    if !valid || ga > cur_ga {
                        continue;
                    }
                    ga
                } else {
                    0
                };
                let better = best.as_ref().is_none_or(|(_, br, _)| {
                    cand_rep.naturalness.p0_count < br.naturalness.p0_count
                        || (cand_rep.naturalness.p0_count == br.naturalness.p0_count
                            && cand_rep.iou > br.iou + 1e-4)
                });
                if better {
                    best = Some((parsed, cand_rep, cand_ga));
                }
            }
            if let Some((parsed, cand_rep, cand_ga)) = best {
                cur_glyph = parsed;
                cur_rep = cand_rep;
                cur_ga = cand_ga;
                improved = true;
                break;
            }
        }
        if !improved {
            break;
        }
    }

    (cur_glyph, cur_rep)
}

/// Pass B: Merge, canonicalize (dot/sweep), or safely remove P1 `tiny_line_stub` strokes.
fn repair_tiny_line_stubs_per_stroke(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    if cur_rep.naturalness.tiny_line_stubs == 0 {
        return (cur_glyph, cur_rep);
    }

    let ref_bin: Vec<u8> = target
        .features_128
        .ink
        .iter()
        .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
        .collect();
    let (ref_gc, _) = crate::cross_style_repair::count_enclosed_counters_128(&ref_bin);
    let (mut cur_ga, _) = if style == FontStyle::Mincho {
        gothic_acute_and_valid(&cur_glyph, store)
    } else {
        (0, true)
    };
    let mut cur_gc_opt: Option<(usize, bool)> = None;

    for _round in 0..16 {
        if cur_rep.naturalness.tiny_line_stubs == 0 {
            break;
        }
        let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
        let mut target_indices: Vec<usize> = Vec::new();
        for d in &nat.defects {
            if d.kind != moji_kage_format::DefectKind::TinyLineStub {
                continue;
            }
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            if matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Stroke(_)))
                && !target_indices.contains(&entry_idx)
            {
                target_indices.push(entry_idx);
            }
        }
        if target_indices.is_empty() {
            break;
        }

        let mut improved_round = false;
        for entry_idx in target_indices {
            let Some(KageEntry::Stroke(orig)) = cur_glyph.entries.get(entry_idx).cloned() else {
                continue;
            };
            if orig.kind != StrokeKind::Straight || orig.points.len() < 2 {
                continue;
            }
            let p0 = orig.points[0];
            let p1 = orig.points[1];
            let dx = p1.x - p0.x;
            let dy = p1.y - p0.y;
            let chord = p0.dist(p1);

            // Gather candidate glyph mutations tagged with (is_deletion, max_iou_slack, max_tile_err_slack).
            let mut trials: Vec<(KageGlyph, bool, f32, f32)> = Vec::new();

            // 0. Extend near-axis straight stubs (chord 7.5..15.0) to 15.5u (or snap to adjacent wall within 6u).
            let near_h_ext = dy.abs() <= 4.5 && dx.abs() >= 2.0;
            let near_v_ext = dx.abs() <= 4.5 && dy.abs() >= 2.0;
            let non_del_slack =
                if cur_rep.status == TriageStatus::HighConfidence && cur_rep.iou >= 0.82 {
                    0.012
                } else {
                    0.010
                };
            if (7.5..15.0).contains(&chord) && (near_h_ext || near_v_ext) {
                let target_len = 15.5f32;
                let extra = target_len - chord;
                let ux = dx / chord.max(1e-4);
                let uy = dy / chord.max(1e-4);
                // Symmetric extend, extend tail only, extend head only
                for (eh, et) in [(extra * 0.5, extra * 0.5), (0.0, extra), (extra, 0.0)] {
                    let mut s = orig.clone();
                    s.points[0] = Point::new(
                        (p0.x - ux * eh).clamp(2.0, 198.0),
                        (p0.y - uy * eh).clamp(2.0, 198.0),
                    );
                    s.points[1] = Point::new(
                        (p1.x + ux * et).clamp(2.0, 198.0),
                        (p1.y + uy * et).clamp(2.0, 198.0),
                    );
                    if near_h_ext {
                        let my = 0.5 * (s.points[0].y + s.points[1].y);
                        s.points[0].y = my;
                        s.points[1].y = my;
                        if s.points[1].x < s.points[0].x {
                            s.points.swap(0, 1);
                            std::mem::swap(&mut s.head, &mut s.tail);
                        }
                        s.head = sanitize_horiz_ornament(s.head);
                        s.tail = sanitize_horiz_ornament(s.tail);
                    }
                    // Snap endpoints to adjacent walls within 6u and mark head/tail=2 to prevent InteriorUroko
                    if near_h_ext {
                        for (ei, ent) in cur_glyph.entries.iter().enumerate() {
                            if ei == entry_idx {
                                continue;
                            }
                            if let KageEntry::Stroke(ws) = ent
                                && ws.kind == StrokeKind::Straight
                                && ws.points.len() >= 2
                                && (ws.points[1].x - ws.points[0].x).abs() <= 6.0
                            {
                                let wx = 0.5 * (ws.points[0].x + ws.points[1].x);
                                let wy0 = ws.points[0].y.min(ws.points[1].y) - 3.0;
                                let wy1 = ws.points[0].y.max(ws.points[1].y) + 3.0;
                                if s.points[0].y >= wy0 && s.points[0].y <= wy1 {
                                    if (s.points[0].x - wx).abs() <= 6.0 {
                                        s.points[0].x = wx;
                                        s.head = 2;
                                    }
                                    if (s.points[1].x - wx).abs() <= 6.0 {
                                        s.points[1].x = wx;
                                        s.tail = 2;
                                    }
                                }
                            }
                        }
                    }
                    if s.points[0].dist(s.points[1]) >= 15.0 {
                        let mut g = cur_glyph.clone();
                        g.entries[entry_idx] = KageEntry::Stroke(s);
                        trials.push((g, false, non_del_slack, 0.035));
                    }
                }
            }

            // 1. Collinear merge with adjacent same-axis Straight stroke.
            let near_h = dy.abs() <= 4.5 && dx.abs() >= 2.0;
            let near_v = dx.abs() <= 4.5 && dy.abs() >= 2.0;
            if near_h || near_v {
                let mut best_host: Option<(usize, f32, KageStroke)> = None;
                for (j, ent) in cur_glyph.entries.iter().enumerate() {
                    if j == entry_idx {
                        continue;
                    }
                    let KageEntry::Stroke(host) = ent else {
                        continue;
                    };
                    if host.kind != StrokeKind::Straight || host.points.len() < 2 {
                        continue;
                    }
                    let hp0 = host.points[0];
                    let hp1 = host.points[1];
                    if near_h && (hp1.y - hp0.y).abs() <= 5.5 {
                        let y_s = 0.5 * (p0.y + p1.y);
                        let y_h = 0.5 * (hp0.y + hp1.y);
                        let perp = (y_s - y_h).abs();
                        if perp > 5.5 {
                            continue;
                        }
                        let (s_lo, s_hi) = (p0.x.min(p1.x), p0.x.max(p1.x));
                        let (h_lo, h_hi) = (hp0.x.min(hp1.x), hp0.x.max(hp1.x));
                        let gap = (s_lo - h_hi).max(h_lo - s_hi).max(0.0);
                        if gap > 10.0 {
                            continue;
                        }
                        let new_lo = s_lo.min(h_lo);
                        let new_hi = s_hi.max(h_hi);
                        let head = if s_lo < h_lo {
                            sanitize_horiz_ornament(orig.head)
                        } else {
                            sanitize_horiz_ornament(host.head)
                        };
                        let tail = if s_hi > h_hi {
                            sanitize_horiz_ornament(orig.tail)
                        } else {
                            sanitize_horiz_ornament(host.tail)
                        };
                        let merged = KageStroke {
                            kind: StrokeKind::Straight,
                            narrow: host.narrow,
                            head,
                            tail,
                            points: vec![Point::new(new_lo, y_h), Point::new(new_hi, y_h)],
                        };
                        if best_host.as_ref().is_none_or(|b| gap + perp < b.1) {
                            best_host = Some((j, gap + perp, merged));
                        }
                    } else if near_v && (hp1.x - hp0.x).abs() <= 5.5 {
                        let x_s = 0.5 * (p0.x + p1.x);
                        let x_h = 0.5 * (hp0.x + hp1.x);
                        let perp = (x_s - x_h).abs();
                        if perp > 5.5 {
                            continue;
                        }
                        let (s_lo, s_hi) = (p0.y.min(p1.y), p0.y.max(p1.y));
                        let (h_lo, h_hi) = (hp0.y.min(hp1.y), hp0.y.max(hp1.y));
                        let gap = (s_lo - h_hi).max(h_lo - s_hi).max(0.0);
                        if gap > 10.0 {
                            continue;
                        }
                        let new_lo = s_lo.min(h_lo);
                        let new_hi = s_hi.max(h_hi);
                        let head = if s_lo < h_lo { orig.head } else { host.head };
                        let tail = if s_hi > h_hi { orig.tail } else { host.tail };
                        let merged = KageStroke {
                            kind: StrokeKind::Straight,
                            narrow: host.narrow,
                            head,
                            tail,
                            points: vec![Point::new(x_h, new_lo), Point::new(x_h, new_hi)],
                        };
                        if best_host.as_ref().is_none_or(|b| gap + perp < b.1) {
                            best_host = Some((j, gap + perp, merged));
                        }
                    }
                }
                if let Some((host_idx, _, merged)) = best_host {
                    let mut g = cur_glyph.clone();
                    g.entries[host_idx] = KageEntry::Stroke(merged);
                    g.entries.remove(entry_idx);
                    trials.push((g, true, 0.008, 0.035));
                }
            }

            // 2. Redundant filler removal (strict IoU / local-tile / Gothic counter guards).
            if cur_glyph.entries.len() > 1 {
                let mut g = cur_glyph.clone();
                g.entries.remove(entry_idx);
                trials.push((g, true, 0.008, 0.035));
            }

            // 3. Canonical KAGE dot (1:0:8 / 1:7:8).
            let dot_like = (chord >= 4.5 && dy.abs() >= 1.5 && dx.abs() < 10.0)
                || (chord >= 5.0 && dy > 1.5 && dx >= -3.5)
                || (chord >= 6.0 && dx.abs() >= 2.0 && dy.abs() >= 2.0 && dx > 0.0 && dy > 0.0);
            if dot_like {
                for cand_head in [if orig.head == 7 { 7u32 } else { 0u32 }, 7u32] {
                    let mut s = orig.clone();
                    s.head = cand_head;
                    s.tail = 8;
                    if s != orig {
                        let mut g = cur_glyph.clone();
                        g.entries[entry_idx] = KageEntry::Stroke(s);
                        trials.push((g, false, non_del_slack, 0.035));
                    }
                }
            }

            // 4. Canonical short sweep (2:0:7) for down-left ticks.
            if chord >= 5.5 && dx < -1.5 && dy > 1.5 {
                let mid = p0.lerp(p1, 0.5);
                let s = KageStroke {
                    kind: StrokeKind::Curve,
                    narrow: orig.narrow,
                    head: 0,
                    tail: 7,
                    points: vec![p0, mid, p1],
                };
                let mut g = cur_glyph.clone();
                g.entries[entry_idx] = KageEntry::Stroke(s);
                trials.push((g, false, non_del_slack, 0.035));
            }

            type StubWin = (KageGlyph, QualityReport, usize, Option<(usize, bool)>);
            let mut best_win: Option<StubWin> = None;
            for (trial, is_del, iou_slack, tile_slack) in trials {
                let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                    continue;
                };
                let cand_rep = evaluate_kage(target, &parsed, store, style);
                if cand_rep.naturalness.p0_count > cur_rep.naturalness.p0_count
                    || cand_rep.naturalness.p1_count >= cur_rep.naturalness.p1_count
                    || !topo_non_regression(&cand_rep, &cur_rep)
                    || !no_triage_demotion(cur_rep.status, cand_rep.status)
                {
                    continue;
                }
                if cand_rep.iou + iou_slack < cur_rep.iou {
                    continue;
                }
                let max_tile = (cur_rep.local_worst_tile_err + tile_slack).max(0.28);
                if cand_rep.local_worst_tile_err > max_tile {
                    continue;
                }
                // Check preference against current best trial before calling Gothic rasterizers.
                if let Some((_, ref br, _, _)) = best_win
                    && (cand_rep.naturalness.p0_count, cand_rep.naturalness.p1_count)
                        >= (br.naturalness.p0_count, br.naturalness.p1_count)
                    && cand_rep.iou <= br.iou
                {
                    continue;
                }
                let (cand_ga, next_gc) = if style == FontStyle::Mincho {
                    let (ga, valid) = gothic_acute_and_valid(&parsed, store);
                    if !valid || ga > cur_ga {
                        continue;
                    }
                    let ngc = if is_del {
                        let (cur_gc, _) = *cur_gc_opt
                            .get_or_insert_with(|| gothic_counter_count(&cur_glyph, store));
                        let (cgc, cvalid) = gothic_counter_count(&parsed, store);
                        if !cvalid
                            || (cur_gc > 0 && cgc == 0)
                            || cgc.min(ref_gc) < cur_gc.min(ref_gc)
                        {
                            continue;
                        }
                        Some((cgc, cvalid))
                    } else {
                        None
                    };
                    (ga, ngc)
                } else {
                    (0, None)
                };
                best_win = Some((parsed, cand_rep, cand_ga, next_gc));
            }
            if let Some((wg, wr, wga, wgc)) = best_win {
                cur_glyph = wg;
                cur_rep = wr;
                cur_ga = wga;
                if let Some(gc) = wgc {
                    cur_gc_opt = Some(gc);
                }
                improved_round = true;
                break;
            }
        }
        if !improved_round {
            break;
        }
    }

    (cur_glyph, cur_rep)
}

/// Pass C: Snap slightly tilted near-axis stems (`2.5°..=11°` / `79°..=87.5°`) to exact H/V
/// while co-moving attached endpoints within `5.0u` to preserve T-junctions.
fn snap_tilted_stems_per_stroke(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    if cur_rep.naturalness.tilted_stems == 0 {
        return (cur_glyph, cur_rep);
    }

    let (mut cur_ga, _) = if style == FontStyle::Mincho {
        gothic_acute_and_valid(&cur_glyph, store)
    } else {
        (0, true)
    };

    for _round in 0..12 {
        if cur_rep.naturalness.tilted_stems == 0 {
            break;
        }
        let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
        let mut target_indices: Vec<usize> = Vec::new();
        for d in &nat.defects {
            if d.kind != moji_kage_format::DefectKind::TiltedStem {
                continue;
            }
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            if matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Stroke(_)))
                && !target_indices.contains(&entry_idx)
            {
                target_indices.push(entry_idx);
            }
        }
        if target_indices.is_empty() {
            break;
        }

        let mut improved_round = false;
        for entry_idx in target_indices {
            let Some(KageEntry::Stroke(orig)) = cur_glyph.entries.get(entry_idx).cloned() else {
                continue;
            };
            if orig.kind != StrokeKind::Straight || orig.points.len() < 2 {
                continue;
            }
            let old_p0 = orig.points[0];
            let old_p1 = orig.points[1];
            let adx = (old_p1.x - old_p0.x).abs();
            let ady = (old_p1.y - old_p0.y).abs();
            let is_h = adx > ady;

            let mut targets: Vec<f32> = if is_h {
                vec![
                    ((old_p0.y + old_p1.y) * 0.5).round(),
                    old_p0.y.round(),
                    old_p1.y.round(),
                ]
            } else {
                vec![
                    ((old_p0.x + old_p1.x) * 0.5).round(),
                    old_p0.x.round(),
                    old_p1.x.round(),
                ]
            };
            // Include neighbor horizontal/vertical bar coordinates within 5u as snap targets.
            let ref_coord = if is_h {
                0.5 * (old_p0.y + old_p1.y)
            } else {
                0.5 * (old_p0.x + old_p1.x)
            };
            for (j, ent) in cur_glyph.entries.iter().enumerate() {
                if j == entry_idx {
                    continue;
                }
                if let KageEntry::Stroke(os) = ent
                    && os.kind == StrokeKind::Straight
                    && os.points.len() >= 2
                {
                    let (op0, op1) = (os.points[0], os.points[1]);
                    if is_h && (op1.y - op0.y).abs() <= 2.0 && (op1.x - op0.x).abs() >= 14.0 {
                        let ny = (0.5 * (op0.y + op1.y)).round();
                        if (ny - ref_coord).abs() <= 5.0 {
                            targets.push(ny);
                        }
                    } else if !is_h
                        && (op1.x - op0.x).abs() <= 2.0
                        && (op1.y - op0.y).abs() >= 14.0
                    {
                        let nx = (0.5 * (op0.x + op1.x)).round();
                        if (nx - ref_coord).abs() <= 5.0 {
                            targets.push(nx);
                        }
                    }
                }
            }
            let snap_iou_slack =
                if cur_rep.status == TriageStatus::HighConfidence && cur_rep.iou >= 0.82 {
                    0.015
                } else {
                    0.008
                };

            let mut seen_t: Vec<i32> = Vec::new();
            let mut best_win: Option<(KageGlyph, QualityReport, usize)> = None;
            for tv in targets {
                if !seen_t.contains(&(tv as i32)) {
                    seen_t.push(tv as i32);
                } else {
                    continue;
                }
                let mut trial = cur_glyph.clone();
                if let Some(KageEntry::Stroke(s)) = trial.entries.get_mut(entry_idx) {
                    if is_h {
                        s.points[0].y = tv;
                        s.points[1].y = tv;
                        s.head = sanitize_horiz_ornament(s.head);
                        s.tail = sanitize_horiz_ornament(s.tail);
                    } else {
                        s.points[0].x = tv;
                        s.points[1].x = tv;
                    }
                }
                // Co-move attached endpoints of other top-level strokes within 8.0u.
                for (j, ent) in trial.entries.iter_mut().enumerate() {
                    if j == entry_idx {
                        continue;
                    }
                    let KageEntry::Stroke(os) = ent else {
                        continue;
                    };
                    if os.points.len() < 2 {
                        continue;
                    }
                    let last = os.points.len() - 1;
                    for &ep_idx in &[0usize, last] {
                        let ep = os.points[ep_idx];
                        if ep.dist(old_p0) <= 8.0 || ep.dist(old_p1) <= 8.0 {
                            if is_h {
                                os.points[ep_idx].y = tv;
                            } else {
                                os.points[ep_idx].x = tv;
                            }
                        }
                    }
                }
                let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                    continue;
                };
                let cand_rep = evaluate_kage(target, &parsed, store, style);
                if cand_rep.naturalness.p0_count > cur_rep.naturalness.p0_count
                    || cand_rep.naturalness.p1_count >= cur_rep.naturalness.p1_count
                    || !topo_non_regression(&cand_rep, &cur_rep)
                    || !no_triage_demotion(cur_rep.status, cand_rep.status)
                {
                    continue;
                }
                if cand_rep.iou + snap_iou_slack < cur_rep.iou
                    || cand_rep.local_worst_tile_err
                        > (cur_rep.local_worst_tile_err + 0.04).max(0.28)
                {
                    continue;
                }
                if let Some((_, ref br, _)) = best_win
                    && cand_rep.iou <= br.iou
                {
                    continue;
                }
                let cand_ga = if style == FontStyle::Mincho {
                    let (ga, valid) = gothic_acute_and_valid(&parsed, store);
                    if !valid || ga > cur_ga {
                        continue;
                    }
                    ga
                } else {
                    0
                };
                best_win = Some((parsed, cand_rep, cand_ga));
            }
            // Traditional rising-right slanted stroke (`提`): try gentle QuadCurve if flat-snapping fails IoU guard.
            let dx_s = old_p1.x - old_p0.x;
            let dy_s = old_p1.y - old_p0.y;
            let ang_s = dy_s.abs().atan2(dx_s.abs()).to_degrees();
            if best_win.is_none() && dx_s > 0.0 && dy_s < 0.0 && (4.5..=11.0).contains(&ang_s) {
                let mid0 = old_p0.lerp(old_p1, 0.5);
                let mids = [mid0, Point::new(mid0.x, (mid0.y + 1.5).clamp(2.0, 198.0))];
                for mid in mids {
                    for (h, t) in [(0u32, 7u32), (0u32, 0u32)] {
                        let mut trial = cur_glyph.clone();
                        trial.entries[entry_idx] = KageEntry::Stroke(KageStroke {
                            kind: StrokeKind::Curve,
                            narrow: orig.narrow,
                            head: h,
                            tail: t,
                            points: vec![old_p0, mid, old_p1],
                        });
                        let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                            continue;
                        };
                        let cand_rep = evaluate_kage(target, &parsed, store, style);
                        if cand_rep.naturalness.p0_count != 0
                            || cand_rep.naturalness.tilted_stems
                                >= cur_rep.naturalness.tilted_stems
                            || cand_rep.naturalness.p1_count >= cur_rep.naturalness.p1_count
                            || !topo_non_regression(&cand_rep, &cur_rep)
                            || !no_triage_demotion(cur_rep.status, cand_rep.status)
                            || cand_rep.iou + 0.004 < cur_rep.iou
                        {
                            continue;
                        }
                        if style == FontStyle::Mincho {
                            let (ga, valid) = gothic_acute_and_valid(&parsed, store);
                            if !valid || ga > 0 {
                                continue;
                            }
                            if best_win.as_ref().is_none_or(|(_, br, _)| cand_rep.iou > br.iou) {
                                best_win = Some((parsed, cand_rep, ga));
                            }
                        } else if best_win.as_ref().is_none_or(|(_, br, _)| cand_rep.iou > br.iou) {
                            best_win = Some((parsed, cand_rep, 0));
                        }
                    }
                }
            }
            if let Some((wg, wr, wga)) = best_win {
                cur_glyph = wg;
                cur_rep = wr;
                cur_ga = wga;
                improved_round = true;
                break;
            }
        }
        if !improved_round {
            break;
        }
    }

    (cur_glyph, cur_rep)
}

/// Pass D: Relax sharp Curve/Cubic/Bend strokes that cause Gothic acute outline reversals.
fn repair_gothic_acute_strokes(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    if style != FontStyle::Mincho {
        return (cur_glyph, cur_rep);
    }
    let (mut cur_ga, cur_valid) = gothic_acute_and_valid(&cur_glyph, store);
    if !cur_valid || cur_ga == 0 {
        return (cur_glyph, cur_rep);
    }

    let mut offenders: Vec<usize> = Vec::new();
    for (i, ent) in cur_glyph.entries.iter().enumerate() {
        let KageEntry::Stroke(s) = ent else {
            continue;
        };
        if !matches!(
            s.kind,
            StrokeKind::Curve | StrokeKind::Cubic | StrokeKind::Bend | StrokeKind::Otsu
        ) {
            continue;
        }
        let single = KageGlyph {
            entries: vec![ent.clone()],
        };
        let (sga, _) = gothic_acute_and_valid(&single, store);
        if sga > 0 {
            offenders.push(i);
        }
    }

    for entry_idx in offenders {
        if cur_ga == 0 {
            break;
        }
        let Some(KageEntry::Stroke(orig)) = cur_glyph.entries.get(entry_idx).cloned() else {
            continue;
        };
        let mut trial_glyphs: Vec<KageGlyph> = Vec::new();
        match orig.kind {
            StrokeKind::Curve if orig.points.len() >= 3 => {
                let (p0, p1, p2) = (orig.points[0], orig.points[1], orig.points[2]);
                let mid = p0.lerp(p2, 0.5);
                for f in [0.35f32, 0.60f32] {
                    let mut s = orig.clone();
                    s.points[1] = p1.lerp(mid, f);
                    let mut g = cur_glyph.clone();
                    g.entries[entry_idx] = KageEntry::Stroke(s);
                    trial_glyphs.push(g);
                }
                if perp_dist_to_segment(p1, p0, p2).0 <= 10.0 {
                    let (mut head, mut tail) = (orig.head, orig.tail);
                    if (p2.y - p0.y).abs() <= 6.0 {
                        head = sanitize_horiz_ornament(head);
                        tail = sanitize_horiz_ornament(tail);
                    }
                    let s = KageStroke {
                        kind: StrokeKind::Straight,
                        narrow: orig.narrow,
                        head,
                        tail,
                        points: vec![p0, p2],
                    };
                    let mut g = cur_glyph.clone();
                    g.entries[entry_idx] = KageEntry::Stroke(s);
                    trial_glyphs.push(g);
                }
            }
            StrokeKind::Cubic if orig.points.len() >= 4 => {
                let (p0, c1, c2, p3) = (
                    orig.points[0],
                    orig.points[1],
                    orig.points[2],
                    orig.points[3],
                );
                let l1 = p0.lerp(p3, 1.0 / 3.0);
                let l2 = p0.lerp(p3, 2.0 / 3.0);
                for f in [0.35f32, 0.60f32] {
                    let mut s = orig.clone();
                    s.points[1] = c1.lerp(l1, f);
                    s.points[2] = c2.lerp(l2, f);
                    let mut g = cur_glyph.clone();
                    g.entries[entry_idx] = KageEntry::Stroke(s);
                    trial_glyphs.push(g);
                }
                let s = KageStroke {
                    kind: StrokeKind::Curve,
                    narrow: orig.narrow,
                    head: orig.head,
                    tail: orig.tail,
                    points: vec![p0, c1.lerp(c2, 0.5), p3],
                };
                let mut g = cur_glyph.clone();
                g.entries[entry_idx] = KageEntry::Stroke(s);
                trial_glyphs.push(g);
            }
            StrokeKind::Bend if orig.points.len() >= 3 => {
                let (p0, p1, p2) = (orig.points[0], orig.points[1], orig.points[2]);
                let mid = p0.lerp(p2, 0.5);
                for f in [0.15f32, 0.30f32] {
                    let mut s = orig.clone();
                    s.points[1] = p1.lerp(mid, f);
                    let mut g = cur_glyph.clone();
                    g.entries[entry_idx] = KageEntry::Stroke(s);
                    trial_glyphs.push(g);
                }
                let mut s1 = KageStroke {
                    kind: StrokeKind::Straight,
                    narrow: orig.narrow,
                    head: orig.head,
                    tail: 2,
                    points: vec![p0, p1],
                };
                let mut s2 = KageStroke {
                    kind: StrokeKind::Straight,
                    narrow: orig.narrow,
                    head: 2,
                    tail: orig.tail,
                    points: vec![p1, p2],
                };
                if (p1.y - p0.y).abs() <= 6.0 {
                    s1.head = sanitize_horiz_ornament(s1.head);
                    s1.tail = sanitize_horiz_ornament(s1.tail);
                }
                if (p2.y - p1.y).abs() <= 6.0 {
                    s2.head = sanitize_horiz_ornament(s2.head);
                    s2.tail = sanitize_horiz_ornament(s2.tail);
                }
                let mut g = cur_glyph.clone();
                g.entries[entry_idx] = KageEntry::Stroke(s1);
                g.entries.insert(entry_idx + 1, KageEntry::Stroke(s2));
                trial_glyphs.push(g);
            }
            StrokeKind::Otsu if orig.points.len() >= 3 => {
                let p0 = orig.points[0];
                let last = orig.points.len() - 1;
                let p_end = orig.points[last];
                let mid = p0.lerp(p_end, 0.5);
                for f in [0.25f32, 0.50f32] {
                    let mut s = orig.clone();
                    for cp in &mut s.points[1..last] {
                        *cp = cp.lerp(mid, f);
                    }
                    let mut g = cur_glyph.clone();
                    g.entries[entry_idx] = KageEntry::Stroke(s);
                    trial_glyphs.push(g);
                }
            }
            _ => continue,
        }

        let mut best_win: Option<(KageGlyph, QualityReport, usize)> = None;
        for trial in trial_glyphs {
            let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                continue;
            };
            let (cand_ga, cand_valid) = gothic_acute_and_valid(&parsed, store);
            if !cand_valid || cand_ga >= cur_ga {
                continue;
            }
            let cand_rep = evaluate_kage(target, &parsed, store, style);
            if cand_rep.naturalness.p0_count > cur_rep.naturalness.p0_count
                || cand_rep.naturalness.p1_count > cur_rep.naturalness.p1_count
                || !topo_non_regression(&cand_rep, &cur_rep)
                || !no_triage_demotion(cur_rep.status, cand_rep.status)
                || cand_rep.iou + 0.010 < cur_rep.iou
            {
                continue;
            }
            if let Some((_, ref br, bga)) = best_win
                && (cand_ga > bga || (cand_ga == bga && cand_rep.iou <= br.iou))
            {
                continue;
            }
            best_win = Some((parsed, cand_rep, cand_ga));
        }
        if let Some((wg, wr, wga)) = best_win {
            cur_glyph = wg;
            cur_rep = wr;
            cur_ga = wga;
        }
    }

    (cur_glyph, cur_rep)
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

    let try_stage = |cur_g: &mut KageGlyph,
                     cur_r: &mut QualityReport,
                     staged: KageGlyph,
                     allow_p1_only_gain: bool| {
        if staged == *cur_g {
            return;
        }
        let Ok(parsed) = parse_kage_doc(&staged.to_kage_string()) else {
            return;
        };
        let stage_rep = evaluate_kage(target, &parsed, store, style);
        // Hard non-regression on P0 defects.
        if stage_rep.naturalness.p0_count > cur_r.naturalness.p0_count {
            return;
        }
        let no_demotion = no_triage_demotion(cur_r.status, stage_rep.status);
        let old_p = count_kage_pathologies(cur_g).total();
        let new_p = count_kage_pathologies(&parsed).total();
        let p0_drop = stage_rep.naturalness.p0_count < cur_r.naturalness.p0_count;
        let p0_dropped_n = cur_r
            .naturalness
            .p0_count
            .saturating_sub(stage_rep.naturalness.p0_count);
        let p1_drop = stage_rep.naturalness.p0_count == cur_r.naturalness.p0_count
            && stage_rep.naturalness.p1_count < cur_r.naturalness.p1_count;
        let clean_gain = p0_drop
            || new_p < old_p
            || parsed.entries.len() < cur_g.entries.len()
            || (allow_p1_only_gain && p1_drop);
        let topo_ok = topo_non_regression(&stage_rep, cur_r);
        let iou_slack = if p0_dropped_n >= 2 {
            0.030
        } else if p0_drop {
            0.016
        } else if new_p < old_p {
            0.008
        } else {
            0.004
        };
        let iou_ok = stage_rep.iou >= cur_r.iou - iou_slack
            || (stage_rep.topology.errors() < cur_r.topology.errors()
                && stage_rep.iou >= cur_r.iou - 0.008);
        if no_demotion
            && topo_ok
            && iou_ok
            && (clean_gain || stage_rep.composite_score >= cur_r.composite_score)
        {
            *cur_g = parsed;
            *cur_r = stage_rep;
        }
    };

    let s1 = canonicalize_axis_and_ornaments(&cur_glyph);
    try_stage(&mut cur_glyph, &mut cur_rep, s1, true);

    if cur_rep.naturalness.reversed_strokes > 0
        || cur_rep.naturalness.illegal_horiz_ornaments > 0
    {
        let (syn_g, syn_r) =
            repair_syntax_p0_per_stroke(target, &cur_glyph, &cur_rep, store, style);
        cur_glyph = syn_g;
        cur_rep = syn_r;
    }

    let s2 = canonicalize_merges_and_dups(&cur_glyph);
    try_stage(&mut cur_glyph, &mut cur_rep, s2, true);

    let s3 = canonicalize_connected_ornaments(&cur_glyph, store);
    try_stage(&mut cur_glyph, &mut cur_rep, s3, true);

    let (hp_g, hp_r) = repair_hairpin_strokes(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = hp_g;
    cur_rep = hp_r;

    let (mp_g, mp_r) = repair_micro_patches_per_stroke(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = mp_g;
    cur_rep = mp_r;

    let (pruned_g, pruned_r) = prune_p0_patch_strokes(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = pruned_g;
    cur_rep = pruned_r;

    // Re-check connected ornaments after removing patch strokes (may expose clean walls).
    let s4 = canonicalize_connected_ornaments(&cur_glyph, store);
    try_stage(&mut cur_glyph, &mut cur_rep, s4, true);

    // Phase 1 (v0.5.0) surgical per-stroke P0/P1 and Gothic-acute polish passes.
    let (ur_g, ur_r) =
        repair_uroko_and_vert_top_per_stroke(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = ur_g;
    cur_rep = ur_r;

    let (st_g, st_r) =
        repair_tiny_line_stubs_per_stroke(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = st_g;
    cur_rep = st_r;

    let (ti_g, ti_r) = snap_tilted_stems_per_stroke(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = ti_g;
    cur_rep = ti_r;

    let (ga_g, ga_r) = repair_gothic_acute_strokes(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = ga_g;
    cur_rep = ga_r;

    let s5 = canonicalize_wild_cubics(&cur_glyph);
    try_stage(&mut cur_glyph, &mut cur_rep, s5, false);

    // Integer coordinate rounding (only if zero P0/topology regression and IoU within 0.005).
    let s6 = canonicalize_integer_coords(&cur_glyph);
    if s6 != cur_glyph
        && let Ok(parsed) = parse_kage_doc(&s6.to_kage_string())
    {
        let r6 = evaluate_kage(target, &parsed, store, style);
        if r6.naturalness.p0_count <= cur_rep.naturalness.p0_count
            && r6.topology.errors() <= cur_rep.topology.errors()
            && r6.iou >= cur_rep.iou - 0.005
        {
            cur_glyph = parsed;
            cur_rep = r6;
        }
    }

    (cur_glyph, cur_rep)
}

fn is_better_p0_candidate(
    cand: &(KageGlyph, QualityReport),
    best: &(KageGlyph, QualityReport),
) -> bool {
    let (_, cr) = cand;
    let (_, br) = best;
    if cr.naturalness.p0_count != br.naturalness.p0_count {
        return cr.naturalness.p0_count < br.naturalness.p0_count;
    }
    let ch = cr.status == TriageStatus::HighConfidence;
    let bh = br.status == TriageStatus::HighConfidence;
    if ch != bh {
        return ch;
    }
    cr.iou > br.iou + 1e-4
}

pub fn repair_stubborn_p0_with_repolish(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> Option<(KageGlyph, QualityReport)> {
    let orig_rep = evaluate_kage(target, glyph, store, style);
    if orig_rep.naturalness.p0_count == 0 {
        return None;
    }
    let orig_gc = if style == FontStyle::Mincho {
        gothic_counter_count(glyph, store).0
    } else {
        0
    };

    let finish_and_validate = |cand_g: KageGlyph| -> Option<(KageGlyph, QualityReport)> {
        let Ok(parsed_in) = parse_kage_doc(&cand_g.to_kage_string()) else {
            return None;
        };
        let (dir_g, dir_r) = canonicalize_if_acceptable(target, &parsed_in, store, style);
        let (pol_g, _) = crate::optimizer::polish_final_mincho_v2(target, &dir_g, store, style);
        let (mut fin_g, mut fin_r) = canonicalize_if_acceptable(target, &pol_g, store, style);
        if dir_r.naturalness.p0_count < orig_rep.naturalness.p0_count
            && dir_r.topology.errors() <= orig_rep.topology.errors()
            && (fin_r.topology.errors() > orig_rep.topology.errors()
                || is_better_p0_candidate(
                    &(dir_g.clone(), dir_r.clone()),
                    &(fin_g.clone(), fin_r.clone()),
                ))
        {
            fin_g = dir_g;
            fin_r = dir_r;
        }
        if fin_r.topology.errors() > orig_rep.topology.errors() {
            let (tr_g, tr_r) =
                crate::repair::repair_topology(target, fin_g.clone(), fin_r.clone(), store, style);
            let (tc_g, tc_r) = canonicalize_if_acceptable(target, &tr_g, store, style);
            if tc_r.naturalness.p0_count < orig_rep.naturalness.p0_count
                && tc_r.topology.errors() <= orig_rep.topology.errors()
            {
                fin_g = tc_g;
                fin_r = tc_r;
            } else if tr_r.naturalness.p0_count < orig_rep.naturalness.p0_count
                && tr_r.topology.errors() <= orig_rep.topology.errors()
            {
                fin_g = tr_g;
                fin_r = tr_r;
            }
        }
        if style == FontStyle::Mincho
            && (fin_r.topology.errors() > orig_rep.topology.errors()
                || (orig_gc > 0 && gothic_counter_count(&fin_g, store).0 == 0))
        {
            let (sealed_g, _, _) = crate::cross_style_repair::repair_cross_style_junctions_and_counters(
                target,
                None,
                &fin_g,
                store,
                3,
            );
            let (sc_g, sc_r) = canonicalize_if_acceptable(target, &sealed_g, store, style);
            if sc_r.naturalness.p0_count < orig_rep.naturalness.p0_count
                && sc_r.topology.errors() <= fin_r.topology.errors()
            {
                fin_g = sc_g;
                fin_r = sc_r;
            }
        }
        let gothic_ok = style != FontStyle::Mincho || gothic_acute_and_valid(&fin_g, store).1;
        if fin_r.naturalness.p0_count < orig_rep.naturalness.p0_count
            && fin_r.topology.errors() <= orig_rep.topology.errors()
            && fin_r.iou + 0.055 >= orig_rep.iou
            && gothic_ok
        {
            Some((fin_g, fin_r))
        } else {
            None
        }
    };

    let mut best: Option<(KageGlyph, QualityReport)> = None;
    let update_best = |best: &mut Option<(KageGlyph, QualityReport)>,
                       cand: (KageGlyph, QualityReport)| {
        if best.as_ref().is_none_or(|b| is_better_p0_candidate(&cand, b)) {
            *best = Some(cand);
        }
    };

    // Strategy 1: Batch relaxed prune -> repolish.
    let (pruned_g, pruned_r) =
        prune_p0_patch_strokes_inner(target, glyph, &orig_rep, store, style, true);
    if pruned_r.naturalness.p0_count < orig_rep.naturalness.p0_count
        && let Some(cand) = finish_and_validate(pruned_g.clone())
    {
        update_best(&mut best, cand);
    }

    // Strategy 2: Selective single-99: unwrap fallback if component-owned P0 remains.
    if best.as_ref().is_none_or(|(_, r)| r.naturalness.p0_count > 0) {
        let seed_g = best
            .as_ref()
            .map(|(g, _)| g.clone())
            .or_else(|| {
                (pruned_r.naturalness.p0_count < orig_rep.naturalness.p0_count)
                    .then(|| pruned_g.clone())
            })
            .unwrap_or_else(|| glyph.clone());
        let expanded = moji_kage_format::doc::expand_doc_glyph(&seed_g, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&seed_g, store);
        let mut comp_indices: Vec<usize> = Vec::new();
        for d in &nat.defects {
            if !matches!(
                d.kind,
                moji_kage_format::DefectKind::BuriedPatchStroke
                    | moji_kage_format::DefectKind::InteriorUroko
                    | moji_kage_format::DefectKind::SplitBarUroko
                    | moji_kage_format::DefectKind::HairpinOrLoop
            ) {
                continue;
            }
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            if matches!(seed_g.entries.get(entry_idx), Some(KageEntry::Component(_)))
                && !comp_indices.contains(&entry_idx)
            {
                comp_indices.push(entry_idx);
                if comp_indices.len() >= 2 {
                    break;
                }
            }
        }
        for entry_idx in comp_indices {
            let Some(unwrapped) = unwrap_single_component_entry(&seed_g, entry_idx, store) else {
                continue;
            };
            let Ok(uw_parsed) = parse_kage_doc(&unwrapped.to_kage_string()) else {
                continue;
            };
            let uw_rep = evaluate_kage(target, &uw_parsed, store, style);
            let (g1, r1) =
                repair_uroko_and_vert_top_per_stroke(target, &uw_parsed, &uw_rep, store, style);
            let (g2, r2) = repair_hairpin_strokes(target, &g1, &r1, store, style);
            let (g3, r3) = prune_p0_patch_strokes_inner(target, &g2, &r2, store, style, true);
            if r3.naturalness.p0_count < orig_rep.naturalness.p0_count
                && let Some(cand) = finish_and_validate(g3.clone())
            {
                update_best(&mut best, cand);
            }
            if r3.naturalness.p0_count > 0 {
                let uw_exp = moji_kage_format::doc::expand_doc_glyph(&g3, store, 12);
                let uw_nat = moji_kage_format::analyze_kage_doc(&g3, store);
                let mut uw_buried: Vec<(f32, usize)> = Vec::new();
                for d in &uw_nat.defects {
                    if d.kind != moji_kage_format::DefectKind::BuriedPatchStroke {
                        continue;
                    }
                    let Some(&bidx) = uw_exp.source_entry_indices.get(d.stroke_index) else {
                        continue;
                    };
                    if let Some(KageEntry::Stroke(s)) = g3.entries.get(bidx)
                        && !uw_buried.iter().any(|&(_, i)| i == bidx)
                    {
                        uw_buried.push((polyline_length(&s.points), bidx));
                    }
                }
                uw_buried.sort_by(|a, b| a.0.total_cmp(&b.0).then_with(|| b.1.cmp(&a.1)));
                uw_buried.truncate(4);
                for (_, bidx) in uw_buried {
                    if g3.entries.len() <= 1 {
                        break;
                    }
                    let mut trial = g3.clone();
                    trial.entries.remove(bidx);
                    if let Some(cand) = finish_and_validate(trial) {
                        update_best(&mut best, cand);
                    }
                }
            }
        }
    }

    // Strategy 3: One-by-one buried-patch delete / covering raw-stroke trim-or-delete -> repolish fallback.
    let mut cur_g = best
        .as_ref()
        .map(|(g, _)| g.clone())
        .unwrap_or_else(|| glyph.clone());
    let mut cur_p0 = best
        .as_ref()
        .map(|(_, r)| r.naturalness.p0_count)
        .unwrap_or(orig_rep.naturalness.p0_count);

    for _round in 0..4 {
        if cur_p0 == 0 || cur_g.entries.len() <= 1 {
            break;
        }
        let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_g, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&cur_g, store);
        let mut trials: Vec<(f32, KageGlyph)> = Vec::new();
        let mut seen_raw: Vec<usize> = Vec::new();
        for d in &nat.defects {
            if d.kind != moji_kage_format::DefectKind::BuriedPatchStroke {
                continue;
            }
            let Some(&entry_idx) = expanded.source_entry_indices.get(d.stroke_index) else {
                continue;
            };
            match cur_g.entries.get(entry_idx) {
                Some(KageEntry::Stroke(s)) if !seen_raw.contains(&entry_idx) => {
                    seen_raw.push(entry_idx);
                    let mut trial = cur_g.clone();
                    trial.entries.remove(entry_idx);
                    trials.push((polyline_length(&s.points), trial));
                }
                Some(KageEntry::Component(_)) => {
                    if let Some(exp_s) = expanded.strokes.get(d.stroke_index) {
                        let comp_poly = expanded_stroke_points(exp_s);
                        if !comp_poly.is_empty() {
                            for (j, entry) in cur_g.entries.iter().enumerate() {
                                if let KageEntry::Stroke(rs) = entry
                                    && polyline_length(&rs.points) < 120.0
                                    && rs.points.len() >= 2
                                    && !seen_raw.contains(&j)
                                {
                                    let p0 = rs.points[0];
                                    let pm = rs.points[rs.points.len() / 2];
                                    let p1 = *rs.points.last().unwrap();
                                    let hit = min_dist_to_polyline(p0, &comp_poly) <= 6.5
                                        || min_dist_to_polyline(pm, &comp_poly) <= 6.5
                                        || min_dist_to_polyline(p1, &comp_poly) <= 6.5;
                                    if hit {
                                        seen_raw.push(j);
                                        let len = polyline_length(&rs.points);
                                        for trimmed in
                                            try_trim_raw_straight_from_comp(&cur_g, j, &comp_poly)
                                        {
                                            trials.push((len - 1.0, trimmed));
                                        }
                                        let mut del = cur_g.clone();
                                        del.entries.remove(j);
                                        trials.push((len, del));
                                    }
                                }
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        if trials.is_empty() {
            break;
        }
        trials.sort_by(|a, b| a.0.total_cmp(&b.0));
        trials.truncate(8);

        let mut improved_round = false;
        for (_, trial) in trials {
            if let Some(cand) = finish_and_validate(trial)
                && cand.1.naturalness.p0_count < cur_p0
            {
                cur_p0 = cand.1.naturalness.p0_count;
                cur_g = cand.0.clone();
                update_best(&mut best, cand);
                improved_round = true;
                break;
            }
        }
        if !improved_round {
            break;
        }
    }

    // Strategy 3B: Batch-delete buried raw gap-fillers + extend adjacent 99: component edge.
    if best.as_ref().is_none_or(|(_, r)| r.naturalness.p0_count > 0) {
        let base_g = best
            .as_ref()
            .map(|(g, _)| g.clone())
            .unwrap_or_else(|| glyph.clone());
        let expanded = moji_kage_format::doc::expand_doc_glyph(&base_g, store, 12);
        let nat = moji_kage_format::analyze_kage_doc(&base_g, store);
        let mut buried_raw: Vec<usize> = Vec::new();
        let mut buried_pts: Vec<Point> = Vec::new();
        for d in &nat.defects {
            if d.kind != moji_kage_format::DefectKind::BuriedPatchStroke {
                continue;
            }
            if let Some(&ei) = expanded.source_entry_indices.get(d.stroke_index)
                && matches!(base_g.entries.get(ei), Some(KageEntry::Stroke(_)))
                && !buried_raw.contains(&ei)
            {
                buried_raw.push(ei);
                buried_pts.push(Point::new(d.anchor[0] as f32, d.anchor[1] as f32));
            }
        }
        if !buried_raw.is_empty() && buried_raw.len() < base_g.entries.len() {
            // Try batch deleting all buried raw strokes at once (Strategy 3C step 1).
            let mut batch = base_g.clone();
            let mut rm = buried_raw.clone();
            rm.sort_unstable_by(|a, b| b.cmp(a));
            for ei in &rm {
                batch.entries.remove(*ei);
            }
            if let Some(cand) = finish_and_validate(batch.clone()) {
                update_best(&mut best, cand);
            }

            // If a 99: component is adjacent to the buried gap-fillers, try extending its edge while deleting them.
            if best.as_ref().is_none_or(|(_, r)| r.naturalness.p0_count > 0) {
                for (ci, entry) in base_g.entries.iter().enumerate() {
                    let KageEntry::Component(comp) = entry else {
                        continue;
                    };
                    let near = buried_pts.iter().any(|p| {
                        p.x >= comp.x1 - 14.0
                            && p.x <= comp.x2 + 14.0
                            && p.y >= comp.y1 - 14.0
                            && p.y <= comp.y2 + 14.0
                    });
                    if !near {
                        continue;
                    }
                    // Shift ci down after removals
                    let adj_ci = ci - rm.iter().filter(|&&r| r < ci).count();
                    for &delta in &[8.0f32, 12.0, 16.0, 20.0, 26.0] {
                        for edge in 0..4 {
                            let mut trial = batch.clone();
                            if let Some(KageEntry::Component(tc)) = trial.entries.get_mut(adj_ci) {
                                match edge {
                                    0 => tc.x1 = (tc.x1 - delta).clamp(-15.0, tc.x2 - 8.0),
                                    1 => tc.y1 = (tc.y1 - delta).clamp(-15.0, tc.y2 - 8.0),
                                    2 => tc.x2 = (tc.x2 + delta).clamp(tc.x1 + 8.0, 215.0),
                                    _ => tc.y2 = (tc.y2 + delta).clamp(tc.y1 + 8.0, 215.0),
                                }
                            }
                            if let Some(cand) = finish_and_validate(trial) {
                                update_best(&mut best, cand);
                                if best.as_ref().is_some_and(|(_, r)| r.naturalness.p0_count == 0) {
                                    break;
                                }
                            }
                        }
                        if best.as_ref().is_some_and(|(_, r)| r.naturalness.p0_count == 0) {
                            break;
                        }
                    }
                    if best.as_ref().is_some_and(|(_, r)| r.naturalness.p0_count == 0) {
                        break;
                    }
                }
            }

            // Strategy 3C step 2: Delete buried raw strokes + nudge nearest covering raw stroke point toward centroid.
            if best.as_ref().is_none_or(|(_, r)| r.naturalness.p0_count > 0) {
                let cx = buried_pts.iter().map(|p| p.x).sum::<f32>() / buried_pts.len() as f32;
                let cy = buried_pts.iter().map(|p| p.y).sum::<f32>() / buried_pts.len() as f32;
                let centroid = Point::new(cx, cy);
                let mut cover_cands: Vec<(f32, usize, usize)> = Vec::new();
                for (si, entry) in batch.entries.iter().enumerate() {
                    if let KageEntry::Stroke(rs) = entry {
                        for (pi, &pt) in rs.points.iter().enumerate() {
                            let d = pt.dist(centroid);
                            if d <= 28.0 {
                                cover_cands.push((d, si, pi));
                            }
                        }
                    }
                }
                cover_cands.sort_by(|a, b| a.0.total_cmp(&b.0));
                cover_cands.truncate(6);
                for (_, si, pi) in cover_cands {
                    for &(dx, dy) in &[
                        (-3.0f32, 0.0f32),
                        (3.0, 0.0),
                        (0.0, -3.0),
                        (0.0, 3.0),
                        (-6.0, 0.0),
                        (6.0, 0.0),
                        (0.0, -6.0),
                        (0.0, 6.0),
                    ] {
                        let mut trial = batch.clone();
                        if let Some(KageEntry::Stroke(rs)) = trial.entries.get_mut(si) {
                            rs.points[pi].x = (rs.points[pi].x + dx).clamp(2.0, 198.0);
                            rs.points[pi].y = (rs.points[pi].y + dy).clamp(2.0, 198.0);
                        }
                        if let Some(cand) = finish_and_validate(trial) {
                            update_best(&mut best, cand);
                            if best.as_ref().is_some_and(|(_, r)| r.naturalness.p0_count == 0) {
                                break;
                            }
                        }
                    }
                    if best.as_ref().is_some_and(|(_, r)| r.naturalness.p0_count == 0) {
                        break;
                    }
                }
            }
        }
    }

    best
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

    #[test]
    fn canonicalize_if_acceptable_purifies_gj008108_interior_uroko_and_patches() {
        let store = MemoryGlyphStore::new();
        let dirty_raw = "2:0:7:125.9:13.8:114.8:21.4:116.9:29.9$2:2:7:110.6:94:98.9:111.1:63.5:124.5$3:22:5:136:95.3:136.6:110.1:178.6:108.6$1:12:13:90.8:30.6:90.8:72.9$1:2:2:90.8:30.6:157.6:30.6$1:22:23:157.6:30.6:157.6:72.9$1:2:0:90.8:44.4:151.4:44.4$1:2:2:90.8:58.2:151.4:58.2$1:2:2:90.8:72.9:157.6:72.9$2:7:8:31.4:17:48.1:24.7:57.3:41.3$2:7:8:20.4:54.8:33.5:60.3:45.4:73.7$1:0:2:17.2:111.6:59.8:113.8$1:22:0:49.3:109.8:49.3:156.8$2:0:7:17.1:179.7:36.8:168.2:52.5:152.7$6:7:0:50.6:151.6:64.8:172.4:85.6:182.7:181.4:177.6$2:7:0:75:78.6:81.4:94.2:66.5:107.2$1:2:2:74.2:89.4:183.7:89.4$2:22:7:173.4:87.4:168.4:93.5:162.3:101.2$1:7:8:161.3:114.9:152.3:160.2$1:12:0:116.9:127.4:104.2:148.8$1:2:2:79.2:126.1:167.4:126.1$3:0:0:128.9:16.8:119.4:14.3:119.3:14.8$2:0:0:43.5:25.1:54.6:27.4:59.7:43.5$2:12:0:39.7:68.2:42.6:73.9:47:81.6$1:0:0:102.7:150.8:77.6:161.9$1:0:2:126.8:156.3:150.4:156.3$3:0:0:150.8:160.8:145.5:162.8:143:158.6$1:0:2:175.9:175.7:189.8:172.7";
        let dirty = parse_kage_doc(dirty_raw).unwrap();
        let before_nat = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert!(before_nat.p0_count >= 5);
        assert!(before_nat.interior_uroko >= 1);

        // Use the raster of GJ008108 itself as a stress test: purifying must strip the bad uroko,
        // orient reversed strokes, and prune buried/micro patches without needing a different ref.
        let ink = rasterize_doc_glyph(&dirty, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("GJ008108", ink, ScriptHint::Kanji, 0.67, 1, false);
        let (clean, rep) = canonicalize_if_acceptable(&target, &dirty, &store, FontStyle::Mincho);
        assert_eq!(
            rep.naturalness.interior_uroko, 0,
            "interior_uroko remained in {}",
            clean.to_kage_string()
        );
        assert_eq!(
            rep.naturalness.reversed_strokes, 0,
            "reversed_strokes remained in {}",
            clean.to_kage_string()
        );
        assert!(
            rep.naturalness.p0_count <= 1,
            "expected p0_count <= 1, got {:?}",
            rep.naturalness
        );
    }

    #[test]
    fn canonicalize_if_acceptable_repairs_hairpin_without_deleting() {
        let store = MemoryGlyphStore::new();
        // Hairpin quad with chord=30 (50->80) and folded control (120,160): chord/len ~0.22 < 0.35.
        let dirty = parse_kage_doc("1:2:0:40:60:160:60$2:0:0:50:110:120:160:80:110").unwrap();
        let before_nat = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before_nat.hairpin_or_loops, 1, "fixture must have hairpin");

        // Reference has the unfolded stroke of length 30 so unfolding preserves IoU cleanly.
        let ref_g = parse_kage_doc("1:2:0:40:60:160:60$1:0:0:50:110:80:110").unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("hp_fix", ref_ink, ScriptHint::Kanji, 0.2, 1, false);

        let (out, rep) = canonicalize_if_acceptable(&target, &dirty, &store, FontStyle::Mincho);
        assert_eq!(
            out.entries.len(),
            2,
            "hairpin stroke should be repaired in place, not deleted: {}",
            out.to_kage_string()
        );
        assert_eq!(
            rep.naturalness.p0_count, 0,
            "expected p0_count == 0, got {:?} in {}",
            rep.naturalness,
            out.to_kage_string()
        );
    }

    #[test]
    fn canonicalize_if_acceptable_repairs_short_folded_hairpin() {
        let store = MemoryGlyphStore::new();
        // Mirrors GJ008948 #21: p0=(37,70), p1=(50,75), p2=(32,65) -> chord ~7.1, longest span ~20.6.
        let dirty = parse_kage_doc("1:2:0:40:40:160:40$2:0:0:37:70:50:75:32:65").unwrap();
        let before_nat = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before_nat.hairpin_or_loops, 1, "fixture must have hairpin");

        // Reference matches the longest span (32,65)->(50,75).
        let ref_g = parse_kage_doc("1:2:0:40:40:160:40$1:0:0:32:65:50:75").unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("hp_short", ref_ink, ScriptHint::Kanji, 0.2, 1, false);

        let (out, rep) = canonicalize_if_acceptable(&target, &dirty, &store, FontStyle::Mincho);
        assert_eq!(
            out.entries.len(),
            2,
            "short hairpin should be repaired via longest span: {}",
            out.to_kage_string()
        );
        assert_eq!(
            rep.naturalness.p0_count, 0,
            "expected p0_count == 0, got {:?} in {}",
            rep.naturalness,
            out.to_kage_string()
        );
    }

    #[test]
    fn pass_a_fixes_interior_uroko_per_stroke_without_mutating_components() {
        let mut store = MemoryGlyphStore::new();
        // Right vertical wall at x=150; raw horizontal bar stops inside with tail=0 (InteriorUroko).
        store.insert("mock-box", "1:12:13:40:40:40:160$1:2:0:40:40:150:40$1:22:23:150:40:150:160$1:2:2:40:160:150:160");
        let dirty = parse_kage_doc("99:0:0:0:0:200:200:mock-box$1:2:0:40:100:150:100").unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before.interior_uroko, 1, "fixture must have interior_uroko");

        let ref_g = parse_kage_doc("99:0:0:0:0:200:200:mock-box$1:2:2:40:100:150:100").unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("uroko_fix", ref_ink, ScriptHint::Kanji, 0.0, 1, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);

        let (out, rep1) =
            repair_uroko_and_vert_top_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(rep1.naturalness.interior_uroko, 0);
        assert!(out.to_kage_string().contains("mock-box"));
    }

    #[test]
    fn pass_b_merges_collinear_stub_and_canonicalizes_dot_and_sweep() {
        let store = MemoryGlyphStore::new();
        // Horizontal main bar + tiny collinear tail stub + down-right dot stub + down-left sweep stub.
        let dirty = parse_kage_doc(
            "1:2:0:40:50:140:50$1:0:0:142:50:152:50$1:0:0:50:100:58:108$1:0:0:130:100:120:110",
        )
        .unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before.tiny_line_stubs, 3, "fixture must have 3 tiny stubs");

        // Reference matches real typography: continuous bar, canonical dot, and short sweep.
        let ref_g =
            parse_kage_doc("1:2:0:40:50:152:50$1:0:8:50:100:58:108$2:0:7:130:100:125:105:120:110")
                .unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("stub_fix", ref_ink, ScriptHint::Kanji, 0.1, 1, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);

        let (out, rep1) =
            repair_tiny_line_stubs_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert!(
            rep1.naturalness.tiny_line_stubs < before.tiny_line_stubs,
            "expected fewer tiny stubs: before={} after={} kage={}",
            before.tiny_line_stubs,
            rep1.naturalness.tiny_line_stubs,
            out.to_kage_string()
        );
        assert_eq!(rep1.naturalness.p0_count, 0);
    }

    #[test]
    fn pass_c_snaps_tilted_stem_and_comoves_attached_junction() {
        let store = MemoryGlyphStore::new();
        // Horizontal bar tilted ~4 deg (y=60 -> y=68 over dx=120) + attached vertical leg at (40,60).
        let dirty =
            parse_kage_doc("1:2:2:40:60:160:68$1:12:0:40:60:40:160$1:2:2:40:160:160:160").unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before.tilted_stems, 1, "fixture must have 1 tilted stem");

        let ref_g =
            parse_kage_doc("1:2:2:40:64:160:64$1:12:0:40:64:40:160$1:2:2:40:160:160:160").unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("tilt_fix", ref_ink, ScriptHint::Kanji, 0.0, 1, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);

        let (out, rep1) =
            snap_tilted_stems_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(
            rep1.naturalness.tilted_stems, 0,
            "expected tilted_stems == 0, got {}",
            out.to_kage_string()
        );
        // Verify vertical leg's top endpoint co-moved to match the snapped horizontal y.
        let (KageEntry::Stroke(h), KageEntry::Stroke(v)) = (&out.entries[0], &out.entries[1])
        else {
            panic!("expected strokes");
        };
        assert_eq!(h.points[0].y, h.points[1].y);
        assert_eq!(v.points[0].y, h.points[0].y);
    }

    #[test]
    fn pass_d_relaxes_sharp_curve_causing_gothic_acute_reversal() {
        let store = MemoryGlyphStore::new();
        // Tight folded bend/curve that creates a Gothic acute reversal.
        let dirty = parse_kage_doc("3:0:0:60:40:60:120:72:46").unwrap();
        let (ga0, valid0) = gothic_acute_and_valid(&dirty, &store);
        assert!(valid0);
        if ga0 == 0 {
            // Confirm repair_gothic_acute_strokes is a clean no-op when ga == 0.
            let ref_ink = rasterize_doc_glyph(&dirty, &store, StyleParams::mincho(), 128);
            let target = build_target_glyph("ga_noop", ref_ink, ScriptHint::Kanji, 0.2, 1, false);
            let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
            let (out, _) =
                repair_gothic_acute_strokes(&target, &dirty, &rep0, &store, FontStyle::Mincho);
            assert_eq!(out, dirty);
            return;
        }
        let ref_ink = rasterize_doc_glyph(&dirty, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("ga_fix", ref_ink, ScriptHint::Kanji, 0.2, 1, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        let (out, rep1) =
            repair_gothic_acute_strokes(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        let (ga1, valid1) = gothic_acute_and_valid(&out, &store);
        assert!(valid1);
        assert!(ga1 <= ga0);
        assert!(rep1.naturalness.p0_count <= rep0.naturalness.p0_count);
    }

    #[test]
    fn wave3b_repairs_illegal_horiz_ornament_without_introducing_uroko() {
        let store = MemoryGlyphStore::new();
        // Horizontal bar enclosed on the right with illegal tail=4.
        let dirty = parse_kage_doc(
            "1:12:13:40:40:40:160$1:2:2:40:40:160:40$1:22:23:160:40:160:160$1:0:4:40:100:155:100$1:2:2:40:160:160:160",
        )
        .unwrap();
        let ref_g = parse_kage_doc(
            "1:12:13:40:40:40:160$1:2:2:40:40:160:40$1:22:23:160:40:160:160$1:0:2:40:100:155:100$1:2:2:40:160:160:160",
        )
        .unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("ill_h", ref_ink, ScriptHint::Kanji, 0.2, 1, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        assert_eq!(rep0.naturalness.illegal_horiz_ornaments, 1);

        let (out, rep1) =
            repair_syntax_p0_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(rep1.naturalness.illegal_horiz_ornaments, 0, "got {}", out.to_kage_string());
        assert_eq!(rep1.naturalness.interior_uroko, 0);
        assert_eq!(rep1.naturalness.split_bar_uroko, 0);
        assert_eq!(rep1.naturalness.p0_count, 0);
    }

    #[test]
    fn wave3b_wall_snaps_interior_uroko_and_keeps_counter_sealed() {
        let store = MemoryGlyphStore::new();
        // Horizontal bar stops 7u short of right vertical wall (x=150) with tail=0.
        let dirty = parse_kage_doc(
            "1:12:13:40:40:40:160$1:2:2:40:40:150:40$1:22:23:150:40:150:160$1:0:0:40:100:143:100$1:2:2:40:160:150:160",
        )
        .unwrap();
        let ref_g = parse_kage_doc(
            "1:12:13:40:40:40:160$1:2:2:40:40:150:40$1:22:23:150:40:150:160$1:0:2:40:100:150:100$1:2:2:40:160:150:160",
        )
        .unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("wall_snap", ref_ink, ScriptHint::Kanji, 0.2, 2, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        assert_eq!(rep0.naturalness.interior_uroko, 1);

        let (out, rep1) =
            repair_uroko_and_vert_top_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(rep1.naturalness.interior_uroko, 0, "got {}", out.to_kage_string());
        assert_eq!(rep1.naturalness.p0_count, 0);
        assert_eq!(rep1.topology.opened_counters, 0);
    }

    #[test]
    fn wave3b_repairs_micro_patch_quad_and_bend_in_place() {
        let store = MemoryGlyphStore::new();
        // Short Quad with tail=0 (MicroPatch) + short Bend (MicroPatch).
        let dirty = parse_kage_doc(
            "1:0:0:30:100:170:100$2:0:0:60:40:64:44:69:48$3:0:0:120:40:126:40:126:48",
        )
        .unwrap();
        let ref_ink = rasterize_doc_glyph(&dirty, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("micro_fix", ref_ink, ScriptHint::Kanji, 0.1, 0, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        assert_eq!(rep0.naturalness.micro_patches, 2);

        let (out, rep1) =
            repair_micro_patches_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(rep1.naturalness.micro_patches, 0, "got {}", out.to_kage_string());
        assert_eq!(rep1.naturalness.p0_count, 0);
        assert!(out.entries.len() >= 3, "should repair in-place instead of deleting marks");
    }

    #[test]
    fn wave3b_splits_hairpin_quad_and_cubic_via_de_casteljau() {
        let store = MemoryGlyphStore::new();
        // Deep U-turn Quad and loop-like Cubic (both chord/len < 0.35).
        let dirty_q = parse_kage_doc("2:7:8:50:40:100:180:65:42").unwrap();
        let splits_q = split_hairpin_stroke(match &dirty_q.entries[0] {
            KageEntry::Stroke(s) => s,
            _ => unreachable!(),
        });
        assert!(!splits_q.is_empty());
        // Build a clean target matching the two-stroke U-turn (simulating real acgjm reference).
        let ref_q = parse_kage_doc(
            "2:7:32:50:40:67.5:89:74.6:103.9$2:32:8:74.6:103.9:87.8:131.7:65:42",
        )
        .unwrap();
        let ref_ink_q = rasterize_doc_glyph(&ref_q, &store, StyleParams::mincho(), 128);
        let target_q = build_target_glyph("hp_q", ref_ink_q, ScriptHint::Kanji, 0.1, 0, false);
        let rep0_q = evaluate_kage(&target_q, &dirty_q, &store, FontStyle::Mincho);
        assert!(rep0_q.naturalness.hairpin_or_loops >= 1);
        let (out_q, rep1_q) =
            repair_hairpin_strokes(&target_q, &dirty_q, &rep0_q, &store, FontStyle::Mincho);
        assert_eq!(
            rep1_q.naturalness.hairpin_or_loops, 0,
            "quad hairpin remained: {}",
            out_q.to_kage_string()
        );
        assert!(rep1_q.iou >= 0.95, "iou dropped too far: {}", rep1_q.iou);

        let dirty_c = parse_kage_doc("6:7:8:50:40:160:170:40:170:62:44").unwrap();
        let splits_c = split_hairpin_stroke(match &dirty_c.entries[0] {
            KageEntry::Stroke(s) => s,
            _ => unreachable!(),
        });
        assert!(!splits_c.is_empty());
        let mut ref_c = KageGlyph { entries: Vec::new() };
        for s in &splits_c[0] {
            ref_c.entries.push(KageEntry::Stroke(s.clone()));
        }
        let ref_ink_c = rasterize_doc_glyph(&ref_c, &store, StyleParams::mincho(), 128);
        let target_c = build_target_glyph("hp_c", ref_ink_c, ScriptHint::Kanji, 0.1, 0, false);
        let rep0_c = evaluate_kage(&target_c, &dirty_c, &store, FontStyle::Mincho);
        assert!(rep0_c.naturalness.hairpin_or_loops >= 1);
        let (out_c, rep1_c) =
            repair_hairpin_strokes(&target_c, &dirty_c, &rep0_c, &store, FontStyle::Mincho);
        assert_eq!(
            rep1_c.naturalness.hairpin_or_loops, 0,
            "cubic hairpin remained: {}",
            out_c.to_kage_string()
        );
    }

    #[test]
    fn wave3b_prunes_raw_patch_overlapping_component_stroke() {
        let mut store = MemoryGlyphStore::new();
        // Base component has a horizontal bar at y=100; a short redundant raw bar sits on top.
        store.insert("comp-bar", "1:0:0:20:100:180:100$1:0:0:100:20:100:180");
        let dirty = parse_kage_doc("99:0:0:0:0:200:200:comp-bar$1:0:0:60:101:85:101").unwrap();
        let ref_g = parse_kage_doc("99:0:0:0:0:200:200:comp-bar").unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("buried_comp", ref_ink, ScriptHint::Kanji, 0.2, 0, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        assert!(rep0.naturalness.buried_patches >= 1);

        let (out, rep1) =
            prune_p0_patch_strokes(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(
            rep1.naturalness.buried_patches, 0,
            "buried patch remained: {}",
            out.to_kage_string()
        );
        assert_eq!(out.entries.len(), 1);
        assert!(matches!(out.entries[0], KageEntry::Component(_)));
    }

    #[test]
    fn wave2_wild_cubic_clamped_below_35u() {
        let store = MemoryGlyphStore::new();
        // Mirrors GJ000586 [11]: chord > 50u with c2.y outside p0/p3 bbox by > 35u.
        let dirty =
            parse_kage_doc("6:0:7:107.2:67.8:131.2:73.2:176.9:26.6:166.9:79.7").unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert!(before.hairpin_or_loops >= 1, "fixture must be wild cubic");

        let clamped = canonicalize_wild_cubics(&dirty);
        let after = moji_kage_format::analyze_kage_doc(&clamped, &store).summary;
        assert_eq!(
            after.hairpin_or_loops, 0,
            "wild cubic remained after clamping: {}",
            clamped.to_kage_string()
        );
    }

    #[test]
    fn wave2_folded_bend_180_replaced_by_longest_leg() {
        let store = MemoryGlyphStore::new();
        // Mirrors GJ003736 [1]: folded 180-deg Bend with chord > 30u.
        let dirty = parse_kage_doc("3:32:7:107.8:170:88.3:168.9:174.2:158.9").unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before.hairpin_or_loops, 1, "fixture must be hairpin bend");

        let ref_g = parse_kage_doc("1:0:7:88.3:168.9:174.2:158.9").unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w2_fold180", ref_ink, ScriptHint::Kanji, 0.2, 0, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        let (out, rep1) =
            repair_hairpin_strokes(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(
            rep1.naturalness.hairpin_or_loops, 0,
            "folded bend hairpin remained: {}",
            out.to_kage_string()
        );
        assert!(rep1.iou >= 0.90, "expected high IoU, got {}", rep1.iou);
    }

    #[test]
    fn wave2_acute_bend_converted_to_curve() {
        let store = MemoryGlyphStore::new();
        // Mirrors GJ008537 [19]: Bend with cos_a ≈ -0.71 and chord/plen >= 0.36.
        let dirty = parse_kage_doc("3:2:7:78:24:88:35:66:34").unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before.hairpin_or_loops, 1, "fixture must be acute bend");

        let ref_g = parse_kage_doc("2:2:7:78:24:88:35:66:34").unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w2_acute_bend", ref_ink, ScriptHint::Kanji, 0.2, 0, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        let (out, rep1) =
            repair_hairpin_strokes(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(
            rep1.naturalness.hairpin_or_loops, 0,
            "acute bend hairpin remained: {}",
            out.to_kage_string()
        );
        assert!(rep1.iou >= 0.95, "expected near-exact IoU, got {}", rep1.iou);
    }

    #[test]
    fn wave2_component_uroko_selectively_unwrapped_and_fixed() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "bad-uroko-box",
            "1:12:13:40:40:40:160$1:2:0:40:40:150:40$1:22:23:150:40:150:160$1:2:2:40:160:150:160$1:2:0:40:100:150:100",
        );
        store.insert("clean-dot", "1:0:0:175:40:175:160");
        let dirty =
            parse_kage_doc("99:0:0:0:0:160:200:bad-uroko-box$99:0:0:0:0:200:200:clean-dot").unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before.interior_uroko, 1, "fixture must have interior_uroko in component");

        let ref_ink = rasterize_doc_glyph(&dirty, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w2_comp_uroko", ref_ink, ScriptHint::Kanji, 0.0, 1, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);

        let (out, rep1) =
            repair_uroko_and_vert_top_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(
            rep1.naturalness.interior_uroko, 0,
            "component interior_uroko remained: {}",
            out.to_kage_string()
        );
        assert!(
            out.entries
                .iter()
                .any(|e| matches!(e, KageEntry::Component(c) if c.name == "clean-dot")),
            "clean sibling component should remain intact: {}",
            out.to_kage_string()
        );
    }

    #[test]
    fn wave2_stubborn_buried_patch_repolished_recovers_topology() {
        let store = MemoryGlyphStore::new();
        let dirty = parse_kage_doc(
            "1:12:13:40:40:40:160$1:2:0:40:40:150:40$1:22:23:150:40:150:160$1:2:2:40:160:150:160$1:0:0:60:40.5:90:40.5",
        )
        .unwrap();
        let ref_g = parse_kage_doc(
            "1:12:13:40:40:40:160$1:2:0:40:40:150:40$1:22:23:150:40:150:160$1:2:2:40:160:150:160",
        )
        .unwrap();
        let ref_ink = rasterize_doc_glyph(&ref_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w2_buried", ref_ink, ScriptHint::Kanji, 0.0, 1, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        assert!(rep0.naturalness.buried_patches >= 1);

        let (out, rep1) =
            repair_stubborn_p0_with_repolish(&target, &dirty, &store, FontStyle::Mincho)
                .expect("expected stubborn buried-patch repair to succeed");
        assert_eq!(
            rep1.naturalness.buried_patches, 0,
            "buried patch remained: {}",
            out.to_kage_string()
        );
        assert_eq!(rep1.topology.errors(), 0);
        assert_eq!(out.entries.len(), 4);
    }

    #[test]
    fn wave3_smooth_bezier_refit_repairs_gj000598_looped_cubic() {
        let store = MemoryGlyphStore::new();
        // Real GJ000598 glyph: stroke [2] is a looped wild cubic hiding buried patch [11].
        let dirty = parse_kage_doc(
            "6:7:0:30:46:63:57.8:80.2:50:91:47$6:32:8:93.5:50:112:40:102:33:107:83$6:12:0:171.2:85:193:36:6:139:77:98$1:7:8:92:105:129:119$6:2:8:86:184:118:182:133:164:132:150.5$6:0:0:88.8:146.8:123:130.5:131.5:139.2:132.8:153$2:7:8:134:118:106:123:89:142$6:22:32:51.5:116:32.5:116.5:20:100:28:89$6:32:8:27:87:33.5:78:58:70:99.2:85$2:2:0:109.5:45:135.5:38:141.8:30$6:0:4:100:18:118:28.5:143:27:145.5:32.2$2:0:4:160:69:172:67:179:76$1:2:2:35:109:65:109$2:7:7:100.5:19:101:35:108:44",
        )
        .unwrap();
        let before = moji_kage_format::analyze_kage_doc(&dirty, &store).summary;
        assert_eq!(before.hairpin_or_loops, 1, "fixture must be looped cubic");

        let ref_ink = rasterize_doc_glyph(&dirty, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w3_gj000598", ref_ink, ScriptHint::Kanji, 0.2, 0, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        let (hp_out, hp_rep) =
            repair_hairpin_strokes(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(
            hp_rep.naturalness.hairpin_or_loops, 0,
            "looped cubic hairpin remained: {}",
            hp_out.to_kage_string()
        );
        let (out, rep1) =
            prune_p0_patch_strokes(&target, &hp_out, &hp_rep, &store, FontStyle::Mincho);
        assert_eq!(
            rep1.naturalness.p0_count, 0,
            "expected zero P0 after pruning exposed buried patch: {}",
            out.to_kage_string()
        );
        assert!(rep1.iou >= 0.96, "expected high IoU fidelity, got {}", rep1.iou);
        let (ga, valid) = gothic_acute_and_valid(&out, &store);
        assert!(
            valid && ga == 0,
            "expected valid Gothic with ga=0, got ga={ga} valid={valid}"
        );
    }

    #[test]
    fn wave3_tiny_stub_extend_clears_short_axis_stroke() {
        let store = MemoryGlyphStore::new();
        // Horizontal stub of length 12.0u paired with a vertical stem
        let dirty = parse_kage_doc("1:0:0:80:40:80:160$1:0:0:94:100:106:100").unwrap();
        let target_g = parse_kage_doc("1:0:0:80:40:80:160$1:0:0:92:100:108:100").unwrap();
        let ref_ink = rasterize_doc_glyph(&target_g, &store, StyleParams::mincho(), 128);
        let target = build_target_glyph("w3_stub_ext", ref_ink, ScriptHint::Kanji, 0.2, 0, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        assert_eq!(rep0.naturalness.tiny_line_stubs, 1);
        let (out, rep1) =
            repair_tiny_line_stubs_per_stroke(&target, &dirty, &rep0, &store, FontStyle::Mincho);
        assert_eq!(
            rep1.naturalness.tiny_line_stubs, 0,
            "expected stub cleared via extend/snap: {}",
            out.to_kage_string()
        );
        assert_eq!(rep1.naturalness.p0_count, 0);
    }

    #[test]
    fn wave3_batch_buried_patch_repair_with_adjacent_component() {
        let mut store = MemoryGlyphStore::new();
        // Minimal 艹-like component above a horizontal bar with two short buried gap-fillers
        store.insert(
            "u8279-test",
            "1:0:0:13:39:187:39$1:0:0:72:13:72:64$1:0:0:128:13:128:64",
        );
        let dirty = parse_kage_doc(concat!(
            "99:0:0:10:8:190:162:u8279-test$",
            "1:0:0:18:66:184:66$",
            "1:0:0:45:90:155:90$",
            "2:0:7:77:58:75:62:74:66$",
            "1:0:8:123:58:131:66"
        ))
        .unwrap();
        let ref_ink = rasterize_doc_glyph(&dirty, &store, StyleParams::mincho(), 128);
        let target =
            build_target_glyph("w3_batch_buried", ref_ink, ScriptHint::Kanji, 0.2, 0, false);
        let rep0 = evaluate_kage(&target, &dirty, &store, FontStyle::Mincho);
        assert!(
            rep0.naturalness.buried_patches >= 2,
            "expected 2 buried gap-fillers, got {:?}",
            rep0.naturalness
        );
        let (out, rep1) =
            repair_stubborn_p0_with_repolish(&target, &dirty, &store, FontStyle::Mincho)
                .expect("expected batch buried-patch repair to succeed");
        assert_eq!(
            rep1.naturalness.buried_patches, 0,
            "expected zero buried patches: {}",
            out.to_kage_string()
        );
        assert_eq!(rep1.naturalness.p0_count, 0);
        assert!(out.component_count() >= 1, "should preserve 99: component");
    }
}

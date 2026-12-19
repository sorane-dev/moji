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
    let expanded = moji_kage_format::doc::expand_doc_glyph(glyph, store, 12);
    let opts = moji_kage_engine::GothicRenderOptions {
        params: moji_kage_engine::GothicParams::default(),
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

fn prune_p0_patch_strokes(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> (KageGlyph, QualityReport) {
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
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
            if !matches!(cur_glyph.entries.get(entry_idx), Some(KageEntry::Stroke(_))) {
                continue;
            }
            if !cands.iter().any(|&(_, idx)| idx == entry_idx) {
                cands.push((prio, entry_idx));
            }
        }
        cands.sort_by_key(|&(p, idx)| (p, std::cmp::Reverse(idx)));

        let mut removed_any = false;
        for (_, entry_idx) in cands {
            if cur_glyph.entries.len() <= 1 {
                break;
            }
            let mut trial = cur_glyph.clone();
            trial.entries.remove(entry_idx);
            let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                continue;
            };
            let cand_rep = evaluate_kage(target, &parsed, store, style);
            if cand_rep.naturalness.p0_count >= cur_rep.naturalness.p0_count {
                continue;
            }
            if cand_rep.topology.errors() > cur_rep.topology.errors()
                || cand_rep.topology.missing_marks > cur_rep.topology.missing_marks
                || cand_rep.topology.opened_counters > cur_rep.topology.opened_counters
                || cand_rep.topology.new_counters > cur_rep.topology.new_counters
            {
                continue;
            }
            if cand_rep.iou + 0.032 < cur_rep.iou
                || cand_rep.local_worst_tile_err > (cur_rep.local_worst_tile_err + 0.08).max(0.35)
            {
                continue;
            }
            if let Some((cur_gc, _)) = cur_gothic {
                let (cand_gc, cand_valid) = gothic_counter_count(&parsed, store);
                if !cand_valid
                    || (cur_gc > 0 && cand_gc == 0)
                    || cand_gc.min(ref_gc) < cur_gc.min(ref_gc)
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

    // Trial A: pull intermediate control point(s) toward the chord so chord/poly_len >= 0.72.
    if orig.points.len() == 3 {
        let mid = p0.lerp(p_last, 0.5);
        for alpha in [0.5f32, 0.75, 1.0] {
            let ctrl = orig.points[1].lerp(mid, alpha);
            let l1 = p0.dist(ctrl);
            let l2 = ctrl.dist(p_last);
            let plen = l1 + l2;
            let chord_ok = plen <= 1e-3 || chord / plen >= 0.72;
            if !chord_ok {
                continue;
            }
            if orig.kind == StrokeKind::Bend {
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
            } else {
                let mut unfolded = orig.clone();
                unfolded.points[1] = ctrl;
                trials.push(unfolded);
                break;
            }
        }
    } else if orig.points.len() == 4 {
        let t1 = p0.lerp(p_last, 1.0 / 3.0);
        let t2 = p0.lerp(p_last, 2.0 / 3.0);
        let min_x = p0.x.min(p_last.x) - 25.0;
        let max_x = p0.x.max(p_last.x) + 25.0;
        let min_y = p0.y.min(p_last.y) - 25.0;
        let max_y = p0.y.max(p_last.y) + 25.0;
        let clamp_pt = |p: Point| Point::new(p.x.clamp(min_x, max_x), p.y.clamp(min_y, max_y));
        for alpha in [0.5f32, 0.75, 1.0] {
            let c1 = clamp_pt(orig.points[1].lerp(t1, alpha));
            let c2 = clamp_pt(orig.points[2].lerp(t2, alpha));
            let plen = p0.dist(c1) + c1.dist(c2) + c2.dist(p_last);
            if plen <= 1e-3 || chord / plen >= 0.72 {
                let mut unfolded = orig.clone();
                unfolded.points[1] = c1;
                unfolded.points[2] = c2;
                trials.push(unfolded);
                break;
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

    // Trial C: longest-span replacement for short folded strokes where endpoints are close.
    if chord < 16.0 {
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
            for replacement in unfold_hairpin_stroke(orig) {
                let mut trial = cur_glyph.clone();
                trial.entries[entry_idx] = KageEntry::Stroke(replacement);
                let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
                    continue;
                };
                let cand_rep = evaluate_kage(target, &parsed, store, style);
                if cand_rep.naturalness.p0_count >= cur_rep.naturalness.p0_count {
                    continue;
                }
                if cand_rep.topology.errors() > cur_rep.topology.errors()
                    || cand_rep.topology.missing_marks > cur_rep.topology.missing_marks
                    || cand_rep.topology.opened_counters > cur_rep.topology.opened_counters
                    || cand_rep.topology.new_counters > cur_rep.topology.new_counters
                {
                    continue;
                }
                if cand_rep.iou + 0.030 < cur_rep.iou {
                    continue;
                }
                if let Some((cur_gc, _)) = cur_gothic {
                    let (cand_gc, cand_valid) = gothic_counter_count(&parsed, store);
                    if !cand_valid || (cur_gc > 0 && cand_gc == 0) {
                        continue;
                    }
                    cur_gothic = Some((cand_gc, cand_valid));
                }
                cur_glyph = parsed;
                cur_rep = cand_rep;
                repaired_any = true;
                break;
            }
            if repaired_any {
                break;
            }
        }
        if !repaired_any {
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

    let expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
    let nat = moji_kage_format::analyze_kage_doc(&cur_glyph, store);
    let mut target_indices: Vec<usize> = Vec::new();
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
            && !target_indices.contains(&entry_idx)
        {
            target_indices.push(entry_idx);
        }
    }

    for entry_idx in target_indices {
        let Some(entry) = cur_glyph.entries.get(entry_idx).cloned() else {
            continue;
        };
        let fixed_single = canonicalize_axis_and_ornaments(&KageGlyph {
            entries: vec![entry],
        });
        let Some(fixed_entry) = fixed_single.entries.into_iter().next() else {
            continue;
        };
        if fixed_entry == cur_glyph.entries[entry_idx] {
            continue;
        }
        let mut trial = cur_glyph.clone();
        trial.entries[entry_idx] = fixed_entry;
        let Ok(parsed) = parse_kage_doc(&trial.to_kage_string()) else {
            continue;
        };
        let cand_rep = evaluate_kage(target, &parsed, store, style);
        let topo_ok = cand_rep.topology.errors() <= cur_rep.topology.errors()
            && cand_rep.topology.missing_marks <= cur_rep.topology.missing_marks
            && cand_rep.topology.opened_counters <= cur_rep.topology.opened_counters
            && cand_rep.topology.new_counters <= cur_rep.topology.new_counters;
        if cand_rep.naturalness.p0_count < cur_rep.naturalness.p0_count
            && topo_ok
            && cand_rep.iou + 0.020 >= cur_rep.iou
        {
            cur_glyph = parsed;
            cur_rep = cand_rep;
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
        let no_demotion = !matches!(
            (cur_r.status, stage_rep.status),
            (
                TriageStatus::HighConfidence,
                TriageStatus::NeedsReview | TriageStatus::Abstain
            ) | (TriageStatus::NeedsReview, TriageStatus::Abstain)
        );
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
        let topo_ok = stage_rep.topology.errors() <= cur_r.topology.errors()
            && stage_rep.topology.missing_marks <= cur_r.topology.missing_marks
            && stage_rep.topology.opened_counters <= cur_r.topology.opened_counters
            && stage_rep.topology.new_counters <= cur_r.topology.new_counters;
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

    let (pruned_g, pruned_r) = prune_p0_patch_strokes(target, &cur_glyph, &cur_rep, store, style);
    cur_glyph = pruned_g;
    cur_rep = pruned_r;

    // Re-check connected ornaments after removing patch strokes (may expose clean walls).
    let s4 = canonicalize_connected_ornaments(&cur_glyph, store);
    try_stage(&mut cur_glyph, &mut cur_rep, s4, true);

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
}

//! Relative geometry of the two lower corners of the same enclosure.
//! Work on expanded strokes. No codepoints, component names, input order
//! as a feature, or images of the intended letter enter the predictor.
use crate::AnalyzedStroke;
use moji_kage_format::{ExpandedStroke, Point2};

#[derive(Clone, Debug, serde::Serialize)]
pub struct Frame {
    pub stems: [usize; 2],
    pub bar: usize,
    pub x: [f64; 2],
    pub y: f64,
    pub features: Vec<f64>,
}

#[derive(Clone, Copy)]
struct End {
    index: usize,
    x: f64,
    top: f64,
    y: f64,
}

fn vertical(index: usize, s: &ExpandedStroke) -> Option<(usize, End)> {
    let ExpandedStroke::Straight { tail, p1, p2, .. } = s else {
        return None;
    };
    let side = match tail.base {
        13 => 0,
        23 | 24 => 1,
        _ => return None,
    };
    if (p2.x - p1.x).abs() > 0.01 || !(13.0..=192.).contains(&(p2.y - p1.y)) {
        return None;
    }
    Some((
        side,
        End {
            index,
            x: p2.x,
            top: p1.y,
            y: p2.y,
        },
    ))
}

fn bottom(s: &ExpandedStroke) -> Option<(Point2, Point2)> {
    let ExpandedStroke::Straight {
        head, tail, p1, p2, ..
    } = s
    else {
        return None;
    };
    if head.base == 2 && tail.base == 2 && (p1.y - p2.y).abs() <= 0.01 && p2.x - p1.x >= 14. {
        Some((*p1, *p2))
    } else {
        None
    }
}

/// Nearest centreline above and below each anchor. The distances along
/// seven parallel rays distinguish the next horizontal from a nearby dot.
/// Control polygons approximate curved neighbours only in these cues.
fn neighbor_features(items: &[AnalyzedStroke], f: &Frame, v: &mut Vec<f64>) {
    let [l, r] = f.x;
    let y = f.y;
    let xs = [l - 8., l, l + 8., (l + r) * 0.5, r - 8., r, r + 8.];
    let mut up = [60_f64; 7];
    let mut down = [70_f64; 7];
    let mut horizontal = 0.;
    let mut total = 0.;
    let mut crossings = 0.;
    let mut short = 0.;
    for (i, a) in items.iter().enumerate() {
        if f.stems.contains(&i) || i == f.bar {
            continue;
        }
        for pair in a.stroke.all_points().windows(2) {
            let (p, q) = (pair[0], pair[1]);
            let dx = q.x - p.x;
            let dy = q.y - p.y;
            let len = dx.hypot(dy);
            total += len;
            horizontal += dx.abs();
            if dy.abs() < 1.5 && p.y > y && p.y - y < 40. && p.x.min(q.x) < l && p.x.max(q.x) > r {
                crossings += 1.;
            }
            if dy.abs() < 1.5
                && p.y < y - 3.
                && p.y > y - 45.
                && p.x.min(q.x) < l + 8.
                && p.x.max(q.x) > r - 8.
            {
                short += 1.;
            }
            for (k, x) in xs.iter().enumerate() {
                if *x < p.x.min(q.x) - 1. || *x > p.x.max(q.x) + 1. {
                    continue;
                }
                let h = if dx.abs() < 0.02 {
                    y.clamp(p.y.min(q.y), p.y.max(q.y))
                } else {
                    p.y + dy * ((x - p.x) / dx).clamp(0., 1.)
                };
                let gap = h - y;
                if gap > 1. {
                    down[k] = down[k].min(gap)
                } else if gap < -1. {
                    up[k] = up[k].min(-gap)
                }
            }
        }
    }
    v.extend([total, horizontal, crossings, short]);
    v.extend(up);
    v.extend(down);
}

/// A corner pair and the single crossbar common to both. Pairing precedes
/// prediction and does not depend on either reference or rendering scores.
pub fn frames(items: &[AnalyzedStroke]) -> Vec<Frame> {
    let mut ends: [Vec<End>; 2] = Default::default();
    for (i, a) in items.iter().enumerate() {
        if let Some((side, end)) = vertical(i, a.stroke) {
            ends[side].push(end);
        }
    }
    if ends.iter().any(Vec::is_empty) {
        return vec![];
    }
    let mut candidates = Vec::new();
    for (i, a) in items.iter().enumerate() {
        let Some((p, q)) = bottom(a.stroke) else {
            continue;
        };
        let cost = |end: &End, x: f64| {
            let dx = (x - end.x).abs();
            let dy = (end.y - p.y).abs();
            (dx <= 10. && dy <= 5.).then_some(dx + 2. * dy)
        };
        for left in &ends[0] {
            let Some(l) = cost(left, p.x) else { continue };
            for right in &ends[1] {
                let Some(r) = cost(right, q.x) else { continue };
                if (left.top - right.top).abs() > 12.
                    || !(20.0..=188.).contains(&(right.x - left.x))
                {
                    continue;
                }
                candidates.push((l + r, *left, *right, i, p.y));
            }
        }
    }
    candidates.sort_by(|u, v| u.0.total_cmp(&v.0));
    let mut used = vec![false; items.len()];
    let mut result = Vec::new();
    for (_, l, r, i, y) in candidates {
        if used[i] || used[l.index] || used[r.index] {
            continue;
        }
        for j in [l.index, r.index, i] {
            used[j] = true
        }
        let mut f = Frame {
            stems: [l.index, r.index],
            bar: i,
            x: [l.x, r.x],
            y,
            features: vec![],
        };
        let mut values = vec![
            l.x,
            r.x,
            y,
            r.x - l.x,
            y - l.top,
            y - r.top,
            l.y - y,
            r.y - y,
            items[l.index].scale_v,
            items[r.index].scale_v,
            items[i].scale_h,
            items.len() as f64,
        ];
        neighbor_features(items, &f, &mut values);
        if values.iter().all(|v| v.is_finite()) {
            f.features = values;
            result.push(f)
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{MinchoParams, analyze_strokes};
    use moji_kage_format::{MemoryGlyphStore, expand_kage};

    #[test]
    fn identify_contact_and_the_lower_interval() {
        let input =
            "1:12:13:50:80:50:140$1:22:23:130:80:130:140$1:2:2:50:140:130:140$1:0:0:20:157:170:157";
        let e = expand_kage(&MemoryGlyphStore::new(), input, 12);
        let data = analyze_strokes(&e.strokes, &MinchoParams::default());
        let f = frames(&data);
        assert_eq!(f.len(), 1);
        assert_eq!(f[0].stems, [0, 1]);
        assert_eq!(f[0].bar, 2);
        assert_eq!(f[0].features.len(), 30);
        assert_eq!(f[0].features[23..], [17.; 7]);
        assert!(frames(&data[..2]).is_empty());
    }
}

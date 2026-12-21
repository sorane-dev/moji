//! Match adjacent pieces of a quadratic using inverse de Casteljau subdivision.
use super::{
    KageEntry, KageGlyph, KageStroke, MemoryGlyphStore, Reference, StrokeKind, StyleParams,
    alignment, compute_ious, local_agreement, render, validate_candidate,
};
use moji_kage_format::doc::{Point, entry_to_string, parse_kage_doc};
use serde_json::{Value, json};

fn quadratic(s: &KageStroke) -> Option<[Point; 3]> {
    if s.tail_shape() == 8 {
        return None;
    }
    match (s.kind, s.points.as_slice()) {
        (StrokeKind::Straight, [a, b]) => Some([*a, a.lerp(*b, 0.5), *b]),
        (StrokeKind::Curve, [a, b, c]) => Some([*a, *b, *c]),
        _ => None,
    }
}

fn join_cubic(a: &KageStroke, b: &KageStroke) -> Option<KageStroke> {
    let [start, p, q, end] = a.points[..] else {
        return None;
    };
    let [next, r, s, finish] = b.points[..] else {
        return None;
    };
    if end.dist(next) > 4. || start.dist(finish) < 18. {
        return None;
    }
    let l = q.dist(end);
    let h = r.dist(next);
    if l.min(h) < 1. {
        return None;
    }
    let t = l / (l + h);
    if !(0.15..=0.85).contains(&t) {
        return None;
    }
    let x = start.lerp(p, 1. / t);
    let y = finish.lerp(s, 1. / (1. - t));
    let mid = x.lerp(y, t);
    let left = p.lerp(mid, t);
    let right = mid.lerp(s, t);
    let joint = left.lerp(right, t);
    if left.dist(q).max(right.dist(r)) > 5. || joint.dist(end).max(joint.dist(next)) > 3. {
        return None;
    }
    let mut merged = a.clone();
    merged.points = vec![start, x, y, finish];
    merged.tail = b.tail;
    Some(merged)
}

fn join(a: &KageStroke, b: &KageStroke) -> Option<KageStroke> {
    if a.narrow != b.narrow
        || a.tail != b.head
        || !matches!(a.tail, 0 | 2 | 32)
        || b.tail_shape() == 8
    {
        return None;
    }
    if a.kind == StrokeKind::Cubic && b.kind == StrokeKind::Cubic {
        return join_cubic(a, b);
    }
    let [start, left, end] = quadratic(a)?;
    let [next, right, finish] = quadratic(b)?;
    if end.dist(next) > 3. || start.dist(finish) < 18. {
        return None;
    }
    if a.kind == StrokeKind::Straight && b.kind == StrokeKind::Straight {
        let length = start.dist(finish);
        for pt in [end, next] {
            let t = start.dist(pt) / length;
            if t >= 1. || start.lerp(finish, t).dist(pt) > 1.5 {
                return None;
            }
        }
        let mut merged = a.clone();
        merged.points = vec![start, finish];
        merged.tail = b.tail;
        return Some(merged);
    }
    let l = left.dist(end);
    let r = right.dist(next);
    if l.min(r) < 1. {
        return None;
    }
    let t = l / (l + r);
    if !(0.12..=0.88).contains(&t) {
        return None;
    }
    // Reject corners and cusps. The two estimates of the original control
    // point must agree, and subdivision must reconstruct both endpoints.
    let x = start.lerp(left, 1. / t);
    let y = finish.lerp(right, 1. / (1. - t));
    if x.dist(y) > 8. {
        return None;
    }
    let control = x.lerp(y, 1. - t);
    let joint = start.lerp(control, t).lerp(control.lerp(finish, t), t);
    if joint.dist(end).max(joint.dist(next)) > 2.5 {
        return None;
    }
    let mut merged = a.clone();
    merged.kind = StrokeKind::Curve;
    merged.points = vec![start, control, finish];
    merged.tail = b.tail;
    Some(merged)
}

// Two collinear fragments may be separate bars. Only tolerate rounding
// of their shared point (coordinates are serialized to tenths of a unit).
fn separated_bars(a: &KageStroke, b: &KageStroke) -> bool {
    if a.kind != StrokeKind::Straight || b.kind != StrokeKind::Straight {
        return false;
    }
    let start = a.points[0];
    let end = b.points[1];
    let dx = b.points[0].x - a.points[1].x;
    let dy = b.points[0].y - a.points[1].y;
    let gap = dx * (end.x - start.x) + dy * (end.y - start.y);
    gap > 0.15 * start.dist(end)
}

pub(super) fn trial(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    p: StyleParams,
    path: Reference<'_>,
) -> Value {
    let mut measurements = Vec::new();
    let mut tested = 0;
    let mut trials = Vec::new();
    let mut best = None;
    let mut gain = 0.;
    let mut masks = None;
    for (i, e) in g.entries.iter().enumerate() {
        let KageEntry::Stroke(a) = e else { continue };
        for (j, f) in g.entries.iter().enumerate() {
            if i == j {
                continue;
            }
            let KageEntry::Stroke(b) = f else { continue };
            let Some(merged) = join(a, b) else { continue };
            tested += 1;
            let mut candidate = g.clone();
            let merged_start = merged.points[0];
            let merged_end = *merged.points.last().unwrap();
            let replacement = entry_to_string(&KageEntry::Stroke(merged));
            let Ok(parsed) = parse_kage_doc(&replacement) else {
                continue;
            };
            candidate.entries[i] = parsed.entries[0].clone();
            candidate.entries.remove(j);
            let (before, target) =
                masks.get_or_insert_with(|| (render(g, store, p, 128), path.mask(store, p, 128)));
            let base = compute_ious(before, target);
            let after = render(&candidate, store, p, 128);
            let score = compute_ious(&after, target);
            let raw = local_agreement(before, &after, target);
            let fit = match path {
                Reference::Font(_) => alignment::measure(before, &after, target),
                Reference::Original(_) => None,
            };
            let aligned = fit
                .as_ref()
                .is_some_and(|v| v.aligned_gain * 2 >= v.movement);
            let profile = fit
                .as_ref()
                .and_then(|v| super::profile::measure(a, b, before, &after, target, v.fit));
            let result = if separated_bars(a, b) {
                Err("separate_bars")
            } else if score.0 < base.0 || score.1 <= base.1 {
                Err("iou128")
            } else if !raw && !aligned && !profile.as_ref().is_some_and(|v| v.improved) {
                Err("local")
            } else {
                validate_candidate(g, &candidate, store, p, path, score.1 - base.1)
            };
            let family = if a.kind == StrokeKind::Straight
                && b.kind == StrokeKind::Straight
                && (merged_end.y - merged_start.y).abs() <= (merged_end.x - merged_start.x) * 0.05
                && merged_end.x - merged_start.x >= 50.
                && a.tail == 2
            {
                "bar"
            } else if a.kind == StrokeKind::Curve && b.kind == StrokeKind::Curve && a.tail == 0 {
                "curve"
            } else {
                "other"
            };
            measurements.push(json!({
                "family":family,
                "first":i,"second":j,"raw":raw,"aligned":aligned,"fit":fit,"profile":profile,
                "binary_gain":score.0-base.0,"soft_gain":score.1-base.1,
            }));
            trials.push((i, j, result.err().unwrap_or("pass")));
            if result.is_ok() && score.1 - base.1 > gain {
                gain = score.1 - base.1;
                best = Some(
                    json!({"first":i,"second":j,"replacement":replacement,"gain":gain,"family":family}),
                );
            }
        }
    }
    json!({"tested":tested,"edit":best,"trials":trials,"measurements":measurements})
}

pub(super) fn control(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    p: StyleParams,
    path: &kurbo::BezPath,
) -> Value {
    let mut row = split_control(g, store, p, path, StrokeKind::Curve);
    row["clean"] = trial(g, store, p, Reference::Font(path));
    row["bar"] = split_control(g, store, p, path, StrokeKind::Straight);
    row
}

fn split_control(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    p: StyleParams,
    path: &kurbo::BezPath,
    kind: StrokeKind,
) -> Value {
    for (i, e) in g.entries.iter().enumerate() {
        let KageEntry::Stroke(s) = e else { continue };
        if s.kind != kind {
            continue;
        }
        let Some([a, b, c]) = quadratic(s) else {
            continue;
        };
        if a.dist(c) < 25. {
            continue;
        }
        let mut first = s.clone();
        let mut second = s.clone();
        if kind == StrokeKind::Straight {
            if c.x - a.x < 50. || (c.y - a.y).abs() > (c.x - a.x) * 0.05 {
                continue;
            }
            // The observed pairs overlap slightly and use connection code 2.
            let middle = a.lerp(c, 0.5);
            first.points[1] = Point::new(middle.x + 0.5, middle.y);
            second.points[0] = Point::new(middle.x - 0.5, middle.y);
            first.tail = 2;
            second.head = 2;
        } else {
            let t = 0.4;
            let left = a.lerp(b, t);
            let right = b.lerp(c, t);
            let joint = left.lerp(right, t);
            first.points = vec![a, left, joint];
            first.tail = 0;
            second.points = vec![joint, right, c];
            second.head = 0;
        }
        let reconstructed = join(&first, &second).is_some_and(|m| {
            m.kind == s.kind
                && m.head == s.head
                && m.tail == s.tail
                && m.points
                    .iter()
                    .zip(&s.points)
                    .all(|(x, y)| x.dist(*y) < 0.01)
        });
        let mut damaged = g.clone();
        damaged.entries[i] = KageEntry::Stroke(first);
        damaged.entries.insert(i + 1, KageEntry::Stroke(second));
        let result = trial(&damaged, store, p, Reference::Font(path));
        let baseline = trial(&damaged, store, p, Reference::Original(g));
        let edit = &result["edit"];
        let recovered = reconstructed && edit["first"] == i && edit["second"] == i + 1;
        let outcome = |result: &Value| {
            result["trials"]
                .as_array()
                .unwrap()
                .iter()
                .find(|t| t[0] == i && t[1] == i + 1)
                .map(|t| t[2].clone())
        };
        let measurement = result["measurements"]
            .as_array()
            .unwrap()
            .iter()
            .find(|m| m["first"] == i && m["second"] == i + 1);
        return json!({"measurement":measurement,"outcome":outcome(&result),"self_outcome":outcome(&baseline),"reconstructed":reconstructed,"recovered":recovered,"wrong":!edit.is_null()&&!recovered});
    }
    json!({})
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cubic_subdivision_preserves_outer_terminals() {
        let glyph =
            parse_kage_doc("6:7:32:0:0:10:0:20:10:30:20$6:32:7:30:20:40:30:50:40:60:40").unwrap();
        let [KageEntry::Stroke(a), KageEntry::Stroke(b)] = &glyph.entries[..] else {
            panic!()
        };
        let merged = join(a, b).unwrap();
        assert_eq!(
            entry_to_string(&KageEntry::Stroke(merged)),
            "6:7:7:0:0:20:0:40:40:60:40"
        );
    }

    #[test]
    fn distinguish_a_gap_from_rounding_and_overlap() {
        for (x, expected) in [(49., false), (50.1, false), (50.2, true), (52., true)] {
            let raw = format!("1:0:0:10:20:50:20$1:0:0:{x}:20:80:20");
            let glyph = parse_kage_doc(&raw).unwrap();
            let [KageEntry::Stroke(a), KageEntry::Stroke(b)] = &glyph.entries[..] else {
                panic!()
            };
            assert_eq!(separated_bars(a, b), expected);
        }
    }

    #[test]
    fn protects_corner_dot_and_separate_bar() {
        for raw in [
            "1:0:0:10:20:50:20$1:0:0:50:20:50:80",
            "1:0:0:10:20:50:20$1:0:8:50:20:60:20",
            "1:0:0:10:20:50:20$1:0:0:56:20:80:20",
        ] {
            let glyph = parse_kage_doc(raw).unwrap();
            let [KageEntry::Stroke(a), KageEntry::Stroke(b)] = &glyph.entries[..] else {
                panic!()
            };
            assert!(join(a, b).is_none());
        }
    }
}

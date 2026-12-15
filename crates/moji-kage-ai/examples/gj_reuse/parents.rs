//! Flag larger components matching everywhere except a single control point
//! or endpoint. A partial match can block a proposal, never become one.
use super::{Case, Index, KageEntry, KageGlyph, Pattern, Point, Value, fit, io, json, key};

fn except(points: &[Point], i: usize) -> Vec<Point> {
    [&points[..i], &points[i + 1..]].concat()
}

fn exception(pattern: &Pattern, points: &[Point]) -> Option<Value> {
    if points.len() != pattern.points.len() || fit(pattern, points).is_some() {
        return None;
    }
    for i in 0..points.len() {
        let reduced = Pattern {
            name: pattern.name.clone(),
            points: except(&pattern.points, i),
        };
        let Some((c, _)) = fit(&reduced, &except(points, i)) else {
            continue;
        };
        let distance = |a: &Point, b: &Point| {
            Point::new(
                c.x1 + (c.x2 - c.x1) * a.x / 200.,
                c.y1 + (c.y2 - c.y1) * a.y / 200.,
            )
            .dist(*b)
        };
        let outlier = distance(&pattern.points[i], &points[i]);
        if outlier <= 8. {
            continue;
        }
        let rest = pattern
            .points
            .iter()
            .zip(points)
            .enumerate()
            .filter(|(j, _)| *j != i)
            .map(|(_, (a, b))| distance(a, b))
            .fold(0_f32, f32::max);
        if rest <= 0.1 {
            return Some(
                json!({"name":pattern.name,"point":i,"total":points.len(),"distance":outlier,"max_other":rest}),
            );
        }
    }
    None
}

pub(super) fn inspect(job: &Case, g: &KageGlyph, index: &Index) -> io::Result<Value> {
    let (start, len) = job
        .region
        .ok_or_else(|| io::Error::other("expected region"))?;
    if len < 3 || start > g.entries.len() || len > g.entries.len() - start {
        return Err(io::Error::other("invalid candidate region"));
    }
    let mut parents = vec![];
    for first in (start + len).saturating_sub(12)..=start {
        let mut keys = vec![];
        let mut points = vec![];
        for e in g.entries[first..].iter().take(12) {
            let KageEntry::Stroke(stroke) = e else {
                break;
            };
            keys.push(key(stroke));
            points.extend_from_slice(&stroke.points);
            if keys.len() <= len || first + keys.len() < start + len {
                continue;
            }
            let Some(patterns) = index.get(&keys) else {
                continue;
            };
            for pattern in patterns {
                if let Some(mut result) = exception(pattern, &points) {
                    result["first"] = json!(first);
                    result["count"] = json!(keys.len());
                    parents.push(result);
                }
            }
        }
    }
    Ok(json!({"id":job.id,"parents":parents}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{MemoryGlyphStore, index, parse_kage_doc};

    #[test]
    fn only_one_outlier_in_a_strictly_larger_contiguous_run() {
        let mut store = MemoryGlyphStore::new();
        let raw =
            "1:0:0:14:19:170:19$1:0:0:30:11:30:60$1:0:0:120:11:120:60$2:7:8:50:80:93:120:170:170";
        store.insert("whole", raw);
        let index = index(vec!["whole".into()], &store).unwrap();
        let check = |kage: &str, start, len| {
            let job = Case {
                id: "x".into(),
                gid: 0,
                kage: kage.into(),
                region: Some((start, len)),
                focus: None,
                targets: None,
            };
            let g = parse_kage_doc(kage).unwrap();
            inspect(&job, &g, &index).unwrap()["parents"]
                .as_array()
                .unwrap()
                .clone()
        };
        let changed = raw.replace("170:170", "138:145");
        let hits = check(&changed, 0, 3);
        assert_eq!(hits.len(), 1);
        assert_eq!(hits[0]["point"], 8);
        assert_eq!(hits[0]["name"], "whole");
        assert_eq!(check(&changed, 1, 3), hits);
        assert!(check(&changed, 0, 4).is_empty());
        assert!(check(raw, 0, 3).is_empty());
        assert!(check(&changed.replace("93:120", "93:109"), 0, 3).is_empty());
        assert!(check(&changed.replace("$2:", "$0:0:0:0$2:"), 0, 3).is_empty());
    }
}

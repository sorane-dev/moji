//! Local proposals, separate from derivation, approval and publication.
//! Work in the original command string so formatting of unrelated coordinates,
//! endpoint modifiers, versioned component references and their order survive.
use moji_kage_format::{
    GlyphStore, Point2,
    doc::{KageEntry, parse_kage_doc},
    expand_kage,
};
use serde::{Deserialize, Serialize};

/// A warning in the KAGE 0..200 coordinate frame.
#[derive(Debug, Clone, Copy)]
pub struct Focus {
    pub left: f64,
    pub top: f64,
    pub right: f64,
    pub bottom: f64,
}
impl Focus {
    /// Distance to the nearest boundary. The centre of a large white
    /// counter can be far from the stroke responsible for its closure.
    fn distance(self, p: Point2) -> f64 {
        let dx = (self.left - p.x).max(p.x - self.right);
        let dy = (self.top - p.y).max(p.y - self.bottom);
        if dx <= 0. && dy <= 0. {
            -dx.max(dy)
        } else {
            dx.max(0.).hypot(dy.max(0.))
        }
    }
}

/// Indices are zero-based in the original, unexpanded definition.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Edit {
    pub entry: usize,
    pub point: usize,
    pub before: String,
    pub after: String,
    pub shift: [f64; 2],
}

struct Tip<'a> {
    entry: usize,
    point: usize,
    line: &'a str,
    p: Point2,
    other: Point2,
}
fn distance(a: Point2, b: Point2) -> f64 {
    (a.x - b.x).hypot(a.y - b.y)
}

fn tips<'a>(raw: &'a str, store: &dyn GlyphStore) -> Vec<Tip<'a>> {
    let Ok(doc) = parse_kage_doc(raw) else {
        return vec![];
    };
    if doc.entries.len() != raw.split('$').count()
        || raw.contains(['\n', '\r'])
        || doc
            .entries
            .iter()
            .any(|e| matches!(e, KageEntry::Transform(_)))
    {
        return vec![];
    }
    let exp = expand_kage(store, raw, 12);
    if exp.truncated_depth || !exp.cycle_refs.is_empty() || !exp.missing_refs.is_empty() {
        return vec![];
    }
    let all: Vec<_> = exp.strokes.iter().flat_map(|s| s.all_points()).collect();
    let mut found = Vec::new();
    for (entry, (line, item)) in raw.split('$').zip(doc.entries).enumerate() {
        let KageEntry::Stroke(s) = item else { continue };
        let fields = line.split(':').collect::<Vec<_>>();
        let n = s.kind.point_count();
        if fields.len() != 3 + n * 2 {
            continue;
        }
        let mut matching = exp
            .source_entry_indices
            .iter()
            .enumerate()
            .filter(|(_, i)| **i == entry);
        let Some((index, _)) = matching.next() else {
            continue;
        };
        if matching.next().is_some() {
            continue;
        }
        let pts = exp.strokes[index].all_points();
        if pts.len() != n {
            continue;
        }
        for point in [0, n - 1] {
            let p = pts[point];
            let other = pts[if point == 0 { 1 } else { n - 2 }];
            let coordinates = [p.x, p.y];
            // Skip transforms and commands with sub-tenth precision. Never round
            // the untouched axis. Count shared points across referenced parts.
            if !coordinates.iter().enumerate().all(|(axis, &value)| {
                (0.0..=200.0).contains(&value)
                    && (value * 10. - (value * 10.).round()).abs() < 1e-7
                    && fields[3 + 2 * point + axis].parse::<f64>().ok() == Some(value)
            }) || all.iter().filter(|&&q| distance(p, q) < 1e-5).count() != 1
                || distance(p, other) < 4.
            {
                continue;
            }
            found.push(Tip {
                entry,
                point,
                line,
                p,
                other,
            });
        }
    }
    found
}

impl Tip<'_> {
    fn edits(&self) -> Vec<Edit> {
        let Tip {
            entry,
            point,
            line,
            p,
            other,
        } = *self;
        let mut proposals = Vec::new();
        for dx in -3i32..=3 {
            for dy in -3i32..=3 {
                if dx == 0 && dy == 0
                    || dx * dx + dy * dy > 9
                    || p.x == other.x && dx != 0
                    || p.y == other.y && dy != 0
                {
                    continue;
                }
                let shift = [dx as f64 * 0.5, dy as f64 * 0.5];
                let q = Point2::new(
                    ((p.x + shift[0]) * 10.).round() / 10.,
                    ((p.y + shift[1]) * 10.).round() / 10.,
                );
                if !(0.0..=200.0).contains(&q.x)
                    || !(0.0..=200.0).contains(&q.y)
                    || distance(q, other) < 3.
                {
                    continue;
                }
                let mut fields: Vec<_> = line.split(':').map(str::to_owned).collect();
                if dx != 0 {
                    fields[3 + point * 2] = q.x.to_string();
                }
                if dy != 0 {
                    fields[4 + point * 2] = q.y.to_string();
                }
                proposals.push(Edit {
                    entry,
                    point,
                    before: line.to_string(),
                    after: fields.join(":"),
                    shift,
                });
            }
        }
        proposals.sort_by(|a, b| a.distance().total_cmp(&b.distance()));
        proposals
    }
}

impl Edit {
    pub fn distance(&self) -> f64 {
        self.shift[0].hypot(self.shift[1])
    }

    /// Recheck the complete edit constraints even for a deserialized proposal.
    /// The caller must also bind the report to the full source and dependencies.
    pub fn replay(&self, raw: &str, store: &dyn GlyphStore) -> Option<String> {
        let tip = tips(raw, store)
            .into_iter()
            .find(|t| t.entry == self.entry && t.point == self.point)?;
        if !tip.edits().contains(self) {
            return None;
        }
        let mut lines = raw.split('$').collect::<Vec<_>>();
        lines[self.entry] = &self.after;
        Some(lines.join("$"))
    }
}

/// Try a half-unit grid within 1.5 KAGE units of selected endpoints. Keep
/// horizontal/vertical tangents exact. No candidates beyond 20 units of a
/// warning. Callers still have to render and evaluate each alternative.
pub fn propose(raw: &str, store: &dyn GlyphStore, boxes: &[Focus], limit: usize) -> Vec<Edit> {
    if boxes.is_empty() || limit == 0 {
        return vec![];
    }
    let mut ranked: Vec<_> = tips(raw, store)
        .into_iter()
        .filter_map(|t| {
            let nearest = boxes
                .iter()
                .map(|b| b.distance(t.p))
                .fold(f64::INFINITY, f64::min);
            (nearest <= 20.).then_some((nearest, t))
        })
        .collect();
    ranked.sort_by(|a, b| a.0.total_cmp(&b.0));
    ranked
        .into_iter()
        .take(limit)
        .flat_map(|(_, t)| t.edits())
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::MemoryGlyphStore;
    const RAW: &str = "1:0:0:8:15:170:15$1:12:13:49.50:112:49.50:150";
    const AREA: Focus = Focus {
        left: 47.,
        right: 52.,
        top: 148.,
        bottom: 151.,
    };

    #[test]
    fn reproduce_without_touching_neighboring_fields() {
        let store = MemoryGlyphStore::new();
        let moves = propose(RAW, &store, &[AREA], 10);
        assert_eq!(moves.len(), 6);
        assert!(
            moves
                .iter()
                .all(|m| m.entry == 1 && m.point == 1 && m.shift[0] == 0.)
        );
        let mut edit = moves.into_iter().find(|m| m.shift == [0., -1.5]).unwrap();
        assert_eq!(
            edit.replay(RAW, &store).unwrap(),
            "1:0:0:8:15:170:15$1:12:13:49.50:112:49.50:148.5"
        );
        assert!(edit.replay(&RAW.replace("112", "111"), &store).is_none());
        edit.after = edit.after.replace("1:12", "1:22");
        assert!(edit.replay(RAW, &store).is_none());
    }
    #[test]
    fn reject_shared_points_components_and_missing_context() {
        let mut store = MemoryGlyphStore::new();
        let raw = format!("{RAW}$99:0:0:0:0:200:200:part");
        assert!(propose(&raw, &store, &[AREA], 8).is_empty());
        store.insert("part", "1:0:0:49.5:150:120:150");
        assert!(propose(&raw, &store, &[AREA], 8).is_empty());
        assert!(propose(RAW, &store, &[], 8).is_empty());
        assert!(propose(RAW, &store, &[AREA], 0).is_empty());
    }
    #[test]
    fn preserve_controls_and_distance_for_oblique_curves() {
        let store = MemoryGlyphStore::new();
        let raw = "2:7:8:120:20:65:110:50:150";
        let edits = propose(raw, &store, &[AREA], 1);
        assert_eq!(edits.len(), 28);
        for e in edits {
            assert_eq!(e.point, 2);
            assert!(e.distance() <= 1.5);
            assert!(
                e.replay(raw, &store)
                    .unwrap()
                    .starts_with("2:7:8:120:20:65:110:")
            );
        }
    }
}

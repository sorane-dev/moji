//! Register a group of complete, preselected MJ strokes against a raster.
//! The search space keeps shared guides and explicit stroke topology intact.
//! Unselected KAGE text, including all component transforms, is passed through.
use moji_kage_ai::bunsen_production_style_params;
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{KageEntry, KageGlyph, entry_to_string, expand_doc_glyph, parse_kage_doc},
};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::{collections::BTreeMap, io};

#[derive(Deserialize)]
struct Batch {
    dependencies: BTreeMap<String, String>,
    targets: Vec<Vec<u8>>,
    jobs: Vec<Job>,
    steps: Vec<f32>,
    #[serde(default)]
    widths: bool,
}
#[derive(Deserialize)]
struct Job {
    target: usize,
    program: String,
    start: usize,
    end: usize,
}

#[derive(Serialize)]
struct ResultRow {
    before: f64,
    after: f64,
    program: String,
    trials: usize,
}
#[derive(Clone)]
struct Guide {
    axis: usize,
    points: Vec<(usize, usize)>,
}

fn guides(g: &KageGlyph, start: usize, end: usize) -> Result<Vec<Guide>, String> {
    if start >= end || end > g.entries.len() {
        return Err("invalid range".into());
    }
    let mut keys: BTreeMap<(usize, i32), Vec<(usize, usize)>> = BTreeMap::new();
    for (j, entry) in g.entries.iter().enumerate().take(end).skip(start) {
        let KageEntry::Stroke(stroke) = entry else {
            return Err("component cannot move".into());
        };
        for (k, p) in stroke.points.iter().enumerate() {
            for (axis, val) in [p.x, p.y].into_iter().enumerate() {
                if !val.is_finite() || !(-15.0..=215.0).contains(&val) {
                    return Err("invalid point".into());
                }
                keys.entry((axis, (val * 10.).round() as i32))
                    .or_default()
                    .push((j, k));
            }
        }
    }
    let mut groups: Vec<Guide> = keys
        .into_iter()
        .map(|((axis, _), points)| Guide { axis, points })
        .collect();
    groups.sort_by_key(|g| std::cmp::Reverse(g.points.len()));
    Ok(groups)
}

fn offset(g: &mut KageGlyph, guide: &Guide, delta: f32) {
    for &(j, k) in &guide.points {
        let KageEntry::Stroke(ref mut stroke) = g.entries[j] else {
            unreachable!()
        };
        let p = &mut stroke.points[k];
        let coord = if guide.axis == 0 { &mut p.x } else { &mut p.y };
        *coord = ((*coord + delta) * 10.).round() / 10.;
    }
}
fn target(raw: &[u8], n: usize) -> Vec<f32> {
    if n == 128 {
        return raw.iter().map(|&v| v as f32 / 255.).collect();
    }
    assert_eq!(n, 64);
    (0..n * n)
        .map(|i| {
            let z = i / n * 256 + i % n * 2;
            (raw[z] as f32 + raw[z + 1] as f32 + raw[z + 128] as f32 + raw[z + 129] as f32) / 1020.
        })
        .collect()
}

fn similarity(a: &[f32], b: &[f32]) -> f64 {
    let (mut m, mut n) = (0.0, 0.0);
    for (&p, &q) in a.iter().zip(b) {
        m += p.min(q) as f64;
        n += p.max(q) as f64;
    }
    m / n.max(1.)
}

fn run(
    job: &Job,
    batch: &Batch,
    store: &MemoryGlyphStore,
    styles: [StyleParams; 2],
) -> Result<ResultRow, String> {
    let raw = batch.targets.get(job.target).ok_or("missing image")?;
    if raw.len() != 128 * 128 || raw.iter().all(|&x| x == 0) {
        return Err("expected 128px ink".into());
    }
    let mut g = parse_kage_doc(&job.program).map_err(|e| format!("{e:?}"))?;
    let expanded = expand_doc_glyph(&g, store, 12);
    if expanded.strokes.is_empty()
        || expanded.truncated_depth
        || !expanded.missing_refs.is_empty()
        || !expanded.cycle_refs.is_empty()
    {
        return Err("incomplete expansion".into());
    }
    let active = guides(&g, job.start, job.end)?;
    let mut text: Vec<String> = job.program.split('$').map(str::to_owned).collect();
    if text.len() != g.entries.len() {
        return Err("unpreservable source".into());
    }
    let mut total = 0;
    let full = target(raw, 128);
    let small = target(raw, 64);
    let score = |c: &KageGlyph, coarse: bool| {
        let reference = if coarse { &small } else { &full };
        let n = if coarse { 64 } else { 128 };
        let render = |p| similarity(reference, &rasterize_doc_glyph(c, store, p, n));
        let legacy = render(styles[0]);
        if coarse {
            legacy
        } else {
            0.6 * legacy + 0.4 * render(styles[1])
        }
    };
    let before = score(&g, false);
    let mut best_full = (before, g.clone());
    let mut positions = vec![0.; active.len()];
    for &step in &batch.steps {
        let coarse = step > 1.5;
        let mut baseline = score(&g, coarse);
        for (h, guide) in active.iter().enumerate() {
            let mut best = baseline;
            let mut change = 0.;
            let penalize = |x: f32| 0.000004 * (x * x) as f64 * guide.points.len() as f64;
            for delta in [-step, step] {
                let adj = positions[h] + delta;
                if adj.abs() > 13.0 {
                    continue;
                }
                offset(&mut g, guide, delta);
                let value = score(&g, coarse) - penalize(adj) + penalize(positions[h]);
                offset(&mut g, guide, -delta);
                total += 1;
                if value > best + 0.000002 {
                    best = value;
                    change = delta;
                }
            }
            if change != 0.0 {
                offset(&mut g, guide, change);
                let prev = positions[h];
                positions[h] += change;
                baseline = best + penalize(positions[h]) - penalize(prev);
            }
        }
        if batch.widths && !coarse {
            for i in job.start..job.end {
                let toggle = |doc: &mut KageGlyph| {
                    if let KageEntry::Stroke(ref mut s) = doc.entries[i] {
                        s.narrow = !s.narrow;
                    }
                };
                toggle(&mut g);
                let quality = score(&g, false);
                total += 1;
                if quality > baseline + 0.0002 {
                    baseline = quality;
                } else {
                    toggle(&mut g);
                }
            }
        }
        let v = score(&g, false);
        if v > best_full.0 {
            best_full = (v, g.clone());
        }
    }
    let (after, final_g) = best_full;
    for i in job.start..job.end {
        text[i] = entry_to_string(&final_g.entries[i]);
    }
    Ok(ResultRow {
        before,
        after,
        program: text.join("$"),
        trials: total,
    })
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut batch: Batch = serde_json::from_reader(io::stdin().lock())?;
    if batch.steps.is_empty()
        || batch
            .steps
            .iter()
            .any(|&x| !x.is_finite() || !(0.1..=10.).contains(&x))
    {
        return Err("bad step schedule".into());
    }
    let mut store = MemoryGlyphStore::new();
    for (name, program) in std::mem::take(&mut batch.dependencies) {
        store.insert(name, program);
    }
    let v: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v6.json"))?;
    let mut legacy = StyleParams::for_style(FontStyle::Mincho);
    legacy.mincho = serde_json::from_value(v["params"].clone())?;
    let styles = [legacy, bunsen_production_style_params(FontStyle::Mincho)];
    let outputs = batch
        .jobs
        .par_iter()
        .map(|job| run(job, &batch, &store, styles))
        .collect::<Result<Vec<_>, String>>()?;
    serde_json::to_writer(io::stdout().lock(), &outputs)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shared_join_and_fixed_axis() {
        let mut doc =
            parse_kage_doc("1:12:0:12:28:12:116$1:2:0:12:28:112:28$1:0:0:12:60:112:60").unwrap();
        let all = guides(&doc, 0, 2).unwrap();
        assert_eq!(all.len(), 4);
        let group = all
            .iter()
            .find(|g| g.axis == 0 && g.points.len() == 3)
            .unwrap();
        offset(&mut doc, group, 3.);
        assert_eq!(
            doc.to_kage_string(),
            "1:12:0:15:28:15:116$1:2:0:15:28:112:28$1:0:0:12:60:112:60"
        );
    }

    #[test]
    fn component_is_not_a_free_stroke() {
        let g = parse_kage_doc("99:0:0:0:0:200:200:u7530").unwrap();
        assert!(guides(&g, 0, 1).is_err());
        assert!(guides(&g, 1, 1).is_err());
    }
}

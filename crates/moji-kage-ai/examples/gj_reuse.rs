//! Offline example for moji-kage-ai, built with the engine used for the catalog.
//! Locate ordered runs of explicit strokes without knowing an expected part name.
#[path = "gj_reuse/contacts.rs"]
mod contacts;
#[path = "gj_reuse/parents.rs"]
mod parents;
#[path = "gj_reuse/probe.rs"]
mod probe;
#[path = "gj_reuse/scattered.rs"]
mod scattered;
#[path = "gj_reuse/stretch.rs"]
mod stretch;

use moji_glyph_io::{ScriptHint, build_target_glyph};
use moji_kage_ai::evaluate_cross_style;
use moji_kage_engine::{
    RenderedStroke, StyleParams, iou_masks, rasterize_doc_glyph, rasterize_rendered,
    rasterize_rendered_strokes, render_doc_glyph,
};
use moji_kage_eval::{
    RefFont,
    metrics::{compute_ious, count_enclosed_counters},
    rasterize_kage_path,
};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{
        ComponentRef, KageEntry, KageGlyph, KageStroke, Point, expand_doc_glyph, parse_kage_doc,
        resolve_glyph,
    },
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, HashMap},
    io::{self, BufRead},
    path::Path,
};

#[derive(Deserialize)]
struct Library {
    deps: BTreeMap<String, String>,
    names: Vec<String>,
}
#[derive(Deserialize)]
struct Case {
    id: String,
    gid: u32,
    kage: String,
    region: Option<(usize, usize)>,
    focus: Option<Vec<Vec<usize>>>,
    // Exact start and component name for the staged, contiguous scan.
    targets: Option<Vec<(usize, String)>>,
}

type Key = (u32, u32, u32);
fn key(s: &KageStroke) -> Key {
    (s.raw_kind(), s.head, s.tail)
}

struct Pattern {
    name: String,
    points: Vec<Point>,
}
type Index = HashMap<Vec<Key>, Vec<Pattern>>;

fn index(names: Vec<String>, store: &MemoryGlyphStore) -> io::Result<Index> {
    let mut index = Index::new();
    for name in names {
        if name.contains(['$', ':']) {
            return Err(io::Error::other("invalid component name"));
        }
        let unit =
            parse_kage_doc(&format!("99:0:0:0:0:200:200:{name}")).map_err(io::Error::other)?;
        let ex = expand_doc_glyph(&unit, store, 16);
        if ex.truncated_depth || !ex.missing_refs.is_empty() {
            return Err(io::Error::other(format!("missing dependency of {name}")));
        }
        if !(3..=12).contains(&ex.strokes.len()) {
            continue;
        }
        let strokes = resolve_glyph(&unit, store, 16);
        let signature = strokes.iter().map(|r| key(&r.stroke)).collect();
        let points = strokes.into_iter().flat_map(|r| r.stroke.points).collect();
        index
            .entry(signature)
            .or_default()
            .push(Pattern { name, points });
    }
    Ok(index)
}

// Regress the two independent axes from endpoints AND control points.
// Reject reflections and degenerate runs such as a stack of isolated dots.
fn fit(pattern: &Pattern, points: &[Point]) -> Option<(ComponentRef, f32)> {
    if points.len() != pattern.points.len() {
        return None;
    }
    let axis = |coord: fn(&Point) -> f32| {
        let (mut x, mut y, mut xx, mut xy) = (0., 0., 0., 0.);
        for (a, b) in pattern.points.iter().zip(points) {
            let (u, v) = (coord(a), coord(b));
            x += u;
            y += v;
            xx += u * u;
            xy += u * v;
        }
        let n = points.len() as f32;
        let var = xx - x * x / n;
        if var < 16. * n {
            return None;
        }
        let scale = (xy - x * y / n) / var;
        let start = (y - x * scale) / n;
        let end = start + scale * 200.;
        (scale >= 0.12 && scale <= 2. && start >= -220. && end <= 420.).then_some((start, end))
    };
    let (x1, x2) = axis(|p| p.x)?;
    let (y1, y2) = axis(|p| p.y)?;
    let mut err = 0.;
    for (a, b) in pattern.points.iter().zip(points) {
        let d = Point::new(x1 + (x2 - x1) * a.x / 200., y1 + (y2 - y1) * a.y / 200.).dist(*b);
        if d > 8. {
            return None;
        }
        err += d * d;
    }
    let rms = (err / points.len() as f32).sqrt();
    if rms > 3.5 {
        return None;
    }
    Some((
        ComponentRef {
            a1: 0,
            a2: 0,
            x1,
            y1,
            x2,
            y2,
            name: pattern.name.clone(),
            stretch: None,
        },
        rms,
    ))
}

#[derive(Clone, Copy)]
struct Stretch<'a> {
    store: &'a MemoryGlyphStore,
    min_noisy: Option<usize>,
}

fn placement(
    pattern: &Pattern,
    points: &[Point],
    count: usize,
    stretch: Option<Stretch<'_>>,
) -> Option<(ComponentRef, f32)> {
    // A pair of coordinates rounded to tenths can differ by up to sqrt(2) / 10.
    let affine = fit(pattern, points);
    if let Some(options) = stretch
        && affine.as_ref().is_none_or(|(_, rms)| *rms > 0.15)
    {
        if let Some(recovered) = stretch::recover(pattern, points, options.store) {
            return Some(recovered);
        }
        if options.min_noisy.is_some_and(|min| count >= min)
            && let Some(recovered) = stretch::recover_noisy(pattern, points, options.store)
        {
            return Some(recovered);
        }
    }
    affine
}

struct Hit {
    indices: Vec<usize>,
    first: usize,
    count: usize,
    c: ComponentRef,
    rms: f32,
}

impl Hit {
    fn points(&self, g: &KageGlyph) -> Vec<Point> {
        self.indices
            .iter()
            .flat_map(|&i| {
                let KageEntry::Stroke(s) = &g.entries[i] else {
                    unreachable!()
                };
                s.points.iter().copied()
            })
            .collect()
    }
}

fn find(g: &KageGlyph, index: &Index, stretch: Option<Stretch<'_>>) -> Vec<Hit> {
    let mut hits = vec![];
    for first in 0..g.entries.len() {
        let mut keys = vec![];
        let mut points = vec![];
        for e in g.entries[first..].iter().take(12) {
            let KageEntry::Stroke(s) = e else { break };
            keys.push(key(s));
            points.extend_from_slice(&s.points);
            let Some(patterns) = index.get(&keys) else {
                continue;
            };
            for pattern in patterns {
                if let Some((c, rms)) = placement(pattern, &points, keys.len(), stretch) {
                    hits.push(Hit {
                        indices: (first..first + keys.len()).collect(),
                        first,
                        count: keys.len(),
                        c,
                        rms,
                    });
                }
            }
        }
    }
    hits.sort_by(|a, b| a.rms.total_cmp(&b.rms).then(b.count.cmp(&a.count)));
    hits
}

fn entry(c: &ComponentRef) -> String {
    KageGlyph {
        entries: vec![KageEntry::Component(c.clone())],
    }
    .to_kage_string()
}

// Coordinate search on the serialized component only. Keep the old 128 px
// optimization as a separate arm to expose gains that disappear at 256 px.
fn polish(
    mut c: ComponentRef,
    mut test: impl FnMut(&ComponentRef) -> io::Result<f32>,
    balanced: bool,
) -> io::Result<(ComponentRef, f32)> {
    let mut best = test(&c)?;
    let steps: &[f32] = if balanced {
        &[3., 1.5, 0.7, 0.3, 0.1]
    } else {
        &[3., 1., 0.4]
    };
    for &step in steps {
        for axis in 0..if balanced { 6 } else { 4 } {
            let center = c.clone();
            for delta in [-step, step] {
                let mut trial = center.clone();
                if axis == 0 || axis == 4 {
                    trial.x1 += delta
                }
                if axis == 1 || axis == 5 {
                    trial.y1 += delta
                }
                if axis == 2 || axis == 4 {
                    trial.x2 += delta
                }
                if axis == 3 || axis == 5 {
                    trial.y2 += delta
                }
                if trial.x1 >= trial.x2 || trial.y1 >= trial.y2 {
                    continue;
                }
                let score = test(&trial)?;
                if score > best {
                    best = score;
                    c = trial;
                }
            }
        }
    }
    Ok((c, best))
}

fn candidates(
    job: &Case,
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    hits: Vec<Hit>,
    font: &RefFont,
    probe_stretch: bool,
) -> io::Result<Value> {
    let count = hits.len();
    let geometry: Vec<_> = hits
        .iter()
        .map(|h| {
            let mut r = json!({"first":h.first,"count":h.count,"name":h.c.name,"rms":h.rms});
            if job.focus.is_some() {
                r["indices"] = json!(h.indices);
            }
            r
        })
        .collect();
    let mut trials = vec![];
    if count > 0 {
        let path = font
            .extract_kage_outline(skrifa::GlyphId::new(job.gid))
            .map_err(io::Error::other)?;
        let reference: Vec<_> = rasterize_kage_path(&path, 128)
            .into_iter()
            .map(|a| f32::from((u16::from(a) + 8) / 17 * 17) / 255.)
            .collect();
        let high = moji_kage_engine::rasterize_path_f32(&path, 256);
        let small = rasterize_kage_path(&path, 24);
        let metrics = |g: &KageGlyph| {
            let view = render_doc_glyph(g, store, StyleParams::mincho());
            let ink: Vec<_> = rasterize_rendered(&view, 24)
                .iter()
                .map(|v| (v * 255.).round() as u8)
                .collect();
            [
                iou_masks(&reference, &rasterize_rendered(&view, 128), 0.4),
                iou_masks(&high, &rasterize_rendered(&view, 256), 0.4),
                compute_ious(&ink, &small).0 as f32,
            ]
        };
        let baseline = metrics(g);
        let limit = if job.focus.is_some() || job.targets.is_some() {
            count
        } else {
            12
        };
        for h in hits.into_iter().take(limit) {
            let points = (probe_stretch && h.c.stretch.is_some()).then(|| h.points(g));
            let mut glyph = g.clone();
            for &i in h.indices[1..].iter().rev() {
                glyph.entries.remove(i);
            }
            let mut test = |c: &ComponentRef| -> io::Result<f32> {
                let raw = entry(c);
                let mut parsed = parse_kage_doc(&raw).map_err(io::Error::other)?;
                glyph.entries[h.first] = parsed.entries.remove(0);
                let ink = rasterize_doc_glyph(&glyph, store, StyleParams::mincho(), 128);
                Ok(iou_masks(&reference, &ink, 0.4))
            };
            let seed = entry(&h.c);
            let initial = test(&h.c)?;
            let (c, best) = polish(h.c.clone(), test, false)?;
            let mut weighted = |trial: &ComponentRef| -> io::Result<f32> {
                let mut parsed = parse_kage_doc(&entry(trial)).map_err(io::Error::other)?;
                glyph.entries[h.first] = parsed.entries.remove(0);
                let m = metrics(&glyph);
                let (a, b) = (m[0] - baseline[0], m[1] - baseline[1]);
                Ok(a.min(b) + 0.10 * (a + b) + 0.35 * (m[2] - baseline[2]).min(0.))
            };
            let mut record = json!({"first":h.first,"count":h.count,"name":c.name,"rms":h.rms,"seed":seed,"fit":entry(&c),"initial":initial,"iou":best});
            if job.focus.is_some() {
                record["indices"] = json!(h.indices);
            }
            if best >= baseline[0] - 0.020 {
                let start = if weighted(&c)? > weighted(&h.c)? {
                    c
                } else {
                    h.c.clone()
                };
                let (winner, _) = polish(start, weighted, true)?;
                let raw = entry(&winner);
                glyph.entries[h.first] = parse_kage_doc(&raw)
                    .map_err(io::Error::other)?
                    .entries
                    .remove(0);
                record["balanced"] = json!(raw);
                record["balanced_iou"] = json!(metrics(&glyph)[0]);
                if let Some(points) = points
                    && stretch::replay(&h.c, points.iter().copied(), store, 0.1001).is_none()
                {
                    record["probe"] = probe::nearby(&winner, &points, store, baseline, |saved| {
                        glyph.entries[h.first] = KageEntry::Component(saved);
                        metrics(&glyph)
                    });
                }
            }
            trials.push(record);
        }
    }
    Ok(json!({"id":job.id,"hits":count,"geometry":geometry,"trials":trials}))
}

fn metrics(
    job: &Case,
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    font: &RefFont,
) -> io::Result<Value> {
    let path = font
        .extract_kage_outline(skrifa::GlyphId::new(job.gid))
        .map_err(io::Error::other)?;
    let source = rasterize_kage_path(&path, 128);
    let target = build_target_glyph(
        &job.id,
        source.iter().map(|v| f32::from(*v) / 255.).collect(),
        ScriptHint::Kanji,
        0.4,
        1,
        false,
    );
    let x = evaluate_cross_style(&target, Some(&source), g, store);
    if !x.is_complete || !x.gothic_valid_path {
        return Err(io::Error::other("incomplete cross-style rendering"));
    }
    let reference = rasterize_kage_path(&path, 24);
    let view = render_doc_glyph(g, store, StyleParams::mincho());
    let ink: Vec<_> = rasterize_rendered(&view, 24)
        .iter()
        .map(|v| (v * 255.).round() as u8)
        .collect();
    let diff = count_enclosed_counters(&reference, 24)
        .0
        .abs_diff(count_enclosed_counters(&ink, 24).0);
    Ok(
        json!({"id":job.id,"small":compute_ious(&ink,&reference).0,"counter_error":diff,
        "strokes":view.strokes.len(),"status":x.mincho.status.as_str(),
        "landmarks":x.mincho.landmarks.total(),
        "cross":{"mincho_gaps":x.mincho_decl_tgaps+x.mincho_prox_tgaps,
          "gothic_gaps":x.gothic_decl_tgaps+x.gothic_prox_tgaps,
          "mincho_loss":x.ref_counters_128.saturating_sub(x.mincho_counters_128),
          "gothic_loss":x.gothic_ctr_loss(),
          "mincho_extra":x.mincho_counters_128.saturating_sub(x.ref_counters_128),
          "gothic_extra":x.gothic_counters_128.saturating_sub(x.ref_counters_128)}}),
    )
}

// Hide one existing component at a time. Find on the full edited root, then
// evaluate the exact span, including every alternative name before pruning.
fn controls(
    job: &Case,
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    index: &Index,
    blind: bool,
) -> io::Result<Value> {
    let mut rows = vec![];
    for (first, e) in g.entries.iter().enumerate() {
        let KageEntry::Component(c) = e else { continue };
        let group = resolve_glyph(
            &KageGlyph {
                entries: vec![e.clone()],
            },
            store,
            16,
        );
        let count = group.len();
        if !(3..=12).contains(&count) {
            continue;
        }
        let mut row = json!({"position":first,"count":count,"expected":c.name});
        for mode in ["flat", "jitter"] {
            let mut hidden = g.clone();
            let edits = group.iter().enumerate().map(|(s, r)| {
                let mut stroke = r.stroke.clone();
                if mode == "jitter" {
                    for (i, p) in stroke.points.iter_mut().enumerate() {
                        // Deterministic +/- 2 KAGE units per coordinate.
                        p.x += ((7 * s + 3 * i + 1) % 5) as f32 - 2.;
                        p.y += ((3 * s + 7 * i + 4) % 5) as f32 - 2.;
                    }
                }
                KageEntry::Stroke(stroke)
            });
            hidden.entries.splice(first..=first, edits);
            let parsed = parse_kage_doc(&hidden.to_kage_string()).map_err(io::Error::other)?;
            let all = find(&parsed, index, None);
            let matches: Vec<_> = all
                .iter()
                .filter(|h| h.first == first && h.count == count)
                .map(|h| json!({"name":h.c.name,"rms":h.rms}))
                .collect();
            row[mode] = json!(matches);
            if blind {
                row[format!("{mode}_root")] = json!(hidden.to_kage_string());
                // Include nested alternatives that end on the same entry.
                let nested: Vec<_> = all
                    .iter()
                    .filter(|h| h.first + h.count == first + count && h.first.abs_diff(first) == 1)
                    .map(|h| json!({"name":h.c.name,"first":h.first,"count":h.count,"rms":h.rms}))
                    .collect();
                row[format!("{mode}_nested")] = json!(nested);
            }
        }
        rows.push(row);
    }
    Ok(json!({"id":job.id,"controls":rows}))
}

// Separate the exterior from each enclosed area using four-connected white
// pixels. A gap, even at the edge of the canvas, opens the counter.
fn counters(mask: &[f32], side: usize) -> (Vec<bool>, Vec<usize>) {
    assert_eq!(mask.len(), side * side);
    let mut seen: Vec<_> = mask.iter().map(|&v| v >= 0.4).collect();
    let mut inside = vec![false; mask.len()];
    let mut areas = Vec::new();
    let mut pixels = Vec::new();
    for start in 0..seen.len() {
        if seen[start] {
            continue;
        }
        seen[start] = true;
        pixels.clear();
        pixels.push(start);
        let mut i = 0;
        let mut open = false;
        while i < pixels.len() {
            let at = pixels[i];
            i += 1;
            let (x, y) = (at % side, at / side);
            open |= x == 0 || x + 1 == side || y == 0 || y + 1 == side;
            let mut visit = |n: usize| {
                if !seen[n] {
                    seen[n] = true;
                    pixels.push(n);
                }
            };
            if x > 0 {
                visit(at - 1);
            }
            if x + 1 < side {
                visit(at + 1);
            }
            if y > 0 {
                visit(at - side);
            }
            if y + 1 < side {
                visit(at + side);
            }
        }
        if !open {
            areas.push(pixels.len());
            for &p in &pixels {
                inside[p] = true;
            }
        }
    }
    (inside, areas)
}

// Paint each neighbor separately. Two independent strokes on opposite sides
// of a frame must not be mistaken for a single stroke crossing it.
fn boundary(local: &[RenderedStroke], other: &[RenderedStroke], mask: &[f32]) -> Value {
    let (inside, areas) = counters(mask, 128);
    let mut neighbors = Vec::new();
    let mut indices = Vec::new();
    for (i, stroke) in other.iter().enumerate() {
        let ink = rasterize_rendered_strokes(std::slice::from_ref(stroke), 128);
        let mut counts = [0usize; 3]; // inside, on boundary, outside
        for (p, &v) in ink.iter().enumerate() {
            if v >= 0.4 {
                counts[if inside[p] {
                    0
                } else if mask[p] >= 0.4 {
                    1
                } else {
                    2
                }] += 1;
            }
        }
        if counts[0] != 0 {
            indices.push(i);
            neighbors.push(counts);
        }
    }
    // For two nested spans compare the extra leading stroke with the rest
    // of the proposed component and with the rest of the glyph separately.
    let lead = rasterize_rendered_strokes(&local[..1], 128);
    let contact = |group: &[RenderedStroke]| {
        rasterize_rendered_strokes(group, 128)
            .iter()
            .zip(&lead)
            .filter(|&(&a, &b)| a >= 0.4 && b >= 0.4)
            .count()
    };
    json!({"areas":areas, "neighbors":neighbors, "indices":indices, "strokes":local.len(),
           "lead_inner":contact(&local[1..]), "lead_outer":contact(other)})
}

// The second stroke of 凵 (third of 山) forms its base. Count contacts
// away from the two side joints. Keep strokes distinct across both styles.
fn joints(
    local: &[RenderedStroke],
    other: &[RenderedStroke],
    mask: &[f32],
    span: std::ops::Range<usize>,
) -> Value {
    let base = rasterize_rendered_strokes(&local[local.len() - 2..local.len() - 1], 128);
    let bar = base
        .iter()
        .enumerate()
        .filter(|(_, v)| **v >= 0.4)
        .map(|(p, _)| p % 128);
    let (left, right) = (bar.clone().min().unwrap_or(0), bar.max().unwrap_or(0));
    let edge = (right - left) / 6;
    let mut contacts = Vec::new();
    let mut skipped = Vec::new();
    for (i, s) in other.iter().enumerate() {
        let ink = rasterize_rendered_strokes(std::slice::from_ref(s), 128);
        let mut touch = 0;
        let mut middle = 0;
        for (p, &v) in ink.iter().enumerate() {
            if v < 0.4 {
                continue;
            }
            if mask[p] >= 0.4 {
                touch += 1;
            }
            if base[p] >= 0.4 && (left + edge..=right - edge).contains(&(p % 128)) {
                middle += 1;
            }
        }
        if middle > 0 {
            contacts.push([i, middle, s.source_entry_idx]);
        }
        if span.contains(&s.source_entry_idx) && touch > 0 {
            skipped.push([i, touch]);
        }
    }
    json!({"base":contacts,"skipped":skipped})
}

// Paint in context so the unchanged entries retain any interactions with the
// replaced strokes. Compare the untouched outlines independently in both styles.
fn layers(job: &Case, g: &KageGlyph, store: &MemoryGlyphStore, inspect: bool) -> io::Result<Value> {
    use moji_glyph_io::encode_ink_to_png_data_url as png;
    let (first, count) = job
        .region
        .ok_or_else(|| io::Error::other("missing region"))?;
    if count == 0 || first.saturating_add(count) > g.entries.len() {
        return Err(io::Error::other("invalid region"));
    }
    let span = first..first + count;
    let selection = match job.focus.as_deref() {
        None => span.clone().collect::<Vec<_>>(),
        Some([indices])
            if !indices.is_empty()
                && indices.windows(2).all(|w| w[0] < w[1])
                && indices.iter().all(|i| span.contains(i)) =>
        {
            indices.clone()
        }
        _ => return Err(io::Error::other("invalid stroke selection")),
    };
    let mut out = json!({"id":job.id});
    for (name, style) in [
        ("mincho", StyleParams::mincho()),
        ("gothic", StyleParams::gothic()),
    ] {
        let glyph = render_doc_glyph(g, store, style);
        let (local, other): (Vec<_>, Vec<_>) = glyph
            .strokes
            .into_iter()
            .partition(|s| selection.contains(&s.source_entry_idx));
        let mask = rasterize_rendered_strokes(&local, 128);
        if !mask.iter().any(|v| *v >= 0.4) {
            return Err(io::Error::other("empty region"));
        }
        if inspect {
            out[name] = boundary(&local, &other, &mask);
            if job.focus.is_some() && local.len() >= 3 {
                out[name]["joints"] = joints(&local, &other, &mask, span.clone());
            }
            continue;
        }
        out[name] = json!({"local":png(&mask,128,[181,65,22]),"other":png(&rasterize_rendered_strokes(&other,128),128,[27,43,37])});
    }
    Ok(out)
}

fn main() -> io::Result<()> {
    let mut args: Vec<_> = std::env::args().skip(1).collect();
    let include_short = args.last().is_some_and(|a| a == "--noisy-all");
    let probe_stretch = args.last().is_some_and(|a| a == "--probe-stretch");
    let noisy =
        include_short || probe_stretch || args.last().is_some_and(|a| a == "--noisy-stretch");
    let recover_stretch = noisy || args.last().is_some_and(|a| a == "--recover-stretch");
    if recover_stretch {
        args.pop();
    }
    if !(2..=3).contains(&args.len())
        || (probe_stretch && args[0] != "scan")
        || (recover_stretch && !matches!(&*args[0], "locate" | "scan"))
        || !matches!(
            &*args[0],
            "scan"
                | "contacts"
                | "parents"
                | "locate"
                | "measure"
                | "controls"
                | "blind"
                | "layers"
                | "boundary"
        )
    {
        return Err(io::Error::other(
            "expected scan|contacts|parents|locate|measure|controls|blind|layers|boundary library.json [gj-font] [--recover-stretch|--noisy-stretch|--noisy-all (locate or scan) | --probe-stretch (scan)]",
        ));
    }
    let lib: Library = serde_json::from_reader(std::fs::File::open(&args[1])?)?;
    let font = args
        .get(2)
        .map(|path| RefFont::load(Path::new(path), "reference").map_err(io::Error::other))
        .transpose()?;
    let mut store = MemoryGlyphStore::new();
    store.ignore_version = false;
    for (k, v) in lib.deps {
        store.insert(k, v);
    }
    let index = if args[0] == "contacts" {
        Index::new()
    } else {
        index(lib.names, &store)?
    };
    let trie = scattered::Trie::new(&index);
    let templates: HashMap<_, _> = if recover_stretch && args[0] == "locate" {
        index
            .values()
            .flatten()
            .map(|p| (&p.name, &p.points))
            .collect()
    } else {
        HashMap::new()
    };
    let jobs = io::stdin()
        .lock()
        .lines()
        .map(|l| Ok(serde_json::from_str::<Case>(&l?)?))
        .collect::<io::Result<Vec<_>>>()?;
    let results: Vec<io::Result<Value>> = jobs
        .par_iter()
        .map(|job| {
            let g = parse_kage_doc(&job.kage).map_err(io::Error::other)?;
            let ex = expand_doc_glyph(&g, &store, 16);
            if ex.truncated_depth
                || !ex.missing_refs.is_empty()
                || g.entries.len() != job.kage.split('$').count()
                || g.entries
                    .iter()
                    .any(|e| matches!(e, KageEntry::Transform(t) if !t.is_marker_only))
            {
                return Err(io::Error::other(format!("{} invalid root", job.id)));
            }
            if args[0] == "contacts" {
                return Ok(contacts::graph(&job.id, &g, &store));
            }
            if args[0] == "parents" {
                return parents::inspect(job, &g, &index);
            }
            let stretch = recover_stretch.then(|| Stretch {
                store: &store,
                min_noisy: noisy.then(|| stretch::minimum(&g, include_short)),
            });
            if args[0] == "locate" {
                let mut geometry = vec![];
                for h in trie.find(&g, stretch) {
                    let mut row =
                        json!({"indices":h.indices,"name":h.c.name,"rms":h.rms,"seed":entry(&h.c)});
                    if recover_stretch {
                        let points = h.points(&g);
                        // The jitter probes add at most 2, then round to tenths.
                        row["bounded"] =
                            json!(stretch::bounded(templates[&h.c.name], &points, 2.0501));
                        row["replayed"] = json!(
                            stretch::replay(&h.c, points.into_iter(), &store, 0.1001).is_some()
                        );
                        if noisy {
                            row["joint"] = json!(h.c.stretch.is_some() && row["replayed"] == false);
                        }
                    }
                    geometry.push(row);
                }
                return Ok(json!({"id":job.id,"geometry":geometry}));
            }
            if matches!(&*args[0], "layers" | "boundary") {
                return layers(job, &g, &store, args[0] == "boundary");
            }
            if matches!(&*args[0], "controls" | "blind") {
                return controls(job, &g, &store, &index, args[0] == "blind");
            }
            let font = font
                .as_ref()
                .ok_or_else(|| io::Error::other("expected gj-font"))?;
            if args[0] == "measure" {
                metrics(job, &g, &store, font)
            } else {
                let hits = if let Some(targets) = &job.targets {
                    if job.focus.is_some() {
                        return Err(io::Error::other("incompatible target filters"));
                    }
                    let mut hits = if targets.is_empty() {
                        vec![]
                    } else {
                        find(&g, &index, stretch)
                    };
                    hits.retain(|h| targets.iter().any(|(i, n)| h.first == *i && &h.c.name == n));
                    if hits.len() != targets.len() {
                        return Err(io::Error::other(format!(
                            "{} missing or duplicate targets",
                            job.id
                        )));
                    }
                    hits
                } else {
                    match &job.focus {
                        None => find(&g, &index, stretch),
                        Some(groups) if groups.is_empty() => vec![],
                        Some(groups) => trie
                            .find(&g, stretch)
                            .into_iter()
                            .filter(|h| groups.contains(&h.indices))
                            .collect(),
                    }
                };
                candidates(job, &g, &store, hits, font, probe_stretch)
            }
        })
        .collect();
    for row in results {
        println!("{}", row?)
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    const RAW: &str = "1:0:0:13:39:187:39$1:0:0:72:13:72:64$1:0:0:128:13:128:64";
    fn setup() -> (MemoryGlyphStore, Index) {
        let mut store = MemoryGlyphStore::new();
        store.ignore_version = false;
        store.insert("unit@2", RAW);
        let library = index(vec!["unit@2".to_string()], &store).unwrap();
        (store, library)
    }

    #[test]
    fn fitting_is_ordered_and_respects_version_and_endpoints() {
        let (store, indexed) = setup();
        assert!(index(vec!["unit@1".to_string()], &store).is_err());
        let raw = format!("99:0:0:0:0:200:200:unit@2${RAW}");
        let hit = find(&parse_kage_doc(&raw).unwrap(), &indexed, None);
        assert_eq!(hit.len(), 1);
        assert_eq!(hit[0].first, 1);
        assert_eq!(hit[0].count, 3);
        assert!(hit[0].rms < 0.0001);
        assert_eq!(hit[0].c.name, "unit@2");
        let changed = raw.replacen("1:0:0:72", "1:12:0:72", 1);
        assert!(find(&parse_kage_doc(&changed).unwrap(), &indexed, None).is_empty());
        let interrupted = RAW.replacen('$', "$0:0:0:0$", 1);
        assert!(find(&parse_kage_doc(&interrupted).unwrap(), &indexed, None).is_empty());
    }

    #[test]
    fn scattered_search_keeps_order_and_respects_markers_and_total_skip_budget() {
        let (_, indexed) = setup();
        let trie = scattered::Trie::new(&indexed);
        let (a, rest) = RAW.split_once('$').unwrap();
        let (b, c) = rest.split_once('$').unwrap();
        let extra = "1:12:13:20:20:20:80$";
        for (left, right) in [(0, 0), (1, 0), (4, 4), (2, 7)] {
            let raw = format!("{a}${}{b}${}{c}", extra.repeat(left), extra.repeat(right));
            let hits = trie.find(&parse_kage_doc(&raw).unwrap(), None);
            if left + right > 8 {
                assert!(hits.is_empty());
            } else {
                assert_eq!(hits.len(), 1);
                assert_eq!(hits[0].indices, [0, 1 + left, 2 + left + right]);
                assert_eq!(hits[0].c.name, "unit@2");
            }
        }
        for raw in [format!("{b}${a}${c}"), format!("{a}$0:0:0:0${rest}")] {
            assert!(trie.find(&parse_kage_doc(&raw).unwrap(), None).is_empty());
        }
        let raw = format!("{a}$99:0:0:0:0:200:200:unit@2${rest}");
        assert_eq!(
            trie.find(&parse_kage_doc(&raw).unwrap(), None)[0].indices,
            [0, 2, 3]
        );
    }

    #[test]
    fn hidden_component_at_end_roundtrips_even_with_a_neighbor() {
        let (store, indexed) = setup();
        let job = Case {
            id: "test".into(),
            gid: 1,
            kage: "1:0:0:10:199:180:199$99:0:0:11:22:170:188:unit@2".into(),
            region: None,
            focus: None,
            targets: None,
        };
        let g = parse_kage_doc(&job.kage).unwrap();
        let c = controls(&job, &g, &store, &indexed, true).unwrap();
        assert_eq!(c["controls"][0]["flat"][0]["name"], "unit@2");
        assert_eq!(c["controls"][0]["position"], 1);
        for mode in ["flat_root", "jitter_root"] {
            let hidden = c["controls"][0][mode].as_str().unwrap();
            assert!(!hidden.contains("unit"));
            assert_eq!(hidden.split('$').count(), 4);
        }
    }

    #[test]
    fn white_regions_open_to_any_edge_are_not_counters() {
        let mut mask = vec![0.; 25];
        for i in [1, 5, 7, 11, 12, 13, 17, 19, 23] {
            mask[i] = 0.4;
        }
        let (inside, areas) = counters(&mask, 5);
        assert_eq!(areas, [1, 1]);
        assert!(inside[6] && inside[18] && !inside[12]);
        mask[23] = 0.39;
        assert_eq!(counters(&mask, 5).1, [1]);
    }

    #[test]
    fn excluded_stem_is_a_neighbor_of_the_open_base() {
        let store = MemoryGlyphStore::new();
        let mut job = Case {
            id: "bowl".into(),
            gid: 0,
            kage: "1:0:13:32:30:32:170$1:0:32:100:10:100:170$1:2:2:32:170:168:170$1:0:23:168:30:168:170".into(),
            region: Some((0,4)),
            focus: Some(vec![vec![0,2,3]]), targets: None,
        };
        let g = parse_kage_doc(&job.kage).unwrap();
        let evidence = layers(&job, &g, &store, true).unwrap();
        for style in ["mincho", "gothic"] {
            let view = &evidence[style];
            assert_eq!(view["strokes"], 3);
            assert_eq!(view["joints"]["base"][0][2], 1);
            assert_eq!(view["joints"]["skipped"][0][0], 0);
        }
        job.focus = Some(vec![vec![0, 2, 4]]);
        assert!(layers(&job, &g, &store, true).is_err());
    }

    #[test]
    fn two_neighbors_are_not_one_crossing() {
        let store = MemoryGlyphStore::new();
        let frame =
            "1:12:13:30:30:30:170$1:2:2:30:30:170:30$1:22:23:170:30:170:170$1:2:2:30:170:170:170";
        for (extra, crossing) in [
            ("1:0:0:90:60:90:130$1:0:0:10:10:10:190", false),
            ("1:0:0:90:10:90:190", true),
        ] {
            let job = Case {
                id: "box".into(),
                gid: 0,
                region: Some((0, 4)),
                focus: None,
                targets: None,
                kage: format!("{frame}${extra}"),
            };
            let g = parse_kage_doc(&job.kage).unwrap();
            let result = layers(&job, &g, &store, true).unwrap();
            for style in ["mincho", "gothic"] {
                let touches = result[style]["neighbors"].as_array().unwrap();
                assert_eq!(touches.len(), 1);
                assert_eq!(touches[0][2].as_u64().unwrap() > 0, crossing);
            }
        }
    }

    #[test]
    fn reflections_and_collapsed_axes_do_not_match() {
        let (_, indexed) = setup();
        for replacement in ["187:39:13:39", "13:39:13:39"] {
            let raw = RAW.replace("13:39:187:39", replacement);
            assert!(find(&parse_kage_doc(&raw).unwrap(), &indexed, None).is_empty())
        }
    }
}

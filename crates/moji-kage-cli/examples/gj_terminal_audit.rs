//! Offline terminal experiment. Writes a report only, never edits the catalog.
#[path = "gj_terminal_audit/alignment.rs"]
mod alignment;
#[path = "gj_terminal_audit/merge.rs"]
mod merge;
#[path = "gj_terminal_audit/profile.rs"]
mod profile;
#[path = "gj_terminal_audit/topology.rs"]
mod topology;
#[path = "gj_terminal_audit/uroko.rs"]
mod uroko;
use clap::Parser;
use moji_kage_engine::{
    FontStyle, StyleParams, rasterize_doc_glyph, variable::mincho_params_for_weight,
};
use moji_kage_eval::{
    metrics::{compute_ious, count_enclosed_counters},
    quality::compute_topology_summary,
    raster::rasterize_kage_path,
    ref_font::RefFont,
};
use moji_kage_format::{
    MemoryGlyphStore, analyze_kage_doc,
    doc::{KageEntry, KageGlyph, KageStroke, StrokeKind, expand_doc_glyph, parse_kage_doc},
    expand_glyph, load_dump_file,
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, HashSet},
    fs,
    path::PathBuf,
};

#[derive(Parser)]
struct Args {
    #[arg(long)]
    acgjm: PathBuf,
    #[arg(long)]
    dump: PathBuf,
    #[arg(long, default_value = "crates/moji-kage-editor/public/gj-catalog.json")]
    catalog: PathBuf,
    /// Include paired render features and structure checks for the offline uroko pilot.
    #[arg(long)]
    uroko_features: bool,
    /// Render a catalog review using calibrated model coefficients from the pilot report.
    #[arg(long, requires = "uroko_review_dir", conflicts_with = "uroko_features")]
    uroko_review_model: Option<PathBuf>,
    /// Output directory for the offline review images and manifest.
    #[arg(long, requires = "uroko_review_model")]
    uroko_review_dir: Option<PathBuf>,
}

#[derive(Deserialize)]
struct Catalog {
    generated_phase: String,
    dependencies: BTreeMap<String, String>,
    items: Vec<Item>,
}
#[derive(Deserialize)]
struct Item {
    figure_name: String,
    provisional_codepoint_hex: String,
    strategy: String,
    kage: String,
}

fn render(g: &KageGlyph, store: &MemoryGlyphStore, p: StyleParams, size: u32) -> Vec<u8> {
    rasterize_doc_glyph(g, store, p, size)
        .iter()
        .map(|v| (v * 255.).round() as u8)
        .collect()
}

// Explicit alternatives keep other strokes, modifiers and component references intact.
fn alternatives(s: &KageStroke) -> Option<(&'static str, &'static [u32])> {
    let start = s.points.first()?;
    let end = s.points.last()?;
    let dx = end.x - start.x;
    let dy = end.y - start.y;
    match s.kind {
        StrokeKind::Straight if dx > 15. && dy.abs() < dx * 0.15 => Some(("uroko", &[0, 2])),
        StrokeKind::Straight | StrokeKind::Curve | StrokeKind::Cubic
            if dy > 20. && dx.abs() < dy * 0.35 =>
        {
            Some(("hook", &[0, 4]))
        }
        StrokeKind::Curve | StrokeKind::Cubic | StrokeKind::VertCurve if dy > 10. && dx < -10. => {
            Some(("sweep", &[0, 7]))
        }
        _ => None,
    }
}

// A terminal-only edit has no mandate to remove a separate mark or
// change a counter. Stroke reconstruction can repair a broken connection.
fn terminal_structure_changed(before: &[u8], after: &[u8], size: u32) -> bool {
    if count_enclosed_counters(before, size as usize).0
        != count_enclosed_counters(after, size as usize).0
    {
        return true;
    }
    if size != 128 {
        return false;
    }
    let topology = compute_topology_summary(before, after);
    topology.errors() != 0
        || topology.cc_diff != 0
        || compute_topology_summary(after, before).errors() != 0
}

fn preserves_shape(
    a: &KageGlyph,
    b: &KageGlyph,
    store: &MemoryGlyphStore,
    p: StyleParams,
    reference: Reference<'_>,
) -> Result<(), &'static str> {
    let old = analyze_kage_doc(a, store).summary;
    let new = analyze_kage_doc(b, store).summary;
    if new.p0_count > old.p0_count || new.p1_count > old.p1_count {
        return Err("naturalness");
    }
    for style in [FontStyle::Mincho, FontStyle::Gothic] {
        let weights: &[u16] = if style == FontStyle::Mincho {
            &[300, 400, 700]
        } else {
            &[400]
        };
        for &weight in weights {
            let mut params = p;
            params.style = style;
            if weight != 400 {
                params.mincho = mincho_params_for_weight(&p.mincho, weight);
            }
            for size in [128, 48, 24] {
                let before = render(a, store, params, size);
                let after = render(b, store, params, size);
                if a.entries.len() == b.entries.len()
                    && terminal_structure_changed(&before, &after, size)
                {
                    return Err("terminal_structure");
                }
                let target = reference.mask(store, params, size);
                for &threshold in if size == 128 {
                    &[102, 128][..]
                } else {
                    &[128][..]
                } {
                    if !topology::supported(&before, &after, &target, size as usize, threshold) {
                        return Err(match size {
                            128 => "topology128",
                            48 => "topology48",
                            _ => "topology24",
                        });
                    }
                }
            }
        }
    }
    Ok(())
}

// Check the ink of every other stroke, including expanded components.
// A connected endpoint needs a neighbour on the tip. An open one needs clearance.
fn context_allows(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    p: StyleParams,
    index: usize,
    kind: &str,
    code: u32,
    target: &[u8],
) -> bool {
    let KageEntry::Stroke(stroke) = &g.entries[index] else {
        return false;
    };
    let tip = stroke.points.last().unwrap();
    let mut others = g.clone();
    others.entries.remove(index);
    let ink = render(&others, store, p, 128);
    let distance = nearest_ink_distance_squared(&ink, tip.x, tip.y);
    if kind == "hook" && code == 4 {
        // A left hook must extend beyond the stem in the reference itself.
        let protrusion = target
            .iter()
            .enumerate()
            .filter(|(i, v)| {
                let dx = (*i % 128) as f32 + 0.5 - tip.x * 0.64;
                let dy = (*i / 128) as f32 + 0.5 - tip.y * 0.64;
                (-10.0..=-4.0).contains(&dx)
                    && (-6.0..=1.0).contains(&dy)
                    && **v >= 128
                    && ink[*i] < 128
            })
            .count();
        if protrusion < 3 {
            return false;
        }
    }
    if kind == "uroko" && code != 0 {
        distance <= 1.
    } else {
        distance >= 16.
    }
}

fn nearest_ink_distance_squared(ink: &[u8], tip_x: f32, tip_y: f32) -> f32 {
    ink.iter()
        .enumerate()
        .filter(|(_, v)| **v >= 128)
        .map(|(i, _)| {
            let x = (i % 128) as f32 + 0.5 - tip_x * 0.64;
            let y = (i / 128) as f32 + 0.5 - tip_y * 0.64;
            x * x + y * y
        })
        .fold(f32::INFINITY, f32::min)
}

// Require agreement on the pixels that actually changed, including erasures.
fn local_agreement(before: &[u8], after: &[u8], target: &[u8]) -> bool {
    let mut movement = 0i64;
    let mut gain = 0i64;
    for ((a, b), r) in before.iter().zip(after).zip(target) {
        movement += i64::from(a.abs_diff(*b));
        gain += i64::from(a.abs_diff(*r)) - i64::from(b.abs_diff(*r));
    }
    movement >= 255 && gain * 2 >= movement
}

#[derive(Clone, Copy)]
enum Reference<'a> {
    Font(&'a kurbo::BezPath),
    Original(&'a KageGlyph),
}

impl Reference<'_> {
    fn mask(self, store: &MemoryGlyphStore, p: StyleParams, size: u32) -> Vec<u8> {
        match self {
            Self::Font(path) => rasterize_kage_path(path, size),
            Self::Original(g) => render(g, store, p, size),
        }
    }
}

fn validate_candidate(
    g: &KageGlyph,
    candidate: &KageGlyph,
    store: &MemoryGlyphStore,
    p: StyleParams,
    reference: Reference<'_>,
    gain: f64,
) -> Result<(), &'static str> {
    if gain < 0.0005 {
        return Err("gain");
    }
    for size in [48, 24] {
        let mask = reference.mask(store, p, size);
        let before = compute_ious(&render(g, store, p, size), &mask);
        let after = compute_ious(&render(candidate, store, p, size), &mask);
        if after.1 < before.1 || after.0 < before.0 {
            return Err(if size == 48 { "iou48" } else { "iou24" });
        }
    }
    preserves_shape(g, candidate, store, p, reference)
}

fn trial(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    p: StyleParams,
    reference: &kurbo::BezPath,
    only: Option<usize>,
) -> Value {
    let target = rasterize_kage_path(reference, 128);
    let before = render(g, store, p, 128);
    let base = compute_ious(&before, &target);
    let mut best = base.1;
    let mut selected = None;
    let mut tested = 0;
    for (i, entry) in g.entries.iter().enumerate() {
        if only.is_some_and(|j| j != i) {
            continue;
        }
        let KageEntry::Stroke(s) = entry else {
            continue;
        };
        let Some((kind, codes)) = alternatives(s) else {
            continue;
        };
        if !codes.contains(&s.tail_shape()) {
            continue;
        }
        for &code in codes {
            if code == s.tail_shape() {
                continue;
            }
            let mut candidate = g.clone();
            let KageEntry::Stroke(edit) = &mut candidate.entries[i] else {
                unreachable!()
            };
            edit.tail = edit.tail - edit.tail_shape() + code;
            tested += 1;
            let after = render(&candidate, store, p, 128);
            let score = compute_ious(&after, &target);
            if score.1 > best
                && score.0 >= base.0
                && local_agreement(&before, &after, &target)
                && context_allows(g, store, p, i, kind, code, &target)
            {
                best = score.1;
                selected = Some((i, kind, s.tail_shape(), code, candidate));
            }
        }
    }
    let mut report = json!({"tested":tested,"soft_before":base.1,"decision":"keep"});
    if let Some((i, kind, from, code, candidate)) = selected {
        report["soft_gain"] = json!(best - base.1);
        if validate_candidate(
            g,
            &candidate,
            store,
            p,
            Reference::Font(reference),
            best - base.1,
        )
        .is_ok()
        {
            report["decision"] = json!("candidate");
            report["edit"] = json!({"index":i,"kind":kind,"from":from,"tail":code});
        }
    }
    report
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    let catalog: Catalog = serde_json::from_slice(&fs::read(args.catalog)?)?;
    let mut store = MemoryGlyphStore::new();
    for (key, raw) in &catalog.dependencies {
        store.insert(key, raw);
    }
    let font = RefFont::load(&args.acgjm, "acgjm")?;
    let mut p = StyleParams::for_style(FontStyle::Mincho);
    let mincho: Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))?;
    let gothic: Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v7-bunsen.json"))?;
    p.mincho = serde_json::from_value(mincho["params"].clone())?;
    p.gothic = serde_json::from_value(gothic["params"].clone())?;
    let names = font.reverse_post_names();
    let mut seen = HashSet::new();
    let mut inputs = Vec::new();
    for item in &catalog.items {
        let id = item.figure_name.to_lowercase();
        let cp = u32::from_str_radix(item.provisional_codepoint_hex.trim_start_matches("U+"), 16)?;
        let gid = font
            .glyph_id_by_char(char::from_u32(cp).ok_or("invalid codepoint")?)
            .ok_or("missing codepoint")?;
        if names.get(&gid) != Some(&id) || !seen.insert(id.clone()) {
            return Err(format!("invalid mapping {id}").into());
        }
        let g = parse_kage_doc(&item.kage)?;
        let e = expand_doc_glyph(&g, &store, 12);
        if !e.missing_refs.is_empty()
            || !e.cycle_refs.is_empty()
            || e.truncated_depth
            || e.strokes.is_empty()
        {
            return Err(format!("incomplete {id}").into());
        }
        inputs.push((id, g, font.extract_kage_outline(gid)?, &item.strategy));
    }
    if let (Some(model), Some(dir)) = (args.uroko_review_model, args.uroko_review_dir) {
        return uroko::review(&inputs, &store, p, &model, &dir, &catalog.generated_phase);
    }
    let results: Vec<_> = inputs
        .par_iter()
        .map(|(id, g, path, strategy)| {
            let mut row = trial(g, &store, p, path, None);
            row["id"] = json!(id);
            row["strategy"] = json!(strategy);
            row["priority_merge"] = json!(
                *strategy == "skeleton_trace"
                    || analyze_kage_doc(g, &store).summary.tiny_line_stubs > 0
            );
            row["merge"] = merge::trial(g, &store, p, Reference::Font(path));
            row
        })
        .collect();
    let dump = load_dump_file(&args.dump)?;
    let mut controls = Vec::new();
    let mut merge_inputs = Vec::new();
    for n in 1..=9420 {
        let id = format!("gj{n:06}");
        if seen.contains(&id) {
            continue;
        }
        let expanded = expand_glyph(&dump, &format!("jgj-{n:06}"), 12);
        if expanded.truncated_depth
            || !expanded.missing_refs.is_empty()
            || !expanded.cycle_refs.is_empty()
        {
            continue;
        }
        let Some(entries) = expanded
            .strokes
            .iter()
            .map(|s| KageStroke::try_from_expanded_stroke(s).map(KageEntry::Stroke))
            .collect::<Option<Vec<_>>>()
        else {
            continue;
        };
        let Some(gid) = font.glyph_id_by_post_name(&id) else {
            continue;
        };
        let original = KageGlyph { entries };
        let path = font.extract_kage_outline(gid)?;
        merge_inputs.push((id.clone(), original.clone(), path.clone()));
        let mut covered = HashSet::new();
        for (i, e) in original.entries.iter().enumerate() {
            let KageEntry::Stroke(s) = e else { continue };
            let Some((kind, codes)) = alternatives(s) else {
                continue;
            };
            // Sample both directions. A real connected bar is a negative control
            // for adding a finial, and a positive control for removing one.
            let expected = s.tail_shape();
            if !codes.contains(&expected) || !covered.insert(kind) {
                continue;
            }
            let from = if expected == 0 { codes[1] } else { 0 };
            let mut damaged = original.clone();
            let KageEntry::Stroke(edit) = &mut damaged.entries[i] else {
                unreachable!()
            };
            edit.tail = edit.tail - expected + from;
            controls.push((
                id.clone(),
                kind,
                i,
                expected,
                from,
                original.clone(),
                damaged,
                path.clone(),
            ));
        }
    }
    let checks: Vec<_> = controls
        .par_iter()
        .map(|control| {
            let (id, kind, i, expected, from, original, damaged, path) = control;
            let clean = trial(original, &store, p, path, Some(*i));
            let repair = trial(damaged, &store, p, path, Some(*i));
            let mut row = json!({
                "id":id, "kind":kind, "index":i, "expected":expected, "from":from,
                "clean_choice":clean["edit"]["tail"], "repair_choice":repair["edit"]["tail"]
            });
            if args.uroko_features && *kind == "uroko" {
                row["uroko"] = uroko::features(original, &store, p, path, *i);
            }
            row
        })
        .collect();
    let merges: Vec<_> = merge_inputs
        .par_iter()
        .map(|(id, g, path)| {
            let mut row = merge::control(g, &store, p, path);
            row["id"] = json!(id);
            row
        })
        .collect();
    println!(
        "{}",
        json!({"phase":catalog.generated_phase,"merge_controls":merges,"controls":checks,"results":results})
    );
    Ok(())
}

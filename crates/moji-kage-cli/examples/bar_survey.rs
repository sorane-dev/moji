//! Enumerate horizontal approaches and record actual layers for a geometry audit.
#[allow(dead_code)]
#[path = "../src/ai_catalog.rs"]
mod ai_catalog;
#[allow(dead_code)]
#[path = "../src/kage_overlay.rs"]
mod kage_overlay;

use moji_kage_engine::{
    MinchoParams,
    finish::{
        self, Mode, Pen,
        crossbar::{Stop, rooms},
    },
    optical::{self, Pressure, Treatment},
};
use moji_kage_format::{
    ExpandedStroke, GlyphStore, MemoryGlyphStore, Stroke, expand_glyph, expand_kage,
    load_dump_with_history, parse_kage,
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::json;
use std::collections::BTreeMap;
use std::{
    env,
    fs::{File, read_to_string},
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(Deserialize)]
struct Preset {
    params: MinchoParams,
}

fn candidates(src: &[ExpandedStroke]) -> Vec<(usize, usize, bool)> {
    let mut result = Vec::new();
    for (i, stroke) in src.iter().enumerate() {
        let ExpandedStroke::Straight {
            head, tail, p1, p2, ..
        } = stroke
        else {
            continue;
        };
        if !matches!(tail.base, 0 | 2) || (p2.y - p1.y).abs() > 0.1 || p2.x - p1.x < 10. {
            continue;
        }
        // Separate open from joining identities. A join ends on the
        // centre of a post. An approach may stop in its ink when reduced.
        let mut pick = None;
        for (j, other) in src.iter().enumerate() {
            let ExpandedStroke::Straight { p1: q1, p2: q2, .. } = other else {
                continue;
            };
            let gap = q1.x - p2.x;
            if (q1.x - q2.x).abs() > 0.15
                || !(-1.0..=32.).contains(&gap)
                || q1.y > p2.y - 2.
                || q2.y < p2.y + 2.
            {
                continue;
            }
            if pick.is_none_or(|(d, _)| d > gap) {
                pick = Some((gap, j));
            }
        }
        if let Some((d, j)) = pick
            && (tail.base == 0 || (head.base == 2 && d < 1.))
        {
            result.push((i, j, tail.base == 0))
        }
    }
    result
}

// Make a portable *instance* for the marked roots. Freeze each requested
// component reference, recording the key actually used. Re-expansion has
// to match the full glyph store before the instance can be shown.
fn draft(store: &MemoryGlyphStore, name: &str) -> Result<String, String> {
    let input = expand_glyph(store, name, 12);
    if input.strokes.is_empty()
        || input.truncated_depth
        || !input.cycle_refs.is_empty()
        || !input.missing_refs.is_empty()
    {
        return Err(format!("invalid input {name}"));
    }
    let root = store
        .get_exact(name)
        .ok_or_else(|| format!("missing {name}"))?;
    let mut deps = BTreeMap::new();
    let mut by_ref = BTreeMap::new();
    let mut exact = MemoryGlyphStore::new();
    exact.ignore_version = false;
    let mut todo = vec![root];
    while let Some(text) = todo.pop() {
        for line in parse_kage(text) {
            let Stroke::ComponentRef { name: child, .. } = line else {
                continue;
            };
            if deps.contains_key(&child) {
                continue;
            }
            let (resolved, src) = store
                .get_resolved(&child)
                .ok_or_else(|| format!("missing {child}"))?;
            by_ref.insert(child.clone(), resolved.to_owned());
            deps.insert(child.clone(), src);
            exact.insert(child, src);
            todo.push(src)
        }
    }
    let after = expand_kage(&exact, root, 12);
    if after.strokes != input.strokes
        || after.truncated_depth
        || !after.missing_refs.is_empty()
        || !after.cycle_refs.is_empty()
    {
        return Err(format!("snapshot differs {name}"));
    }
    Ok(json!({"name":name,"kage":root,"deps":deps,"resolved":by_ref}).to_string())
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args_os().skip(1).map(PathBuf::from).collect();
    let export = args.last().is_some_and(|s| s.as_os_str() == "--sources");
    let [dump, list, catalog, overlay, out] = &args[..args.len() - usize::from(export)] else {
        return Err("usage: bar_survey DUMP NAMES CATALOG OVERLAY OUTPUT.jsonl [--sources]".into());
    };
    let base = Pen::parse(finish::BOOK)?;
    let weight = optical::Pen::parse(optical::WEIGHTS)?;
    let p: MinchoParams =
        serde_json::from_slice::<Preset>(include_bytes!("../../../presets/mincho-v6.json"))?.params;
    let all = read_to_string(list)?;
    let set = all.lines().filter(|k| !k.is_empty()).collect::<Vec<_>>();
    let mut library = load_dump_with_history(dump)?;
    let ai = ai_catalog::overlay_ai_catalog(&mut library, catalog)?;
    let reviewed = kage_overlay::load_kage_overlay(&mut library, overlay)?;
    eprintln!("catalog={} patches={}", ai.applied_count, reviewed.applied);
    let mut writer = BufWriter::new(File::create_new(out)?);
    let draw = |name: &&str| -> Result<String, String> {
        if export {
            return draft(&library, name);
        }
        let src = expand_glyph(&library, name, 12);
        if src.truncated_depth
            || !src.missing_refs.is_empty()
            || !src.cycle_refs.is_empty()
            || src.strokes.is_empty()
        {
            return Ok(json!({"name":name,"missing":true,"refs":src.missing_refs,"cycle":src.cycle_refs,"deep":src.truncated_depth}).to_string());
        }
        let bars = candidates(&src.strokes);
        let mut info = json!({"name":name,"bars":bars,"count":src.strokes.len()});
        if !bars
            .iter()
            .any(|(i, _, open)| *open && src.strokes[*i].head().base == 2)
        {
            return Ok(info.to_string());
        }
        let a = optical::analyze(&src.strokes, &p);
        let mut series = Vec::new();
        for w in [
            Pressure::Regular,
            Pressure::Light(&weight),
            Pressure::Medium(&weight),
        ] {
            let num = w.coordinate();
            let layers = w.layers(&a, &p, Treatment::Balanced);
            let mut fixed = layers.clone();
            let marks = base.apply_for_print(&a, &mut fixed, num, Mode::Context)?;
            let swaps: Vec<_> = fixed
                .iter()
                .zip(layers.iter())
                .enumerate()
                .filter(|(_, (b, a))| b != a)
                .map(|(i, (b, _))| (i, b.to_svg()))
                .collect();
            let original = layers.iter().map(|p| p.to_svg()).collect::<Vec<_>>();
            let mut measurements = Vec::new();
            for room in rooms(&a, &layers, num) {
                let mut proposals = Vec::new();
                for mode in [Mode::Fixed, Mode::Context] {
                    let item = Stop::bundled()
                        .propose(room, &layers, mode)
                        .map(|(report, path)| json!({"report":report,"path":path.to_svg()}));
                    proposals.push(item);
                }
                measurements.push(json!({"room":room,"proposals":proposals}));
            }
            series.push(json!({"weight":num,"source":original,"book":swaps,"marks":marks,"measures":measurements}));
        }
        let skeleton = src
            .strokes
            .iter()
            .map(|s| {
                let points = s
                    .all_points()
                    .iter()
                    .map(|p| [p.x, p.y])
                    .collect::<Vec<_>>();
                json!([
                    format!("{:?}", s.kind()),
                    s.head().raw,
                    s.tail().raw,
                    points
                ])
            })
            .collect::<Vec<_>>();
        info["strokes"] = json!(skeleton);
        info["cuts"] = json!(series);
        Ok(info.to_string())
    };
    for (j, chunk) in set.chunks(256).enumerate() {
        let lines = chunk.par_iter().map(draw).collect::<Result<Vec<_>, _>>()?;
        for line in lines {
            writeln!(writer, "{line}")?
        }
        if j % 32 == 0 {
            eprintln!("scanned {}", (j + 1) * 256)
        }
    }
    writer.flush()?;
    Ok(())
}

//! Local, opt-in experiment. No catalog writes or changes to standard KAGE.
pub(super) mod audit;
mod hook;
mod join;
pub(super) mod milestone;
pub(super) mod mincho_fit;
mod pen;
mod select;
mod terminal;
mod trim;
use moji_glyph_io::{ScriptHint, TargetGlyph, build_target_glyph, encode_ink_to_png_data_url};
use moji_kage_ai::{OptimizeConfig, QualityReport, evaluate_rendered_128, optimize_kage};
use moji_kage_engine::{
    RenderOptions,
    brush::{BrushCurve, BrushPath, centerline_kage, paint},
    render_strokes,
};
use moji_kage_eval::{
    RefFont,
    metrics::{chamfer_and_hausdorff95, compute_ious, count_enclosed_counters},
    rasterize_kage_path,
};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{KageEntry, KageGlyph, KageStroke, parse_kage_doc},
    expand_glyph,
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, fs, path::Path};

#[derive(Deserialize)]
struct Input {
    cp: String,
    kage: String,
    gid: String,
    raw: String,
    deps: BTreeMap<String, String>,
}

fn floats(m: &[u8]) -> Vec<f32> {
    m.iter().map(|p| *p as f32 / 255.).collect()
}
fn quality(t: &TargetGlyph, m: &[u8]) -> QualityReport {
    evaluate_rendered_128(t, &floats(m), 0, 0)
}
fn no_worse(a: &QualityReport, b: &QualityReport) -> bool {
    a.topology.missing_marks <= b.topology.missing_marks
        && a.topology.opened_counters <= b.topology.opened_counters
        && a.topology.new_counters <= b.topology.new_counters
        && a.connectivity.breaks <= b.connectivity.breaks
        && a.connectivity.joins <= b.connectivity.joins
}
fn distant_ink(t: &TargetGlyph, m: &[u8]) -> usize {
    m.iter()
        .zip(&t.features_128.sdf)
        .filter(|(ink, d)| **ink >= 128 && **d > 2. / 32.)
        .count()
}
fn prefer(t: &TargetGlyph, reference: &[u8], candidate: &[u8], old: &[u8]) -> bool {
    let gap = |m: &[u8]| {
        count_enclosed_counters(m, 128)
            .0
            .abs_diff(count_enclosed_counters(reference, 128).0)
    };
    compute_ious(candidate, reference).0 >= compute_ious(old, reference).0
        && distant_ink(t, candidate) <= distant_ink(t, old)
        && gap(candidate) <= gap(old)
        && no_worse(&quality(t, candidate), &quality(t, old))
}
fn standard(store: &MemoryGlyphStore, raw: &str) -> Result<[Vec<u8>; 2], String> {
    let mut store = store.clone();
    store.insert("cursive-candidate", raw);
    let ex = expand_glyph(&store, "cursive-candidate", 12);
    if !ex.missing_refs.is_empty() || ex.strokes.is_empty() {
        return Err("incomplete candidate".into());
    }
    let path = render_strokes(&ex.strokes, &RenderOptions::default()).map_err(|e| e.to_string())?;
    Ok([128, 256].map(|n| rasterize_kage_path(&path, n)))
}
fn image(m: &[u8]) -> String {
    encode_ink_to_png_data_url(&floats(m), 256, [24, 38, 48])
}
fn quantize(paths: &mut [BrushPath]) {
    // Keep the saved geometry and the 0.1-unit KAGE export identical.
    for path in paths {
        let quantize = |p: &mut moji_kage_format::doc::Point| {
            p.x = (10. * p.x).round() / 10.;
            p.y = (10. * p.y).round() / 10.;
        };
        quantize(&mut path.start);
        for c in &mut path.curves {
            quantize(&mut c.c1);
            quantize(&mut c.c2);
            quantize(&mut c.end);
        }
    }
}

struct Prepared {
    cp: u32,
    gid: u32,
    path: kurbo::BezPath,
    refs: [Vec<u8>; 2],
    t: TargetGlyph,
    store: MemoryGlyphStore,
    flat: KageGlyph,
}

fn prepare(font: &RefFont, row: &Input) -> Result<Prepared, String> {
    let id = &row.kage;
    let cp = crate::parse_codepoint(&row.cp)?;
    let ch = char::from_u32(cp).ok_or("invalid char")?;
    let gid = font.glyph_id_by_char(ch).ok_or("missing reference")?;
    if gid.to_u32().to_string() != row.gid {
        return Err("reference glyph ID mismatch".into());
    }
    let path = font.extract_kage_outline(gid).map_err(|e| e.to_string())?;
    let refs = [128, 256].map(|size| rasterize_kage_path(&path, size));
    let t = build_target_glyph(id, floats(&refs[0]), ScriptHint::Kuzushiji, 0.95, 1, false);
    let mut store = MemoryGlyphStore::new();
    for (k, v) in &row.deps {
        store.insert(k, v);
    }
    store.insert(id, &row.raw);
    let ex = expand_glyph(&store, id, 12);
    if !ex.missing_refs.is_empty() || ex.strokes.is_empty() {
        return Err("empty or unresolved KAGE".into());
    }
    let flat = KageGlyph {
        entries: ex
            .strokes
            .iter()
            .map(|s| KageEntry::Stroke(KageStroke::from_expanded_stroke(s)))
            .collect(),
    };
    Ok(Prepared {
        cp,
        gid: gid.to_u32(),
        path,
        refs,
        t,
        store,
        flat,
    })
}

fn evaluate(
    font: &RefFont,
    row: &Input,
    out: &Path,
    refine: bool,
    lock_standard: bool,
    gj: bool,
    trim_strays: bool,
) -> Result<Value, String> {
    let id = &row.kage;
    let Prepared {
        cp,
        gid,
        path,
        refs,
        t,
        store,
        flat,
    } = prepare(font, row)?;
    let cfg = OptimizeConfig {
        prune_redundant_strokes: false,
        optimize_ornaments: false,
        ..Default::default()
    };
    let opt = if lock_standard {
        flat.clone()
    } else {
        optimize_kage(&t, &flat, &store, &cfg).0
    };
    if opt.entries.len() != flat.entries.len() {
        return Err("stroke alignment lost".into());
    }
    let selected = join::selected(&flat);
    let smooth = if lock_standard {
        opt.clone()
    } else {
        join::run(&selected, &opt, &refs[0])
    };
    let parse = |g: &KageGlyph| parse_kage_doc(&g.to_kage_string()).map_err(|e| format!("{e:?}"));
    let opt = parse(&opt)?;
    let smooth = parse(&smooth)?;
    let angles = |g: &KageGlyph| {
        selected
            .iter()
            .map(|&i| join::measure(g, i).1)
            .collect::<Vec<_>>()
    };
    let before = angles(&opt);
    let after = angles(&smooth);
    let opt_m = standard(&store, &opt.to_kage_string())?;
    let smooth_m = standard(&store, &smooth.to_kage_string())?;
    let use_smooth = after.iter().sum::<f32>() < before.iter().sum::<f32>()
        && prefer(&t, &refs[0], &smooth_m[0], &opt_m[0]);
    let fallback = if use_smooth { &smooth } else { &opt };
    let mut separate = pen::infer(&t, fallback, &refs[0], false);
    let width_only = lock_standard.then(|| {
        let mut paths = separate.clone();
        pen::fit_parameters(&mut paths, &refs[0], true);
        let simple = pen::draw(&paths, 256);
        let depth = pen::refine_widths(&mut paths, &t, &refs[0]);
        (depth, paths, simple)
    });
    let mut merged = pen::infer(&t, fallback, &refs[0], true);
    let merges = separate.len() - merged.len();
    paint(&separate, 128, &mut vec![0; 128 * 128])?;
    pen::fit(&mut separate, &refs[0]);
    if merges == 0 {
        merged = separate.clone()
    } else {
        pen::fit(&mut merged, &refs[0]);
    }
    let masks = |paths: &[BrushPath]| [128, 256].map(|size| pen::draw(paths, size));
    let separate_m = masks(&separate);
    let merged_m = masks(&merged);
    let use_merged = merges > 0 && prefer(&t, &refs[0], &merged_m[0], &separate_m[0]);
    let mut paths = if use_merged { merged } else { separate };
    let pruned = pen::prune(&mut paths, &refs[0], &t);
    quantize(&mut paths);
    let initial = masks(&paths);
    let initial_brush = paths.clone();
    if refine {
        pen::refine(&mut paths, &t, &refs[0]);
    }
    let fixed = pen::fixed(&paths, &refs[0]);
    let per_segment = pen::per_segment(&fixed, &refs[0]);
    let tiered = join::tiers(fallback, &refs[0]).to_kage_string();
    let projection = centerline_kage(&paths).to_kage_string();
    let variable = masks(&paths);
    let review = !prefer(
        &t,
        &refs[0],
        &variable[0],
        if use_smooth { &smooth_m[0] } else { &opt_m[0] },
    );
    let mut images = json!({"reference":image(&refs[1])});
    let mut metrics = json!({});
    let mut record = |key: &str, m: &[Vec<u8>; 2]| {
        let (iou, soft) = compute_ious(&m[0], &refs[0]);
        let (ch, h95) = chamfer_and_hausdorff95(&m[0], &refs[0], 128);
        let q = quality(&t, &m[0]);
        metrics[key] = json!({
            "iou": iou, "soft": soft, "iou256": compute_ious(&m[1], &refs[1]).0,
            "chamfer": ch, "h95": h95, "topology": q.topology,
            "connectivity": q.connectivity, "ends": q.landmarks.ends,
            "cc_diff": q.cc_diff,
            "distant": distant_ink(&t, &m[0]),
            "holes": count_enclosed_counters(&m[0], 128).0
        });
        images[key] = json!(image(&m[1]));
    };
    let source = standard(&store, &row.raw)?;
    record("source", &source);
    record("opt", &opt_m);
    record("smooth", &smooth_m);
    record("separate", &separate_m);
    record("merged", &merged_m);
    record("tiered", &standard(&store, &tiered)?);
    record("segment", &masks(&per_segment));
    record("fixed", &masks(&fixed));
    record("projected", &standard(&store, &projection)?);
    if refine {
        record("initial", &initial);
    }
    record("variable", &variable);
    let fine = (lock_standard && refine).then(|| {
        let mut candidate = pen::fine(&paths, &refs[0]);
        if gj {
            select::repair(&t, &refs[0], &mut candidate);
        }
        candidate
    });
    let fine_m = fine.as_deref().map(masks);
    if let Some(m) = &fine_m {
        record("fine", m);
    }
    let mut selection = width_only.as_ref().map(|(_, width, _)| {
        let width_m = masks(width);
        record("width_only", &width_m);
        select::select(
            &t,
            &refs[0],
            &source[0],
            &width_m[0],
            &variable[0],
            fine_m.as_ref().map(|m| m[0].as_slice()),
        )
    });
    let mut trace = None;
    if gj
        && refine
        && let Some(pick) = &mut selection
        && pick.needs_trace()
        && let Some(base) = &fine
    {
        for (key, candidate) in [
            ("fill", pen::fill(&t, &refs[0], base)),
            ("trace", pen::retrace(&t, &refs[0])),
        ] {
            if let Some(candidate) = candidate {
                let traced = masks(&candidate);
                record(key, &traced);
                pick.trace(key, &t, &refs[0], &traced[0]);
                if pick.mode == key {
                    trace = Some(candidate);
                }
            }
        }
    }
    let trimmed = if trim_strays {
        let base = trace.as_ref().or(fine.as_ref()).unwrap_or(&paths);
        trim::run(base, &rasterize_kage_path(&path, trim::SIZE as u32)).map(|mut proposal| {
            select::repair(&t, &refs[0], &mut proposal);
            proposal
        })
    } else {
        None
    };
    if let Some(candidate) = &trimmed {
        record("trim", &masks(candidate));
    }
    if lock_standard {
        images["base_kage"] = json!(fallback.to_kage_string());
    }
    fs::write(out.join(format!("{cp:X}.json")), images.to_string()).map_err(|e| e.to_string())?;
    let mut result = json!({
        "id": id, "cp": format!("U+{cp:X}"), "gid": gid, "metrics": metrics,
        "holes": count_enclosed_counters(&refs[0], 128).0,
        "angles_before": before, "angles_after": after, "use_smooth": use_smooth,
        "merges": merges, "use_merged": use_merged, "pruned": pruned,
        "regression": review, "pen": pen::diagnostics(&paths),
        "fixed_radius": fixed[0].radius, "tiered": tiered,
        "fallback": fallback.to_kage_string(), "centerline": projection,
        "initial_brush":refine.then(|| json!({"version":1,"paths":initial_brush})),
        "brush": {"version": 1, "paths": paths}
    });
    if let Some(paths) = trimmed {
        result["trim_brush"] = json!({"version":1,"paths":paths});
    }
    if let Some(decision) = selection {
        result["standard"] = json!({"raw":row.raw,"deps":row.deps});
        if decision.mode == "fine" {
            result["fine_brush"] = json!({"version":1,"paths":fine});
        } else if let Some(paths) = trace {
            result[format!("{}_brush", decision.mode)] = json!({"version":1,"paths":paths});
        }
        result["selection"] = decision.report();
    }
    if let Some((depth, paths, simple)) = width_only {
        result["unsplit_width_iou256"] = json!(compute_ious(&simple, &refs[1]).0);
        result["width_splits"] = json!(depth);
        result["width_only_brush"] = json!({"version":1, "paths":paths});
    }
    Ok(result)
}

fn read_rows(input: &Path, font: &RefFont, gj: bool) -> Result<Vec<Input>, String> {
    let rows: Vec<Input> = serde_json::from_slice(&fs::read(input).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let mut seen = std::collections::HashSet::new();
    for row in &rows {
        let cp = crate::parse_codepoint(&row.cp)?;
        if gj {
            let number = row.kage.strip_prefix("jgj-").ok_or("expected jgj- ID")?;
            let gid = font.glyph_id_by_post_name(&format!("gj{number}"));
            if !(0x100000..=0x10fffd).contains(&cp)
                || number.len() != 6
                || !number.bytes().all(|b| b.is_ascii_digit())
                || gid.is_none()
                || gid != char::from_u32(cp).and_then(|ch| font.glyph_id_by_char(ch))
            {
                return Err(format!("{}: GJ name/PUA mismatch", row.kage));
            }
        }
        if !seen.insert(cp) {
            return Err("duplicate code point".into());
        }
    }
    if rows.is_empty() {
        return Err("empty sample".into());
    }
    Ok(rows)
}

pub(super) fn run(
    input: &Path,
    font_path: &Path,
    out: &Path,
    refine: bool,
    lock_standard: bool,
    gj: bool,
    trim_strays: bool,
) -> Result<(), String> {
    let font =
        RefFont::load(font_path, if gj { "acgjm" } else { "IPAmj" }).map_err(|e| e.to_string())?;
    let rows = read_rows(input, &font, gj)?;
    let previews = out.join("previews");
    fs::create_dir_all(&previews).map_err(|e| e.to_string())?;
    let all = rows
        .par_iter()
        .map(|row| {
            evaluate(
                &font,
                row,
                &previews,
                refine,
                lock_standard,
                gj,
                trim_strays,
            )
            .map_err(|e| format!("{}: {e}", row.cp))
        })
        .collect::<Result<Vec<_>, _>>()?;
    fs::write(
        out.join("results.json"),
        serde_json::to_vec(&all).map_err(|e| e.to_string())?,
    )
    .map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    const CONTINUATION: &str = "2:7:8:20:100:60:100:96:100$2:32:8:104:100:140:100:180:100";

    fn target(ink: &[u8]) -> TargetGlyph {
        build_target_glyph("sample", floats(ink), ScriptHint::Kuzushiji, 0.95, 1, false)
    }

    #[test]
    fn connect_only_supported_continuations() {
        let g = parse_kage_doc(CONTINUATION).unwrap();
        let mut ink = vec![255; 128 * 128];
        let t = target(&ink);
        assert_eq!(join::selected(&g), vec![0]);
        let paths = pen::infer(&t, &g, &ink, true);
        assert_eq!(paths.len(), 1);
        assert_eq!(paths[0].curves[0].end.x, 100.);
        assert_eq!(paths[0].curves.len(), 2);
        let json = serde_json::to_string(&paths).unwrap();
        assert_eq!(
            serde_json::from_str::<Vec<BrushPath>>(&json).unwrap(),
            paths
        );
        ink[64 * 128 + 64] = 0;
        assert_eq!(pen::infer(&t, &g, &ink, true).len(), 2);
        for raw in [
            CONTINUATION.replace("140:100", "60:100"),
            CONTINUATION.replace(":32:", ":7:"),
        ] {
            let fold = parse_kage_doc(&raw).unwrap();
            assert!(join::selected(&fold).is_empty());
            ink.fill(255);
            assert_eq!(pen::infer(&t, &fold, &ink, true).len(), 2);
        }
    }

    #[test]
    fn duplicate_short_run_can_be_removed_but_not_last_run() {
        let g = parse_kage_doc("1:0:0:20:100:54:100").unwrap();
        let blank = vec![0; 128 * 128];
        let mut paths = pen::infer(&target(&blank), &g, &blank, false);
        let ink = pen::draw(&paths, 128);
        paths.push(paths[0].clone());
        assert_eq!(pen::prune(&mut paths, &ink, &target(&ink)), 1);
        assert_eq!(paths.len(), 1);
        assert_eq!(pen::draw(&paths, 128), ink);
    }

    #[test]
    fn width_only_preserves_all_control_points() {
        let g = parse_kage_doc(CONTINUATION).unwrap();
        let ink = vec![255; 128 * 128];
        let mut paths = pen::infer(&target(&ink), &g, &ink, false);
        let before = centerline_kage(&paths);
        pen::fit_parameters(&mut paths, &ink, true);
        assert_eq!(
            centerline_kage(&paths).to_kage_string(),
            before.to_kage_string()
        );
        assert_eq!(paths.len(), 2);
    }

    #[test]
    fn residual_fit_recovers_a_missing_mark() {
        let g = parse_kage_doc("1:0:0:20:100:165:100$1:0:0:145:30:168:48").unwrap();
        let blank = vec![0; 128 * 128];
        let mut paths = pen::infer(&target(&blank), &g, &blank, false);
        let reference = pen::draw(&paths, 128);
        let t = target(&reference);
        assert!(pen::fill(&t, &reference, &paths).is_none());
        paths.pop();
        let repaired = pen::fill(&t, &reference, &paths).unwrap();
        let after = pen::draw(&repaired, 128);
        let before = pen::draw(&paths, 128);
        assert!(prefer(&t, &reference, &after, &before));
        assert!(compute_ious(&after, &reference).0 > compute_ious(&before, &reference).0);
        assert_eq!(quality(&t, &after).cc_diff, 0);
    }

    #[test]
    fn compare_widths_on_identical_geometry() {
        let g = parse_kage_doc(CONTINUATION).unwrap();
        let ink = vec![255; 128 * 128];
        let mut paths = pen::infer(&target(&ink), &g, &ink, true);
        paths[0].curves[0].mid_radius = 1.;
        let variable = pen::draw(&paths, 128);
        let fixed = pen::fixed(&paths, &variable);
        assert_eq!(centerline_kage(&fixed), centerline_kage(&paths));
        let segmented = pen::per_segment(&fixed, &variable);
        assert_eq!(segmented.len(), 2);
        assert!(compute_ious(&pen::draw(&segmented, 128), &variable).0 < 1.);
        assert!(!prefer(
            &target(&variable),
            &variable,
            &pen::draw(&fixed, 128),
            &variable
        ));
    }
}

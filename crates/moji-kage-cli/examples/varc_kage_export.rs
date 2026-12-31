//! Export KAGE multi-axis component masters and benchmark datasets (Dataset 1: real
//! `gj-catalog.json` 856 glyphs with `99:` references; Dataset 2: 400 pure-component
//! composite Kanji proxy) for OFF 5th Edition `VARC` prototyping.
//!
//! Run with:
//! ```sh
//! cargo run --release -p moji-kage-cli --example varc_kage_export -- \
//!   --catalog crates/moji-kage-editor/public/gj-catalog.json \
//!   --params presets/mincho-v10-bunsen.json \
//!   --out /tmp/moji-off5-exp/varc/kage_export.json
//! ```

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::PathBuf;

use clap::Parser;
use kurbo::{Affine, BezPath, CubicBez, ParamCurve, PathEl, Point, Shape, Vec2};
use moji_kage_engine::params::MinchoParams;
use moji_kage_engine::variable::{MinchoMasterRenderer, paths_are_compatible};
use moji_kage_format::{ExpandedStroke, MemoryGlyphStore, Stroke, expand_kage, expand_strokes, parse_kage};
use serde::{Deserialize, Serialize};

const UPEM: i32 = 2048;
const ASCENDER: i32 = 1802;
const SCALE: f64 = UPEM as f64 / 200.0;
const QUAD_TOL_EM: f64 = 1.0;

#[derive(Parser, Debug)]
struct Args {
    #[arg(long, default_value = "crates/moji-kage-editor/public/gj-catalog.json")]
    catalog: PathBuf,
    #[arg(long, default_value = "presets/mincho-v10-bunsen.json")]
    params: PathBuf,
    #[arg(long, default_value = "/tmp/moji-off5-exp/varc/kage_export.json")]
    out: PathBuf,
}

#[derive(Deserialize)]
struct Catalog {
    dependencies: BTreeMap<String, String>,
    items: Vec<CatalogItem>,
}

#[derive(Deserialize)]
struct CatalogItem {
    figure_name: String,
    #[serde(default)]
    provisional_codepoint_hex: String,
    #[serde(default)]
    kage: String,
}

#[derive(Deserialize)]
struct PresetFile {
    params: MinchoParams,
}

#[derive(Clone, Serialize)]
struct QuadContour {
    /// Integer EM coordinates `[x, y]` (y-up, baseline at 0).
    points: Vec<[i32; 2]>,
    /// TrueType flags: `1` = on-curve, `0` = off-curve.
    flags: Vec<u8>,
}

#[derive(Clone, Serialize)]
struct PartExport {
    name: String,
    glyph_name: String,
    use_count: usize,
    w_min: f64,
    w_med: f64,
    w_max: f64,
    h_min: f64,
    h_med: f64,
    h_max: f64,
    /// `[default(w_med,h_med,400), w300, w700, cw_min, cw_max, ch_min, ch_max]`
    masters: Vec<Vec<QuadContour>>,
}

#[derive(Clone, Serialize)]
struct VarcRef {
    part_glyph: String,
    tx: i32,
    ty: i32,
    cw: f64,
    ch: f64,
    scale_x: f64,
    scale_y: f64,
}

#[derive(Clone, Serialize)]
struct DatasetGlyph {
    id: String,
    codepoint: u32,
    /// Full flattened glyph (`[w400, w300, w700]`) for flat VF & quality baseline.
    flat: Vec<Vec<QuadContour>>,
    /// Reusable `VARC` component references.
    refs: Vec<VarcRef>,
    /// Non-`99:` residual strokes (`[w400, w300, w700]`), empty if pure `VARC`.
    residual: Option<Vec<Vec<QuadContour>>>,
}

#[derive(Serialize)]
struct ExportStats {
    ds1_glyphs: usize,
    ds1_unique_parts_used_ge2: usize,
    ds1_parts_synced: usize,
    ds1_parts_unsynced: usize,
    ds1_unsynced_names: Vec<String>,
    ds1_std_refs_total: usize,
    ds1_std_refs_varc: usize,
    ds2_glyphs: usize,
    ds2_unique_parts: usize,
}

#[derive(Serialize)]
struct ExportBundle {
    upem: i32,
    ascender: i32,
    descender: i32,
    stats: ExportStats,
    parts: Vec<PartExport>,
    dataset1: Vec<DatasetGlyph>,
    dataset2: Vec<DatasetGlyph>,
}

fn to_em_affine() -> Affine {
    Affine::translate(Vec2::new(0.0, ASCENDER as f64)) * Affine::scale_non_uniform(SCALE, -SCALE)
}

/// Convert topology-compatible cubic/quadratic KAGE `BezPath`s across `M` masters
/// into synchronized quadratic TrueType contour arrays.
fn to_synced_quad_contours(
    master_paths: &[BezPath],
    default_idx: usize,
) -> Result<Vec<Vec<QuadContour>>, String> {
    let m_count = master_paths.len();
    if m_count == 0 {
        return Ok(Vec::new());
    }
    let ref_idx = default_idx.min(m_count - 1);
    if master_paths.iter().all(|p| p.elements().is_empty()) {
        return Ok(vec![Vec::new(); m_count]);
    }
    let ref_path = &master_paths[ref_idx];
    for (m, p) in master_paths.iter().enumerate() {
        if !paths_are_compatible(ref_path, p) {
            return Err(format!(
                "incompatible BezPath topology at master {m} ({} vs {})",
                p.elements().len(),
                ref_path.elements().len()
            ));
        }
    }

    let af = to_em_affine();
    let em_paths: Vec<BezPath> = master_paths
        .iter()
        .map(|p| {
            let mut ep = p.clone();
            ep.apply_affine(af);
            ep
        })
        .collect();

    let ref_len = em_paths[ref_idx].elements().len();
    let upem_scale = UPEM as f64 / 1000.0;
    let tol = (QUAD_TOL_EM * upem_scale * 2.0).max(QUAD_TOL_EM).max(0.5);

    let mut out = vec![Vec::<QuadContour>::new(); m_count];
    let mut sub_els: Vec<Vec<PathEl>> = vec![Vec::new(); m_count];
    let mut cursors = vec![Point::ZERO; m_count];
    let mut sub_starts = vec![Point::ZERO; m_count];
    let mut in_sub = false;

    let flush = |els_by_m: &mut [Vec<PathEl>], starts: &[Point], dst: &mut [Vec<QuadContour>]| {
        while els_by_m.iter().enumerate().all(|(m, els)| {
            matches!(els.last(), Some(PathEl::LineTo(p)) if (*p - starts[m]).hypot() < 0.5)
        }) {
            for els in els_by_m.iter_mut() {
                els.pop();
            }
        }
        if els_by_m[ref_idx].len() < 3 {
            for els in els_by_m.iter_mut() {
                els.clear();
            }
            return;
        }
        let mut ref_sub = BezPath::new();
        for el in &els_by_m[ref_idx] {
            ref_sub.push(*el);
        }
        ref_sub.close_path();
        let area = ref_sub.area();
        let bb = ref_sub.bounding_box();
        if !area.is_finite()
            || area.abs() < 4.0
            || !bb.width().is_finite()
            || !bb.height().is_finite()
            || (bb.width() < 0.5 && bb.height() < 0.5)
        {
            for els in els_by_m.iter_mut() {
                els.clear();
            }
            return;
        }

        for m in 0..els_by_m.len() {
            let mut points = Vec::new();
            let mut flags = Vec::new();
            for el in &els_by_m[m] {
                match *el {
                    PathEl::MoveTo(p) | PathEl::LineTo(p) => {
                        points.push([p.x.round() as i32, p.y.round() as i32]);
                        flags.push(1u8);
                    }
                    PathEl::QuadTo(p1, p2) => {
                        points.push([p1.x.round() as i32, p1.y.round() as i32]);
                        flags.push(0u8);
                        points.push([p2.x.round() as i32, p2.y.round() as i32]);
                        flags.push(1u8);
                    }
                    PathEl::CurveTo(..) | PathEl::ClosePath => {}
                }
            }
            if points.len() >= 3 {
                dst[m].push(QuadContour { points, flags });
            }
            els_by_m[m].clear();
        }
    };

    for idx in 0..ref_len {
        let ref_el = em_paths[ref_idx].elements()[idx];
        match ref_el {
            PathEl::MoveTo(_) => {
                if in_sub {
                    flush(&mut sub_els, &sub_starts, &mut out);
                }
                for m in 0..m_count {
                    let PathEl::MoveTo(p) = em_paths[m].elements()[idx] else {
                        unreachable!()
                    };
                    if !p.x.is_finite() || !p.y.is_finite() {
                        return Err("non-finite MoveTo".into());
                    }
                    sub_els[m].push(PathEl::MoveTo(p));
                    cursors[m] = p;
                    sub_starts[m] = p;
                }
                in_sub = true;
            }
            PathEl::LineTo(_) => {
                if !in_sub {
                    for m in 0..m_count {
                        let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        sub_els[m].push(PathEl::MoveTo(p));
                        cursors[m] = p;
                        sub_starts[m] = p;
                    }
                    in_sub = true;
                } else {
                    let skip_all = (0..m_count).all(|m| {
                        let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        (p - cursors[m]).hypot() < 0.5
                    });
                    if !skip_all {
                        for m in 0..m_count {
                            let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                                unreachable!()
                            };
                            sub_els[m].push(PathEl::LineTo(p));
                            cursors[m] = p;
                        }
                    }
                }
            }
            PathEl::QuadTo(..) => {
                for m in 0..m_count {
                    let PathEl::QuadTo(p1, p2) = em_paths[m].elements()[idx] else {
                        unreachable!()
                    };
                    if !in_sub {
                        sub_els[m].push(PathEl::MoveTo(p2));
                        sub_starts[m] = p2;
                    } else {
                        sub_els[m].push(PathEl::QuadTo(p1, p2));
                    }
                    cursors[m] = p2;
                }
                in_sub = true;
            }
            PathEl::CurveTo(..) => {
                if !in_sub {
                    for m in 0..m_count {
                        let PathEl::CurveTo(_, _, p3) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        sub_els[m].push(PathEl::MoveTo(p3));
                        sub_starts[m] = p3;
                        cursors[m] = p3;
                    }
                    in_sub = true;
                } else {
                    let mut max_splits = 1usize;
                    for m in 0..m_count {
                        let PathEl::CurveTo(p1, p2, p3) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        let err = (cursors[m].to_vec2() - p1.to_vec2() * 3.0 + p2.to_vec2() * 3.0
                            - p3.to_vec2())
                        .hypot();
                        let splits = ((err / (62.3538 * tol)).cbrt().ceil() as usize).clamp(1, 8);
                        max_splits = max_splits.max(splits);
                    }
                    for m in 0..m_count {
                        let PathEl::CurveTo(p1, p2, p3) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        let cb = CubicBez::new(cursors[m], p1, p2, p3);
                        for s in 0..max_splits {
                            let t0 = s as f64 / max_splits as f64;
                            let t1 = (s + 1) as f64 / max_splits as f64;
                            let sub = cb.subsegment(t0..t1);
                            let q_ctrl0 = sub.p0.lerp(sub.p1, 0.75);
                            let q_ctrl1 = sub.p3.lerp(sub.p2, 0.75);
                            let q_mid = q_ctrl0.midpoint(q_ctrl1);
                            sub_els[m].push(PathEl::QuadTo(q_ctrl0, q_mid));
                            sub_els[m].push(PathEl::QuadTo(q_ctrl1, sub.p3));
                        }
                        cursors[m] = p3;
                    }
                }
            }
            PathEl::ClosePath => {
                if in_sub {
                    flush(&mut sub_els, &sub_starts, &mut out);
                    in_sub = false;
                }
            }
        }
    }
    if in_sub {
        flush(&mut sub_els, &sub_starts, &mut out);
    }
    Ok(out)
}

fn median(vals: &mut [f64]) -> f64 {
    vals.sort_by(|a, b| a.total_cmp(b));
    let n = vals.len();
    if n == 0 {
        200.0
    } else if n % 2 == 1 {
        vals[n / 2]
    } else {
        0.5 * (vals[n / 2 - 1] + vals[n / 2])
    }
}

fn norm_axis(val: f64, lo: f64, mid: f64, hi: f64) -> f64 {
    if (val - mid).abs() < 1e-6 {
        0.0
    } else if val < mid {
        let d = mid - lo;
        if d < 1e-6 {
            0.0
        } else {
            ((val - mid) / d).clamp(-1.0, 0.0)
        }
    } else {
        let d = hi - mid;
        if d < 1e-6 {
            0.0
        } else {
            ((val - mid) / d).clamp(0.0, 1.0)
        }
    }
}

fn sanitize_glyph_name(name: &str) -> String {
    let clean: String = name
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '_' { c } else { '_' })
        .collect();
    format!("part_{clean}")
}

fn render_w400_w300_w700(
    renderer: &MinchoMasterRenderer,
    strokes: &[ExpandedStroke],
) -> Result<Vec<Vec<QuadContour>>, String> {
    if strokes.is_empty() {
        return Ok(vec![Vec::new(); 3]);
    }
    let mm = renderer.render_masters(strokes);
    // STANDARD_WEIGHTS = [300, 400, 500, 700] -> reorder to [400(def), 300, 700]
    let paths = [mm.paths[1].clone(), mm.paths[0].clone(), mm.paths[3].clone()];
    to_synced_quad_contours(&paths, 0)
}

fn is_std_comp(s: &Stroke) -> Option<(&str, f64, f64, f64, f64)> {
    if let Stroke::ComponentRef {
        name,
        sx,
        sy,
        x1,
        y1,
        x2,
        y2,
        sx2,
        sy2,
        ..
    } = s
        && sx.abs() < 1e-6
        && sy.abs() < 1e-6
        && sx2.abs() < 1e-6
        && sy2.abs() < 1e-6
    {
        Some((name.as_str(), *x1, *y1, *x2, *y2))
    } else {
        None
    }
}

fn expand_part_at_size(store: &MemoryGlyphStore, name: &str, w: f64, h: f64) -> Vec<ExpandedStroke> {
    let kage = format!("99:0:0:0:0:{w:.3}:{h:.3}:{name}:0:0:0");
    expand_kage(store, &kage, 12).strokes
}

#[allow(clippy::too_many_arguments)]
fn synthesize_part_7m(
    store: &MemoryGlyphStore,
    renderer: &MinchoMasterRenderer,
    name: &str,
    use_count: usize,
    w_min: f64,
    w_med: f64,
    w_max: f64,
    h_min: f64,
    h_med: f64,
    h_max: f64,
) -> Result<PartExport, String> {
    let s_med = expand_part_at_size(store, name, w_med, h_med);
    if s_med.is_empty() {
        return Err("empty expanded strokes".into());
    }
    let s_wmin = expand_part_at_size(store, name, w_min, h_med);
    let s_wmax = expand_part_at_size(store, name, w_max, h_med);
    let s_hmin = expand_part_at_size(store, name, w_med, h_min);
    let s_hmax = expand_part_at_size(store, name, w_med, h_max);

    let mm_med = renderer.render_masters(&s_med);
    let mm_wmin = renderer.render_masters(&s_wmin);
    let mm_wmax = renderer.render_masters(&s_wmax);
    let mm_hmin = renderer.render_masters(&s_hmin);
    let mm_hmax = renderer.render_masters(&s_hmax);

    let paths = [
        mm_med.paths[1].clone(),  // 0: default (w_med, h_med, 400)
        mm_med.paths[0].clone(),  // 1: w300
        mm_med.paths[3].clone(),  // 2: w700
        mm_wmin.paths[1].clone(), // 3: cw_min
        mm_wmax.paths[1].clone(), // 4: cw_max
        mm_hmin.paths[1].clone(), // 5: ch_min
        mm_hmax.paths[1].clone(), // 6: ch_max
    ];
    let masters = to_synced_quad_contours(&paths, 0)?;
    Ok(PartExport {
        name: name.to_string(),
        glyph_name: sanitize_glyph_name(name),
        use_count,
        w_min,
        w_med,
        w_max,
        h_min,
        h_med,
        h_max,
        masters,
    })
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    let cat: Catalog = serde_json::from_str(&fs::read_to_string(&args.catalog)?)?;
    let preset: PresetFile = serde_json::from_str(&fs::read_to_string(&args.params)?)?;

    // Neutralize global framing affine so part translation tx=round(x1*SCALE), ty=round(-y1*SCALE)
    // matches flattened full-glyph coordinates exactly.
    let mut params = preset.params;
    params.scale_x = 1.0;
    params.scale_y = 1.0;
    params.offset_x = 0.0;
    params.offset_y = 0.0;
    let renderer = MinchoMasterRenderer::new(params);

    let mut store = MemoryGlyphStore::new();
    for (k, v) in &cat.dependencies {
        store.insert(k.clone(), v);
    }

    // Collect Dataset 1 items (856 glyphs containing at least one `99:` entry)
    let mut ds1_items: Vec<(&CatalogItem, Vec<Stroke>)> = Vec::new();
    let mut part_boxes: BTreeMap<String, Vec<(f64, f64)>> = BTreeMap::new();
    let mut std_refs_total = 0usize;

    for it in &cat.items {
        if it.kage.is_empty() {
            continue;
        }
        let parsed = parse_kage(&it.kage);
        if !parsed.iter().any(|s| matches!(s, Stroke::ComponentRef { .. })) {
            continue;
        }
        for s in &parsed {
            if let Some((name, x1, y1, x2, y2)) = is_std_comp(s)
                && store.contains(name)
            {
                part_boxes
                    .entry(name.to_string())
                    .or_default()
                    .push((x2 - x1, y2 - y1));
                std_refs_total += 1;
            }
        }
        ds1_items.push((it, parsed));
    }

    // Build 7-master parts for all reusable parts (use_count >= 2)
    let mut parts_map: BTreeMap<String, PartExport> = BTreeMap::new();
    let mut unsynced_names: Vec<String> = Vec::new();
    let mut unique_ge2 = 0usize;

    for (name, boxes) in &part_boxes {
        if boxes.len() < 2 {
            continue;
        }
        unique_ge2 += 1;
        let mut ws: Vec<f64> = boxes.iter().map(|b| b.0).collect();
        let mut hs: Vec<f64> = boxes.iter().map(|b| b.1).collect();
        let w_min = ws.iter().copied().fold(f64::INFINITY, f64::min);
        let w_max = ws.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let w_med = median(&mut ws);
        let h_min = hs.iter().copied().fold(f64::INFINITY, f64::min);
        let h_max = hs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let h_med = median(&mut hs);

        match synthesize_part_7m(
            &store, &renderer, name, boxes.len(), w_min, w_med, w_max, h_min, h_med, h_max,
        ) {
            Ok(pe) => {
                parts_map.insert(name.clone(), pe);
            }
            Err(err) => {
                eprintln!("[WARN] part {name} failed 7-master sync: {err}");
                unsynced_names.push(name.clone());
            }
        }
    }

    println!(
        "Dataset 1 reusable parts: used>=2={unique_ge2}, synced={}, unsynced={}",
        parts_map.len(),
        unsynced_names.len()
    );

    // Export Dataset 1 glyphs
    let mut dataset1 = Vec::with_capacity(ds1_items.len());
    let mut std_refs_varc = 0usize;
    let mut next_cp = 0xE000u32;

    for (it, parsed) in &ds1_items {
        let full_exp = expand_strokes(&store, parsed, 12);
        let Ok(flat) = render_w400_w300_w700(&renderer, &full_exp.strokes) else {
            continue;
        };

        let mut refs = Vec::new();
        let mut residual_strokes: Vec<Stroke> = Vec::new();
        for s in parsed {
            if let Some((name, x1, y1, x2, y2)) = is_std_comp(s)
                && let Some(pe) = parts_map.get(name)
            {
                let w = x2 - x1;
                let h = y2 - y1;
                let cw = norm_axis(w, pe.w_min, pe.w_med, pe.w_max);
                let ch = norm_axis(h, pe.h_min, pe.h_med, pe.h_max);
                let scale_x = if pe.w_med > 1e-6 { w / pe.w_med } else { 1.0 };
                let scale_y = if pe.h_med > 1e-6 { h / pe.h_med } else { 1.0 };
                refs.push(VarcRef {
                    part_glyph: pe.glyph_name.clone(),
                    tx: (x1 * SCALE).round() as i32,
                    ty: (-y1 * SCALE).round() as i32,
                    cw,
                    ch,
                    scale_x,
                    scale_y,
                });
                std_refs_varc += 1;
            } else {
                residual_strokes.push(s.clone());
            }
        }

        let residual = if residual_strokes.is_empty() {
            None
        } else {
            let res_exp = expand_strokes(&store, &residual_strokes, 12);
            match render_w400_w300_w700(&renderer, &res_exp.strokes) {
                Ok(m) => Some(m),
                Err(_) => {
                    // Fallback: keep full glyph as residual with no refs
                    refs.clear();
                    Some(flat.clone())
                }
            }
        };

        let cp = if let Ok(v) = u32::from_str_radix(
            it.provisional_codepoint_hex
                .trim_start_matches("U+")
                .trim_start_matches("u+"),
            16,
        ) {
            v
        } else {
            let v = next_cp;
            next_cp += 1;
            v
        };

        dataset1.push(DatasetGlyph {
            id: it.figure_name.clone(),
            codepoint: cp,
            flat,
            refs,
            residual,
        });
    }

    // Dataset 2: 400 pure-component composite Kanji proxy (200 left-right + 200 top-bottom)
    // Choose up to 24 well-formed synced parts covering both simple and complex radicals.
    let preferred_order = [
        "u4ebb-01", "u6c35-01", "u624c-01", "u706b-01", "u6728-01", "u571f-01", "u91d2-01",
        "u793b-01", "u5f73-01", "u961d-01", "u53e3-j", "u65e5-03", "u76ee-j", "u7530-j",
        "u96b9-02", "u8279-03", "u4ea0-03", "u706c-04", "u5fc3-04", "u5c71-03", "u961d-02",
        "u248e9-01", "ufa5e-03", "u65e5-04",
    ];
    let mut ds2_part_names: Vec<String> = Vec::new();
    let mut ds2_seen: BTreeSet<String> = BTreeSet::new();
    for p in preferred_order {
        if store.contains(p) && ds2_seen.insert(p.to_string()) {
            ds2_part_names.push(p.to_string());
        }
    }
    for (name, pe) in &parts_map {
        if ds2_part_names.len() >= 24 {
            break;
        }
        if ds2_seen.insert(name.clone()) {
            let _ = pe;
            ds2_part_names.push(name.clone());
        }
    }

    // Ensure Dataset 2 parts have wide realistic width/height variation ranges
    // (W: 60..145 for LR, 150..200 for TB; H: 160..200 for LR, 48..140 for TB).
    let mut ds2_parts: BTreeMap<String, PartExport> = BTreeMap::new();
    for name in &ds2_part_names {
        let mut w_min: f64 = 60.0;
        let mut w_med: f64 = 130.0;
        let mut w_max: f64 = 196.0;
        let mut h_min: f64 = 52.0;
        let mut h_med: f64 = 126.0;
        let mut h_max: f64 = 198.0;
        // Include any existing DS1 box extremes so parts remain valid across both datasets
        if let Some(existing) = parts_map.get(name) {
            w_min = w_min.min(existing.w_min);
            w_max = w_max.max(existing.w_max);
            h_min = h_min.min(existing.h_min);
            h_max = h_max.max(existing.h_max);
            w_med = 0.5 * (w_min + w_max);
            h_med = 0.5 * (h_min + h_max);
        }
        match synthesize_part_7m(
            &store, &renderer, name, 10, w_min, w_med, w_max, h_min, h_med, h_max,
        ) {
            Ok(pe) => {
                ds2_parts.insert(name.clone(), pe);
            }
            Err(err) => {
                eprintln!("[WARN] ds2 wide-range part {name} failed 7-master sync: {err}");
            }
        }
    }

    // Overwrite shared parts in parts_map with wider-range masters so both datasets share the same glyph table
    for (k, v) in ds2_parts.clone() {
        parts_map.insert(k, v);
    }

    let ds2_names: Vec<String> = ds2_parts.keys().cloned().collect();
    let n_ds2_parts = ds2_names.len();
    let lr_widths = [58.0, 68.0, 78.0, 92.0, 106.0];
    let tb_heights = [54.0, 68.0, 82.0, 96.0, 112.0];

    let mut dataset2 = Vec::with_capacity(400);
    // 200 Left-Right compositions
    for idx in 0..200usize {
        let left_name = &ds2_names[idx % n_ds2_parts];
        let right_name = &ds2_names[(idx * 7 + 3) % n_ds2_parts];
        let wl = lr_widths[idx % lr_widths.len()];
        let wr = 196.0 - wl;
        let x_left = 2.0;
        let x_right = 2.0 + wl;
        let y0 = 2.0;
        let h = 196.0;

        let kage = format!(
            "99:0:0:{x_left:.1}:{y0:.1}:{:.1}:{:.1}:{left_name}:0:0:0$\
             99:0:0:{x_right:.1}:{y0:.1}:{:.1}:{:.1}:{right_name}:0:0:0",
            x_left + wl,
            y0 + h,
            x_right + wr,
            y0 + h
        );
        let parsed = parse_kage(&kage);
        let full_exp = expand_strokes(&store, &parsed, 12);
        let Ok(flat) = render_w400_w300_w700(&renderer, &full_exp.strokes) else {
            continue;
        };

        let lp = &parts_map[left_name];
        let rp = &parts_map[right_name];
        let refs = vec![
            VarcRef {
                part_glyph: lp.glyph_name.clone(),
                tx: (x_left * SCALE).round() as i32,
                ty: (-y0 * SCALE).round() as i32,
                cw: norm_axis(wl, lp.w_min, lp.w_med, lp.w_max),
                ch: norm_axis(h, lp.h_min, lp.h_med, lp.h_max),
                scale_x: wl / lp.w_med,
                scale_y: h / lp.h_med,
            },
            VarcRef {
                part_glyph: rp.glyph_name.clone(),
                tx: (x_right * SCALE).round() as i32,
                ty: (-y0 * SCALE).round() as i32,
                cw: norm_axis(wr, rp.w_min, rp.w_med, rp.w_max),
                ch: norm_axis(h, rp.h_min, rp.h_med, rp.h_max),
                scale_x: wr / rp.w_med,
                scale_y: h / rp.h_med,
            },
        ];
        dataset2.push(DatasetGlyph {
            id: format!("lr_{idx:03}"),
            codepoint: 0x4E00 + idx as u32,
            flat,
            refs,
            residual: None,
        });
    }

    // 200 Top-Bottom compositions
    for idx in 0..200usize {
        let top_name = &ds2_names[(idx + 5) % n_ds2_parts];
        let bot_name = &ds2_names[(idx * 11 + 2) % n_ds2_parts];
        let ht = tb_heights[idx % tb_heights.len()];
        let hb = 196.0 - ht;
        let x0 = 2.0;
        let w = 196.0;
        let y_top = 2.0;
        let y_bot = 2.0 + ht;

        let kage = format!(
            "99:0:0:{x0:.1}:{y_top:.1}:{:.1}:{:.1}:{top_name}:0:0:0$\
             99:0:0:{x0:.1}:{y_bot:.1}:{:.1}:{:.1}:{bot_name}:0:0:0",
            x0 + w,
            y_top + ht,
            x0 + w,
            y_bot + hb
        );
        let parsed = parse_kage(&kage);
        let full_exp = expand_strokes(&store, &parsed, 12);
        let Ok(flat) = render_w400_w300_w700(&renderer, &full_exp.strokes) else {
            continue;
        };

        let tp = &parts_map[top_name];
        let bp = &parts_map[bot_name];
        let refs = vec![
            VarcRef {
                part_glyph: tp.glyph_name.clone(),
                tx: (x0 * SCALE).round() as i32,
                ty: (-y_top * SCALE).round() as i32,
                cw: norm_axis(w, tp.w_min, tp.w_med, tp.w_max),
                ch: norm_axis(ht, tp.h_min, tp.h_med, tp.h_max),
                scale_x: w / tp.w_med,
                scale_y: ht / tp.h_med,
            },
            VarcRef {
                part_glyph: bp.glyph_name.clone(),
                tx: (x0 * SCALE).round() as i32,
                ty: (-y_bot * SCALE).round() as i32,
                cw: norm_axis(w, bp.w_min, bp.w_med, bp.w_max),
                ch: norm_axis(hb, bp.h_min, bp.h_med, bp.h_max),
                scale_x: w / bp.w_med,
                scale_y: hb / bp.h_med,
            },
        ];
        dataset2.push(DatasetGlyph {
            id: format!("tb_{idx:03}"),
            codepoint: 0x4E00 + 200 + idx as u32,
            flat,
            refs,
            residual: None,
        });
    }

    let stats = ExportStats {
        ds1_glyphs: dataset1.len(),
        ds1_unique_parts_used_ge2: unique_ge2,
        ds1_parts_synced: unique_ge2 - unsynced_names.len(),
        ds1_parts_unsynced: unsynced_names.len(),
        ds1_unsynced_names: unsynced_names,
        ds1_std_refs_total: std_refs_total,
        ds1_std_refs_varc: std_refs_varc,
        ds2_glyphs: dataset2.len(),
        ds2_unique_parts: ds2_names.len(),
    };

    let bundle = ExportBundle {
        upem: UPEM,
        ascender: ASCENDER,
        descender: ASCENDER - UPEM,
        stats,
        parts: parts_map.into_values().collect(),
        dataset1,
        dataset2,
    };

    if let Some(parent) = args.out.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::write(&args.out, serde_json::to_vec(&bundle)?)?;
    println!(
        "Wrote {} ({} bytes)\n  DS1: {} glyphs, std_refs={}/{} VARC'd, synced parts={}/{}\n  DS2: {} pure-VARC glyphs, {} shared parts",
        args.out.display(),
        fs::metadata(&args.out)?.len(),
        bundle.stats.ds1_glyphs,
        bundle.stats.ds1_std_refs_varc,
        bundle.stats.ds1_std_refs_total,
        bundle.stats.ds1_parts_synced,
        bundle.stats.ds1_unique_parts_used_ge2,
        bundle.stats.ds2_glyphs,
        bundle.stats.ds2_unique_parts,
    );
    Ok(())
}

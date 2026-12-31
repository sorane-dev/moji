//! Fast parallel exporter for full-scale 126,094-glyph Bunsen KAGE Mincho OFF 5th Edition
//! Tier 1 (simplified cubic `GLYF`) and Tier 1+2 Hybrid (`VARC` + simplified cubic `GLYF`).
//!
//! Writes compact JSONL files into `--out-dir`:
//! - `parts.jsonl` (only in `hybrid` mode): 11-master (or 15-master with `CWDT x CHGT` corners)
//!   synced simplified cubic component glyphs:
//!   `[def(400), w300, w500, w700, cw_min, cw_max, ch_min, ch_max, dens1(400), w700_dens1, w300_dens1, (cw-ch-, cw+ch-, cw-ch+, cw+ch+)]`
//! - `glyphs.jsonl`: per-unified-GID records (`{"gid": ..., "kind": "flat", ...}` or
//!   `{"gid": ..., "kind": "varc", "refs": [...]}`)
//! - `stats.json`: summary counts and timings.

use std::collections::{BTreeMap, HashMap};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

use clap::{Parser, ValueEnum};
use kurbo::{Affine, BezPath, PathEl, Point, Shape, Vec2};
use moji_kage_engine::analyze::{DensityConfig, analyze_strokes_with_global_thin};
use moji_kage_engine::params::{GothicParams, MinchoParams};
use moji_kage_engine::variable::{
    GothicMasterRenderer, MinchoMasterRenderer, MultiMasterGlyph, VariableFinishConfig,
    VariableFinishMode, VariantMasterSpec, paths_are_compatible,
};
use moji_kage_format::{
    ExpandedStroke, GlyphStore, MemoryGlyphStore, PartSubstitutionConfig, ProfiledGlyphStore,
    Stroke, expand_kage, expand_strokes, parse_kage, populate_dump_history_for_refs,
};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

const UPEM: i32 = 4096;
const ASCENDER: i32 = 3605;
const SCALE: f64 = UPEM as f64 / 200.0;

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
enum Style {
    Mincho,
    Gothic,
}

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
enum Mode {
    CubicOnly,
    Hybrid,
}

#[derive(Parser, Debug)]
struct Args {
    #[arg(long, value_enum, default_value_t = Style::Mincho)]
    style: Style,
    #[arg(long)]
    sources: PathBuf,
    #[arg(long)]
    gid_map: PathBuf,
    #[arg(long)]
    gw_dump: PathBuf,
    #[arg(long, default_value = "presets/mincho-v10-bunsen.json")]
    params: PathBuf,
    #[arg(long, value_enum, default_value_t = Mode::Hybrid)]
    mode: Mode,
    #[arg(long, default_value_t = 2)]
    min_part_uses: usize,
    #[arg(long)]
    flatten_leaves: bool,
    #[arg(long)]
    keep_flat_verbatim: bool,
    #[arg(long)]
    skip_fallback_parts: bool,
    #[arg(long, default_value_t = 0)]
    corner_min_uses: usize,
    #[arg(long)]
    ivd: Option<PathBuf>,
    #[arg(long)]
    patches: Option<PathBuf>,
    #[arg(long)]
    parts_config: Option<PathBuf>,
    #[arg(long)]
    parts_profile: Option<String>,
    #[arg(long)]
    finish_book: bool,
    #[arg(long)]
    finish_feet: bool,
    #[arg(long)]
    finish_crossbar: bool,
    #[arg(long)]
    no_simplify: bool,
    #[arg(long)]
    out_dir: PathBuf,
}

#[derive(Deserialize)]
struct PatchPackFile {
    patches: Vec<PatchEntry>,
}

#[derive(Deserialize)]
struct PatchEntry {
    kage_name: String,
    #[serde(default)]
    before_kage: String,
    after_kage: String,
}

#[derive(Deserialize)]
struct PresetFile {
    params: MinchoParams,
}

#[derive(Deserialize)]
struct GothicPresetFile {
    params: GothicParams,
}

enum StyleRenderer {
    Mincho(Box<MinchoMasterRenderer>),
    Gothic(Box<GothicMasterRenderer>),
}

impl StyleRenderer {
    fn render_variant_masters(
        &self,
        specs: &[VariantMasterSpec<'_>],
        default_idx: usize,
    ) -> MultiMasterGlyph {
        match self {
            Self::Mincho(r) => r.render_variant_masters(specs, default_idx),
            Self::Gothic(r) => r.render_variant_masters(specs, default_idx),
        }
    }

    fn render_masters(&self, strokes: &[ExpandedStroke]) -> MultiMasterGlyph {
        match self {
            Self::Mincho(r) => r.render_masters(strokes),
            Self::Gothic(r) => r.render_masters(strokes),
        }
    }
}

#[derive(Deserialize)]
struct GidMapFile {
    face_gid_map: HashMap<String, HashMap<String, u32>>,
}

#[derive(Clone, Serialize)]
struct CompactContour {
    /// Flat integer coordinates `[x0, y0, x1, y1, ...]`
    p: Vec<i32>,
    /// TrueType flags (`1` = on-curve, `0` = quad off-curve, `128` = cubic off-curve)
    f: Vec<u8>,
}

#[derive(Serialize)]
struct PartRecord {
    gn: String,
    uses: usize,
    /// `[def(400), w300, w500, w700, cw_min, cw_max, ch_min, ch_max, dens1(400), w700_dens1]`
    m: Vec<Vec<CompactContour>>,
}

#[derive(Serialize)]
struct VarcRefRecord {
    gn: String,
    tx: i32,
    ty: i32,
    cw: f32,
    ch: f32,
    d: f32,
}

#[derive(Serialize)]
struct GlyphFlatRecord {
    gid: u32,
    k: &'static str, // "flat"
    /// `[400, 300, 500, 700]`
    m: Vec<Vec<CompactContour>>,
}

#[derive(Serialize)]
struct GlyphVarcRecord {
    gid: u32,
    k: &'static str, // "varc"
    refs: Vec<VarcRefRecord>,
}

fn to_em_affine() -> Affine {
    Affine::translate(Vec2::new(0.0, ASCENDER as f64)) * Affine::scale_non_uniform(SCALE, -SCALE)
}

fn split_subpaths(bp: &BezPath) -> Vec<BezPath> {
    let mut subs = Vec::new();
    let mut cur = BezPath::new();
    let mut in_sub = false;
    for el in bp.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                if in_sub {
                    cur.close_path();
                    subs.push(std::mem::take(&mut cur));
                }
                cur.move_to(p);
                in_sub = true;
            }
            PathEl::ClosePath => {
                if in_sub {
                    cur.close_path();
                    subs.push(std::mem::take(&mut cur));
                    in_sub = false;
                }
            }
            other => {
                if !in_sub {
                    let p = match other {
                        PathEl::LineTo(p) => p,
                        PathEl::QuadTo(_, p) => p,
                        PathEl::CurveTo(_, _, p) => p,
                        _ => Point::ZERO,
                    };
                    cur.move_to(p);
                    in_sub = true;
                } else {
                    cur.push(other);
                }
            }
        }
    }
    if in_sub {
        cur.close_path();
        subs.push(cur);
    }
    subs
}

fn bezpath_to_compact(bp: &BezPath) -> Option<CompactContour> {
    let mut p = Vec::new();
    let mut f = Vec::new();
    for el in bp.elements() {
        match *el {
            PathEl::MoveTo(pt) | PathEl::LineTo(pt) => {
                p.push(pt.x.round() as i32);
                p.push(pt.y.round() as i32);
                f.push(1u8);
            }
            PathEl::QuadTo(p1, p2) => {
                p.push(p1.x.round() as i32);
                p.push(p1.y.round() as i32);
                f.push(0u8);
                p.push(p2.x.round() as i32);
                p.push(p2.y.round() as i32);
                f.push(1u8);
            }
            PathEl::CurveTo(p1, p2, p3) => {
                p.push(p1.x.round() as i32);
                p.push(p1.y.round() as i32);
                f.push(0x80u8);
                p.push(p2.x.round() as i32);
                p.push(p2.y.round() as i32);
                f.push(0x80u8);
                p.push(p3.x.round() as i32);
                p.push(p3.y.round() as i32);
                f.push(1u8);
            }
            PathEl::ClosePath => {}
        }
    }
    if f.len() >= 3 {
        Some(CompactContour { p, f })
    } else {
        None
    }
}

fn to_synced_cubic_compact(
    master_paths: &[BezPath],
    default_idx: usize,
    simplify: bool,
) -> Result<Vec<Vec<CompactContour>>, String> {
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
            return Err(format!("incompatible BezPath at master {m}"));
        }
    }

    let af = to_em_affine();
    let subs_by_m: Vec<Vec<BezPath>> = master_paths
        .iter()
        .map(|bp| {
            let mut ep = bp.clone();
            ep.apply_affine(af);
            split_subpaths(&ep)
        })
        .collect();
    let n_subs = subs_by_m[ref_idx].len();
    if !subs_by_m.iter().all(|s| s.len() == n_subs) {
        return Err("subpath count mismatch".into());
    }

    let mut out = vec![Vec::<CompactContour>::with_capacity(n_subs); m_count];
    for s_idx in 0..n_subs {
        let aligned: Vec<BezPath> = subs_by_m.iter().map(|v| v[s_idx].clone()).collect();
        let chosen = if simplify {
            let simp = moji_kage_font::simplify_em_subpaths_synced(&aligned, UPEM as u16);
            if simp.len() == m_count && simp.iter().all(|p| paths_are_compatible(&simp[ref_idx], p)) {
                simp
            } else {
                aligned
            }
        } else {
            aligned
        };
        let ref_bb = chosen[ref_idx].bounding_box();
        let ref_area = chosen[ref_idx].area();
        if !ref_area.is_finite()
            || ref_area.abs() < 4.0
            || !ref_bb.width().is_finite()
            || !ref_bb.height().is_finite()
            || (ref_bb.width() < 0.5 && ref_bb.height() < 0.5)
        {
            continue;
        }
        let ctrs: Vec<Option<CompactContour>> = chosen.iter().map(bezpath_to_compact).collect();
        if let Some(Some(r0)) = ctrs.get(ref_idx) {
            let rlen = r0.f.len();
            if ctrs.iter().all(|c| c.as_ref().is_some_and(|x| x.f.len() == rlen)) {
                for (m, c) in ctrs.into_iter().enumerate() {
                    out[m].push(c.unwrap());
                }
            }
        }
    }
    Ok(out)
}

fn load_gw_dump(
    path: &PathBuf,
) -> std::io::Result<(MemoryGlyphStore, HashMap<u32, Vec<String>>)> {
    let f = File::open(path)?;
    let reader = BufReader::with_capacity(4 * 1024 * 1024, f);
    let mut store = MemoryGlyphStore::new();
    let mut jmj_by_cp: HashMap<u32, Vec<String>> = HashMap::new();
    for (i, line_res) in reader.lines().enumerate() {
        let line = line_res?;
        if i < 2 {
            continue;
        }
        let mut it = line.splitn(3, '|');
        let Some(name_raw) = it.next() else { continue };
        let related_raw = it.next().unwrap_or("");
        let Some(data_raw) = it.next() else { continue };
        let name = name_raw.trim();
        let related = related_raw.trim();
        let data = data_raw.trim();
        if !name.is_empty() && !data.is_empty() {
            store.insert(name.to_string(), data);
            if name.starts_with("jmj-")
                && related.starts_with('u')
                && related != "u3013"
                && !related.contains('-')
                && let Ok(cp) = u32::from_str_radix(&related[1..], 16)
            {
                jmj_by_cp.entry(cp).or_default().push(name.to_string());
            }
        }
    }
    Ok((store, jmj_by_cp))
}

fn load_ivd_moji_joho(path: &Path) -> std::io::Result<HashMap<(u32, u32), String>> {
    let f = File::open(path)?;
    let reader = BufReader::new(f);
    let mut map = HashMap::new();
    for line_res in reader.lines() {
        let line = line_res?;
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') || !trimmed.contains("; Moji_Joho;") {
            continue;
        }
        let cols: Vec<&str> = trimmed.split(';').map(str::trim).collect();
        if cols.len() < 3 {
            continue;
        }
        let mut cps = cols[0].split_whitespace();
        let (Some(cp_hex), Some(vs_hex)) = (cps.next(), cps.next()) else {
            continue;
        };
        let (Ok(cp), Ok(vs)) = (
            u32::from_str_radix(cp_hex, 16),
            u32::from_str_radix(vs_hex, 16),
        ) else {
            continue;
        };
        if let Some(digits) = cols[2].strip_prefix("MJ") {
            map.insert((cp, vs), format!("jmj-{digits}"));
        }
    }
    Ok(map)
}

fn apply_patches(
    store: &mut MemoryGlyphStore,
    path: &Path,
) -> Result<(usize, usize), Box<dyn std::error::Error>> {
    let pack: PatchPackFile = serde_json::from_str(&fs::read_to_string(path)?)?;
    let mut applied = 0usize;
    let mut skipped = 0usize;
    for patch in pack.patches {
        let name = patch.kage_name.trim();
        let after = patch.after_kage.trim();
        if name.is_empty() || after.is_empty() {
            continue;
        }
        if let Some(cur) = store.get_exact(name)
            && !patch.before_kage.trim().is_empty()
            && cur.trim() != patch.before_kage.trim()
        {
            skipped += 1;
            continue;
        }
        store.insert(name.to_string(), after);
        applied += 1;
    }
    Ok((applied, skipped))
}

fn is_cjk_ideograph(cp: u32) -> bool {
    matches!(
        cp,
        0x3400..=0x4DBF | 0x4E00..=0x9FFF | 0xF900..=0xFAFF | 0x20000..=0x323AF
    )
}

fn resolve_alias(store: &dyn GlyphStore, name: &str) -> Option<(String, String)> {
    let mut cur = name.to_string();
    for _ in 0..8 {
        let data = store.get(&cur)?;
        let lines: Vec<&str> = data.split('$').filter(|l| !l.is_empty()).collect();
        if lines.len() == 1 && lines[0].starts_with("99:") {
            let cols: Vec<&str> = lines[0].split(':').collect();
            if cols.len() >= 8
                && cols[1] == "0"
                && cols[2] == "0"
                && cols[3] == "0"
                && cols[4] == "0"
                && cols[5] == "200"
                && cols[6] == "200"
                && store.get(cols[7]).is_some()
            {
                cur = cols[7].to_string();
                continue;
            }
        }
        return Some((cur, data.to_string()));
    }
    store.get(&cur).map(|d| (cur, d.to_string()))
}

fn parse_seqs(seq_field: &str) -> Vec<Vec<u32>> {
    let mut out = Vec::new();
    for alt in seq_field.split('|') {
        let mut cps = Vec::new();
        for tok in alt.split_whitespace() {
            if let Some(hex) = tok.strip_prefix("U+")
                && let Ok(v) = u32::from_str_radix(hex, 16)
            {
                cps.push(v);
            }
        }
        if !cps.is_empty() {
            out.push(cps);
        }
    }
    out
}

fn find_gw_entry(
    store: &dyn GlyphStore,
    ivd_map: &HashMap<(u32, u32), String>,
    jmj_by_cp: &HashMap<u32, Vec<String>>,
    face: &str,
    seqs: &str,
    src: &str,
) -> Option<(String, String)> {
    if face == "GJ" || src.starts_with("Noto") || src.starts_with("acgjm") || src == ".notdef" || src == "space" {
        return None;
    }
    let parsed = parse_seqs(seqs);
    for cps in &parsed {
        if cps.len() == 2 && is_cjk_ideograph(cps[0]) && (0xE0100..=0xE01EF).contains(&cps[1]) {
            if let Some(jmj) = ivd_map.get(&(cps[0], cps[1]))
                && let Some(res) = resolve_alias(store, jmj)
            {
                return Some(res);
            }
            let k = format!("u{:04x}-ue01{:02x}", cps[0], cps[1] - 0xE0100);
            if let Some(res) = resolve_alias(store, &k) {
                return Some(res);
            }
        }
    }
    for cps in &parsed {
        if cps.len() == 1 && is_cjk_ideograph(cps[0]) {
            if face == "MJ" {
                if let Some(jmj) = ivd_map.get(&(cps[0], 0xE0100))
                    && let Some(res) = resolve_alias(store, jmj)
                {
                    return Some(res);
                }
                if let Some(list) = jmj_by_cp.get(&cps[0])
                    && list.len() == 1
                    && let Some(res) = resolve_alias(store, &list[0])
                {
                    return Some(res);
                }
            }
            for k in [format!("u{:04x}-j", cps[0]), format!("u{:04x}", cps[0])] {
                if let Some(res) = resolve_alias(store, &k) {
                    return Some(res);
                }
            }
        }
    }
    None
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

fn is_pure_99_std(strokes: &[Stroke], store: &dyn GlyphStore) -> bool {
    let mut count = 0usize;
    for s in strokes {
        match is_std_comp(s) {
            Some((name, ..)) if store.get(name).is_some() => count += 1,
            _ => return false,
        }
    }
    count > 0
}

fn flatten_std_leaves(store: &dyn GlyphStore, strokes: &[Stroke], depth: usize) -> Vec<Stroke> {
    if depth >= 4 {
        return strokes.to_vec();
    }
    let mut out = Vec::new();
    for s in strokes {
        if let Some((name, px1, py1, px2, py2)) = is_std_comp(s)
            && let Some(def) = store.get(name)
        {
            let parsed = parse_kage(def);
            if !parsed.is_empty() && is_pure_99_std(&parsed, store) {
                let pw = px2 - px1;
                let ph = py2 - py1;
                let mapped: Vec<Stroke> = parsed
                    .into_iter()
                    .map(|mut c| {
                        if let Stroke::ComponentRef {
                            x1, y1, x2, y2, ..
                        } = &mut c
                        {
                            *x1 = px1 + pw * (*x1 / 200.0);
                            *y1 = py1 + ph * (*y1 / 200.0);
                            *x2 = px1 + pw * (*x2 / 200.0);
                            *y2 = py1 + ph * (*y2 / 200.0);
                        }
                        c
                    })
                    .collect();
                out.extend(flatten_std_leaves(store, &mapped, depth + 1));
                continue;
            }
        }
        out.push(s.clone());
    }
    out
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
        if d < 1e-6 { 0.0 } else { ((val - mid) / d).clamp(-1.0, 0.0) }
    } else {
        let d = hi - mid;
        if d < 1e-6 { 0.0 } else { ((val - mid) / d).clamp(0.0, 1.0) }
    }
}

fn frame_pt(x: f64, y: f64, sx: f64, sy: f64, ox: f64, oy: f64) -> (f64, f64) {
    (100.0 + ox + (x - 100.0) * sx, 100.0 + oy + (y - 100.0) * sy)
}

fn expand_part_at_size(store: &dyn GlyphStore, name: &str, w: f64, h: f64) -> Vec<ExpandedStroke> {
    let kage = format!("99:0:0:0:0:{w:.3}:{h:.3}:{name}:0:0:0");
    expand_kage(store, &kage, 12).strokes
}

struct MatchedRow {
    gid: u32,
    parsed: Vec<Stroke>,
    is_pure_std: bool,
}

#[derive(Clone)]
struct PartMeta {
    gn: String,
    w_min: f64,
    w_med: f64,
    w_max: f64,
    h_min: f64,
    h_med: f64,
    h_max: f64,
}

struct SynthPart {
    meta: PartMeta,
    rec: PartRecord,
    fallback_parts: usize,
    used_corners: bool,
    finish_terminals: usize,
    finish_feet: usize,
    finish_crossbar: usize,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let t0 = Instant::now();
    let args = Args::parse();
    let simplify = !args.no_simplify;
    fs::create_dir_all(&args.out_dir)?;

    let finish_cfg = VariableFinishConfig {
        mode: if args.finish_book {
            VariableFinishMode::Book
        } else {
            VariableFinishMode::None
        },
        feet: args.finish_feet,
        crossbar: args.finish_crossbar,
    };

    let (
        scale_x,
        scale_y,
        offset_x,
        offset_y,
        density_min_scale,
        flat_cfg,
        part_renderer,
        flat_renderer,
    ) = match args.style {
        Style::Mincho => {
            let preset: PresetFile = serde_json::from_str(&fs::read_to_string(&args.params)?)?;
            let params = preset.params;
            let mut part_params = params;
            part_params.scale_x = 1.0;
            part_params.scale_y = 1.0;
            part_params.offset_x = 0.0;
            part_params.offset_y = 0.0;
            part_params.sparse_boost = 0.0;
            (
                params.scale_x,
                params.scale_y,
                params.offset_x,
                params.offset_y,
                params.density_min_scale,
                DensityConfig::from_mincho(&params),
                StyleRenderer::Mincho(Box::new(MinchoMasterRenderer::new_with_finish(
                    part_params,
                    finish_cfg,
                )?)),
                StyleRenderer::Mincho(Box::new(MinchoMasterRenderer::new_with_finish(
                    params,
                    finish_cfg,
                )?)),
            )
        }
        Style::Gothic => {
            let preset: GothicPresetFile =
                serde_json::from_str(&fs::read_to_string(&args.params)?)?;
            let params = preset.params;
            let mut part_params = params;
            part_params.scale_x = 1.0;
            part_params.scale_y = 1.0;
            part_params.offset_x = 0.0;
            part_params.offset_y = 0.0;
            (
                params.scale_x,
                params.scale_y,
                params.offset_x,
                params.offset_y,
                params.density_min_scale,
                DensityConfig::from_gothic(&params),
                StyleRenderer::Gothic(Box::new(GothicMasterRenderer::new(part_params))),
                StyleRenderer::Gothic(Box::new(GothicMasterRenderer::new(params))),
            )
        }
    };
    let gid_map: GidMapFile = serde_json::from_str(&fs::read_to_string(&args.gid_map)?)?;

    eprintln!("[1/4] Loading GlyphWiki dump...");
    let (mut base_store, jmj_by_cp) = load_gw_dump(&args.gw_dump)?;
    let ivd_map = if let Some(ref ivd_path) = args.ivd {
        let m = load_ivd_moji_joho(ivd_path)?;
        eprintln!("  loaded {} Moji_Joho IVD mappings", m.len());
        m
    } else {
        HashMap::new()
    };
    if let Some(ref patches_path) = args.patches {
        let (applied, skipped) = apply_patches(&mut base_store, patches_path)?;
        eprintln!("  applied {applied} public KAGE patches (skipped {skipped} upstream_changed)");
    }
    let resolved_profile = if let Some(ref cfg_path) = args.parts_config {
        let cfg: PartSubstitutionConfig = serde_json::from_str(&fs::read_to_string(cfg_path)?)?;
        let prof = cfg.resolve_profile(args.parts_profile.as_deref())?;
        let extra = cfg.collect_required_history_refs(Some(&prof.name));
        let loaded_hist = if extra.is_empty() {
            0
        } else {
            populate_dump_history_for_refs(&mut base_store, &args.gw_dump, extra)?
        };
        eprintln!(
            "  loaded part profile '{}' (rules={}, custom_parts={}, history={})",
            prof.name,
            prof.rules.len(),
            prof.custom_parts.len(),
            loaded_hist
        );
        Some(prof)
    } else {
        None
    };
    let store = ProfiledGlyphStore::new(&base_store, resolved_profile.as_ref());
    eprintln!("  loaded in {:.1}s", t0.elapsed().as_secs_f64());

    eprintln!("[2/4] Matching sources.tsv against GlyphWiki...");
    let mut rows: Vec<MatchedRow> = Vec::new();
    let mut seen_gids = std::collections::HashSet::new();
    let sf = BufReader::new(File::open(&args.sources)?);
    for (idx, line_res) in sf.lines().enumerate() {
        let line = line_res?;
        if idx == 0 {
            continue;
        }
        let cols: Vec<&str> = line.split('\t').collect();
        if cols.len() < 6 {
            continue;
        }
        let face = cols[0];
        let orig_gid = cols[1];
        let seqs = cols[2];
        let src = cols[5];
        let Some(&ugid) = gid_map.face_gid_map.get(face).and_then(|m| m.get(orig_gid)) else {
            continue;
        };
        if !seen_gids.insert(ugid) {
            continue;
        }
        let Some((_key, data)) = find_gw_entry(&store, &ivd_map, &jmj_by_cp, face, seqs, src) else {
            continue;
        };
        let mut parsed = parse_kage(&data);
        if parsed.is_empty() {
            continue;
        }
        if args.mode == Mode::Hybrid && args.flatten_leaves && is_pure_99_std(&parsed, &store) {
            parsed = flatten_std_leaves(&store, &parsed, 0);
        }
        let is_pure_std = is_pure_99_std(&parsed, &store);
        rows.push(MatchedRow {
            gid: ugid,
            parsed,
            is_pure_std,
        });
    }
    eprintln!(
        "  matched {} KAGE glyphs (pure_99_std={}) in {:.1}s",
        rows.len(),
        rows.iter().filter(|r| r.is_pure_std).count(),
        t0.elapsed().as_secs_f64()
    );

    let mut part_meta_map: BTreeMap<String, PartMeta> = BTreeMap::new();
    let mut part_fallbacks = 0usize;
    let mut skipped_fb_parts = 0usize;
    let mut parts_written = 0usize;
    let mut corner_parts = 0usize;
    let mut finish_terminals_changed = 0usize;
    let mut finish_feet_changed = 0usize;
    let mut finish_crossbar_changed = 0usize;

    if args.mode == Mode::Hybrid {
        eprintln!(
            "[3/4] Collecting & synthesizing shared VARC parts (min_uses={}, corner_min_uses={})...",
            args.min_part_uses, args.corner_min_uses
        );
        let mut part_boxes: BTreeMap<String, Vec<(f64, f64)>> = BTreeMap::new();
        for row in &rows {
            if !row.is_pure_std {
                continue;
            }
            for s in &row.parsed {
                if let Some((name, x1, y1, x2, y2)) = is_std_comp(s) {
                    let (fx1, fy1) = frame_pt(x1, y1, scale_x, scale_y, offset_x, offset_y);
                    let (fx2, fy2) = frame_pt(x2, y2, scale_x, scale_y, offset_x, offset_y);
                    part_boxes
                        .entry(name.to_string())
                        .or_default()
                        .push((fx2 - fx1, fy2 - fy1));
                }
            }
        }

        let eligible: Vec<(String, Vec<(f64, f64)>)> = part_boxes
            .into_iter()
            .filter(|(_, bs)| bs.len() >= args.min_part_uses)
            .collect();
        eprintln!("  eligible parts: {}", eligible.len());

        let synthesized: Vec<Option<SynthPart>> = eligible
            .par_iter()
            .enumerate()
            .map(|(p_idx, (name, boxes_orig))| {
                let mut ws: Vec<f64> = boxes_orig.iter().map(|b| b.0).collect();
                let mut hs: Vec<f64> = boxes_orig.iter().map(|b| b.1).collect();
                let w_min = ws.iter().copied().fold(f64::INFINITY, f64::min);
                let w_max = ws.iter().copied().fold(f64::NEG_INFINITY, f64::max);
                let w_med = median(&mut ws);
                let h_min = hs.iter().copied().fold(f64::INFINITY, f64::min);
                let h_max = hs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
                let h_med = median(&mut hs);

                let corner_uses = boxes_orig
                    .iter()
                    .filter(|&&(w, h)| {
                        norm_axis(w, w_min, w_med, w_max).abs() > 0.35
                            && norm_axis(h, h_min, h_med, h_max).abs() > 0.35
                    })
                    .count();
                let use_corners = args.corner_min_uses > 0 && corner_uses >= args.corner_min_uses;

                let s_med = expand_part_at_size(&store, name, w_med, h_med);
                if s_med.is_empty() {
                    return None;
                }
                let s_wmin = expand_part_at_size(&store, name, w_min, h_med);
                let s_wmax = expand_part_at_size(&store, name, w_max, h_med);
                let s_hmin = expand_part_at_size(&store, name, w_med, h_min);
                let s_hmax = expand_part_at_size(&store, name, w_med, h_max);

                let mut specs = vec![
                    VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 500, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_wmin, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_wmax, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_hmin, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_hmax, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(density_min_scale) },
                    VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(density_min_scale) },
                    VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(density_min_scale) },
                ];
                let corner_strokes = if use_corners {
                    Some((
                        expand_part_at_size(&store, name, w_min, h_min),
                        expand_part_at_size(&store, name, w_max, h_min),
                        expand_part_at_size(&store, name, w_min, h_max),
                        expand_part_at_size(&store, name, w_max, h_max),
                    ))
                } else {
                    None
                };
                if let Some((ref s_mm, ref s_pm, ref s_mp, ref s_pp)) = corner_strokes {
                    specs.push(VariantMasterSpec { strokes: s_mm, weight: 400, global_thin_override: Some(1.0) });
                    specs.push(VariantMasterSpec { strokes: s_pm, weight: 400, global_thin_override: Some(1.0) });
                    specs.push(VariantMasterSpec { strokes: s_mp, weight: 400, global_thin_override: Some(1.0) });
                    specs.push(VariantMasterSpec { strokes: s_pp, weight: 400, global_thin_override: Some(1.0) });
                }

                let mm = part_renderer.render_variant_masters(&specs, 0);
                let Ok(m) = to_synced_cubic_compact(&mm.paths, 0, simplify) else {
                    return None;
                };
                if m[0].is_empty() {
                    return None;
                }
                let gn = format!("vp{p_idx:05}");
                let meta = PartMeta {
                    gn: gn.clone(),
                    w_min,
                    w_med,
                    w_max,
                    h_min,
                    h_med,
                    h_max,
                };
                Some(SynthPart {
                    meta,
                    rec: PartRecord {
                        gn,
                        uses: boxes_orig.len(),
                        m,
                    },
                    fallback_parts: mm.fallback_parts,
                    used_corners: use_corners,
                    finish_terminals: mm.finish_terminals_changed,
                    finish_feet: mm.finish_feet_changed,
                    finish_crossbar: mm.finish_crossbar_changed,
                })
            })
            .collect();

        let mut pw = BufWriter::with_capacity(
            4 * 1024 * 1024,
            File::create(args.out_dir.join("parts.jsonl"))?,
        );
        for (item, (name, _)) in synthesized.into_iter().zip(eligible) {
            if let Some(sp) = item {
                if args.skip_fallback_parts && sp.fallback_parts > 0 {
                    skipped_fb_parts += 1;
                    continue;
                }
                serde_json::to_writer(&mut pw, &sp.rec)?;
                pw.write_all(b"\n")?;
                part_meta_map.insert(name, sp.meta);
                part_fallbacks += sp.fallback_parts;
                finish_terminals_changed += sp.finish_terminals;
                finish_feet_changed += sp.finish_feet;
                finish_crossbar_changed += sp.finish_crossbar;
                if sp.used_corners {
                    corner_parts += 1;
                }
                parts_written += 1;
            }
        }
        pw.flush()?;
        eprintln!(
            "  wrote {parts_written} parts (corner_parts={corner_parts}, fallback_parts={part_fallbacks}, skipped_fb={skipped_fb_parts}, finish=[t={finish_terminals_changed},f={finish_feet_changed},c={finish_crossbar_changed}]) in {:.1}s",
            t0.elapsed().as_secs_f64()
        );
    }

    eprintln!("[4/4] Exporting {} glyphs in parallel...", rows.len());
    let thin_span = (1.0 - density_min_scale).max(1e-6);

    let mut gw = BufWriter::with_capacity(
        8 * 1024 * 1024,
        File::create(args.out_dir.join("glyphs.jsonl"))?,
    );
    let mut varc_count = 0usize;
    let mut flat_count = 0usize;
    let mut err_count = 0usize;

    // Process in chunks to bound peak RAM
    let chunk_size = 4096usize;
    for chunk in rows.chunks(chunk_size) {
        let lines: Vec<Option<(bool, String)>> = chunk
            .par_iter()
            .map(|row| {
                let can_varc = args.mode == Mode::Hybrid
                    && row.is_pure_std
                    && row.parsed.iter().all(|s| {
                        is_std_comp(s).is_some_and(|(n, ..)| part_meta_map.contains_key(n))
                    });
                if can_varc {
                    let mut all_strokes = Vec::new();
                    let mut comp_ranges = Vec::with_capacity(row.parsed.len());
                    for s in &row.parsed {
                        let start = all_strokes.len();
                        let sub = expand_strokes(&store, std::slice::from_ref(s), 12);
                        all_strokes.extend(sub.strokes);
                        comp_ranges.push((start, all_strokes.len()));
                    }
                    let (analyzed, parent_thin) =
                        analyze_strokes_with_global_thin(&all_strokes, &flat_cfg);
                    let fallback_dens = ((1.0 - parent_thin) / thin_span).clamp(0.0, 1.0) as f32;
                    let mut refs = Vec::with_capacity(row.parsed.len());
                    for (s, &(start, end)) in row.parsed.iter().zip(&comp_ranges) {
                        let (name, x1, y1, x2, y2) = is_std_comp(s)?;
                        let pm = &part_meta_map[name];
                        let (fx1, fy1) = frame_pt(x1, y1, scale_x, scale_y, offset_x, offset_y);
                        let (fx2, fy2) = frame_pt(x2, y2, scale_x, scale_y, offset_x, offset_y);
                        let w = fx2 - fx1;
                        let h = fy2 - fy1;
                        let dens = if end > start {
                            let slice = &analyzed[start..end];
                            let mean_scale = slice
                                .iter()
                                .map(|a| 0.5 * (a.scale_h + a.scale_v))
                                .sum::<f64>()
                                / slice.len() as f64;
                            ((1.0 - mean_scale) / thin_span).clamp(0.0, 1.0) as f32
                        } else {
                            fallback_dens
                        };
                        refs.push(VarcRefRecord {
                            gn: pm.gn.clone(),
                            tx: (fx1 * SCALE).round() as i32,
                            ty: (-fy1 * SCALE).round() as i32,
                            cw: norm_axis(w, pm.w_min, pm.w_med, pm.w_max) as f32,
                            ch: norm_axis(h, pm.h_min, pm.h_med, pm.h_max) as f32,
                            d: dens,
                        });
                    }
                    let rec = GlyphVarcRecord {
                        gid: row.gid,
                        k: "varc",
                        refs,
                    };
                    return serde_json::to_string(&rec).ok().map(|s| (true, s));
                }

                if args.keep_flat_verbatim {
                    return None;
                }

                let full_exp = expand_strokes(&store, &row.parsed, 12);
                if full_exp.strokes.is_empty() {
                    return None;
                }
                let mm = flat_renderer.render_masters(&full_exp.strokes);
                // STANDARD_WEIGHTS = [300, 400, 500, 700] -> reorder to [400, 300, 500, 700]
                let paths = [
                    mm.paths[1].clone(),
                    mm.paths[0].clone(),
                    mm.paths[2].clone(),
                    mm.paths[3].clone(),
                ];
                let m = to_synced_cubic_compact(&paths, 0, simplify).ok()?;
                if m[0].is_empty() {
                    return None;
                }
                let rec = GlyphFlatRecord {
                    gid: row.gid,
                    k: "flat",
                    m,
                };
                serde_json::to_string(&rec).ok().map(|s| (false, s))
            })
            .collect();

        for item in lines {
            match item {
                Some((true, s)) => {
                    gw.write_all(s.as_bytes())?;
                    gw.write_all(b"\n")?;
                    varc_count += 1;
                }
                Some((false, s)) => {
                    gw.write_all(s.as_bytes())?;
                    gw.write_all(b"\n")?;
                    flat_count += 1;
                }
                None => err_count += 1,
            }
        }
    }
    gw.flush()?;

    let stats = serde_json::json!({
        "style": format!("{:?}", args.style),
        "mode": format!("{:?}", args.mode),
        "simplify_cubic": simplify,
        "flatten_leaves": args.flatten_leaves,
        "keep_flat_verbatim": args.keep_flat_verbatim,
        "skip_fallback_parts": args.skip_fallback_parts,
        "corner_min_uses": args.corner_min_uses,
        "finish_book": args.finish_book,
        "finish_feet": args.finish_feet,
        "finish_crossbar": args.finish_crossbar,
        "finish_terminals_changed": finish_terminals_changed,
        "finish_feet_changed": finish_feet_changed,
        "finish_crossbar_changed": finish_crossbar_changed,
        "min_part_uses": args.min_part_uses,
        "matched_rows": rows.len(),
        "parts_written": parts_written,
        "corner_parts": corner_parts,
        "part_fallbacks": part_fallbacks,
        "skipped_fb_parts": skipped_fb_parts,
        "varc_glyphs": varc_count,
        "flat_glyphs": flat_count,
        "skipped_or_errors": err_count,
        "elapsed_sec": (t0.elapsed().as_secs_f64() * 100.0).round() / 100.0,
    });
    fs::write(
        args.out_dir.join("stats.json"),
        serde_json::to_string_pretty(&stats)? + "\n",
    )?;
    println!("{stats}");
    Ok(())
}

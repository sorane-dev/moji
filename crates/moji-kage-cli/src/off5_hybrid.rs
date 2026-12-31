//! Fast parallel exporter for Bunsen KAGE OFF 5th Edition fonts:
//! - Tier 1 (simplified cubic `GLYF`)
//! - Tier 1+2 Hybrid (`VARC` + simplified cubic `GLYF`)
//!
//! Supports two input modes:
//! 1. **Template retrofit mode** (`--sources` + `--gid-map`): matches an existing unified OFF5
//!    font's `sources.tsv` and `gid-map.json`.
//! 2. **Native single-source KAGE mode** (`--native-chars`, `--native-list`, or
//!    `--native-cjk-limit`): synthesizes a standalone glyph catalog + `manifest.json` directly
//!    from GlyphWiki KAGE data with no OTC template required.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

use clap::{Args, ValueEnum};
use kurbo::{Affine, BezPath, PathEl, Point, Shape, Vec2};
use moji_kage_engine::analyze::{DensityConfig, analyze_strokes_with_global_thin};
use moji_kage_engine::params::{GothicParams, MinchoParams};
use moji_kage_engine::variable::{
    GothicMasterRenderer, MinchoMasterRenderer, MultiMasterGlyph, VariableFinishConfig,
    VariableFinishMode, VariantMasterSpec, paths_are_compatible,
};
use moji_kage_format::{
    ExpandedStroke, GlyphStore, MemoryGlyphStore, ProfiledGlyphStore, Stroke, expand_kage,
    expand_strokes, parse_kage,
};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::kage_overlay::load_kage_overlay;
use crate::parts_profile::prepare_active_profile;

const UPEM: i32 = 4096;
const ASCENDER: i32 = 3605;
const DESCENT: i32 = -491;
const SCALE: f64 = UPEM as f64 / 200.0;

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Style {
    Mincho,
    Gothic,
}

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    CubicOnly,
    Hybrid,
}

#[derive(Args, Debug, Clone)]
pub struct ExportOff5HybridArgs {
    #[arg(long, value_enum, default_value_t = Style::Mincho)]
    pub style: Style,
    /// Template retrofit: `sources.tsv` matching the base OFF5 font.
    #[arg(long)]
    pub sources: Option<PathBuf>,
    /// Template retrofit: `gid-map.json` matching the base OFF5 font.
    #[arg(long)]
    pub gid_map: Option<PathBuf>,
    /// Native mode: explicit UTF-8 character string to export.
    #[arg(long)]
    pub native_chars: Option<String>,
    /// Native mode: file listing `U+XXXX [U+E01XX] [\tkage_name]` entries per line.
    #[arg(long)]
    pub native_list: Option<PathBuf>,
    /// Native mode: export the first `N` CJK Unified Ideographs from the GlyphWiki dump.
    #[arg(long)]
    pub native_cjk_limit: Option<usize>,
    /// Native mode: English family name recorded in `manifest.json`.
    #[arg(long)]
    pub family_en: Option<String>,
    /// Native mode: Japanese family name recorded in `manifest.json`.
    #[arg(long)]
    pub family_ja: Option<String>,
    #[arg(long)]
    pub gw_dump: PathBuf,
    #[arg(long, default_value = "presets/mincho-v10-bunsen.json")]
    pub params: PathBuf,
    #[arg(long, value_enum, default_value_t = Mode::Hybrid)]
    pub mode: Mode,
    #[arg(long, default_value_t = 2)]
    pub min_part_uses: usize,
    #[arg(long)]
    pub flatten_leaves: bool,
    #[arg(long)]
    pub keep_flat_verbatim: bool,
    #[arg(long)]
    pub skip_fallback_parts: bool,
    #[arg(long, default_value_t = 0)]
    pub corner_min_uses: usize,
    #[arg(long)]
    pub ivd: Option<PathBuf>,
    #[arg(long)]
    pub patches: Option<PathBuf>,
    #[arg(long)]
    pub parts_config: Option<PathBuf>,
    #[arg(long)]
    pub parts_profile: Option<String>,
    #[arg(long)]
    pub finish_book: bool,
    #[arg(long)]
    pub finish_feet: bool,
    #[arg(long)]
    pub finish_crossbar: bool,
    #[arg(long)]
    pub no_simplify: bool,
    #[arg(long)]
    pub out_dir: PathBuf,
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

#[derive(Clone, Serialize, Deserialize)]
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
    /// `[def(400), w300, w500, w700, cw_min, cw_max, ch_min, ch_max, dens1(400), w700_dens1, w300_dens1, (corners...)]`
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
    k: &'static str,
    /// `[400, 300, 500, 700]`
    m: Vec<Vec<CompactContour>>,
}

#[derive(Serialize)]
struct GlyphVarcRecord {
    gid: u32,
    k: &'static str,
    refs: Vec<VarcRefRecord>,
}

#[derive(Serialize)]
struct ManifestGlyph {
    gid: u32,
    gn: String,
    cp: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    vs: Option<u32>,
}

#[derive(Serialize)]
struct NativeManifest {
    upem: i32,
    ascender: i32,
    descent: i32,
    style: String,
    family_en: String,
    family_ja: String,
    glyphs: Vec<ManifestGlyph>,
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

struct StyleConfig {
    scale_x: f64,
    scale_y: f64,
    offset_x: f64,
    offset_y: f64,
    density_min_scale: f64,
    flat_cfg: DensityConfig,
    part_renderer: StyleRenderer,
    flat_renderer: StyleRenderer,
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
            if simp.len() == m_count && simp.iter().all(|p| paths_are_compatible(&simp[ref_idx], p))
            {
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
            if ctrs
                .iter()
                .all(|c| c.as_ref().is_some_and(|x| x.f.len() == rlen))
            {
                for (m, c) in ctrs.into_iter().enumerate() {
                    out[m].push(c.unwrap());
                }
            }
        }
    }
    Ok(out)
}

fn load_gw_dump(path: &Path) -> std::io::Result<(MemoryGlyphStore, HashMap<u32, Vec<String>>)> {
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
    if face == "GJ"
        || src.starts_with("Noto")
        || src.starts_with("acgjm")
        || src == ".notdef"
        || src == "space"
    {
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

fn frame_pt(x: f64, y: f64, sx: f64, sy: f64, ox: f64, oy: f64) -> (f64, f64) {
    (100.0 + ox + (x - 100.0) * sx, 100.0 + oy + (y - 100.0) * sy)
}

fn expand_part_at_size(
    store: &(dyn GlyphStore + Sync),
    name: &str,
    w: f64,
    h: f64,
) -> Vec<ExpandedStroke> {
    let kage = format!("99:0:0:0:0:{w:.3}:{h:.3}:{name}:0:0:0");
    expand_kage(store, &kage, 12).strokes
}

fn parse_cp_token(tok: &str) -> Option<u32> {
    let s = tok.trim();
    let hex = s
        .strip_prefix("U+")
        .or_else(|| s.strip_prefix("u+"))
        .or_else(|| s.strip_prefix("0x"))
        .or_else(|| s.strip_prefix("0X"))?;
    u32::from_str_radix(hex, 16).ok()
}

fn resolve_native_cp(
    store: &dyn GlyphStore,
    ivd_map: &HashMap<(u32, u32), String>,
    cp: u32,
    vs: Option<u32>,
    explicit_name: Option<&str>,
) -> Option<(String, String)> {
    if let Some(name) = explicit_name {
        return resolve_alias(store, name);
    }
    if let Some(v) = vs {
        if let Some(jmj) = ivd_map.get(&(cp, v))
            && let Some(res) = resolve_alias(store, jmj)
        {
            return Some(res);
        }
        if (0xE0100..=0xE01EF).contains(&v) {
            let k = format!("u{cp:04x}-ue01{:02x}", v - 0xE0100);
            if let Some(res) = resolve_alias(store, &k) {
                return Some(res);
            }
        }
    }
    for k in [format!("u{cp:04x}-j"), format!("u{cp:04x}")] {
        if let Some(res) = resolve_alias(store, &k) {
            return Some(res);
        }
    }
    None
}

fn build_native_catalog(
    args: &ExportOff5HybridArgs,
    base_store: &MemoryGlyphStore,
    store: &dyn GlyphStore,
    ivd_map: &HashMap<(u32, u32), String>,
) -> Result<(Vec<ManifestGlyph>, Vec<MatchedRow>), Box<dyn std::error::Error>> {
    let mut entries: Vec<(u32, Option<u32>, Option<String>)> = Vec::new();
    if let Some(ref chars) = args.native_chars {
        let mut seen = HashSet::new();
        for ch in chars.chars() {
            if ch.is_whitespace() {
                continue;
            }
            let cp = ch as u32;
            if seen.insert(cp) {
                entries.push((cp, None, None));
            }
        }
    } else if let Some(ref list_path) = args.native_list {
        let raw = fs::read_to_string(list_path)?;
        for line in raw.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() || trimmed.starts_with('#') {
                continue;
            }
            let mut tab_parts = trimmed.splitn(2, '\t');
            let seq_part = tab_parts.next().unwrap_or("").trim();
            let kage_opt = tab_parts
                .next()
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_string);
            let toks: Vec<&str> = seq_part.split_whitespace().collect();
            let Some(cp) = toks.first().and_then(|t| parse_cp_token(t)) else {
                continue;
            };
            let vs = toks.get(1).and_then(|t| parse_cp_token(t));
            entries.push((cp, vs, kage_opt));
        }
    } else if let Some(limit) = args.native_cjk_limit {
        let mut by_cp: BTreeMap<u32, (bool, String)> = BTreeMap::new();
        for name in base_store.names() {
            let (hex_part, is_j) = if let Some(rest) = name.strip_prefix('u') {
                if let Some(h) = rest.strip_suffix("-j") {
                    (h, true)
                } else if !rest.contains('-') {
                    (rest, false)
                } else {
                    continue;
                }
            } else {
                continue;
            };
            if hex_part.len() < 4 || hex_part.len() > 5 {
                continue;
            }
            let Ok(cp) = u32::from_str_radix(hex_part, 16) else {
                continue;
            };
            if !is_cjk_ideograph(cp) {
                continue;
            }
            let entry = by_cp.entry(cp).or_insert((is_j, name.to_string()));
            if is_j && !entry.0 {
                *entry = (true, name.to_string());
            }
        }
        for (cp, (_is_j, name)) in by_cp.into_iter().take(limit) {
            entries.push((cp, None, Some(name)));
        }
    } else {
        return Err(
            "specify either (--sources + --gid-map) or one of (--native-chars, --native-list, --native-cjk-limit)"
                .into(),
        );
    }

    let mut manifest_glyphs = Vec::with_capacity(entries.len());
    let mut rows = Vec::with_capacity(entries.len());
    let mut next_gid = 2u32;
    for (cp, vs, explicit_name) in entries {
        let Some((_key, data)) =
            resolve_native_cp(store, ivd_map, cp, vs, explicit_name.as_deref())
        else {
            continue;
        };
        let mut parsed = parse_kage(&data);
        if parsed.is_empty() {
            continue;
        }
        if args.mode == Mode::Hybrid && args.flatten_leaves && is_pure_99_std(&parsed, store) {
            parsed = flatten_std_leaves(store, &parsed, 0);
        }
        let is_pure_std = is_pure_99_std(&parsed, store);
        let gid = next_gid;
        next_gid += 1;
        let gn = match vs {
            Some(v) => format!("u{cp:04X}.v{v:X}"),
            None => format!("u{cp:04X}"),
        };
        manifest_glyphs.push(ManifestGlyph { gid, gn, cp, vs });
        rows.push(MatchedRow {
            gid,
            parsed,
            is_pure_std,
        });
    }
    Ok((manifest_glyphs, rows))
}

fn build_style_config(args: &ExportOff5HybridArgs) -> Result<StyleConfig, Box<dyn std::error::Error>> {
    let finish_cfg = VariableFinishConfig {
        mode: if args.finish_book {
            VariableFinishMode::Book
        } else {
            VariableFinishMode::None
        },
        feet: args.finish_feet,
        crossbar: args.finish_crossbar,
    };

    match args.style {
        Style::Mincho => {
            let preset: PresetFile = serde_json::from_str(&fs::read_to_string(&args.params)?)?;
            let params = preset.params;
            let mut part_params = params;
            part_params.scale_x = 1.0;
            part_params.scale_y = 1.0;
            part_params.offset_x = 0.0;
            part_params.offset_y = 0.0;
            part_params.sparse_boost = 0.0;
            Ok(StyleConfig {
                scale_x: params.scale_x,
                scale_y: params.scale_y,
                offset_x: params.offset_x,
                offset_y: params.offset_y,
                density_min_scale: params.density_min_scale,
                flat_cfg: DensityConfig::from_mincho(&params),
                part_renderer: StyleRenderer::Mincho(Box::new(
                    MinchoMasterRenderer::new_with_finish(part_params, finish_cfg)?,
                )),
                flat_renderer: StyleRenderer::Mincho(Box::new(
                    MinchoMasterRenderer::new_with_finish(params, finish_cfg)?,
                )),
            })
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
            Ok(StyleConfig {
                scale_x: params.scale_x,
                scale_y: params.scale_y,
                offset_x: params.offset_x,
                offset_y: params.offset_y,
                density_min_scale: params.density_min_scale,
                flat_cfg: DensityConfig::from_gothic(&params),
                part_renderer: StyleRenderer::Gothic(Box::new(GothicMasterRenderer::new(
                    part_params,
                ))),
                flat_renderer: StyleRenderer::Gothic(Box::new(GothicMasterRenderer::new(params))),
            })
        }
    }
}

fn export_with_store(
    args: &ExportOff5HybridArgs,
    style_cfg: &StyleConfig,
    store: &(dyn GlyphStore + Sync),
    rows: &[MatchedRow],
    is_native: bool,
    t0: Instant,
) -> Result<serde_json::Value, Box<dyn std::error::Error>> {
    let simplify = !args.no_simplify;
    let keep_flat_verbatim = !is_native && args.keep_flat_verbatim;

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
        for row in rows {
            if !row.is_pure_std {
                continue;
            }
            for s in &row.parsed {
                if let Some((name, x1, y1, x2, y2)) = is_std_comp(s) {
                    let (fx1, fy1) = frame_pt(
                        x1,
                        y1,
                        style_cfg.scale_x,
                        style_cfg.scale_y,
                        style_cfg.offset_x,
                        style_cfg.offset_y,
                    );
                    let (fx2, fy2) = frame_pt(
                        x2,
                        y2,
                        style_cfg.scale_x,
                        style_cfg.scale_y,
                        style_cfg.offset_x,
                        style_cfg.offset_y,
                    );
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

                let s_med = expand_part_at_size(store, name, w_med, h_med);
                if s_med.is_empty() {
                    return None;
                }
                let s_wmin = expand_part_at_size(store, name, w_min, h_med);
                let s_wmax = expand_part_at_size(store, name, w_max, h_med);
                let s_hmin = expand_part_at_size(store, name, w_med, h_min);
                let s_hmax = expand_part_at_size(store, name, w_med, h_max);

                let dmin = style_cfg.density_min_scale;
                let mut specs = vec![
                    VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 500, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_wmin, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_wmax, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_hmin, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_hmax, weight: 400, global_thin_override: Some(1.0) },
                    VariantMasterSpec { strokes: &s_med, weight: 400, global_thin_override: Some(dmin) },
                    VariantMasterSpec { strokes: &s_med, weight: 700, global_thin_override: Some(dmin) },
                    VariantMasterSpec { strokes: &s_med, weight: 300, global_thin_override: Some(dmin) },
                ];
                let corner_strokes = if use_corners {
                    Some((
                        expand_part_at_size(store, name, w_min, h_min),
                        expand_part_at_size(store, name, w_max, h_min),
                        expand_part_at_size(store, name, w_min, h_max),
                        expand_part_at_size(store, name, w_max, h_max),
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

                let mm = style_cfg.part_renderer.render_variant_masters(&specs, 0);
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
    let thin_span = (1.0 - style_cfg.density_min_scale).max(1e-6);

    let mut gw = BufWriter::with_capacity(
        8 * 1024 * 1024,
        File::create(args.out_dir.join("glyphs.jsonl"))?,
    );
    let mut varc_count = 0usize;
    let mut flat_count = 0usize;
    let mut err_count = 0usize;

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
                        let sub = expand_strokes(store, std::slice::from_ref(s), 12);
                        all_strokes.extend(sub.strokes);
                        comp_ranges.push((start, all_strokes.len()));
                    }
                    let (analyzed, parent_thin) =
                        analyze_strokes_with_global_thin(&all_strokes, &style_cfg.flat_cfg);
                    let fallback_dens = ((1.0 - parent_thin) / thin_span).clamp(0.0, 1.0) as f32;
                    let mut refs = Vec::with_capacity(row.parsed.len());
                    for (s, &(start, end)) in row.parsed.iter().zip(&comp_ranges) {
                        let (name, x1, y1, x2, y2) = is_std_comp(s)?;
                        let pm = &part_meta_map[name];
                        let (fx1, fy1) = frame_pt(
                            x1,
                            y1,
                            style_cfg.scale_x,
                            style_cfg.scale_y,
                            style_cfg.offset_x,
                            style_cfg.offset_y,
                        );
                        let (fx2, fy2) = frame_pt(
                            x2,
                            y2,
                            style_cfg.scale_x,
                            style_cfg.scale_y,
                            style_cfg.offset_x,
                            style_cfg.offset_y,
                        );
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

                if keep_flat_verbatim {
                    return None;
                }

                let full_exp = expand_strokes(store, &row.parsed, 12);
                if full_exp.strokes.is_empty() {
                    return None;
                }
                let mm = style_cfg.flat_renderer.render_masters(&full_exp.strokes);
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
        "native": is_native,
        "simplify_cubic": simplify,
        "flatten_leaves": args.flatten_leaves,
        "keep_flat_verbatim": keep_flat_verbatim,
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
    Ok(stats)
}

pub fn run(args: ExportOff5HybridArgs) -> Result<(), Box<dyn std::error::Error>> {
    let t0 = Instant::now();
    fs::create_dir_all(&args.out_dir)?;

    let is_retrofit = args.sources.is_some() || args.gid_map.is_some();
    let is_native =
        args.native_chars.is_some() || args.native_list.is_some() || args.native_cjk_limit.is_some();
    if is_retrofit == is_native {
        return Err(
            "specify either (--sources + --gid-map) OR one of (--native-chars, --native-list, --native-cjk-limit)"
                .into(),
        );
    }

    let style_cfg = build_style_config(&args)?;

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
        let rep = load_kage_overlay(&mut base_store, patches_path)?;
        eprintln!(
            "  applied {} public KAGE patches (skipped {} upstream_changed)",
            rep.applied, rep.skipped_upstream_changed
        );
    }
    let prepared_profile = prepare_active_profile(
        &mut base_store,
        &args.gw_dump,
        args.parts_config.as_deref(),
        args.parts_profile.as_deref(),
        false,
    )?;
    let store = ProfiledGlyphStore::new(
        &base_store,
        prepared_profile.as_ref().map(|p| &p.profile),
    );
    eprintln!("  loaded in {:.1}s", t0.elapsed().as_secs_f64());

    let rows = if is_native {
        eprintln!("[2/4] Building native KAGE glyph catalog...");
        let (manifest_glyphs, rows) = build_native_catalog(&args, &base_store, &store, &ivd_map)?;
        let (default_en, default_ja) = match args.style {
            Style::Mincho => ("Bunsen KAGE Mincho OFF5", "文選KAGE明朝 OFF5"),
            Style::Gothic => ("Bunsen KAGE Gothic OFF5", "文選KAGEゴシック OFF5"),
        };
        let manifest = NativeManifest {
            upem: UPEM,
            ascender: ASCENDER,
            descent: DESCENT,
            style: format!("{:?}", args.style),
            family_en: args.family_en.clone().unwrap_or_else(|| default_en.into()),
            family_ja: args.family_ja.clone().unwrap_or_else(|| default_ja.into()),
            glyphs: manifest_glyphs,
        };
        fs::write(
            args.out_dir.join("manifest.json"),
            serde_json::to_string_pretty(&manifest)? + "\n",
        )?;
        eprintln!(
            "  built {} native glyphs (pure_99_std={}) in {:.1}s",
            rows.len(),
            rows.iter().filter(|r| r.is_pure_std).count(),
            t0.elapsed().as_secs_f64()
        );
        rows
    } else {
        let sources_path = args
            .sources
            .as_ref()
            .ok_or("--sources is required in retrofit mode")?;
        let gid_map_path = args
            .gid_map
            .as_ref()
            .ok_or("--gid-map is required in retrofit mode")?;
        let gid_map: GidMapFile = serde_json::from_str(&fs::read_to_string(gid_map_path)?)?;

        eprintln!("[2/4] Matching sources.tsv against GlyphWiki...");
        let mut rows: Vec<MatchedRow> = Vec::new();
        let mut seen_gids = HashSet::new();
        let sf = BufReader::new(File::open(sources_path)?);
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
            let Some((_key, data)) = find_gw_entry(&store, &ivd_map, &jmj_by_cp, face, seqs, src)
            else {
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
        rows
    };

    let stats = export_with_store(&args, &style_cfg, &store, &rows, is_native, t0)?;
    println!("{stats}");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_dir(label: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let d = std::env::temp_dir().join(format!("moji_off5_hybrid_{label}_{nanos}"));
        fs::create_dir_all(&d).unwrap();
        d
    }

    fn synthetic_store() -> MemoryGlyphStore {
        let mut s = MemoryGlyphStore::new();
        // Shared leaf part: horizontal + vertical cross
        s.insert(
            "part_box",
            "1:0:0:20:40:180:40$1:0:0:100:20:100:180$1:0:0:20:160:180:160",
        );
        // Two composite kanji reusing part_box >= 2 times
        s.insert(
            "u4e00",
            "99:0:0:10:10:95:190:part_box$99:0:0:105:10:190:190:part_box",
        );
        s.insert(
            "u4e01",
            "99:0:0:10:10:190:95:part_box$99:0:0:10:105:190:190:part_box",
        );
        // One raw stroke kanji (falls back to flat cubic in native mode)
        s.insert("u4e09", "1:0:0:20:40:180:40$1:0:0:30:100:170:100$1:0:0:12:165:188:165");
        s
    }

    fn default_args(out_dir: PathBuf, mode: Mode) -> ExportOff5HybridArgs {
        ExportOff5HybridArgs {
            style: Style::Mincho,
            sources: None,
            gid_map: None,
            native_chars: Some("一丁三".into()),
            native_list: None,
            native_cjk_limit: None,
            family_en: Some("Test OFF5".into()),
            family_ja: Some("試験OFF5".into()),
            gw_dump: PathBuf::from("unused"),
            params: PathBuf::from("unused"),
            mode,
            min_part_uses: 2,
            flatten_leaves: true,
            keep_flat_verbatim: true, // must be ignored in native mode
            skip_fallback_parts: true,
            corner_min_uses: 0,
            ivd: None,
            patches: None,
            parts_config: None,
            parts_profile: None,
            finish_book: false,
            finish_feet: false,
            finish_crossbar: false,
            no_simplify: false,
            out_dir,
        }
    }

    fn mincho_style_cfg() -> StyleConfig {
        let params = MinchoParams::default();
        let mut part_params = params;
        part_params.scale_x = 1.0;
        part_params.scale_y = 1.0;
        part_params.offset_x = 0.0;
        part_params.offset_y = 0.0;
        part_params.sparse_boost = 0.0;
        StyleConfig {
            scale_x: params.scale_x,
            scale_y: params.scale_y,
            offset_x: params.offset_x,
            offset_y: params.offset_y,
            density_min_scale: params.density_min_scale,
            flat_cfg: DensityConfig::from_mincho(&params),
            part_renderer: StyleRenderer::Mincho(Box::new(MinchoMasterRenderer::new(part_params))),
            flat_renderer: StyleRenderer::Mincho(Box::new(MinchoMasterRenderer::new(params))),
        }
    }

    #[test]
    fn native_hybrid_and_cubic_exports_succeed_without_fallbacks() {
        let store = synthetic_store();
        let ivd = HashMap::new();
        let style_cfg = mincho_style_cfg();

        for mode in [Mode::Hybrid, Mode::CubicOnly] {
            let out = make_temp_dir(&format!("{mode:?}"));
            let args = default_args(out.clone(), mode);
            let (manifest_glyphs, rows) =
                build_native_catalog(&args, &store, &store, &ivd).unwrap();
            assert_eq!(manifest_glyphs.len(), 3);
            let stats =
                export_with_store(&args, &style_cfg, &store, &rows, true, Instant::now()).unwrap();
            assert_eq!(stats["part_fallbacks"], 0);
            assert_eq!(stats["native"], true);
            assert_eq!(stats["keep_flat_verbatim"], false);
            assert!(out.join("glyphs.jsonl").exists());
            assert!(out.join("stats.json").exists());
            if mode == Mode::Hybrid {
                assert_eq!(stats["parts_written"], 1);
                assert_eq!(stats["varc_glyphs"], 2);
                assert_eq!(stats["flat_glyphs"], 1);
                assert!(out.join("parts.jsonl").exists());
            } else {
                assert_eq!(stats["varc_glyphs"], 0);
                assert_eq!(stats["flat_glyphs"], 3);
            }
            let _ = fs::remove_dir_all(&out);
        }
    }
}

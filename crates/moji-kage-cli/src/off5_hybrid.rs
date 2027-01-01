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
use moji_kage_eval::RefFont;
use moji_kage_font::{FontMetrics, GlyphEntry, GposSpec, VerticalSubstitution};
use moji_kage_format::{
    ExpandedStroke, GlyphStore, MemoryGlyphStore, ProfiledGlyphStore, Stroke, expand_glyph,
    expand_kage, expand_strokes, load_dump_with_history, parse_kage,
};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::ai_catalog::overlay_ai_catalog;
use crate::build_font::{CliLatinMetrics, GlyphTarget, jis_pup, latin, targets, vertical};
use crate::kage_overlay::load_kage_overlay;
use crate::pancjk::{
    parse_cjk_svs, parse_ivd_sequences, parse_unicode_cjk_and_aux, plan_pancjk_volumes,
};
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
    /// Native Pan-CJK mode: build a complete ~126K unified OFF5 font (MJ+GJ+EX+IVS+SVS+GSUB+GPOS)
    /// directly from KAGE sources with no OTC template.
    #[arg(long)]
    pub native_pancjk: bool,
    /// Native Pan-CJK mode: IPAmj reference font ZIP/TTF.
    #[arg(long)]
    pub ipamj: Option<PathBuf>,
    /// Native Pan-CJK mode: acgjm reference font ZIP/TTF (optional; includes GJ Plane-16 PUP).
    #[arg(long)]
    pub acgjm: Option<PathBuf>,
    /// Native Pan-CJK mode: Unicode UCD `UnicodeData.txt`.
    #[arg(long)]
    pub unicode_data: Option<PathBuf>,
    /// Native Pan-CJK mode: Unicode `StandardizedVariants.txt` (optional).
    #[arg(long)]
    pub svs: Option<PathBuf>,
    /// Native Pan-CJK mode: AI-derived GJ catalog JSON (optional).
    #[arg(long)]
    pub ai_catalog: Option<PathBuf>,
    /// Native Pan-CJK mode: JIS X 0213 default overrides & `jp90` JSON (optional).
    #[arg(long)]
    pub jisx0213_overrides: Option<PathBuf>,
    /// Native Pan-CJK mode: backward-compatible Plane-16 PUP JSON (optional).
    #[arg(long)]
    pub backward_compat_pup: Option<PathBuf>,
    /// Native Pan-CJK mode: ASCII/Latin advance metrics mode.
    #[arg(long, value_enum, default_value_t = CliLatinMetrics::Proportional)]
    pub latin_metrics: CliLatinMetrics,
    /// Native Pan-CJK mode: disable `vert` alternate generation.
    #[arg(long)]
    pub no_vertical: bool,
    /// Native Pan-CJK mode: disable `GPOS` table generation.
    #[arg(long)]
    pub no_gpos: bool,
    /// Native Pan-CJK mode: cap targets per face (`mj`/`gj`/`ex`) for fast testing.
    #[arg(long)]
    pub native_limit: Option<usize>,
    /// Allow partial VARC decomposition + 1-axis (`wght`-only) residual contours for glyphs
    /// combining shared `99:0:0` components with singleton/raw/`99:sx:sy` strokes.
    #[arg(long)]
    pub partial_varc: bool,
    /// Minimum expanded strokes contributed by shared VARC component(s) before emitting a
    /// partial VARC + residual record.
    #[arg(long, default_value_t = 2)]
    pub partial_min_shared_strokes: usize,
    /// Collapse a part's `CWDT` or `CHGT` axis when `(max - min) < axis_min_span` (in KAGE 0..200 units).
    #[arg(long, default_value_t = 0.0)]
    pub axis_min_span: f64,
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
    /// Variable advance widths `[400, 300, 500, 700]` when non-constant (e.g. proportional Latin).
    #[serde(skip_serializing_if = "Option::is_none")]
    aw_m: Option<[u16; 4]>,
}

#[derive(Serialize)]
struct GlyphVarcRecord {
    gid: u32,
    k: &'static str,
    refs: Vec<VarcRefRecord>,
    /// Optional 1-axis (`wght`-only) residual contours `[400, 300, 500, 700]` for partial VARC.
    #[serde(skip_serializing_if = "Option::is_none")]
    res_m: Option<Vec<Vec<CompactContour>>>,
}

#[derive(Serialize)]
struct ManifestGlyph {
    gid: u32,
    gn: String,
    cp: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    vs: Option<u32>,
    #[serde(skip_serializing_if = "Vec::is_empty", default)]
    cps: Vec<u32>,
    #[serde(skip_serializing_if = "Vec::is_empty", default)]
    ivs: Vec<[u32; 2]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    aw: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    ah: Option<u16>,
}

#[derive(Serialize)]
struct ManifestGsub {
    #[serde(skip_serializing_if = "Vec::is_empty")]
    vert: Vec<[String; 2]>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    jp90: Vec<[String; 2]>,
}

#[derive(Serialize)]
struct NativeManifest {
    upem: i32,
    ascender: i32,
    descent: i32,
    style: String,
    family_en: String,
    family_ja: String,
    #[serde(default)]
    explicit_space: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    gsub: Option<ManifestGsub>,
    #[serde(skip_serializing_if = "Option::is_none")]
    gpos_file: Option<String>,
    glyphs: Vec<ManifestGlyph>,
}

#[derive(Serialize)]
struct GposValueJson {
    #[serde(skip_serializing_if = "is_zero_i16")]
    x_placement: i16,
    #[serde(skip_serializing_if = "is_zero_i16")]
    y_placement: i16,
    #[serde(skip_serializing_if = "is_zero_i16")]
    x_advance: i16,
    #[serde(skip_serializing_if = "is_zero_i16")]
    y_advance: i16,
}

fn is_zero_i16(v: &i16) -> bool {
    *v == 0
}

impl From<moji_kage_font::GposValue> for GposValueJson {
    fn from(v: moji_kage_font::GposValue) -> Self {
        Self {
            x_placement: v.x_placement,
            y_placement: v.y_placement,
            x_advance: v.x_advance,
            y_advance: v.y_advance,
        }
    }
}

#[derive(Serialize)]
struct SinglePosJson {
    glyph: String,
    value: GposValueJson,
}

#[derive(Serialize)]
struct PairPosJson {
    first: String,
    second: String,
    first_value: GposValueJson,
    #[serde(skip_serializing_if = "Option::is_none")]
    second_value: Option<GposValueJson>,
}

#[derive(Serialize)]
struct ClassPairRuleJson {
    class1: u16,
    class2: u16,
    first_value: GposValueJson,
    #[serde(skip_serializing_if = "Option::is_none")]
    second_value: Option<GposValueJson>,
}

#[derive(Serialize)]
struct ClassPairTableJson {
    class1_glyphs: Vec<(String, u16)>,
    class2_glyphs: Vec<(String, u16)>,
    rules: Vec<ClassPairRuleJson>,
}

#[derive(Serialize)]
struct GposJson {
    chws_pairs: Vec<PairPosJson>,
    chws_classes: Option<ClassPairTableJson>,
    halt: Vec<SinglePosJson>,
    kern_pairs: Vec<PairPosJson>,
    kern_classes: Option<ClassPairTableJson>,
    palt: Vec<SinglePosJson>,
    vchw_pairs: Vec<PairPosJson>,
    vchw_classes: Option<ClassPairTableJson>,
    vhal: Vec<SinglePosJson>,
    vkrn_pairs: Vec<PairPosJson>,
    vkrn_classes: Option<ClassPairTableJson>,
    vpal: Vec<SinglePosJson>,
}

fn convert_single_pos(xs: &[moji_kage_font::SinglePosAdjustment]) -> Vec<SinglePosJson> {
    xs.iter()
        .map(|s| SinglePosJson {
            glyph: s.glyph.clone(),
            value: s.value.into(),
        })
        .collect()
}

fn convert_pair_pos(xs: &[moji_kage_font::PairPosAdjustment]) -> Vec<PairPosJson> {
    xs.iter()
        .map(|p| PairPosJson {
            first: p.first.clone(),
            second: p.second.clone(),
            first_value: p.first_value.into(),
            second_value: (!p.second_value.is_zero()).then(|| p.second_value.into()),
        })
        .collect()
}

fn convert_class_pair(t: Option<&moji_kage_font::ClassPairPosTable>) -> Option<ClassPairTableJson> {
    t.map(|tbl| ClassPairTableJson {
        class1_glyphs: tbl.class1_glyphs.clone(),
        class2_glyphs: tbl.class2_glyphs.clone(),
        rules: tbl
            .rules
            .iter()
            .map(|r| ClassPairRuleJson {
                class1: r.class1,
                class2: r.class2,
                first_value: r.first_value.into(),
                second_value: (!r.second_value.is_zero()).then(|| r.second_value.into()),
            })
            .collect(),
    })
}

fn gpos_spec_to_json(spec: &GposSpec) -> GposJson {
    GposJson {
        chws_pairs: convert_pair_pos(&spec.chws_pairs),
        chws_classes: convert_class_pair(spec.chws_classes.as_ref()),
        halt: convert_single_pos(&spec.halt),
        kern_pairs: convert_pair_pos(&spec.kern_pairs),
        kern_classes: convert_class_pair(spec.kern_classes.as_ref()),
        palt: convert_single_pos(&spec.palt),
        vchw_pairs: convert_pair_pos(&spec.vchw_pairs),
        vchw_classes: convert_class_pair(spec.vchw_classes.as_ref()),
        vhal: convert_single_pos(&spec.vhal),
        vkrn_pairs: convert_pair_pos(&spec.vkrn_pairs),
        vkrn_classes: convert_class_pair(spec.vkrn_classes.as_ref()),
        vpal: convert_single_pos(&spec.vpal),
    }
}

struct PartSynthStats {
    parts_written: usize,
    corner_parts: usize,
    part_fallbacks: usize,
    skipped_fb_parts: usize,
    finish_terminals_changed: usize,
    finish_feet_changed: usize,
    finish_crossbar_changed: usize,
}

struct UnifiedTarget {
    gid: u32,
    target: GlyphTarget,
    use_ai_frozen: bool,
    is_varc_eligible_cp: bool,
    parsed_for_varc: Option<Vec<Stroke>>,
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
    residual_renderer: StyleRenderer,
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

fn map_pt_to_box(
    p: moji_kage_format::Point2,
    px1: f64,
    py1: f64,
    pw: f64,
    ph: f64,
) -> moji_kage_format::Point2 {
    moji_kage_format::Point2::new(px1 + pw * (p.x / 200.0), py1 + ph * (p.y / 200.0))
}

fn transform_stroke_to_box(stroke: &Stroke, px1: f64, py1: f64, px2: f64, py2: f64) -> Stroke {
    let pw = px2 - px1;
    let ph = py2 - py1;
    match stroke {
        Stroke::Straight { modifier, head, tail, p1, p2 } => Stroke::Straight {
            modifier: *modifier,
            head: *head,
            tail: *tail,
            p1: map_pt_to_box(*p1, px1, py1, pw, ph),
            p2: map_pt_to_box(*p2, px1, py1, pw, ph),
        },
        Stroke::QuadCurve { modifier, head, tail, p1, p2, p3 } => Stroke::QuadCurve {
            modifier: *modifier,
            head: *head,
            tail: *tail,
            p1: map_pt_to_box(*p1, px1, py1, pw, ph),
            p2: map_pt_to_box(*p2, px1, py1, pw, ph),
            p3: map_pt_to_box(*p3, px1, py1, pw, ph),
        },
        Stroke::Bend { modifier, head, tail, p1, p2, p3 } => Stroke::Bend {
            modifier: *modifier,
            head: *head,
            tail: *tail,
            p1: map_pt_to_box(*p1, px1, py1, pw, ph),
            p2: map_pt_to_box(*p2, px1, py1, pw, ph),
            p3: map_pt_to_box(*p3, px1, py1, pw, ph),
        },
        Stroke::OtsuCurve { modifier, head, tail, p1, p2, p3 } => Stroke::OtsuCurve {
            modifier: *modifier,
            head: *head,
            tail: *tail,
            p1: map_pt_to_box(*p1, px1, py1, pw, ph),
            p2: map_pt_to_box(*p2, px1, py1, pw, ph),
            p3: map_pt_to_box(*p3, px1, py1, pw, ph),
        },
        Stroke::CubicCurve { modifier, head, tail, p1, p2, p3, p4 } => Stroke::CubicCurve {
            modifier: *modifier,
            head: *head,
            tail: *tail,
            p1: map_pt_to_box(*p1, px1, py1, pw, ph),
            p2: map_pt_to_box(*p2, px1, py1, pw, ph),
            p3: map_pt_to_box(*p3, px1, py1, pw, ph),
            p4: map_pt_to_box(*p4, px1, py1, pw, ph),
        },
        Stroke::VertSweep { modifier, head, tail, p1, p2, p3, p4 } => Stroke::VertSweep {
            modifier: *modifier,
            head: *head,
            tail: *tail,
            p1: map_pt_to_box(*p1, px1, py1, pw, ph),
            p2: map_pt_to_box(*p2, px1, py1, pw, ph),
            p3: map_pt_to_box(*p3, px1, py1, pw, ph),
            p4: map_pt_to_box(*p4, px1, py1, pw, ph),
        },
        Stroke::ComponentRef { sx, sy, x1, y1, x2, y2, name, sx2, sy2, opt } => Stroke::ComponentRef {
            sx: *sx,
            sy: *sy,
            x1: px1 + pw * (*x1 / 200.0),
            y1: py1 + ph * (*y1 / 200.0),
            x2: px1 + pw * (*x2 / 200.0),
            y2: py1 + ph * (*y2 / 200.0),
            name: name.clone(),
            sx2: *sx2,
            sy2: *sy2,
            opt: *opt,
        },
        Stroke::Transform { kind, x1, y1, x2, y2 } => Stroke::Transform {
            kind: *kind,
            x1: px1 + pw * (*x1 / 200.0),
            y1: py1 + ph * (*y1 / 200.0),
            x2: px1 + pw * (*x2 / 200.0),
            y2: py1 + ph * (*y2 / 200.0),
        },
        Stroke::FillShape { kind, points, cutout } => Stroke::FillShape {
            kind: *kind,
            points: points.iter().map(|&p| map_pt_to_box(p, px1, py1, pw, ph)).collect(),
            cutout: *cutout,
        },
    }
}

fn flatten_partial_leaves(store: &dyn GlyphStore, strokes: &[Stroke], depth: usize) -> Vec<Stroke> {
    if depth >= 6 {
        return strokes.to_vec();
    }
    let mut out = Vec::new();
    for s in strokes {
        if let Some((name, px1, py1, px2, py2)) = is_std_comp(s)
            && let Some(def) = store.get(name)
        {
            let parsed = parse_kage(def);
            if !parsed.is_empty()
                && parsed
                    .iter()
                    .any(|c| is_std_comp(c).is_some_and(|(n, ..)| store.get(n).is_some()))
            {
                let mapped: Vec<Stroke> = parsed
                    .iter()
                    .map(|c| transform_stroke_to_box(c, px1, py1, px2, py2))
                    .collect();
                out.extend(flatten_partial_leaves(store, &mapped, depth + 1));
                continue;
            }
        }
        out.push(s.clone());
    }
    out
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
        manifest_glyphs.push(ManifestGlyph {
            gid,
            gn,
            cp,
            vs,
            cps: Vec::new(),
            ivs: Vec::new(),
            aw: None,
            ah: None,
        });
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
            let mut res_params = params;
            res_params.sparse_boost = 0.0;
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
                residual_renderer: StyleRenderer::Mincho(Box::new(
                    MinchoMasterRenderer::new_with_finish(res_params, finish_cfg)?,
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
                residual_renderer: StyleRenderer::Gothic(Box::new(GothicMasterRenderer::new(
                    params,
                ))),
                flat_renderer: StyleRenderer::Gothic(Box::new(GothicMasterRenderer::new(params))),
            })
        }
    }
}

fn synthesize_varc_parts(
    args: &ExportOff5HybridArgs,
    style_cfg: &StyleConfig,
    store: &(dyn GlyphStore + Sync),
    part_box_sources: &[&Vec<Stroke>],
    t0: Instant,
) -> Result<(BTreeMap<String, PartMeta>, PartSynthStats), Box<dyn std::error::Error>> {
    let mut part_meta_map: BTreeMap<String, PartMeta> = BTreeMap::new();
    let mut stats = PartSynthStats {
        parts_written: 0,
        corner_parts: 0,
        part_fallbacks: 0,
        skipped_fb_parts: 0,
        finish_terminals_changed: 0,
        finish_feet_changed: 0,
        finish_crossbar_changed: 0,
    };
    if args.mode != Mode::Hybrid {
        return Ok((part_meta_map, stats));
    }

    eprintln!(
        "[3/4] Collecting & synthesizing shared VARC parts (min_uses={}, corner_min_uses={})...",
        args.min_part_uses, args.corner_min_uses
    );
    let mut part_boxes: BTreeMap<String, Vec<(f64, f64)>> = BTreeMap::new();
    for parsed in part_box_sources {
        for s in *parsed {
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

    let simplify = !args.no_simplify;
    let synthesized: Vec<Option<SynthPart>> = eligible
        .par_iter()
        .enumerate()
        .map(|(p_idx, (name, boxes_orig))| {
            let mut ws: Vec<f64> = boxes_orig.iter().map(|b| b.0).collect();
            let mut hs: Vec<f64> = boxes_orig.iter().map(|b| b.1).collect();
            let mut w_min = ws.iter().copied().fold(f64::INFINITY, f64::min);
            let mut w_max = ws.iter().copied().fold(f64::NEG_INFINITY, f64::max);
            let w_med = median(&mut ws);
            let mut h_min = hs.iter().copied().fold(f64::INFINITY, f64::min);
            let mut h_max = hs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
            let h_med = median(&mut hs);
            if args.axis_min_span > 0.0 {
                if (w_max - w_min) < args.axis_min_span {
                    w_min = w_med;
                    w_max = w_med;
                }
                if (h_max - h_min) < args.axis_min_span {
                    h_min = h_med;
                    h_max = h_med;
                }
            }

            let corner_uses = boxes_orig
                .iter()
                .filter(|&&(w, h)| {
                    norm_axis(w, w_min, w_med, w_max).abs() > 0.35
                        && norm_axis(h, h_min, h_med, h_max).abs() > 0.35
                })
                .count();
            let use_corners = (w_max > w_min)
                && (h_max > h_min)
                && args.corner_min_uses > 0
                && corner_uses >= args.corner_min_uses;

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
                stats.skipped_fb_parts += 1;
                continue;
            }
            serde_json::to_writer(&mut pw, &sp.rec)?;
            pw.write_all(b"\n")?;
            part_meta_map.insert(name, sp.meta);
            stats.part_fallbacks += sp.fallback_parts;
            stats.finish_terminals_changed += sp.finish_terminals;
            stats.finish_feet_changed += sp.finish_feet;
            stats.finish_crossbar_changed += sp.finish_crossbar;
            if sp.used_corners {
                stats.corner_parts += 1;
            }
            stats.parts_written += 1;
        }
    }
    pw.flush()?;
    eprintln!(
        "  wrote {} parts (corner_parts={}, fallback_parts={}, skipped_fb={}, finish=[t={},f={},c={}]) in {:.1}s",
        stats.parts_written,
        stats.corner_parts,
        stats.part_fallbacks,
        stats.skipped_fb_parts,
        stats.finish_terminals_changed,
        stats.finish_feet_changed,
        stats.finish_crossbar_changed,
        t0.elapsed().as_secs_f64()
    );
    Ok((part_meta_map, stats))
}

fn build_varc_refs(
    parsed: &[Stroke],
    store: &(dyn GlyphStore + Sync),
    style_cfg: &StyleConfig,
    part_meta_map: &BTreeMap<String, PartMeta>,
    thin_span: f64,
) -> Option<Vec<VarcRefRecord>> {
    let mut all_strokes = Vec::new();
    let mut comp_ranges = Vec::with_capacity(parsed.len());
    for s in parsed {
        let start = all_strokes.len();
        let sub = expand_strokes(store, std::slice::from_ref(s), 12);
        all_strokes.extend(sub.strokes);
        comp_ranges.push((start, all_strokes.len()));
    }
    let (analyzed, parent_thin) =
        analyze_strokes_with_global_thin(&all_strokes, &style_cfg.flat_cfg);
    let fallback_dens = ((1.0 - parent_thin) / thin_span).clamp(0.0, 1.0) as f32;
    let mut refs = Vec::with_capacity(parsed.len());
    for (s, &(start, end)) in parsed.iter().zip(&comp_ranges) {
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
    Some(refs)
}

#[allow(clippy::too_many_arguments)]
fn try_build_varc_record(
    gid: u32,
    parsed: &[Stroke],
    args: &ExportOff5HybridArgs,
    store: &(dyn GlyphStore + Sync),
    style_cfg: &StyleConfig,
    part_meta_map: &BTreeMap<String, PartMeta>,
    thin_span: f64,
    simplify: bool,
) -> Option<(GlyphVarcRecord, bool)> {
    let mut shared_comps: Vec<&Stroke> = Vec::new();
    let mut residual_raw: Vec<Stroke> = Vec::new();
    for s in parsed {
        if is_std_comp(s).is_some_and(|(n, ..)| part_meta_map.contains_key(n)) {
            shared_comps.push(s);
        } else {
            residual_raw.push(s.clone());
        }
    }
    if shared_comps.is_empty() {
        return None;
    }
    if residual_raw.is_empty() {
        let refs = build_varc_refs(parsed, store, style_cfg, part_meta_map, thin_span)?;
        return Some((
            GlyphVarcRecord {
                gid,
                k: "varc",
                refs,
                res_m: None,
            },
            false,
        ));
    }
    if !args.partial_varc {
        return None;
    }

    let mut all_strokes = Vec::new();
    let mut comp_ranges = Vec::with_capacity(shared_comps.len());
    for s in &shared_comps {
        let start = all_strokes.len();
        let sub = expand_strokes(store, std::slice::from_ref(*s), 12);
        all_strokes.extend(sub.strokes);
        comp_ranges.push((start, all_strokes.len()));
    }
    let shared_stroke_count = all_strokes.len();
    if shared_stroke_count < args.partial_min_shared_strokes {
        return None;
    }
    let res_exp = expand_strokes(store, &residual_raw, 12);
    if res_exp.strokes.is_empty() {
        let owned: Vec<Stroke> = shared_comps.into_iter().cloned().collect();
        let refs = build_varc_refs(&owned, store, style_cfg, part_meta_map, thin_span)?;
        return Some((
            GlyphVarcRecord {
                gid,
                k: "varc",
                refs,
                res_m: None,
            },
            false,
        ));
    }
    let res_start = all_strokes.len();
    all_strokes.extend(res_exp.strokes);

    let (analyzed, parent_thin) =
        analyze_strokes_with_global_thin(&all_strokes, &style_cfg.flat_cfg);
    let fallback_dens = ((1.0 - parent_thin) / thin_span).clamp(0.0, 1.0) as f32;
    let mut refs = Vec::with_capacity(shared_comps.len());
    for (s, &(start, end)) in shared_comps.iter().zip(&comp_ranges) {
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

    let res_strokes = &all_strokes[res_start..];
    let res_specs = [
        VariantMasterSpec {
            strokes: res_strokes,
            weight: 400,
            global_thin_override: Some(parent_thin),
        },
        VariantMasterSpec {
            strokes: res_strokes,
            weight: 300,
            global_thin_override: Some(parent_thin),
        },
        VariantMasterSpec {
            strokes: res_strokes,
            weight: 500,
            global_thin_override: Some(parent_thin),
        },
        VariantMasterSpec {
            strokes: res_strokes,
            weight: 700,
            global_thin_override: Some(parent_thin),
        },
    ];
    let mm = style_cfg
        .residual_renderer
        .render_variant_masters(&res_specs, 0);
    if args.skip_fallback_parts && mm.fallback_parts > 0 {
        return None;
    }
    let res_m = to_synced_cubic_compact(&mm.paths, 0, simplify).ok()?;
    if res_m[0].is_empty() {
        return None;
    }
    Some((
        GlyphVarcRecord {
            gid,
            k: "varc",
            refs,
            res_m: Some(res_m),
        },
        true,
    ))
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

    let part_sources: Vec<&Vec<Stroke>> = rows
        .iter()
        .filter(|r| args.partial_varc || r.is_pure_std)
        .map(|r| &r.parsed)
        .collect();
    let (part_meta_map, ps) = synthesize_varc_parts(args, style_cfg, store, &part_sources, t0)?;

    eprintln!("[4/4] Exporting {} glyphs in parallel...", rows.len());
    let thin_span = (1.0 - style_cfg.density_min_scale).max(1e-6);

    let mut gw = BufWriter::with_capacity(
        8 * 1024 * 1024,
        File::create(args.out_dir.join("glyphs.jsonl"))?,
    );
    let mut varc_count = 0usize;
    let mut partial_varc_count = 0usize;
    let mut flat_count = 0usize;
    let mut err_count = 0usize;

    let chunk_size = 4096usize;
    for chunk in rows.chunks(chunk_size) {
        let lines: Vec<Option<(u8, String)>> = chunk
            .par_iter()
            .map(|row| {
                if args.mode == Mode::Hybrid
                    && (args.partial_varc || row.is_pure_std)
                    && let Some((rec, is_partial)) = try_build_varc_record(
                        row.gid,
                        &row.parsed,
                        args,
                        store,
                        style_cfg,
                        &part_meta_map,
                        thin_span,
                        simplify,
                    )
                {
                    let kind = if is_partial { 2u8 } else { 1u8 };
                    return serde_json::to_string(&rec).ok().map(|s| (kind, s));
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
                    aw_m: None,
                };
                serde_json::to_string(&rec).ok().map(|s| (0u8, s))
            })
            .collect();

        for item in lines {
            match item {
                Some((1, s)) => {
                    gw.write_all(s.as_bytes())?;
                    gw.write_all(b"\n")?;
                    varc_count += 1;
                }
                Some((2, s)) => {
                    gw.write_all(s.as_bytes())?;
                    gw.write_all(b"\n")?;
                    varc_count += 1;
                    partial_varc_count += 1;
                }
                Some((_, s)) => {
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
        "partial_varc": args.partial_varc,
        "partial_min_shared_strokes": args.partial_min_shared_strokes,
        "axis_min_span": args.axis_min_span,
        "keep_flat_verbatim": keep_flat_verbatim,
        "skip_fallback_parts": args.skip_fallback_parts,
        "corner_min_uses": args.corner_min_uses,
        "finish_book": args.finish_book,
        "finish_feet": args.finish_feet,
        "finish_crossbar": args.finish_crossbar,
        "finish_terminals_changed": ps.finish_terminals_changed,
        "finish_feet_changed": ps.finish_feet_changed,
        "finish_crossbar_changed": ps.finish_crossbar_changed,
        "min_part_uses": args.min_part_uses,
        "matched_rows": rows.len(),
        "parts_written": ps.parts_written,
        "corner_parts": ps.corner_parts,
        "part_fallbacks": ps.part_fallbacks,
        "skipped_fb_parts": ps.skipped_fb_parts,
        "varc_glyphs": varc_count,
        "partial_varc_glyphs": partial_varc_count,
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

fn is_varc_eligible_codepoint(cp: u32) -> bool {
    is_cjk_ideograph(cp)
        || (0x2E80..=0x2FDF).contains(&cp)
        || (0x2FF0..=0x2FFF).contains(&cp)
        || ((0x100000..=0x10FFFD).contains(&cp) && !(0x10022A..=0x1002F3).contains(&cp))
}

fn target_is_varc_eligible_cp(t: &GlyphTarget) -> bool {
    if !t.base_cps.is_empty() {
        return t.base_cps.iter().all(|&c| is_varc_eligible_codepoint(c as u32));
    }
    !t.ivs_pairs.is_empty()
        && t.ivs_pairs
            .iter()
            .all(|&(b, _)| is_varc_eligible_codepoint(b as u32))
}

fn run_native_pancjk(
    args: &ExportOff5HybridArgs,
    style_cfg: &StyleConfig,
    t0: Instant,
) -> Result<(), Box<dyn std::error::Error>> {
    let ipamj_path = args
        .ipamj
        .as_ref()
        .ok_or("--ipamj is required for --native-pancjk")?;
    let unicode_data_path = args
        .unicode_data
        .as_ref()
        .ok_or("--unicode-data is required for --native-pancjk")?;

    eprintln!("[1/4] Loading GlyphWiki dump & Pan-CJK catalogs...");
    let mut base_store = load_dump_with_history(&args.gw_dump)?;
    let (ai_match_kinds, ai_frozen) = if let Some(ref cat_path) = args.ai_catalog {
        let ov = overlay_ai_catalog(&mut base_store, cat_path)?;
        eprintln!(
            "  AI catalog: {} applied ({} existing kept, {} deps added)",
            ov.applied_count, ov.skipped_existing, ov.deps_added
        );
        (ov.ai_match_kinds, Some(ov.frozen))
    } else {
        (HashMap::new(), None)
    };
    let overlay_entries = if let Some(ref patches_path) = args.patches {
        let rep = load_kage_overlay(&mut base_store, patches_path)?;
        eprintln!(
            "  applied {} public KAGE patches (skipped {} upstream_changed)",
            rep.applied, rep.skipped_upstream_changed
        );
        rep.entries
    } else {
        Vec::new()
    };
    let jisx0213_overrides = args
        .jisx0213_overrides
        .as_ref()
        .map(|p| jis_pup::load_jisx0213_overrides(p))
        .transpose()?;
    let backward_compat_pup = args
        .backward_compat_pup
        .as_ref()
        .map(|p| jis_pup::load_backward_compat_pup(p))
        .transpose()?;
    let prepared_profile = prepare_active_profile(
        &mut base_store,
        &args.gw_dump,
        args.parts_config.as_deref(),
        args.parts_profile.as_deref(),
        false,
    )?;

    let ipamj_ref = RefFont::load(ipamj_path, "IPAmj")?;
    let acgjm_ref = args
        .acgjm
        .as_ref()
        .map(|p| RefFont::load(p, "acgjm"))
        .transpose()?;
    let ucd_text = fs::read_to_string(unicode_data_path)?;
    let repertoire = parse_unicode_cjk_and_aux(&ucd_text)?;
    let svs_entries = args
        .svs
        .as_ref()
        .map(|p| fs::read_to_string(p).map(|t| parse_cjk_svs(&t)))
        .transpose()?
        .unwrap_or_default();
    let ivd_entries = args
        .ivd
        .as_ref()
        .map(|p| fs::read_to_string(p).map(|t| parse_ivd_sequences(&t)))
        .transpose()?
        .unwrap_or_default();

    eprintln!("[2/4] Planning unified Pan-CJK repertoire (MJ + GJ + EX)...");
    let (mut mj_targets, _mj_unmatched) = targets::collect_mj_targets(&base_store, &ipamj_ref);
    targets::apply_overlay_to_targets(&mut mj_targets, &overlay_entries);
    let mut jp90_subs: Vec<VerticalSubstitution> = if let Some(ref ov) = jisx0213_overrides {
        let (applied, jp90) = jis_pup::apply_jisx0213_overrides_to_mj_targets(&mut mj_targets, ov);
        eprintln!("  MJ: {applied} JIS X 0213 overrides, {} jp90 rules", jp90.len());
        jp90
    } else {
        Vec::new()
    };
    if let Some(ref pup) = backward_compat_pup {
        let applied = jis_pup::apply_mj_backward_compat_pup(&mut mj_targets, pup)?;
        eprintln!("  MJ: {applied} backward-compat mj_pup mappings");
    }

    let mut gj_targets = if let Some(ref acgjm) = acgjm_ref {
        let (mut gt, _gj_unmatched) =
            targets::collect_gj_targets(&base_store, acgjm, &ai_match_kinds);
        if let Some(lim) = args.native_limit {
            gt.truncate(lim);
        }
        targets::apply_overlay_to_targets(&mut gt, &overlay_entries);
        if let Some(ref pup) = backward_compat_pup {
            let (added, missing) =
                jis_pup::append_combining_pup_to_gj_targets(&base_store, &mut gt, pup)?;
            eprintln!("  GJ: +{added} combining_pup glyphs ({missing} missing)");
        }
        gt
    } else {
        Vec::new()
    };

    let (mut ex_targets, summary) = plan_pancjk_volumes(
        &base_store,
        &mut mj_targets,
        gj_targets.len(),
        &repertoire,
        &svs_entries,
        &ivd_entries,
    );
    if let Some(lim) = args.native_limit {
        mj_targets.truncate(lim);
        gj_targets.truncate(lim);
        ex_targets.truncate(lim);
    }
    eprintln!(
        "  plan: MJ={}, GJ={}, EX={}, IVD {}/{}, SVS {}/{} ({:.1}s)",
        mj_targets.len(),
        gj_targets.len(),
        ex_targets.len(),
        summary.ivd_covered,
        summary.ivd_total,
        summary.svs_covered,
        summary.svs_total,
        t0.elapsed().as_secs_f64()
    );

    let store = ProfiledGlyphStore::new(
        &base_store,
        prepared_profile.as_ref().map(|p| &p.profile),
    );
    let jp90_names: HashSet<String> = jp90_subs
        .iter()
        .flat_map(|s| [s.from_glyph.clone(), s.to_glyph.clone()])
        .collect();

    // Unify MJ -> GJ -> EX into a single contiguous glyph table (GID 0 = .notdef).
    let mut seen_cps: HashSet<char> = HashSet::new();
    let mut seen_ivs: HashSet<(char, char)> = HashSet::new();
    let mut used_post_names: HashSet<String> = HashSet::new();
    used_post_names.insert(".notdef".to_string());

    let mut unified: Vec<UnifiedTarget> =
        Vec::with_capacity(mj_targets.len() + gj_targets.len() + ex_targets.len());
    let mut next_gid = 1u32;

    for (face_idx, face_targets) in [mj_targets, gj_targets, ex_targets].into_iter().enumerate() {
        for mut t in face_targets {
            let mut dedup_cps = Vec::with_capacity(t.base_cps.len());
            for ch in t.base_cps {
                if seen_cps.insert(ch) {
                    dedup_cps.push(ch);
                }
            }
            let mut dedup_ivs = Vec::with_capacity(t.ivs_pairs.len());
            for pair in t.ivs_pairs {
                if seen_ivs.insert(pair) {
                    dedup_ivs.push(pair);
                }
            }
            if face_idx > 0
                && dedup_cps.is_empty()
                && dedup_ivs.is_empty()
                && !jp90_names.contains(&t.post_name)
            {
                continue;
            }
            t.base_cps = dedup_cps;
            t.ivs_pairs = dedup_ivs;

            let gid = next_gid;
            if !used_post_names.insert(t.post_name.clone()) {
                let mut cand = format!("{}.{gid}", t.post_name);
                let mut n = 1usize;
                while !used_post_names.insert(cand.clone()) {
                    n += 1;
                    cand = format!("{}.{gid}_{n}", t.post_name);
                }
                t.post_name = cand;
            }
            let use_ai_frozen = t.provenance.starts_with("ai_")
                && ai_frozen
                    .as_ref()
                    .is_some_and(|f| f.get(&t.kage_name).is_some());
            let is_varc_eligible_cp = !use_ai_frozen
                && t.provenance != "combining_pup"
                && target_is_varc_eligible_cp(&t);
            let parsed_for_varc = if args.mode == Mode::Hybrid && is_varc_eligible_cp {
                store.get(&t.kage_name).and_then(|raw| {
                    let mut p = parse_kage(raw);
                    if p.is_empty() {
                        return None;
                    }
                    if args.partial_varc {
                        if args.flatten_leaves {
                            p = flatten_partial_leaves(&store, &p, 0);
                        }
                        p.iter()
                            .any(|s| is_std_comp(s).is_some_and(|(n, ..)| store.get(n).is_some()))
                            .then_some(p)
                    } else {
                        if args.flatten_leaves && is_pure_99_std(&p, &store) {
                            p = flatten_std_leaves(&store, &p, 0);
                        }
                        is_pure_99_std(&p, &store).then_some(p)
                    }
                })
            } else {
                None
            };
            next_gid += 1;
            unified.push(UnifiedTarget {
                gid,
                target: t,
                use_ai_frozen,
                is_varc_eligible_cp,
                parsed_for_varc,
            });
        }
    }
    eprintln!(
        "  unified {} targets (pure_99_std={}, cmap_cps={}, ivs={})",
        unified.len(),
        unified.iter().filter(|u| u.parsed_for_varc.is_some()).count(),
        seen_cps.len(),
        seen_ivs.len()
    );

    let part_sources: Vec<&Vec<Stroke>> = unified
        .iter()
        .filter_map(|u| u.parsed_for_varc.as_ref())
        .collect();
    let (part_meta_map, ps) = synthesize_varc_parts(args, style_cfg, &store, &part_sources, t0)?;

    eprintln!("[4/4] Exporting {} unified glyphs...", unified.len());
    let simplify = !args.no_simplify;
    let thin_span = (1.0 - style_cfg.density_min_scale).max(1e-6);
    let mut gw = BufWriter::with_capacity(
        8 * 1024 * 1024,
        File::create(args.out_dir.join("glyphs.jsonl"))?,
    );
    let mut manifest_glyphs: Vec<ManifestGlyph> = Vec::with_capacity(unified.len() + 256);
    let mut gpos_entries: Vec<GlyphEntry> = Vec::with_capacity(4096);
    let mut rot90_bases: HashMap<char, (String, Vec<BezPath>, bool)> = HashMap::new();
    let mut varc_count = 0usize;
    let mut partial_varc_count = 0usize;
    let mut flat_count = 0usize;
    let mut empty_count = 0usize;

    let synth_rot_set: HashSet<char> = vertical::SYNTH_ROTATE90_VERT_CHARS.iter().copied().collect();

    let chunk_size = 4096usize;
    for chunk in unified.chunks(chunk_size) {
        struct ExportedItem {
            gid: u32,
            gn: String,
            cps: Vec<u32>,
            ivs: Vec<[u32; 2]>,
            aw: u16,
            is_varc: bool,
            is_partial_varc: bool,
            line: Option<String>,
            gpos_entry: Option<GlyphEntry>,
            rot_source: Option<(Vec<char>, Vec<BezPath>, bool)>,
        }

        let items: Vec<ExportedItem> = chunk
            .par_iter()
            .map(|u| {
                let cps_u32: Vec<u32> = u.target.base_cps.iter().map(|&c| c as u32).collect();
                let ivs_u32: Vec<[u32; 2]> = u
                    .target
                    .ivs_pairs
                    .iter()
                    .map(|&(b, v)| [b as u32, v as u32])
                    .collect();

                if args.mode == Mode::Hybrid
                    && u.is_varc_eligible_cp
                    && let Some(ref parsed) = u.parsed_for_varc
                    && let Some((rec, is_partial)) = try_build_varc_record(
                        u.gid,
                        parsed,
                        args,
                        &store,
                        style_cfg,
                        &part_meta_map,
                        thin_span,
                        simplify,
                    )
                    && let Ok(line) = serde_json::to_string(&rec)
                {
                    return ExportedItem {
                        gid: u.gid,
                        gn: u.target.post_name.clone(),
                        cps: cps_u32,
                        ivs: ivs_u32,
                        aw: UPEM as u16,
                        is_varc: true,
                        is_partial_varc: is_partial,
                        line: Some(line),
                        gpos_entry: None,
                        rot_source: None,
                    };
                }

                // Render flat cubic masters (using ai_frozen when applicable)
                let exp = if u.use_ai_frozen
                    && let Some(ref frozen) = ai_frozen
                {
                    let fgs = ProfiledGlyphStore::new(frozen, None);
                    expand_glyph(&fgs, &u.target.kage_name, 12)
                } else {
                    expand_glyph(&store, &u.target.kage_name, 12)
                };
                let mut mm_paths = style_cfg.flat_renderer.render_masters(&exp.strokes).paths;
                let master_advs = latin::adjust_variable_glyph_metrics_for_latin(
                    &u.target,
                    &mut mm_paths,
                    1,
                    UPEM as u16,
                    ASCENDER as i16,
                    args.latin_metrics,
                );
                let aw_def = master_advs[1];
                let aw_m = if master_advs.iter().all(|&a| a == aw_def) {
                    None
                } else {
                    Some([master_advs[1], master_advs[0], master_advs[2], master_advs[3]])
                };

                let want_gpos_entry = u
                    .target
                    .base_cps
                    .iter()
                    .any(|&c| {
                        let cp = c as u32;
                        cp < 0x3400 || (0xE000..=0xF8FF).contains(&cp) || cp >= 0xFB00
                    });
                let gpos_entry = want_gpos_entry.then(|| GlyphEntry {
                    name: u.target.post_name.clone(),
                    path: mm_paths[1].clone(),
                    codepoints: u.target.base_cps.clone(),
                    advance_width: Some(aw_def),
                    advance_height: Some(UPEM as u16),
                    has_overlaps: Some(true),
                });

                let matched_rot: Vec<char> = u
                    .target
                    .base_cps
                    .iter()
                    .copied()
                    .filter(|c| synth_rot_set.contains(c))
                    .collect();
                let rot_source = (!matched_rot.is_empty()).then(|| {
                    let shared_non_vert = u.target.base_cps.iter().any(|&c| (c as u32) <= 0x036F);
                    (matched_rot, mm_paths.clone(), shared_non_vert)
                });

                // Reorder [300, 400, 500, 700] -> [400, 300, 500, 700]
                let reordered = [
                    mm_paths[1].clone(),
                    mm_paths[0].clone(),
                    mm_paths[2].clone(),
                    mm_paths[3].clone(),
                ];
                let line = if reordered[0].elements().is_empty() {
                    None
                } else {
                    to_synced_cubic_compact(&reordered, 0, simplify)
                        .ok()
                        .filter(|m| !m[0].is_empty())
                        .and_then(|m| {
                            serde_json::to_string(&GlyphFlatRecord {
                                gid: u.gid,
                                k: "flat",
                                m,
                                aw_m,
                            })
                            .ok()
                        })
                };
                ExportedItem {
                    gid: u.gid,
                    gn: u.target.post_name.clone(),
                    cps: cps_u32,
                    ivs: ivs_u32,
                    aw: aw_def,
                    is_varc: false,
                    is_partial_varc: false,
                    line,
                    gpos_entry,
                    rot_source,
                }
            })
            .collect();

        for it in items {
            manifest_glyphs.push(ManifestGlyph {
                gid: it.gid,
                gn: it.gn.clone(),
                cp: 0,
                vs: None,
                cps: it.cps,
                ivs: it.ivs,
                aw: Some(it.aw),
                ah: Some(UPEM as u16),
            });
            if let Some(entry) = it.gpos_entry {
                gpos_entries.push(entry);
            }
            if let Some((chars, paths, shared_non_vert)) = it.rot_source {
                for ch in chars {
                    rot90_bases
                        .entry(ch)
                        .or_insert_with(|| (it.gn.clone(), paths.clone(), shared_non_vert));
                }
            }
            if let Some(line) = it.line {
                gw.write_all(line.as_bytes())?;
                gw.write_all(b"\n")?;
                if it.is_varc {
                    varc_count += 1;
                    if it.is_partial_varc {
                        partial_varc_count += 1;
                    }
                } else {
                    flat_count += 1;
                }
            } else {
                empty_count += 1;
            }
        }
    }

    // Vertical alternates (`uXXXX-vert` KAGE + `SYNTH_ROTATE90_VERT_CHARS`).
    let mut vertical_substitutions: Vec<VerticalSubstitution> = Vec::new();
    let mut vert_added = 0usize;
    if !args.no_vertical {
        let mut cp_to_entry: BTreeMap<char, (String, bool)> = BTreeMap::new();
        for ge in &gpos_entries {
            let shared_non_vert = vertical::entry_has_non_vertical_shared_cp(ge);
            for &ch in &ge.codepoints {
                cp_to_entry
                    .entry(ch)
                    .or_insert_with(|| (ge.name.clone(), shared_non_vert));
            }
        }
        let kage_cands: Vec<(char, String, String)> = cp_to_entry
            .iter()
            .filter_map(|(&ch, (base_post, shared_non_vert))| {
                if vertical::is_excluded_uax50_rotated_vert(ch) || *shared_non_vert {
                    return None;
                }
                let kname = format!("u{:04x}-vert", ch as u32);
                store.get(&kname).map(|_| (ch, base_post.clone(), kname))
            })
            .collect();

        let rendered_vert: Vec<(String, Vec<BezPath>)> = kage_cands
            .into_par_iter()
            .filter_map(|(_ch, base_post, kname)| {
                let exp = expand_glyph(&store, &kname, 12);
                if !exp.missing_refs.is_empty() {
                    return None;
                }
                let mm = style_cfg.flat_renderer.render_masters(&exp.strokes);
                let def_path = &mm.paths[1];
                if def_path.elements().is_empty() {
                    return None;
                }
                let bb = def_path.bounding_box();
                if bb.x0 < -25.0 || bb.x1 > 225.0 || bb.y0 < -25.0 || bb.y1 > 225.0 {
                    return None;
                }
                Some((base_post, mm.paths))
            })
            .collect();

        let mut mapped_bases: HashSet<String> = HashSet::new();
        for (base_post, mm_paths) in rendered_vert {
            if !mapped_bases.insert(base_post.clone()) {
                continue;
            }
            let reordered = [
                mm_paths[1].clone(),
                mm_paths[0].clone(),
                mm_paths[2].clone(),
                mm_paths[3].clone(),
            ];
            let Ok(m) = to_synced_cubic_compact(&reordered, 0, simplify) else {
                continue;
            };
            if m[0].is_empty() {
                continue;
            }
            let vert_gn = vertical::allocate_vert_post_name(&base_post, &mut used_post_names);
            let gid = next_gid;
            next_gid += 1;
            let rec = GlyphFlatRecord {
                gid,
                k: "flat",
                m,
                aw_m: None,
            };
            serde_json::to_writer(&mut gw, &rec)?;
            gw.write_all(b"\n")?;
            manifest_glyphs.push(ManifestGlyph {
                gid,
                gn: vert_gn.clone(),
                cp: 0,
                vs: None,
                cps: Vec::new(),
                ivs: Vec::new(),
                aw: Some(UPEM as u16),
                ah: Some(UPEM as u16),
            });
            gpos_entries.push(GlyphEntry {
                name: vert_gn.clone(),
                path: mm_paths[1].clone(),
                codepoints: Vec::new(),
                advance_width: Some(UPEM as u16),
                advance_height: Some(UPEM as u16),
                has_overlaps: Some(true),
            });
            vertical_substitutions.push(VerticalSubstitution {
                from_glyph: base_post,
                to_glyph: vert_gn,
            });
            vert_added += 1;
            flat_count += 1;
        }

        for &ch in vertical::SYNTH_ROTATE90_VERT_CHARS {
            let Some((base_post, base_paths, shared_non_vert)) = rot90_bases.get(&ch) else {
                continue;
            };
            if *shared_non_vert || mapped_bases.contains(base_post) {
                continue;
            }
            let rot: Vec<BezPath> = base_paths
                .iter()
                .map(vertical::rotate_kage_path_90cw)
                .collect();
            if rot[1].elements().is_empty() {
                continue;
            }
            let reordered = [rot[1].clone(), rot[0].clone(), rot[2].clone(), rot[3].clone()];
            let Ok(m) = to_synced_cubic_compact(&reordered, 0, simplify) else {
                continue;
            };
            if m[0].is_empty() {
                continue;
            }
            mapped_bases.insert(base_post.clone());
            let vert_gn = vertical::allocate_vert_post_name(base_post, &mut used_post_names);
            let gid = next_gid;
            next_gid += 1;
            let rec = GlyphFlatRecord {
                gid,
                k: "flat",
                m,
                aw_m: None,
            };
            serde_json::to_writer(&mut gw, &rec)?;
            gw.write_all(b"\n")?;
            manifest_glyphs.push(ManifestGlyph {
                gid,
                gn: vert_gn.clone(),
                cp: 0,
                vs: None,
                cps: Vec::new(),
                ivs: Vec::new(),
                aw: Some(UPEM as u16),
                ah: Some(UPEM as u16),
            });
            gpos_entries.push(GlyphEntry {
                name: vert_gn.clone(),
                path: rot[1].clone(),
                codepoints: Vec::new(),
                advance_width: Some(UPEM as u16),
                advance_height: Some(UPEM as u16),
                has_overlaps: Some(true),
            });
            vertical_substitutions.push(VerticalSubstitution {
                from_glyph: base_post.clone(),
                to_glyph: vert_gn,
            });
            vert_added += 1;
            flat_count += 1;
        }
    }
    gw.flush()?;

    // Filter jp90_subs to glyphs present in the final manifest.
    let final_names: HashSet<&str> = manifest_glyphs.iter().map(|g| g.gn.as_str()).collect();
    jp90_subs.retain(|s| {
        final_names.contains(s.from_glyph.as_str()) && final_names.contains(s.to_glyph.as_str())
    });

    // Generate GPOS spec if enabled.
    let gpos_file = if !args.no_gpos {
        let metrics = FontMetrics {
            units_per_em: UPEM as u16,
            ascender: ASCENDER as i16,
            descender: DESCENT as i16,
            ..Default::default()
        };
        let spec = crate::gpos_gen::collect_gpos_spec(
            &gpos_entries,
            &vertical_substitutions,
            &metrics,
            args.latin_metrics == CliLatinMetrics::Proportional,
        );
        let gjson = gpos_spec_to_json(&spec);
        fs::write(
            args.out_dir.join("gpos.json"),
            serde_json::to_string(&gjson)? + "\n",
        )?;
        Some("gpos.json".to_string())
    } else {
        None
    };

    let (default_en, default_ja) = match args.style {
        Style::Mincho => ("Bunsen KAGE Mincho OFF5", "文選KAGE明朝 OFF5"),
        Style::Gothic => ("Bunsen KAGE Gothic OFF5", "文選KAGEゴシック OFF5"),
    };
    let vert_pairs: Vec<[String; 2]> = vertical_substitutions
        .iter()
        .map(|s| [s.from_glyph.clone(), s.to_glyph.clone()])
        .collect();
    let jp90_pairs: Vec<[String; 2]> = jp90_subs
        .iter()
        .map(|s| [s.from_glyph.clone(), s.to_glyph.clone()])
        .collect();
    let gsub = (!vert_pairs.is_empty() || !jp90_pairs.is_empty()).then_some(ManifestGsub {
        vert: vert_pairs,
        jp90: jp90_pairs,
    });
    let manifest = NativeManifest {
        upem: UPEM,
        ascender: ASCENDER,
        descent: DESCENT,
        style: format!("{:?}", args.style),
        family_en: args.family_en.clone().unwrap_or_else(|| default_en.into()),
        family_ja: args.family_ja.clone().unwrap_or_else(|| default_ja.into()),
        explicit_space: true,
        gsub,
        gpos_file,
        glyphs: manifest_glyphs,
    };
    fs::write(
        args.out_dir.join("manifest.json"),
        serde_json::to_string(&manifest)? + "\n",
    )?;

    let stats = serde_json::json!({
        "style": format!("{:?}", args.style),
        "mode": format!("{:?}", args.mode),
        "native": true,
        "native_pancjk": true,
        "simplify_cubic": simplify,
        "flatten_leaves": args.flatten_leaves,
        "partial_varc": args.partial_varc,
        "partial_min_shared_strokes": args.partial_min_shared_strokes,
        "axis_min_span": args.axis_min_span,
        "skip_fallback_parts": args.skip_fallback_parts,
        "corner_min_uses": args.corner_min_uses,
        "finish_book": args.finish_book,
        "finish_feet": args.finish_feet,
        "finish_crossbar": args.finish_crossbar,
        "finish_terminals_changed": ps.finish_terminals_changed,
        "finish_feet_changed": ps.finish_feet_changed,
        "finish_crossbar_changed": ps.finish_crossbar_changed,
        "min_part_uses": args.min_part_uses,
        "total_glyphs": next_gid,
        "parts_written": ps.parts_written,
        "corner_parts": ps.corner_parts,
        "part_fallbacks": ps.part_fallbacks,
        "skipped_fb_parts": ps.skipped_fb_parts,
        "varc_glyphs": varc_count,
        "partial_varc_glyphs": partial_varc_count,
        "flat_glyphs": flat_count,
        "empty_glyphs": empty_count,
        "vert_glyphs_added": vert_added,
        "jp90_rules": jp90_subs.len(),
        "cmap_codepoints": seen_cps.len(),
        "ivs_pairs": seen_ivs.len(),
        "gpos_entries_analyzed": gpos_entries.len(),
        "elapsed_sec": (t0.elapsed().as_secs_f64() * 100.0).round() / 100.0,
    });
    fs::write(
        args.out_dir.join("stats.json"),
        serde_json::to_string_pretty(&stats)? + "\n",
    )?;
    println!("{stats}");
    Ok(())
}

pub fn run(args: ExportOff5HybridArgs) -> Result<(), Box<dyn std::error::Error>> {
    let t0 = Instant::now();
    fs::create_dir_all(&args.out_dir)?;

    if args.native_pancjk {
        let style_cfg = build_style_config(&args)?;
        return run_native_pancjk(&args, &style_cfg, t0);
    }

    let is_retrofit = args.sources.is_some() || args.gid_map.is_some();
    let is_native =
        args.native_chars.is_some() || args.native_list.is_some() || args.native_cjk_limit.is_some();
    if is_retrofit == is_native {
        return Err(
            "specify either (--sources + --gid-map), --native-pancjk, OR one of (--native-chars, --native-list, --native-cjk-limit)"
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
            explicit_space: false,
            gsub: None,
            gpos_file: None,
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
            native_pancjk: false,
            ipamj: None,
            acgjm: None,
            unicode_data: None,
            svs: None,
            ai_catalog: None,
            jisx0213_overrides: None,
            backward_compat_pup: None,
            latin_metrics: CliLatinMetrics::Proportional,
            no_vertical: false,
            no_gpos: false,
            native_limit: None,
            partial_varc: false,
            partial_min_shared_strokes: 2,
            axis_min_span: 0.0,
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
            residual_renderer: StyleRenderer::Mincho(Box::new(MinchoMasterRenderer::new(
                part_params,
            ))),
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

    #[test]
    fn gpos_json_serialization_and_manifest_gsub_roundtrip() {
        use moji_kage_font::{
            ClassPairPosRule, ClassPairPosTable, GposValue, PairPosAdjustment,
            SinglePosAdjustment,
        };
        let spec = GposSpec {
            halt: vec![SinglePosAdjustment::new("u300c", GposValue::new(-2048, 0, -2048, 0))],
            kern_pairs: vec![PairPosAdjustment::first_only("A", "V", GposValue::x_advance(-200))],
            chws_classes: Some(ClassPairPosTable {
                class1_glyphs: vec![("u300d".into(), 2)],
                class2_glyphs: vec![("u300c".into(), 1)],
                rules: vec![ClassPairPosRule::first_only(2, 1, GposValue::x_advance(-2048))],
            }),
            ..Default::default()
        };
        let val = serde_json::to_value(gpos_spec_to_json(&spec)).unwrap();
        assert_eq!(val["halt"][0]["glyph"], "u300c");
        assert_eq!(val["halt"][0]["value"]["x_placement"], -2048);
        assert_eq!(val["kern_pairs"][0]["first_value"]["x_advance"], -200);
        assert_eq!(val["chws_classes"]["rules"][0]["class1"], 2);
        assert!(val["kern_pairs"][0].get("second_value").is_none());

        let m = NativeManifest {
            upem: UPEM,
            ascender: ASCENDER,
            descent: DESCENT,
            style: "Mincho".into(),
            family_en: "Test".into(),
            family_ja: "試験".into(),
            explicit_space: true,
            gsub: Some(ManifestGsub {
                vert: vec![["u300c".into(), "u300c.vert".into()]],
                jp90: vec![["u5026".into(), "u5026.jp90".into()]],
            }),
            gpos_file: Some("gpos.json".into()),
            glyphs: vec![ManifestGlyph {
                gid: 1,
                gn: "space".into(),
                cp: 0,
                vs: None,
                cps: vec![0x0020],
                ivs: vec![],
                aw: Some(1147),
                ah: Some(4096),
            }],
        };
        let mv = serde_json::to_value(&m).unwrap();
        assert_eq!(mv["explicit_space"], true);
        assert_eq!(mv["gsub"]["vert"][0][1], "u300c.vert");
        assert_eq!(mv["gpos_file"], "gpos.json");
        assert_eq!(mv["glyphs"][0]["aw"], 1147);
    }

    #[test]
    fn transform_stroke_to_box_preserves_expanded_geometry() {
        let mut s = MemoryGlyphStore::new();
        s.insert(
            "child",
            "1:0:0:20:40:180:40$2:0:0:100:20:90:100:40:180",
        );
        s.insert("parent", "99:0:0:10:20:110:180:child");
        let orig = expand_strokes(&s, &parse_kage(s.get("parent").unwrap()), 12).strokes;
        let unpacked: Vec<Stroke> = parse_kage(s.get("child").unwrap())
            .iter()
            .map(|c| transform_stroke_to_box(c, 10.0, 20.0, 110.0, 180.0))
            .collect();
        let got = expand_strokes(&s, &unpacked, 12).strokes;
        assert_eq!(orig.len(), got.len());
        match (&orig[0], &got[0]) {
            (ExpandedStroke::Straight { p1: a1, p2: a2, .. }, ExpandedStroke::Straight { p1: b1, p2: b2, .. }) => {
                assert!((a1.x - b1.x).abs() < 1e-6 && (a1.y - b1.y).abs() < 1e-6);
                assert!((a2.x - b2.x).abs() < 1e-6 && (a2.y - b2.y).abs() < 1e-6);
            }
            _ => panic!("expected Straight"),
        }
        match (&orig[1], &got[1]) {
            (
                ExpandedStroke::QuadCurve { p1: a1, p2: a2, p3: a3, .. },
                ExpandedStroke::QuadCurve { p1: b1, p2: b2, p3: b3, .. },
            ) => {
                assert!((a1.x - b1.x).abs() < 1e-6 && (a1.y - b1.y).abs() < 1e-6);
                assert!((a2.x - b2.x).abs() < 1e-6 && (a2.y - b2.y).abs() < 1e-6);
                assert!((a3.x - b3.x).abs() < 1e-6 && (a3.y - b3.y).abs() < 1e-6);
            }
            _ => panic!("expected QuadCurve"),
        }
    }

    #[test]
    fn partial_varc_and_axis_min_span_export_cleanly() {
        let mut s = synthetic_store();
        // Mixed kanji: shared part_box + unique raw stroke
        s.insert(
            "u4e03",
            "99:0:0:10:10:95:190:part_box$1:0:0:115:100:185:100",
        );
        // Nested kanji with a shared leaf inside a single-use wrapper
        s.insert(
            "wrap_once",
            "99:0:0:0:0:100:200:part_box$1:0:0:120:40:190:40",
        );
        s.insert("u4e04", "99:0:0:10:10:190:190:wrap_once");

        let out = make_temp_dir("partial_varc");
        let mut args = default_args(out.clone(), Mode::Hybrid);
        args.native_chars = Some("一丁七丄".into());
        args.partial_varc = true;
        args.partial_min_shared_strokes = 2;
        args.axis_min_span = 4.0;
        let style_cfg = mincho_style_cfg();
        let (manifest_glyphs, rows) = build_native_catalog(&args, &s, &s, &HashMap::new()).unwrap();
        assert_eq!(manifest_glyphs.len(), 4);
        // Unpack partial leaves on matched rows just like run_native_pancjk
        let unpacked_rows: Vec<MatchedRow> = rows
            .into_iter()
            .map(|mut r| {
                r.parsed = flatten_partial_leaves(&s, &r.parsed, 0);
                r
            })
            .collect();
        let stats = export_with_store(&args, &style_cfg, &s, &unpacked_rows, true, Instant::now()).unwrap();
        assert_eq!(stats["part_fallbacks"], 0);
        assert_eq!(stats["varc_glyphs"], 4);
        assert_eq!(stats["partial_varc_glyphs"], 2);
        let glyphs_txt = fs::read_to_string(out.join("glyphs.jsonl")).unwrap();
        assert!(glyphs_txt.contains("\"res_m\""));
        assert!(is_varc_eligible_codepoint(0x100000));
        assert!(!is_varc_eligible_codepoint(0x1002EE));
        let _ = fs::remove_dir_all(&out);
    }
}

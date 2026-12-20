use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use kurbo::BezPath;
use moji_kage_engine::{
    GothicRenderOptions, RenderOptions, render_gothic_strokes, render_strokes, to_svg_path,
};
use moji_kage_eval::RefFont;
use moji_kage_eval::raster::{
    encode_png_rgba, grayscale_ink_to_rgba, rasterize_kage_path, render_diff_rgba, render_trio_rgba,
};
use moji_kage_format::{
    ComponentLookup, ExpandedStroke, GlyphStore, MemoryGlyphStore, ProfiledGlyphStore,
    ResolvedPartProfile, Stroke, SubstitutionEvent, expand_glyph, load_dump_with_history,
    parse_kage,
};
use serde::Serialize;
use skrifa::GlyphId;

pub(crate) const VIEWER_HTML: &str = include_str!("../../../site/public/fit-gap/index.html");

#[derive(Clone)]
pub enum RenderStyleOptions {
    Mincho(RenderOptions),
    Gothic(GothicRenderOptions),
}

impl RenderStyleOptions {
    pub fn style_str(&self) -> &'static str {
        match self {
            Self::Mincho(_) => "mincho",
            Self::Gothic(_) => "gothic",
        }
    }

    pub fn max_depth(&self) -> usize {
        match self {
            Self::Mincho(o) => o.max_depth,
            Self::Gothic(o) => o.max_depth,
        }
    }

    pub fn rasterize<S: GlyphStore>(
        &self,
        store: &S,
        row: &IndexedRow,
        path: &BezPath,
        size: u32,
    ) -> Vec<u8> {
        if row.match_kind.starts_with("ai_jgj_")
            && let Self::Mincho(opts) = self
            && let Some(ink) =
                moji_kage_eval::audit::catalog_mask(store, &row.kage_name, opts.params, size)
        {
            return ink;
        }
        rasterize_kage_path(path, size)
    }

    pub fn render_strokes(&self, strokes: &[ExpandedStroke]) -> BezPath {
        if strokes.is_empty() {
            return BezPath::new();
        }
        match self {
            Self::Mincho(o) => render_strokes(strokes, o).unwrap_or_default(),
            Self::Gothic(o) => render_gothic_strokes(strokes, o).unwrap_or_default(),
        }
    }
}

pub struct ServeArgs {
    pub audit_dir: PathBuf,
    pub dump: PathBuf,
    pub ipamj: Option<PathBuf>,
    pub acgjm: Option<PathBuf>,
    pub ref_font: Option<PathBuf>,
    pub ai_catalog: Option<PathBuf>,
    pub overlay_kage: Option<PathBuf>,
    pub parts_config: Option<PathBuf>,
    pub parts_profile: Option<String>,
    pub editor_dist: Option<PathBuf>,
    pub render_opts: RenderStyleOptions,
    pub host: String,
    pub port: u16,
}

#[derive(Clone)]
pub(crate) struct IndexedRow {
    pub source_id: u8, // 0 = IPAmj, 1 = acgjm, 2 = NotoSansCJKjp
    pub source: &'static str,
    pub gid: u32,
    pub ref_name: String,
    pub kage_name: String,
    pub match_kind: String,
    pub cp: String,
    pub ch: String,
    pub base_ch: String,
    pub is_pua: bool,
    pub unicode_block: String,
    pub is_ivs: bool,
    pub ref_advance_width: u16,
    pub stroke_count: u16,
    pub ref_count: u16,
    pub missing_ref_count: u16,
    pub truncated_depth: bool,
    pub used_99_stretch: bool,
    pub used_99_opt_stretch: bool,
    pub used_box_transform: bool,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub has_oob_coords: bool,
    pub iou: f64,
    pub soft_iou: f64,
    pub aligned_iou: f64,
    pub best_dx_kage: f64,
    pub best_dy_kage: f64,
    pub best_scale: f64,
    pub chamfer_px: f64,
    pub hausdorff95_px: f64,
    pub ssim: f64,
    pub ink_gen: f64,
    pub ink_ref: f64,
    pub ink_diff: f64,
    pub centroid_dx: f64,
    pub centroid_dy: f64,
    pub bbox_dw: f64,
    pub bbox_dh: f64,
    pub gen_bbox: [f64; 4],
    pub ref_bbox: [f64; 4],
    pub counters_gen_128: u16,
    pub counters_ref_128: u16,
    pub counters_gen_24: u16,
    pub counters_ref_24: u16,
    pub counter_preservation: f64,
    pub gap_cause: String,
    pub naturalness_p0: u16,
    pub naturalness_p1: u16,
    pub naturalness_score: f64,
    // Lowercased fields for fast search
    pub kage_lc: String,
    pub ref_lc: String,
    pub cp_lc: String,
    pub gid_str: String,
}

impl IndexedRow {
    #[inline]
    pub(crate) fn is_clean(&self) -> bool {
        self.missing_ref_count == 0 && self.stroke_count > 0
    }

    #[inline]
    pub(crate) fn is_tier1_clean(&self) -> bool {
        self.is_clean() && !self.truncated_depth && !self.has_oob_coords
    }

    #[inline]
    pub(crate) fn is_ai_gj(&self) -> bool {
        self.source_id == 1 && self.match_kind.starts_with("ai_jgj")
    }

    #[inline]
    pub(crate) fn is_ipamj_kanji(&self) -> bool {
        self.source_id == 0 && (self.match_kind == "post_jmj" || self.match_kind == "ivs_post_jmj")
    }

    #[inline]
    pub(crate) fn is_kanji_block(&self) -> bool {
        matches!(
            self.unicode_block.as_str(),
            "CJK_URO" | "CJK_ExtA" | "CJK_Compat" | "CJK_SIP_TIP"
        )
    }

    #[inline]
    pub(crate) fn is_kana_char_cp(&self) -> bool {
        self.base_ch.chars().next().is_some_and(|ch| {
            let cp = ch as u32;
            (0x3041..=0x3096).contains(&cp)
                || (0x309B..=0x309F).contains(&cp)
                || (0x30A1..=0x30FA).contains(&cp)
                || (0x30FC..=0x30FF).contains(&cp)
                || (0x31F0..=0x31FF).contains(&cp)
        })
    }

    #[inline]
    pub(crate) fn is_fullwidth_adv(&self) -> bool {
        if self.source_id == 2 {
            self.ref_advance_width >= 750
        } else {
            self.ref_advance_width >= 1500
        }
    }

    #[inline]
    pub(crate) fn is_hangul_char_cp(&self) -> bool {
        self.base_ch.chars().next().is_some_and(|ch| {
            let cp = ch as u32;
            (0xAC00..=0xD7A3).contains(&cp)
                || (0x1100..=0x11FF).contains(&cp)
                || (0x3130..=0x318F).contains(&cp)
        })
    }

    #[inline]
    pub(crate) fn is_true_defect(&self) -> bool {
        if self.source_id == 2 && self.is_hangul_char_cp() {
            return false;
        }
        !self.is_clean()
            || self.naturalness_p0 > 0
            || self.gap_cause == "kage_structure"
            || self.counter_preservation < 0.70
            || (self.used_box_transform && self.aligned_iou < 0.60)
            || (self.aligned_iou < 0.40 && self.chamfer_px > 2.5)
    }

    #[inline]
    pub(crate) fn defect_severity(&self) -> f64 {
        let mut s = 0.0;
        if !self.is_clean() {
            s += 100.0;
        }
        s += f64::from(self.naturalness_p0) * 20.0;
        if self.gap_cause == "kage_structure" {
            s += 10.0;
        }
        if self.counter_preservation < 0.70 {
            s += (0.70 - self.counter_preservation) * 15.0;
        }
        if self.used_box_transform && self.aligned_iou < 0.60 {
            s += 6.0;
        }
        s += (1.0 - self.aligned_iou).max(0.0) * 10.0;
        s += self.chamfer_px.clamp(0.0, 12.0) * 0.5;
        s
    }

    pub(crate) fn matches_cohort(&self, cohort: &str) -> bool {
        match cohort {
            "" | "all" => true,
            "true_defects" => self.is_true_defect(),
            "naturalness_p0" => self.naturalness_p0 > 0,
            "counter_collapse" => {
                self.is_clean()
                    && self.counter_preservation < 0.70
                    && !(self.source_id == 2 && self.is_hangul_char_cp())
            }
            "severe_aligned_gap" => {
                self.is_clean()
                    && self.aligned_iou < 0.40
                    && !(self.source_id == 2 && self.is_hangul_char_cp())
            }
            "ipamj_total" => self.source_id == 0,
            "ipamj_kanji_clean" => self.is_ipamj_kanji() && self.is_clean(),
            "acgjm_total" => self.source_id == 1,
            "acgjm_clean" => {
                self.source_id == 1 && self.match_kind == "post_jgj" && self.is_clean()
            }
            "acgjm_ai" => self.is_ai_gj(),
            "acgjm_ai_review" => self.source_id == 1 && self.match_kind == "ai_jgj_review",
            "nonkanji_fullwidth" => {
                self.source_id == 0
                    && !self.is_ipamj_kanji()
                    && self.is_clean()
                    && self.ref_advance_width >= 1500
            }
            "nonkanji_halfwidth" => {
                self.source_id == 0
                    && !self.is_ipamj_kanji()
                    && self.is_clean()
                    && self.ref_advance_width < 1500
            }
            "tier1_overall" => self.is_tier1_clean(),
            "tier1_fullwidth" => {
                self.is_tier1_clean() && self.unicode_block != "ASCII" && self.is_fullwidth_adv()
            }
            "tier1_kanji" => {
                self.is_tier1_clean() && self.is_kanji_block() && self.is_fullwidth_adv()
            }
            "tier1_kana" => {
                self.is_tier1_clean() && self.is_kana_char_cp() && self.is_fullwidth_adv()
            }
            "tier1_high_density" => {
                self.is_tier1_clean() && self.stroke_count >= 13 && self.is_fullwidth_adv()
            }
            "tier1_nonkanji" => {
                self.is_tier1_clean() && !self.is_kanji_block() && !self.is_kana_char_cp()
            }
            "used_99_stretch" => self.used_99_stretch && self.is_clean(),
            "used_99_opt_stretch" => self.used_99_opt_stretch && self.is_clean(),
            "used_box_transform" => self.used_box_transform && self.is_clean(),
            "has_cubic" => self.has_cubic && self.is_clean(),
            "has_vert_sweep" => self.has_vert_sweep && self.is_clean(),
            "has_bend_otsu" => self.has_bend_otsu && self.is_clean(),
            "has_oob_coords" => self.has_oob_coords,
            "is_ivs" => self.is_ivs,
            "kana" => self.unicode_block == "Kana" && self.is_clean(),
            "data_defects" => !self.is_clean(),
            _ => true,
        }
    }

    fn to_list_item(&self) -> GlyphListItem<'_> {
        GlyphListItem {
            source: self.source,
            gid: self.gid,
            ref_name: &self.ref_name,
            kage_name: &self.kage_name,
            match_kind: &self.match_kind,
            cp: &self.cp,
            ch: &self.ch,
            base_ch: &self.base_ch,
            is_pua: self.is_pua,
            unicode_block: &self.unicode_block,
            is_ivs: self.is_ivs,
            ref_advance_width: self.ref_advance_width,
            stroke_count: self.stroke_count,
            missing_ref_count: self.missing_ref_count,
            used_99_stretch: self.used_99_stretch,
            used_box_transform: self.used_box_transform,
            iou: self.iou,
            aligned_iou: self.aligned_iou,
            chamfer_px: self.chamfer_px,
            ink_diff: self.ink_diff,
            counter_preservation: self.counter_preservation,
            gap_cause: &self.gap_cause,
            naturalness_p0: self.naturalness_p0,
            naturalness_p1: self.naturalness_p1,
            naturalness_score: self.naturalness_score,
        }
    }
}

#[derive(Serialize)]
struct GlyphListItem<'a> {
    source: &'a str,
    gid: u32,
    ref_name: &'a str,
    kage_name: &'a str,
    match_kind: &'a str,
    cp: &'a str,
    ch: &'a str,
    base_ch: &'a str,
    is_pua: bool,
    unicode_block: &'a str,
    is_ivs: bool,
    ref_advance_width: u16,
    stroke_count: u16,
    missing_ref_count: u16,
    used_99_stretch: bool,
    used_box_transform: bool,
    iou: f64,
    aligned_iou: f64,
    chamfer_px: f64,
    ink_diff: f64,
    counter_preservation: f64,
    gap_cause: &'a str,
    naturalness_p0: u16,
    naturalness_p1: u16,
    naturalness_score: f64,
}

#[derive(Serialize)]
struct GlyphListResponse<'a> {
    total_filtered: usize,
    page: usize,
    per_page: usize,
    total_pages: usize,
    avg_iou: f64,
    avg_aligned_iou: f64,
    avg_chamfer: f64,
    items: Vec<GlyphListItem<'a>>,
}

#[derive(Serialize)]
pub(crate) struct DirectRefItem {
    pub name: String,
    pub found: bool,
    pub kage: Option<String>,
}

#[derive(Serialize)]
struct GlyphDetailResponse<'a> {
    source: &'a str,
    gid: u32,
    ref_name: &'a str,
    kage_name: &'a str,
    match_kind: &'a str,
    cp: &'a str,
    ch: &'a str,
    base_ch: &'a str,
    is_pua: bool,
    unicode_block: &'a str,
    is_ivs: bool,
    ref_advance_width: u16,
    stroke_count: u16,
    expanded_stroke_count: usize,
    ref_count: u16,
    missing_ref_count: u16,
    truncated_depth: bool,
    used_99_stretch: bool,
    used_99_opt_stretch: bool,
    used_box_transform: bool,
    has_quad: bool,
    has_bend_otsu: bool,
    has_cubic: bool,
    has_vert_sweep: bool,
    has_oob_coords: bool,
    iou: f64,
    soft_iou: f64,
    aligned_iou: f64,
    best_dx_kage: f64,
    best_dy_kage: f64,
    best_scale: f64,
    chamfer_px: f64,
    hausdorff95_px: f64,
    ssim: f64,
    ink_gen: f64,
    ink_ref: f64,
    ink_diff: f64,
    centroid_dx: f64,
    centroid_dy: f64,
    bbox_dw: f64,
    bbox_dh: f64,
    gen_bbox: [f64; 4],
    ref_bbox: [f64; 4],
    counters_gen_128: u16,
    counters_ref_128: u16,
    counters_gen_24: u16,
    counters_ref_24: u16,
    counter_preservation: f64,
    gap_cause: &'a str,
    naturalness_p0: u16,
    naturalness_p1: u16,
    naturalness_score: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    review_iou: Option<f64>,
    raw_kage: Option<String>,
    gen_svg_d: String,
    ref_svg_d: String,
    missing_refs: Vec<String>,
    direct_refs: Vec<DirectRefItem>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    nested_refs: BTreeMap<String, String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    active_profile: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    available_profiles: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    substitutions: Vec<SubstitutionEvent>,
}

#[derive(Serialize)]
pub(crate) struct CohortHistograms {
    pub count: usize,
    pub iou_bins: Vec<usize>,
    pub chamfer_bins: Vec<usize>,
    pub cause_counts: BTreeMap<String, usize>,
}

#[derive(Serialize)]
pub(crate) struct NamedCount {
    pub name: String,
    pub count: usize,
}

#[derive(Serialize)]
pub(crate) struct MetaPayload {
    pub style: String,
    pub total_rows: usize,
    pub summary: serde_json::Value,
    pub coverage: serde_json::Value,
    pub histograms: BTreeMap<String, CohortHistograms>,
    pub blocks: Vec<NamedCount>,
    pub causes: Vec<NamedCount>,
}

pub(crate) fn row_store<'a>(
    store: &'a MemoryGlyphStore,
    overlay: Option<&'a crate::ai_catalog::AiCatalogOverlay>,
    row: &IndexedRow,
) -> &'a MemoryGlyphStore {
    if let Some(overlay) = overlay
        && overlay.ai_match_kinds.contains_key(&row.kage_name)
    {
        &overlay.frozen
    } else {
        store
    }
}

pub(crate) fn row_profiled_store<'a>(
    store: &'a MemoryGlyphStore,
    overlay: Option<&'a crate::ai_catalog::AiCatalogOverlay>,
    row: &IndexedRow,
    active_profile: Option<&'a ResolvedPartProfile>,
) -> ProfiledGlyphStore<'a, MemoryGlyphStore> {
    if let Some(overlay) = overlay
        && overlay.ai_match_kinds.contains_key(&row.kage_name)
    {
        ProfiledGlyphStore::new(&overlay.frozen, None)
    } else {
        ProfiledGlyphStore::new(store, active_profile)
    }
}

struct ServerState {
    overlay: Option<crate::ai_catalog::AiCatalogOverlay>,
    store: MemoryGlyphStore,
    parts_profiles: BTreeMap<String, ResolvedPartProfile>,
    default_parts_profile: Option<String>,
    ipamj: Option<RefFont>,
    acgjm: Option<RefFont>,
    ref_font: Option<RefFont>,
    editor_root: Option<PathBuf>,
    render_opts: RenderStyleOptions,
    rows: Vec<IndexedRow>,
    by_key: HashMap<(u8, u32), usize>,
    meta_json: String,
}

impl ServerState {
    fn resolve_request_profile(
        &self,
        params: &HashMap<String, String>,
    ) -> Result<Option<&ResolvedPartProfile>, String> {
        let Some(req) = params.get("profile").map(|s| s.trim()) else {
            return Ok(self
                .default_parts_profile
                .as_deref()
                .and_then(|name| self.parts_profiles.get(name)));
        };
        if req.is_empty() || req.eq_ignore_ascii_case("none") || req.eq_ignore_ascii_case("raw") {
            return Ok(None);
        }
        self.parts_profiles
            .get(req)
            .map(Some)
            .ok_or_else(|| format!("unknown parts profile '{req}'"))
    }
}

fn is_pua_char(c: char) -> bool {
    let u = c as u32;
    (0xE000..=0xF8FF).contains(&u) || (0xF0000..=0x10_FFFF).contains(&u)
}

pub fn decode_cp_str(cp: &str) -> (String, String, bool) {
    let mut chars = Vec::new();
    for part in cp.split('_') {
        let trimmed = part.trim();
        let hex = trimmed
            .strip_prefix("U+")
            .or_else(|| trimmed.strip_prefix("u+"));
        if let Some(h) = hex
            && let Ok(code) = u32::from_str_radix(h, 16)
            && let Some(c) = char::from_u32(code)
        {
            chars.push(c);
        }
    }
    if chars.is_empty() {
        return (String::new(), String::new(), true);
    }
    let first = chars[0];
    let pua = is_pua_char(first);
    let base_ch = first.to_string();
    let ch: String = chars.into_iter().collect();
    (ch, base_ch, pua)
}

fn parse_bool01(s: &str) -> bool {
    s == "1" || s.eq_ignore_ascii_case("true")
}

fn parse_f64_or(s: &str, default: f64) -> f64 {
    s.parse::<f64>()
        .ok()
        .filter(|v| v.is_finite())
        .unwrap_or(default)
}

pub(crate) fn load_results_tsv(path: &Path) -> Result<Vec<IndexedRow>, Box<dyn std::error::Error>> {
    let file = File::open(path)?;
    let reader = BufReader::new(file);
    let mut rows = Vec::with_capacity(68_000);
    for (line_idx, line_res) in reader.lines().enumerate() {
        let line = line_res?;
        if line_idx == 0 && line.starts_with("source\t") {
            continue;
        }
        if line.trim().is_empty() {
            continue;
        }
        let cols: Vec<&str> = line.split('\t').collect();
        if cols.len() < 51 {
            continue;
        }
        let (source_id, source) = match cols[0] {
            "acgjm" => (1, "acgjm"),
            "NotoSansCJKjp" => (2, "NotoSansCJKjp"),
            _ => (0, "IPAmj"),
        };
        let gid = cols[1].parse::<u32>()?;
        let cp = cols[5].to_string();
        let (ch, base_ch, is_pua) = decode_cp_str(&cp);
        let ref_name = cols[2].to_string();
        let kage_name = cols[3].to_string();
        let ref_lc = ref_name.to_ascii_lowercase();
        let kage_lc = kage_name.to_ascii_lowercase();
        let cp_lc = cp.to_ascii_lowercase();
        let gid_str = cols[1].to_string();

        rows.push(IndexedRow {
            source_id,
            source,
            gid,
            ref_name,
            kage_name,
            match_kind: cols[4].to_string(),
            cp,
            ch,
            base_ch,
            is_pua,
            unicode_block: cols[6].to_string(),
            is_ivs: parse_bool01(cols[7]),
            ref_advance_width: cols[8].parse::<u16>().unwrap_or(0),
            stroke_count: cols[9].parse::<u16>().unwrap_or(0),
            ref_count: cols[10].parse::<u16>().unwrap_or(0),
            missing_ref_count: cols[11].parse::<u16>().unwrap_or(0),
            truncated_depth: parse_bool01(cols[12]),
            used_99_stretch: parse_bool01(cols[13]),
            used_99_opt_stretch: parse_bool01(cols[14]),
            used_box_transform: parse_bool01(cols[15]),
            has_quad: parse_bool01(cols[16]),
            has_bend_otsu: parse_bool01(cols[17]),
            has_cubic: parse_bool01(cols[18]),
            has_vert_sweep: parse_bool01(cols[19]),
            has_oob_coords: parse_bool01(cols[20]),
            iou: parse_f64_or(cols[21], 0.0),
            soft_iou: parse_f64_or(cols[22], 0.0),
            aligned_iou: parse_f64_or(cols[23], 0.0),
            best_dx_kage: parse_f64_or(cols[24], 0.0),
            best_dy_kage: parse_f64_or(cols[25], 0.0),
            best_scale: parse_f64_or(cols[26], 1.0),
            chamfer_px: parse_f64_or(cols[27], 0.0),
            hausdorff95_px: parse_f64_or(cols[28], 0.0),
            ssim: parse_f64_or(cols[29], 0.0),
            ink_gen: parse_f64_or(cols[30], 0.0),
            ink_ref: parse_f64_or(cols[31], 0.0),
            ink_diff: parse_f64_or(cols[32], 0.0),
            centroid_dx: parse_f64_or(cols[33], 0.0),
            centroid_dy: parse_f64_or(cols[34], 0.0),
            bbox_dw: parse_f64_or(cols[35], 0.0),
            bbox_dh: parse_f64_or(cols[36], 0.0),
            gen_bbox: [
                parse_f64_or(cols[37], 0.0),
                parse_f64_or(cols[38], 0.0),
                parse_f64_or(cols[39], 0.0),
                parse_f64_or(cols[40], 0.0),
            ],
            ref_bbox: [
                parse_f64_or(cols[41], 0.0),
                parse_f64_or(cols[42], 0.0),
                parse_f64_or(cols[43], 0.0),
                parse_f64_or(cols[44], 0.0),
            ],
            counters_gen_128: cols[45].parse::<u16>().unwrap_or(0),
            counters_ref_128: cols[46].parse::<u16>().unwrap_or(0),
            counters_gen_24: cols[47].parse::<u16>().unwrap_or(0),
            counters_ref_24: cols[48].parse::<u16>().unwrap_or(0),
            counter_preservation: parse_f64_or(cols[49], 1.0),
            gap_cause: cols[50].trim().to_string(),
            naturalness_p0: cols
                .get(51)
                .and_then(|s| s.trim().parse::<u16>().ok())
                .unwrap_or(0),
            naturalness_p1: cols
                .get(52)
                .and_then(|s| s.trim().parse::<u16>().ok())
                .unwrap_or(0),
            naturalness_score: cols
                .get(53)
                .map(|s| parse_f64_or(s.trim(), 1.0))
                .unwrap_or(1.0),
            kage_lc,
            ref_lc,
            cp_lc,
            gid_str,
        });
    }
    Ok(rows)
}

pub(crate) fn load_optional_json(path: &Path) -> serde_json::Value {
    fs::read_to_string(path)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or(serde_json::Value::Null)
}

pub(crate) fn build_meta_payload(
    audit_dir: &Path,
    rows: &[IndexedRow],
    style: &str,
) -> MetaPayload {
    let cohort_keys: &[&str] = if style == "gothic" {
        &[
            "all",
            "true_defects",
            "naturalness_p0",
            "counter_collapse",
            "severe_aligned_gap",
            "tier1_overall",
            "tier1_fullwidth",
            "tier1_kanji",
            "tier1_kana",
            "tier1_high_density",
            "tier1_nonkanji",
            "used_99_stretch",
            "used_box_transform",
            "kana",
            "data_defects",
        ]
    } else {
        &[
            "all",
            "true_defects",
            "naturalness_p0",
            "counter_collapse",
            "severe_aligned_gap",
            "ipamj_total",
            "ipamj_kanji_clean",
            "acgjm_total",
            "acgjm_clean",
            "acgjm_ai",
            "acgjm_ai_review",
            "nonkanji_fullwidth",
            "nonkanji_halfwidth",
            "used_99_stretch",
            "used_box_transform",
            "kana",
            "data_defects",
        ]
    };

    let mut histograms = BTreeMap::new();
    for &key in cohort_keys {
        let mut iou_bins = vec![0usize; 20];
        let mut chamfer_bins = vec![0usize; 20];
        let mut cause_counts: BTreeMap<String, usize> = BTreeMap::new();
        let mut count = 0usize;

        for r in rows {
            if !r.matches_cohort(key) {
                continue;
            }
            count += 1;
            let ib = ((r.iou * 20.0).floor() as isize).clamp(0, 19) as usize;
            iou_bins[ib] += 1;
            let cb = ((r.chamfer_px / 0.3).floor() as isize).clamp(0, 19) as usize;
            chamfer_bins[cb] += 1;
            *cause_counts.entry(r.gap_cause.clone()).or_insert(0) += 1;
        }
        histograms.insert(
            key.to_string(),
            CohortHistograms {
                count,
                iou_bins,
                chamfer_bins,
                cause_counts,
            },
        );
    }

    let mut block_map: HashMap<String, usize> = HashMap::new();
    let mut cause_map: HashMap<String, usize> = HashMap::new();
    for r in rows {
        *block_map.entry(r.unicode_block.clone()).or_insert(0) += 1;
        *cause_map.entry(r.gap_cause.clone()).or_insert(0) += 1;
    }

    let mut blocks: Vec<NamedCount> = block_map
        .into_iter()
        .map(|(name, count)| NamedCount { name, count })
        .collect();
    blocks.sort_by(|a, b| b.count.cmp(&a.count).then_with(|| a.name.cmp(&b.name)));

    let mut causes: Vec<NamedCount> = cause_map
        .into_iter()
        .map(|(name, count)| NamedCount { name, count })
        .collect();
    causes.sort_by(|a, b| b.count.cmp(&a.count).then_with(|| a.name.cmp(&b.name)));

    MetaPayload {
        style: style.to_string(),
        total_rows: rows.len(),
        summary: load_optional_json(&audit_dir.join("summary.json")),
        coverage: load_optional_json(&audit_dir.join("coverage.json")),
        histograms,
        blocks,
        causes,
    }
}

fn build_meta_json(
    audit_dir: &Path,
    rows: &[IndexedRow],
    style: &str,
) -> Result<String, serde_json::Error> {
    let payload = build_meta_payload(audit_dir, rows, style);
    serde_json::to_string(&payload)
}

pub fn percent_decode(s: &str) -> String {
    let bytes = s.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        match bytes[i] {
            b'+' => {
                out.push(b' ');
                i += 1;
            }
            b'%' if i + 2 < bytes.len() => {
                if let (Some(hi), Some(lo)) = (hex_val(bytes[i + 1]), hex_val(bytes[i + 2])) {
                    out.push((hi << 4) | lo);
                    i += 3;
                } else {
                    out.push(b'%');
                    i += 1;
                }
            }
            b => {
                out.push(b);
                i += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn hex_val(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

pub fn parse_query_params(query: &str) -> HashMap<String, String> {
    let mut map = HashMap::new();
    for pair in query.split('&') {
        if pair.is_empty() {
            continue;
        }
        let (k, v) = match pair.split_once('=') {
            Some((k, v)) => (percent_decode(k), percent_decode(v)),
            None => (percent_decode(pair), String::new()),
        };
        map.insert(k, v);
    }
    map
}

fn source_from_segment(seg: &str) -> Option<u8> {
    if seg.eq_ignore_ascii_case("ipamj") {
        Some(0)
    } else if seg.eq_ignore_ascii_case("acgjm") {
        Some(1)
    } else if seg.eq_ignore_ascii_case("notosanscjkjp") || seg.eq_ignore_ascii_case("noto") {
        Some(2)
    } else {
        None
    }
}

fn render_gen_and_ref_paths(
    state: &ServerState,
    row: &IndexedRow,
    active_profile: Option<&ResolvedPartProfile>,
) -> (BezPath, BezPath, Vec<String>, usize, Vec<SubstitutionEvent>) {
    let base_store = row_store(&state.store, state.overlay.as_ref(), row);
    let profiled = ProfiledGlyphStore::new(base_store, active_profile);
    let exp = expand_glyph(&profiled, &row.kage_name, state.render_opts.max_depth());
    let expanded_count = exp.strokes.len();
    let gen_path = state.render_opts.render_strokes(&exp.strokes);
    let ref_font = match row.source_id {
        0 => state.ipamj.as_ref(),
        1 => state.acgjm.as_ref(),
        2 => state.ref_font.as_ref(),
        _ => None,
    };
    let ref_path = ref_font
        .and_then(|rf| rf.extract_kage_outline(GlyphId::new(row.gid)).ok())
        .unwrap_or_default();
    (
        gen_path,
        ref_path,
        exp.missing_refs,
        expanded_count,
        exp.substitutions,
    )
}

pub(crate) fn collect_direct_refs(
    store: &dyn GlyphStore,
    raw_kage: Option<&str>,
) -> Vec<DirectRefItem> {
    let Some(kage) = raw_kage else {
        return Vec::new();
    };
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for st in parse_kage(kage) {
        if let Stroke::ComponentRef { name, .. } = st
            && seen.insert(name.clone())
        {
            let sub = match store.resolve_component(&name) {
                ComponentLookup::Direct { kage, .. }
                | ComponentLookup::Substituted { kage, .. } => Some(kage.to_string()),
                ComponentLookup::MissingSubstitutionTarget { .. } | ComponentLookup::Missing => {
                    None
                }
            };
            out.push(DirectRefItem {
                name,
                found: sub.is_some(),
                kage: sub,
            });
            if out.len() >= 16 {
                break;
            }
        }
    }
    out
}

pub(crate) fn collect_nested_refs(
    store: &dyn GlyphStore,
    direct_refs: &[DirectRefItem],
    max_depth: usize,
) -> BTreeMap<String, String> {
    if max_depth <= 1 || direct_refs.is_empty() {
        return BTreeMap::new();
    }
    let direct_names: HashSet<&str> = direct_refs.iter().map(|r| r.name.as_str()).collect();
    let mut visited: HashSet<String> = direct_refs.iter().map(|r| r.name.clone()).collect();
    let mut queue: VecDeque<(String, usize)> = VecDeque::new();
    for rf in direct_refs {
        if rf.found
            && let Some(ref kage) = rf.kage
        {
            queue.push_back((kage.clone(), 1));
        }
    }

    let mut nested = BTreeMap::new();
    while let Some((kage, depth)) = queue.pop_front() {
        if depth >= max_depth {
            continue;
        }
        for st in parse_kage(&kage) {
            if let Stroke::ComponentRef { name, .. } = st {
                if !visited.insert(name.clone()) || direct_names.contains(name.as_str()) {
                    continue;
                }
                let sub = match store.resolve_component(&name) {
                    ComponentLookup::Direct { kage, .. }
                    | ComponentLookup::Substituted { kage, .. } => Some(kage),
                    ComponentLookup::MissingSubstitutionTarget { .. }
                    | ComponentLookup::Missing => None,
                };
                if let Some(sub) = sub {
                    let sub_str = sub.to_string();
                    nested.insert(name, sub_str.clone());
                    queue.push_back((sub_str, depth + 1));
                }
            }
        }
    }
    nested
}

fn handle_glyphs_query(state: &ServerState, params: &HashMap<String, String>) -> (u16, String) {
    let source_f = params.get("source").map(String::as_str).unwrap_or("all");
    let cohort_f = params.get("cohort").map(String::as_str).unwrap_or("all");
    let cause_f = params.get("cause").map(String::as_str).unwrap_or("all");
    let block_f = params.get("block").map(String::as_str).unwrap_or("all");
    let q_raw = params.get("q").map(|s| s.trim()).unwrap_or("");
    let q_lc = q_raw.to_ascii_lowercase();
    let min_iou = params
        .get("min_iou")
        .and_then(|s| s.parse::<f64>().ok())
        .filter(|v| v.is_finite());
    let max_iou = params
        .get("max_iou")
        .and_then(|s| s.parse::<f64>().ok())
        .filter(|v| v.is_finite());
    let min_cham = params
        .get("min_chamfer")
        .and_then(|s| s.parse::<f64>().ok())
        .filter(|v| v.is_finite());
    let max_cham = params
        .get("max_chamfer")
        .and_then(|s| s.parse::<f64>().ok())
        .filter(|v| v.is_finite());
    let sort_mode = params.get("sort").map(String::as_str).unwrap_or("iou_asc");
    let per_page = params
        .get("per_page")
        .and_then(|s| s.parse::<usize>().ok())
        .unwrap_or(48)
        .clamp(12, 120);
    let page_req = params
        .get("page")
        .and_then(|s| s.parse::<usize>().ok())
        .unwrap_or(1)
        .max(1);

    let mut matched: Vec<(u8, usize)> = Vec::new();
    let mut sum_iou = 0.0_f64;
    let mut sum_aln = 0.0_f64;
    let mut sum_cham = 0.0_f64;

    for (idx, r) in state.rows.iter().enumerate() {
        match source_f {
            "IPAmj" if r.source_id != 0 => continue,
            "acgjm" if r.source_id != 1 => continue,
            "acgjm_gw" if r.source_id != 1 || r.is_ai_gj() => continue,
            "acgjm_ai" if !r.is_ai_gj() => continue,
            "NotoSansCJKjp" if r.source_id != 2 => continue,
            "jp_j" if r.source_id != 2 || r.match_kind != "jp_j" => continue,
            "jp_base" if r.source_id != 2 || r.match_kind != "jp_base" => continue,
            "ivs" if r.source_id != 2 || r.match_kind != "ivs" => continue,
            _ => {}
        }
        if !r.matches_cohort(cohort_f) {
            continue;
        }
        if cause_f != "all" && !cause_f.is_empty() && r.gap_cause != cause_f {
            continue;
        }
        if block_f != "all" && !block_f.is_empty() && r.unicode_block != block_f {
            continue;
        }
        if let Some(lo) = min_iou
            && r.iou < lo
        {
            continue;
        }
        if let Some(hi) = max_iou
            && r.iou > hi
        {
            continue;
        }
        if let Some(lo) = min_cham
            && r.chamfer_px < lo
        {
            continue;
        }
        if let Some(hi) = max_cham
            && r.chamfer_px > hi
        {
            continue;
        }

        let priority = if q_raw.is_empty() {
            1
        } else {
            let exact = (!r.is_pua && (r.ch == q_raw || r.base_ch == q_raw))
                || r.kage_lc == q_lc
                || r.ref_lc == q_lc
                || r.cp_lc == q_lc
                || r.gid_str == q_lc;
            if exact {
                0
            } else {
                let sub = (!r.is_pua && (r.ch.contains(q_raw) || r.base_ch.contains(q_raw)))
                    || r.kage_lc.contains(&q_lc)
                    || r.ref_lc.contains(&q_lc)
                    || r.cp_lc.contains(&q_lc)
                    || r.gid_str.contains(&q_lc);
                if sub { 1 } else { continue }
            }
        };

        sum_iou += r.iou;
        sum_aln += r.aligned_iou;
        sum_cham += r.chamfer_px;
        matched.push((priority, idx));
    }

    let rows = &state.rows;
    matched.sort_by(|&(pa, ia), &(pb, ib)| {
        pa.cmp(&pb).then_with(|| {
            let a = &rows[ia];
            let b = &rows[ib];
            let ord = match sort_mode {
                "iou_desc" => b.iou.total_cmp(&a.iou),
                "aligned_asc" => a.aligned_iou.total_cmp(&b.aligned_iou),
                "aligned_desc" => b.aligned_iou.total_cmp(&a.aligned_iou),
                "gap_desc" => (b.aligned_iou - b.iou).total_cmp(&(a.aligned_iou - a.iou)),
                "chamfer_desc" => b.chamfer_px.total_cmp(&a.chamfer_px),
                "chamfer_asc" => a.chamfer_px.total_cmp(&b.chamfer_px),
                "ink_abs_desc" => b.ink_diff.abs().total_cmp(&a.ink_diff.abs()),
                "p0_desc" => b
                    .naturalness_p0
                    .cmp(&a.naturalness_p0)
                    .then_with(|| a.naturalness_score.total_cmp(&b.naturalness_score))
                    .then_with(|| a.aligned_iou.total_cmp(&b.aligned_iou)),
                "defect_desc" => b
                    .defect_severity()
                    .total_cmp(&a.defect_severity())
                    .then_with(|| a.aligned_iou.total_cmp(&b.aligned_iou)),
                "ctrs_asc" => a.counter_preservation.total_cmp(&b.counter_preservation),
                "strokes_desc" => b.stroke_count.cmp(&a.stroke_count),
                "gid_asc" => a
                    .source_id
                    .cmp(&b.source_id)
                    .then_with(|| a.gid.cmp(&b.gid)),
                _ => a.iou.total_cmp(&b.iou),
            };
            ord.then_with(|| a.source_id.cmp(&b.source_id))
                .then_with(|| a.gid.cmp(&b.gid))
        })
    });

    let total_filtered = matched.len();
    let total_pages = if total_filtered == 0 {
        1
    } else {
        total_filtered.div_ceil(per_page)
    };
    let page = page_req.min(total_pages);
    let start = (page - 1) * per_page;
    let end = (start + per_page).min(total_filtered);

    let items: Vec<GlyphListItem<'_>> = matched[start..end]
        .iter()
        .map(|&(_, idx)| rows[idx].to_list_item())
        .collect();

    let (avg_iou, avg_aligned_iou, avg_chamfer) = if total_filtered > 0 {
        let nf = total_filtered as f64;
        (sum_iou / nf, sum_aln / nf, sum_cham / nf)
    } else {
        (0.0, 0.0, 0.0)
    };

    let resp = GlyphListResponse {
        total_filtered,
        page,
        per_page,
        total_pages,
        avg_iou,
        avg_aligned_iou,
        avg_chamfer,
        items,
    };
    match serde_json::to_string(&resp) {
        Ok(body) => (200, body),
        Err(e) => (500, format!(r#"{{"error":"{}"}}"#, e)),
    }
}

fn handle_glyph_detail(
    state: &ServerState,
    source_seg: &str,
    gid_seg: &str,
    params: &HashMap<String, String>,
) -> (u16, String) {
    let Some(src_id) = source_from_segment(source_seg) else {
        return (404, r#"{"error":"unknown source"}"#.to_string());
    };
    let Ok(gid) = gid_seg.parse::<u32>() else {
        return (404, r#"{"error":"invalid gid"}"#.to_string());
    };
    let Some(&idx) = state.by_key.get(&(src_id, gid)) else {
        return (404, r#"{"error":"glyph not found"}"#.to_string());
    };
    let r = &state.rows[idx];
    let active_profile = match state.resolve_request_profile(params) {
        Ok(p) => p,
        Err(msg) => {
            return (400, serde_json::json!({ "error": msg }).to_string());
        }
    };

    let (gen_path, ref_path, missing_refs, expanded_stroke_count, substitutions) =
        render_gen_and_ref_paths(state, r, active_profile);
    let profiled = row_profiled_store(&state.store, state.overlay.as_ref(), r, active_profile);
    let raw_kage = profiled.get(&r.kage_name).map(str::to_string);
    let direct_refs = collect_direct_refs(&profiled, raw_kage.as_deref());
    let nested_refs = collect_nested_refs(&profiled, &direct_refs, state.render_opts.max_depth());

    let resp = GlyphDetailResponse {
        source: r.source,
        gid: r.gid,
        ref_name: &r.ref_name,
        kage_name: &r.kage_name,
        match_kind: &r.match_kind,
        cp: &r.cp,
        ch: &r.ch,
        base_ch: &r.base_ch,
        is_pua: r.is_pua,
        unicode_block: &r.unicode_block,
        is_ivs: r.is_ivs,
        ref_advance_width: r.ref_advance_width,
        stroke_count: r.stroke_count,
        expanded_stroke_count,
        ref_count: r.ref_count,
        missing_ref_count: r.missing_ref_count,
        truncated_depth: r.truncated_depth,
        used_99_stretch: r.used_99_stretch,
        used_99_opt_stretch: r.used_99_opt_stretch,
        used_box_transform: r.used_box_transform,
        has_quad: r.has_quad,
        has_bend_otsu: r.has_bend_otsu,
        has_cubic: r.has_cubic,
        has_vert_sweep: r.has_vert_sweep,
        has_oob_coords: r.has_oob_coords,
        iou: r.iou,
        soft_iou: r.soft_iou,
        aligned_iou: r.aligned_iou,
        best_dx_kage: r.best_dx_kage,
        best_dy_kage: r.best_dy_kage,
        best_scale: r.best_scale,
        chamfer_px: r.chamfer_px,
        hausdorff95_px: r.hausdorff95_px,
        ssim: r.ssim,
        ink_gen: r.ink_gen,
        ink_ref: r.ink_ref,
        ink_diff: r.ink_diff,
        centroid_dx: r.centroid_dx,
        centroid_dy: r.centroid_dy,
        bbox_dw: r.bbox_dw,
        bbox_dh: r.bbox_dh,
        gen_bbox: r.gen_bbox,
        ref_bbox: r.ref_bbox,
        counters_gen_128: r.counters_gen_128,
        counters_ref_128: r.counters_ref_128,
        counters_gen_24: r.counters_gen_24,
        counters_ref_24: r.counters_ref_24,
        counter_preservation: r.counter_preservation,
        gap_cause: &r.gap_cause,
        naturalness_p0: r.naturalness_p0,
        naturalness_p1: r.naturalness_p1,
        naturalness_score: r.naturalness_score,
        review_iou: state
            .overlay
            .as_ref()
            .and_then(|ov| ov.review_ious.get(&r.kage_name).copied()),
        raw_kage,
        gen_svg_d: to_svg_path(&gen_path),
        ref_svg_d: to_svg_path(&ref_path),
        missing_refs,
        direct_refs,
        nested_refs,
        active_profile: active_profile.map(|p| p.name.clone()),
        available_profiles: state.parts_profiles.keys().cloned().collect(),
        substitutions,
    };
    match serde_json::to_string(&resp) {
        Ok(body) => (200, body),
        Err(e) => (500, format!(r#"{{"error":"{}"}}"#, e)),
    }
}

fn handle_tile(
    state: &ServerState,
    source_seg: &str,
    gid_png_seg: &str,
    params: &HashMap<String, String>,
) -> Result<(u16, Vec<u8>), String> {
    let src_id = source_from_segment(source_seg).ok_or_else(|| "unknown source".to_string())?;
    let gid_str = gid_png_seg.strip_suffix(".png").unwrap_or(gid_png_seg);
    let gid = gid_str
        .parse::<u32>()
        .map_err(|_| "invalid gid".to_string())?;
    let &idx = state
        .by_key
        .get(&(src_id, gid))
        .ok_or_else(|| "glyph not found".to_string())?;
    let row = &state.rows[idx];
    let active_profile = state.resolve_request_profile(params)?;

    let mode = params.get("mode").map(String::as_str).unwrap_or("trio");
    let size = params
        .get("size")
        .and_then(|s| s.parse::<u32>().ok())
        .unwrap_or(96)
        .clamp(24, 256);

    let store = row_profiled_store(&state.store, state.overlay.as_ref(), row, active_profile);
    let (w, h, rgba) = match mode {
        "gen" => {
            let exp = expand_glyph(&store, &row.kage_name, state.render_opts.max_depth());
            let path = state.render_opts.render_strokes(&exp.strokes);
            let mask = state.render_opts.rasterize(&store, row, &path, size);
            (size, size, grayscale_ink_to_rgba(&mask))
        }
        "ref" => {
            let ref_font = match src_id {
                0 => state.ipamj.as_ref(),
                1 => state.acgjm.as_ref(),
                2 => state.ref_font.as_ref(),
                _ => None,
            }
            .ok_or_else(|| "reference font unavailable".to_string())?;
            let path = ref_font
                .extract_kage_outline(GlyphId::new(row.gid))
                .unwrap_or_default();
            let mask = rasterize_kage_path(&path, size);
            (size, size, grayscale_ink_to_rgba(&mask))
        }
        "diff" => {
            let (gen_path, ref_path, _, _, _) =
                render_gen_and_ref_paths(state, row, active_profile);
            let gen_m = state.render_opts.rasterize(&store, row, &gen_path, size);
            let ref_m = rasterize_kage_path(&ref_path, size);
            (size, size, render_diff_rgba(&gen_m, &ref_m, size))
        }
        _ => {
            let (gen_path, ref_path, _, _, _) =
                render_gen_and_ref_paths(state, row, active_profile);
            let gen_m = state.render_opts.rasterize(&store, row, &gen_path, size);
            let ref_m = rasterize_kage_path(&ref_path, size);
            render_trio_rgba(&gen_m, &ref_m, size)
        }
    };

    let png_bytes = encode_png_rgba(w, h, &rgba).map_err(|e| e.to_string())?;
    Ok((200, png_bytes))
}

fn viewer_html_api(style: &str) -> String {
    VIEWER_HTML.replacen(
        "</head>",
        &format!(
            "<script>window.__MOJI_MODE__='api';window.__MOJI_STYLE__='{style}';</script></head>"
        ),
        1,
    )
}

fn write_http_response(
    stream: &mut TcpStream,
    status: u16,
    content_type: &str,
    cache_control: &str,
    body: &[u8],
    head_only: bool,
) {
    let reason = match status {
        200 => "OK",
        400 => "Bad Request",
        404 => "Not Found",
        405 => "Method Not Allowed",
        _ => "Internal Server Error",
    };
    let header = format!(
        "HTTP/1.1 {status} {reason}\r\nContent-Type: {content_type}\r\nContent-Length: {}\r\nCache-Control: {cache_control}\r\nConnection: close\r\n\r\n",
        body.len()
    );
    let _ = stream.write_all(header.as_bytes());
    if !head_only && !body.is_empty() {
        let _ = stream.write_all(body);
    }
    let _ = stream.flush();
}

fn write_redirect_response(stream: &mut TcpStream, location: &str) {
    let header = format!(
        "HTTP/1.1 302 Found\r\nLocation: {location}\r\nContent-Length: 0\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
    );
    let _ = stream.write_all(header.as_bytes());
    let _ = stream.flush();
}

fn read_request_line(stream: &mut TcpStream) -> Option<(String, String)> {
    let _ = stream.set_read_timeout(Some(Duration::from_secs(5)));
    let mut buf = Vec::with_capacity(2048);
    let mut chunk = [0u8; 1024];
    loop {
        match stream.read(&mut chunk) {
            Ok(0) => break,
            Ok(n) => {
                buf.extend_from_slice(&chunk[..n]);
                if buf.windows(4).any(|w| w == b"\r\n\r\n") || buf.len() >= 16_384 {
                    break;
                }
            }
            Err(_) => return None,
        }
    }
    let head = String::from_utf8_lossy(&buf);
    let first_line = head.lines().next()?;
    let mut parts = first_line.split_whitespace();
    let method = parts.next()?.to_string();
    let target = parts.next()?.to_string();
    Some((method, target))
}

fn handle_client(mut stream: TcpStream, state: &ServerState) {
    let Some((method, target)) = read_request_line(&mut stream) else {
        write_http_response(
            &mut stream,
            400,
            "text/plain; charset=utf-8",
            "no-store",
            b"Bad Request",
            false,
        );
        return;
    };
    let head_only = method == "HEAD";
    if method != "GET" && !head_only {
        write_http_response(
            &mut stream,
            405,
            "text/plain; charset=utf-8",
            "no-store",
            b"Method Not Allowed",
            false,
        );
        return;
    }

    let (path, query_str) = match target.split_once('?') {
        Some((p, q)) => (p, q),
        None => (target.as_str(), ""),
    };

    if path == "/"
        || path == "/index.html"
        || path == "/fit-gap"
        || path == "/fit-gap/"
        || path == "/fit-gap/index.html"
    {
        let html = viewer_html_api(state.render_opts.style_str());
        write_http_response(
            &mut stream,
            200,
            "text/html; charset=utf-8",
            "no-cache",
            html.as_bytes(),
            head_only,
        );
        return;
    }

    if path == "/api/meta" {
        write_http_response(
            &mut stream,
            200,
            "application/json; charset=utf-8",
            "no-cache",
            state.meta_json.as_bytes(),
            head_only,
        );
        return;
    }

    if path == "/api/glyphs" {
        let params = parse_query_params(query_str);
        let (status, body) = handle_glyphs_query(state, &params);
        write_http_response(
            &mut stream,
            status,
            "application/json; charset=utf-8",
            "no-store",
            body.as_bytes(),
            head_only,
        );
        return;
    }

    if let Some(rest) = path.strip_prefix("/api/glyph/")
        && let Some((src_seg, gid_seg)) = rest.split_once('/')
    {
        let params = parse_query_params(query_str);
        let (status, body) = handle_glyph_detail(state, src_seg, gid_seg, &params);
        write_http_response(
            &mut stream,
            status,
            "application/json; charset=utf-8",
            "no-store",
            body.as_bytes(),
            head_only,
        );
        return;
    }

    if let Some(rest) = path.strip_prefix("/api/tile/")
        && let Some((src_seg, gid_png_seg)) = rest.split_once('/')
    {
        let params = parse_query_params(query_str);
        match handle_tile(state, src_seg, gid_png_seg, &params) {
            Ok((status, bytes)) => write_http_response(
                &mut stream,
                status,
                "image/png",
                "public, max-age=3600",
                &bytes,
                head_only,
            ),
            Err(msg) => {
                let status = if msg.starts_with("unknown parts profile") {
                    400
                } else {
                    404
                };
                write_http_response(
                    &mut stream,
                    status,
                    "text/plain; charset=utf-8",
                    "no-store",
                    msg.as_bytes(),
                    head_only,
                );
            }
        }
        return;
    }

    if let Some(ref editor_root) = state.editor_root {
        if path == "/kage-editor" {
            write_redirect_response(&mut stream, "/kage-editor/");
            return;
        }
        if let Some(sub_path) = path.strip_prefix("/kage-editor")
            && sub_path.starts_with('/')
        {
            match resolve_static_target(editor_root, sub_path) {
                StaticResolve::Redirect(loc) => {
                    write_redirect_response(&mut stream, &format!("/kage-editor{loc}"));
                    return;
                }
                StaticResolve::File(file_path) => {
                    match fs::read(&file_path) {
                        Ok(bytes) => {
                            let ctype = content_type_for_path(&file_path);
                            write_http_response(
                                &mut stream,
                                200,
                                ctype,
                                "no-cache",
                                &bytes,
                                head_only,
                            );
                        }
                        Err(_) => {
                            write_http_response(
                                &mut stream,
                                500,
                                "text/plain; charset=utf-8",
                                "no-store",
                                b"Failed to read file",
                                head_only,
                            );
                        }
                    }
                    return;
                }
                StaticResolve::NotFound => {}
            }
        }
    }

    write_http_response(
        &mut stream,
        404,
        "text/plain; charset=utf-8",
        "no-store",
        b"Not Found",
        head_only,
    );
}

#[derive(Debug, PartialEq, Eq)]
enum StaticResolve {
    File(PathBuf),
    Redirect(String),
    NotFound,
}

fn content_type_for_path(path: &Path) -> &'static str {
    match path
        .extension()
        .and_then(|e| e.to_str())
        .map(|s| s.to_ascii_lowercase())
        .as_deref()
    {
        Some("html") => "text/html; charset=utf-8",
        Some("css") => "text/css; charset=utf-8",
        Some("js") | Some("mjs") => "application/javascript; charset=utf-8",
        Some("json") => "application/json; charset=utf-8",
        Some("tsv") => "text/tab-separated-values; charset=utf-8",
        Some("wasm") => "application/wasm",
        Some("png") => "image/png",
        Some("svg") => "image/svg+xml",
        Some("ttf") => "font/ttf",
        Some("woff2") => "font/woff2",
        Some("txt") => "text/plain; charset=utf-8",
        _ => "application/octet-stream",
    }
}

fn resolve_static_target(root_canonical: &Path, raw_path: &str) -> StaticResolve {
    if !raw_path.starts_with('/') || raw_path.contains('\0') || raw_path.contains('\\') {
        return StaticResolve::NotFound;
    }
    let has_trailing_slash = raw_path.ends_with('/');
    let mut rel_parts: Vec<String> = Vec::new();
    for seg in raw_path.split('/') {
        let decoded = percent_decode(seg);
        if decoded.contains('\0')
            || decoded.contains('/')
            || decoded.contains('\\')
            || decoded == ".."
        {
            return StaticResolve::NotFound;
        }
        if decoded.is_empty() || decoded == "." {
            continue;
        }
        rel_parts.push(decoded);
    }

    let mut candidate = root_canonical.to_path_buf();
    for part in &rel_parts {
        candidate.push(part);
    }

    if rel_parts.is_empty() {
        candidate.push("index.html");
    } else if candidate.is_dir() {
        if !has_trailing_slash {
            return StaticResolve::Redirect(format!("/{}/", rel_parts.join("/")));
        }
        candidate.push("index.html");
    }

    let Ok(canon) = fs::canonicalize(&candidate) else {
        return StaticResolve::NotFound;
    };
    if !canon.starts_with(root_canonical) || !canon.is_file() {
        return StaticResolve::NotFound;
    }
    StaticResolve::File(canon)
}

fn handle_client_static(mut stream: TcpStream, root_canonical: &Path) {
    let Some((method, target)) = read_request_line(&mut stream) else {
        write_http_response(
            &mut stream,
            400,
            "text/plain; charset=utf-8",
            "no-store",
            b"Bad Request",
            false,
        );
        return;
    };
    let head_only = method == "HEAD";
    if method != "GET" && !head_only {
        write_http_response(
            &mut stream,
            405,
            "text/plain; charset=utf-8",
            "no-store",
            b"Method Not Allowed",
            false,
        );
        return;
    }

    let (path, _query_str) = match target.split_once('?') {
        Some((p, q)) => (p, q),
        None => (target.as_str(), ""),
    };

    match resolve_static_target(root_canonical, path) {
        StaticResolve::Redirect(loc) => {
            write_redirect_response(&mut stream, &loc);
        }
        StaticResolve::File(file_path) => match fs::read(&file_path) {
            Ok(bytes) => {
                let ctype = content_type_for_path(&file_path);
                let cache = if file_path.components().any(|c| c.as_os_str() == "sheets") {
                    "public, max-age=31536000, immutable"
                } else {
                    "no-cache"
                };
                write_http_response(&mut stream, 200, ctype, cache, &bytes, head_only);
            }
            Err(_) => {
                write_http_response(
                    &mut stream,
                    500,
                    "text/plain; charset=utf-8",
                    "no-store",
                    b"Failed to read file",
                    head_only,
                );
            }
        },
        StaticResolve::NotFound => {
            write_http_response(
                &mut stream,
                404,
                "text/plain; charset=utf-8",
                "no-store",
                b"Not Found",
                head_only,
            );
        }
    }
}

pub fn run_serve_static(
    static_dir: PathBuf,
    host: String,
    port: u16,
) -> Result<(), Box<dyn std::error::Error>> {
    let root_canonical = fs::canonicalize(&static_dir)?;
    let root = Arc::new(root_canonical);
    let bind_addr = format!("{host}:{port}");
    let listener = TcpListener::bind(&bind_addr)?;
    let local_port = listener.local_addr()?.port();
    println!(
        "Serving static site {} at http://{}:{}/",
        root.display(),
        host,
        local_port
    );
    std::io::stdout().flush()?;

    for conn in listener.incoming() {
        match conn {
            Ok(stream) => {
                let r = Arc::clone(&root);
                std::thread::spawn(move || handle_client_static(stream, &r));
            }
            Err(e) => {
                eprintln!("accept error: {e}");
            }
        }
    }
    Ok(())
}

pub fn run_serve(args: ServeArgs) -> Result<(), Box<dyn std::error::Error>> {
    let tsv_path = args.audit_dir.join("results.tsv");
    let rows = load_results_tsv(&tsv_path)?;
    if rows.is_empty() {
        return Err(format!("no rows loaded from {}", tsv_path.display()).into());
    }
    let mut by_key = HashMap::with_capacity(rows.len());
    for (idx, r) in rows.iter().enumerate() {
        by_key.insert((r.source_id, r.gid), idx);
    }
    let style_str = args.render_opts.style_str();
    let meta_json = build_meta_json(&args.audit_dir, &rows, style_str)?;
    let mut store = load_dump_with_history(&args.dump)?;
    let overlay = args
        .ai_catalog
        .as_ref()
        .map(|p| crate::ai_catalog::overlay_ai_catalog(&mut store, p))
        .transpose()?;
    if let Some(ref ov) = overlay {
        println!(
            "Overlaid AI GJ catalog: applied={}, skipped_existing={}, deps_added={}",
            ov.applied_count, ov.skipped_existing, ov.deps_added
        );
    }
    if let Some(ref ov_path) = args.overlay_kage {
        let rep = crate::kage_overlay::load_kage_overlay(&mut store, ov_path)?;
        println!(
            "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
            ov_path.display(),
            rep.applied,
            rep.skipped_upstream_changed
        );
    }
    let mut parts_profiles = BTreeMap::new();
    let mut default_parts_profile = None;
    if let Some(ref cfg_path) = args.parts_config {
        let cfg = crate::parts_profile::load_parts_config(cfg_path)?;
        let loaded_history =
            crate::parts_profile::populate_all_profiles_history(&mut store, &args.dump, &cfg)?;
        for name in cfg.profiles.keys() {
            let resolved = cfg.resolve_profile(Some(name))?;
            let validation = moji_kage_format::validate_profile(&store, &resolved);
            if !validation.is_valid {
                let msgs: Vec<String> = validation
                    .diagnostics
                    .iter()
                    .map(crate::parts_profile::format_diagnostic)
                    .collect();
                return Err(format!(
                    "part substitution profile '{}' failed validation:\n  {}",
                    resolved.name,
                    msgs.join("\n  ")
                )
                .into());
            }
            parts_profiles.insert(name.clone(), resolved);
        }
        if let Some(ref req) = args.parts_profile {
            if !parts_profiles.contains_key(req) {
                return Err(format!("unknown part substitution profile '{req}'").into());
            }
            default_parts_profile = Some(req.clone());
        } else if let Some(ref def_name) = cfg.default_profile {
            if !parts_profiles.contains_key(def_name) {
                return Err(
                    format!("unknown default part substitution profile '{def_name}'").into(),
                );
            }
            default_parts_profile = Some(def_name.clone());
        }
        println!(
            "Loaded {} part substitution profile(s) from {} (default={}, extra_history_loaded={})",
            parts_profiles.len(),
            cfg_path.display(),
            default_parts_profile.as_deref().unwrap_or("none"),
            loaded_history
        );
    } else if args.parts_profile.is_some() {
        return Err("--parts-profile requires --parts-config".into());
    }
    let ipamj = args
        .ipamj
        .as_ref()
        .map(|p| RefFont::load(p, "IPAmj"))
        .transpose()?;
    let acgjm = args
        .acgjm
        .as_ref()
        .map(|p| RefFont::load(p, "acgjm"))
        .transpose()?;
    let ref_font = args
        .ref_font
        .as_ref()
        .map(|p| RefFont::load(p, "NotoSansCJKjp"))
        .transpose()?;

    let row_count = rows.len();
    let editor_root = args
        .editor_dist
        .as_deref()
        .map(fs::canonicalize)
        .transpose()?;
    let state = Arc::new(ServerState {
        overlay,
        store,
        parts_profiles,
        default_parts_profile,
        ipamj,
        acgjm,
        ref_font,
        render_opts: args.render_opts,
        rows,
        by_key,
        meta_json,
        editor_root,
    });

    let bind_addr = format!("{}:{}", args.host, args.port);
    let listener = TcpListener::bind(&bind_addr)?;
    let local_port = listener.local_addr()?.port();
    println!(
        "Serving {} audited {} glyphs at http://{}:{}/",
        row_count, style_str, args.host, local_port
    );
    if let Some(ref dir) = state.editor_root {
        println!(
            "Serving KAGE Studio at http://{}:{}/kage-editor/ from {}",
            args.host,
            local_port,
            dir.display()
        );
    }
    std::io::stdout().flush()?;

    for conn in listener.incoming() {
        match conn {
            Ok(stream) => {
                let st = Arc::clone(&state);
                std::thread::spawn(move || handle_client(stream, &st));
            }
            Err(e) => {
                eprintln!("accept error: {e}");
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn percent_decodes_utf8_and_plus() {
        assert_eq!(percent_decode("%E6%B0%B8"), "永");
        assert_eq!(percent_decode("U%2B6C38+test"), "U+6C38 test");
        assert_eq!(percent_decode("bad%ZZhex"), "bad%ZZhex");
    }

    #[test]
    fn parses_query_params_cleanly() {
        let m = parse_query_params("q=%E6%B0%B8&cohort=ipamj_kanji_clean&page=2");
        assert_eq!(m.get("q").map(String::as_str), Some("永"));
        assert_eq!(
            m.get("cohort").map(String::as_str),
            Some("ipamj_kanji_clean")
        );
        assert_eq!(m.get("page").map(String::as_str), Some("2"));
    }

    #[test]
    fn decodes_cp_strs_and_detects_pua() {
        let (ch, base, pua) = decode_cp_str("U+6C38");
        assert_eq!(ch, "永");
        assert_eq!(base, "永");
        assert!(!pua);

        let (ch_ivs, base_ivs, pua_ivs) = decode_cp_str("U+3404_U+E0100");
        assert_eq!(ch_ivs, "\u{3404}\u{E0100}");
        assert_eq!(base_ivs, "\u{3404}");
        assert!(!pua_ivs);

        let (ch_pua, _, is_pua) = decode_cp_str("U+100000");
        assert_eq!(ch_pua, "\u{100000}");
        assert!(is_pua);
    }

    #[test]
    fn static_target_resolves_safely_and_redirects_dirs() {
        let tmp = std::env::temp_dir().join(format!("moji-static-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&tmp);
        fs::create_dir_all(tmp.join("fit-gap/data")).unwrap();
        fs::write(tmp.join("index.html"), "root").unwrap();
        fs::write(tmp.join("fit-gap/index.html"), "viewer").unwrap();
        fs::write(tmp.join("fit-gap/data/meta.json"), "{}").unwrap();
        let root = fs::canonicalize(&tmp).unwrap();

        assert_eq!(
            resolve_static_target(&root, "/"),
            StaticResolve::File(root.join("index.html"))
        );
        assert_eq!(
            resolve_static_target(&root, "/fit-gap"),
            StaticResolve::Redirect("/fit-gap/".to_string())
        );
        assert_eq!(
            resolve_static_target(&root, "/fit-gap/"),
            StaticResolve::File(root.join("fit-gap/index.html"))
        );
        assert_eq!(
            resolve_static_target(&root, "/fit-gap/data/meta.json"),
            StaticResolve::File(root.join("fit-gap/data/meta.json"))
        );
        assert_eq!(
            resolve_static_target(&root, "/../etc/passwd"),
            StaticResolve::NotFound
        );
        assert_eq!(
            resolve_static_target(&root, "/fit-gap/%2e%2e/%2e%2e/etc/passwd"),
            StaticResolve::NotFound
        );
        assert_eq!(
            resolve_static_target(&root, "/fit-gap/data%2f..%2f.."),
            StaticResolve::NotFound
        );

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    fn collect_nested_refs_resolves_transitive_deps_and_handles_cycles() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "root_g",
            "99:0:0:0:0:200:200:comp_a$99:0:0:0:0:200:200:comp_missing",
        );
        store.insert("comp_a", "99:0:0:0:0:200:200:comp_b");
        store.insert("comp_b", "99:0:0:0:0:200:200:comp_c");
        store.insert("comp_c", "1:0:0:20:20:180:180$99:0:0:0:0:200:200:comp_a");

        let direct = collect_direct_refs(&store, store.get("root_g"));
        let nested = collect_nested_refs(&store, &direct, 12);

        assert!(!nested.contains_key("comp_a"));
        assert!(!nested.contains_key("comp_missing"));
        assert_eq!(
            nested.get("comp_b").map(String::as_str),
            Some("99:0:0:0:0:200:200:comp_c")
        );
        assert_eq!(
            nested.get("comp_c").map(String::as_str),
            Some("1:0:0:20:20:180:180$99:0:0:0:0:200:200:comp_a")
        );
        assert!(collect_nested_refs(&store, &direct, 1).is_empty());
    }

    #[test]
    fn collect_refs_prefer_exact_version_over_latest() {
        let mut store = MemoryGlyphStore::new();
        store.insert("root_v", "99:0:0:0:0:200:200:comp_b@3");
        store.insert("comp_b", "1:0:0:0:0:200:200");
        store.insert("comp_b@3", "99:0:0:0:0:200:200:comp_a@1");
        store.insert("comp_a", "1:0:0:5:5:195:195");
        store.insert("comp_a@1", "1:0:0:11:22:33:44");

        let direct = collect_direct_refs(&store, store.get("root_v"));
        assert_eq!(direct.len(), 1);
        assert_eq!(direct[0].name, "comp_b@3");
        assert!(direct[0].found);
        assert_eq!(
            direct[0].kage.as_deref(),
            Some("99:0:0:0:0:200:200:comp_a@1")
        );

        let nested = collect_nested_refs(&store, &direct, 12);
        assert_eq!(
            nested.get("comp_a@1").map(String::as_str),
            Some("1:0:0:11:22:33:44")
        );
    }

    #[test]
    fn content_type_recognizes_wasm_and_fonts() {
        assert_eq!(
            content_type_for_path(Path::new("editor_bg.wasm")),
            "application/wasm"
        );
        assert_eq!(content_type_for_path(Path::new("font.ttf")), "font/ttf");
        assert_eq!(content_type_for_path(Path::new("font.woff2")), "font/woff2");
    }

    #[test]
    fn acgjm_ai_cohorts_and_meta_histograms_separate_properly() {
        let mk_row = |gid: u32, match_kind: &str, iou: f64| IndexedRow {
            source_id: 1,
            source: "acgjm",
            gid,
            ref_name: format!("gj{gid:06}"),
            kage_name: format!("jgj-{gid:06}"),
            match_kind: match_kind.to_string(),
            cp: "U+100000".to_string(),
            ch: "\u{100000}".to_string(),
            base_ch: "\u{100000}".to_string(),
            is_pua: true,
            unicode_block: "PUA".to_string(),
            is_ivs: false,
            ref_advance_width: 2048,
            stroke_count: 10,
            ref_count: 0,
            missing_ref_count: 0,
            truncated_depth: false,
            used_99_stretch: false,
            used_99_opt_stretch: false,
            used_box_transform: false,
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            has_oob_coords: false,
            iou,
            soft_iou: iou,
            aligned_iou: iou,
            best_dx_kage: 0.0,
            best_dy_kage: 0.0,
            best_scale: 1.0,
            chamfer_px: 1.0,
            hausdorff95_px: 2.0,
            ssim: 0.85,
            ink_gen: 0.2,
            ink_ref: 0.2,
            ink_diff: 0.0,
            centroid_dx: 0.0,
            centroid_dy: 0.0,
            bbox_dw: 0.0,
            bbox_dh: 0.0,
            gen_bbox: [10.0, 10.0, 190.0, 190.0],
            ref_bbox: [10.0, 10.0, 190.0, 190.0],
            counters_gen_128: 0,
            counters_ref_128: 0,
            counters_gen_24: 0,
            counters_ref_24: 0,
            counter_preservation: 1.0,
            gap_cause: "good_fit".to_string(),
            naturalness_p0: 0,
            naturalness_p1: 0,
            naturalness_score: 1.0,
            kage_lc: format!("jgj-{gid:06}"),
            ref_lc: format!("gj{gid:06}"),
            cp_lc: "u+100000".to_string(),
            gid_str: gid.to_string(),
        };

        let official = mk_row(1, "post_jgj", 0.90);
        let ai_high = mk_row(557, "ai_jgj_high", 0.78);
        let ai_rev = mk_row(558, "ai_jgj_review", 0.55);

        assert!(official.matches_cohort("acgjm_clean"));
        assert!(!official.matches_cohort("acgjm_ai"));
        assert!(!official.is_ai_gj());

        assert!(!ai_high.matches_cohort("acgjm_clean"));
        assert!(ai_high.matches_cohort("acgjm_ai"));
        assert!(!ai_high.matches_cohort("acgjm_ai_review"));
        assert!(ai_high.is_ai_gj());

        assert!(!ai_rev.matches_cohort("acgjm_clean"));
        assert!(ai_rev.matches_cohort("acgjm_ai"));
        assert!(ai_rev.matches_cohort("acgjm_ai_review"));

        let tmp = std::env::temp_dir().join(format!("moji-serve-hist-test-{}", std::process::id()));
        let _ = fs::create_dir_all(&tmp);
        let rows = vec![official, ai_high, ai_rev];
        let meta = build_meta_payload(&tmp, &rows, "mincho");
        let _ = fs::remove_dir_all(&tmp);

        assert_eq!(meta.style, "mincho");
        assert_eq!(meta.histograms["acgjm_total"].count, 3);
        assert_eq!(meta.histograms["acgjm_clean"].count, 1);
        assert_eq!(meta.histograms["acgjm_ai"].count, 2);
        assert_eq!(meta.histograms["acgjm_ai_review"].count, 1);
        assert_eq!(meta.histograms["true_defects"].count, 0);
        assert_eq!(meta.histograms["naturalness_p0"].count, 0);
    }

    #[test]
    fn true_defect_cohorts_and_tsv_backwards_compat() {
        let base_cols = [
            "IPAmj", "1", "mj000001", "jmj-000001", "post_jmj", "U+6C38", "CJK_URO", "0", "2048",
            "5", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0.50000", "0.50000",
            "0.55000", "0.00", "0.00", "1.00", "2.000", "3.000", "0.70000", "0.20000", "0.20000",
            "+0.00000", "+0.000", "+0.000", "+0.0000", "+0.0000", "10", "10", "190", "190", "10",
            "10", "190", "190", "1", "1", "1", "1", "1.0000", "stroke_rendering",
        ];
        assert_eq!(base_cols.len(), 51);
        let row51 = base_cols.join("\t");
        let row54 = format!("{row51}\t2\t1\t0.5100");
        let tmp =
            std::env::temp_dir().join(format!("moji-serve-nat-tsv-test-{}", std::process::id()));
        fs::write(&tmp, format!("{row51}\n{row54}\n")).unwrap();
        let parsed = load_results_tsv(&tmp).unwrap();
        let _ = fs::remove_file(&tmp);
        assert_eq!(parsed.len(), 2);
        assert_eq!(parsed[0].naturalness_p0, 0);
        assert_eq!(parsed[0].naturalness_p1, 0);
        assert!((parsed[0].naturalness_score - 1.0).abs() < 1e-6);
        assert!(!parsed[0].matches_cohort("true_defects"));
        assert_eq!(parsed[1].naturalness_p0, 2);
        assert_eq!(parsed[1].naturalness_p1, 1);
        assert!((parsed[1].naturalness_score - 0.51).abs() < 1e-4);
        assert!(parsed[1].matches_cohort("true_defects"));
        assert!(parsed[1].matches_cohort("naturalness_p0"));
        assert!(parsed[1].defect_severity() > parsed[0].defect_severity());

        let mut hangul = parsed[0].clone();
        hangul.source_id = 2;
        hangul.source = "NotoSansCJKjp";
        hangul.base_ch = "\u{AC00}".to_string();
        hangul.ch = "\u{AC00}".to_string();
        hangul.counter_preservation = 0.0;
        hangul.aligned_iou = 0.15;
        hangul.chamfer_px = 8.0;
        assert!(!hangul.matches_cohort("true_defects"));
        assert!(!hangul.matches_cohort("counter_collapse"));
        assert!(!hangul.matches_cohort("severe_aligned_gap"));

        let mut collapse = parsed[0].clone();
        collapse.counter_preservation = 0.50;
        assert!(collapse.matches_cohort("counter_collapse"));
        assert!(collapse.matches_cohort("true_defects"));

        let mut bad_aln = parsed[0].clone();
        bad_aln.aligned_iou = 0.30;
        bad_aln.chamfer_px = 4.0;
        assert!(bad_aln.matches_cohort("severe_aligned_gap"));
        assert!(bad_aln.matches_cohort("true_defects"));
    }

    #[test]
    fn gothic_cohorts_and_sources_filter_properly() {
        assert_eq!(source_from_segment("ipamj"), Some(0));
        assert_eq!(source_from_segment("acgjm"), Some(1));
        assert_eq!(source_from_segment("NotoSansCJKjp"), Some(2));
        assert_eq!(source_from_segment("noto"), Some(2));

        let tmp =
            std::env::temp_dir().join(format!("moji-serve-gothic-test-{}", std::process::id()));
        let _ = fs::create_dir_all(&tmp);
        let tsv_path = tmp.join("results.tsv");
        let header = "source\tgid\tref_name\tkage_name\tmatch_kind\tcp\tunicode_block\tivs\tadv_w\tstrokes\trefs\tmissing\ttrunc\t99s\t99o\tbox\tquad\tbend\tcubic\tsweep\toob\tiou\tsoft\taln\tdx\tdy\tscale\tchamfer\th95\tssim\tink_g\tink_r\tink_d\tcx\tcy\tdw\tdh\tg0\tg1\tg2\tg3\tr0\tr1\tr2\tr3\tcg128\tcr128\tcg24\tcr24\tcpres\tcause";
        let r_kanji = "NotoSansCJKjp\t10\tcid10\tu6f22-j\tjp_j\tU+6F22\tCJK_URO\t0\t1000\t14\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0.65000\t0.70000\t0.68000\t0.00\t0.00\t1.00\t1.200\t2.400\t0.80000\t0.25000\t0.24000\t+0.01000\t+0.000\t+0.000\t+0.0000\t+0.0000\t10.00\t10.00\t190.00\t190.00\t10.00\t10.00\t190.00\t190.00\t0\t0\t0\t0\t1.0000\tstyle_parameter";
        let r_kana = "NotoSansCJKjp\t20\tcid20\tu3042\tjp_base\tU+3042\tKana\t0\t1000\t3\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0.50000\t0.60000\t0.55000\t0.00\t0.00\t1.00\t1.500\t3.000\t0.75000\t0.20000\t0.21000\t-0.01000\t+0.000\t+0.000\t+0.0000\t+0.0000\t20.00\t20.00\t180.00\t180.00\t20.00\t20.00\t180.00\t180.00\t0\t0\t0\t0\t1.0000\tstroke_rendering";
        let r_half = "NotoSansCJKjp\t30\tcid30\tu0041\tjp_base\tU+0041\tASCII\t0\t500\t3\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0.60000\t0.65000\t0.62000\t0.00\t0.00\t1.00\t1.100\t2.200\t0.81000\t0.15000\t0.15000\t+0.00000\t+0.000\t+0.000\t+0.0000\t+0.0000\t40.00\t20.00\t160.00\t180.00\t40.00\t20.00\t160.00\t180.00\t0\t0\t0\t0\t1.0000\tgood_fit";
        fs::write(
            &tsv_path,
            format!("{header}\n{r_kanji}\n{r_kana}\n{r_half}\n"),
        )
        .unwrap();

        let rows = load_results_tsv(&tsv_path).unwrap();
        assert_eq!(rows.len(), 3);
        assert_eq!(rows[0].source_id, 2);
        assert_eq!(rows[0].source, "NotoSansCJKjp");
        assert!(rows[0].matches_cohort("tier1_kanji"));
        assert!(rows[0].matches_cohort("tier1_high_density"));
        assert!(rows[0].matches_cohort("tier1_fullwidth"));
        assert!(!rows[0].matches_cohort("tier1_kana"));
        assert!(!rows[0].matches_cohort("tier1_nonkanji"));

        assert!(rows[1].matches_cohort("tier1_kana"));
        assert!(rows[1].matches_cohort("tier1_fullwidth"));
        assert!(!rows[1].matches_cohort("tier1_kanji"));
        assert!(!rows[1].matches_cohort("tier1_nonkanji"));

        assert!(rows[2].matches_cohort("tier1_overall"));
        assert!(!rows[2].matches_cohort("tier1_fullwidth"));
        assert!(rows[2].matches_cohort("tier1_nonkanji"));

        let meta = build_meta_payload(&tmp, &rows, "gothic");
        let _ = fs::remove_dir_all(&tmp);
        assert_eq!(meta.style, "gothic");
        assert_eq!(meta.histograms["tier1_overall"].count, 3);
        assert_eq!(meta.histograms["tier1_fullwidth"].count, 2);
        assert_eq!(meta.histograms["tier1_kanji"].count, 1);
        assert_eq!(meta.histograms["tier1_kana"].count, 1);
        assert_eq!(meta.histograms["tier1_high_density"].count, 1);
        assert_eq!(meta.histograms["tier1_nonkanji"].count, 1);
    }

    #[test]
    fn request_profile_switching_and_direct_refs_work() {
        let mut store = MemoryGlyphStore::new();
        store.insert("part_b", "1:0:0:10:10:190:10");
        store.insert("part_b@5", "1:0:0:10:50:190:50");
        store.insert("sub_c", "1:0:0:50:20:50:180");
        store.insert("parent", "99:0:0:0:0:200:200:part_b@5");

        let cfg: moji_kage_format::PartSubstitutionConfig = serde_json::from_str(
            r#"{
                "schema_version": 1,
                "default_profile": "pin",
                "profiles": {
                    "base": { "rules": [] },
                    "pin": {
                        "rules": [
                            {
                                "source": "part_b",
                                "selector": { "kind": "exact", "version": 5 },
                                "target": "custom_b"
                            }
                        ],
                        "custom_parts": {
                            "custom_b": "1:0:0:20:80:180:80$99:0:0:0:0:200:200:sub_c"
                        }
                    }
                }
            }"#,
        )
        .unwrap();

        let mut parts_profiles = BTreeMap::new();
        parts_profiles.insert(
            "base".to_string(),
            cfg.resolve_profile(Some("base")).unwrap(),
        );
        parts_profiles.insert("pin".to_string(), cfg.resolve_profile(Some("pin")).unwrap());

        let state = ServerState {
            overlay: None,
            store,
            parts_profiles,
            default_parts_profile: Some("pin".to_string()),
            ipamj: None,
            acgjm: None,
            ref_font: None,
            editor_root: None,
            render_opts: RenderStyleOptions::Mincho(RenderOptions::default()),
            rows: Vec::new(),
            by_key: HashMap::new(),
            meta_json: "{}".to_string(),
        };

        let empty = HashMap::new();
        assert_eq!(
            state
                .resolve_request_profile(&empty)
                .unwrap()
                .map(|p| p.name.as_str()),
            Some("pin")
        );

        let p_base = HashMap::from([("profile".to_string(), "base".to_string())]);
        assert_eq!(
            state
                .resolve_request_profile(&p_base)
                .unwrap()
                .map(|p| p.name.as_str()),
            Some("base")
        );

        for off in ["", "none", "raw"] {
            let p_off = HashMap::from([("profile".to_string(), off.to_string())]);
            assert!(state.resolve_request_profile(&p_off).unwrap().is_none());
        }

        let p_bad = HashMap::from([("profile".to_string(), "missing".to_string())]);
        assert!(
            state
                .resolve_request_profile(&p_bad)
                .unwrap_err()
                .starts_with("unknown parts profile")
        );

        let pin_prof = state.resolve_request_profile(&empty).unwrap();
        let profiled = ProfiledGlyphStore::new(&state.store, pin_prof);
        let raw = profiled.get("parent");
        let direct = collect_direct_refs(&profiled, raw);
        assert_eq!(direct.len(), 1);
        assert_eq!(direct[0].name, "part_b@5");
        assert!(direct[0].found);
        assert_eq!(
            direct[0].kage.as_deref(),
            Some("1:0:0:20:80:180:80$99:0:0:0:0:200:200:sub_c")
        );
        let nested = collect_nested_refs(&profiled, &direct, 12);
        assert_eq!(
            nested.get("sub_c").map(String::as_str),
            Some("1:0:0:50:20:50:180")
        );
    }
}

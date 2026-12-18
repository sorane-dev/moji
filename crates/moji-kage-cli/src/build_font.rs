use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use clap::ValueEnum;
use kurbo::{BezPath, PathEl, Point, Shape};
use moji_kage_engine::variable::{
    GothicMasterRenderer, MinchoMasterRenderer, MultiMasterGlyph, VariableFinishConfig,
    VariableFinishMode, gothic_params_for_weight,
};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, remove_overlaps_checked,
    render_gothic_strokes,
};
use moji_kage_eval::RefFont;
use moji_kage_font::{
    CffHinting, CffKeying, CollectionVerificationReport, FontBuildOptions, FontFormat,
    FontMetrics, FontVerificationReport, GlyphEntry, IvsMapping, RasterParityReport,
    TrueTypeHinting, VariableFontSpec, VariableGlyphEntry, VerticalSubstitution, build_font,
    build_sfnt_collection, build_variable_font, verify_collection, verify_font,
    verify_font_raster_parity_by_gid, verify_font_with_gids,
};
use moji_kage_format::doc::{KageEntry, parse_kage_doc};
use moji_kage_format::{
    ComponentLookup, ExpandResult, GlyphStore, MemoryGlyphStore, ProfileDiagnostic,
    ProfiledGlyphStore, ResolvedPartProfile, SubstitutionImpactBuilder, SubstitutionImpactSummary,
    expand_glyph, load_dump_with_history,
};
use rayon::prelude::*;
use serde::Serialize;

use crate::CliStyle;
use crate::ai_catalog::overlay_ai_catalog;

pub(crate) const MAX_ENTRIES_PER_TTF: usize = (u16::MAX as usize) - 1; // Reserve GID 0 for .notdef -> <= 65534 entries

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum CliFontSet {
    Sample,
    Mj,
    Gj,
    All,
    Ex,
    Pancjk,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, ValueEnum)]
pub enum CliPanCjkFace {
    #[default]
    All,
    Mj,
    Gj,
    Ex,
}

impl CliPanCjkFace {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::All => "all",
            Self::Mj => "mj",
            Self::Gj => "gj",
            Self::Ex => "ex",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, ValueEnum)]
pub enum CliVerticalMode {
    #[default]
    Auto,
    None,
}

impl CliVerticalMode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Auto => "auto",
            Self::None => "none",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, ValueEnum)]
pub enum CliGposMode {
    #[default]
    Auto,
    None,
}

impl CliGposMode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Auto => "auto",
            Self::None => "none",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, ValueEnum)]
pub enum CliLatinMetrics {
    #[default]
    Proportional,
    Halfwidth,
}

impl CliLatinMetrics {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Proportional => "proportional",
            Self::Halfwidth => "halfwidth",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum CliFontFormat {
    Ttf,
    Otf,
    Otc,
}

impl CliFontFormat {
    pub fn font_format(self) -> FontFormat {
        match self {
            Self::Ttf => FontFormat::Ttf,
            Self::Otf | Self::Otc => FontFormat::Otf,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Ttf => "ttf",
            Self::Otf => "otf",
            Self::Otc => "otc",
        }
    }

    pub fn volume_ext(self) -> &'static str {
        match self {
            Self::Ttf => "ttf",
            Self::Otf | Self::Otc => "otf",
        }
    }

    pub fn collection_ext(self) -> &'static str {
        match self {
            Self::Ttf => "ttc",
            Self::Otf | Self::Otc => "otc",
        }
    }

    pub fn metrics(self) -> FontMetrics {
        match self {
            Self::Ttf => FontMetrics::default(),
            Self::Otf | Self::Otc => FontMetrics::cff_default(),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum CliCffKeying {
    Cid,
    Name,
}

impl CliCffKeying {
    pub fn cff_keying(self) -> CffKeying {
        match self {
            Self::Cid => CffKeying::Cid,
            Self::Name => CffKeying::Name,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Cid => "cid",
            Self::Name => "name",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum CliTrueTypeHinting {
    None,
    StemGrid,
}

impl CliTrueTypeHinting {
    pub fn tt_hinting(self) -> TrueTypeHinting {
        match self {
            Self::None => TrueTypeHinting::None,
            Self::StemGrid => TrueTypeHinting::StemGrid,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::None => "none",
            Self::StemGrid => "stem-grid",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum CliCffHinting {
    Auto,
    None,
}

impl CliCffHinting {
    pub fn cff_hinting(self) -> CffHinting {
        match self {
            Self::Auto => CffHinting::Auto,
            Self::None => CffHinting::None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Auto => "auto",
            Self::None => "none",
        }
    }
}

pub struct BuildFontArgs {
    pub weight: crate::weight::Weight,
    pub finish: crate::weight::FinishMode,
    pub finish_feet: bool,
    pub finish_crossbar: bool,
    pub dump: PathBuf,
    pub out: PathBuf,
    pub glyphs: Option<PathBuf>,
    pub ipamj: Option<PathBuf>,
    pub acgjm: Option<PathBuf>,
    pub unicode_data: Option<PathBuf>,
    pub ivd: Option<PathBuf>,
    pub svs: Option<PathBuf>,
    pub ai_catalog: Option<PathBuf>,
    pub overlay_kage: Option<PathBuf>,
    pub parts_config: Option<PathBuf>,
    pub parts_profile: Option<String>,
    pub params: Option<PathBuf>,
    pub style: CliStyle,
    pub format: CliFontFormat,
    pub tt_hinting: CliTrueTypeHinting,
    pub cff_hinting: CliCffHinting,
    pub cff_keying: CliCffKeying,
    pub cff_simplify: bool,
    pub cff_subroutinize: bool,
    pub vertical: CliVerticalMode,
    pub gpos: CliGposMode,
    pub latin_metrics: CliLatinMetrics,
    pub variable: bool,
    pub pack_otc: bool,
    pub woff2: bool,
    pub woff2_quality: u8,
    pub set: CliFontSet,
    pub face: CliPanCjkFace,
    pub limit: Option<usize>,
    pub family: Option<String>,
    pub family_ja: Option<String>,
    pub version_str: Option<String>,
    pub remove_overlaps: bool,
    pub manifest: Option<PathBuf>,
    pub verify: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct VolumeManifest {
    pub volume_name: String,
    pub style: String,
    pub format: String,
    pub tt_hinting: String,
    pub cff_hinting: String,
    pub cff_keying: String,
    pub cff_simplify: bool,
    pub cff_subroutinize: bool,
    #[serde(default)]
    pub finish_mode: String,
    #[serde(default)]
    pub finish_feet: bool,
    #[serde(default)]
    pub finish_crossbar: bool,
    #[serde(default)]
    pub finish_terminals_changed: usize,
    #[serde(default)]
    pub finish_feet_changed: usize,
    #[serde(default)]
    pub finish_crossbar_changed: usize,
    #[serde(default)]
    pub vertical_mode: String,
    #[serde(default)]
    pub gpos_mode: String,
    #[serde(default)]
    pub latin_metrics: String,
    #[serde(default)]
    pub vertical_glyphs_added: usize,
    #[serde(default)]
    pub vertical_subst_count: usize,
    pub units_per_em: u16,
    pub set_kind: String,
    pub ttf_path: String,
    pub family_name: String,
    pub family_name_ja: Option<String>,
    pub version_str: String,
    pub glyph_count: usize,
    pub character_glyph_count: usize,
    pub empty_glyphs: usize,
    pub cmap_count: usize,
    pub ivs_count: usize,
    pub halfwidth_glyphs: usize,
    pub fullwidth_glyphs: usize,
    pub zero_or_other_width_glyphs: usize,
    pub versioned_history_glyphs: usize,
    pub missing_ref_glyphs: usize,
    pub overlap_removal_enabled: bool,
    pub overlap_removed_count: usize,
    pub overlap_fallback_count: usize,
    pub overlap_fallback_samples: Vec<String>,
    pub provenance_counts: BTreeMap<String, usize>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub substituted_glyph_count: Option<usize>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub substitution_summary: Option<SubstitutionImpactSummary>,
    #[serde(default)]
    pub variable: bool,
    #[serde(default)]
    pub variable_incompatible_parts: usize,
    pub file_bytes: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub woff2_path: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub woff2_bytes: Option<usize>,
    pub build_seconds: f64,
    pub verification: Option<FontVerificationReport>,
    pub raster_parity: Option<RasterParityReport>,
}

#[derive(Debug, Clone, Serialize)]
pub struct FontBuildManifest {
    pub weight: crate::weight::Weight,
    pub weight_class: u16,
    #[serde(default)]
    pub finish_mode: String,
    #[serde(default)]
    pub finish_feet: bool,
    #[serde(default)]
    pub finish_crossbar: bool,
    #[serde(default)]
    pub variable: bool,
    pub style: String,
    pub format: String,
    pub tt_hinting: String,
    pub cff_hinting: String,
    pub cff_keying: String,
    pub cff_simplify: bool,
    pub cff_subroutinize: bool,
    #[serde(default)]
    pub vertical_mode: String,
    #[serde(default)]
    pub gpos_mode: String,
    #[serde(default)]
    pub latin_metrics: String,
    pub preset_name: String,
    pub dump_path: String,
    pub ai_catalog_path: Option<String>,
    pub overlay_kage_path: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub parts_config_path: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub parts_profile: Option<String>,
    pub remove_overlaps: bool,
    pub total_seconds: f64,
    pub volumes: Vec<VolumeManifest>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub collection_path: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub collection_bytes: Option<usize>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub collection_verification: Option<CollectionVerificationReport>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pancjk_coverage: Option<crate::pancjk::PanCjkCoverageSummary>,
}

#[derive(Debug, Clone)]
pub(crate) struct GlyphTarget {
    pub(crate) post_name: String,
    pub(crate) kage_name: String,
    pub(crate) provenance: String,
    pub(crate) base_cps: Vec<char>,
    pub(crate) ivs_pairs: Vec<(char, char)>,
    pub(crate) ref_advance_width: u16,
}

#[derive(Default)]
struct GidReach {
    base_cps: Vec<char>,
    ivs_pairs: Vec<(char, char)>,
}

enum StyleRenderConfig {
    Mincho(RenderOptions, crate::weight::Config),
    Gothic(GothicRenderOptions, crate::weight::Weight),
}

impl StyleRenderConfig {
    fn render_with_telemetry(
        &self,
        exp: &ExpandResult,
    ) -> Result<(BezPath, crate::weight::FinishTelemetry), String> {
        match self {
            Self::Mincho(opts, ink) => ink.outline_with_telemetry(&exp.strokes, opts),
            Self::Gothic(opts, _) => render_gothic_strokes(&exp.strokes, opts)
                .map(|p| (p, crate::weight::FinishTelemetry::default())),
        }
        .map_err(|e| e.to_string())
    }
    fn render(&self, exp: &ExpandResult) -> Result<BezPath, String> {
        Ok(self.render_with_telemetry(exp)?.0)
    }
    fn finish_options(&self) -> crate::weight::FinishOptions {
        match self {
            Self::Mincho(_, ink) => ink.finish_options(),
            Self::Gothic(_, _) => crate::weight::FinishOptions::default(),
        }
    }
    fn metadata(&self) -> (&'static str, u16) {
        match self {
            Self::Mincho(_, ink) => ink.name(),
            Self::Gothic(_, w) => w.metadata(),
        }
    }
}

enum VariableRenderConfig {
    Mincho(Box<MinchoMasterRenderer>),
    Gothic(Box<GothicMasterRenderer>),
}

impl VariableRenderConfig {
    fn render_masters(&self, exp: &ExpandResult) -> MultiMasterGlyph {
        match self {
            Self::Mincho(r) => r.render_masters(&exp.strokes),
            Self::Gothic(r) => r.render_masters(&exp.strokes),
        }
    }

    fn finish_options(&self) -> crate::weight::FinishOptions {
        match self {
            Self::Mincho(r) => {
                let cfg = r.finish_config();
                crate::weight::FinishOptions {
                    mode: match cfg.mode {
                        VariableFinishMode::None => crate::weight::FinishMode::None,
                        VariableFinishMode::Book => crate::weight::FinishMode::Book,
                        VariableFinishMode::Wide => crate::weight::FinishMode::Wide,
                    },
                    feet: cfg.feet,
                    crossbar: cfg.crossbar,
                }
            }
            Self::Gothic(_) => crate::weight::FinishOptions::default(),
        }
    }
}

use crate::kage_overlay::{OverlayEntry, load_kage_overlay};

fn collect_mj_targets(store: &MemoryGlyphStore, ipamj_ref: &RefFont) -> (Vec<GlyphTarget>, usize) {
    let rev = ipamj_ref.reverse_post_names();
    let mut by_gid: BTreeMap<u32, GidReach> = BTreeMap::new();
    for (ch, gid) in ipamj_ref.codepoint_mappings() {
        by_gid.entry(gid.to_u32()).or_default().base_cps.push(ch);
    }
    for (&base, variants) in ipamj_ref.ivs_entries() {
        for &(vs, gid) in variants {
            by_gid
                .entry(gid.to_u32())
                .or_default()
                .ivs_pairs
                .push((base, vs));
        }
    }

    let mut targets = Vec::with_capacity(by_gid.len());
    let mut unmatched = 0usize;

    for (gid_u32, mut reach) in by_gid {
        reach.base_cps.sort_unstable();
        reach.base_cps.dedup();
        reach.ivs_pairs.sort_unstable();
        reach.ivs_pairs.dedup();

        let gid = skrifa::GlyphId::new(gid_u32);
        let post_nm = rev.get(&gid).cloned().unwrap_or_default();

        let resolved: Option<(String, &str)> = if let Some(rest) = post_nm.strip_prefix("mj")
            && rest.len() == 6
            && rest.chars().all(|c| c.is_ascii_digit())
            && store.get(&format!("jmj-{rest}")).is_some()
        {
            let kind = if reach.base_cps.is_empty() {
                "ivs_post_jmj"
            } else {
                "post_jmj"
            };
            Some((format!("jmj-{rest}"), kind))
        } else if let Some(kname) = reach.ivs_pairs.iter().find_map(|&(b, vs)| {
            let cand = format!("u{:04x}-u{:04x}", b as u32, vs as u32);
            store.get(&cand).map(|_| cand)
        }) {
            Some((kname, "ivs_u_fallback"))
        } else if let Some(kname) = reach.base_cps.iter().find_map(|&cp| {
            let plain = format!("u{:04x}", cp as u32);
            if store.get(&plain).is_some() {
                return Some(plain);
            }
            let j_var = format!("u{:04x}-j", cp as u32);
            if store.get(&j_var).is_some() {
                return Some(j_var);
            }
            None
        }) {
            Some((kname, "ucp_fallback"))
        } else {
            None
        };

        if let Some((kage_name, prov)) = resolved {
            let out_name = if post_nm.is_empty() {
                format!("gid{gid_u32}")
            } else {
                post_nm
            };
            targets.push(GlyphTarget {
                post_name: out_name,
                kage_name,
                provenance: prov.to_string(),
                base_cps: reach.base_cps,
                ivs_pairs: reach.ivs_pairs,
                ref_advance_width: ipamj_ref.advance_width(gid),
            });
        } else {
            unmatched += 1;
        }
    }

    (targets, unmatched)
}

fn collect_gj_targets(
    store: &MemoryGlyphStore,
    gj_ref: &RefFont,
    ai_match_kinds: &HashMap<String, String>,
) -> (Vec<GlyphTarget>, usize) {
    let rev = gj_ref.reverse_post_names();
    let mut by_gid: BTreeMap<u32, Vec<char>> = BTreeMap::new();
    for (ch, gid) in gj_ref.codepoint_mappings() {
        by_gid.entry(gid.to_u32()).or_default().push(ch);
    }

    let mut targets = Vec::with_capacity(by_gid.len());
    let mut unmatched = 0usize;

    for (gid_u32, mut base_cps) in by_gid {
        base_cps.sort_unstable();
        base_cps.dedup();
        let gid = skrifa::GlyphId::new(gid_u32);
        let post_nm = rev.get(&gid).cloned().unwrap_or_default();

        let resolved: Option<(String, String)> = if let Some(rest) = post_nm.strip_prefix("gj")
            && rest.len() == 6
            && rest.chars().all(|c| c.is_ascii_digit())
            && store.get(&format!("jgj-{rest}")).is_some()
        {
            let kname = format!("jgj-{rest}");
            let prov = ai_match_kinds
                .get(&kname)
                .cloned()
                .unwrap_or_else(|| "post_jgj".to_string());
            Some((kname, prov))
        } else {
            base_cps
                .iter()
                .find_map(|&cp| {
                    let plain = format!("u{:04x}", cp as u32);
                    store.get(&plain).map(|_| plain)
                })
                .map(|kname| (kname, "ucp_fallback".to_string()))
        };

        if let Some((kage_name, prov)) = resolved {
            let out_name = if post_nm.is_empty() {
                format!("gid{gid_u32}")
            } else {
                post_nm
            };
            targets.push(GlyphTarget {
                post_name: out_name,
                kage_name,
                provenance: prov,
                base_cps,
                ivs_pairs: Vec::new(),
                ref_advance_width: gj_ref.advance_width(gid),
            });
        } else {
            unmatched += 1;
        }
    }

    (targets, unmatched)
}

pub(crate) fn collect_mj_kage_names(store: &MemoryGlyphStore, ipamj_ref: &RefFont) -> Vec<String> {
    let (targets, _) = collect_mj_targets(store, ipamj_ref);
    targets.into_iter().map(|t| t.kage_name).collect()
}

pub(crate) fn collect_gj_kage_names(
    store: &MemoryGlyphStore,
    gj_ref: &RefFont,
    ai_match_kinds: &HashMap<String, String>,
) -> Vec<String> {
    let (targets, _) = collect_gj_targets(store, gj_ref, ai_match_kinds);
    targets.into_iter().map(|t| t.kage_name).collect()
}

fn collect_sample_targets(
    store: &MemoryGlyphStore,
    ipamj_ref: Option<&RefFont>,
    acgjm_ref: Option<&RefFont>,
    ai_match_kinds: &HashMap<String, String>,
    limit: usize,
) -> Vec<GlyphTarget> {
    let mut kage_to_target: BTreeMap<String, GlyphTarget> = BTreeMap::new();

    if let Some(ipamj_ref) = ipamj_ref {
        let rev = ipamj_ref.reverse_post_names();
        let sample_chars = [
            '一', '口', '日', '月', '木', '水', '火', '心', '乙', '力', '国', '永', '高', '東',
            '京', '漢', '字', '文', '明', '朝', '法', '行', '政', '鬱', 'A', '1', 'ｱ', '、',
        ];
        for ch in sample_chars {
            if let Some(gid) = ipamj_ref.glyph_id_by_char(ch)
                && let Some(post_nm) = rev.get(&gid)
            {
                let kn_opt = if let Some(rest) = post_nm.strip_prefix("mj") {
                    let cand = format!("jmj-{rest}");
                    store.get(&cand).map(|_| (cand, "post_jmj"))
                } else {
                    let plain = format!("u{:04x}", ch as u32);
                    store.get(&plain).map(|_| (plain, "ucp_fallback"))
                };
                if let Some((kn, prov)) = kn_opt {
                    let ent = kage_to_target
                        .entry(kn.clone())
                        .or_insert_with(|| GlyphTarget {
                            post_name: post_nm.clone(),
                            kage_name: kn,
                            provenance: prov.to_string(),
                            base_cps: Vec::new(),
                            ivs_pairs: Vec::new(),
                            ref_advance_width: ipamj_ref.advance_width(gid),
                        });
                    if !ent.base_cps.contains(&ch) {
                        ent.base_cps.push(ch);
                    }
                }
            }
        }
        let mut bases: Vec<char> = ipamj_ref.ivs_entries().keys().copied().collect();
        bases.sort_unstable();
        let mut ivs_count = 0usize;
        for base in bases {
            if ivs_count >= 25 {
                break;
            }
            if let Some(b_gid) = ipamj_ref.glyph_id_by_char(base)
                && let Some(mj_b) = rev.get(&b_gid)
                && let Some(rest_b) = mj_b.strip_prefix("mj")
            {
                let kn_b = format!("jmj-{rest_b}");
                if store.get(&kn_b).is_some() {
                    let ent = kage_to_target
                        .entry(kn_b.clone())
                        .or_insert_with(|| GlyphTarget {
                            post_name: mj_b.clone(),
                            kage_name: kn_b,
                            provenance: "post_jmj".to_string(),
                            base_cps: Vec::new(),
                            ivs_pairs: Vec::new(),
                            ref_advance_width: ipamj_ref.advance_width(b_gid),
                        });
                    if !ent.base_cps.contains(&base) {
                        ent.base_cps.push(base);
                    }
                }
            }
            for &(vs, v_gid) in &ipamj_ref.ivs_entries()[&base] {
                if let Some(mj_v) = rev.get(&v_gid)
                    && let Some(rest_v) = mj_v.strip_prefix("mj")
                {
                    let kn_v = format!("jmj-{rest_v}");
                    if store.get(&kn_v).is_some() {
                        let ent =
                            kage_to_target
                                .entry(kn_v.clone())
                                .or_insert_with(|| GlyphTarget {
                                    post_name: mj_v.clone(),
                                    kage_name: kn_v,
                                    provenance: "ivs_post_jmj".to_string(),
                                    base_cps: Vec::new(),
                                    ivs_pairs: Vec::new(),
                                    ref_advance_width: ipamj_ref.advance_width(v_gid),
                                });
                        ent.ivs_pairs.push((base, vs));
                        ivs_count += 1;
                    }
                }
            }
        }
        let mj_target = (limit * 3) / 4;
        let mut names: Vec<&str> = store
            .names()
            .filter(|n| n.starts_with("jmj-") && !n.contains('@'))
            .collect();
        names.sort_unstable();
        for kn in names {
            if kage_to_target.len() >= mj_target {
                break;
            }
            let post_nm = format!("mj{}", &kn[4..]);
            kage_to_target
                .entry(kn.to_string())
                .or_insert_with(|| GlyphTarget {
                    post_name: post_nm,
                    kage_name: kn.to_string(),
                    provenance: "post_jmj".to_string(),
                    base_cps: Vec::new(),
                    ivs_pairs: Vec::new(),
                    ref_advance_width: 2048,
                });
        }
    }

    let mut gj_char_map: HashMap<String, char> = HashMap::new();
    if let Some(gj_ref) = acgjm_ref {
        let rev = gj_ref.reverse_post_names();
        for (ch, gid) in gj_ref.codepoint_mappings() {
            if let Some(pnm) = rev.get(&gid) {
                gj_char_map.entry(pnm.clone()).or_insert(ch);
            }
        }
    }
    let mut gj_names: Vec<&str> = store
        .names()
        .filter(|n| n.starts_with("jgj-") && !n.contains('@'))
        .collect();
    gj_names.sort_unstable();
    for kn in gj_names {
        if kage_to_target.len() >= limit {
            break;
        }
        let post_nm = format!("gj{}", &kn[4..]);
        let cps = gj_char_map.get(&post_nm).copied().into_iter().collect();
        let prov = ai_match_kinds
            .get(kn)
            .cloned()
            .unwrap_or_else(|| "post_jgj".to_string());
        kage_to_target
            .entry(kn.to_string())
            .or_insert_with(|| GlyphTarget {
                post_name: post_nm,
                kage_name: kn.to_string(),
                provenance: prov,
                base_cps: cps,
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
    }

    if kage_to_target.is_empty() {
        let mut names: Vec<&str> = store
            .names()
            .filter(|n| n.starts_with('u') && !n.contains('@'))
            .collect();
        names.sort_unstable();
        for kn in names.into_iter().take(limit) {
            kage_to_target.insert(
                kn.to_string(),
                GlyphTarget {
                    post_name: kn.to_string(),
                    kage_name: kn.to_string(),
                    provenance: "ucp_fallback".to_string(),
                    base_cps: Vec::new(),
                    ivs_pairs: Vec::new(),
                    ref_advance_width: 2048,
                },
            );
        }
    }

    kage_to_target.into_values().take(limit).collect()
}

fn apply_overlay_to_targets(targets: &mut Vec<GlyphTarget>, overlay: &[OverlayEntry]) {
    if overlay.is_empty() {
        return;
    }
    let _existing_cps: HashSet<char> = targets
        .iter()
        .flat_map(|t| t.base_cps.iter().copied())
        .collect();
    for ov in overlay {
        let mut matched_kage = false;
        for t in targets.iter_mut() {
            if t.kage_name == ov.kage_name() {
                t.provenance = "overlay".to_string();
                matched_kage = true;
            }
            if let Some(cp) = ov.codepoint {
                t.base_cps.retain(|c| *c != cp);
            }
        }
        if let Some(cp) = ov.codepoint {
            targets.push(GlyphTarget {
                post_name: ov.name.clone(),
                kage_name: ov.name.clone(),
                provenance: "overlay".to_string(),
                base_cps: vec![cp],
                ivs_pairs: Vec::new(),
                ref_advance_width: if is_halfwidth_candidate(cp, 2048) {
                    1024
                } else {
                    2048
                },
            });
        } else if !matched_kage && targets.is_empty() {
            targets.push(GlyphTarget {
                post_name: ov.name.clone(),
                kage_name: ov.name.clone(),
                provenance: "overlay".to_string(),
                base_cps: Vec::new(),
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
        }
    }
}

fn tag_overlay_provenance(targets: &mut [GlyphTarget], overlay: &[OverlayEntry]) {
    if overlay.is_empty() {
        return;
    }
    let names: HashSet<&str> = overlay.iter().map(|ov| ov.kage_name()).collect();
    for t in targets.iter_mut() {
        if names.contains(t.kage_name.as_str()) {
            t.provenance = "overlay".to_string();
        }
    }
}

trait OverlayExt {
    fn kage_name(&self) -> &str;
}
impl OverlayExt for OverlayEntry {
    fn kage_name(&self) -> &str {
        &self.name
    }
}

fn uses_versioned_history<S: GlyphStore + ?Sized>(store: &S, root_name: &str) -> bool {
    let mut stack = Vec::new();
    let mut visited = HashSet::new();
    if let Some((root_key, raw)) = store.get_resolved(root_name) {
        if root_key.contains('@') {
            return true;
        }
        visited.insert(root_key.to_string());
        if let Ok(doc) = parse_kage_doc(raw) {
            for entry in doc.entries {
                if let KageEntry::Component(c) = entry {
                    if c.name.contains('@') {
                        return true;
                    }
                    stack.push((c.name, 1usize));
                }
            }
        }
    }
    while let Some((name, depth)) = stack.pop() {
        if depth > 12 || !visited.insert(name.clone()) {
            continue;
        }
        let raw = match store.resolve_component(&name) {
            ComponentLookup::Direct { resolved_key, kage } => {
                if resolved_key.contains('@') {
                    return true;
                }
                kage
            }
            ComponentLookup::Substituted {
                target_resolved_key,
                kage,
                ..
            } => {
                if target_resolved_key.contains('@') {
                    return true;
                }
                kage
            }
            ComponentLookup::MissingSubstitutionTarget { .. } | ComponentLookup::Missing => {
                continue;
            }
        };
        let Ok(doc) = parse_kage_doc(raw) else {
            continue;
        };
        for entry in doc.entries {
            if let KageEntry::Component(c) = entry {
                if c.name.contains('@') {
                    return true;
                }
                stack.push((c.name, depth + 1));
            }
        }
    }
    false
}

#[inline]
fn is_combining_zero_width(ch: char, ref_aw: u16) -> bool {
    ref_aw == 0
        && matches!(
            ch as u32,
            0x0300..=0x036F | 0x1DC0..=0x1DFF | 0x20D0..=0x20FF | 0xFE20..=0xFE2F | 0x3099..=0x309A
        )
}

#[inline]
fn is_halfwidth_candidate(ch: char, ref_aw: u16) -> bool {
    let cp = ch as u32;
    matches!(
        cp,
        0x0020..=0x007E | 0x00A0..=0x036F | 0xFF61..=0xFFDC | 0xFFE8..=0xFFEE
    ) || (ref_aw < 1500 && !matches!(cp, 0x3000..=0x303F | 0xFF01..=0xFF60))
}

fn determine_advance_width(target: &GlyphTarget, path: &BezPath, upem: u16) -> u16 {
    let Some(&ch) = target.base_cps.first() else {
        return upem;
    };
    if is_combining_zero_width(ch, target.ref_advance_width) {
        return 0;
    }
    let hw = is_halfwidth_candidate(ch, target.ref_advance_width);
    if !hw {
        return upem;
    }
    if path.elements().is_empty() || path.bounding_box().x1 <= 108.0 {
        upem / 2
    } else {
        upem
    }
}

fn translate_bezpath_x(path: &mut BezPath, dx: f64) {
    if dx.abs() > 1e-9 {
        path.apply_affine(kurbo::Affine::translate((dx, 0.0)));
    }
}

fn translate_bezpath_y(path: &mut BezPath, dy: f64) {
    if dy.abs() > 1e-9 {
        path.apply_affine(kurbo::Affine::translate((0.0, dy)));
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum LatinBaselineKind {
    Flat,
    Round,
    UniformShift,
}

const GLYPHWIKI_LATIN_BASELINE_KAGE: f64 = 172.2;
const LATIN_ROUND_OVERSHOOT_KAGE: f64 = 1.4;

fn classify_latin_baseline(ch: char) -> Option<LatinBaselineKind> {
    match ch {
        'A' | 'B' | 'D' | 'E' | 'F' | 'H' | 'I' | 'K' | 'L' | 'M' | 'N' | 'P' | 'R' | 'T' | 'V'
        | 'W' | 'X' | 'Y' | 'Z' | 'b' | 'd' | 'f' | 'h' | 'i' | 'k' | 'l' | 'm' | 'n' | 'r'
        | 'v' | 'w' | 'x' | 'z' | '1' | '2' | '4' | '7' | '.' | '!' | '?' | ':' => {
            Some(LatinBaselineKind::Flat)
        }
        'C' | 'G' | 'J' | 'O' | 'S' | 'U' | 'a' | 'c' | 'e' | 'o' | 's' | 't' | 'u' | '0'
        | '3' | '5' | '6' | '8' | '9' => Some(LatinBaselineKind::Round),
        '\u{0021}'..='\u{007E}' | '\u{00A1}'..='\u{024F}' | '\u{2018}'..='\u{201D}' => {
            Some(LatinBaselineKind::UniformShift)
        }
        _ => None,
    }
}

#[inline]
fn latin_baseline_kage_for_metrics(upem: u16, ascender: i16) -> f64 {
    200.0 * f64::from(ascender) / f64::from(upem)
}

fn compute_latin_baseline_dy(ch: char, y1_kage: f64, baseline_kage: f64) -> f64 {
    match classify_latin_baseline(ch) {
        Some(LatinBaselineKind::Flat) if (135.0..=192.0).contains(&y1_kage) => {
            (baseline_kage - y1_kage).clamp(-10.0, 24.0)
        }
        Some(LatinBaselineKind::Round) if (135.0..=192.0).contains(&y1_kage) => {
            (baseline_kage + LATIN_ROUND_OVERSHOOT_KAGE - y1_kage).clamp(-10.0, 24.0)
        }
        Some(LatinBaselineKind::UniformShift) if y1_kage <= 208.0 => {
            (baseline_kage - GLYPHWIKI_LATIN_BASELINE_KAGE).clamp(-6.0, 8.0)
        }
        _ => 0.0,
    }
}

fn adjust_glyph_metrics_for_latin(
    target: &GlyphTarget,
    path: &mut BezPath,
    upem: u16,
    ascender: i16,
    latin_metrics: CliLatinMetrics,
) -> u16 {
    let base_aw = determine_advance_width(target, path, upem);
    if latin_metrics == CliLatinMetrics::Halfwidth {
        return base_aw;
    }
    let Some(&ch) = target.base_cps.first() else {
        return base_aw;
    };
    if is_combining_zero_width(ch, target.ref_advance_width) {
        return base_aw;
    }
    if target.base_cps.iter().any(|&c| {
        let u = c as u32;
        u >= 0x3000 || (0xFF01..=0xFF60).contains(&u)
    }) {
        return base_aw;
    }

    let upem_f = f64::from(upem);
    let baseline_kage = latin_baseline_kage_for_metrics(upem, ascender);
    if ch == ' ' || ch == '\u{00A0}' {
        return (0.28 * upem_f).round() as u16;
    }
    if ch.is_ascii_digit() {
        let hw = upem / 2;
        if !path.elements().is_empty() {
            let scale = upem_f / 200.0;
            let bb = path.bounding_box();
            let dy = compute_latin_baseline_dy(ch, bb.y1, baseline_kage);
            translate_bezpath_y(path, dy);
            let x0_em = bb.x0 * scale;
            let x1_em = bb.x1 * scale;
            let hw_f = f64::from(hw);
            if x0_em < 0.0 || x1_em > hw_f {
                let ink_w_em = x1_em - x0_em;
                let target_x0_em = ((hw_f - ink_w_em) * 0.5).max(0.0);
                translate_bezpath_x(path, (target_x0_em - x0_em) / scale);
            }
        }
        return hw;
    }

    let cp = ch as u32;
    let is_prop_target = (0x0021..=0x007E).contains(&cp)
        || (((0x00A1..=0x024F).contains(&cp) || (0x2018..=0x201D).contains(&cp))
            && base_aw < upem);
    if !is_prop_target || path.elements().is_empty() {
        return base_aw;
    }

    let scale = upem_f / 200.0;
    let bb = path.bounding_box();
    let x0_em = bb.x0 * scale;
    let x1_em = bb.x1 * scale;
    let ink_w_em = x1_em - x0_em;
    if ink_w_em <= 0.0 || ink_w_em > 0.92 * upem_f {
        return base_aw;
    }

    let (lsb_r, rsb_r) = match ch {
        '_' => (0.0, 0.0),
        '(' | '[' | '{' => (0.065, 0.035),
        ')' | ']' | '}' => (0.035, 0.065),
        '!' | '\'' | '"' | ',' | '.' | ':' | ';' | '|' | '`' | '\u{2018}'..='\u{201D}' => {
            (0.065, 0.065)
        }
        'I' | 'i' | 'j' | 'l' => (0.055, 0.055),
        'A' | 'M' | 'V' | 'W' | 'X' | 'Y' | 'm' | 'n' | 'v' | 'w' | 'y' => (0.040, 0.040),
        _ => (0.048, 0.048),
    };
    let lsb_em = (lsb_r * upem_f).round();
    let rsb_em = (rsb_r * upem_f).round();
    let dy = compute_latin_baseline_dy(ch, bb.y1, baseline_kage);
    translate_bezpath_y(path, dy);
    translate_bezpath_x(path, (lsb_em - x0_em) / scale);
    (lsb_em + ink_w_em + rsb_em).round().clamp(1.0, upem_f) as u16
}

struct RenderedTarget {
    target: GlyphTarget,
    entry: GlyphEntry,
    used_history: bool,
    missing_refs: bool,
    empty_path: bool,
    overlap_removed: bool,
    overlap_fallback: bool,
    expanded: ExpandResult,
}

fn split_targets_into_chunks(targets: Vec<GlyphTarget>) -> Vec<Vec<GlyphTarget>> {
    if targets.len() <= MAX_ENTRIES_PER_TTF {
        return vec![targets];
    }

    // Group IVS variants with their base character's target so Format 14 pairs stay co-located.
    let mut base_char_to_group: HashMap<char, usize> = HashMap::new();
    let mut groups: Vec<Vec<GlyphTarget>> = Vec::new();
    let mut ungrouped_ivs: Vec<GlyphTarget> = Vec::new();

    for t in targets {
        if !t.base_cps.is_empty() {
            let idx = groups.len();
            for &ch in &t.base_cps {
                base_char_to_group.entry(ch).or_insert(idx);
            }
            groups.push(vec![t]);
        } else {
            ungrouped_ivs.push(t);
        }
    }
    for t in ungrouped_ivs {
        if let Some(&(base, _)) = t.ivs_pairs.first()
            && let Some(&gidx) = base_char_to_group.get(&base)
        {
            groups[gidx].push(t);
        } else {
            groups.push(vec![t]);
        }
    }

    let mut chunks: Vec<Vec<GlyphTarget>> = Vec::new();
    let mut current: Vec<GlyphTarget> = Vec::new();
    for g in groups {
        if g.len() > MAX_ENTRIES_PER_TTF {
            if !current.is_empty() {
                chunks.push(std::mem::take(&mut current));
            }
            for sub in g.chunks(MAX_ENTRIES_PER_TTF) {
                chunks.push(sub.to_vec());
            }
            continue;
        }
        if current.len() + g.len() > MAX_ENTRIES_PER_TTF {
            chunks.push(std::mem::take(&mut current));
        }
        current.extend(g);
    }
    if !current.is_empty() {
        chunks.push(current);
    }
    chunks
}

const SYNTH_ROTATE90_VERT_CHARS: &[char] = &[
    '\u{3030}', // 〰 WAVY DASH (UAX #50 Tr)
    '\u{FF1B}', // ； FULLWIDTH SEMICOLON (UAX #50 Tr)
];

#[inline]
fn is_excluded_uax50_rotated_vert(ch: char) -> bool {
    matches!(
        ch as u32,
        0x2010..=0x2014 // ‐ ‑ ‒ – — (Western hyphens/dashes, vo=R; keeps JIS U+2015 ―)
        | 0x2018..=0x201D // ‘ ’ ‚ ‛ “ ” (Western quotes, vo=R)
        | 0x239B..=0x23B1 // ⎛..⎱ math bracket/parenthesis pieces (vo=R)
    )
}

#[inline]
fn entry_has_non_vertical_shared_cp(entry: &GlyphEntry) -> bool {
    // Never substitute a GID shared with ASCII, Latin modifier letters, or combining marks.
    entry.codepoints.iter().any(|&c| (c as u32) <= 0x036F)
}

fn rotate_kage_path_90cw(path: &BezPath) -> BezPath {
    let rot = |p: Point| Point::new(200.0 - p.y, p.x);
    let mut out = BezPath::new();
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => out.move_to(rot(p)),
            PathEl::LineTo(p) => out.line_to(rot(p)),
            PathEl::QuadTo(p1, p2) => out.quad_to(rot(p1), rot(p2)),
            PathEl::CurveTo(p1, p2, p3) => out.curve_to(rot(p1), rot(p2), rot(p3)),
            PathEl::ClosePath => out.close_path(),
        }
    }
    out
}

fn allocate_vert_post_name(base_post: &str, used_post_names: &mut HashSet<String>) -> String {
    let mut cand = format!("{base_post}.vert");
    if used_post_names.insert(cand.clone()) {
        return cand;
    }
    let mut n = 1usize;
    loop {
        cand = format!("{base_post}.vert_{n}");
        if used_post_names.insert(cand.clone()) {
            return cand;
        }
        n += 1;
    }
}

struct VertKageCandidate {
    base_idx: usize,
    base_post: String,
    path: BezPath,
    has_overlaps: Option<bool>,
    overlap_removed: bool,
    overlap_fallback: bool,
    used_history: bool,
}

#[allow(clippy::too_many_arguments)]
fn collect_vertical_alternates(
    store: &MemoryGlyphStore,
    active_profile: Option<&ResolvedPartProfile>,
    render_cfg: &StyleRenderConfig,
    upem: u16,
    remove_overlaps: bool,
    entries: &mut Vec<GlyphEntry>,
    used_post_names: &mut HashSet<String>,
    provenance_counts: &mut BTreeMap<String, usize>,
    fullwidth_glyphs: &mut usize,
    versioned_history_glyphs: &mut usize,
    overlap_removed_count: &mut usize,
    overlap_fallback_count: &mut usize,
    overlap_fallback_samples: &mut Vec<String>,
) -> (Vec<VerticalSubstitution>, usize) {
    let mut cp_to_entry: BTreeMap<char, (String, usize)> = BTreeMap::new();
    for (idx, entry) in entries.iter().enumerate() {
        for &ch in &entry.codepoints {
            cp_to_entry
                .entry(ch)
                .or_insert_with(|| (entry.name.clone(), idx));
        }
    }
    if cp_to_entry.is_empty() {
        return (Vec::new(), 0);
    }

    let mut vertical_subs: Vec<VerticalSubstitution> = Vec::new();
    let mut mapped_base_indices: HashSet<usize> = HashSet::new();
    let mut vertical_glyphs_added = 0usize;

    // Source A: GlyphWiki u{cp:04x}-vert KAGE definitions rendered through the active style
    // (UAX #50 Tu/Tr/U + the 4 JIS R exceptions U+2015/2025/2026/FF1D, guarding shared GIDs).
    let kage_candidates: Vec<(usize, String, String)> = {
        let gs = ProfiledGlyphStore::new(store, active_profile);
        cp_to_entry
            .iter()
            .filter_map(|(&ch, (base_post, base_idx))| {
                if is_excluded_uax50_rotated_vert(ch)
                    || entry_has_non_vertical_shared_cp(&entries[*base_idx])
                {
                    return None;
                }
                let kname = format!("u{:04x}-vert", ch as u32);
                gs.get(&kname)
                    .map(|_| (*base_idx, base_post.clone(), kname))
            })
            .collect()
    };

    let rendered_kage: Vec<VertKageCandidate> = kage_candidates
        .into_par_iter()
        .filter_map(|(base_idx, base_post, kname)| {
            let gs = ProfiledGlyphStore::new(store, active_profile);
            let exp = expand_glyph(&gs, &kname, 12);
            if !exp.missing_refs.is_empty() {
                return None;
            }
            let used_history = uses_versioned_history(&gs, &kname);
            let raw = render_cfg.render(&exp).ok()?;
            if raw.elements().is_empty() {
                return None;
            }
            let bb = raw.bounding_box();
            if bb.x0 < -25.0 || bb.x1 > 225.0 || bb.y0 < -25.0 || bb.y1 > 225.0 {
                return None;
            }
            let (path, has_overlaps, overlap_removed, overlap_fallback) = if remove_overlaps {
                let (cleaned, ok) = remove_overlaps_checked(&raw);
                if ok {
                    (cleaned, Some(false), true, false)
                } else {
                    (cleaned, Some(true), false, true)
                }
            } else {
                (raw, None, false, false)
            };
            if path.elements().is_empty() {
                return None;
            }
            Some(VertKageCandidate {
                base_idx,
                base_post,
                path,
                has_overlaps,
                overlap_removed,
                overlap_fallback,
                used_history,
            })
        })
        .collect();

    for cand in rendered_kage {
        if entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        if !mapped_base_indices.insert(cand.base_idx) {
            continue;
        }
        let vert_post = allocate_vert_post_name(&cand.base_post, used_post_names);
        if cand.used_history {
            *versioned_history_glyphs += 1;
        }
        if cand.overlap_removed {
            *overlap_removed_count += 1;
        }
        if cand.overlap_fallback {
            *overlap_fallback_count += 1;
            if overlap_fallback_samples.len() < 50 {
                overlap_fallback_samples.push(vert_post.clone());
            }
        }
        entries.push(GlyphEntry {
            name: vert_post.clone(),
            path: cand.path,
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: cand.has_overlaps,
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: cand.base_post,
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_kage".to_string())
            .or_insert(0) += 1;
    }

    // Source B: Synthesized 90 deg CW rotated Japanese fullwidth Tr symbols without uXXXX-vert.
    for &ch in SYNTH_ROTATE90_VERT_CHARS {
        if entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        let Some((base_post, base_idx)) = cp_to_entry.get(&ch) else {
            continue;
        };
        if mapped_base_indices.contains(base_idx)
            || entry_has_non_vertical_shared_cp(&entries[*base_idx])
        {
            continue;
        }
        let rot = rotate_kage_path_90cw(&entries[*base_idx].path);
        if rot.elements().is_empty() {
            continue;
        }
        mapped_base_indices.insert(*base_idx);
        let vert_post = allocate_vert_post_name(base_post, used_post_names);
        let base_overlaps = entries[*base_idx].has_overlaps;
        entries.push(GlyphEntry {
            name: vert_post.clone(),
            path: rot,
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: base_overlaps,
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: base_post.clone(),
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_rot90".to_string())
            .or_insert(0) += 1;
    }

    (vertical_subs, vertical_glyphs_added)
}

fn maybe_write_woff2(
    out_path: Option<&Path>,
    font_bytes: &[u8],
    expected_cmap_gids: &[(char, u16)],
    expected_ivs_gids: &[(char, char, u16)],
    woff2: bool,
    woff2_quality: u8,
    verify: bool,
) -> Result<(Option<String>, Option<usize>), Box<dyn std::error::Error>> {
    if !woff2 {
        return Ok((None, None));
    }
    let Some(sfnt_path) = out_path else {
        return Ok((None, None));
    };
    let q = woff2_quality.clamp(1, 11);
    let woff2_path = sfnt_path.with_extension("woff2");
    let wt0 = Instant::now();
    let woff2_bytes = crate::woff2_io::encode_sfnt_to_woff2(font_bytes, q)?;
    if let Some(parent) = woff2_path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    fs::write(&woff2_path, &woff2_bytes)?;
    let w_elapsed = wt0.elapsed().as_secs_f64();
    let ratio = if font_bytes.is_empty() {
        100.0
    } else {
        100.0 * woff2_bytes.len() as f64 / font_bytes.len() as f64
    };
    if verify {
        let roundtrip_sfnt = crate::woff2_io::decode_woff2_to_sfnt(&woff2_bytes)?;
        let rep = verify_font_with_gids(&roundtrip_sfnt, expected_cmap_gids, expected_ivs_gids)?;
        let var_bad = rep
            .variable
            .as_ref()
            .is_some_and(|vr| vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0);
        if rep.checked_cmap_failed > 0
            || rep.checked_ivs_failed > 0
            || rep.outline_draw_errors > 0
            || rep.hinted_draw_errors > 0
            || rep.non_finite_coords > 0
            || var_bad
        {
            return Err(format!(
                "WOFF2 roundtrip verification failed for {}: cmap_failed={}, ivs_failed={}, draw_errors={}, hinted_draw_errors={}, non_finite={}, var_bad={var_bad}",
                woff2_path.display(),
                rep.checked_cmap_failed,
                rep.checked_ivs_failed,
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }
    }
    println!(
        "  Packed {} (q={}, {} -> {} bytes, {:.1}%, {:.2}s{})",
        woff2_path.display(),
        q,
        font_bytes.len(),
        woff2_bytes.len(),
        ratio,
        w_elapsed,
        if verify { ", roundtrip verified" } else { "" }
    );
    Ok((Some(woff2_path.display().to_string()), Some(woff2_bytes.len())))
}

pub fn parse_font_revision_from_version_str(version_str: &str) -> Option<f64> {
    for raw in version_str.split(|c: char| c.is_whitespace() || matches!(c, '/' | ',' | ';')) {
        let bare = raw.trim_matches(|c: char| matches!(c, '(' | ')' | '[' | ']'));
        let bare = bare.strip_prefix("bunsen-").unwrap_or(bare);
        let bare = bare
            .strip_prefix('v')
            .or_else(|| bare.strip_prefix('V'))
            .unwrap_or(bare);
        let mut parts = bare.split('.');
        let (Some(maj_s), Some(min_s)) = (parts.next(), parts.next()) else {
            continue;
        };
        let pat_s = parts.next();
        if parts.next().is_some() {
            continue;
        }
        if maj_s.is_empty()
            || min_s.is_empty()
            || !maj_s.bytes().all(|b| b.is_ascii_digit())
            || !min_s.bytes().all(|b| b.is_ascii_digit())
            || pat_s.is_some_and(|p| p.is_empty() || !p.bytes().all(|b| b.is_ascii_digit()))
        {
            continue;
        }
        let major: u32 = maj_s.parse().ok()?;
        let minor: u32 = min_s.parse().ok()?;
        let patch: u32 = pat_s.and_then(|p| p.parse().ok()).unwrap_or(0);
        let rev = if minor < 10 {
            major as f64 + (minor as f64) * 0.1 + (patch.min(99) as f64) * 0.001
        } else {
            major as f64 + (minor.min(999) as f64) * 0.001
        };
        return Some(rev);
    }
    None
}

fn resolve_font_revision(style: CliStyle, version_str: &str, explicit: bool) -> f64 {
    let default_rev = match style {
        CliStyle::Mincho => 0.5,
        CliStyle::Gothic => 0.3,
    };
    if explicit {
        parse_font_revision_from_version_str(version_str).unwrap_or(default_rev)
    } else {
        default_rev
    }
}

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
fn build_single_volume(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    active_profile: Option<&ResolvedPartProfile>,
    validation_diagnostics: &[ProfileDiagnostic],
    render_cfg: &StyleRenderConfig,
    style: CliStyle,
    format: CliFontFormat,
    tt_hinting: CliTrueTypeHinting,
    cff_hinting: CliCffHinting,
    cff_keying: CliCffKeying,
    cff_simplify: bool,
    cff_subroutinize: bool,
    woff2: bool,
    woff2_quality: u8,
    vertical: CliVerticalMode,
    gpos_mode: CliGposMode,
    latin_metrics: CliLatinMetrics,
    set_kind: &str,
    volume_name: &str,
    out_ttf: Option<&Path>,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    remove_overlaps: bool,
    verify: bool,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    build_single_volume_with_revision(
        store,
        ai_frozen,
        active_profile,
        validation_diagnostics,
        render_cfg,
        style,
        format,
        tt_hinting,
        cff_hinting,
        cff_keying,
        cff_simplify,
        cff_subroutinize,
        woff2,
        woff2_quality,
        vertical,
        gpos_mode,
        latin_metrics,
        set_kind,
        volume_name,
        out_ttf,
        targets,
        unmatched_count,
        family_en,
        family_ja,
        version_str,
        remove_overlaps,
        verify,
        None,
    )
}

#[allow(clippy::too_many_arguments)]
fn build_single_volume_with_revision(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    active_profile: Option<&ResolvedPartProfile>,
    validation_diagnostics: &[ProfileDiagnostic],
    render_cfg: &StyleRenderConfig,
    style: CliStyle,
    format: CliFontFormat,
    tt_hinting: CliTrueTypeHinting,
    cff_hinting: CliCffHinting,
    cff_keying: CliCffKeying,
    cff_simplify: bool,
    cff_subroutinize: bool,
    woff2: bool,
    woff2_quality: u8,
    vertical: CliVerticalMode,
    gpos_mode: CliGposMode,
    latin_metrics: CliLatinMetrics,
    set_kind: &str,
    volume_name: &str,
    out_ttf: Option<&Path>,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    remove_overlaps: bool,
    verify: bool,
    font_revision_override: Option<f64>,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    let t0 = Instant::now();
    let total_targets = targets.len();
    let done = AtomicUsize::new(0);
    let finish_opts = render_cfg.finish_options();
    let finish_terminals_changed = AtomicUsize::new(0);
    let finish_feet_changed = AtomicUsize::new(0);
    let finish_crossbar_changed = AtomicUsize::new(0);
    let metrics = format.metrics();
    let upem = metrics.units_per_em;
    let out_label = out_ttf
        .map(|p| p.display().to_string())
        .unwrap_or_else(|| format!("(in-memory:{volume_name})"));

    println!(
        "Rendering {} {} ({}, {}, tt_hinting={}, cff_hinting={}, cff_keying={}, cff_simplify={}, cff_subr={}, finish={}, vertical={}, gpos={}, latin={}) glyphs -> {} (remove_overlaps={remove_overlaps})...",
        total_targets,
        volume_name,
        match style {
            CliStyle::Mincho => "mincho",
            CliStyle::Gothic => "gothic",
        },
        format.volume_ext(),
        tt_hinting.as_str(),
        cff_hinting.as_str(),
        cff_keying.as_str(),
        cff_simplify,
        cff_subroutinize,
        finish_opts.mode.as_str(),
        vertical.as_str(),
        gpos_mode.as_str(),
        latin_metrics.as_str(),
        out_label
    );

    let rendered: Vec<RenderedTarget> = targets
        .into_par_iter()
        .map(|target| -> Result<RenderedTarget, String> {
            let glyph_store = if target.provenance.starts_with("ai_")
                && let Some(frozen) = ai_frozen.filter(|f| f.get(&target.kage_name).is_some())
            {
                ProfiledGlyphStore::new(frozen, None)
            } else {
                ProfiledGlyphStore::new(store, active_profile)
            };
            let exp = expand_glyph(&glyph_store, &target.kage_name, 12);
            let missing_refs = !exp.missing_refs.is_empty();
            let used_history = uses_versioned_history(&glyph_store, &target.kage_name);
            let (raw, f_tel) = render_cfg.render_with_telemetry(&exp)?;
            if f_tel.terminals_changed > 0 {
                finish_terminals_changed.fetch_add(f_tel.terminals_changed, Ordering::Relaxed);
            }
            if f_tel.feet_changed > 0 {
                finish_feet_changed.fetch_add(f_tel.feet_changed, Ordering::Relaxed);
            }
            if f_tel.crossbar_changed > 0 {
                finish_crossbar_changed.fetch_add(f_tel.crossbar_changed, Ordering::Relaxed);
            }
            let empty_raw = raw.elements().is_empty();

            let (mut path, has_overlaps_flag, overlap_removed, overlap_fallback) =
                if remove_overlaps && !empty_raw {
                    let (cleaned, ok) = remove_overlaps_checked(&raw);
                    if ok {
                        (cleaned, Some(false), true, false)
                    } else {
                        (cleaned, Some(true), false, true)
                    }
                } else {
                    (raw, None, false, false)
                };
            let aw = adjust_glyph_metrics_for_latin(
                &target,
                &mut path,
                upem,
                metrics.ascender,
                latin_metrics,
            );

            let empty_path = path.elements().is_empty();
            let entry = GlyphEntry {
                name: target.post_name.clone(),
                path,
                codepoints: target.base_cps.clone(),
                advance_width: Some(aw),
                advance_height: Some(upem),
                has_overlaps: has_overlaps_flag,
            };

            let n = done.fetch_add(1, Ordering::Relaxed) + 1;
            if n.is_multiple_of(10_000) || n == total_targets {
                println!("  {volume_name}: rendered {n}/{total_targets}");
            }

            Ok(RenderedTarget {
                target,
                entry,
                used_history,
                missing_refs,
                empty_path,
                overlap_removed,
                overlap_fallback,
                expanded: exp,
            })
        })
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| -> Box<dyn std::error::Error> { e.into() })?;

    let mut entries: Vec<GlyphEntry> = Vec::with_capacity(rendered.len());
    let mut ivs_list: Vec<IvsMapping> = Vec::new();
    let mut expected_cmap_gids: Vec<(char, u16)> = Vec::new();
    let mut expected_ivs_gids: Vec<(char, char, u16)> = Vec::new();
    let mut seen_cps: HashSet<char> = HashSet::new();
    let mut seen_ivs: HashSet<(char, char)> = HashSet::new();
    let mut used_post_names: HashSet<String> = HashSet::new();
    used_post_names.insert(".notdef".to_string());

    let mut provenance_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut halfwidth_glyphs = 0usize;
    let mut fullwidth_glyphs = 0usize;
    let mut zero_or_other_width_glyphs = 0usize;
    let mut empty_glyphs = 0usize;
    let mut versioned_history_glyphs = 0usize;
    let mut missing_ref_glyphs = 0usize;
    let mut overlap_removed_count = 0usize;
    let mut overlap_fallback_count = 0usize;
    let mut overlap_fallback_samples: Vec<String> = Vec::new();
    let mut subst_builder =
        active_profile.map(|prof| SubstitutionImpactBuilder::new(prof, 12, false));

    if unmatched_count > 0 {
        provenance_counts.insert("unmatched_skipped".to_string(), unmatched_count);
    }

    for mut item in rendered {
        if let Some(ref mut sb) = subst_builder {
            sb.record(&item.target.kage_name, &item.expanded);
        }
        let gid = (entries.len() + 1) as u16;
        if !used_post_names.insert(item.entry.name.clone()) {
            let mut cand = format!("{}.{gid}", item.entry.name);
            let mut n = 1usize;
            while !used_post_names.insert(cand.clone()) {
                n += 1;
                cand = format!("{}.{gid}_{n}", item.entry.name);
            }
            item.entry.name = cand;
        }
        let post_nm = item.entry.name.clone();

        *provenance_counts
            .entry(item.target.provenance.clone())
            .or_insert(0) += 1;
        if item.used_history {
            versioned_history_glyphs += 1;
        }
        if item.missing_refs {
            missing_ref_glyphs += 1;
        }
        if item.empty_path {
            empty_glyphs += 1;
        }
        if item.overlap_removed {
            overlap_removed_count += 1;
        }
        if item.overlap_fallback {
            overlap_fallback_count += 1;
            if overlap_fallback_samples.len() < 50 {
                overlap_fallback_samples.push(post_nm.clone());
            }
        }

        let hw = upem / 2;
        match item.entry.advance_width {
            Some(w) if w == hw => halfwidth_glyphs += 1,
            Some(w) if w == upem => fullwidth_glyphs += 1,
            None => fullwidth_glyphs += 1,
            Some(_) => zero_or_other_width_glyphs += 1,
        }

        let mut dedup_cps = Vec::new();
        for ch in item.entry.codepoints {
            if seen_cps.insert(ch) {
                dedup_cps.push(ch);
                expected_cmap_gids.push((ch, gid));
            }
        }
        item.entry.codepoints = dedup_cps;

        for (base, vs) in item.target.ivs_pairs {
            if seen_ivs.insert((base, vs)) {
                expected_ivs_gids.push((base, vs, gid));
                ivs_list.push(IvsMapping {
                    base,
                    selector: vs,
                    glyph_name: post_nm.clone(),
                });
            }
        }

        entries.push(item.entry);
    }

    let (vertical_substitutions, vertical_glyphs_added) = match vertical {
        CliVerticalMode::Auto => collect_vertical_alternates(
            store,
            active_profile,
            render_cfg,
            upem,
            remove_overlaps,
            &mut entries,
            &mut used_post_names,
            &mut provenance_counts,
            &mut fullwidth_glyphs,
            &mut versioned_history_glyphs,
            &mut overlap_removed_count,
            &mut overlap_fallback_count,
            &mut overlap_fallback_samples,
        ),
        CliVerticalMode::None => (Vec::new(), 0),
    };
    let vertical_subst_count = vertical_substitutions.len();
    let gpos = match gpos_mode {
        CliGposMode::Auto => crate::gpos_gen::collect_gpos_spec(
            &entries,
            &vertical_substitutions,
            &metrics,
            latin_metrics == CliLatinMetrics::Proportional,
        ),
        CliGposMode::None => moji_kage_font::GposSpec::default(),
    };

    let (panose, default_font_revision) = match style {
        CliStyle::Mincho => ([2, 2, 5, 0, 0, 0, 0, 0, 0, 0], 0.5),
        CliStyle::Gothic => ([2, 11, 5, 0, 0, 0, 0, 0, 0, 0], 0.3),
    };
    let font_revision = font_revision_override.unwrap_or(default_font_revision);
    let (style_name, weight_class) = render_cfg.metadata();
    let font_opts = FontBuildOptions {
        weight_class,
        family_name: family_en.clone(),
        style_name: style_name.to_owned(),
        family_name_ja: family_ja.clone(),
        style_name_ja: family_ja.as_ref().map(|_| style_name.to_owned()),
        version_str: version_str.clone(),
        metrics,
        panose,
        font_revision,
        has_overlaps: !remove_overlaps,
        tt_hinting: tt_hinting.tt_hinting(),
        cff_hinting: cff_hinting.cff_hinting(),
        cff_keying: cff_keying.cff_keying(),
        cff_simplify,
        cff_subroutinize,
        emit_vorg: true,
        vertical_substitutions,
        gpos,
        ..Default::default()
    };

    let font_bytes = if weight_class != 400 && matches!(format.font_format(), FontFormat::Otf) {
        moji_kage_font::build_otf_with_retrace_trim(&entries, &ivs_list, &font_opts)?
    } else {
        build_font(&entries, &ivs_list, &font_opts, format.font_format())?
    };
    if let Some(out_path) = out_ttf {
        if let Some(parent) = out_path.parent()
            && !parent.as_os_str().is_empty()
        {
            fs::create_dir_all(parent)?;
        }
        fs::write(out_path, &font_bytes)?;
    }

    let (woff2_path, woff2_bytes) = maybe_write_woff2(
        out_ttf,
        &font_bytes,
        &expected_cmap_gids,
        &expected_ivs_gids,
        woff2,
        woff2_quality,
        verify,
    )?;

    let mut verification_report = None;
    let mut raster_parity_report = None;

    if verify {
        let rep = verify_font_with_gids(&font_bytes, &expected_cmap_gids, &expected_ivs_gids)?;
        if rep.checked_cmap_failed > 0
            || rep.checked_ivs_failed > 0
            || rep.outline_draw_errors > 0
            || rep.hinted_draw_errors > 0
            || rep.non_finite_coords > 0
        {
            return Err(format!(
                "font verification failed for {out_label}: cmap_failed={}, ivs_failed={}, draw_errors={}, hinted_draw_errors={}, non_finite={}",
                rep.checked_cmap_failed,
                rep.checked_ivs_failed,
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }
        if let Some(ref v) = rep.vertical {
            let expect_vorg = matches!(format.font_format(), FontFormat::Otf);
            if v.gsub_invalid_target_gids > 0
                || (v.has_vorg && !v.vorg_sorted_ok)
                || v.has_vorg != expect_vorg
            {
                return Err(format!(
                    "vertical table verification failed for {out_label}: has_vorg={} (expected {expect_vorg}), vorg_sorted_ok={}, gsub_invalid_targets={}",
                    v.has_vorg, v.vorg_sorted_ok, v.gsub_invalid_target_gids
                )
                .into());
            }
        }
        if let Some(ref g) = rep.gpos
            && g.present
            && (g.invalid_gids > 0
                || !g.scripts_sorted
                || !g.features_sorted
                || !g.os2_max_context_valid)
        {
            return Err(format!(
                "GPOS verification failed for {out_label}: invalid_gids={}, scripts_sorted={}, features_sorted={}, os2_max_context={} (valid={})",
                g.invalid_gids,
                g.scripts_sorted,
                g.features_sorted,
                g.os2_max_context,
                g.os2_max_context_valid
            )
            .into());
        }

        // Stratified 64-glyph sample across non-empty glyphs matched by exact GID
        let non_empty: Vec<(u16, &GlyphEntry)> = entries
            .iter()
            .enumerate()
            .filter(|(_, e)| !e.path.elements().is_empty())
            .map(|(i, e)| ((i + 1) as u16, e))
            .collect();
        let mut parity_samples: Vec<(u16, &str, &BezPath)> = Vec::new();
        if !non_empty.is_empty() {
            let target_n = 64usize.min(non_empty.len());
            for i in 0..target_n {
                let idx = (i * non_empty.len()) / target_n;
                let (gid, e) = non_empty[idx];
                parity_samples.push((gid, e.name.as_str(), &e.path));
            }
        }
        let parity = verify_font_raster_parity_by_gid(&font_bytes, &parity_samples, 128)?;
        if parity.sample_count > 0 && (parity.mean_iou < 0.95 || parity.min_iou < 0.85) {
            return Err(format!(
                "font raster parity below threshold for {out_label}: mean_iou={:.4}, min_iou={:.4} (worst={:?})",
                parity.mean_iou, parity.min_iou, parity.worst_glyph
            )
            .into());
        }
        println!(
            "  Verified {out_label}: format={}, {} glyphs, cmap={}, ivs={}, halfwidth={}, max_instr={}, draw_err=0, hinted_err=0, parity mean={:.4} min={:.4}",
            rep.outline_format,
            rep.num_glyphs,
            rep.cmap_mappings,
            rep.ivs_mappings,
            rep.halfwidth_glyphs,
            rep.max_size_of_instructions,
            parity.mean_iou,
            parity.min_iou,
        );
        if let Some(ref ch) = rep.cff_hinting {
            println!(
                "    cff: is_cid={}, fds={}, gsubrs={}, lsubrs={}, hinted_glyphs={}, h_stems={}, v_stems={}, hintmasks={}, cntrmasks={}, lang_group={:?}, StdHW={:?}, StdVW={:?}",
                ch.is_cid,
                ch.fd_count,
                ch.global_subrs,
                ch.local_subrs_total,
                ch.hinted_glyphs,
                ch.total_h_stems,
                ch.total_v_stems,
                ch.hintmask_glyphs,
                ch.cntrmask_glyphs,
                ch.language_group,
                ch.std_hw,
                ch.std_vw,
            );
        }
        if let Some(ref v) = rep.vertical {
            println!(
                "    vert: vhea={}, vmtx={}, vorg={:?} (overrides={}, sorted={}), gsub_vert={}, scripts={:?}, invalid_targets={}",
                v.has_vhea,
                v.has_vmtx,
                v.vorg_default_y,
                v.vorg_override_count,
                v.vorg_sorted_ok,
                v.gsub_vert_count,
                v.gsub_scripts,
                v.gsub_invalid_target_gids,
            );
        }
        if let Some(ref g) = rep.gpos {
            println!(
                "    gpos: present={}, features={:?}, lookups={}, single={}, pair1={}, pair2={}, invalid_gids={}, os2_max_ctx={}",
                g.present,
                g.features,
                g.lookup_count,
                g.single_pos_subtables,
                g.pair_pos_format1_subtables,
                g.pair_pos_format2_subtables,
                g.invalid_gids,
                g.os2_max_context,
            );
        }
        verification_report = Some(rep);
        raster_parity_report = Some(parity);
    }

    let elapsed = t0.elapsed().as_secs_f64();
    println!(
        "Built {out_label} [{}, tt_hint={}, cff_hint={}] ({} glyphs, {} cmap, {} IVS, {} vert, {} bytes, {:.2}s)",
        format.volume_ext(),
        tt_hinting.as_str(),
        cff_hinting.as_str(),
        entries.len() + 1,
        expected_cmap_gids.len(),
        ivs_list.len(),
        vertical_subst_count,
        font_bytes.len(),
        elapsed
    );

    let fin_terminals = finish_terminals_changed.load(Ordering::Relaxed);
    let fin_feet = finish_feet_changed.load(Ordering::Relaxed);
    let fin_crossbar = finish_crossbar_changed.load(Ordering::Relaxed);
    if finish_opts.is_active() {
        println!(
            "    finish: mode={}, feet={}, crossbar={}, changed=(terminals={}, feet={}, crossbar={})",
            finish_opts.mode.as_str(),
            finish_opts.feet,
            finish_opts.crossbar,
            fin_terminals,
            fin_feet,
            fin_crossbar
        );
    }

    let substitution_summary = subst_builder.map(|sb| sb.finish(validation_diagnostics.to_vec()));
    let substituted_glyph_count = substitution_summary
        .as_ref()
        .map(|s| s.affected_glyph_count);

    let manifest = VolumeManifest {
        volume_name: volume_name.to_string(),
        style: match style {
            CliStyle::Mincho => "mincho".to_string(),
            CliStyle::Gothic => "gothic".to_string(),
        },
        format: format.volume_ext().to_string(),
        tt_hinting: tt_hinting.as_str().to_string(),
        cff_hinting: cff_hinting.as_str().to_string(),
        cff_keying: cff_keying.as_str().to_string(),
        cff_simplify,
        cff_subroutinize,
        finish_mode: finish_opts.mode.as_str().to_string(),
        finish_feet: finish_opts.feet,
        finish_crossbar: finish_opts.crossbar,
        finish_terminals_changed: fin_terminals,
        finish_feet_changed: fin_feet,
        finish_crossbar_changed: fin_crossbar,
        vertical_mode: vertical.as_str().to_string(),
        gpos_mode: gpos_mode.as_str().to_string(),
        latin_metrics: latin_metrics.as_str().to_string(),
        vertical_glyphs_added,
        vertical_subst_count,
        units_per_em: upem,
        set_kind: set_kind.to_string(),
        ttf_path: out_label,
        family_name: family_en,
        family_name_ja: family_ja,
        version_str,
        glyph_count: entries.len() + 1,
        character_glyph_count: entries.len(),
        empty_glyphs,
        cmap_count: expected_cmap_gids.len(),
        ivs_count: ivs_list.len(),
        halfwidth_glyphs,
        fullwidth_glyphs,
        zero_or_other_width_glyphs,
        versioned_history_glyphs,
        missing_ref_glyphs,
        overlap_removal_enabled: remove_overlaps,
        overlap_removed_count,
        overlap_fallback_count,
        overlap_fallback_samples,
        provenance_counts,
        substituted_glyph_count,
        substitution_summary,
        variable: false,
        variable_incompatible_parts: 0,
        file_bytes: font_bytes.len(),
        woff2_path,
        woff2_bytes,
        build_seconds: elapsed,
        verification: verification_report,
        raster_parity: raster_parity_report,
    };
    Ok((manifest, font_bytes))
}

fn normalize_variable_latin_y(
    ch: char,
    master_paths: &mut [BezPath],
    def_y1: f64,
    baseline_kage: f64,
) {
    let kind = classify_latin_baseline(ch);
    if matches!(kind, Some(LatinBaselineKind::Flat | LatinBaselineKind::Round)) {
        if (135.0..=192.0).contains(&def_y1) {
            for p in master_paths.iter_mut() {
                if !p.elements().is_empty() {
                    let dy = compute_latin_baseline_dy(ch, p.bounding_box().y1, baseline_kage);
                    translate_bezpath_y(p, dy);
                }
            }
        }
    } else if matches!(kind, Some(LatinBaselineKind::UniformShift)) {
        let dy = compute_latin_baseline_dy(ch, def_y1, baseline_kage);
        if dy.abs() > 1e-9 {
            for p in master_paths.iter_mut() {
                if !p.elements().is_empty() {
                    translate_bezpath_y(p, dy);
                }
            }
        }
    }
}

fn adjust_variable_glyph_metrics_for_latin(
    target: &GlyphTarget,
    master_paths: &mut [BezPath],
    default_idx: usize,
    upem: u16,
    ascender: i16,
    latin_metrics: CliLatinMetrics,
) -> Vec<u16> {
    let m_count = master_paths.len();
    let def_path = &master_paths[default_idx];
    let base_aw = determine_advance_width(target, def_path, upem);
    let upem_f = f64::from(upem);
    let scale = upem_f / 200.0;
    let baseline_kage = latin_baseline_kage_for_metrics(upem, ascender);

    if latin_metrics == CliLatinMetrics::Halfwidth {
        if base_aw == upem / 2 {
            let hw = upem / 2;
            let hw_f = f64::from(hw);
            for p in master_paths.iter_mut() {
                if !p.elements().is_empty() {
                    let bb = p.bounding_box();
                    let x0_em = bb.x0 * scale;
                    let x1_em = bb.x1 * scale;
                    if x0_em < 0.0 || x1_em > hw_f {
                        let ink_w_em = x1_em - x0_em;
                        let target_x0_em = ((hw_f - ink_w_em) * 0.5).max(0.0);
                        translate_bezpath_x(p, (target_x0_em - x0_em) / scale);
                    }
                }
            }
        }
        return vec![base_aw; m_count];
    }

    let Some(&ch) = target.base_cps.first() else {
        return vec![base_aw; m_count];
    };
    if is_combining_zero_width(ch, target.ref_advance_width)
        || target
            .base_cps
            .iter()
            .any(|&c| (c as u32) >= 0x3000 || (0xFF01..=0xFF60).contains(&(c as u32)))
    {
        return vec![base_aw; m_count];
    }

    if ch == ' ' || ch == '\u{00A0}' {
        return vec![(0.28 * upem_f).round() as u16; m_count];
    }
    if ch.is_ascii_digit() {
        let hw = upem / 2;
        let hw_f = f64::from(hw);
        if !def_path.elements().is_empty() {
            let def_y1 = def_path.bounding_box().y1;
            normalize_variable_latin_y(ch, master_paths, def_y1, baseline_kage);
        }
        for p in master_paths.iter_mut() {
            if !p.elements().is_empty() {
                let bb = p.bounding_box();
                let x0_em = bb.x0 * scale;
                let x1_em = bb.x1 * scale;
                if x0_em < 0.0 || x1_em > hw_f {
                    let ink_w_em = x1_em - x0_em;
                    let target_x0_em = ((hw_f - ink_w_em) * 0.5).max(0.0);
                    translate_bezpath_x(p, (target_x0_em - x0_em) / scale);
                }
            }
        }
        return vec![hw; m_count];
    }

    let cp = ch as u32;
    let is_prop_target = (0x0021..=0x007E).contains(&cp)
        || (((0x00A1..=0x024F).contains(&cp) || (0x2018..=0x201D).contains(&cp))
            && base_aw < upem);
    if !is_prop_target || def_path.elements().is_empty() {
        return vec![base_aw; m_count];
    }

    let def_bb = def_path.bounding_box();
    let def_ink_w_em = (def_bb.x1 - def_bb.x0) * scale;
    if def_ink_w_em <= 0.0 || def_ink_w_em > 0.92 * upem_f {
        return vec![base_aw; m_count];
    }
    let def_y1 = def_bb.y1;

    let (lsb_r, rsb_r) = match ch {
        '_' => (0.0, 0.0),
        '(' | '[' | '{' => (0.065, 0.035),
        ')' | ']' | '}' => (0.035, 0.065),
        '!' | '\'' | '"' | ',' | '.' | ':' | ';' | '|' | '`' | '\u{2018}'..='\u{201D}' => {
            (0.065, 0.065)
        }
        'I' | 'i' | 'j' | 'l' => (0.055, 0.055),
        'A' | 'M' | 'V' | 'W' | 'X' | 'Y' | 'm' | 'n' | 'v' | 'w' | 'y' => (0.040, 0.040),
        _ => (0.048, 0.048),
    };
    let lsb_em = (lsb_r * upem_f).round();
    let rsb_em = (rsb_r * upem_f).round();

    normalize_variable_latin_y(ch, master_paths, def_y1, baseline_kage);

    let mut advs = Vec::with_capacity(m_count);
    for p in master_paths.iter_mut() {
        if p.elements().is_empty() {
            advs.push(base_aw);
        } else {
            let bb = p.bounding_box();
            let x0_em = bb.x0 * scale;
            let ink_w_em = (bb.x1 - bb.x0) * scale;
            translate_bezpath_x(p, (lsb_em - x0_em) / scale);
            advs.push((lsb_em + ink_w_em + rsb_em).round().clamp(1.0, upem_f) as u16);
        }
    }
    advs
}

struct RenderedVariableTarget {
    target: GlyphTarget,
    var_entry: VariableGlyphEntry,
    used_history: bool,
    missing_refs: bool,
    empty_path: bool,
    incompatible_parts: usize,
    expanded: ExpandResult,
}

struct VertVariableKageCandidate {
    base_idx: usize,
    base_post: String,
    master_paths: Vec<BezPath>,
    default_index: usize,
    incompatible_parts: usize,
    used_history: bool,
    finish_counts: [usize; 3],
}

#[allow(clippy::too_many_arguments)]
fn collect_vertical_alternates_variable(
    store: &MemoryGlyphStore,
    active_profile: Option<&ResolvedPartProfile>,
    var_cfg: &VariableRenderConfig,
    upem: u16,
    var_entries: &mut Vec<VariableGlyphEntry>,
    default_entries: &mut Vec<GlyphEntry>,
    used_post_names: &mut HashSet<String>,
    provenance_counts: &mut BTreeMap<String, usize>,
    fullwidth_glyphs: &mut usize,
    versioned_history_glyphs: &mut usize,
    incompatible_parts: &mut usize,
) -> (Vec<VerticalSubstitution>, usize, [usize; 3]) {
    let mut cp_to_entry: BTreeMap<char, (String, usize)> = BTreeMap::new();
    for (idx, entry) in default_entries.iter().enumerate() {
        for &ch in &entry.codepoints {
            cp_to_entry
                .entry(ch)
                .or_insert_with(|| (entry.name.clone(), idx));
        }
    }
    if cp_to_entry.is_empty() {
        return (Vec::new(), 0, [0; 3]);
    }

    let mut vertical_subs: Vec<VerticalSubstitution> = Vec::new();
    let mut mapped_base_indices: HashSet<usize> = HashSet::new();
    let mut vertical_glyphs_added = 0usize;
    let mut finish_totals = [0usize; 3];

    let kage_candidates: Vec<(usize, String, String)> = {
        let gs = ProfiledGlyphStore::new(store, active_profile);
        cp_to_entry
            .iter()
            .filter_map(|(&ch, (base_post, base_idx))| {
                if is_excluded_uax50_rotated_vert(ch)
                    || entry_has_non_vertical_shared_cp(&default_entries[*base_idx])
                {
                    return None;
                }
                let kname = format!("u{:04x}-vert", ch as u32);
                gs.get(&kname)
                    .map(|_| (*base_idx, base_post.clone(), kname))
            })
            .collect()
    };

    let rendered_kage: Vec<VertVariableKageCandidate> = kage_candidates
        .into_par_iter()
        .filter_map(|(base_idx, base_post, kname)| {
            let gs = ProfiledGlyphStore::new(store, active_profile);
            let exp = expand_glyph(&gs, &kname, 12);
            if !exp.missing_refs.is_empty() {
                return None;
            }
            let used_history = uses_versioned_history(&gs, &kname);
            let mm = var_cfg.render_masters(&exp);
            let def_path = &mm.paths[mm.default_index];
            if def_path.elements().is_empty() {
                return None;
            }
            let bb = def_path.bounding_box();
            if bb.x0 < -25.0 || bb.x1 > 225.0 || bb.y0 < -25.0 || bb.y1 > 225.0 {
                return None;
            }
            Some(VertVariableKageCandidate {
                base_idx,
                base_post,
                master_paths: mm.paths,
                default_index: mm.default_index,
                incompatible_parts: mm.fallback_parts,
                used_history,
                finish_counts: [
                    mm.finish_terminals_changed,
                    mm.finish_feet_changed,
                    mm.finish_crossbar_changed,
                ],
            })
        })
        .collect();

    for cand in rendered_kage {
        if var_entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        if !mapped_base_indices.insert(cand.base_idx) {
            continue;
        }
        let vert_post = allocate_vert_post_name(&cand.base_post, used_post_names);
        if cand.used_history {
            *versioned_history_glyphs += 1;
        }
        *incompatible_parts += cand.incompatible_parts;
        for k in 0..3 {
            finish_totals[k] += cand.finish_counts[k];
        }
        let m_count = cand.master_paths.len();
        let def_entry = GlyphEntry {
            name: vert_post.clone(),
            path: cand.master_paths[cand.default_index].clone(),
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: Some(true),
        };
        default_entries.push(def_entry.clone());
        var_entries.push(VariableGlyphEntry {
            default_entry: def_entry,
            master_paths: cand.master_paths,
            master_advances: vec![upem; m_count],
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: cand.base_post,
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_kage".to_string())
            .or_insert(0) += 1;
    }

    for &ch in SYNTH_ROTATE90_VERT_CHARS {
        if var_entries.len() >= MAX_ENTRIES_PER_TTF {
            break;
        }
        let Some((base_post, base_idx)) = cp_to_entry.get(&ch) else {
            continue;
        };
        if mapped_base_indices.contains(base_idx)
            || entry_has_non_vertical_shared_cp(&default_entries[*base_idx])
        {
            continue;
        }
        let rot_masters: Vec<BezPath> = var_entries[*base_idx]
            .master_paths
            .iter()
            .map(rotate_kage_path_90cw)
            .collect();
        let def_idx = moji_kage_engine::variable::DEFAULT_MASTER_INDEX.min(rot_masters.len() - 1);
        if rot_masters[def_idx].elements().is_empty() {
            continue;
        }
        mapped_base_indices.insert(*base_idx);
        let vert_post = allocate_vert_post_name(base_post, used_post_names);
        let m_count = rot_masters.len();
        let def_entry = GlyphEntry {
            name: vert_post.clone(),
            path: rot_masters[def_idx].clone(),
            codepoints: Vec::new(),
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: Some(true),
        };
        default_entries.push(def_entry.clone());
        var_entries.push(VariableGlyphEntry {
            default_entry: def_entry,
            master_paths: rot_masters,
            master_advances: vec![upem; m_count],
        });
        vertical_subs.push(VerticalSubstitution {
            from_glyph: base_post.clone(),
            to_glyph: vert_post,
        });
        vertical_glyphs_added += 1;
        *fullwidth_glyphs += 1;
        *provenance_counts
            .entry("vertical_rot90".to_string())
            .or_insert(0) += 1;
    }

    (vertical_subs, vertical_glyphs_added, finish_totals)
}

#[allow(clippy::too_many_arguments)]
fn build_single_variable_volume_with_revision(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    active_profile: Option<&ResolvedPartProfile>,
    validation_diagnostics: &[ProfileDiagnostic],
    var_cfg: &VariableRenderConfig,
    style: CliStyle,
    format: CliFontFormat,
    cff_hinting: CliCffHinting,
    cff_keying: CliCffKeying,
    cff_simplify: bool,
    cff_subroutinize: bool,
    woff2: bool,
    woff2_quality: u8,
    vertical: CliVerticalMode,
    gpos_mode: CliGposMode,
    latin_metrics: CliLatinMetrics,
    set_kind: &str,
    volume_name: &str,
    out_path: Option<&Path>,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    verify: bool,
    font_revision_override: Option<f64>,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    let t0 = Instant::now();
    let total_targets = targets.len();
    let done = AtomicUsize::new(0);
    let finish_terminals_changed = AtomicUsize::new(0);
    let finish_feet_changed = AtomicUsize::new(0);
    let finish_crossbar_changed = AtomicUsize::new(0);
    let metrics = format.metrics();
    let upem = metrics.units_per_em;
    let out_label = out_path
        .map(|p| p.display().to_string())
        .unwrap_or_else(|| format!("(in-memory:{volume_name}-VF)"));
    let finish_opts = var_cfg.finish_options();

    println!(
        "Rendering {} {} VF ({}, {}, masters=300/400/500/700, finish={}(feet={},crossbar={}), cff_hinting={}, cff_keying={}, cff_simplify={}, cff_subr={}, vertical={}, gpos={}, latin={}) -> {}...",
        total_targets,
        volume_name,
        match style {
            CliStyle::Mincho => "mincho",
            CliStyle::Gothic => "gothic",
        },
        format.volume_ext(),
        finish_opts.mode.as_str(),
        finish_opts.feet,
        finish_opts.crossbar,
        cff_hinting.as_str(),
        cff_keying.as_str(),
        cff_simplify,
        cff_subroutinize,
        vertical.as_str(),
        gpos_mode.as_str(),
        latin_metrics.as_str(),
        out_label
    );

    let rendered: Vec<RenderedVariableTarget> = targets
        .into_par_iter()
        .map(|target| -> Result<RenderedVariableTarget, String> {
            let glyph_store = if target.provenance.starts_with("ai_")
                && let Some(frozen) = ai_frozen.filter(|f| f.get(&target.kage_name).is_some())
            {
                ProfiledGlyphStore::new(frozen, None)
            } else {
                ProfiledGlyphStore::new(store, active_profile)
            };
            let exp = expand_glyph(&glyph_store, &target.kage_name, 12);
            let missing_refs = !exp.missing_refs.is_empty();
            let used_history = uses_versioned_history(&glyph_store, &target.kage_name);
            let mut mm = var_cfg.render_masters(&exp);
            if mm.finish_terminals_changed > 0 {
                finish_terminals_changed.fetch_add(mm.finish_terminals_changed, Ordering::Relaxed);
            }
            if mm.finish_feet_changed > 0 {
                finish_feet_changed.fetch_add(mm.finish_feet_changed, Ordering::Relaxed);
            }
            if mm.finish_crossbar_changed > 0 {
                finish_crossbar_changed.fetch_add(mm.finish_crossbar_changed, Ordering::Relaxed);
            }
            let incompatible_parts = mm.fallback_parts;
            let def_idx = mm.default_index;
            let master_advances = adjust_variable_glyph_metrics_for_latin(
                &target,
                &mut mm.paths,
                def_idx,
                upem,
                metrics.ascender,
                latin_metrics,
            );
            let empty_path = mm.paths[def_idx].elements().is_empty();
            let def_entry = GlyphEntry {
                name: target.post_name.clone(),
                path: mm.paths[def_idx].clone(),
                codepoints: target.base_cps.clone(),
                advance_width: Some(master_advances[def_idx]),
                advance_height: Some(upem),
                has_overlaps: Some(true),
            };
            let var_entry = VariableGlyphEntry {
                default_entry: def_entry,
                master_paths: mm.paths,
                master_advances,
            };

            let n = done.fetch_add(1, Ordering::Relaxed) + 1;
            if n.is_multiple_of(10_000) || n == total_targets {
                println!("  {volume_name}-VF: rendered {n}/{total_targets}");
            }

            Ok(RenderedVariableTarget {
                target,
                var_entry,
                used_history,
                missing_refs,
                empty_path,
                incompatible_parts,
                expanded: exp,
            })
        })
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| -> Box<dyn std::error::Error> { e.into() })?;

    let mut var_entries: Vec<VariableGlyphEntry> = Vec::with_capacity(rendered.len());
    let mut default_entries: Vec<GlyphEntry> = Vec::with_capacity(rendered.len());
    let mut ivs_list: Vec<IvsMapping> = Vec::new();
    let mut expected_cmap_gids: Vec<(char, u16)> = Vec::new();
    let mut expected_ivs_gids: Vec<(char, char, u16)> = Vec::new();
    let mut seen_cps: HashSet<char> = HashSet::new();
    let mut seen_ivs: HashSet<(char, char)> = HashSet::new();
    let mut used_post_names: HashSet<String> = HashSet::new();
    used_post_names.insert(".notdef".to_string());

    let mut provenance_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut halfwidth_glyphs = 0usize;
    let mut fullwidth_glyphs = 0usize;
    let mut zero_or_other_width_glyphs = 0usize;
    let mut empty_glyphs = 0usize;
    let mut versioned_history_glyphs = 0usize;
    let mut missing_ref_glyphs = 0usize;
    let mut incompatible_parts = 0usize;
    let mut subst_builder =
        active_profile.map(|prof| SubstitutionImpactBuilder::new(prof, 12, false));

    if unmatched_count > 0 {
        provenance_counts.insert("unmatched_skipped".to_string(), unmatched_count);
    }

    for mut item in rendered {
        if let Some(ref mut sb) = subst_builder {
            sb.record(&item.target.kage_name, &item.expanded);
        }
        let gid = (var_entries.len() + 1) as u16;
        if !used_post_names.insert(item.var_entry.default_entry.name.clone()) {
            let mut cand = format!("{}.{gid}", item.var_entry.default_entry.name);
            let mut n = 1usize;
            while !used_post_names.insert(cand.clone()) {
                n += 1;
                cand = format!("{}.{gid}_{n}", item.var_entry.default_entry.name);
            }
            item.var_entry.default_entry.name = cand;
        }
        let post_nm = item.var_entry.default_entry.name.clone();

        *provenance_counts
            .entry(item.target.provenance.clone())
            .or_insert(0) += 1;
        if item.used_history {
            versioned_history_glyphs += 1;
        }
        if item.missing_refs {
            missing_ref_glyphs += 1;
        }
        if item.empty_path {
            empty_glyphs += 1;
        }
        incompatible_parts += item.incompatible_parts;

        let hw = upem / 2;
        match item.var_entry.default_entry.advance_width {
            Some(w) if w == hw => halfwidth_glyphs += 1,
            Some(w) if w == upem => fullwidth_glyphs += 1,
            None => fullwidth_glyphs += 1,
            Some(_) => zero_or_other_width_glyphs += 1,
        }

        let mut dedup_cps = Vec::new();
        for ch in item.var_entry.default_entry.codepoints {
            if seen_cps.insert(ch) {
                dedup_cps.push(ch);
                expected_cmap_gids.push((ch, gid));
            }
        }
        item.var_entry.default_entry.codepoints = dedup_cps;

        for (base, vs) in item.target.ivs_pairs {
            if seen_ivs.insert((base, vs)) {
                expected_ivs_gids.push((base, vs, gid));
                ivs_list.push(IvsMapping {
                    base,
                    selector: vs,
                    glyph_name: post_nm.clone(),
                });
            }
        }

        default_entries.push(item.var_entry.default_entry.clone());
        var_entries.push(item.var_entry);
    }

    let (vertical_substitutions, vertical_glyphs_added, vert_fin) = match vertical {
        CliVerticalMode::Auto => collect_vertical_alternates_variable(
            store,
            active_profile,
            var_cfg,
            upem,
            &mut var_entries,
            &mut default_entries,
            &mut used_post_names,
            &mut provenance_counts,
            &mut fullwidth_glyphs,
            &mut versioned_history_glyphs,
            &mut incompatible_parts,
        ),
        CliVerticalMode::None => (Vec::new(), 0, [0; 3]),
    };
    finish_terminals_changed.fetch_add(vert_fin[0], Ordering::Relaxed);
    finish_feet_changed.fetch_add(vert_fin[1], Ordering::Relaxed);
    finish_crossbar_changed.fetch_add(vert_fin[2], Ordering::Relaxed);
    let vertical_subst_count = vertical_substitutions.len();
    let gpos = match gpos_mode {
        CliGposMode::Auto => crate::gpos_gen::collect_gpos_spec(
            &default_entries,
            &vertical_substitutions,
            &metrics,
            latin_metrics == CliLatinMetrics::Proportional,
        ),
        CliGposMode::None => moji_kage_font::GposSpec::default(),
    };

    let (panose, default_font_revision) = match style {
        CliStyle::Mincho => ([2, 2, 5, 0, 0, 0, 0, 0, 0, 0], 0.5),
        CliStyle::Gothic => ([2, 11, 5, 0, 0, 0, 0, 0, 0, 0], 0.3),
    };
    let font_revision = font_revision_override.unwrap_or(default_font_revision);
    let font_opts = FontBuildOptions {
        weight_class: 400,
        family_name: family_en.clone(),
        style_name: "Regular".to_string(),
        family_name_ja: family_ja.clone(),
        style_name_ja: family_ja.as_ref().map(|_| "Regular".to_string()),
        version_str: version_str.clone(),
        metrics,
        panose,
        font_revision,
        has_overlaps: true,
        tt_hinting: TrueTypeHinting::None,
        cff_hinting: cff_hinting.cff_hinting(),
        cff_keying: cff_keying.cff_keying(),
        cff_simplify,
        cff_subroutinize,
        emit_vorg: true,
        vertical_substitutions,
        gpos,
        ..Default::default()
    };

    let vf_spec = VariableFontSpec::default_wght_300_700();
    let font_bytes = build_variable_font(
        &var_entries,
        &ivs_list,
        &font_opts,
        &vf_spec,
        format.font_format(),
    )?;
    if let Some(p) = out_path {
        if let Some(parent) = p.parent()
            && !parent.as_os_str().is_empty()
        {
            fs::create_dir_all(parent)?;
        }
        fs::write(p, &font_bytes)?;
    }

    let (woff2_path, woff2_bytes) = maybe_write_woff2(
        out_path,
        &font_bytes,
        &expected_cmap_gids,
        &expected_ivs_gids,
        woff2,
        woff2_quality,
        verify,
    )?;

    let mut verification_report = None;
    let mut raster_parity_report = None;
    if verify {
        let rep = verify_font_with_gids(&font_bytes, &expected_cmap_gids, &expected_ivs_gids)?;
        if rep.checked_cmap_failed > 0
            || rep.checked_ivs_failed > 0
            || rep.outline_draw_errors > 0
            || rep.hinted_draw_errors > 0
            || rep.non_finite_coords > 0
        {
            return Err(format!(
                "variable font verification failed for {out_label}: cmap_failed={}, ivs_failed={}, draw_errors={}, hinted_draw_errors={}, non_finite={}",
                rep.checked_cmap_failed,
                rep.checked_ivs_failed,
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }
        let vr = rep.variable.as_ref().ok_or_else(|| {
            format!("missing variable font tables (fvar/avar/STAT/HVAR) in {out_label}")
        })?;
        if vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0 {
            return Err(format!(
                "variable font sweep verification failed for {out_label}: sampled_draw_errors={}, sampled_non_finite={}",
                vr.sampled_draw_errors, vr.sampled_non_finite_coords
            )
            .into());
        }
        if let Some(ref v) = rep.vertical {
            let expect_vorg = matches!(format.font_format(), FontFormat::Otf);
            if v.gsub_invalid_target_gids > 0
                || (v.has_vorg && !v.vorg_sorted_ok)
                || v.has_vorg != expect_vorg
            {
                return Err(format!(
                    "variable font vertical verification failed for {out_label}: has_vorg={} (expected {expect_vorg}), vorg_sorted_ok={}, gsub_invalid_targets={}",
                    v.has_vorg, v.vorg_sorted_ok, v.gsub_invalid_target_gids
                )
                .into());
            }
        }
        if let Some(ref g) = rep.gpos
            && g.present
            && (g.invalid_gids > 0
                || !g.scripts_sorted
                || !g.features_sorted
                || !g.os2_max_context_valid)
        {
            return Err(format!(
                "variable font GPOS verification failed for {out_label}: invalid_gids={}, scripts_sorted={}, features_sorted={}, os2_max_context={} (valid={})",
                g.invalid_gids,
                g.scripts_sorted,
                g.features_sorted,
                g.os2_max_context,
                g.os2_max_context_valid
            )
            .into());
        }

        let non_empty: Vec<(u16, &GlyphEntry)> = default_entries
            .iter()
            .enumerate()
            .filter(|(_, e)| !e.path.elements().is_empty())
            .map(|(i, e)| ((i + 1) as u16, e))
            .collect();
        let mut parity_samples: Vec<(u16, &str, &BezPath)> = Vec::new();
        if !non_empty.is_empty() {
            let target_n = 64usize.min(non_empty.len());
            for i in 0..target_n {
                let idx = (i * non_empty.len()) / target_n;
                let (gid, e) = non_empty[idx];
                parity_samples.push((gid, e.name.as_str(), &e.path));
            }
        }
        let parity = verify_font_raster_parity_by_gid(&font_bytes, &parity_samples, 128)?;
        if parity.sample_count > 0 && (parity.mean_iou < 0.95 || parity.min_iou < 0.85) {
            return Err(format!(
                "variable font raster parity below threshold for {out_label}: mean_iou={:.4}, min_iou={:.4} (worst={:?})",
                parity.mean_iou, parity.min_iou, parity.worst_glyph
            )
            .into());
        }
        println!(
            "  Verified {out_label}: format={}, {} glyphs, cmap={}, ivs={}, halfwidth={}, draw_err=0, hinted_err=0, parity mean={:.4} min={:.4}",
            rep.outline_format,
            rep.num_glyphs,
            rep.cmap_mappings,
            rep.ivs_mappings,
            rep.halfwidth_glyphs,
            parity.mean_iou,
            parity.min_iou,
        );
        println!(
            "    variable: axes={:?}, instances={}, avar={}, STAT={}, HVAR={}, VVAR={}, gvar={}, cff2={} (gsubrs={}, lsubrs={}), sampled_draw_err=0, incompatible_parts={incompatible_parts}",
            vr.axes,
            vr.instance_count,
            vr.has_avar,
            vr.has_stat,
            vr.has_hvar,
            vr.has_vvar,
            vr.has_gvar,
            vr.has_cff2,
            vr.cff2_global_subrs,
            vr.cff2_local_subrs_total,
        );
        verification_report = Some(rep);
        raster_parity_report = Some(parity);
    }

    let elapsed = t0.elapsed().as_secs_f64();
    println!(
        "Built {out_label} [VF {}, cff_hint={}, simplify={}, subr={}, incompatible_parts={incompatible_parts}] ({} glyphs, {} cmap, {} IVS, {} vert, {} bytes, {:.2}s)",
        format.volume_ext(),
        cff_hinting.as_str(),
        cff_simplify,
        cff_subroutinize,
        default_entries.len() + 1,
        expected_cmap_gids.len(),
        ivs_list.len(),
        vertical_subst_count,
        font_bytes.len(),
        elapsed
    );

    let substitution_summary = subst_builder.map(|sb| sb.finish(validation_diagnostics.to_vec()));
    let substituted_glyph_count = substitution_summary
        .as_ref()
        .map(|s| s.affected_glyph_count);

    let finish_opts = var_cfg.finish_options();
    let manifest = VolumeManifest {
        volume_name: volume_name.to_string(),
        style: match style {
            CliStyle::Mincho => "mincho".to_string(),
            CliStyle::Gothic => "gothic".to_string(),
        },
        format: format.volume_ext().to_string(),
        tt_hinting: "none".to_string(),
        cff_hinting: cff_hinting.as_str().to_string(),
        cff_keying: cff_keying.as_str().to_string(),
        cff_simplify,
        cff_subroutinize,
        finish_mode: finish_opts.mode.as_str().to_string(),
        finish_feet: finish_opts.feet,
        finish_crossbar: finish_opts.crossbar,
        finish_terminals_changed: finish_terminals_changed.load(Ordering::Relaxed),
        finish_feet_changed: finish_feet_changed.load(Ordering::Relaxed),
        finish_crossbar_changed: finish_crossbar_changed.load(Ordering::Relaxed),
        vertical_mode: vertical.as_str().to_string(),
        gpos_mode: gpos_mode.as_str().to_string(),
        latin_metrics: latin_metrics.as_str().to_string(),
        vertical_glyphs_added,
        vertical_subst_count,
        units_per_em: upem,
        set_kind: set_kind.to_string(),
        ttf_path: out_label,
        family_name: family_en,
        family_name_ja: family_ja,
        version_str,
        glyph_count: default_entries.len() + 1,
        character_glyph_count: default_entries.len(),
        empty_glyphs,
        cmap_count: expected_cmap_gids.len(),
        ivs_count: ivs_list.len(),
        halfwidth_glyphs,
        fullwidth_glyphs,
        zero_or_other_width_glyphs,
        versioned_history_glyphs,
        missing_ref_glyphs,
        overlap_removal_enabled: false,
        overlap_removed_count: 0,
        overlap_fallback_count: 0,
        overlap_fallback_samples: Vec::new(),
        provenance_counts,
        substituted_glyph_count,
        substitution_summary,
        variable: true,
        variable_incompatible_parts: incompatible_parts,
        file_bytes: font_bytes.len(),
        woff2_path,
        woff2_bytes,
        build_seconds: elapsed,
        verification: verification_report,
        raster_parity: raster_parity_report,
    };
    Ok((manifest, font_bytes))
}

fn suffixed_part_path(base: &Path, part_idx: usize) -> PathBuf {
    let stem = base
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("Bunsen");
    let ext = base.extension().and_then(|e| e.to_str()).unwrap_or("ttf");
    base.with_file_name(format!("{stem}-Part{}.{ext}", part_idx + 1))
}

#[allow(clippy::too_many_arguments)]
fn build_volume_dispatch(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    active_profile: Option<&ResolvedPartProfile>,
    validation_diagnostics: &[ProfileDiagnostic],
    render_cfg: Option<&StyleRenderConfig>,
    var_cfg: Option<&VariableRenderConfig>,
    style: CliStyle,
    format: CliFontFormat,
    tt_hinting: CliTrueTypeHinting,
    cff_hinting: CliCffHinting,
    cff_keying: CliCffKeying,
    cff_simplify: bool,
    cff_subroutinize: bool,
    woff2: bool,
    woff2_quality: u8,
    vertical: CliVerticalMode,
    gpos_mode: CliGposMode,
    latin_metrics: CliLatinMetrics,
    set_kind: &str,
    volume_name: &str,
    out_ttf: Option<&Path>,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    remove_overlaps: bool,
    verify: bool,
    font_revision_override: Option<f64>,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    if let Some(vc) = var_cfg {
        build_single_variable_volume_with_revision(
            store,
            ai_frozen,
            active_profile,
            validation_diagnostics,
            vc,
            style,
            format,
            cff_hinting,
            cff_keying,
            cff_simplify,
            cff_subroutinize,
            woff2,
            woff2_quality,
            vertical,
            gpos_mode,
            latin_metrics,
            set_kind,
            volume_name,
            out_ttf,
            targets,
            unmatched_count,
            family_en,
            family_ja,
            version_str,
            verify,
            font_revision_override,
        )
    } else {
        let rc = render_cfg.expect("static StyleRenderConfig");
        build_single_volume_with_revision(
            store,
            ai_frozen,
            active_profile,
            validation_diagnostics,
            rc,
            style,
            format,
            tt_hinting,
            cff_hinting,
            cff_keying,
            cff_simplify,
            cff_subroutinize,
            woff2,
            woff2_quality,
            vertical,
            gpos_mode,
            latin_metrics,
            set_kind,
            volume_name,
            out_ttf,
            targets,
            unmatched_count,
            family_en,
            family_ja,
            version_str,
            remove_overlaps,
            verify,
            font_revision_override,
        )
    }
}

pub fn run_build_font(
    args: BuildFontArgs,
    mincho_params: Option<MinchoParams>,
    gothic_params: Option<GothicParams>,
) -> Result<(), Box<dyn std::error::Error>> {
    if args.woff2 && args.format == CliFontFormat::Otc {
        return Err(
            "--woff2 cannot be combined directly with --format otc (WOFF2 is single-face; use --format otf --pack-otc --woff2 instead)"
                .into(),
        );
    }
    let finish_opts = crate::weight::FinishOptions {
        mode: args.finish,
        feet: args.finish_feet,
        crossbar: args.finish_crossbar,
    };
    if args.variable {
        if args.remove_overlaps {
            return Err(
                "--variable cannot be combined with --remove-overlaps (requires point-compatible masters)"
                    .into(),
            );
        }
        if args.weight != crate::weight::Weight::Regular {
            return Err("--variable builds all weights 300..700; omit --weight or pass regular".into());
        }
        if args.style == CliStyle::Gothic && finish_opts.is_active() {
            return Err("--finish/--finish-feet/--finish-crossbar require --style mincho".into());
        }
        if finish_opts.feet && finish_opts.mode == crate::weight::FinishMode::None {
            return Err("--finish-feet requires --finish book or wide".into());
        }
    } else if args.style == CliStyle::Gothic && finish_opts.is_active() {
        let _ = crate::weight::Config::new_with_finish(args.weight, true, finish_opts)?;
    }

    let total_t0 = Instant::now();
    let mut store = load_dump_with_history(&args.dump)?;

    let (ai_match_kinds, ai_frozen) = if let Some(ref cat_path) = args.ai_catalog {
        let ov = overlay_ai_catalog(&mut store, cat_path)?;
        println!(
            "Overlay AI catalog {}: {} entries applied ({} existing kept, {} deps added)",
            cat_path.display(),
            ov.applied_count,
            ov.skipped_existing,
            ov.deps_added
        );
        (ov.ai_match_kinds, Some(ov.frozen))
    } else {
        (HashMap::new(), None)
    };

    let overlay_entries = if let Some(ref ov_path) = args.overlay_kage {
        let rep = load_kage_overlay(&mut store, ov_path)?;
        println!(
            "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
            ov_path.display(),
            rep.applied,
            rep.skipped_upstream_changed
        );
        rep.entries
    } else {
        Vec::new()
    };

    let prepared_profile = crate::parts_profile::prepare_active_profile(
        &mut store,
        &args.dump,
        args.parts_config.as_deref(),
        args.parts_profile.as_deref(),
        false,
    )?;
    let active_profile = prepared_profile.as_ref().map(|p| &p.profile);
    let validation_diags: Vec<ProfileDiagnostic> = prepared_profile
        .as_ref()
        .map(|p| p.validation.diagnostics.clone())
        .unwrap_or_default();

    let (render_cfg, var_cfg) = if args.variable {
        let vc = match args.style {
            CliStyle::Mincho => {
                let vf_mode = match finish_opts.mode {
                    crate::weight::FinishMode::None => VariableFinishMode::None,
                    crate::weight::FinishMode::Book => VariableFinishMode::Book,
                    crate::weight::FinishMode::Wide => VariableFinishMode::Wide,
                };
                VariableRenderConfig::Mincho(Box::new(MinchoMasterRenderer::new_with_finish(
                    mincho_params.unwrap_or_default(),
                    VariableFinishConfig {
                        mode: vf_mode,
                        feet: finish_opts.feet,
                        crossbar: finish_opts.crossbar,
                    },
                )?))
            }
            CliStyle::Gothic => VariableRenderConfig::Gothic(Box::new(
                GothicMasterRenderer::new(gothic_params.unwrap_or_default()),
            )),
        };
        (None, Some(vc))
    } else {
        let rc = match args.style {
            CliStyle::Mincho => {
                let ink = crate::weight::Config::new_with_finish(args.weight, false, finish_opts)?;
                StyleRenderConfig::Mincho(
                    RenderOptions {
                        params: mincho_params.unwrap_or_default(),
                        max_depth: 12,
                        remove_overlaps: false,
                    },
                    ink,
                )
            }
            CliStyle::Gothic => {
                let gp = gothic_params_for_weight(
                    &gothic_params.unwrap_or_default(),
                    args.weight.metadata().1,
                );
                StyleRenderConfig::Gothic(
                    GothicRenderOptions {
                        params: gp,
                        max_depth: 12,
                        remove_overlaps: false,
                    },
                    args.weight,
                )
            }
        };
        (Some(rc), None)
    };

    let default_version = match args.style {
        CliStyle::Mincho => "Version 0.6.0 (mincho-v6)",
        CliStyle::Gothic => "Version 0.4.0 (gothic-v4)",
    };
    let explicit_version = args.version_str.is_some();
    let version_str = args
        .version_str
        .clone()
        .unwrap_or_else(|| default_version.to_string());
    let font_revision_override =
        explicit_version.then(|| resolve_font_revision(args.style, &version_str, true));
    let preset_name = args
        .params
        .as_ref()
        .and_then(|p| p.file_stem())
        .and_then(|s| s.to_str())
        .unwrap_or(match args.style {
            CliStyle::Mincho => "mincho-v6",
            CliStyle::Gothic => "gothic-v4",
        })
        .to_string();

    let mut volumes = Vec::new();
    let mut volume_blobs: Vec<Vec<u8>> = Vec::new();
    let mut pancjk_coverage: Option<crate::pancjk::PanCjkCoverageSummary> = None;
    let otc_direct = args.format == CliFontFormat::Otc;
    let otc_file_arg = otc_direct
        && args
            .out
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| e.eq_ignore_ascii_case("otc"));
    let prefix = match args.style {
        CliStyle::Mincho => "BunsenMincho",
        CliStyle::Gothic => "BunsenGothic",
    };
    let prefix = format!("{prefix}{}", args.weight.suffix());
    let var_suffix = if args.variable { "-VF" } else { "" };

    if let Some(ref list_path) = args.glyphs {
        let text = fs::read_to_string(list_path)?;
        let limit = args.limit.unwrap_or(usize::MAX);
        let mut targets = Vec::new();
        for line in text.lines() {
            let gname = line.trim();
            if gname.is_empty() || gname.starts_with('#') {
                continue;
            }
            targets.push(GlyphTarget {
                post_name: gname.to_string(),
                kage_name: gname.to_string(),
                provenance: "glyph_list".to_string(),
                base_cps: Vec::new(),
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
            if targets.len() >= limit {
                break;
            }
        }
        apply_overlay_to_targets(&mut targets, &overlay_entries);
        let fam_en = args.family.clone().unwrap_or_else(|| match args.style {
            CliStyle::Mincho => "Bunsen Mincho Custom".to_string(),
            CliStyle::Gothic => "Bunsen Gothic Custom".to_string(),
        });
        let chunks = split_targets_into_chunks(targets);
        let multi = chunks.len() > 1;
        for (i, chunk) in chunks.into_iter().enumerate() {
            let path = if multi {
                suffixed_part_path(&args.out, i)
            } else {
                args.out.clone()
            };
            let (vol, blob) = build_volume_dispatch(
                &store,
                ai_frozen.as_ref(),
                active_profile,
                &validation_diags,
                render_cfg.as_ref(),
                var_cfg.as_ref(),
                args.style,
                args.format,
                args.tt_hinting,
                args.cff_hinting,
                args.cff_keying,
                args.cff_simplify,
                args.cff_subroutinize,
                args.woff2,
                args.woff2_quality,
                args.vertical,
                args.gpos,
                args.latin_metrics,
                "custom",
                "Custom",
                (!otc_direct).then_some(path.as_path()),
                chunk,
                0,
                fam_en.clone(),
                args.family_ja.clone(),
                version_str.clone(),
                args.remove_overlaps,
                args.verify,
                        font_revision_override,
            )?;
            volumes.push(vol);
            volume_blobs.push(blob);
        }
    } else {
        match args.set {
            CliFontSet::Sample => {
                let ipamj_ref = args
                    .ipamj
                    .as_ref()
                    .map(|p| RefFont::load(p, "IPAmj"))
                    .transpose()?;
                let acgjm_ref = args
                    .acgjm
                    .as_ref()
                    .map(|p| RefFont::load(p, "acgjm"))
                    .transpose()?;
                let limit = args.limit.unwrap_or(500);
                let mut targets = collect_sample_targets(
                    &store,
                    ipamj_ref.as_ref(),
                    acgjm_ref.as_ref(),
                    &ai_match_kinds,
                    limit,
                );
                apply_overlay_to_targets(&mut targets, &overlay_entries);
                let fam_en = args.family.clone().unwrap_or_else(|| match args.style {
                    CliStyle::Mincho => "Moji KAGE Mincho".to_string(),
                    CliStyle::Gothic => "Moji KAGE Gothic".to_string(),
                });
                let (vol, blob) = build_volume_dispatch(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    render_cfg.as_ref(),
                    var_cfg.as_ref(),
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    args.cff_keying,
                    args.cff_simplify,
                    args.cff_subroutinize,
                    args.woff2,
                    args.woff2_quality,
                    args.vertical,
                    args.gpos,
                    args.latin_metrics,
                    "sample",
                    "Sample",
                    (!otc_direct).then_some(args.out.as_path()),
                    targets,
                    0,
                    fam_en,
                    args.family_ja.clone(),
                    version_str,
                    args.remove_overlaps,
                    args.verify,
                        font_revision_override,
                )?;
                volumes.push(vol);
                volume_blobs.push(blob);
            }
            CliFontSet::Mj => {
                let ipamj_path = args
                    .ipamj
                    .as_ref()
                    .ok_or("--ipamj is required for --set mj")?;
                let ipamj_ref = RefFont::load(ipamj_path, "IPAmj")?;
                let (mut targets, unmatched) = collect_mj_targets(&store, &ipamj_ref);
                if let Some(lim) = args.limit {
                    targets.truncate(lim);
                }
                apply_overlay_to_targets(&mut targets, &overlay_entries);
                let fam_en = args.family.clone().unwrap_or_else(|| match args.style {
                    CliStyle::Mincho => "Bunsen Mincho MJ".to_string(),
                    CliStyle::Gothic => "Bunsen Gothic MJ".to_string(),
                });
                let fam_ja = args.family_ja.clone().or_else(|| match args.style {
                    CliStyle::Mincho => Some("文選明朝 MJ".to_string()),
                    CliStyle::Gothic => Some("文選ゴシック MJ".to_string()),
                });
                let chunks = split_targets_into_chunks(targets);
                let multi = chunks.len() > 1;
                for (i, chunk) in chunks.into_iter().enumerate() {
                    let path = if multi {
                        suffixed_part_path(&args.out, i)
                    } else {
                        args.out.clone()
                    };
                    let (vol, blob) = build_volume_dispatch(
                        &store,
                        ai_frozen.as_ref(),
                        active_profile,
                        &validation_diags,
                        render_cfg.as_ref(),
                        var_cfg.as_ref(),
                        args.style,
                        args.format,
                        args.tt_hinting,
                        args.cff_hinting,
                        args.cff_keying,
                        args.cff_simplify,
                        args.cff_subroutinize,
                        args.woff2,
                        args.woff2_quality,
                        args.vertical,
                        args.gpos,
                        args.latin_metrics,
                        "mj",
                        if multi {
                            format!("MJ-Part{}", i + 1)
                        } else {
                            "MJ".to_string()
                        }
                        .as_str(),
                        (!otc_direct).then_some(path.as_path()),
                        chunk,
                        if i == 0 { unmatched } else { 0 },
                        fam_en.clone(),
                        fam_ja.clone(),
                        version_str.clone(),
                        args.remove_overlaps,
                        args.verify,
                        font_revision_override,
                    )?;
                    volumes.push(vol);
                    volume_blobs.push(blob);
                }
            }
            CliFontSet::Gj => {
                let acgjm_path = args
                    .acgjm
                    .as_ref()
                    .ok_or("--acgjm is required for --set gj")?;
                let acgjm_ref = RefFont::load(acgjm_path, "acgjm")?;
                let (mut targets, unmatched) =
                    collect_gj_targets(&store, &acgjm_ref, &ai_match_kinds);
                if let Some(lim) = args.limit {
                    targets.truncate(lim);
                }
                apply_overlay_to_targets(&mut targets, &overlay_entries);
                let fam_en = args.family.clone().unwrap_or_else(|| match args.style {
                    CliStyle::Mincho => "Bunsen Mincho GJ".to_string(),
                    CliStyle::Gothic => "Bunsen Gothic GJ".to_string(),
                });
                let fam_ja = args.family_ja.clone().or_else(|| match args.style {
                    CliStyle::Mincho => Some("文選明朝 GJ".to_string()),
                    CliStyle::Gothic => Some("文選ゴシック GJ".to_string()),
                });
                let chunks = split_targets_into_chunks(targets);
                let multi = chunks.len() > 1;
                for (i, chunk) in chunks.into_iter().enumerate() {
                    let path = if multi {
                        suffixed_part_path(&args.out, i)
                    } else {
                        args.out.clone()
                    };
                    let (vol, blob) = build_volume_dispatch(
                        &store,
                        ai_frozen.as_ref(),
                        active_profile,
                        &validation_diags,
                        render_cfg.as_ref(),
                        var_cfg.as_ref(),
                        args.style,
                        args.format,
                        args.tt_hinting,
                        args.cff_hinting,
                        args.cff_keying,
                        args.cff_simplify,
                        args.cff_subroutinize,
                        args.woff2,
                        args.woff2_quality,
                        args.vertical,
                        args.gpos,
                        args.latin_metrics,
                        "gj",
                        if multi {
                            format!("GJ-Part{}", i + 1)
                        } else {
                            "GJ".to_string()
                        }
                        .as_str(),
                        (!otc_direct).then_some(path.as_path()),
                        chunk,
                        if i == 0 { unmatched } else { 0 },
                        fam_en.clone(),
                        fam_ja.clone(),
                        version_str.clone(),
                        args.remove_overlaps,
                        args.verify,
                        font_revision_override,
                    )?;
                    volumes.push(vol);
                    volume_blobs.push(blob);
                }
            }
            CliFontSet::All => {
                let ipamj_path = args
                    .ipamj
                    .as_ref()
                    .ok_or("--ipamj is required for --set all")?;
                let acgjm_path = args
                    .acgjm
                    .as_ref()
                    .ok_or("--acgjm is required for --set all")?;
                if otc_file_arg {
                    if let Some(parent) = args.out.parent()
                        && !parent.as_os_str().is_empty()
                    {
                        fs::create_dir_all(parent)?;
                    }
                } else {
                    fs::create_dir_all(&args.out)?;
                }

                let ipamj_ref = RefFont::load(ipamj_path, "IPAmj")?;
                let acgjm_ref = RefFont::load(acgjm_path, "acgjm")?;

                let ext = args.format.volume_ext();

                // Volume 1: MJ
                let (mut mj_targets, mj_unmatched) = collect_mj_targets(&store, &ipamj_ref);
                if let Some(lim) = args.limit {
                    mj_targets.truncate(lim);
                }
                apply_overlay_to_targets(&mut mj_targets, &overlay_entries);
                let mj_fam_en = match (&args.family, args.style) {
                    (Some(f), _) => format!("{f} MJ"),
                    (None, CliStyle::Mincho) => "Bunsen Mincho MJ".to_string(),
                    (None, CliStyle::Gothic) => "Bunsen Gothic MJ".to_string(),
                };
                let mj_fam_ja = match (&args.family_ja, args.style) {
                    (Some(f), _) => Some(format!("{f} MJ")),
                    (None, CliStyle::Mincho) => Some("文選明朝 MJ".to_string()),
                    (None, CliStyle::Gothic) => Some("文選ゴシック MJ".to_string()),
                };
                let mj_out = args.out.join(format!("{prefix}-MJ{var_suffix}.{ext}"));
                let (mj_vol, mj_blob) = build_volume_dispatch(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    render_cfg.as_ref(),
                    var_cfg.as_ref(),
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    args.cff_keying,
                    args.cff_simplify,
                    args.cff_subroutinize,
                    args.woff2,
                    args.woff2_quality,
                    args.vertical,
                    args.gpos,
                    args.latin_metrics,
                    "mj",
                    "MJ",
                    (!otc_direct).then_some(mj_out.as_path()),
                    mj_targets,
                    mj_unmatched,
                    mj_fam_en,
                    mj_fam_ja,
                    version_str.clone(),
                    args.remove_overlaps,
                    args.verify,
                        font_revision_override,
                )?;
                volumes.push(mj_vol);
                volume_blobs.push(mj_blob);

                // Volume 2: GJ
                let (mut gj_targets, gj_unmatched) =
                    collect_gj_targets(&store, &acgjm_ref, &ai_match_kinds);
                if let Some(lim) = args.limit {
                    gj_targets.truncate(lim);
                }
                apply_overlay_to_targets(&mut gj_targets, &overlay_entries);
                let gj_fam_en = match (&args.family, args.style) {
                    (Some(f), _) => format!("{f} GJ"),
                    (None, CliStyle::Mincho) => "Bunsen Mincho GJ".to_string(),
                    (None, CliStyle::Gothic) => "Bunsen Gothic GJ".to_string(),
                };
                let gj_fam_ja = match (&args.family_ja, args.style) {
                    (Some(f), _) => Some(format!("{f} GJ")),
                    (None, CliStyle::Mincho) => Some("文選明朝 GJ".to_string()),
                    (None, CliStyle::Gothic) => Some("文選ゴシック GJ".to_string()),
                };
                let gj_out = args.out.join(format!("{prefix}-GJ{var_suffix}.{ext}"));
                let (gj_vol, gj_blob) = build_volume_dispatch(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    render_cfg.as_ref(),
                    var_cfg.as_ref(),
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    args.cff_keying,
                    args.cff_simplify,
                    args.cff_subroutinize,
                    args.woff2,
                    args.woff2_quality,
                    args.vertical,
                    args.gpos,
                    args.latin_metrics,
                    "gj",
                    "GJ",
                    (!otc_direct).then_some(gj_out.as_path()),
                    gj_targets,
                    gj_unmatched,
                    gj_fam_en,
                    gj_fam_ja,
                    version_str,
                    args.remove_overlaps,
                    args.verify,
                        font_revision_override,
                )?;
                volumes.push(gj_vol);
                volume_blobs.push(gj_blob);
            }
            CliFontSet::Ex => {
                let unicode_data_path = args
                    .unicode_data
                    .as_ref()
                    .ok_or("--unicode-data is required for --set ex")?;
                let ucd_text = fs::read_to_string(unicode_data_path)?;
                let repertoire = crate::pancjk::parse_unicode_cjk_and_aux(&ucd_text)?;
                let svs_entries = args
                    .svs
                    .as_ref()
                    .map(|p| fs::read_to_string(p).map(|t| crate::pancjk::parse_cjk_svs(&t)))
                    .transpose()?
                    .unwrap_or_default();
                let ivd_entries = args
                    .ivd
                    .as_ref()
                    .map(|p| fs::read_to_string(p).map(|t| crate::pancjk::parse_ivd_sequences(&t)))
                    .transpose()?
                    .unwrap_or_default();
                let mut excluded_cps: HashSet<char> = HashSet::new();
                let mut excluded_uvs: HashSet<(char, char)> = HashSet::new();
                if let Some(ipamj_path) = args.ipamj.as_ref() {
                    let ipamj_ref = RefFont::load(ipamj_path, "IPAmj")?;
                    let (mj_targets, _) = collect_mj_targets(&store, &ipamj_ref);
                    for t in &mj_targets {
                        excluded_cps.extend(t.base_cps.iter().copied());
                        excluded_uvs.extend(t.ivs_pairs.iter().copied());
                    }
                }
                let (mut targets, summary) = crate::pancjk::collect_ex_only_targets(
                    &store,
                    &repertoire,
                    &excluded_cps,
                    &excluded_uvs,
                    &svs_entries,
                    &ivd_entries,
                );
                if let Some(lim) = args.limit {
                    targets.truncate(lim);
                }
                apply_overlay_to_targets(&mut targets, &overlay_entries);
                let unmatched = summary.unicode_cjk_ideographs_unresolved
                    + summary.unicode_aux_unresolved
                    + summary.svs_unresolved
                    + summary.ivd_unresolved;
                pancjk_coverage = Some(summary);
                let fam_en = args.family.clone().unwrap_or_else(|| match args.style {
                    CliStyle::Mincho => "Bunsen Mincho EX".to_string(),
                    CliStyle::Gothic => "Bunsen Gothic EX".to_string(),
                });
                let fam_ja = args.family_ja.clone().or_else(|| match args.style {
                    CliStyle::Mincho => Some("文選明朝 EX".to_string()),
                    CliStyle::Gothic => Some("文選ゴシック EX".to_string()),
                });
                let chunks = split_targets_into_chunks(targets);
                let multi = chunks.len() > 1;
                for (i, chunk) in chunks.into_iter().enumerate() {
                    let path = if multi {
                        suffixed_part_path(&args.out, i)
                    } else {
                        args.out.clone()
                    };
                    let (vol, blob) = build_volume_dispatch(
                        &store,
                        ai_frozen.as_ref(),
                        active_profile,
                        &validation_diags,
                        render_cfg.as_ref(),
                        var_cfg.as_ref(),
                        args.style,
                        args.format,
                        args.tt_hinting,
                        args.cff_hinting,
                        args.cff_keying,
                        args.cff_simplify,
                        args.cff_subroutinize,
                        args.woff2,
                        args.woff2_quality,
                        args.vertical,
                        args.gpos,
                        args.latin_metrics,
                        "ex",
                        if multi {
                            format!("EX-Part{}", i + 1)
                        } else {
                            "EX".to_string()
                        }
                        .as_str(),
                        (!otc_direct).then_some(path.as_path()),
                        chunk,
                        if i == 0 { unmatched } else { 0 },
                        fam_en.clone(),
                        fam_ja.clone(),
                        version_str.clone(),
                        args.remove_overlaps,
                        args.verify,
                        font_revision_override,
                    )?;
                    volumes.push(vol);
                    volume_blobs.push(blob);
                }
            }
            CliFontSet::Pancjk => {
                let ipamj_path = args
                    .ipamj
                    .as_ref()
                    .ok_or("--ipamj is required for --set pancjk")?;
                let acgjm_path = args
                    .acgjm
                    .as_ref()
                    .ok_or("--acgjm is required for --set pancjk")?;
                let unicode_data_path = args
                    .unicode_data
                    .as_ref()
                    .ok_or("--unicode-data is required for --set pancjk")?;
                if otc_direct && args.face != CliPanCjkFace::All {
                    return Err("--face <mj|gj|ex> cannot be combined with --format otc (use --format otf --no-pack-otc then moji-kage pack-otc)".into());
                }
                if otc_file_arg {
                    if let Some(parent) = args.out.parent()
                        && !parent.as_os_str().is_empty()
                    {
                        fs::create_dir_all(parent)?;
                    }
                } else {
                    fs::create_dir_all(&args.out)?;
                }

                let ipamj_ref = RefFont::load(ipamj_path, "IPAmj")?;
                let acgjm_ref = RefFont::load(acgjm_path, "acgjm")?;
                let ucd_text = fs::read_to_string(unicode_data_path)?;
                let repertoire = crate::pancjk::parse_unicode_cjk_and_aux(&ucd_text)?;
                let svs_entries = args
                    .svs
                    .as_ref()
                    .map(|p| fs::read_to_string(p).map(|t| crate::pancjk::parse_cjk_svs(&t)))
                    .transpose()?
                    .unwrap_or_default();
                let ivd_entries = args
                    .ivd
                    .as_ref()
                    .map(|p| fs::read_to_string(p).map(|t| crate::pancjk::parse_ivd_sequences(&t)))
                    .transpose()?
                    .unwrap_or_default();

                let ext = args.format.volume_ext();

                let (mut mj_targets, mj_unmatched) = collect_mj_targets(&store, &ipamj_ref);
                apply_overlay_to_targets(&mut mj_targets, &overlay_entries);
                let (mut gj_targets, gj_unmatched) =
                    collect_gj_targets(&store, &acgjm_ref, &ai_match_kinds);
                if let Some(lim) = args.limit {
                    gj_targets.truncate(lim);
                }
                apply_overlay_to_targets(&mut gj_targets, &overlay_entries);

                let (mut ex_targets, summary) = crate::pancjk::plan_pancjk_volumes(
                    &store,
                    &mut mj_targets,
                    gj_targets.len(),
                    &repertoire,
                    &svs_entries,
                    &ivd_entries,
                );
                if let Some(lim) = args.limit {
                    mj_targets.truncate(lim);
                    ex_targets.truncate(lim);
                }
                tag_overlay_provenance(&mut mj_targets, &overlay_entries);
                tag_overlay_provenance(&mut ex_targets, &overlay_entries);

                let ex_unmatched = summary.unicode_cjk_ideographs_unresolved
                    + summary.unicode_aux_unresolved
                    + summary.svs_unresolved
                    + summary.ivd_unresolved;
                println!(
                    "Pan-CJK plan: ideographs {}/{}, aux {}/{}, SVS {}/{}, IVD {}/{}, MJ={} (0-GID UVS {}, +{} new UVS, {} overflow), GJ={}, EX={} (scalars {}, 0-GID UVS {}, +{} new UVS), total={}",
                    summary.unicode_cjk_ideographs_covered,
                    summary.unicode_cjk_ideographs_total,
                    summary.unicode_aux_covered,
                    summary.unicode_aux_total,
                    summary.svs_covered,
                    summary.svs_total,
                    summary.ivd_covered,
                    summary.ivd_total,
                    summary.mj_glyphs,
                    summary.mj_uvs_zero_gid_reused,
                    summary.mj_uvs_new_glyphs,
                    summary.mj_uvs_overflow_to_ex,
                    summary.gj_pup_glyphs,
                    ex_targets.len(),
                    summary.ex_scalar_glyphs,
                    summary.ex_uvs_zero_gid_reused,
                    summary.ex_uvs_new_glyphs,
                    summary.total_otc_character_glyphs,
                );
                pancjk_coverage = Some(summary);

                // Face 0: MJ (IPAmj base + co-located IVS/SVS)
                if matches!(args.face, CliPanCjkFace::All | CliPanCjkFace::Mj) {
                let mj_fam_en = match (&args.family, args.style) {
                    (Some(f), _) => format!("{f} MJ"),
                    (None, CliStyle::Mincho) => "Bunsen Mincho MJ".to_string(),
                    (None, CliStyle::Gothic) => "Bunsen Gothic MJ".to_string(),
                };
                let mj_fam_ja = match (&args.family_ja, args.style) {
                    (Some(f), _) => Some(format!("{f} MJ")),
                    (None, CliStyle::Mincho) => Some("文選明朝 MJ".to_string()),
                    (None, CliStyle::Gothic) => Some("文選ゴシック MJ".to_string()),
                };
                let mj_out = args.out.join(format!("{prefix}-MJ{var_suffix}.{ext}"));
                let (mj_vol, mj_blob) = build_volume_dispatch(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    render_cfg.as_ref(),
                    var_cfg.as_ref(),
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    args.cff_keying,
                    args.cff_simplify,
                    args.cff_subroutinize,
                    args.woff2,
                    args.woff2_quality,
                    args.vertical,
                    args.gpos,
                    args.latin_metrics,
                    "mj",
                    "MJ",
                    (!otc_direct).then_some(mj_out.as_path()),
                    mj_targets,
                    mj_unmatched,
                    mj_fam_en,
                    mj_fam_ja,
                    version_str.clone(),
                    args.remove_overlaps,
                    args.verify,
                        font_revision_override,
                )?;
                volumes.push(mj_vol);
                volume_blobs.push(mj_blob);
                }

                // Face 1: GJ (Plane-16 PUP glyphs)
                if matches!(args.face, CliPanCjkFace::All | CliPanCjkFace::Gj) {
                let gj_fam_en = match (&args.family, args.style) {
                    (Some(f), _) => format!("{f} GJ"),
                    (None, CliStyle::Mincho) => "Bunsen Mincho GJ".to_string(),
                    (None, CliStyle::Gothic) => "Bunsen Gothic GJ".to_string(),
                };
                let gj_fam_ja = match (&args.family_ja, args.style) {
                    (Some(f), _) => Some(format!("{f} GJ")),
                    (None, CliStyle::Mincho) => Some("文選明朝 GJ".to_string()),
                    (None, CliStyle::Gothic) => Some("文選ゴシック GJ".to_string()),
                };
                let gj_out = args.out.join(format!("{prefix}-GJ{var_suffix}.{ext}"));
                let (gj_vol, gj_blob) = build_volume_dispatch(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    render_cfg.as_ref(),
                    var_cfg.as_ref(),
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    args.cff_keying,
                    args.cff_simplify,
                    args.cff_subroutinize,
                    args.woff2,
                    args.woff2_quality,
                    args.vertical,
                    args.gpos,
                    args.latin_metrics,
                    "gj",
                    "GJ",
                    (!otc_direct).then_some(gj_out.as_path()),
                    gj_targets,
                    gj_unmatched,
                    gj_fam_en,
                    gj_fam_ja,
                    version_str.clone(),
                    args.remove_overlaps,
                    args.verify,
                        font_revision_override,
                )?;
                volumes.push(gj_vol);
                volume_blobs.push(gj_blob);
                }

                // Face 2: EX (Unicode CJK Ext A..J + Compat + Aux + EX-base IVS/SVS)
                if matches!(args.face, CliPanCjkFace::All | CliPanCjkFace::Ex) {
                let ex_fam_en = match (&args.family, args.style) {
                    (Some(f), _) => format!("{f} EX"),
                    (None, CliStyle::Mincho) => "Bunsen Mincho EX".to_string(),
                    (None, CliStyle::Gothic) => "Bunsen Gothic EX".to_string(),
                };
                let ex_fam_ja = match (&args.family_ja, args.style) {
                    (Some(f), _) => Some(format!("{f} EX")),
                    (None, CliStyle::Mincho) => Some("文選明朝 EX".to_string()),
                    (None, CliStyle::Gothic) => Some("文選ゴシック EX".to_string()),
                };
                let ex_chunks = split_targets_into_chunks(ex_targets);
                let ex_multi = ex_chunks.len() > 1;
                for (i, chunk) in ex_chunks.into_iter().enumerate() {
                    let ex_out = if ex_multi {
                        args.out
                            .join(format!("{prefix}-EX-Part{}{var_suffix}.{ext}", i + 1))
                    } else {
                        args.out.join(format!("{prefix}-EX{var_suffix}.{ext}"))
                    };
                    let (ex_vol, ex_blob) = build_volume_dispatch(
                        &store,
                        ai_frozen.as_ref(),
                        active_profile,
                        &validation_diags,
                        render_cfg.as_ref(),
                        var_cfg.as_ref(),
                        args.style,
                        args.format,
                        args.tt_hinting,
                        args.cff_hinting,
                        args.cff_keying,
                        args.cff_simplify,
                        args.cff_subroutinize,
                        args.woff2,
                        args.woff2_quality,
                        args.vertical,
                        args.gpos,
                        args.latin_metrics,
                        "ex",
                        if ex_multi {
                            format!("EX-Part{}", i + 1)
                        } else {
                            "EX".to_string()
                        }
                        .as_str(),
                        (!otc_direct).then_some(ex_out.as_path()),
                        chunk,
                        if i == 0 { ex_unmatched } else { 0 },
                        ex_fam_en.clone(),
                        ex_fam_ja.clone(),
                        version_str.clone(),
                        args.remove_overlaps,
                        args.verify,
                        font_revision_override,
                    )?;
                    volumes.push(ex_vol);
                    volume_blobs.push(ex_blob);
                }
                }
            }
        }
    }

    let skip_single_face_otc =
        args.set == CliFontSet::Pancjk && args.face != CliPanCjkFace::All;
    let (collection_path, collection_bytes, collection_verification) =
        if (otc_direct || (args.pack_otc && !skip_single_face_otc)) && !volume_blobs.is_empty() {
            let col_ext = args.format.collection_ext();
            let col_path = if otc_file_arg {
                args.out.clone()
            } else if args.set == CliFontSet::All && args.glyphs.is_none() {
                args.out.join(format!("{prefix}{var_suffix}.{col_ext}"))
            } else if args.set == CliFontSet::Pancjk && args.glyphs.is_none() {
                args.out
                    .join(format!("{prefix}-PanCJK{var_suffix}.{col_ext}"))
            } else if args.out.extension().is_some() {
                args.out.with_extension(col_ext)
            } else {
                args.out.join(format!("{prefix}.{col_ext}"))
            };
            let refs: Vec<&[u8]> = volume_blobs.iter().map(Vec::as_slice).collect();
            let col_bytes = build_sfnt_collection(&refs)?;
            if let Some(parent) = col_path.parent()
                && !parent.as_os_str().is_empty()
            {
                fs::create_dir_all(parent)?;
            }
            fs::write(&col_path, &col_bytes)?;

            let col_ver = if args.verify {
                let rep = verify_collection(&col_bytes)?;
                for (face_idx, f) in rep.faces.iter().enumerate() {
                    let vert_bad = f.vertical.as_ref().is_some_and(|v| {
                        v.gsub_invalid_target_gids > 0 || (v.has_vorg && !v.vorg_sorted_ok)
                    });
                    let gpos_bad = f.gpos.as_ref().is_some_and(|g| {
                        g.present
                            && (g.invalid_gids > 0
                                || !g.scripts_sorted
                                || !g.features_sorted
                                || !g.os2_max_context_valid)
                    });
                    let var_bad = f.variable.as_ref().is_some_and(|vr| {
                        vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0
                    });
                    if f.outline_draw_errors > 0
                        || f.hinted_draw_errors > 0
                        || f.non_finite_coords > 0
                        || vert_bad
                        || gpos_bad
                        || var_bad
                    {
                        return Err(format!(
                            "collection face {face_idx} failed verification for {}: draw_errors={}, hinted_draw_errors={}, non_finite={}, vert_bad={vert_bad}, gpos_bad={gpos_bad}, var_bad={var_bad}",
                            col_path.display(),
                            f.outline_draw_errors,
                            f.hinted_draw_errors,
                            f.non_finite_coords
                        )
                        .into());
                    }
                }
                println!(
                    "  Verified collection {}: {} face(s), {} total glyphs, {} bytes, draw_err=0, hinted_err=0",
                    col_path.display(),
                    rep.num_faces,
                    rep.total_glyphs,
                    rep.file_bytes
                );
                Some(rep)
            } else {
                None
            };

            println!(
                "Packed collection {} ({} face(s), {} bytes)",
                col_path.display(),
                volume_blobs.len(),
                col_bytes.len()
            );
            (
                Some(col_path.display().to_string()),
                Some(col_bytes.len()),
                col_ver,
            )
        } else {
            (None, None, None)
        };

    let manifest_path = args.manifest.unwrap_or_else(|| {
        if matches!(args.set, CliFontSet::All | CliFontSet::Pancjk)
            && args.glyphs.is_none()
            && !otc_file_arg
        {
            let set_tag = if args.set == CliFontSet::Pancjk {
                if args.face != CliPanCjkFace::All {
                    format!("-pancjk-{}", args.face.as_str())
                } else {
                    "-pancjk".to_string()
                }
            } else {
                String::new()
            };
            args.out.join(if args.variable {
                format!("manifest{set_tag}-vf.json")
            } else {
                format!("manifest{set_tag}{}.json", args.weight.suffix())
            })
        } else {
            let s = args.out.to_string_lossy();
            PathBuf::from(format!("{s}.manifest.json"))
        }
    });

    let total_seconds = total_t0.elapsed().as_secs_f64();
    let full_manifest = FontBuildManifest {
        weight: args.weight,
        weight_class: args.weight.metadata().1,
        finish_mode: args.finish.as_str().to_string(),
        finish_feet: args.finish_feet,
        finish_crossbar: args.finish_crossbar,
        variable: args.variable,
        style: match args.style {
            CliStyle::Mincho => "mincho".to_string(),
            CliStyle::Gothic => "gothic".to_string(),
        },
        format: args.format.as_str().to_string(),
        tt_hinting: args.tt_hinting.as_str().to_string(),
        cff_hinting: args.cff_hinting.as_str().to_string(),
        cff_keying: args.cff_keying.as_str().to_string(),
        cff_simplify: args.cff_simplify,
        cff_subroutinize: args.cff_subroutinize,
        vertical_mode: args.vertical.as_str().to_string(),
        gpos_mode: args.gpos.as_str().to_string(),
        latin_metrics: args.latin_metrics.as_str().to_string(),
        preset_name,
        dump_path: args.dump.display().to_string(),
        ai_catalog_path: args.ai_catalog.as_ref().map(|p| p.display().to_string()),
        overlay_kage_path: args.overlay_kage.as_ref().map(|p| p.display().to_string()),
        parts_config_path: args.parts_config.as_ref().map(|p| p.display().to_string()),
        parts_profile: active_profile.map(|p| p.name.clone()),
        remove_overlaps: args.remove_overlaps,
        total_seconds,
        volumes,
        collection_path,
        collection_bytes,
        collection_verification,
        pancjk_coverage,
    };

    if let Some(parent) = manifest_path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    fs::write(
        &manifest_path,
        serde_json::to_string_pretty(&full_manifest)?,
    )?;
    println!(
        "Wrote manifest {} ({} volume(s), total {:.2}s)",
        manifest_path.display(),
        full_manifest.volumes.len(),
        total_seconds
    );

    Ok(())
}

pub fn run_verify_font(
    font_path: &Path,
    json_out: Option<&Path>,
) -> Result<(), Box<dyn std::error::Error>> {
    let raw_bytes = fs::read(font_path)?;
    let bytes = if raw_bytes.starts_with(b"wOF2") {
        crate::woff2_io::decode_woff2_to_sfnt(&raw_bytes)?
    } else {
        raw_bytes
    };
    if bytes.starts_with(b"ttcf") {
        let rep = verify_collection(&bytes)?;
        println!(
            "Verified SFNT Collection: {} ({} face(s), {} total glyphs, {} bytes)",
            font_path.display(),
            rep.num_faces,
            rep.total_glyphs,
            rep.file_bytes
        );
        for (idx, face) in rep.faces.iter().enumerate() {
            println!(
                "  face[{idx}]: format={}, glyphs={} ({} non-empty, {} empty), upem={}, cmap={}, ivs={}, families={:?}",
                face.outline_format,
                face.num_glyphs,
                face.non_empty_glyphs,
                face.empty_glyphs,
                face.units_per_em,
                face.cmap_mappings,
                face.ivs_mappings,
                face.family_names
            );
            println!(
                "    outlines: contours={}, commands={}, cubics={}, quads={}, draw_err={}, hinted_err={}, non_finite={}",
                face.total_contours,
                face.total_commands,
                face.total_cubic_commands,
                face.total_quad_commands,
                face.outline_draw_errors,
                face.hinted_draw_errors,
                face.non_finite_coords
            );
            if let Some(ref ch) = face.cff_hinting {
                println!(
                    "    cff: is_cid={}, fds={}, gsubrs={}, lsubrs={}, hinted_glyphs={}, h_stems={}, v_stems={}, hintmasks={}, cntrmasks={}, lang_group={:?}, StdHW={:?}, StdVW={:?}",
                    ch.is_cid,
                    ch.fd_count,
                    ch.global_subrs,
                    ch.local_subrs_total,
                    ch.hinted_glyphs,
                    ch.total_h_stems,
                    ch.total_v_stems,
                    ch.hintmask_glyphs,
                    ch.cntrmask_glyphs,
                    ch.language_group,
                    ch.std_hw,
                    ch.std_vw
                );
            }
            if let Some(ref v) = face.vertical {
                println!(
                    "    vert: vhea={} (long={}), vmtx={}, vorg={:?} (overrides={}, sorted={}), gsub_vert={}, scripts={:?}, invalid_targets={}",
                    v.has_vhea,
                    v.vhea_num_long_ver_metrics,
                    v.has_vmtx,
                    v.vorg_default_y,
                    v.vorg_override_count,
                    v.vorg_sorted_ok,
                    v.gsub_vert_count,
                    v.gsub_scripts,
                    v.gsub_invalid_target_gids
                );
            }
            if let Some(ref g) = face.gpos {
                println!(
                    "    gpos: present={}, features={:?}, lookups={}, single={}, pair1={}, pair2={}, invalid_gids={}, os2_max_ctx={}",
                    g.present,
                    g.features,
                    g.lookup_count,
                    g.single_pos_subtables,
                    g.pair_pos_format1_subtables,
                    g.pair_pos_format2_subtables,
                    g.invalid_gids,
                    g.os2_max_context
                );
            }
            if let Some(ref vr) = face.variable {
                println!(
                    "    variable: axes={:?}, instances={}, avar={}, STAT={}, HVAR={}, VVAR={}, gvar={}, cff2={} (gsubrs={}, lsubrs={}), sampled_draw_err={}, sampled_non_finite={}",
                    vr.axes,
                    vr.instance_count,
                    vr.has_avar,
                    vr.has_stat,
                    vr.has_hvar,
                    vr.has_vvar,
                    vr.has_gvar,
                    vr.has_cff2,
                    vr.cff2_global_subrs,
                    vr.cff2_local_subrs_total,
                    vr.sampled_draw_errors,
                    vr.sampled_non_finite_coords
                );
            }
        }

        if let Some(out_path) = json_out {
            if let Some(parent) = out_path.parent()
                && !parent.as_os_str().is_empty()
            {
                fs::create_dir_all(parent)?;
            }
            fs::write(out_path, serde_json::to_string_pretty(&rep)?)?;
            println!("Wrote collection verification JSON -> {}", out_path.display());
        }

        for (idx, face) in rep.faces.iter().enumerate() {
            let vert_bad = face.vertical.as_ref().is_some_and(|v| {
                v.gsub_invalid_target_gids > 0 || (v.has_vorg && !v.vorg_sorted_ok)
            });
            let gpos_bad = face.gpos.as_ref().is_some_and(|g| {
                g.present
                    && (g.invalid_gids > 0
                        || !g.scripts_sorted
                        || !g.features_sorted
                        || !g.os2_max_context_valid)
            });
            let var_bad = face
                .variable
                .as_ref()
                .is_some_and(|vr| vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0);
            if face.outline_draw_errors > 0
                || face.hinted_draw_errors > 0
                || face.non_finite_coords > 0
                || vert_bad
                || gpos_bad
                || var_bad
            {
                return Err(format!(
                    "collection verification failed at face {idx}: outline_draw_errors={}, hinted_draw_errors={}, non_finite_coords={}, vert_bad={vert_bad}, gpos_bad={gpos_bad}, var_bad={var_bad}",
                    face.outline_draw_errors, face.hinted_draw_errors, face.non_finite_coords
                )
                .into());
            }
        }
        return Ok(());
    }

    let report = verify_font(&bytes, &[], &[])?;

    println!(
        "Verified SFNT font ({}): {}",
        report.outline_format,
        font_path.display()
    );
    println!(
        "  size: {} bytes | upem: {} | families: {:?}",
        report.file_bytes, report.units_per_em, report.family_names
    );
    println!(
        "  glyphs: {} total ({} non-empty, {} empty)",
        report.num_glyphs, report.non_empty_glyphs, report.empty_glyphs
    );
    println!(
        "  mappings: {} cmap, {} IVS (Format 14)",
        report.cmap_mappings, report.ivs_mappings
    );
    println!(
        "  widths: {} halfwidth, {} fullwidth, {} other/zero",
        report.halfwidth_glyphs, report.fullwidth_glyphs, report.other_width_glyphs
    );
    println!(
        "  outlines: {} contours, {} commands (cubics={}, quads={}, max_pts={}, max_ctrs={}, max_instr={})",
        report.total_contours,
        report.total_commands,
        report.total_cubic_commands,
        report.total_quad_commands,
        report.max_points,
        report.max_contours,
        report.max_size_of_instructions
    );
    if let Some(ref ch) = report.cff_hinting {
        println!(
            "  cff: is_cid={}, fds={}, gsubrs={}, lsubrs={}, hinted_glyphs={}, h_stems={}, v_stems={}, hintmasks={}, cntrmasks={}, lang_group={:?}, StdHW={:?}, StdVW={:?}, StemSnapH={:?}, StemSnapV={:?}",
            ch.is_cid,
            ch.fd_count,
            ch.global_subrs,
            ch.local_subrs_total,
            ch.hinted_glyphs,
            ch.total_h_stems,
            ch.total_v_stems,
            ch.hintmask_glyphs,
            ch.cntrmask_glyphs,
            ch.language_group,
            ch.std_hw,
            ch.std_vw,
            ch.stem_snap_h,
            ch.stem_snap_v
        );
    }
    if let Some(ref v) = report.vertical {
        println!(
            "  vert: vhea={} (long={}), vmtx={}, vorg={:?} (overrides={}, sorted={}), gsub_vert={}, scripts={:?}, invalid_targets={}",
            v.has_vhea,
            v.vhea_num_long_ver_metrics,
            v.has_vmtx,
            v.vorg_default_y,
            v.vorg_override_count,
            v.vorg_sorted_ok,
            v.gsub_vert_count,
            v.gsub_scripts,
            v.gsub_invalid_target_gids
        );
    }
    if let Some(ref g) = report.gpos {
        println!(
            "  gpos: present={}, features={:?}, lookups={}, single={}, pair1={}, pair2={}, invalid_gids={}, os2_max_ctx={}",
            g.present,
            g.features,
            g.lookup_count,
            g.single_pos_subtables,
            g.pair_pos_format1_subtables,
            g.pair_pos_format2_subtables,
            g.invalid_gids,
            g.os2_max_context
        );
    }
    if let Some(ref vr) = report.variable {
        println!(
            "  variable: axes={:?}, instances={}, avar={}, STAT={}, HVAR={}, VVAR={}, gvar={}, cff2={} (gsubrs={}, lsubrs={}), sampled_draw_err={}, sampled_non_finite={}",
            vr.axes,
            vr.instance_count,
            vr.has_avar,
            vr.has_stat,
            vr.has_hvar,
            vr.has_vvar,
            vr.has_gvar,
            vr.has_cff2,
            vr.cff2_global_subrs,
            vr.cff2_local_subrs_total,
            vr.sampled_draw_errors,
            vr.sampled_non_finite_coords
        );
    }
    println!(
        "  OS/2 ulUnicodeRange: [0x{:08x}, 0x{:08x}, 0x{:08x}, 0x{:08x}]",
        report.os2_unicode_ranges[0],
        report.os2_unicode_ranges[1],
        report.os2_unicode_ranges[2],
        report.os2_unicode_ranges[3]
    );
    println!(
        "  checks: outline_draw_errors={}, hinted_draw_errors={}, non_finite_coords={}",
        report.outline_draw_errors, report.hinted_draw_errors, report.non_finite_coords
    );

    if let Some(out_path) = json_out {
        if let Some(parent) = out_path.parent()
            && !parent.as_os_str().is_empty()
        {
            fs::create_dir_all(parent)?;
        }
        fs::write(out_path, serde_json::to_string_pretty(&report)?)?;
        println!("Wrote verification JSON -> {}", out_path.display());
    }

    let vert_bad = report.vertical.as_ref().is_some_and(|v| {
        v.gsub_invalid_target_gids > 0 || (v.has_vorg && !v.vorg_sorted_ok)
    });
    let gpos_bad = report.gpos.as_ref().is_some_and(|g| {
        g.present
            && (g.invalid_gids > 0
                || !g.scripts_sorted
                || !g.features_sorted
                || !g.os2_max_context_valid)
    });
    let var_bad = report
        .variable
        .as_ref()
        .is_some_and(|vr| vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0);
    if report.outline_draw_errors > 0
        || report.hinted_draw_errors > 0
        || report.non_finite_coords > 0
        || vert_bad
        || gpos_bad
        || var_bad
    {
        return Err(format!(
            "font verification failed: outline_draw_errors={}, hinted_draw_errors={}, non_finite_coords={}, vert_bad={vert_bad}, gpos_bad={gpos_bad}, var_bad={var_bad}",
            report.outline_draw_errors, report.hinted_draw_errors, report.non_finite_coords
        )
        .into());
    }
    Ok(())
}

pub fn run_to_woff2(
    input: &Path,
    out: Option<&Path>,
    quality: u8,
    verify: bool,
) -> Result<(), Box<dyn std::error::Error>> {
    let sfnt_bytes = fs::read(input)?;
    let out_path = out
        .map(PathBuf::from)
        .unwrap_or_else(|| input.with_extension("woff2"));
    let q = quality.clamp(1, 11);
    let t0 = Instant::now();
    let woff2_bytes = crate::woff2_io::encode_sfnt_to_woff2(&sfnt_bytes, q)?;
    if let Some(parent) = out_path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    fs::write(&out_path, &woff2_bytes)?;
    let elapsed = t0.elapsed().as_secs_f64();
    let ratio = if sfnt_bytes.is_empty() {
        100.0
    } else {
        100.0 * woff2_bytes.len() as f64 / sfnt_bytes.len() as f64
    };
    if verify {
        let unpacked = crate::woff2_io::decode_woff2_to_sfnt(&woff2_bytes)?;
        let rep = verify_font_with_gids(&unpacked, &[], &[])?;
        let var_bad = rep
            .variable
            .as_ref()
            .is_some_and(|vr| vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0);
        if rep.outline_draw_errors > 0
            || rep.hinted_draw_errors > 0
            || rep.non_finite_coords > 0
            || var_bad
        {
            return Err(format!(
                "WOFF2 roundtrip verification failed for {}: draw_errors={}, hinted_draw_errors={}, non_finite={}, var_bad={var_bad}",
                out_path.display(),
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }
        println!(
            "Converted {} -> {} (q={}, {} -> {} bytes, {:.1}%, {:.2}s; verified format={}, {} glyphs, draw_err=0)",
            input.display(),
            out_path.display(),
            q,
            sfnt_bytes.len(),
            woff2_bytes.len(),
            ratio,
            elapsed,
            rep.outline_format,
            rep.num_glyphs,
        );
    } else {
        println!(
            "Converted {} -> {} (q={}, {} -> {} bytes, {:.1}%, {:.2}s)",
            input.display(),
            out_path.display(),
            q,
            sfnt_bytes.len(),
            woff2_bytes.len(),
            ratio,
            elapsed,
        );
    }
    Ok(())
}

pub fn run_pack_otc(
    inputs: &[PathBuf],
    out: &Path,
    verify: bool,
) -> Result<(), Box<dyn std::error::Error>> {
    if inputs.is_empty() {
        return Err("pack-otc requires at least one input font path".into());
    }
    let t0 = Instant::now();
    let mut blobs = Vec::with_capacity(inputs.len());
    for p in inputs {
        let bytes = fs::read(p)?;
        blobs.push(bytes);
    }
    let refs: Vec<&[u8]> = blobs.iter().map(Vec::as_slice).collect();
    let col_bytes = build_sfnt_collection(&refs)?;
    if let Some(parent) = out.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    fs::write(out, &col_bytes)?;

    if verify {
        let rep = verify_collection(&col_bytes)?;
        for (face_idx, f) in rep.faces.iter().enumerate() {
            let vert_bad = f.vertical.as_ref().is_some_and(|v| {
                v.gsub_invalid_target_gids > 0 || (v.has_vorg && !v.vorg_sorted_ok)
            });
            let gpos_bad = f.gpos.as_ref().is_some_and(|g| {
                g.present
                    && (g.invalid_gids > 0
                        || !g.scripts_sorted
                        || !g.features_sorted
                        || !g.os2_max_context_valid)
            });
            let var_bad = f.variable.as_ref().is_some_and(|vr| {
                vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0
            });
            if f.outline_draw_errors > 0
                || f.hinted_draw_errors > 0
                || f.non_finite_coords > 0
                || vert_bad
                || gpos_bad
                || var_bad
            {
                return Err(format!(
                    "collection face {face_idx} failed verification for {}: draw_errors={}, hinted_draw_errors={}, non_finite={}, vert_bad={vert_bad}, gpos_bad={gpos_bad}, var_bad={var_bad}",
                    out.display(),
                    f.outline_draw_errors,
                    f.hinted_draw_errors,
                    f.non_finite_coords
                )
                .into());
            }
        }
        println!(
            "  Verified collection {}: {} face(s), {} total glyphs, {} bytes, draw_err=0, hinted_err=0",
            out.display(),
            rep.num_faces,
            rep.total_glyphs,
            rep.file_bytes
        );
    }
    println!(
        "Packed collection {} ({} face(s), {} bytes, {:.2}s)",
        out.display(),
        blobs.len(),
        col_bytes.len(),
        t0.elapsed().as_secs_f64()
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn box_path(x0: f64, y0: f64, x1: f64, y1: f64) -> BezPath {
        let mut p = BezPath::new();
        p.move_to((x0, y0));
        p.line_to((x1, y0));
        p.line_to((x1, y1));
        p.line_to((x0, y1));
        p.close_path();
        p
    }

    #[test]
    fn determine_advance_width_handles_halfwidth_combining_and_wide_symbols() {
        let ascii = GlyphTarget {
            post_name: "a".into(),
            kage_name: "u0041".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['A'],
            ivs_pairs: vec![],
            ref_advance_width: 1200,
        };
        assert_eq!(
            determine_advance_width(&ascii, &box_path(15.0, 20.0, 88.0, 175.0), 2048),
            1024
        );
        assert_eq!(
            determine_advance_width(&ascii, &box_path(15.0, 20.0, 88.0, 175.0), 1000),
            500
        );

        let hw_kata = GlyphTarget {
            post_name: "aj100".into(),
            kage_name: "uff71".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['ｱ'],
            ivs_pairs: vec![],
            ref_advance_width: 1024,
        };
        assert_eq!(
            determine_advance_width(&hw_kata, &box_path(12.0, 25.0, 96.0, 170.0), 2048),
            1024
        );
        assert_eq!(
            determine_advance_width(&hw_kata, &box_path(12.0, 25.0, 96.0, 170.0), 1000),
            500
        );

        let wide_sym = GlyphTarget {
            post_name: "aj15459".into(),
            kage_name: "u221e".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['∞'],
            ivs_pairs: vec![],
            ref_advance_width: 1386,
        };
        assert_eq!(
            determine_advance_width(&wide_sym, &box_path(25.0, 60.0, 173.4, 140.0), 2048),
            2048
        );
        assert_eq!(
            determine_advance_width(&wide_sym, &box_path(25.0, 60.0, 173.4, 140.0), 1000),
            1000
        );

        let comb = GlyphTarget {
            post_name: "acutecomb".into(),
            kage_name: "u0301".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['\u{0301}'],
            ivs_pairs: vec![],
            ref_advance_width: 0,
        };
        assert_eq!(
            determine_advance_width(&comb, &box_path(40.0, 10.0, 70.0, 40.0), 2048),
            0
        );
        assert_eq!(
            determine_advance_width(&comb, &box_path(40.0, 10.0, 70.0, 40.0), 1000),
            0
        );

        let space = GlyphTarget {
            post_name: "space".into(),
            kage_name: "u0020".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec![' '],
            ivs_pairs: vec![],
            ref_advance_width: 594,
        };
        assert_eq!(determine_advance_width(&space, &BezPath::new(), 2048), 1024);
        assert_eq!(determine_advance_width(&space, &BezPath::new(), 1000), 500);

        let kanji = GlyphTarget {
            post_name: "mj000001".into(),
            kage_name: "jmj-000001".into(),
            provenance: "post_jmj".into(),
            base_cps: vec!['一'],
            ivs_pairs: vec![],
            ref_advance_width: 2048,
        };
        assert_eq!(
            determine_advance_width(&kanji, &box_path(14.0, 95.0, 186.0, 108.0), 2048),
            2048
        );
        assert_eq!(
            determine_advance_width(&kanji, &box_path(14.0, 95.0, 186.0, 108.0), 1000),
            1000
        );
    }

    #[test]
    fn overlay_and_chunk_splitting_preserve_mappings_and_ivs_colocation() {
        let tmp = std::env::temp_dir().join(format!("moji-ov-test-{}.txt", std::process::id()));
        fs::write(&tmp, "# comment\norg-0001\t1:0:0:20:20:180:180\tU+E010\n").unwrap();
        let mut store = MemoryGlyphStore::new();
        let ov = load_kage_overlay(&mut store, &tmp).unwrap().entries;
        let _ = fs::remove_file(&tmp);
        assert_eq!(ov.len(), 1);
        assert!(store.get("org-0001").is_some());

        let mut targets = vec![GlyphTarget {
            post_name: "old-e010".into(),
            kage_name: "ue010".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['\u{E010}'],
            ivs_pairs: vec![],
            ref_advance_width: 2048,
        }];
        apply_overlay_to_targets(&mut targets, &ov);
        assert!(targets[0].base_cps.is_empty());
        assert_eq!(targets[1].provenance, "overlay");
        assert_eq!(targets[1].base_cps, vec!['\u{E010}']);

        let chunks = split_targets_into_chunks(targets);
        assert_eq!(chunks.len(), 1);
    }

    #[test]
    fn build_single_volume_applies_parts_profile_and_records_impact() {
        let mut store = MemoryGlyphStore::new();
        store.insert("part_a", "1:0:0:20:40:180:40");
        store.insert("part_a@2", "1:0:0:20:40:180:40");
        store.insert("part_a@3", "1:0:0:20:60:180:60");
        store.insert("parent_hit", "99:0:0:0:0:200:200:part_a@2");
        store.insert("parent_keep", "99:0:0:0:0:200:200:part_a@3");

        let cfg: moji_kage_format::PartSubstitutionConfig = serde_json::from_str(
            r#"{
                "schema_version": 1,
                "default_profile": "test",
                "profiles": {
                    "test": {
                        "rules": [
                            {
                                "source": "part_a",
                                "selector": { "kind": "exact", "version": 2 },
                                "target": "part_custom"
                            }
                        ],
                        "custom_parts": {
                            "part_custom": "1:0:0:20:100:180:100$1:0:0:100:20:100:180"
                        }
                    }
                }
            }"#,
        )
        .unwrap();
        let profile = cfg.resolve_profile(Some("test")).unwrap();
        let validation = moji_kage_format::validate_profile(&store, &profile);
        assert!(validation.is_valid);

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-parts-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_ttf = out_dir.join("test.ttf");

        let targets = vec![
            GlyphTarget {
                post_name: "p_hit".into(),
                kage_name: "parent_hit".into(),
                provenance: "glyph_list".into(),
                base_cps: vec!['一'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
            GlyphTarget {
                post_name: "p_keep".into(),
                kage_name: "parent_keep".into(),
                provenance: "glyph_list".into(),
                base_cps: vec!['丁'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
        ];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (manifest, _bytes) = build_single_volume(
            &store,
            None,
            Some(&profile),
            &validation.diagnostics,
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestVol",
            Some(&out_ttf),
            targets,
            0,
            "Test Family".into(),
            None,
            "Version 0.1.0".into(),
            false,
            true,
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert_eq!(manifest.substituted_glyph_count, Some(1));
        let summary = manifest.substitution_summary.as_ref().unwrap();
        assert_eq!(summary.affected_glyph_count, 1);
        assert_eq!(summary.total_substitution_hits, 1);
        assert_eq!(summary.rule_hits.len(), 1);
        assert_eq!(
            summary.rule_hits[0].sample_parent_glyphs,
            vec!["parent_hit".to_string()]
        );
        assert_eq!(
            summary.rule_hits[0].resolved_pairs[0]
                .target_resolved_key
                .as_deref(),
            Some("part_custom")
        );
        assert_eq!(
            manifest.verification.as_ref().unwrap().outline_draw_errors,
            0
        );
        assert!(manifest.raster_parity.as_ref().unwrap().min_iou >= 0.90);
    }

    #[test]
    fn build_single_volume_emits_verified_otf_with_cubics() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u0041".to_string(), "1:0:0:40:20:40:180");
        store.insert("u6c38".to_string(), "2:7:0:100:20:70:100:30:180");

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-otf-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_otf = out_dir.join("test.otf");

        let targets = vec![
            GlyphTarget {
                post_name: "A".into(),
                kage_name: "u0041".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['A'],
                ivs_pairs: vec![],
                ref_advance_width: 1024,
            },
            GlyphTarget {
                post_name: "u6c38".into(),
                kage_name: "u6c38".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['永'],
                ivs_pairs: vec![('永', '\u{E0100}')],
                ref_advance_width: 2048,
            },
        ];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (manifest, _otf_bytes) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Halfwidth,
            "custom",
            "TestOtf",
            Some(&out_otf),
            targets,
            0,
            "Test OTF Family".into(),
            Some("テスト明朝".into()),
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();
        let bytes = fs::read(&out_otf).unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert!(bytes.starts_with(b"OTTO"));
        assert_eq!(manifest.format, "otf");
        assert_eq!(manifest.cff_hinting, "auto");
        assert_eq!(manifest.cff_keying, "cid");
        assert_eq!(manifest.units_per_em, 1000);
        assert_eq!(manifest.halfwidth_glyphs, 1);
        assert_eq!(manifest.fullwidth_glyphs, 1);

        let rep = manifest.verification.as_ref().unwrap();
        assert_eq!(rep.outline_format, "cff");
        assert_eq!(rep.units_per_em, 1000);
        assert_eq!(rep.outline_draw_errors, 0);
        assert_eq!(rep.hinted_draw_errors, 0);
        assert_eq!(rep.non_finite_coords, 0);
        assert!(rep.total_cubic_commands > 0);
        assert_eq!(rep.total_quad_commands, 0);
        assert_eq!(rep.halfwidth_glyphs, 1);
        assert_eq!(rep.fullwidth_glyphs, 1);
        assert!(manifest.raster_parity.as_ref().unwrap().min_iou >= 0.90);
    }

    #[test]
    fn build_single_volume_emits_verified_hinted_ttf() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u4e09".to_string(),
            "1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160",
        );
        store.insert(
            "u53e3".to_string(),
            "1:0:0:35:35:35:165$1:0:2:35:35:165:35$1:0:0:165:35:165:165$1:0:0:35:165:165:165",
        );

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-hint-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_ttf = out_dir.join("hinted.ttf");

        let targets = vec![
            GlyphTarget {
                post_name: "u4e09".into(),
                kage_name: "u4e09".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['三'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
            GlyphTarget {
                post_name: "u53e3".into(),
                kage_name: "u53e3".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['口'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
        ];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (manifest, _ttf_bytes) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::StemGrid,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestHint",
            Some(&out_ttf),
            targets,
            0,
            "Test Hinted Family".into(),
            None,
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert_eq!(manifest.format, "ttf");
        assert_eq!(manifest.tt_hinting, "stem-grid");
        assert_eq!(manifest.units_per_em, 2048);

        let rep = manifest.verification.as_ref().unwrap();
        assert_eq!(rep.outline_format, "glyf");
        assert!(rep.max_size_of_instructions > 0);
        assert_eq!(rep.outline_draw_errors, 0);
        assert_eq!(rep.hinted_draw_errors, 0);
        assert_eq!(rep.non_finite_coords, 0);
        assert!(manifest.raster_parity.as_ref().unwrap().min_iou >= 0.90);
    }

    #[test]
    fn build_single_volume_emits_verified_hinted_otf() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u4e09".to_string(),
            "1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160",
        );
        store.insert(
            "u660e".to_string(),
            "1:0:0:20:40:80:40$1:0:0:20:95:80:95$1:0:0:20:150:80:150$1:0:2:20:40:20:150$1:0:2:80:40:80:150$1:0:0:110:42:180:42$1:0:0:110:97:180:97$1:0:0:110:152:180:152$1:0:2:110:42:110:152$1:0:2:180:42:180:152",
        );

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-cff-hint-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();

        let mk_targets = || {
            vec![
                GlyphTarget {
                    post_name: "u4e09".into(),
                    kage_name: "u4e09".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['三'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u660e".into(),
                    kage_name: "u660e".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['明'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
            ]
        };
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );

        let (m_auto, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestCffAuto",
            Some(&out_dir.join("auto.otf")),
            mk_targets(),
            0,
            "Test CFF Auto".into(),
            None,
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();

        let (m_none, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestCffNone",
            Some(&out_dir.join("none.otf")),
            mk_targets(),
            0,
            "Test CFF None".into(),
            None,
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert_eq!(m_auto.cff_hinting, "auto");
        assert_eq!(m_none.cff_hinting, "none");

        let r_auto = m_auto.verification.as_ref().unwrap();
        let c_auto = r_auto.cff_hinting.as_ref().unwrap();
        assert_eq!(r_auto.outline_draw_errors, 0);
        assert_eq!(r_auto.hinted_draw_errors, 0);
        assert_eq!(c_auto.language_group, Some(1));
        assert!(c_auto.std_hw.is_some());
        assert!(c_auto.hinted_glyphs >= 2);
        assert!(c_auto.hintmask_glyphs >= 1);
        assert!(c_auto.cntrmask_glyphs >= 1);

        let r_none = m_none.verification.as_ref().unwrap();
        let c_none = r_none.cff_hinting.as_ref().unwrap();
        assert_eq!(r_none.hinted_draw_errors, 0);
        assert_eq!(c_none.hinted_glyphs, 0);
        assert_eq!(c_none.std_hw, None);
    }

    #[test]
    fn build_single_volume_auto_vertical_emits_vorg_and_gsub_vert() {
        let mut store = MemoryGlyphStore::new();
        // Source A: GlyphWiki uXXXX-vert for Tu/Tr ('、', '「', 'ぁ') + JIS R exception ('―')
        store.insert("u3001", "1:0:0:35:155:60:180");
        store.insert("u3001-vert", "1:0:0:140:25:165:50");
        store.insert("u300c", "1:7032:32:130:26:130:132$2:7032:0:128:26:154:26:180:26");
        store.insert("u300c-vert", "1:0:0:70:175:180:175$1:0:0:180:130:180:175");
        store.insert("u3041", "1:0:0:50:80:140:80$1:0:0:95:40:95:160");
        store.insert("u3041-vert", "1:0:0:65:60:160:60$1:0:0:115:25:115:145");
        store.insert("u2015", "1:0:0:20:100:180:100");
        store.insert("u2015-vert", "1:0:0:100:20:100:180");
        // Shared-GID deduplication: '〜' and '～' share one GID and both have -vert defs
        store.insert("u301c", "2:7:8:15:110:50:60:101:101$2:7:8:185:90:150:140:99:99");
        store.insert("u301c-vert", "2:7:8:110:15:60:50:101:101$2:7:8:90:185:140:150:99:99");
        store.insert("uff5e-vert", "2:7:8:120:24:68:39:102:103$2:7:8:80:174:132:159:98:95");
        // UAX #50 vo=R exclusions + ASCII shared-GID guard (must NOT be substituted)
        store.insert("u2190", "1:0:0:30:100:170:100");
        store.insert("u2191", "1:0:0:100:30:100:170");
        store.insert("uff0d", "1:0:0:40:100:160:100");
        store.insert("u002d", "1:0:0:50:100:150:100");
        store.insert("u2010-vert", "1:0:0:100:50:100:150");
        // Source B: synthesized 90 deg CW fullwidth Tr semicolon '；' (no uff1b-vert)
        store.insert("uff1b", "1:0:0:95:60:95:85$1:0:0:95:125:80:155");

        let mk_targets = || {
            vec![
                GlyphTarget {
                    post_name: "u3001".into(),
                    kage_name: "u3001".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['、'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u300c".into(),
                    kage_name: "u300c".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['「'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u3041".into(),
                    kage_name: "u3041".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['ぁ'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u2015".into(),
                    kage_name: "u2015".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['―'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u301c".into(),
                    kage_name: "u301c".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['〜', '～'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u2190".into(),
                    kage_name: "u2190".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['←'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u2191".into(),
                    kage_name: "u2191".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['↑'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "uff0d".into(),
                    kage_name: "uff0d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['－'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u002d".into(),
                    kage_name: "u002d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['-', '‐'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "uff1b".into(),
                    kage_name: "uff1b".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['；'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
            ]
        };

        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (m_otf, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "VertAutoOtf",
            None,
            mk_targets(),
            0,
            "Vert Auto OTF".into(),
            None,
            "Version 0.7.0".into(),
            false,
            true,
        )
        .unwrap();

        assert_eq!(m_otf.vertical_mode, "auto");
        assert_eq!(m_otf.vertical_glyphs_added, 6); // 5 GW (incl. 1 deduped shared GID) + 1 rot90
        assert_eq!(m_otf.vertical_subst_count, 6);
        assert_eq!(m_otf.provenance_counts.get("vertical_kage"), Some(&5));
        assert_eq!(m_otf.provenance_counts.get("vertical_rot90"), Some(&1));
        assert_eq!(m_otf.glyph_count, 17); // .notdef + 10 base + 6 vert
        let v_otf = m_otf.verification.as_ref().unwrap().vertical.as_ref().unwrap();
        assert!(v_otf.has_vorg);
        assert_eq!(v_otf.vorg_default_y, Some(880));
        assert!(v_otf.vorg_sorted_ok);
        assert!(v_otf.has_gsub);
        assert_eq!(v_otf.gsub_vert_count, 6);
        assert_eq!(v_otf.gsub_invalid_target_gids, 0);

        let (m_ttf, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "VertAutoTtf",
            None,
            mk_targets(),
            0,
            "Vert Auto TTF".into(),
            None,
            "Version 0.7.0".into(),
            false,
            true,
        )
        .unwrap();
        let v_ttf = m_ttf.verification.as_ref().unwrap().vertical.as_ref().unwrap();
        assert!(!v_ttf.has_vorg);
        assert!(v_ttf.has_gsub);
        assert_eq!(v_ttf.gsub_vert_count, 6);

        let (m_none, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::None,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "VertNoneOtf",
            None,
            mk_targets(),
            0,
            "Vert None OTF".into(),
            None,
            "Version 0.7.0".into(),
            false,
            true,
        )
        .unwrap();
        assert_eq!(m_none.vertical_mode, "none");
        assert_eq!(m_none.vertical_glyphs_added, 0);
        assert_eq!(m_none.vertical_subst_count, 0);
        let v_none = m_none.verification.as_ref().unwrap().vertical.as_ref().unwrap();
        assert!(v_none.has_vorg);
        assert!(!v_none.has_gsub);
        assert_eq!(v_none.gsub_vert_count, 0);
    }

    #[test]
    fn run_build_font_otc_packs_and_verifies_collection() {
        let out_dir =
            std::env::temp_dir().join(format!("moji-cli-otc-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");
        let otc_path = out_dir.join("test.otc");
        let manifest_path = out_dir.join("manifest.json");
        let verify_json = out_dir.join("verify.json");

        fs::write(
            &dump_path,
            "u4e00\tu4e00\t1:0:0:20:100:180:100\n\
             u4e09\tu4e09\t1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu4e09\n").unwrap();

        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::None,
                finish_feet: false,
                finish_crossbar: false,
                dump: dump_path,
                out: otc_path.clone(),
                glyphs: Some(glyphs_path),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Mincho,
                format: CliFontFormat::Otc,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: false,
                pack_otc: false,
                woff2: false,
                woff2_quality: 9,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("TestOTC".into()),
                family_ja: None,
                version_str: Some("Version 0.7.0".into()),
                remove_overlaps: false,
                manifest: Some(manifest_path.clone()),
                verify: true,
            },
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        let bytes = fs::read(&otc_path).unwrap();
        assert!(bytes.starts_with(b"ttcf"));
        let mf_txt = fs::read_to_string(&manifest_path).unwrap();
        assert!(mf_txt.contains("test.otc"));

        run_verify_font(&otc_path, Some(&verify_json)).unwrap();
        let vj = fs::read_to_string(&verify_json).unwrap();
        assert!(vj.contains("\"num_faces\": 1"));

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn build_single_volume_proportional_latin_and_gpos() {
        use skrifa::raw::TableProvider;
        use skrifa::{FontRef, MetadataProvider};

        struct BoundsPen {
            min_x: f32,
            max_x: f32,
        }
        impl skrifa::outline::OutlinePen for BoundsPen {
            fn move_to(&mut self, x: f32, _y: f32) {
                self.min_x = self.min_x.min(x);
                self.max_x = self.max_x.max(x);
            }
            fn line_to(&mut self, x: f32, _y: f32) {
                self.min_x = self.min_x.min(x);
                self.max_x = self.max_x.max(x);
            }
            fn quad_to(&mut self, cx: f32, _cy: f32, x: f32, _y: f32) {
                self.min_x = self.min_x.min(cx).min(x);
                self.max_x = self.max_x.max(cx).max(x);
            }
            fn curve_to(
                &mut self,
                c0x: f32,
                _c0y: f32,
                c1x: f32,
                _c1y: f32,
                x: f32,
                _y: f32,
            ) {
                self.min_x = self.min_x.min(c0x).min(c1x).min(x);
                self.max_x = self.max_x.max(c0x).max(c1x).max(x);
            }
            fn close(&mut self) {}
        }

        let mut store = MemoryGlyphStore::new();
        store.insert("u0020", "");
        // Off-center tabular digit (~460 EM wide, x1 > 500 EM) to exercise centering in [0, 500]
        store.insert(
            "u0030",
            "1:0:0:22:40:22:150$1:0:0:94:40:94:150$1:0:0:18:40:98:40$1:0:0:18:150:98:150",
        );
        store.insert("u0049", "1:0:0:50:35:50:155");
        // Overflowing slanted 'A' (-2..95 in KAGE => xMin < 0 EM) and inverted 'V'
        store.insert(
            "u0041",
            "1:0:0:48:35:6:155$1:0:0:48:35:90:155$1:0:0:22:110:74:110",
        );
        store.insert("u0056", "1:0:0:4:35:48:155$1:0:0:92:35:48:155");
        store.insert(
            "u004d",
            "1:0:0:10:35:10:155$1:0:0:10:35:60:145$1:0:0:110:35:60:145$1:0:0:110:35:110:155",
        );
        store.insert("u300c", "1:0:0:130:35:130:175$1:0:0:130:35:185:35");
        store.insert("u300c-vert", "1:0:0:70:175:180:175$1:0:0:180:130:180:175");
        store.insert("u300d", "1:0:0:70:25:70:165$1:0:0:15:165:70:165");
        store.insert("u300d-vert", "1:0:0:20:25:130:25$1:0:0:20:25:20:70");
        store.insert("u3002", "1:0:0:35:145:65:145$1:0:0:65:145:65:175");
        store.insert("u3002-vert", "1:0:0:145:25:175:25$1:0:0:145:25:145:55");
        store.insert("u3041", "1:0:0:50:70:140:70$1:0:0:95:40:95:160");
        store.insert("u3041-vert", "1:0:0:60:60:150:60$1:0:0:105:30:105:145");

        let mk_targets = || {
            vec![
                GlyphTarget {
                    post_name: "u0020".into(),
                    kage_name: "u0020".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec![' '],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0030".into(),
                    kage_name: "u0030".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['0'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0049".into(),
                    kage_name: "u0049".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['I'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0041".into(),
                    kage_name: "u0041".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['A'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0056".into(),
                    kage_name: "u0056".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['V'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u004d".into(),
                    kage_name: "u004d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['M'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u300c".into(),
                    kage_name: "u300c".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['「'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u300d".into(),
                    kage_name: "u300d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['」'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u3002".into(),
                    kage_name: "u3002".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['。'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u3041".into(),
                    kage_name: "u3041".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['ぁ'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
            ]
        };

        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (m_auto, otf_auto) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "PropAuto",
            None,
            mk_targets(),
            0,
            "Prop Auto OTF".into(),
            None,
            "Version 0.8.0".into(),
            false,
            true,
        )
        .unwrap();

        assert_eq!(m_auto.gpos_mode, "auto");
        assert_eq!(m_auto.latin_metrics, "proportional");
        let g = m_auto.verification.as_ref().unwrap().gpos.as_ref().unwrap();
        assert!(g.present);
        assert_eq!(g.invalid_gids, 0);
        assert!(g.scripts_sorted);
        assert!(g.features_sorted);
        assert!(g.os2_max_context_valid);
        assert!(g.os2_max_context >= 2);
        for feat in ["chws", "halt", "kern", "palt", "vchw", "vhal", "vpal"] {
            assert!(
                g.features.iter().any(|f| f == feat),
                "missing GPOS feature {feat} in {:?}",
                g.features
            );
        }

        let font = FontRef::new(&otf_auto).unwrap();
        let charmap = font.charmap();
        let hmtx = font.hmtx().unwrap();
        let outlines = font.outline_glyphs();
        let adv_of = |ch: char| -> u16 {
            let gid = charmap.map(ch).unwrap();
            hmtx.advance(gid).unwrap()
        };
        assert_eq!(adv_of(' '), 280);
        assert_eq!(adv_of('0'), 500);
        assert!(adv_of('I') < adv_of('A'));
        assert!(adv_of('A') < adv_of('M'));

        for ch in ['0', 'I', 'A', 'V', 'M'] {
            let gid = charmap.map(ch).unwrap();
            let adv = hmtx.advance(gid).unwrap() as f32;
            let mut pen = BoundsPen {
                min_x: f32::INFINITY,
                max_x: f32::NEG_INFINITY,
            };
            outlines
                .get(gid)
                .unwrap()
                .draw(
                    skrifa::outline::DrawSettings::unhinted(
                        skrifa::instance::Size::unscaled(),
                        skrifa::instance::LocationRef::default(),
                    ),
                    &mut pen,
                )
                .unwrap();
            assert!(
                pen.min_x >= 0.0 && pen.max_x <= adv,
                "glyph '{ch}' bounds [{}, {}] clip advance [0, {adv}]",
                pen.min_x,
                pen.max_x
            );
        }

        let (m_none, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::None,
            CliLatinMetrics::Halfwidth,
            "custom",
            "PropNone",
            None,
            mk_targets(),
            0,
            "Prop None OTF".into(),
            None,
            "Version 0.8.0".into(),
            false,
            true,
        )
        .unwrap();
        assert_eq!(m_none.gpos_mode, "none");
        assert_eq!(m_none.latin_metrics, "halfwidth");
        assert!(!m_none.verification.as_ref().unwrap().gpos.as_ref().unwrap().present);
    }

    #[test]
    fn run_build_font_variable_ttf_otf_and_otc_with_verify() {
        use skrifa::MetadataProvider;
        use skrifa::raw::{FontRef, TableProvider};

        let out_dir =
            std::env::temp_dir().join(format!("moji-cli-vf-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u6c38 | 永 | 1:0:0:85:16:108:38$1:21:0:35:68:95:68$1:0:4:95:68:95:180$2:32:7:95:180:82:176:65:165$2:0:0:22:105:48:98:68:90$2:7:0:68:90:48:135:20:162$2:22:0:160:62:135:85:110:104$2:0:8:95:95:130:136:175:165\n\
             u300c | 「 | 1:0:2:105:22:178:22$1:0:0:105:22:105:178\n\
             u300c-vert | u300c-vert | 1:0:2:22:105:22:178$1:0:0:22:105:178:105\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu6c38\n").unwrap();

        let mk_args = |out: PathBuf,
                       manifest: PathBuf,
                       style: CliStyle,
                       format: CliFontFormat,
                       variable: bool,
                       weight: crate::weight::Weight,
                       remove_overlaps: bool| BuildFontArgs {
            weight,
            finish: crate::weight::FinishMode::None,
            finish_feet: false,
            finish_crossbar: false,
            dump: dump_path.clone(),
            out,
            glyphs: Some(glyphs_path.clone()),
            ipamj: None,
            acgjm: None,
            unicode_data: None,
            ivd: None,
            svs: None,
            ai_catalog: None,
            overlay_kage: None,
            parts_config: None,
            parts_profile: None,
            params: None,
            style,
            format,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: false,
            cff_subroutinize: false,
            vertical: CliVerticalMode::Auto,
            gpos: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            variable,
            pack_otc: false,
            woff2: false,
            woff2_quality: 9,
            set: CliFontSet::Sample,
            face: CliPanCjkFace::All,
            limit: None,
            family: Some("Bunsen VF Test".into()),
            family_ja: None,
            version_str: Some("Version 0.9.0".into()),
            remove_overlaps,
            manifest: Some(manifest),
            verify: true,
        };

        // 1. Variable TrueType (glyf + gvar) for Mincho
        let ttf_out = out_dir.join("mincho-vf.ttf");
        let ttf_mf = out_dir.join("mincho-vf-ttf.manifest.json");
        let ttf_vjson = out_dir.join("mincho-vf-ttf.verify.json");
        run_build_font(
            mk_args(
                ttf_out.clone(),
                ttf_mf.clone(),
                CliStyle::Mincho,
                CliFontFormat::Ttf,
                true,
                crate::weight::Weight::Regular,
                false,
            ),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();
        run_verify_font(&ttf_out, Some(&ttf_vjson)).unwrap();
        let ttf_mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&ttf_mf).unwrap()).unwrap();
        assert_eq!(ttf_mf_v["variable"], true);
        assert_eq!(ttf_mf_v["volumes"][0]["variable"], true);
        assert_eq!(ttf_mf_v["volumes"][0]["variable_incompatible_parts"], 0);
        let ttf_v_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&ttf_vjson).unwrap()).unwrap();
        assert_eq!(ttf_v_v["outline_format"], "glyf");
        assert_eq!(ttf_v_v["empty_glyphs"], 0);
        assert_eq!(ttf_v_v["variable"]["has_gvar"], true);
        assert_eq!(ttf_v_v["variable"]["has_vvar"], true);
        assert_eq!(ttf_v_v["variable"]["sampled_draw_errors"], 0);

        // 2. Variable CFF2 OTF for Gothic
        let otf_out = out_dir.join("gothic-vf.otf");
        let otf_mf = out_dir.join("gothic-vf-otf.manifest.json");
        let otf_vjson = out_dir.join("gothic-vf-otf.verify.json");
        run_build_font(
            mk_args(
                otf_out.clone(),
                otf_mf.clone(),
                CliStyle::Gothic,
                CliFontFormat::Otf,
                true,
                crate::weight::Weight::Regular,
                false,
            ),
            None,
            Some(GothicParams::default()),
        )
        .unwrap();
        run_verify_font(&otf_out, Some(&otf_vjson)).unwrap();
        let otf_v_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&otf_vjson).unwrap()).unwrap();
        assert_eq!(otf_v_v["outline_format"], "cff2");
        assert_eq!(otf_v_v["empty_glyphs"], 0);
        assert_eq!(otf_v_v["variable"]["has_cff2"], true);
        assert_eq!(otf_v_v["variable"]["has_vvar"], true);
        assert_eq!(otf_v_v["variable"]["sampled_draw_errors"], 0);
        let otf_bytes = fs::read(&otf_out).unwrap();
        let font = FontRef::new(&otf_bytes).unwrap();
        assert!(
            font.fvar().is_ok()
                && font.avar().is_ok()
                && font.stat().is_ok()
                && font.hvar().is_ok()
                && font.vvar().is_ok()
        );
        assert_eq!(font.axes().len(), 1);

        // 3. Variable CFF2 OTC for Mincho
        let otc_out = out_dir.join("mincho-vf.otc");
        let otc_mf = out_dir.join("mincho-vf-otc.manifest.json");
        let otc_vjson = out_dir.join("mincho-vf-otc.verify.json");
        run_build_font(
            mk_args(
                otc_out.clone(),
                otc_mf.clone(),
                CliStyle::Mincho,
                CliFontFormat::Otc,
                true,
                crate::weight::Weight::Regular,
                false,
            ),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();
        run_verify_font(&otc_out, Some(&otc_vjson)).unwrap();
        let otc_v_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&otc_vjson).unwrap()).unwrap();
        assert_eq!(otc_v_v["faces"][0]["outline_format"], "cff2");
        assert_eq!(otc_v_v["faces"][0]["empty_glyphs"], 0);
        assert_eq!(otc_v_v["faces"][0]["variable"]["has_cff2"], true);

        // 4. Reject --variable + --remove-overlaps and --variable + --weight bold
        assert!(
            run_build_font(
                mk_args(
                    out_dir.join("bad1.otf"),
                    out_dir.join("bad1.json"),
                    CliStyle::Mincho,
                    CliFontFormat::Otf,
                    true,
                    crate::weight::Weight::Regular,
                    true,
                ),
                Some(MinchoParams::default()),
                None,
            )
            .is_err()
        );
        assert!(
            run_build_font(
                mk_args(
                    out_dir.join("bad2.otf"),
                    out_dir.join("bad2.json"),
                    CliStyle::Mincho,
                    CliFontFormat::Otf,
                    true,
                    crate::weight::Weight::Bold,
                    false,
                ),
                Some(MinchoParams::default()),
                None,
            )
            .is_err()
        );

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn run_build_font_static_mincho_bold_and_gothic_weights() {
        use kurbo::Affine;
        use moji_kage_engine::raster::rasterize_path_u8;
        use skrifa::raw::{FontRef, TableProvider};

        let out_dir =
            std::env::temp_dir().join(format!("moji-cli-weights-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u56fd | 国 | 1:0:0:28:22:28:182$1:0:2:28:22:172:22$1:0:2:172:22:172:182$1:0:0:28:175:172:175$1:0:0:52:60:148:60$1:0:0:100:60:100:140\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu56fd\n").unwrap();

        let build_static = |name: &str, style: CliStyle, weight: crate::weight::Weight| {
            let out_otf = out_dir.join(format!("{name}.otf"));
            let mf = out_dir.join(format!("{name}.manifest.json"));
            run_build_font(
                BuildFontArgs {
                    weight,
                    finish: crate::weight::FinishMode::None,
                    finish_feet: false,
                    finish_crossbar: false,
                    dump: dump_path.clone(),
                    out: out_otf.clone(),
                    glyphs: Some(glyphs_path.clone()),
                    ipamj: None,
                    acgjm: None,
                    unicode_data: None,
                    ivd: None,
                    svs: None,
                    ai_catalog: None,
                    overlay_kage: None,
                    parts_config: None,
                    parts_profile: None,
                    params: None,
                    style,
                    format: CliFontFormat::Otf,
                    tt_hinting: CliTrueTypeHinting::None,
                    cff_hinting: CliCffHinting::Auto,
                    cff_keying: CliCffKeying::Cid,
                    cff_simplify: true,
                    cff_subroutinize: true,
                    vertical: CliVerticalMode::Auto,
                    gpos: CliGposMode::Auto,
                    latin_metrics: CliLatinMetrics::Proportional,
                    variable: false,
                    pack_otc: false,
                    woff2: false,
                    woff2_quality: 9,
                    set: CliFontSet::Sample,
                    face: CliPanCjkFace::All,
                    limit: None,
                    family: Some("Bunsen Static Weight Test".into()),
                    family_ja: None,
                    version_str: Some("Version 0.9.0".into()),
                    remove_overlaps: false,
                    manifest: Some(mf.clone()),
                    verify: true,
                },
                (style == CliStyle::Mincho).then(MinchoParams::default),
                (style == CliStyle::Gothic).then(GothicParams::default),
            )
            .unwrap();
            let mf_v: serde_json::Value =
                serde_json::from_str(&fs::read_to_string(&mf).unwrap()).unwrap();
            (mf_v, fs::read(&out_otf).unwrap())
        };

        let (m_reg_mf, m_reg_bytes) =
            build_static("mincho-reg", CliStyle::Mincho, crate::weight::Weight::Regular);
        let (m_bold_mf, m_bold_bytes) =
            build_static("mincho-bold", CliStyle::Mincho, crate::weight::Weight::Bold);
        assert_eq!(m_reg_mf["weight_class"], 400);
        assert_eq!(m_bold_mf["weight_class"], 700);
        assert_eq!(m_bold_mf["variable"], false);
        assert_eq!(
            FontRef::new(&m_bold_bytes)
                .unwrap()
                .os2()
                .unwrap()
                .us_weight_class(),
            700
        );

        let (g_light_mf, g_light_bytes) =
            build_static("gothic-light", CliStyle::Gothic, crate::weight::Weight::Light);
        let (g_reg_mf, g_reg_bytes) =
            build_static("gothic-reg", CliStyle::Gothic, crate::weight::Weight::Regular);
        let (g_bold_mf, g_bold_bytes) =
            build_static("gothic-bold", CliStyle::Gothic, crate::weight::Weight::Bold);
        assert_eq!(g_light_mf["weight_class"], 300);
        assert_eq!(g_reg_mf["weight_class"], 400);
        assert_eq!(g_bold_mf["weight_class"], 700);

        let raster_ink = |bytes: &[u8]| -> u64 {
            let f = FontRef::new(bytes).unwrap();
            let upem = f64::from(f.head().unwrap().units_per_em());
            let asc = f64::from(f.hhea().unwrap().ascender().to_i16());
            let og = skrifa::MetadataProvider::outline_glyphs(&f)
                .get(skrifa::GlyphId::new(2))
                .unwrap();
            struct BezPen(BezPath);
            impl skrifa::outline::OutlinePen for BezPen {
                fn move_to(&mut self, x: f32, y: f32) {
                    self.0.move_to((f64::from(x), f64::from(y)));
                }
                fn line_to(&mut self, x: f32, y: f32) {
                    self.0.line_to((f64::from(x), f64::from(y)));
                }
                fn quad_to(&mut self, cx: f32, cy: f32, x: f32, y: f32) {
                    self.0.quad_to(
                        (f64::from(cx), f64::from(cy)),
                        (f64::from(x), f64::from(y)),
                    );
                }
                fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
                    self.0.curve_to(
                        (f64::from(cx0), f64::from(cy0)),
                        (f64::from(cx1), f64::from(cy1)),
                        (f64::from(x), f64::from(y)),
                    );
                }
                fn close(&mut self) {
                    self.0.close_path();
                }
            }
            let mut pen = BezPen(BezPath::new());
            og.draw(
                skrifa::outline::DrawSettings::unhinted(
                    skrifa::instance::Size::unscaled(),
                    skrifa::instance::LocationRef::default(),
                ),
                &mut pen,
            )
            .unwrap();
            assert!(!pen.0.elements().is_empty(), "drawn glyph 2 is empty");
            let kage_scale = 200.0 / upem;
            pen.0.apply_affine(
                Affine::scale_non_uniform(kage_scale, -kage_scale)
                    * Affine::translate((0.0, -asc)),
            );
            rasterize_path_u8(&pen.0, 160)
                .iter()
                .map(|&v| u64::from(v))
                .sum()
        };
        assert!(raster_ink(&m_reg_bytes) < raster_ink(&m_bold_bytes));
        assert!(raster_ink(&g_light_bytes) < raster_ink(&g_reg_bytes));
        assert!(raster_ink(&g_reg_bytes) < raster_ink(&g_bold_bytes));

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn stage22_build_font_with_contextual_finish_and_manifest() {
        let out_dir = std::env::temp_dir().join(format!(
            "moji_stage22_finish_build_{}_{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");
        let out_otf = out_dir.join("finish-test.otf");
        let mf_path = out_dir.join("finish-test.manifest.json");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u65e5 | 日 | 1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu65e5\n").unwrap();

        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::Book,
                finish_feet: true,
                finish_crossbar: true,
                dump: dump_path,
                out: out_otf.clone(),
                glyphs: Some(glyphs_path),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Mincho,
                format: CliFontFormat::Otf,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: false,
                pack_otc: false,
                woff2: false,
                woff2_quality: 9,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("Bunsen Finish Test".into()),
                family_ja: None,
                version_str: Some("Version 0.9.0".into()),
                remove_overlaps: false,
                manifest: Some(mf_path.clone()),
                verify: true,
            },
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        assert!(out_otf.exists());
        let mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&mf_path).unwrap()).unwrap();
        assert_eq!(mf_v["finish_mode"], "book");
        assert_eq!(mf_v["finish_feet"], true);
        assert_eq!(mf_v["finish_crossbar"], true);
        assert_eq!(mf_v["volumes"][0]["finish_mode"], "book");
        assert_eq!(mf_v["volumes"][0]["finish_crossbar_changed"], 1);
        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn axis1_bold_and_variable_contextual_finish_verify_and_manifest() {
        let out_dir = std::env::temp_dir().join(format!(
            "moji_axis1_finish_build_{}_{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u65e5 | 日 | 1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168\n\
             u6c38 | 永 | 1:12:8:95:16:112:38$1:22:0:72:56:155:56$1:0:5:96:42:96:182$2:22:7:36:85:78:85:32:150$2:7:0:158:64:132:96:110:112$2:7:0:110:104:146:142:182:168\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu65e5\nu6c38\n").unwrap();

        let make_args = |weight: crate::weight::Weight,
                         finish: crate::weight::FinishMode,
                         variable: bool,
                         out: PathBuf,
                         mf: PathBuf| BuildFontArgs {
            weight,
            finish,
            finish_feet: true,
            finish_crossbar: true,
            dump: dump_path.clone(),
            out,
            glyphs: Some(glyphs_path.clone()),
            ipamj: None,
            acgjm: None,
            unicode_data: None,
            ivd: None,
            svs: None,
            ai_catalog: None,
            overlay_kage: None,
            parts_config: None,
            parts_profile: None,
            params: None,
            style: CliStyle::Mincho,
            format: CliFontFormat::Otf,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: true,
            cff_subroutinize: true,
            vertical: CliVerticalMode::Auto,
            gpos: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            variable,
            pack_otc: false,
            woff2: false,
            woff2_quality: 9,
            set: CliFontSet::Sample,
            face: CliPanCjkFace::All,
            limit: None,
            family: Some("Bunsen Axis1 Test".into()),
            family_ja: None,
            version_str: Some("Version 0.2.0".into()),
            remove_overlaps: false,
            manifest: Some(mf),
            verify: true,
        };

        // 1. Static Mincho Bold (700) + Book + Feet + Crossbar
        let bold_otf = out_dir.join("bold-book.otf");
        let bold_mf = out_dir.join("bold-book.json");
        run_build_font(
            make_args(
                crate::weight::Weight::Bold,
                crate::weight::FinishMode::Book,
                false,
                bold_otf.clone(),
                bold_mf.clone(),
            ),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();
        let bold_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&bold_mf).unwrap()).unwrap();
        assert_eq!(bold_v["weight_class"], 700);
        assert_eq!(bold_v["finish_mode"], "book");
        assert_eq!(bold_v["finish_feet"], true);
        assert_eq!(bold_v["finish_crossbar"], true);
        assert!(bold_v["volumes"][0]["finish_crossbar_changed"].as_u64().unwrap() >= 1);

        // 2. Variable Mincho CFF2 + Book / Wide + Feet + Crossbar
        for (tag, mode, expected_str) in [
            ("vf-book", crate::weight::FinishMode::Book, "book"),
            ("vf-wide", crate::weight::FinishMode::Wide, "wide"),
        ] {
            let vf_otf = out_dir.join(format!("{tag}.otf"));
            let vf_mf = out_dir.join(format!("{tag}.json"));
            run_build_font(
                make_args(
                    crate::weight::Weight::Regular,
                    mode,
                    true,
                    vf_otf.clone(),
                    vf_mf.clone(),
                ),
                Some(MinchoParams::default()),
                None,
            )
            .unwrap();
            let vf_bytes = fs::read(&vf_otf).unwrap();
            let rep = verify_font(&vf_bytes, &[], &[]).unwrap();
            let vr = rep.variable.unwrap();
            assert_eq!(vr.sampled_draw_errors, 0);
            assert_eq!(vr.sampled_non_finite_coords, 0);

            let vf_v: serde_json::Value =
                serde_json::from_str(&fs::read_to_string(&vf_mf).unwrap()).unwrap();
            assert_eq!(vf_v["finish_mode"], expected_str);
            assert_eq!(vf_v["finish_feet"], true);
            assert_eq!(vf_v["finish_crossbar"], true);
            assert_eq!(vf_v["volumes"][0]["finish_mode"], expected_str);
            assert_eq!(vf_v["volumes"][0]["variable_incompatible_parts"], 0);
            assert!(vf_v["volumes"][0]["finish_crossbar_changed"].as_u64().unwrap() >= 1);
            assert!(vf_v["volumes"][0]["finish_feet_changed"].as_u64().unwrap() >= 1);
        }

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn stage23_variable_woff2_and_to_woff2_cli_roundtrip() {
        let out_dir = std::env::temp_dir().join(format!(
            "moji_stage23_woff2_cli_{}_{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        let shared_curve = "2:0:7:60:40:30:95:20:155$2:22:0:140:50:115:90:85:115";
        fs::write(
            &dump_path,
            format!(
                "u4e00 | 一 | 1:0:0:20:100:180:100\n\
                 u4e01 | 丁 | {shared_curve}$1:0:0:25:180:175:180\n\
                 u4e03 | 七 | {shared_curve}$1:0:0:25:25:175:25\n\
                 u3042 | あ | {shared_curve}$1:0:0:145:40:145:160\n"
            ),
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu4e01\nu4e03\nu3042\n").unwrap();

        let otf_out = out_dir.join("bunsen-vf.otf");
        let woff2_expected = out_dir.join("bunsen-vf.woff2");
        let mf_path = out_dir.join("bunsen-vf.manifest.json");
        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::None,
                finish_feet: false,
                finish_crossbar: false,
                dump: dump_path.clone(),
                out: otf_out.clone(),
                glyphs: Some(glyphs_path.clone()),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Mincho,
                format: CliFontFormat::Otf,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: true,
                pack_otc: false,
                woff2: true,
                woff2_quality: 4,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("Bunsen WOFF2 Test".into()),
                family_ja: None,
                version_str: Some("Version 0.9.0".into()),
                remove_overlaps: false,
                manifest: Some(mf_path.clone()),
                verify: true,
            },
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        assert!(otf_out.exists());
        assert!(woff2_expected.exists());
        let w2_bytes = fs::read(&woff2_expected).unwrap();
        assert!(w2_bytes.starts_with(b"wOF2"));
        assert_eq!(w2_bytes.len() % 4, 0);

        let mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&mf_path).unwrap()).unwrap();
        assert_eq!(mf_v["volumes"][0]["cff_simplify"], true);
        assert_eq!(mf_v["volumes"][0]["cff_subroutinize"], true);
        assert_eq!(mf_v["volumes"][0]["woff2_bytes"], w2_bytes.len());

        // verify-font must inspect .woff2 directly as well as unpacked CFF2 subrs.
        let vjson_w2 = out_dir.join("verify-w2.json");
        run_verify_font(&woff2_expected, Some(&vjson_w2)).unwrap();
        let vj: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&vjson_w2).unwrap()).unwrap();
        assert_eq!(vj["outline_format"], "cff2");
        let total_subrs = vj["variable"]["cff2_global_subrs"].as_u64().unwrap()
            + vj["variable"]["cff2_local_subrs_total"].as_u64().unwrap();
        assert!(
            total_subrs > 0,
            "expected global or local subrs via CFF2 VF pipeline"
        );

        // Build a TTF and test standalone `run_to_woff2`.
        let ttf_out = out_dir.join("bunsen.ttf");
        let ttf_mf = out_dir.join("bunsen-ttf.manifest.json");
        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::None,
                finish_feet: false,
                finish_crossbar: false,
                dump: dump_path.clone(),
                out: ttf_out.clone(),
                glyphs: Some(glyphs_path.clone()),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Gothic,
                format: CliFontFormat::Ttf,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: false,
                pack_otc: false,
                woff2: false,
                woff2_quality: 9,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("Bunsen TTF Test".into()),
                family_ja: None,
                version_str: Some("Version 0.9.0".into()),
                remove_overlaps: false,
                manifest: Some(ttf_mf),
                verify: true,
            },
            None,
            Some(GothicParams::default()),
        )
        .unwrap();
        let ttf_w2 = out_dir.join("bunsen.woff2");
        run_to_woff2(&ttf_out, Some(&ttf_w2), 6, true).unwrap();
        assert!(ttf_w2.exists());
        run_verify_font(&ttf_w2, None).unwrap();

        // Reject --format otc --woff2 cleanly.
        assert!(
            run_build_font(
                BuildFontArgs {
                    weight: crate::weight::Weight::Regular,
                    finish: crate::weight::FinishMode::None,
                    finish_feet: false,
                    finish_crossbar: false,
                    dump: dump_path,
                    out: out_dir.join("bad.otc"),
                    glyphs: Some(glyphs_path),
                    ipamj: None,
                    acgjm: None,
                    unicode_data: None,
                    ivd: None,
                    svs: None,
                    ai_catalog: None,
                    overlay_kage: None,
                    parts_config: None,
                    parts_profile: None,
                    params: None,
                    style: CliStyle::Mincho,
                    format: CliFontFormat::Otc,
                    tt_hinting: CliTrueTypeHinting::None,
                    cff_hinting: CliCffHinting::Auto,
                    cff_keying: CliCffKeying::Cid,
                    cff_simplify: true,
                    cff_subroutinize: true,
                    vertical: CliVerticalMode::Auto,
                    gpos: CliGposMode::Auto,
                    latin_metrics: CliLatinMetrics::Proportional,
                    variable: true,
                    pack_otc: false,
                    woff2: true,
                    woff2_quality: 9,
                    set: CliFontSet::Sample,
                    face: CliPanCjkFace::All,
                    limit: None,
                    family: None,
                    family_ja: None,
                    version_str: None,
                    remove_overlaps: false,
                    manifest: None,
                    verify: true,
                },
                Some(MinchoParams::default()),
                None,
            )
            .is_err()
        );

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn stage24_pancjk_three_face_otc_ivd_svs_pup_and_woff2() {
        use skrifa::FontRef;
        use skrifa::MetadataProvider;
        use skrifa::charmap::MapVariant;
        use skrifa::raw::TableProvider;

        let root_dir =
            std::env::temp_dir().join(format!("moji-cli-stage24-pancjk-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root_dir);
        let all_dir = root_dir.join("all");
        let split_dir = root_dir.join("split");
        fs::create_dir_all(&all_dir).unwrap();
        fs::create_dir_all(&split_dir).unwrap();

        let dump_path = root_dir.join("dump.txt");
        let ipamj_path = root_dir.join("ipamj-mini.ttf");
        let acgjm_path = root_dir.join("acgjm-mini.ttf");
        let ucd_path = root_dir.join("UnicodeData.txt");
        let svs_path = root_dir.join("StandardizedVariants.txt");
        let ivd_path = root_dir.join("IVD_Sequences.txt");

        let sq = box_path(20.0, 40.0, 180.0, 160.0);
        let ref_opts = FontBuildOptions::default();
        let ipamj_bytes = build_font(
            &[
                GlyphEntry {
                    name: "mj000001".into(),
                    path: sq.clone(),
                    codepoints: vec!['\u{4E00}'],
                    advance_width: Some(2048),
                    advance_height: None,
                    has_overlaps: Some(false),
                },
                GlyphEntry {
                    name: "mj000002".into(),
                    path: box_path(30.0, 30.0, 170.0, 170.0),
                    codepoints: Vec::new(),
                    advance_width: Some(2048),
                    advance_height: None,
                    has_overlaps: Some(false),
                },
            ],
            &[IvsMapping {
                base: '\u{4E00}',
                selector: '\u{E0100}',
                glyph_name: "mj000002".into(),
            }],
            &ref_opts,
            FontFormat::Ttf,
        )
        .unwrap();
        fs::write(&ipamj_path, &ipamj_bytes).unwrap();

        let acgjm_bytes = build_font(
            &[GlyphEntry {
                name: "gj000001".into(),
                path: sq,
                codepoints: vec!['\u{100000}'],
                advance_width: Some(2048),
                advance_height: None,
                has_overlaps: Some(false),
            }],
            &[],
            &ref_opts,
            FontFormat::Ttf,
        )
        .unwrap();
        fs::write(&acgjm_path, &acgjm_bytes).unwrap();

        fs::write(
            &dump_path,
            "\
jmj-000001 | jmj-000001 | 1:0:0:20:100:180:100
jmj-000002 | jmj-000002 | 1:0:2:60:20:60:180$1:0:0:40:100:160:100
jgj-000001 | jgj-000001 | 1:0:0:20:80:180:80$1:0:0:20:120:180:120
u4e00-ue0101 | u4e00-ue0101 | 99:0:0:0:0:200:200:jmj-000001
u4e00-ue0102 | u4e00-ue0102 | 1:0:0:20:90:180:90$1:0:2:100:20:100:180
aj1-00001 | aj1-00001 | 1:0:2:50:20:50:180$1:0:0:30:100:170:100
hdic-hd001 | hdic-hd001 | 1:0:2:70:20:70:180$1:0:0:30:120:170:120
u4e00-ue0105 | u4e00-ue0105 | 1:0:2:80:20:80:180$1:0:0:30:140:170:140
u4e00-ue0106 | u4e00-ue0106 | 1:0:2:90:20:90:180$1:0:0:30:160:170:160
u4e00-ue0107 | u4e00-ue0107 | 1:0:2:110:20:110:180$1:0:0:30:60:170:60
uf900 | uf900 | 1:0:0:20:100:180:100
u3400 | u3400 | 1:0:0:25:50:175:50$1:0:2:100:50:100:170
u20000 | u20000 | 1:0:0:25:70:175:70$1:0:2:100:70:100:170
u323b0-j | u323b0-j | 1:0:0:25:90:175:90$1:0:2:100:90:100:170
u323b0-ue0100 | u323b0-ue0100 | 1:0:2:130:20:130:180$1:0:0:30:50:170:50
u31c0 | u31c0 | 1:0:0:30:100:170:100
u1b001 | u1b001 | 1:0:2:100:30:100:170$1:0:0:40:150:160:150
",
        )
        .unwrap();

        fs::write(
            &ucd_path,
            "\
31C0;CJK STROKE T;So;0;ON;;;;;N;;;;;
3400;<CJK Ideograph Extension A, First>;Lo;0;L;;;;;N;;;;;
3400;<CJK Ideograph Extension A, Last>;Lo;0;L;;;;;N;;;;;
4E00;<CJK Ideograph, First>;Lo;0;L;;;;;N;;;;;
4E00;<CJK Ideograph, Last>;Lo;0;L;;;;;N;;;;;
F900;CJK COMPATIBILITY IDEOGRAPH-F900;Lo;0;L;8C48;;;;N;;;;;
1B001;HIRAGANA LETTER ARCHAIC YE;Lo;0;L;;;;;N;;;;;
20000;<CJK Ideograph Extension B, First>;Lo;0;L;;;;;N;;;;;
20000;<CJK Ideograph Extension B, Last>;Lo;0;L;;;;;N;;;;;
323B0;<CJK Ideograph Extension J, First>;Lo;0;L;;;;;N;;;;;
323B0;<CJK Ideograph Extension J, Last>;Lo;0;L;;;;;N;;;;;
",
        )
        .unwrap();

        fs::write(
            &svs_path,
            "4E00 FE00; CJK COMPATIBILITY IDEOGRAPH-F900; #\n",
        )
        .unwrap();

        fs::write(
            &ivd_path,
            "\
4E00 E0100; Moji_Joho; MJ000002
4E00 E0101; Adobe-Japan1; CID+1
4E00 E0102; Hanyo-Denshi; KS0001
4E00 E0103; Adobe-Japan1; CID+1
4E00 E0104; Hanyo-Denshi; HD001
4E00 E0105; CAAPH; C0001
4E00 E0106; MSARG; M0001
4E00 E0107; KRName; K0001
323B0 E0100; CAAPH; C0002
",
        )
        .unwrap();

        let mk_pancjk_args = |out: PathBuf, face: CliPanCjkFace, pack_otc: bool| BuildFontArgs {
            weight: crate::weight::Weight::Regular,
            finish: crate::weight::FinishMode::None,
            finish_feet: false,
            finish_crossbar: false,
            dump: dump_path.clone(),
            out,
            glyphs: None,
            ipamj: Some(ipamj_path.clone()),
            acgjm: Some(acgjm_path.clone()),
            unicode_data: Some(ucd_path.clone()),
            ivd: Some(ivd_path.clone()),
            svs: Some(svs_path.clone()),
            ai_catalog: None,
            overlay_kage: None,
            parts_config: None,
            parts_profile: None,
            params: None,
            style: CliStyle::Mincho,
            format: CliFontFormat::Otf,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: true,
            cff_subroutinize: true,
            vertical: CliVerticalMode::Auto,
            gpos: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            variable: false,
            pack_otc,
            woff2: true,
            woff2_quality: 4,
            set: CliFontSet::Pancjk,
            face,
            limit: None,
            family: None,
            family_ja: None,
            version_str: Some("Version 0.9.0".into()),
            remove_overlaps: false,
            manifest: None,
            verify: true,
        };

        run_build_font(
            mk_pancjk_args(all_dir.clone(), CliPanCjkFace::All, true),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        let otc_path = all_dir.join("BunsenMincho-PanCJK.otc");
        assert!(otc_path.exists());
        let otc_bytes = fs::read(&otc_path).unwrap();
        let col_rep = verify_collection(&otc_bytes).unwrap();
        assert_eq!(col_rep.num_faces, 3);

        // Verify Face 0 (MJ), Face 1 (GJ), Face 2 (EX) cmap + IVS/SVS + OS/2 bits
        let resolve_uvs = |f: &FontRef, b: char, vs: char| {
            let cm = f.charmap();
            match cm.map_variant(b, vs) {
                Some(MapVariant::UseDefault) => cm.map(b),
                Some(MapVariant::Variant(g)) => Some(g),
                None => None,
            }
        };

        let f_mj = FontRef::from_index(&otc_bytes, 0).unwrap();
        let g_4e00 = f_mj.charmap().map('\u{4E00}').unwrap();
        assert_eq!(resolve_uvs(&f_mj, '\u{4E00}', '\u{E0101}'), Some(g_4e00));
        assert_eq!(resolve_uvs(&f_mj, '\u{4E00}', '\u{FE00}'), Some(g_4e00));
        for vs in [
            '\u{E0100}',
            '\u{E0102}',
            '\u{E0103}',
            '\u{E0104}',
            '\u{E0105}',
            '\u{E0106}',
            '\u{E0107}',
        ] {
            let gv = resolve_uvs(&f_mj, '\u{4E00}', vs).unwrap();
            assert_ne!(gv, g_4e00, "expected distinct GID for U+4E00 + {vs:?}");
        }
        assert!(f_mj.charmap().map('\u{100000}').is_none());
        assert!(f_mj.charmap().map('\u{323B0}').is_none());

        let f_gj = FontRef::from_index(&otc_bytes, 1).unwrap();
        assert!(f_gj.charmap().map('\u{100000}').is_some());

        let f_ex = FontRef::from_index(&otc_bytes, 2).unwrap();
        for ch in [
            '\u{3400}',
            '\u{F900}',
            '\u{20000}',
            '\u{323B0}',
            '\u{31C0}',
            '\u{1B001}',
        ] {
            assert!(
                f_ex.charmap().map(ch).is_some(),
                "EX face missing U+{:04X}",
                ch as u32
            );
        }
        let g_323b0 = f_ex.charmap().map('\u{323B0}').unwrap();
        let g_323b0_ivs = resolve_uvs(&f_ex, '\u{323B0}', '\u{E0100}').unwrap();
        assert_ne!(g_323b0_ivs, g_323b0);
        let os2_ex = f_ex.os2().unwrap();
        // Bit 49 = bit 17 of ulUnicodeRange2; Bit 57 = bit 25; Bit 59 = bit 27
        assert_ne!(os2_ex.ul_unicode_range_2() & (1 << 17), 0);
        assert_ne!(os2_ex.ul_unicode_range_2() & (1 << 25), 0);
        assert_ne!(os2_ex.ul_unicode_range_2() & (1 << 27), 0);

        for face_name in ["BunsenMincho-MJ", "BunsenMincho-GJ", "BunsenMincho-EX"] {
            let w2 = all_dir.join(format!("{face_name}.woff2"));
            assert!(w2.exists(), "missing {}", w2.display());
            run_verify_font(&w2, None).unwrap();
        }

        let mf_path = all_dir.join("manifest-pancjk.json");
        let mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&mf_path).unwrap()).unwrap();
        let cov = &mf_v["pancjk_coverage"];
        assert_eq!(cov["unicode_cjk_ideographs_covered"], 5);
        assert_eq!(cov["unicode_aux_covered"], 2);
        assert_eq!(cov["svs_covered"], 1);
        assert_eq!(cov["ivd_covered"], 9);
        assert_eq!(cov["mj_uvs_zero_gid_reused"], 2);
        assert_eq!(cov["ex_uvs_new_glyphs"], 1);

        // Verify split --face mj/gj/ex + run_pack_otc matches identically
        for face in [CliPanCjkFace::Mj, CliPanCjkFace::Gj, CliPanCjkFace::Ex] {
            run_build_font(
                mk_pancjk_args(split_dir.clone(), face, false),
                Some(MinchoParams::default()),
                None,
            )
            .unwrap();
        }
        assert!(split_dir.join("manifest-pancjk-mj.json").exists());
        assert!(split_dir.join("manifest-pancjk-gj.json").exists());
        assert!(split_dir.join("manifest-pancjk-ex.json").exists());
        let packed_otc = split_dir.join("BunsenMincho-PanCJK-split.otc");
        run_pack_otc(
            &[
                split_dir.join("BunsenMincho-MJ.otf"),
                split_dir.join("BunsenMincho-GJ.otf"),
                split_dir.join("BunsenMincho-EX.otf"),
            ],
            &packed_otc,
            true,
        )
        .unwrap();
        let packed_rep = verify_collection(&fs::read(&packed_otc).unwrap()).unwrap();
        assert_eq!(packed_rep.num_faces, 3);
        assert_eq!(packed_rep.total_glyphs, col_rep.total_glyphs);

        let _ = fs::remove_dir_all(&root_dir);
    }

    #[test]
    fn parse_font_revision_from_version_str_handles_release_and_branch_tags() {
        assert!((parse_font_revision_from_version_str("Version 0.2.0").unwrap() - 0.2).abs() < 1e-6);
        assert!(
            (parse_font_revision_from_version_str("Version 0.2.1 (mincho-v6)").unwrap() - 0.201)
                .abs()
                < 1e-6
        );
        assert!((parse_font_revision_from_version_str("bunsen-v0.2.0").unwrap() - 0.2).abs() < 1e-6);
        assert!((parse_font_revision_from_version_str("Version 1.0.0").unwrap() - 1.0).abs() < 1e-6);
        assert_eq!(parse_font_revision_from_version_str("invalid"), None);
    }

    #[test]
    fn build_single_volume_with_explicit_version_records_name_id5_and_head_font_revision() {
        use read_fonts::{FontRef, TableProvider, types::NameId};
        use std::time::{SystemTime, UNIX_EPOCH};
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:0:20:100:180:100");
        let tick = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let out_dir =
            std::env::temp_dir().join(format!("moji-version-test-{}-{tick}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_otf = out_dir.join("versioned.otf");

        let targets = vec![GlyphTarget {
            post_name: "u4e00".into(),
            kage_name: "u4e00".into(),
            provenance: "glyph_list".into(),
            base_cps: vec!['一'],
            ivs_pairs: vec![],
            ref_advance_width: 2048,
        }];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let rev = resolve_font_revision(CliStyle::Mincho, "Version 0.2.0", true);
        let (_manifest, blob) = build_single_volume_with_revision(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestVer",
            Some(&out_otf),
            targets,
            0,
            "Bunsen Version Test".into(),
            None,
            "Version 0.2.0".into(),
            false,
            true,
            Some(rev),
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        let font = FontRef::new(&blob).unwrap();
        let head = font.head().unwrap();
        let parsed_rev = f64::from(head.font_revision().to_f32());
        assert!(
            (parsed_rev - 0.2).abs() < 0.001,
            "expected head.fontRevision ~= 0.2, got {parsed_rev}"
        );
        let name_tbl = font.name().unwrap();
        let str_data = name_tbl.string_data();
        let ver_names: Vec<String> = name_tbl
            .name_record()
            .iter()
            .filter(|r| r.name_id() == NameId::VERSION_STRING)
            .filter_map(|r| r.string(str_data).ok())
            .map(|ns| ns.chars().collect())
            .collect();
        assert!(
            ver_names.iter().any(|s| s == "Version 0.2.0"),
            "missing Version 0.2.0 in name table: {ver_names:?}"
        );
    }

    #[test]
    fn proportional_latin_baseline_normalization_static_and_variable() {
        use skrifa::MetadataProvider;
        use skrifa::{FontRef, Tag};

        struct YBoundsPen(kurbo::BezPath);
        impl skrifa::outline::OutlinePen for YBoundsPen {
            fn move_to(&mut self, x: f32, y: f32) {
                self.0.move_to((f64::from(x), f64::from(y)));
            }
            fn line_to(&mut self, x: f32, y: f32) {
                self.0.line_to((f64::from(x), f64::from(y)));
            }
            fn quad_to(&mut self, cx: f32, cy: f32, x: f32, y: f32) {
                self.0
                    .quad_to((f64::from(cx), f64::from(cy)), (f64::from(x), f64::from(y)));
            }
            fn curve_to(&mut self, c0x: f32, c0y: f32, c1x: f32, c1y: f32, x: f32, y: f32) {
                self.0.curve_to(
                    (f64::from(c0x), f64::from(c0y)),
                    (f64::from(c1x), f64::from(c1y)),
                    (f64::from(x), f64::from(y)),
                );
            }
            fn close(&mut self) {
                self.0.close_path();
            }
        }

        let mut store = MemoryGlyphStore::new();
        // Realistic GlyphWiki-like jittered baselines (y1=165..173) plus descender 'p' (y1=198)
        store.insert(
            "u0041",
            "1:7032:32:46:31:14:168$1:7032:32:46:31:78:168$1:2:2:24:120:71:120$1:2:2:2:168:27:168$1:2:2:62:168:98:168",
        );
        store.insert(
            "u0048",
            "1:0:0:14:33:14:170$1:0:0:82:33:82:170$1:2:2:14:98:82:98$1:2:2:2:170:26:170$1:2:2:70:170:94:170",
        );
        store.insert(
            "u004f",
            "6:32:7:12:100:10:56:30:30:53:30$6:32:7:12:100:10:144:30:170:53:170$6:32:7:88:100:90:144:70:168:47:170$6:32:7:88:100:90:56:70:30:47:30",
        );
        store.insert(
            "u0043",
            "6:32:7:86:55:76:30:54:28:32:30$6:32:7:32:30:12:55:12:100:12:145$6:32:7:12:145:16:170:46:171:84:166",
        );
        store.insert(
            "u0030",
            "6:32:7:16:100:16:58:32:34:50:34$6:32:7:16:100:16:142:32:168:50:168$6:32:7:82:100:82:142:66:168:50:168$6:32:7:82:100:82:58:66:34:50:34",
        );
        store.insert(
            "u0034",
            "1:0:0:64:31:64:168$1:0:0:64:31:16:124$1:2:2:16:124:84:124$1:2:2:48:168:80:168",
        );
        store.insert(
            "u0061",
            "2:7:8:41:83:17:96:26:109$6:7:8:27:90:52:78:71:86:71:112$1:32:32:71:112:71:151$6:32:7:71:151:71:173:86:170:92:152$6:32:7:19:157:14:137:27:122:71:120$6:32:7:18:155:23:173:57:171:66:141",
        );
        store.insert(
            "u006e",
            "1:0:0:20:78:20:168$1:0:0:78:86:78:168$2:2:0:20:88:48:74:78:86$1:2:2:6:168:32:168$1:2:2:64:168:90:168",
        );
        store.insert(
            "u0070",
            "1:32:32:22:86:22:198$6:32:7:81:111:77:87:45:70:24:105$6:32:7:81:109:96:164:39:187:26:148$1:2:2:2:198:42:198",
        );
        store.insert("u002e", "1:0:0:36:154:36:165$1:0:0:36:159:60:159");

        let mk_targets = || {
            vec![
                ('A', "u0041", 500),
                ('H', "u0048", 500),
                ('O', "u004f", 500),
                ('C', "u0043", 500),
                ('0', "u0030", 500),
                ('4', "u0034", 500),
                ('a', "u0061", 500),
                ('n', "u006e", 500),
                ('p', "u0070", 500),
                ('.', "u002e", 500),
            ]
            .into_iter()
            .map(|(ch, kage_name, aw)| GlyphTarget {
                post_name: kage_name.into(),
                kage_name: kage_name.into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec![ch],
                ivs_pairs: vec![],
                ref_advance_width: aw,
            })
            .collect::<Vec<_>>()
        };

        let y_bounds = |blob: &[u8], ch: char, loc: skrifa::instance::LocationRef<'_>| -> (f32, f32) {
            let font = FontRef::new(blob).unwrap();
            let gid = font.charmap().map(ch).unwrap();
            let mut pen = YBoundsPen(kurbo::BezPath::new());
            font.outline_glyphs()
                .get(gid)
                .unwrap()
                .draw(
                    skrifa::outline::DrawSettings::unhinted(skrifa::instance::Size::unscaled(), loc),
                    &mut pen,
                )
                .unwrap();
            let bb = kurbo::Shape::bounding_box(&pen.0);
            (bb.y0 as f32, bb.y1 as f32)
        };

        // 1. Static OTF proportional Latin baseline normalization
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (_m_static, otf_static) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::None,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "LatinBaselineStatic",
            None,
            mk_targets(),
            0,
            "Latin Baseline Static".into(),
            None,
            "Version 0.2.0".into(),
            false,
            true,
        )
        .unwrap();
        for ch in ['A', 'H', '4', 'n', '.'] {
            let (min_y, _) = y_bounds(&otf_static, ch, skrifa::instance::LocationRef::default());
            assert!(
                min_y.abs() <= 2.0,
                "static flat Latin '{ch}' baseline should be ~0 EM, got min_y={min_y}"
            );
        }
        for ch in ['O', 'C', '0', 'a'] {
            let (min_y, _) = y_bounds(&otf_static, ch, skrifa::instance::LocationRef::default());
            assert!(
                (-11.0..=-3.0).contains(&min_y),
                "static round Latin '{ch}' overshoot should be ~-7 EM, got min_y={min_y}"
            );
        }
        let (p_min_y, _) = y_bounds(&otf_static, 'p', skrifa::instance::LocationRef::default());
        assert!(
            p_min_y < -100.0,
            "static descender 'p' should stay below -100 EM, got {p_min_y}"
        );

        // 2. Variable OTF proportional Latin baseline normalization across 300..700
        let var_cfg = VariableRenderConfig::Mincho(Box::new(
            moji_kage_engine::variable::MinchoMasterRenderer::new(MinchoParams::default()),
        ));
        let (m_vf, otf_vf) = build_single_variable_volume_with_revision(
            &store,
            None,
            None,
            &[],
            &var_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::None,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "LatinBaselineVF",
            None,
            mk_targets(),
            0,
            "Latin Baseline VF".into(),
            None,
            "Version 0.2.0".into(),
            true,
            None,
        )
        .unwrap();
        assert_eq!(m_vf.variable_incompatible_parts, 0);

        let vf_font = FontRef::new(&otf_vf).unwrap();
        for weight in [300.0_f32, 400.0_f32, 700.0_f32] {
            let loc = vf_font.axes().location([(Tag::new(b"wght"), weight)]);
            let loc_ref = skrifa::instance::LocationRef::from(&loc);
            for ch in ['A', 'H', '4', 'n', '.'] {
                let (min_y, _) = y_bounds(&otf_vf, ch, loc_ref);
                assert!(
                    min_y.abs() <= 3.0,
                    "VF weight={weight} flat Latin '{ch}' min_y={min_y} expected near 0 EM"
                );
            }
            let (o_min_y, _) = y_bounds(&otf_vf, 'O', loc_ref);
            assert!(
                (-12.0..=-2.0).contains(&o_min_y),
                "VF weight={weight} round Latin 'O' min_y={o_min_y} expected ~-7 EM"
            );
            let (vp_min_y, _) = y_bounds(&otf_vf, 'p', loc_ref);
            assert!(
                vp_min_y < -100.0,
                "VF weight={weight} descender 'p' should stay below -100 EM, got {vp_min_y}"
            );
        }
    }
}



mod latin;
mod static_volume;
mod targets;
#[cfg(test)]
mod tests;
mod variable_volume;
mod verify;
mod vertical;

pub(crate) use targets::{collect_gj_kage_names, collect_mj_kage_names};
pub use verify::{run_pack_otc, run_to_woff2, run_verify_font};

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::Instant;

use clap::ValueEnum;
use kurbo::BezPath;
use moji_kage_engine::variable::{
    GothicMasterRenderer, MinchoMasterRenderer, MultiMasterGlyph, VariableFinishConfig,
    VariableFinishMode, gothic_params_for_weight,
};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_gothic_strokes,
};
use moji_kage_eval::RefFont;
use moji_kage_font::{
    CffHinting, CffKeying, CollectionVerificationReport, FontBuildOptions, FontFormat,
    FontMetrics, FontVerificationReport, RasterParityReport, TrueTypeHinting,
    build_sfnt_collection, verify_collection, verify_font_with_gids,
};
use moji_kage_format::{
    ExpandResult, MemoryGlyphStore, ProfileDiagnostic, ResolvedPartProfile,
    SubstitutionImpactSummary, load_dump_with_history,
};
use serde::Serialize;

use crate::CliStyle;
use crate::ai_catalog::overlay_ai_catalog;
use crate::kage_overlay::load_kage_overlay;

use static_volume::build_single_volume_with_revision;
use targets::{
    apply_overlay_to_targets, collect_gj_targets, collect_mj_targets, collect_sample_targets,
    tag_overlay_provenance,
};
use variable_volume::build_single_variable_volume_with_revision;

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
pub(super) struct GidReach {
    pub(super) base_cps: Vec<char>,
    pub(super) ivs_pairs: Vec<(char, char)>,
}

pub(super) enum StyleRenderConfig {
    Mincho(RenderOptions, crate::weight::Config),
    Gothic(GothicRenderOptions, crate::weight::Weight),
}

impl StyleRenderConfig {
    pub(super) fn render_with_telemetry(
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
    pub(super) fn render(&self, exp: &ExpandResult) -> Result<BezPath, String> {
        Ok(self.render_with_telemetry(exp)?.0)
    }
    pub(super) fn finish_options(&self) -> crate::weight::FinishOptions {
        match self {
            Self::Mincho(_, ink) => ink.finish_options(),
            Self::Gothic(_, _) => crate::weight::FinishOptions::default(),
        }
    }
    pub(super) fn metadata(&self) -> (&'static str, u16) {
        match self {
            Self::Mincho(_, ink) => ink.name(),
            Self::Gothic(_, w) => w.metadata(),
        }
    }
}

pub(super) enum VariableRenderConfig {
    Mincho(Box<MinchoMasterRenderer>),
    Gothic(Box<GothicMasterRenderer>),
}

impl VariableRenderConfig {
    pub(super) fn render_masters(&self, exp: &ExpandResult) -> MultiMasterGlyph {
        match self {
            Self::Mincho(r) => r.render_masters(&exp.strokes),
            Self::Gothic(r) => r.render_masters(&exp.strokes),
        }
    }

    pub(super) fn finish_options(&self) -> crate::weight::FinishOptions {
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


pub(super) fn split_targets_into_chunks(targets: Vec<GlyphTarget>) -> Vec<Vec<GlyphTarget>> {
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

pub(super) fn maybe_write_woff2(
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

pub(super) fn resolve_font_revision(style: CliStyle, version_str: &str, explicit: bool) -> f64 {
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

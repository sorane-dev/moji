use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use clap::ValueEnum;
use kurbo::{BezPath, Shape};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, remove_overlaps_checked,
    render_glyph, render_gothic_glyph,
};
use moji_kage_eval::RefFont;
use moji_kage_font::{
    CffHinting, FontBuildOptions, FontFormat, FontMetrics, FontVerificationReport, GlyphEntry,
    IvsMapping, RasterParityReport, TrueTypeHinting, build_font, verify_font,
    verify_font_raster_parity,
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

const MAX_ENTRIES_PER_TTF: usize = (u16::MAX as usize) - 1; // Reserve GID 0 for .notdef -> <= 65534 entries

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum CliFontSet {
    Sample,
    Mj,
    Gj,
    All,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum CliFontFormat {
    Ttf,
    Otf,
}

impl CliFontFormat {
    pub fn font_format(self) -> FontFormat {
        match self {
            Self::Ttf => FontFormat::Ttf,
            Self::Otf => FontFormat::Otf,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Ttf => "ttf",
            Self::Otf => "otf",
        }
    }

    pub fn metrics(self) -> FontMetrics {
        match self {
            Self::Ttf => FontMetrics::default(),
            Self::Otf => FontMetrics::cff_default(),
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
    pub finish_plan: Option<PathBuf>,
    pub optical: crate::option::OpticalArgs,
    pub dump: PathBuf,
    pub out: PathBuf,
    pub glyphs: Option<PathBuf>,
    pub ipamj: Option<PathBuf>,
    pub acgjm: Option<PathBuf>,
    pub ai_catalog: Option<PathBuf>,
    pub overlay_kage: Option<PathBuf>,
    pub parts_config: Option<PathBuf>,
    pub parts_profile: Option<String>,
    pub params: Option<PathBuf>,
    pub style: CliStyle,
    pub format: CliFontFormat,
    pub tt_hinting: CliTrueTypeHinting,
    pub cff_hinting: CliCffHinting,
    pub set: CliFontSet,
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
    pub file_bytes: usize,
    pub build_seconds: f64,
    pub verification: Option<FontVerificationReport>,
    pub raster_parity: Option<RasterParityReport>,
}

#[derive(Debug, Clone, Serialize)]
pub struct FontBuildManifest {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub finish_plan: Option<crate::plan::Summary>,
    pub optical: crate::option::OpticalArgs,
    pub style: String,
    pub format: String,
    pub tt_hinting: String,
    pub cff_hinting: String,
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
}

#[derive(Debug, Clone)]
struct GlyphTarget {
    post_name: String,
    kage_name: String,
    provenance: String,
    base_cps: Vec<char>,
    ivs_pairs: Vec<(char, char)>,
    ref_advance_width: u16,
}

#[derive(Default)]
struct GidReach {
    base_cps: Vec<char>,
    ivs_pairs: Vec<(char, char)>,
}

struct StyleRenderConfig {
    optical: crate::option::Config,

    base: BaseHand,
}
enum BaseHand {
    Mincho(RenderOptions),
    Gothic(GothicRenderOptions),
}

impl BaseHand {
    fn render<S: GlyphStore + ?Sized>(
        &self,
        store: &S,
        kage_name: &str,
    ) -> Result<BezPath, String> {
        match self {
            Self::Mincho(opts) => render_glyph(store, kage_name, opts).map_err(|e| e.to_string()),
            Self::Gothic(opts) => {
                render_gothic_glyph(store, kage_name, opts).map_err(|e| e.to_string())
            }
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
    set_kind: &str,
    volume_name: &str,
    out_ttf: &Path,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    remove_overlaps: bool,
    verify: bool,
) -> Result<VolumeManifest, Box<dyn std::error::Error>> {
    let t0 = Instant::now();
    let total_targets = targets.len();
    let done = AtomicUsize::new(0);
    let metrics = format.metrics();
    let upem = metrics.units_per_em;

    println!(
        "Rendering {} {} ({}, {}, tt_hinting={}, cff_hinting={}) glyphs -> {} (remove_overlaps={remove_overlaps})...",
        total_targets,
        volume_name,
        match style {
            CliStyle::Mincho => "mincho",
            CliStyle::Gothic => "gothic",
        },
        format.as_str(),
        tt_hinting.as_str(),
        cff_hinting.as_str(),
        out_ttf.display()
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
            let proposal = match &render_cfg.base {
                BaseHand::Mincho(opts) => render_cfg
                    .optical
                    .named_proof(&target.kage_name, &exp.strokes, &opts.params, None)
                    .map(|draw| draw.outline()),
                _ => None,
            };
            let raw = match proposal {
                Some(draw) => draw,
                None => render_cfg.base.render(&glyph_store, &target.kage_name)?,
            };
            let aw = determine_advance_width(&target, &raw, upem);
            let empty_raw = raw.elements().is_empty();

            let (path, has_overlaps_flag, overlap_removed, overlap_fallback) =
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
    let mut expected_cmap: Vec<(char, String)> = Vec::new();
    let mut seen_cps: HashSet<char> = HashSet::new();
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
                expected_cmap.push((ch, post_nm.clone()));
            }
        }
        item.entry.codepoints = dedup_cps;

        for (base, vs) in item.target.ivs_pairs {
            ivs_list.push(IvsMapping {
                base,
                selector: vs,
                glyph_name: post_nm.clone(),
            });
        }

        entries.push(item.entry);
    }

    let (panose, font_revision) = match style {
        CliStyle::Mincho => ([2, 2, 5, 0, 0, 0, 0, 0, 0, 0], 0.5),
        CliStyle::Gothic => ([2, 11, 5, 0, 0, 0, 0, 0, 0, 0], 0.3),
    };
    let (family_en, family_ja) = if let Some(label) = render_cfg.optical.args.finish.label() {
        (
            format!("{family_en} {label}"),
            family_ja.map(|s| format!("{s} {label}")),
        )
    } else {
        (family_en, family_ja)
    };
    let (subfamily, weight_class) = render_cfg.optical.name();
    let font_opts = FontBuildOptions {
        family_name: family_en.clone(),
        style_name: subfamily.to_owned(),
        weight_class,
        family_name_ja: family_ja.clone(),
        style_name_ja: family_ja.as_ref().map(|_| subfamily.to_owned()),
        version_str: version_str.clone(),
        metrics,
        panose,
        font_revision,
        has_overlaps: !remove_overlaps,
        tt_hinting: tt_hinting.tt_hinting(),
        cff_hinting: cff_hinting.cff_hinting(),
        ..Default::default()
    };

    let font_bytes = build_font(&entries, &ivs_list, &font_opts, format.font_format())?;
    if let Some(parent) = out_ttf.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::write(out_ttf, &font_bytes)?;

    let mut verification_report = None;
    let mut raster_parity_report = None;

    if verify {
        let cmap_refs: Vec<(char, &str)> = expected_cmap
            .iter()
            .map(|(c, nm)| (*c, nm.as_str()))
            .collect();
        let rep = verify_font(&font_bytes, &cmap_refs, &ivs_list)?;
        if rep.checked_cmap_failed > 0
            || rep.checked_ivs_failed > 0
            || rep.outline_draw_errors > 0
            || rep.hinted_draw_errors > 0
            || rep.non_finite_coords > 0
        {
            return Err(format!(
                "font verification failed for {}: cmap_failed={}, ivs_failed={}, draw_errors={}, hinted_draw_errors={}, non_finite={}",
                out_ttf.display(),
                rep.checked_cmap_failed,
                rep.checked_ivs_failed,
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }

        // Stratified 64-glyph sample across non-empty glyphs
        let non_empty: Vec<&GlyphEntry> = entries
            .iter()
            .filter(|e| !e.path.elements().is_empty())
            .collect();
        let mut parity_samples: Vec<(&str, &BezPath)> = Vec::new();
        if !non_empty.is_empty() {
            let target_n = 64usize.min(non_empty.len());
            for i in 0..target_n {
                let idx = (i * non_empty.len()) / target_n;
                let e = non_empty[idx];
                parity_samples.push((e.name.as_str(), &e.path));
            }
        }
        let parity = verify_font_raster_parity(&font_bytes, &parity_samples, 128)?;
        if parity.sample_count > 0 && parity.min_iou < 0.90 {
            return Err(format!(
                "font raster parity below threshold for {}: min_iou={:.4} (worst={:?})",
                out_ttf.display(),
                parity.min_iou,
                parity.worst_glyph
            )
            .into());
        }
        println!(
            "  Verified {}: format={}, {} glyphs, cmap={}, ivs={}, halfwidth={}, max_instr={}, draw_err=0, hinted_err=0, parity mean={:.4} min={:.4}",
            out_ttf.display(),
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
                "    cff_hints: hinted_glyphs={}, h_stems={}, v_stems={}, hintmasks={}, cntrmasks={}, lang_group={:?}, StdHW={:?}, StdVW={:?}, StemSnapH={:?}, StemSnapV={:?}",
                ch.hinted_glyphs,
                ch.total_h_stems,
                ch.total_v_stems,
                ch.hintmask_glyphs,
                ch.cntrmask_glyphs,
                ch.language_group,
                ch.std_hw,
                ch.std_vw,
                ch.stem_snap_h,
                ch.stem_snap_v,
            );
        }
        verification_report = Some(rep);
        raster_parity_report = Some(parity);
    }

    let elapsed = t0.elapsed().as_secs_f64();
    println!(
        "Built {} [{}, tt_hint={}, cff_hint={}] ({} glyphs, {} cmap, {} IVS, {} bytes, {:.2}s)",
        out_ttf.display(),
        format.as_str(),
        tt_hinting.as_str(),
        cff_hinting.as_str(),
        entries.len() + 1,
        expected_cmap.len(),
        ivs_list.len(),
        font_bytes.len(),
        elapsed
    );

    let substitution_summary = subst_builder.map(|sb| sb.finish(validation_diagnostics.to_vec()));
    let substituted_glyph_count = substitution_summary
        .as_ref()
        .map(|s| s.affected_glyph_count);

    Ok(VolumeManifest {
        volume_name: volume_name.to_string(),
        style: match style {
            CliStyle::Mincho => "mincho".to_string(),
            CliStyle::Gothic => "gothic".to_string(),
        },
        format: format.as_str().to_string(),
        tt_hinting: tt_hinting.as_str().to_string(),
        cff_hinting: cff_hinting.as_str().to_string(),
        units_per_em: upem,
        set_kind: set_kind.to_string(),
        ttf_path: out_ttf.display().to_string(),
        family_name: family_en,
        family_name_ja: family_ja,
        version_str,
        glyph_count: entries.len() + 1,
        character_glyph_count: entries.len(),
        empty_glyphs,
        cmap_count: expected_cmap.len(),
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
        file_bytes: font_bytes.len(),
        build_seconds: elapsed,
        verification: verification_report,
        raster_parity: raster_parity_report,
    })
}

fn suffixed_part_path(base: &Path, part_idx: usize) -> PathBuf {
    let stem = base
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("Bunsen");
    let ext = base.extension().and_then(|e| e.to_str()).unwrap_or("ttf");
    base.with_file_name(format!("{stem}-Part{}.{ext}", part_idx + 1))
}

pub fn run_build_font(
    args: BuildFontArgs,
    mincho_params: Option<MinchoParams>,
    gothic_params: Option<GothicParams>,
) -> Result<(), Box<dyn std::error::Error>> {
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

    let hand = match args.style {
        CliStyle::Mincho => BaseHand::Mincho(RenderOptions {
            params: mincho_params.unwrap_or_default(),
            max_depth: 12,
            remove_overlaps: false,
        }),
        CliStyle::Gothic => BaseHand::Gothic(GothicRenderOptions {
            params: gothic_params.unwrap_or_default(),
            max_depth: 12,
            remove_overlaps: false,
        }),
    };

    let render_cfg = StyleRenderConfig {
        base: hand,

        optical: crate::option::Config::new(args.optical, args.style == CliStyle::Gothic)?
            .with_plan(args.finish_plan.as_deref())?,
    };
    let default_version = match args.style {
        CliStyle::Mincho => "Version 0.6.0 (mincho-v6)",
        CliStyle::Gothic => "Version 0.4.0 (gothic-v4)",
    };
    let version_str = args
        .version_str
        .clone()
        .unwrap_or_else(|| default_version.to_string());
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
            volumes.push(build_single_volume(
                &store,
                ai_frozen.as_ref(),
                active_profile,
                &validation_diags,
                &render_cfg,
                args.style,
                args.format,
                args.tt_hinting,
                args.cff_hinting,
                "custom",
                "Custom",
                &path,
                chunk,
                0,
                fam_en.clone(),
                args.family_ja.clone(),
                version_str.clone(),
                args.remove_overlaps,
                args.verify,
            )?);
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
                volumes.push(build_single_volume(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    &render_cfg,
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    "sample",
                    "Sample",
                    &args.out,
                    targets,
                    0,
                    fam_en,
                    args.family_ja.clone(),
                    version_str,
                    args.remove_overlaps,
                    args.verify,
                )?);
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
                    volumes.push(build_single_volume(
                        &store,
                        ai_frozen.as_ref(),
                        active_profile,
                        &validation_diags,
                        &render_cfg,
                        args.style,
                        args.format,
                        args.tt_hinting,
                        args.cff_hinting,
                        "mj",
                        if multi {
                            format!("MJ-Part{}", i + 1)
                        } else {
                            "MJ".to_string()
                        }
                        .as_str(),
                        &path,
                        chunk,
                        if i == 0 { unmatched } else { 0 },
                        fam_en.clone(),
                        fam_ja.clone(),
                        version_str.clone(),
                        args.remove_overlaps,
                        args.verify,
                    )?);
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
                    volumes.push(build_single_volume(
                        &store,
                        ai_frozen.as_ref(),
                        active_profile,
                        &validation_diags,
                        &render_cfg,
                        args.style,
                        args.format,
                        args.tt_hinting,
                        args.cff_hinting,
                        "gj",
                        if multi {
                            format!("GJ-Part{}", i + 1)
                        } else {
                            "GJ".to_string()
                        }
                        .as_str(),
                        &path,
                        chunk,
                        if i == 0 { unmatched } else { 0 },
                        fam_en.clone(),
                        fam_ja.clone(),
                        version_str.clone(),
                        args.remove_overlaps,
                        args.verify,
                    )?);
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
                fs::create_dir_all(&args.out)?;

                let ipamj_ref = RefFont::load(ipamj_path, "IPAmj")?;
                let acgjm_ref = RefFont::load(acgjm_path, "acgjm")?;

                let prefix = match args.style {
                    CliStyle::Mincho => "BunsenMincho",
                    CliStyle::Gothic => "BunsenGothic",
                };
                let prefix = match args.optical.weight {
                    crate::option::Weight::Regular => prefix.to_owned(),
                    crate::option::Weight::Light => format!("{prefix}-Light"),
                    crate::option::Weight::Medium => format!("{prefix}-Medium"),
                };

                let prefix = if let Some(label) = args.optical.finish.label() {
                    format!("{prefix}-{label}")
                } else {
                    prefix
                };

                let ext = args.format.as_str();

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
                let mj_out = args.out.join(format!("{prefix}-MJ.{ext}"));
                volumes.push(build_single_volume(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    &render_cfg,
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    "mj",
                    "MJ",
                    &mj_out,
                    mj_targets,
                    mj_unmatched,
                    mj_fam_en,
                    mj_fam_ja,
                    version_str.clone(),
                    args.remove_overlaps,
                    args.verify,
                )?);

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
                let gj_out = args.out.join(format!("{prefix}-GJ.{ext}"));
                volumes.push(build_single_volume(
                    &store,
                    ai_frozen.as_ref(),
                    active_profile,
                    &validation_diags,
                    &render_cfg,
                    args.style,
                    args.format,
                    args.tt_hinting,
                    args.cff_hinting,
                    "gj",
                    "GJ",
                    &gj_out,
                    gj_targets,
                    gj_unmatched,
                    gj_fam_en,
                    gj_fam_ja,
                    version_str,
                    args.remove_overlaps,
                    args.verify,
                )?);
            }
        }
    }

    let manifest_path = args.manifest.unwrap_or_else(|| {
        if args.set == CliFontSet::All && args.glyphs.is_none() {
            let base = match args.optical.weight {
                crate::option::Weight::Regular => "manifest",
                crate::option::Weight::Light => "manifest-Light",
                crate::option::Weight::Medium => "manifest-Medium",
            };
            let suffix = args
                .optical
                .finish
                .label()
                .map(|s| format!("-{s}"))
                .unwrap_or_default();
            args.out.join(format!("{base}{suffix}.json"))
        } else {
            let s = args.out.to_string_lossy();
            PathBuf::from(format!("{s}.manifest.json"))
        }
    });

    let total_seconds = total_t0.elapsed().as_secs_f64();
    let full_manifest = FontBuildManifest {
        finish_plan: render_cfg.optical.summary(),
        optical: args.optical,
        style: match args.style {
            CliStyle::Mincho => "mincho".to_string(),
            CliStyle::Gothic => "gothic".to_string(),
        },
        format: args.format.as_str().to_string(),
        tt_hinting: args.tt_hinting.as_str().to_string(),
        cff_hinting: args.cff_hinting.as_str().to_string(),
        preset_name,
        dump_path: args.dump.display().to_string(),
        ai_catalog_path: args.ai_catalog.as_ref().map(|p| p.display().to_string()),
        overlay_kage_path: args.overlay_kage.as_ref().map(|p| p.display().to_string()),
        parts_config_path: args.parts_config.as_ref().map(|p| p.display().to_string()),
        parts_profile: active_profile.map(|p| p.name.clone()),
        remove_overlaps: args.remove_overlaps,
        total_seconds,
        volumes,
    };

    if let Some(parent) = manifest_path.parent() {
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
    let bytes = fs::read(font_path)?;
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
            "  cff_hints: hinted_glyphs={}, h_stems={}, v_stems={}, hintmasks={}, cntrmasks={}, lang_group={:?}, StdHW={:?}, StdVW={:?}, StemSnapH={:?}, StemSnapV={:?}",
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
        if let Some(parent) = out_path.parent() {
            fs::create_dir_all(parent)?;
        }
        fs::write(out_path, serde_json::to_string_pretty(&report)?)?;
        println!("Wrote verification JSON -> {}", out_path.display());
    }

    if report.outline_draw_errors > 0
        || report.hinted_draw_errors > 0
        || report.non_finite_coords > 0
    {
        return Err(format!(
            "font verification failed: outline_draw_errors={}, hinted_draw_errors={}, non_finite_coords={}",
            report.outline_draw_errors, report.hinted_draw_errors, report.non_finite_coords
        )
        .into());
    }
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
        let render_cfg = StyleRenderConfig {
            base: BaseHand::Mincho(RenderOptions::default()),

            optical: crate::option::Config::new(crate::option::OpticalArgs::default(), false)
                .unwrap(),
        };

        let manifest = build_single_volume(
            &store,
            None,
            Some(&profile),
            &validation.diagnostics,
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            "custom",
            "TestVol",
            &out_ttf,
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
        let render_cfg = StyleRenderConfig {
            base: BaseHand::Mincho(RenderOptions::default()),

            optical: crate::option::Config::new(crate::option::OpticalArgs::default(), false)
                .unwrap(),
        };

        let manifest = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            "custom",
            "TestOtf",
            &out_otf,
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
        let render_cfg = StyleRenderConfig {
            base: BaseHand::Mincho(RenderOptions::default()),
            optical: crate::option::Config::new(crate::option::OpticalArgs::default(), false)
                .unwrap(),
        };
        let manifest = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::StemGrid,
            CliCffHinting::None,
            "custom",
            "TestHint",
            &out_ttf,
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
        let render_cfg = StyleRenderConfig {
            base: BaseHand::Mincho(RenderOptions::default()),
            optical: crate::option::Config::new(crate::option::OpticalArgs::default(), false)
                .unwrap(),
        };

        let m_auto = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            "custom",
            "TestCffAuto",
            &out_dir.join("auto.otf"),
            mk_targets(),
            0,
            "Test CFF Auto".into(),
            None,
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();

        let m_none = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            "custom",
            "TestCffNone",
            &out_dir.join("none.otf"),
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
}

use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::Path;

use moji_glyph_io::{
    FontAlignMode, GjAuditEntry, ScriptHint, encode_ink_to_png_data_url,
    extract_font_glyph_by_codepoint_opts,
};
use moji_kage_ai::{DerivedCandidate, QualityReport};
use moji_kage_engine::raster::{iou_masks, rasterize_path_f32};
use moji_kage_engine::{MinchoParams, RenderOptions, render_kage};
use moji_kage_font::{FontBuildOptions, GlyphEntry, build_ttf};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{KageEntry, parse_kage_lossy};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::server::{ExportBundle, SavedDraftRecord, canonical_gj_glyphwiki_name};

struct OverlayGlyphStore<'a, S: GlyphStore + Sync + ?Sized> {
    base: &'a S,
    extra: HashMap<String, String>,
}

impl<'a, S: GlyphStore + Sync + ?Sized> GlyphStore for OverlayGlyphStore<'a, S> {
    fn get(&self, name: &str) -> Option<&str> {
        self.extra
            .get(name)
            .map(|s| s.as_str())
            .or_else(|| self.base.get(name))
    }
}

pub fn parse_provisional_codepoint(hex: &str) -> Option<char> {
    let s = hex.trim();
    let stripped = s
        .strip_prefix("U+")
        .or_else(|| s.strip_prefix("u+"))
        .or_else(|| s.strip_prefix("0x"))
        .or_else(|| s.strip_prefix("0X"))
        .unwrap_or(s);
    if stripped.is_empty() {
        return None;
    }
    let val = u32::from_str_radix(stripped, 16).ok()?;
    char::from_u32(val)
}

pub fn rasterize_bezpath_128(path: &kurbo::BezPath) -> Vec<f32> {
    rasterize_path_f32(path, 128)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TtfBuildSummary {
    pub ttf_path: String,
    pub compiled_glyphs: usize,
    pub skipped_glyphs: usize,
    pub ttf_bytes: usize,
    pub mean_mincho_v2_iou: Option<f32>,
    pub verified_by_ttf_parser: bool,
}

pub fn build_bundle_ttf<S: GlyphStore + Sync + ?Sized>(
    bundle: &ExportBundle,
    drafts_by_gw: &HashMap<String, &SavedDraftRecord>,
    store: &S,
    acgjm_ttf: Option<&[u8]>,
    out_ttf: &Path,
) -> Result<TtfBuildSummary, String> {
    let mut extra = HashMap::new();
    for (gw, &rec) in drafts_by_gw {
        extra.insert(gw.clone(), rec.kage.clone());
    }
    let overlay = OverlayGlyphStore { base: store, extra };
    let render_opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps: false,
    };

    enum RenderOutcome {
        Entry {
            name: String,
            path: kurbo::BezPath,
            cp: Option<char>,
            iou: Option<f32>,
        },
        Skipped,
    }

    let outcomes: Vec<RenderOutcome> = bundle
        .manifest
        .par_iter()
        .map(|item| {
            let Some(rec) = drafts_by_gw.get(&item.glyphwiki_name) else {
                return RenderOutcome::Skipped;
            };
            let Ok(path) = render_kage(&overlay, &rec.kage, &render_opts) else {
                return RenderOutcome::Skipped;
            };
            if path.elements().is_empty() {
                return RenderOutcome::Skipped;
            }

            let cp = item
                .provisional_codepoint_hex
                .as_deref()
                .and_then(parse_provisional_codepoint);

            let mut iou = None;
            if let (Some(ttf_bytes), Some(ch)) = (acgjm_ttf, cp)
                && let Ok(target) = extract_font_glyph_by_codepoint_opts(
                    &item.id,
                    ttf_bytes,
                    ch as u32,
                    FontAlignMode::EmBox,
                    Some(item.script_hint),
                    false,
                )
            {
                let rendered_128 = rasterize_bezpath_128(&path);
                iou = Some(iou_masks(&target.features_128.ink, &rendered_128, 0.35));
            }

            RenderOutcome::Entry {
                name: item.glyphwiki_name.clone(),
                path,
                cp,
                iou,
            }
        })
        .collect();

    let mut entries: Vec<GlyphEntry> = Vec::with_capacity(bundle.manifest.len());
    let mut used_codepoints: HashSet<char> = HashSet::new();
    let mut skipped_glyphs = 0usize;
    let mut iou_sum = 0.0f32;
    let mut iou_count = 0usize;

    for outcome in outcomes {
        match outcome {
            RenderOutcome::Skipped => skipped_glyphs += 1,
            RenderOutcome::Entry {
                name,
                path,
                cp,
                iou,
            } => {
                if let Some(v) = iou {
                    iou_sum += v;
                    iou_count += 1;
                }
                let codepoints = match cp {
                    Some(ch) if used_codepoints.insert(ch) => vec![ch],
                    _ => Vec::new(),
                };
                entries.push(GlyphEntry {
                    name,
                    path,
                    codepoints,
                    advance_width: None,
                    advance_height: None,
                    has_overlaps: None,
                });
            }
        }
    }

    let font_opts = FontBuildOptions {
        family_name: "Moji GJ KAGE Mincho".to_string(),
        style_name: "Regular".to_string(),
        has_overlaps: true,
        ..Default::default()
    };
    let ttf_bytes = build_ttf(&entries, &[], &font_opts).map_err(|e| e.to_string())?;

    if let Some(parent) = out_ttf.parent() {
        std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    std::fs::write(out_ttf, &ttf_bytes).map_err(|e| e.to_string())?;

    let face = ttf_parser::Face::parse(&ttf_bytes, 0)
        .map_err(|e| format!("ttf_parser verification failed: {e}"))?;
    let verified_by_ttf_parser = face.number_of_glyphs() > entries.len() as u16;
    if !verified_by_ttf_parser {
        return Err(format!(
            "unexpected glyph count in TTF: got {}, expected >= {}",
            face.number_of_glyphs(),
            entries.len() + 1
        ));
    }

    let mean_mincho_v2_iou = if iou_count > 0 {
        Some(iou_sum / iou_count as f32)
    } else {
        None
    };

    Ok(TtfBuildSummary {
        ttf_path: out_ttf.display().to_string(),
        compiled_glyphs: entries.len(),
        skipped_glyphs,
        ttf_bytes: ttf_bytes.len(),
        mean_mincho_v2_iou,
        verified_by_ttf_parser,
    })
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GjShowcaseItem {
    pub figure_name: String,
    pub glyphwiki_name: String,
    pub provisional_codepoint_hex: String,
    pub script_hint: ScriptHint,
    pub curve_ratio: f32,
    pub repertoire_pdf_page: u32,
    pub encoding_pdf_page: u32,
    pub reviewer_status: String,
    pub kage: String,
    pub quality: QualityReport,
    pub source_reference: Option<String>,
    pub strategy: Option<String>,
    #[serde(default)]
    pub candidates: Vec<DerivedCandidate>,
    #[serde(default)]
    pub ref_png_data_url: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub render_fit: Option<serde_json::Value>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GjShowcasePack {
    pub generated_phase: String,
    pub total_missing_gj: usize,
    pub items: Vec<GjShowcaseItem>,
    pub dependencies: BTreeMap<String, String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub evaluation: Option<serde_json::Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub render_snapshot: Option<serde_json::Value>,
}

fn invalidate_render_fit(item: &mut GjShowcaseItem) {
    if item
        .render_fit
        .as_ref()
        .and_then(|v| v.get("applies_to_item"))
        .and_then(|v| v.as_bool())
        == Some(true)
    {
        item.render_fit = Some(serde_json::json!({
            "source": "catalog_updated",
            "applies_to_item": false,
        }));
    }
}

fn improves(base: &QualityReport, trial: &QualityReport) -> bool {
    use moji_kage_ai::TriageStatus;
    let rank = |s: TriageStatus| match s {
        TriageStatus::HighConfidence => 2,
        TriageStatus::NeedsReview => 1,
        TriageStatus::Abstain => 0,
    };
    if trial.topology.missing_marks > base.topology.missing_marks
        || trial.topology.opened_counters > base.topology.opened_counters
        || trial.topology.new_counters > base.topology.new_counters
    {
        return false;
    }
    let promoted_hc = base.status != TriageStatus::HighConfidence
        && trial.status == TriageStatus::HighConfidence
        && trial.iou >= 0.80
        && trial.iou
            + if base.topology.errors() > 0 {
                0.030
            } else {
                0.025
            }
            >= base.iou;
    let promoted_other = rank(trial.status) > rank(base.status)
        && trial.iou + 0.008 >= base.iou
        && trial.iou >= base.iou;
    let topo_fixed = trial.topology.errors() < base.topology.errors()
        && ((trial.iou + 0.008 >= base.iou && trial.iou >= 0.78)
            || (trial.iou >= base.iou && trial.composite_score > base.composite_score));
    let blob_fixed = trial.topology.errors() == 0
        && base.topology.errors() == 0
        && rank(trial.status) >= rank(base.status)
        && trial.max_extra_blob.max(trial.max_missing_blob)
            < base.max_extra_blob.max(base.max_missing_blob)
        && trial.iou + 0.003 >= base.iou
        && trial.composite_score + 0.002 >= base.composite_score;
    let score_gain = rank(trial.status) >= rank(base.status)
        && trial.iou >= base.iou
        && trial.composite_score > base.composite_score;
    promoted_hc || promoted_other || topo_fixed || blob_fixed || score_gain
}

fn prefer_draft(base: &QualityReport, trial: &QualityReport) -> bool {
    use moji_kage_ai::TriageStatus::*;
    let promoted_to_hc = base.status != HighConfidence && trial.status == HighConfidence;
    let chamfer_ok = if promoted_to_hc || trial.topology.errors() < base.topology.errors() {
        trial.chamfer_kage <= base.chamfer_kage + 0.20
    } else {
        trial.chamfer_kage <= base.chamfer_kage
    };
    improves(base, trial)
        && chamfer_ok
        && !matches!(
            (base.status, trial.status),
            (HighConfidence, NeedsReview | Abstain) | (NeedsReview, Abstain)
        )
        // Keep reusable components unless replacing them fixes a structural discrepancy or achieves HighConfidence.
        && (base.component_count == 0
            || trial.component_count > 0
            || trial.topology != base.topology
            || promoted_to_hc)
}

fn collect_representative_parts(
    pack: &GjShowcasePack,
    store: &dyn GlyphStore,
    limit: usize,
) -> Vec<KageEntry> {
    let mut counts: HashMap<String, (usize, KageEntry)> = HashMap::new();
    for item in &pack.items {
        if item.reviewer_status != "high_confidence" {
            continue;
        }
        let (parsed, _) = parse_kage_lossy(&item.kage);
        for entry in parsed.entries {
            if let KageEntry::Component(ref c) = entry {
                if store.get(&c.name).is_none() {
                    continue;
                }
                let key = format!(
                    "{}:{}:{}:{}:{}",
                    c.name,
                    (c.x1 / 8.0).round() as i32,
                    (c.y1 / 8.0).round() as i32,
                    (c.x2 / 8.0).round() as i32,
                    (c.y2 / 8.0).round() as i32
                );
                counts
                    .entry(key)
                    .and_modify(|(n, _)| *n += 1)
                    .or_insert((1, entry));
            }
        }
    }
    let mut list: Vec<(usize, String, KageEntry)> =
        counts.into_iter().map(|(k, (n, e))| (n, k, e)).collect();
    list.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    let mut out: Vec<KageEntry> = list.into_iter().take(limit).map(|(_, _, e)| e).collect();
    if out.len() < limit {
        for name in pack.dependencies.keys() {
            if out.len() >= limit {
                break;
            }
            if store.get(name).is_none() {
                continue;
            }
            let entry = KageEntry::Component(moji_kage_format::doc::ComponentRef {
                a1: 0,
                a2: 0,
                x1: 0.0,
                y1: 0.0,
                x2: 200.0,
                y2: 200.0,
                name: name.clone(),
                stretch: None,
            });
            if !out.contains(&entry) {
                out.push(entry);
            }
        }
    }
    out
}

#[allow(clippy::too_many_arguments)]
fn passes_256_iou_guard_with_tol(
    orig: &moji_kage_format::doc::KageGlyph,
    cand: &moji_kage_format::doc::KageGlyph,
    store: &dyn GlyphStore,
    style: moji_kage_engine::FontStyle,
    font: &[u8],
    cp: u32,
    tol: f32,
) -> bool {
    let Ok(ref_256) =
        moji_glyph_io::rasterize_font_glyph_by_codepoint(font, cp, FontAlignMode::EmBox, 256)
    else {
        return true;
    };
    let params = moji_kage_engine::StyleParams::for_style(style);
    let orig_256 = moji_kage_engine::rasterize_doc_glyph(orig, store, params, 256);
    let cand_256 = moji_kage_engine::rasterize_doc_glyph(cand, store, params, 256);
    let orig_iou = iou_masks(&ref_256, &orig_256, 0.35);
    let cand_iou = iou_masks(&ref_256, &cand_256, 0.35);
    cand_iou + tol >= orig_iou
}

#[allow(clippy::too_many_arguments)]
fn passes_256_iou_guard(
    orig: &moji_kage_format::doc::KageGlyph,
    orig_q: &QualityReport,
    cand: &moji_kage_format::doc::KageGlyph,
    cand_q: &QualityReport,
    store: &dyn GlyphStore,
    style: moji_kage_engine::FontStyle,
    font: &[u8],
    cp: u32,
) -> bool {
    let tol = if orig_q.status != moji_kage_ai::TriageStatus::HighConfidence
        && cand_q.status == moji_kage_ai::TriageStatus::HighConfidence
    {
        if orig_q.topology.errors() > 0 {
            0.030
        } else {
            0.025
        }
    } else if cand_q.topology.errors() < orig_q.topology.errors() {
        0.006
    } else {
        0.003
    };
    passes_256_iou_guard_with_tol(orig, cand, store, style, font, cp, tol)
}

pub fn refine_catalog(
    pack: &mut GjShowcasePack,
    font: &[u8],
    drafts: &BTreeMap<String, SavedDraftRecord>,
    mut store: moji_kage_format::MemoryGlyphStore,
    phase: &str,
) -> Result<usize, String> {
    use moji_kage_ai::{
        TriageStatus, canonicalize_if_acceptable, count_kage_pathologies, evaluate_kage,
        polish_final_mincho_v2, reconstruct,
    };
    use moji_kage_engine::FontStyle;
    use moji_kage_format::doc::{expand_doc_glyph, parse_kage_doc};

    // Both versions must render with the definitions the catalog will ship.
    for (name, raw) in &pack.dependencies {
        store.insert(name, raw);
    }
    let parts = collect_representative_parts(pack, &store, 256);
    let rank_status = |s: TriageStatus| match s {
        TriageStatus::HighConfidence => 2u8,
        TriageStatus::NeedsReview => 1,
        TriageStatus::Abstain => 0,
    };

    use moji_kage_ai::{CrossStyleEval, evaluate_cross_style};

    struct RefineStat {
        changed: bool,
        mincho_v5_review_changed: Option<String>,
        before_status: TriageStatus,
        after_status: TriageStatus,
        before_topo: usize,
        after_topo: usize,
    }

    let changes: Result<Vec<RefineStat>, String> = pack
        .items
        .par_iter_mut()
        .map(|item| {
            let orig_was_mincho_v5_review = item
                .source_reference
                .as_deref()
                .is_some_and(|s| s.ends_with("+mincho-v5-review"));
            if !matches!(
                item.reviewer_status.as_str(),
                "high_confidence" | "needs_review" | "ai_draft" | "abstain"
            ) {
                return Ok(RefineStat {
                    changed: false,
                    mincho_v5_review_changed: None,
                    before_status: item.quality.status,
                    after_status: item.quality.status,
                    before_topo: item.quality.topology.errors(),
                    after_topo: item.quality.topology.errors(),
                });
            }
            let cp = crate::parse_codepoint(&item.provisional_codepoint_hex)?;
            // The Worker scores the reference half of a 4-bit Fit-Gap tile.
            // Keep the separate 256px guard on the full precision font.
            let ref_f32_full = moji_glyph_io::rasterize_font_glyph_by_codepoint(
                font,
                cp,
                FontAlignMode::EmBox,
                128,
            )
            .map_err(|e| e.to_string())?;
            let ref_u8_full: Vec<u8> = ref_f32_full
                .iter()
                .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
                .collect();
            let mut ink = ref_f32_full;
            for pixel in &mut ink {
                *pixel = (*pixel * 15.0).round() / 15.0;
            }
            let target = moji_glyph_io::build_target_glyph(
                &item.figure_name,
                ink,
                ScriptHint::Kanji,
                0.4,
                1,
                false,
            );
            let figure_name = item.figure_name.clone();
            let parse = |raw: &str| {
                let glyph = parse_kage_doc(raw).map_err(|e| e.to_string())?;
                let expanded = expand_doc_glyph(&glyph, &store, 16);
                if expanded.truncated_depth
                    || !expanded.missing_refs.is_empty()
                    || expanded.strokes.is_empty()
                {
                    return Err(format!("Incomplete definition for {figure_name}"));
                }
                Ok(glyph)
            };
            let orig_glyph = parse(&item.kage)?;
            let style = FontStyle::Mincho;
            let orig_quality = evaluate_kage(&target, &orig_glyph, &store, style);
            item.quality = orig_quality.clone();
            let mut cur_glyph = orig_glyph.clone();
            let mut changed = false;

            if item.quality.status == TriageStatus::HighConfidence {
                if let Some(draft) = drafts.get(&item.figure_name) {
                    if let Some(hex) = &draft.provisional_codepoint_hex
                        && crate::parse_codepoint(hex)? != cp
                    {
                        return Err(format!("Mismatched codepoint for {}", item.figure_name));
                    }
                    let other = parse(&draft.kage)?;
                    let q = evaluate_kage(&target, &other, &store, style);
                    if prefer_draft(&item.quality, &q)
                        && passes_256_iou_guard(
                            &orig_glyph,
                            &orig_quality,
                            &other,
                            &q,
                            &store,
                            style,
                            font,
                            cp,
                        )
                    {
                        item.kage.clone_from(&draft.kage);
                        item.source_reference.clone_from(&draft.source_reference);
                        item.strategy.clone_from(&draft.strategy);
                        item.quality = q;
                        invalidate_render_fit(item);
                        cur_glyph = other;
                        changed = true;
                    }
                }

                if !orig_was_mincho_v5_review {
                    let old_p = count_kage_pathologies(&cur_glyph).total();
                    if old_p > 0 {
                        let (canon_g, _) =
                            canonicalize_if_acceptable(&target, &cur_glyph, &store, style);
                        let canon_raw = canon_g.to_kage_string();
                        if canon_raw != item.kage {
                            let saved = parse(&canon_raw)?;
                            let q = evaluate_kage(&target, &saved, &store, style);
                            let new_p = count_kage_pathologies(&saved).total();
                            if q.status == TriageStatus::HighConfidence
                                && (new_p < old_p || saved.entries.len() < cur_glyph.entries.len())
                                && q.topology == item.quality.topology
                                && (item.quality.component_count == 0 || q.component_count > 0)
                                && q.iou + 0.004 >= item.quality.iou
                                && passes_256_iou_guard(
                                    &orig_glyph,
                                    &orig_quality,
                                    &saved,
                                    &q,
                                    &store,
                                    style,
                                    font,
                                    cp,
                                )
                            {
                                item.kage = canon_raw;
                                item.quality = q;
                                let src = item.source_reference.get_or_insert_with(String::new);
                                if !src.ends_with("+canon") {
                                    src.push_str("+canon");
                                }
                                invalidate_render_fit(item);
                                changed = true;
                            }
                        }
                    }
                }
            } else {
                // NeedsReview or Abstain: compare refined_orig vs draft vs refined_draft head-to-head
                struct PoolCand {
                    glyph: moji_kage_format::doc::KageGlyph,
                    raw: String,
                    q: QualityReport,
                    src: Option<String>,
                    strategy: Option<String>,
                }

                let orig_cs: CrossStyleEval =
                    evaluate_cross_style(&target, Some(&ref_u8_full), &orig_glyph, &store);
                let mut pool: Vec<PoolCand> = Vec::new();
                let mut push_cand = |g: moji_kage_format::doc::KageGlyph,
                                     src: Option<String>,
                                     strategy: Option<String>|
                 -> Result<(), String> {
                    let raw = g.to_kage_string();
                    if raw == item.kage || pool.iter().any(|c| c.raw == raw) {
                        return Ok(());
                    }
                    let saved = parse(&raw)?;
                    let q = evaluate_kage(&target, &saved, &store, style);
                    let comp_ok = orig_quality.component_count == 0
                        || q.component_count > 0
                        || q.topology != orig_quality.topology
                        || q.status == TriageStatus::HighConfidence;
                    if !comp_ok || !improves(&orig_quality, &q) {
                        return Ok(());
                    }
                    let cand_cs = evaluate_cross_style(&target, Some(&ref_u8_full), &saved, &store);
                    let gothic_safe = cand_cs.is_complete
                        && cand_cs.gothic_valid_path
                        && (orig_cs.gothic_zero_ctr() || !cand_cs.gothic_zero_ctr())
                        && (cand_cs.gothic_ctr_loss() <= orig_cs.gothic_ctr_loss()
                            || cand_cs.gothic_counters_128 >= orig_cs.ref_counters_128)
                        && cand_cs.gothic_ink <= 0.54f64.max(orig_cs.gothic_ink + 0.01);
                    if gothic_safe {
                        pool.push(PoolCand {
                            glyph: saved,
                            raw,
                            q,
                            src,
                            strategy,
                        });
                    }
                    Ok(())
                };

                let with_suffix = |base: &Option<String>, suf: &str| {
                    let mut s = base.clone().unwrap_or_default();
                    if !s.ends_with(suf) {
                        s.push_str(suf);
                    }
                    Some(s)
                };

                let (polished, polished_q) =
                    polish_final_mincho_v2(&target, &orig_glyph, &store, style);
                let _ = push_cand(
                    polished.clone(),
                    with_suffix(&item.source_reference, "+refine"),
                    item.strategy.clone(),
                );
                let recon_seed = if improves(&orig_quality, &polished_q) {
                    polished
                } else {
                    orig_glyph.clone()
                };
                let (reconstructed, _, _) =
                    reconstruct(&target, &recon_seed, &store, style, &parts, None);
                let _ = push_cand(
                    reconstructed.clone(),
                    with_suffix(&item.source_reference, "+refine"),
                    item.strategy.clone(),
                );
                if reconstructed != recon_seed {
                    let (repolished, _) =
                        polish_final_mincho_v2(&target, &reconstructed, &store, style);
                    let _ = push_cand(
                        repolished,
                        with_suffix(&item.source_reference, "+refine"),
                        item.strategy.clone(),
                    );
                }

                if let Some(draft) = drafts.get(&item.figure_name) {
                    if let Some(hex) = &draft.provisional_codepoint_hex
                        && crate::parse_codepoint(hex)? != cp
                    {
                        return Err(format!("Mismatched codepoint for {}", item.figure_name));
                    }
                    let d_glyph = parse(&draft.kage)?;
                    let d_q = evaluate_kage(&target, &d_glyph, &store, style);
                    push_cand(
                        d_glyph.clone(),
                        draft.source_reference.clone(),
                        draft.strategy.clone(),
                    )?;
                    if d_q.status != TriageStatus::HighConfidence {
                        let (d_pol, _) = polish_final_mincho_v2(&target, &d_glyph, &store, style);
                        let _ = push_cand(
                            d_pol,
                            with_suffix(&draft.source_reference, "+refine"),
                            draft.strategy.clone(),
                        );
                    }
                }

                pool.sort_by(|a, b| {
                    let ra = rank_status(a.q.status);
                    let rb = rank_status(b.q.status);
                    rb.cmp(&ra)
                        .then_with(|| a.q.topology.errors().cmp(&b.q.topology.errors()))
                        .then_with(|| {
                            let sa = a.q.composite_score
                                + if a.q.component_count > 0 { 0.008 } else { 0.0 };
                            let sb = b.q.composite_score
                                + if b.q.component_count > 0 { 0.008 } else { 0.0 };
                            sb.total_cmp(&sa)
                        })
                });

                for cand in pool {
                    if passes_256_iou_guard(
                        &orig_glyph,
                        &orig_quality,
                        &cand.glyph,
                        &cand.q,
                        &store,
                        style,
                        font,
                        cp,
                    ) {
                        item.kage = cand.raw;
                        item.quality = cand.q;
                        item.source_reference = cand.src;
                        item.strategy = cand.strategy;
                        invalidate_render_fit(item);
                        changed = true;
                        break;
                    }
                }
            }

            item.reviewer_status = item.quality.status.as_str().into();
            Ok(RefineStat {
                changed,
                mincho_v5_review_changed: (changed && orig_was_mincho_v5_review)
                    .then(|| item.figure_name.clone()),
                before_status: orig_quality.status,
                after_status: item.quality.status,
                before_topo: orig_quality.topology.errors(),
                after_topo: item.quality.topology.errors(),
            })
        })
        .collect();
    let mut visited = HashSet::new();
    let mut changed = 0;
    let mut before_hc = 0usize;
    let mut after_hc = 0usize;
    let mut before_nr = 0usize;
    let mut after_nr = 0usize;
    let mut before_ab = 0usize;
    let mut after_ab = 0usize;
    let mut before_topo_err = 0usize;
    let mut after_topo_err = 0usize;
    let mut reviewed_changed = Vec::new();
    for (item, st) in pack.items.iter().zip(changes?) {
        match st.before_status {
            TriageStatus::HighConfidence => before_hc += 1,
            TriageStatus::NeedsReview => before_nr += 1,
            TriageStatus::Abstain => before_ab += 1,
        }
        match st.after_status {
            TriageStatus::HighConfidence => after_hc += 1,
            TriageStatus::NeedsReview => after_nr += 1,
            TriageStatus::Abstain => after_ab += 1,
        }
        if st.before_topo > 0 {
            before_topo_err += 1;
        }
        if st.after_topo > 0 {
            after_topo_err += 1;
        }
        if let Some(fig) = st.mincho_v5_review_changed {
            reviewed_changed.push(fig);
        }
        if st.changed {
            changed += 1;
            collect_transitive_deps_into(
                &item.kage,
                &store,
                &mut pack.dependencies,
                &mut visited,
                0,
            );
        }
    }
    eprintln!(
        "Refine summary (rescored under current engine): HighConfidence {} -> {}, NeedsReview {} -> {}, Abstain {} -> {}, topo_err_glyphs {} -> {}, +mincho-v5-review changed={} ({:?})",
        before_hc,
        after_hc,
        before_nr,
        after_nr,
        before_ab,
        after_ab,
        before_topo_err,
        after_topo_err,
        reviewed_changed.len(),
        reviewed_changed
    );
    pack.generated_phase = phase.to_string();
    Ok(changed)
}

#[derive(Debug, Clone, Default)]
pub struct CrossStyleCatalogSummary {
    pub total_items: usize,
    pub eligible_items: usize,
    pub attempted_items: usize,
    pub changed_items: usize,
    pub before_high_confidence: usize,
    pub after_high_confidence: usize,
    pub before_needs_review: usize,
    pub after_needs_review: usize,
    pub before_gothic_zero_ctr: usize,
    pub after_gothic_zero_ctr: usize,
    pub before_gothic_ctr_loss_ge2: usize,
    pub after_gothic_ctr_loss_ge2: usize,
    pub before_mincho_zero_ctr: usize,
    pub after_mincho_zero_ctr: usize,
    pub before_mincho_topo_err_glyphs: usize,
    pub after_mincho_topo_err_glyphs: usize,
    pub before_mincho_decl_tgap_glyphs: usize,
    pub after_mincho_decl_tgap_glyphs: usize,
    pub before_mincho_tgap_glyphs: usize,
    pub after_mincho_tgap_glyphs: usize,
    pub before_gothic_tgap_glyphs: usize,
    pub after_gothic_tgap_glyphs: usize,
    pub before_mean_mincho_iou: f64,
    pub after_mean_mincho_iou: f64,
    pub before_gothic_over_dark: usize,
    pub after_gothic_over_dark: usize,
    pub before_gothic_invalid_path: usize,
    pub after_gothic_invalid_path: usize,
}

impl std::fmt::Display for CrossStyleCatalogSummary {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        writeln!(
            f,
            "Cross-style repair summary: total={}, eligible={}, attempted={}, changed={}",
            self.total_items, self.eligible_items, self.attempted_items, self.changed_items
        )?;
        writeln!(
            f,
            "  HighConfidence:   {} -> {}",
            self.before_high_confidence, self.after_high_confidence
        )?;
        writeln!(
            f,
            "  NeedsReview:      {} -> {}",
            self.before_needs_review, self.after_needs_review
        )?;
        writeln!(
            f,
            "  Mean Mincho IoU:  {:.6} -> {:.6}",
            self.before_mean_mincho_iou, self.after_mean_mincho_iou
        )?;
        writeln!(
            f,
            "  Mincho topo err:  {} -> {}",
            self.before_mincho_topo_err_glyphs, self.after_mincho_topo_err_glyphs
        )?;
        writeln!(
            f,
            "  Mincho zero_ctr:  {} -> {}",
            self.before_mincho_zero_ctr, self.after_mincho_zero_ctr
        )?;
        writeln!(
            f,
            "  Mincho decl_tgap: {} -> {}",
            self.before_mincho_decl_tgap_glyphs, self.after_mincho_decl_tgap_glyphs
        )?;
        writeln!(
            f,
            "  Mincho t_gaps:    {} -> {}",
            self.before_mincho_tgap_glyphs, self.after_mincho_tgap_glyphs
        )?;
        writeln!(
            f,
            "  Gothic zero_ctr:  {} -> {}",
            self.before_gothic_zero_ctr, self.after_gothic_zero_ctr
        )?;
        writeln!(
            f,
            "  Gothic loss>=2:   {} -> {}",
            self.before_gothic_ctr_loss_ge2, self.after_gothic_ctr_loss_ge2
        )?;
        writeln!(
            f,
            "  Gothic t_gaps:    {} -> {}",
            self.before_gothic_tgap_glyphs, self.after_gothic_tgap_glyphs
        )?;
        write!(
            f,
            "  Gothic over_dark: {} -> {}, invalid_path: {} -> {}",
            self.before_gothic_over_dark,
            self.after_gothic_over_dark,
            self.before_gothic_invalid_path,
            self.after_gothic_invalid_path
        )
    }
}

pub fn cross_style_repair_catalog(
    pack: &mut GjShowcasePack,
    font: &[u8],
    mut store: moji_kage_format::MemoryGlyphStore,
    phase: &str,
) -> Result<CrossStyleCatalogSummary, String> {
    use moji_kage_ai::{
        CrossStyleEval, TriageStatus, evaluate_cross_style, is_better_cross_style,
        polish_final_mincho_v2, reconstruct, repair_cross_style_junctions_and_counters,
    };
    use moji_kage_engine::FontStyle;
    use moji_kage_format::doc::{KageGlyph, expand_doc_glyph, parse_kage_doc};

    for (name, raw) in &pack.dependencies {
        store.insert(name, raw);
    }
    let parts = collect_representative_parts(pack, &store, 256);

    struct RowStat {
        eligible: bool,
        attempted: bool,
        changed: bool,
        before: CrossStyleEval,
        after: CrossStyleEval,
    }

    let results: Result<Vec<RowStat>, String> = pack
        .items
        .par_iter_mut()
        .map(|item| {
            let cp = crate::parse_codepoint(&item.provisional_codepoint_hex)?;
            let ref_f32_full = moji_glyph_io::rasterize_font_glyph_by_codepoint(
                font,
                cp,
                FontAlignMode::EmBox,
                128,
            )
            .map_err(|e| e.to_string())?;
            let ref_u8_full: Vec<u8> = ref_f32_full
                .iter()
                .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
                .collect();
            let mut ink_q4 = ref_f32_full;
            for pixel in &mut ink_q4 {
                *pixel = (*pixel * 15.0).round() / 15.0;
            }
            let target = moji_glyph_io::build_target_glyph(
                &item.figure_name,
                ink_q4,
                ScriptHint::Kanji,
                0.4,
                1,
                false,
            );
            let parse = |raw: &str| {
                let glyph = parse_kage_doc(raw).map_err(|e| e.to_string())?;
                let expanded = expand_doc_glyph(&glyph, &store, 16);
                if expanded.truncated_depth
                    || !expanded.missing_refs.is_empty()
                    || expanded.strokes.is_empty()
                {
                    return Err(format!("Incomplete definition for {}", item.figure_name));
                }
                Ok(glyph)
            };

            let orig_glyph = parse(&item.kage)?;
            let orig_eval = evaluate_cross_style(&target, Some(&ref_u8_full), &orig_glyph, &store);
            let eligible = matches!(
                item.reviewer_status.as_str(),
                "high_confidence" | "needs_review" | "ai_draft" | "abstain"
            );
            if !eligible || !orig_eval.needs_repair() {
                return Ok(RowStat {
                    eligible,
                    attempted: false,
                    changed: false,
                    before: orig_eval.clone(),
                    after: orig_eval,
                });
            }

            let (mut best_glyph, mut best_eval, _) = repair_cross_style_junctions_and_counters(
                &target,
                Some(&ref_u8_full),
                &orig_glyph,
                &store,
                6,
            );

            if best_eval.mincho.topology.errors() > 0
                && orig_eval.mincho.status != TriageStatus::HighConfidence
            {
                let try_fallback =
                    |candidate: KageGlyph,
                     best_glyph: &mut KageGlyph,
                     best_eval: &mut CrossStyleEval| {
                        let raw = candidate.to_kage_string();
                        let Ok(parsed_seed) = parse(&raw) else {
                            return;
                        };
                        let direct_ev =
                            evaluate_cross_style(&target, Some(&ref_u8_full), &parsed_seed, &store);
                        let (repaired_g, repaired_ev, _) =
                            repair_cross_style_junctions_and_counters(
                                &target,
                                Some(&ref_u8_full),
                                &parsed_seed,
                                &store,
                                6,
                            );
                        for (cg, cev) in [(parsed_seed, direct_ev), (repaired_g, repaired_ev)] {
                            let c_raw = cg.to_kage_string();
                            if c_raw == item.kage {
                                continue;
                            }
                            let comp_ok = orig_eval.mincho.component_count == 0
                                || cev.mincho.component_count > 0
                                || cev.mincho.topology != orig_eval.mincho.topology
                                || cev.mincho.status == TriageStatus::HighConfidence;
                            let gothic_ok = cev.is_complete
                                && cev.gothic_valid_path
                                && cev.gothic_ink <= 0.54f64.max(orig_eval.gothic_ink + 0.005)
                                && (orig_eval.gothic_counters_128 == 0
                                    || cev.gothic_counters_128 > 0)
                                && cev.gothic_ctr_loss() <= orig_eval.gothic_ctr_loss()
                                && cev.gothic_counters_128
                                    <= orig_eval
                                        .gothic_counters_128
                                        .max(orig_eval.ref_counters_128)
                                        + 1;
                            let mincho_ctr_ok =
                                orig_eval.mincho_counters_128 == 0 || cev.mincho_counters_128 > 0;
                            let not_demoted = !matches!(
                                (orig_eval.mincho.status, cev.mincho.status),
                                (
                                    TriageStatus::HighConfidence,
                                    TriageStatus::NeedsReview | TriageStatus::Abstain
                                ) | (TriageStatus::NeedsReview, TriageStatus::Abstain)
                            );
                            if comp_ok
                                && gothic_ok
                                && mincho_ctr_ok
                                && not_demoted
                                && improves(&orig_eval.mincho, &cev.mincho)
                                && is_better_cross_style(&cev, best_eval)
                            {
                                *best_glyph = cg;
                                *best_eval = cev;
                            }
                        }
                    };

                let (polished, _) =
                    polish_final_mincho_v2(&target, &best_glyph, &store, FontStyle::Mincho);
                try_fallback(polished, &mut best_glyph, &mut best_eval);
                let (reconstructed, _, _) = reconstruct(
                    &target,
                    &best_glyph,
                    &store,
                    FontStyle::Mincho,
                    &parts,
                    None,
                );
                try_fallback(reconstructed, &mut best_glyph, &mut best_eval);
            }

            let best_raw = best_glyph.to_kage_string();
            let mut changed = false;
            let mut final_eval = orig_eval.clone();
            if best_raw != item.kage {
                let promoted_hc = orig_eval.mincho.status != TriageStatus::HighConfidence
                    && best_eval.mincho.status == TriageStatus::HighConfidence;
                let tol = if promoted_hc {
                    if orig_eval.mincho.topology.errors() > 0 {
                        0.030
                    } else {
                        0.025
                    }
                } else if (orig_eval.gothic_zero_ctr() && !best_eval.gothic_zero_ctr())
                    || best_eval.mincho.topology.errors() < orig_eval.mincho.topology.errors()
                {
                    0.006
                } else if best_eval.gothic_ctr_loss() < orig_eval.gothic_ctr_loss() {
                    0.005
                } else {
                    0.001
                };
                if passes_256_iou_guard_with_tol(
                    &orig_glyph,
                    &best_glyph,
                    &store,
                    FontStyle::Mincho,
                    font,
                    cp,
                    tol,
                ) {
                    item.kage = best_raw;
                    item.quality = best_eval.mincho.clone();
                    item.reviewer_status = item.quality.status.as_str().into();
                    let src = item.source_reference.get_or_insert_with(String::new);
                    if !src.ends_with("+xfix") {
                        src.push_str("+xfix");
                    }
                    invalidate_render_fit(item);
                    final_eval = best_eval;
                    changed = true;
                }
            }

            Ok(RowStat {
                eligible,
                attempted: true,
                changed,
                before: orig_eval,
                after: final_eval,
            })
        })
        .collect();

    let results = results?;
    let mut visited = HashSet::new();
    let mut summary = CrossStyleCatalogSummary {
        total_items: pack.items.len(),
        ..Default::default()
    };
    let mut sum_before_iou = 0.0f64;
    let mut sum_after_iou = 0.0f64;

    for (item, row) in pack.items.iter().zip(results.iter()) {
        if row.eligible {
            summary.eligible_items += 1;
        }
        if row.attempted {
            summary.attempted_items += 1;
        }
        if row.changed {
            summary.changed_items += 1;
            collect_transitive_deps_into(
                &item.kage,
                &store,
                &mut pack.dependencies,
                &mut visited,
                0,
            );
        }

        let b = &row.before;
        let a = &row.after;
        sum_before_iou += f64::from(b.mincho.iou);
        sum_after_iou += f64::from(a.mincho.iou);
        if b.mincho.status == TriageStatus::HighConfidence {
            summary.before_high_confidence += 1;
        } else if b.mincho.status == TriageStatus::NeedsReview {
            summary.before_needs_review += 1;
        }
        if a.mincho.status == TriageStatus::HighConfidence {
            summary.after_high_confidence += 1;
        } else if a.mincho.status == TriageStatus::NeedsReview {
            summary.after_needs_review += 1;
        }
        if b.gothic_zero_ctr() {
            summary.before_gothic_zero_ctr += 1;
        }
        if a.gothic_zero_ctr() {
            summary.after_gothic_zero_ctr += 1;
        }
        if b.gothic_ctr_loss() >= 2 {
            summary.before_gothic_ctr_loss_ge2 += 1;
        }
        if a.gothic_ctr_loss() >= 2 {
            summary.after_gothic_ctr_loss_ge2 += 1;
        }
        if b.mincho_zero_ctr() {
            summary.before_mincho_zero_ctr += 1;
        }
        if a.mincho_zero_ctr() {
            summary.after_mincho_zero_ctr += 1;
        }
        if b.mincho.topology.errors() > 0 {
            summary.before_mincho_topo_err_glyphs += 1;
        }
        if a.mincho.topology.errors() > 0 {
            summary.after_mincho_topo_err_glyphs += 1;
        }
        if b.mincho_decl_tgaps > 0 {
            summary.before_mincho_decl_tgap_glyphs += 1;
        }
        if a.mincho_decl_tgaps > 0 {
            summary.after_mincho_decl_tgap_glyphs += 1;
        }
        if b.mincho_decl_tgaps + b.mincho_prox_tgaps > 0 {
            summary.before_mincho_tgap_glyphs += 1;
        }
        if a.mincho_decl_tgaps + a.mincho_prox_tgaps > 0 {
            summary.after_mincho_tgap_glyphs += 1;
        }
        if b.gothic_decl_tgaps + b.gothic_prox_tgaps > 0 {
            summary.before_gothic_tgap_glyphs += 1;
        }
        if a.gothic_decl_tgaps + a.gothic_prox_tgaps > 0 {
            summary.after_gothic_tgap_glyphs += 1;
        }
        if b.gothic_valid_path && b.gothic_ink > 0.55 {
            summary.before_gothic_over_dark += 1;
        }
        if a.gothic_valid_path && a.gothic_ink > 0.55 {
            summary.after_gothic_over_dark += 1;
        }
        if !b.gothic_valid_path {
            summary.before_gothic_invalid_path += 1;
        }
        if !a.gothic_valid_path {
            summary.after_gothic_invalid_path += 1;
        }
    }

    if summary.total_items > 0 {
        summary.before_mean_mincho_iou = sum_before_iou / summary.total_items as f64;
        summary.after_mean_mincho_iou = sum_after_iou / summary.total_items as f64;
    }

    pack.generated_phase = phase.to_string();
    Ok(summary)
}

pub(crate) fn collect_transitive_deps_into(
    kage: &str,
    store: &dyn GlyphStore,
    deps: &mut BTreeMap<String, String>,
    visited: &mut HashSet<String>,
    depth: usize,
) {
    if depth >= 16 {
        return;
    }
    let (parsed, _) = parse_kage_lossy(kage);
    for entry in parsed.entries {
        if let KageEntry::Component(c) = entry {
            if !visited.insert(c.name.clone()) {
                continue;
            }
            if let Some(def) = store.get(&c.name) {
                let def_str = def.to_string();
                collect_transitive_deps_into(&def_str, store, deps, visited, depth + 1);
                deps.insert(c.name, def_str);
            }
        }
    }
}

pub fn build_showcase_pack(
    drafts: &[SavedDraftRecord],
    missing_entries: &[GjAuditEntry],
    acgjm_ttf: Option<&[u8]>,
    store: &dyn GlyphStore,
    phase_label: &str,
    include_ref_png: bool,
    max_candidates: usize,
) -> GjShowcasePack {
    let missing_map: HashMap<&str, &GjAuditEntry> = missing_entries
        .iter()
        .map(|e| (e.figure_name.as_str(), e))
        .collect();

    let mut matched: Vec<(&SavedDraftRecord, &GjAuditEntry)> = drafts
        .iter()
        .filter_map(|rec| {
            let key = rec.figure_name.as_deref().unwrap_or(rec.id.as_str());
            missing_map.get(key).map(|entry| (rec, *entry))
        })
        .collect();
    matched.sort_by(|a, b| a.1.figure_name.cmp(&b.1.figure_name));

    let ttf_ref = if include_ref_png { acgjm_ttf } else { None };
    let mut dependencies = BTreeMap::new();
    let mut visited = HashSet::new();
    let mut items = Vec::with_capacity(matched.len());

    for (rec, entry) in matched {
        let ref_png_data_url = if let Some(ttf_bytes) = ttf_ref {
            let Ok(target) = extract_font_glyph_by_codepoint_opts(
                &entry.figure_name,
                ttf_bytes,
                entry.provisional_codepoint,
                FontAlignMode::EmBox,
                Some(entry.script_hint),
                false,
            ) else {
                continue;
            };
            encode_ink_to_png_data_url(&target.features_64.ink, 64, [34, 211, 238])
        } else {
            String::new()
        };

        let cands: Vec<DerivedCandidate> = rec
            .candidates
            .iter()
            .take(max_candidates)
            .cloned()
            .collect();
        collect_transitive_deps_into(&rec.kage, store, &mut dependencies, &mut visited, 0);
        for c in &cands {
            collect_transitive_deps_into(&c.kage, store, &mut dependencies, &mut visited, 0);
        }

        items.push(GjShowcaseItem {
            figure_name: entry.figure_name.clone(),
            glyphwiki_name: canonical_gj_glyphwiki_name(&entry.figure_name),
            provisional_codepoint_hex: entry.provisional_codepoint_hex.clone(),
            script_hint: entry.script_hint,
            curve_ratio: entry.curve_ratio,
            repertoire_pdf_page: entry.repertoire_pdf_page,
            encoding_pdf_page: entry.encoding_pdf_page,
            reviewer_status: rec.reviewer_status.clone(),
            kage: rec.kage.clone(),
            quality: rec.quality.clone(),
            source_reference: rec.source_reference.clone(),
            strategy: rec.strategy.clone(),
            candidates: cands,
            ref_png_data_url,
            render_fit: None,
        });
    }

    GjShowcasePack {
        generated_phase: phase_label.to_string(),
        total_missing_gj: missing_entries.len(),
        items,
        dependencies,
        evaluation: None,
        render_snapshot: None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_ai::TriageStatus;
    use moji_kage_format::MemoryGlyphStore;
    use ttf_parser::OutlineBuilder;

    struct CountOutlineOps(usize);
    impl OutlineBuilder for CountOutlineOps {
        fn move_to(&mut self, _: f32, _: f32) {
            self.0 += 1;
        }
        fn line_to(&mut self, _: f32, _: f32) {
            self.0 += 1;
        }
        fn quad_to(&mut self, _: f32, _: f32, _: f32, _: f32) {
            self.0 += 1;
        }
        fn curve_to(&mut self, _: f32, _: f32, _: f32, _: f32, _: f32, _: f32) {
            self.0 += 1;
        }
        fn close(&mut self) {
            self.0 += 1;
        }
    }

    fn dummy_quality() -> QualityReport {
        QualityReport {
            iou: 0.90,
            dice: 0.94,
            chamfer_kage: 0.12,
            max_missing_blob: 2,
            max_extra_blob: 2,
            cc_diff: 0,
            topology: Default::default(),
            landmarks: Default::default(),
            connectivity: Default::default(),
            stroke_count: 2,
            component_count: 1,
            tiny_stroke_count: 0,
            structural_score: 0.95,
            composite_score: 0.92,
            local_worst_tile_err: 0.0,
            local_worst_extra_px: 0,
            naturalness: Default::default(),
            status: TriageStatus::HighConfidence,
        }
    }

    #[test]
    fn new_draft_cannot_buy_a_broken_counter_or_flatten_components_with_higher_iou() {
        let base = dummy_quality();
        let mut other = base.clone();
        other.iou += 0.01;
        other.composite_score += 0.01;
        assert!(prefer_draft(&base, &other));
        other.topology.opened_counters = 1;
        assert!(!prefer_draft(&base, &other));
        other.topology.opened_counters = 0;
        other.status = TriageStatus::NeedsReview;
        assert!(!prefer_draft(&base, &other));
        other.status = TriageStatus::HighConfidence;
        other.component_count = 0;
        assert!(!prefer_draft(&base, &other));
        let mut broken = base;
        broken.topology.missing_marks = 1;
        assert!(prefer_draft(&broken, &other));
    }

    #[test]
    fn promoted_to_hc_accepts_minor_iou_tradeoff_over_broken_baseline() {
        let mut broken = dummy_quality();
        broken.iou = 0.89;
        broken.max_extra_blob = 32;
        broken.status = TriageStatus::NeedsReview;

        let mut clean = dummy_quality();
        clean.iou = 0.875;
        clean.chamfer_kage = 0.16;
        clean.component_count = 0;
        clean.status = TriageStatus::HighConfidence;
        assert!(improves(&broken, &clean));
        assert!(prefer_draft(&broken, &clean));

        // Still refuse demotion or giant IoU loss (>0.03)
        clean.iou = 0.84;
        assert!(!improves(&broken, &clean));
    }

    #[test]
    fn parse_provisional_codepoint_handles_u_plus_and_plane16() {
        assert_eq!(
            parse_provisional_codepoint("U+10030B"),
            char::from_u32(0x10030B)
        );
        assert_eq!(
            parse_provisional_codepoint("u+5b57"),
            char::from_u32(0x5B57)
        );
        assert_eq!(
            parse_provisional_codepoint("0x10030F"),
            char::from_u32(0x10030F)
        );
        assert_eq!(parse_provisional_codepoint(""), None);
        assert_eq!(parse_provisional_codepoint("U+D800"), None);
    }

    #[test]
    fn export_bundle_compiles_valid_mincho_v2_ttf_and_parses_with_ttf_parser() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:2:20:100:180:100");

        let rec_direct = SavedDraftRecord {
            id: "GJ000557".into(),
            figure_name: Some("GJ000557".into()),
            provisional_codepoint_hex: Some("U+10030B".into()),
            script_hint: ScriptHint::Kanji,
            kage: "1:0:2:20:60:180:60$1:32:7:100:25:100:180".into(),
            reviewer_status: "approved".into(),
            note: None,
            quality: dummy_quality(),
            source_reference: None,
            strategy: Some("whole_glyph_edit".into()),
            candidates: Vec::new(),
        };
        let rec_comp = SavedDraftRecord {
            id: "GJ000559".into(),
            figure_name: Some("GJ000559".into()),
            provisional_codepoint_hex: Some("U+10030F".into()),
            script_hint: ScriptHint::Kanji,
            kage: "99:0:0:20:20:180:180:u4e00$1:32:0:100:20:100:180".into(),
            reviewer_status: "approved".into(),
            note: None,
            quality: dummy_quality(),
            source_reference: None,
            strategy: Some("component_compose".into()),
            candidates: Vec::new(),
        };

        let drafts = vec![rec_direct.clone(), rec_comp.clone()];
        let bundle = crate::server::collect_export_bundle(&drafts, &store, "approved");
        assert_eq!(bundle.exported_count, 2);
        assert_eq!(bundle.dependency_count, 1);

        let mut by_gw = HashMap::new();
        by_gw.insert("jgj-000557".to_string(), &rec_direct);
        by_gw.insert("jgj-000559".to_string(), &rec_comp);

        let out_path = std::env::temp_dir().join("moji_phase4_test_mincho_v2.ttf");
        let _ = std::fs::remove_file(&out_path);
        let summary = build_bundle_ttf(&bundle, &by_gw, &store, None, &out_path).unwrap();
        assert_eq!(summary.compiled_glyphs, 2);
        assert_eq!(summary.skipped_glyphs, 0);
        assert!(summary.verified_by_ttf_parser);

        let bytes = std::fs::read(&out_path).unwrap();
        let face = ttf_parser::Face::parse(&bytes, 0).unwrap();
        for cp in [0x10030Bu32, 0x10030Fu32] {
            let ch = char::from_u32(cp).unwrap();
            let gid = face
                .glyph_index(ch)
                .expect("expected Plane-16 glyph in cmap");
            assert_ne!(gid.0, 0);
            let mut ops = CountOutlineOps(0);
            assert!(face.outline_glyph(gid, &mut ops).is_some());
            assert!(ops.0 > 0);
        }
        let _ = std::fs::remove_file(&out_path);
    }

    #[test]
    fn export_showcase_no_ref_png_and_zero_candidates_omits_blobs() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:2:20:100:180:100");
        let rec = SavedDraftRecord {
            id: "GJ000559".into(),
            figure_name: Some("GJ000559".into()),
            provisional_codepoint_hex: Some("U+10030F".into()),
            script_hint: ScriptHint::Kanji,
            kage: "99:0:0:20:20:180:180:u4e00".into(),
            reviewer_status: "high_confidence".into(),
            note: None,
            quality: dummy_quality(),
            source_reference: Some("u4e00".into()),
            strategy: Some("whole_glyph_edit".into()),
            candidates: vec![DerivedCandidate {
                strategy: moji_kage_ai::DerivationStrategy::WholeGlyphEdit,
                kage: "1:0:2:20:100:180:100".into(),
                source_reference: Some("u4e00".into()),
                quality: dummy_quality(),
            }],
        };
        let entry = GjAuditEntry {
            figure_name: "GJ000559".into(),
            glyphwiki_name: "jgj-000559".into(),
            provisional_codepoint: 0x10030F,
            provisional_codepoint_hex: "U+10030F".into(),
            repertoire_pdf_page: 574,
            encoding_pdf_page: 7,
            status: moji_glyph_io::GjGlyphStatus::MissingInGlyphWiki,
            script_hint: ScriptHint::Kanji,
            curve_ratio: 0.91,
            contour_count: 2,
            ink_ratio: 0.12,
            existing_kage: None,
        };
        let pack =
            build_showcase_pack(&[rec], &[entry], None, &store, "Phase 6B Catalog", false, 0);
        assert_eq!(pack.items.len(), 1);
        assert!(pack.items[0].ref_png_data_url.is_empty());
        assert!(pack.items[0].candidates.is_empty());
        assert_eq!(
            pack.dependencies.get("u4e00").map(String::as_str),
            Some("1:0:2:20:100:180:100")
        );
    }
}

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use clap::Args as ClapArgs;
use moji_glyph_io::{ScriptHint, TargetGlyph, build_target_glyph};
use moji_kage_ai::eval::fast_energy_64;
use moji_kage_ai::{
    DerivationStrategy, DerivedCandidate, QualityReport, TriageStatus,
    bunsen_production_style_params, canonicalize_if_acceptable, derive_clean_base_ref,
    derive_skeleton_candidates, effective_rank_score, evaluate_cross_style,
    evaluate_cross_style_with_params, evaluate_kage, evaluate_kage_with_params,
    gothic_acute_and_valid, gothic_acute_and_valid_with_params, polish_final_mincho_v2,
    reabsorb_base_components, repair_cross_style_junctions_and_counters,
    repair_stubborn_p0_with_repolish,
};
use moji_kage_engine::{FontStyle, GothicParams, MinchoParams, StyleParams, rasterize_doc_glyph};
use moji_kage_eval::raster::rasterize_kage_path;
use moji_kage_eval::ref_font::RefFont;
use moji_kage_format::doc::{KageEntry, expand_doc_glyph, parse_kage_doc, parse_kage_lossy};
use moji_kage_format::{GlyphStore, MemoryGlyphStore};
use rayon::prelude::*;
use serde_json::json;

use crate::kage_output::{GjShowcasePack, collect_transitive_deps_into};

#[derive(ClapArgs, Debug)]
pub struct Args {
    /// Path to gj-catalog.json.
    #[arg(long, default_value = "crates/moji-kage-editor/public/gj-catalog.json")]
    pub catalog: PathBuf,
    /// Optional path to gj-showcase.json to keep in exact sync.
    #[arg(long)]
    pub showcase: Option<PathBuf>,
    /// Path to acgjm reference font zip or TTF.
    #[arg(long)]
    pub acgjm: PathBuf,
    /// Path to GlyphWiki dump_newest_only.txt.
    #[arg(long)]
    pub glyphwiki_dump: PathBuf,
    /// Optional path to production Mincho preset JSON (defaults to embedded mincho-v10-bunsen).
    #[arg(long)]
    pub mincho_params: Option<PathBuf>,
    /// Optional path to production Gothic preset JSON (defaults to embedded gothic-v7-bunsen).
    #[arg(long)]
    pub gothic_params: Option<PathBuf>,
    /// Phase label to write to generated_phase when --write is set.
    #[arg(long, default_value = "GJ-2026-12-21.1")]
    pub phase: String,
    /// Optional comma-separated GJ figure_names for pilot runs (does not write unless --write).
    #[arg(long)]
    pub ids: Option<String>,
    /// Atomically write updated compact catalog (and showcase if specified).
    #[arg(long)]
    pub write: bool,
    /// Optional JSON output with before/after KAGE, metrics, and PNG data URLs for preview IDs.
    #[arg(long)]
    pub out_preview_json: Option<PathBuf>,
    /// Optional comma-separated GJ IDs to include in --out-preview-json (defaults to --ids or auto).
    #[arg(long)]
    pub preview_ids: Option<String>,
    /// Log per-candidate acceptance and rejection reasons to stderr.
    #[arg(long)]
    pub debug_rejects: bool,
    /// Skip purification passes on items already at P0 == 0 (still rescores all under 4-bit target).
    #[arg(long)]
    pub only_p0: bool,
    /// Run full Passes 1-3 on P0 > 0 and fast Pass 1 canonicalize polish on P0==0 items with P1 > 0 or gothic_acute > 0.
    #[arg(long)]
    pub p1_polish: bool,
    /// Skip purification passes on items already at HighConfidence (still rescores all under 4-bit target).
    #[arg(long)]
    pub only_needs_review: bool,
}

/// Matches the bounded expansion check in `moji-kage-editor/src/review_engine.rs`.
fn checked_worker_budget(
    raw: &str,
    store: &MemoryGlyphStore,
    depth: usize,
    budget: &mut usize,
) -> Option<moji_kage_format::doc::KageGlyph> {
    if depth > 10 {
        return None;
    }
    let glyph = parse_kage_doc(raw).ok()?;
    *budget = budget.checked_sub(glyph.entries.len())?;
    for entry in &glyph.entries {
        if let KageEntry::Component(c) = entry {
            checked_worker_budget(store.get(&c.name)?, store, depth + 1, budget)?;
        }
    }
    Some(glyph)
}

/// Exact inverse of `export_site.rs` -> `write_png_gray4` -> `image` 4-bit PNG decode -> `review_engine.rs`.
fn ref_ink_4bit_from_mask(ref_u8: &[u8]) -> Vec<f32> {
    ref_u8
        .iter()
        .map(|&ink| {
            let gray = 255u8 - ink;
            let q = ((u16::from(gray) * 15 + 127) / 255) as u8;
            let v = q * 17;
            (255 - v) as f32 / 255.0
        })
        .collect()
}

fn build_worker_parity_target(
    acgjm_ref: &RefFont,
    cp: u32,
) -> Result<(Vec<u8>, TargetGlyph), String> {
    let ch = char::from_u32(cp).ok_or_else(|| format!("invalid scalar U+{cp:X}"))?;
    let gid = acgjm_ref
        .glyph_id_by_char(ch)
        .ok_or_else(|| format!("U+{cp:X} missing from acgjm"))?;
    let ref_path = acgjm_ref
        .extract_kage_outline(gid)
        .map_err(|e| format!("extract outline U+{cp:X}: {e}"))?;
    let ref_u8 = rasterize_kage_path(&ref_path, 128);
    let ref_ink = ref_ink_4bit_from_mask(&ref_u8);
    let target = build_target_glyph("reference", ref_ink, ScriptHint::Kanji, 0.4, 1, false);
    Ok((ref_u8, target))
}

fn unicode_base_prefix(name: &str) -> Option<String> {
    let head = name.split('-').next().unwrap_or(name);
    let head = head.split('@').next().unwrap_or(head);
    if !head.starts_with('u') || head.starts_with("u2ff") {
        return None;
    }
    let hex = &head[1..];
    if (4..=5).contains(&hex.len()) && hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        Some(head.to_string())
    } else {
        None
    }
}

fn load_dump_with_prefixes(
    path: &Path,
) -> Result<(MemoryGlyphStore, HashMap<String, Vec<String>>), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    let mut store = MemoryGlyphStore::new();
    let mut prefixes: HashMap<String, Vec<String>> = HashMap::new();
    for line in text.lines() {
        let Some((name, rest)) = line.split_once('|') else {
            continue;
        };
        let Some((_, data)) = rest.split_once('|') else {
            continue;
        };
        let name = name.trim();
        let data = data.trim();
        if name.is_empty() || data.is_empty() || name == "name" || name.starts_with('-') {
            continue;
        }
        store.insert(name, data);
        if let Some(prefix) = unicode_base_prefix(name) {
            prefixes.entry(prefix).or_default().push(name.to_string());
        }
    }
    for v in prefixes.values_mut() {
        v.sort();
        v.dedup();
    }
    Ok((store, prefixes))
}

fn write_json_atomic(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let mut temp = path.as_os_str().to_owned();
    temp.push(".tmp");
    let mut file = File::create(&temp).map_err(|e| format!("create {:?}: {e}", temp))?;
    if let Err(e) = file.write_all(bytes).and_then(|_| fs::rename(&temp, path)) {
        let _ = fs::remove_file(&temp);
        return Err(format!("write {}: {e}", path.display()));
    }
    Ok(())
}

fn render_mask_png_data_url(kage: &str, store: &dyn GlyphStore, style: FontStyle) -> String {
    let (g, _) = parse_kage_lossy(kage);
    let mask = rasterize_doc_glyph(&g, store, StyleParams::for_style(style), 256);
    moji_glyph_io::encode_ink_to_png_data_url(&mask, 256, [0, 0, 0])
}

fn parse_strategy(raw: Option<&str>) -> DerivationStrategy {
    match raw {
        Some("component_compose") => DerivationStrategy::ComponentCompose,
        Some("skeleton_trace") => DerivationStrategy::SkeletonTrace,
        Some("neural_stroke") => DerivationStrategy::NeuralStroke,
        _ => DerivationStrategy::WholeGlyphEdit,
    }
}

fn with_suffix(base: Option<&str>, suffix: &str) -> String {
    let s = base.unwrap_or("");
    if s.ends_with(suffix) {
        s.to_string()
    } else {
        format!("{s}{suffix}")
    }
}

#[derive(Clone)]
struct EvaluatedCand {
    kage: String,
    strategy: String,
    source_reference: Option<String>,
    q: QualityReport,
    gothic_acute: usize,
    rank_score: f32,
}

fn cmp_evaluated_best_first(a: &EvaluatedCand, b: &EvaluatedCand) -> std::cmp::Ordering {
    let a_clean = a.q.naturalness.p0_count == 0;
    let b_clean = b.q.naturalness.p0_count == 0;
    b_clean
        .cmp(&a_clean)
        .then_with(|| a.q.naturalness.p0_count.cmp(&b.q.naturalness.p0_count))
        .then_with(|| {
            let ahc = a.q.status == TriageStatus::HighConfidence;
            let bhc = b.q.status == TriageStatus::HighConfidence;
            bhc.cmp(&ahc)
        })
        .then_with(|| a.q.topology.errors().cmp(&b.q.topology.errors()))
        .then_with(|| {
            let a_ex =
                a.q.max_extra_blob.saturating_sub(22) + a.q.max_missing_blob.saturating_sub(18);
            let b_ex =
                b.q.max_extra_blob.saturating_sub(22) + b.q.max_missing_blob.saturating_sub(18);
            a_ex.cmp(&b_ex)
        })
        .then_with(|| a.q.naturalness.p1_count.cmp(&b.q.naturalness.p1_count))
        .then_with(|| {
            let a0 = a.gothic_acute == 0;
            let b0 = b.gothic_acute == 0;
            b0.cmp(&a0).then_with(|| a.gothic_acute.cmp(&b.gothic_acute))
        })
        .then_with(|| b.rank_score.total_cmp(&a.rank_score))
}

struct ItemOutcome {
    index: usize,
    figure_name: String,
    changed: bool,
    old_kage: String,
    new_kage: String,
    old_src: Option<String>,
    new_src: Option<String>,
    new_strategy: Option<String>,
    old_q: QualityReport,
    new_q: QualityReport,
    old_b_iou: f32,
    new_b_iou: f32,
    old_ga: usize,
    new_ga: usize,
    new_gvalid: bool,
    new_b_ga: usize,
    new_b_gvalid: bool,
    ref_png_data_url: Option<String>,
}

fn load_preset_params<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T, String> {
    let raw = fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    if let Ok(v) = serde_json::from_str::<serde_json::Value>(&raw)
        && let Some(inner) = v.get("params")
    {
        return serde_json::from_value(inner.clone())
            .map_err(|e| format!("parse {} params: {e}", path.display()));
    }
    serde_json::from_str(&raw).map_err(|e| format!("parse {}: {e}", path.display()))
}

pub fn run(args: Args) -> Result<(), String> {
    let t0 = Instant::now();
    let mut bunsen_mincho = bunsen_production_style_params(FontStyle::Mincho);
    let mut bunsen_gothic = bunsen_production_style_params(FontStyle::Gothic);
    if let Some(p) = &args.mincho_params {
        let m: MinchoParams = load_preset_params(p)?;
        bunsen_mincho.mincho = m;
        bunsen_gothic.mincho = m;
    }
    if let Some(p) = &args.gothic_params {
        let g: GothicParams = load_preset_params(p)?;
        bunsen_mincho.gothic = g;
        bunsen_gothic.gothic = g;
    }

    let raw_cat = fs::read(&args.catalog)
        .map_err(|e| format!("read {}: {e}", args.catalog.display()))?;
    let mut pack: GjShowcasePack = serde_json::from_slice(&raw_cat)
        .map_err(|e| format!("parse {}: {e}", args.catalog.display()))?;

    let acgjm_ref = RefFont::load(&args.acgjm, "acgjm")
        .map_err(|e| format!("load acgjm {}: {e}", args.acgjm.display()))?;

    eprintln!(
        "Loading GlyphWiki dump {}...",
        args.glyphwiki_dump.display()
    );
    let (mut store, prefix_map) = load_dump_with_prefixes(&args.glyphwiki_dump)?;
    for (name, def) in &pack.dependencies {
        if store.get(name).is_none() {
            store.insert(name, def);
        }
    }
    eprintln!(
        "Loaded dump in {:.1}s ({} unicode prefixes). Processing catalog ({} items)...",
        t0.elapsed().as_secs_f64(),
        prefix_map.len(),
        pack.items.len()
    );

    let filter_ids: Option<HashSet<String>> = args.ids.as_ref().map(|csv| {
        csv.split(',')
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .collect()
    });
    let preview_id_set: Option<HashSet<String>> = args
        .preview_ids
        .as_ref()
        .or(args.ids.as_ref())
        .map(|csv| {
            csv.split(',')
                .map(|s| s.trim().to_string())
                .filter(|s| !s.is_empty())
                .collect()
        });

    let selected_indices: Vec<usize> = pack
        .items
        .iter()
        .enumerate()
        .filter(|(_, it)| {
            filter_ids
                .as_ref()
                .is_none_or(|set| set.contains(&it.figure_name))
        })
        .map(|(i, _)| i)
        .collect();

    let total_sel = selected_indices.len();
    let done_ctr = AtomicUsize::new(0);
    let proc_t0 = Instant::now();
    let params64 = StyleParams::for_style(FontStyle::Mincho);

    let outcomes: Vec<ItemOutcome> = selected_indices
        .par_iter()
        .filter_map(|&idx| {
            let item = &pack.items[idx];
            if item.reviewer_status == "approved" {
                let done = done_ctr.fetch_add(1, Ordering::Relaxed) + 1;
                if done.is_multiple_of(200) || done == total_sel {
                    eprintln!("  processed {done}/{total_sel}");
                }
                return None;
            }
            let cp = match crate::parse_codepoint(&item.provisional_codepoint_hex) {
                Ok(c) => c,
                Err(e) => {
                    eprintln!("warn: skip {} bad cp: {e}", item.figure_name);
                    return None;
                }
            };
            let (ref_u8_vec, target) = match build_worker_parity_target(&acgjm_ref, cp) {
                Ok(v) => v,
                Err(e) => {
                    eprintln!("warn: skip {} target failed: {e}", item.figure_name);
                    return None;
                }
            };
            let ref_u8: Option<Vec<u8>> = Some(ref_u8_vec);

            let style = FontStyle::Mincho;
            let orig_g = parse_kage_doc(&item.kage)
                .unwrap_or_else(|_| parse_kage_lossy(&item.kage).0);
            let orig_q = evaluate_kage(&target, &orig_g, &store, style);
            let (orig_ga, orig_gvalid) = gothic_acute_and_valid(&orig_g, &store);
            let orig_cs = evaluate_cross_style(&target, ref_u8.as_deref(), &orig_g, &store);
            let orig_b_q = evaluate_kage_with_params(&target, &orig_g, &store, bunsen_mincho);
            let (orig_b_ga, orig_b_gvalid) =
                gothic_acute_and_valid_with_params(&orig_g, &store, bunsen_gothic);
            let orig_b_cs = evaluate_cross_style_with_params(
                &target,
                ref_u8.as_deref(),
                &orig_g,
                &store,
                bunsen_mincho,
                bunsen_gothic,
            );
            let orig_strategy_str = item
                .strategy
                .clone()
                .unwrap_or_else(|| "whole_glyph_edit".to_string());
            let orig_cand = EvaluatedCand {
                kage: item.kage.clone(),
                strategy: orig_strategy_str.clone(),
                source_reference: item.source_reference.clone(),
                rank_score: effective_rank_score(&DerivedCandidate {
                    strategy: parse_strategy(item.strategy.as_deref()),
                    kage: item.kage.clone(),
                    source_reference: item.source_reference.clone(),
                    quality: orig_q.clone(),
                }),
                q: orig_q.clone(),
                gothic_acute: orig_ga,
            };

            let mut pool: Vec<EvaluatedCand> = Vec::new();
            let mut seen_kage: HashSet<String> = HashSet::new();
            seen_kage.insert(item.kage.clone());

            let dbg = args.debug_rejects;
            let fig_name = item.figure_name.as_str();
            let try_push = |pool: &mut Vec<EvaluatedCand>,
                            seen_kage: &mut HashSet<String>,
                            mut kage: String,
                            strategy: String,
                            mut src: Option<String>| {
                if kage.trim().is_empty() || !seen_kage.insert(kage.clone()) {
                    if dbg {
                        eprintln!("[dbg] {fig_name} src={} -> SKIP(empty/dup)", src.as_deref().unwrap_or(""));
                    }
                    return;
                }
                let Some(mut g) = checked_worker_budget(&kage, &store, 0, &mut 128) else {
                    if dbg {
                        eprintln!("[dbg] {fig_name} src={} -> REJECT(worker_budget)", src.as_deref().unwrap_or(""));
                    }
                    return;
                };
                let expanded = expand_doc_glyph(&g, &store, 16);
                if expanded.truncated_depth
                    || !expanded.missing_refs.is_empty()
                    || expanded.strokes.is_empty()
                {
                    if dbg {
                        eprintln!(
                            "[dbg] {fig_name} src={} -> REJECT(expand trunc={} missing={:?} strokes={})",
                            src.as_deref().unwrap_or(""),
                            expanded.truncated_depth,
                            expanded.missing_refs,
                            expanded.strokes.len()
                        );
                    }
                    return;
                }
                let mut q = evaluate_kage(&target, &g, &store, style);
                let (mut ga, mut gvalid) = gothic_acute_and_valid(&g, &store);
                let mut cs = evaluate_cross_style(&target, ref_u8.as_deref(), &g, &store);

                // If a P0-improved candidate is blocked solely by a hairline Gothic counter collapse,
                // try one bounded cross-style seal pass before rejecting.
                if q.naturalness.p0_count < orig_q.naturalness.p0_count
                    && gvalid
                    && cs.is_complete
                    && cs.gothic_valid_path
                    && !orig_cs.gothic_zero_ctr()
                    && cs.gothic_zero_ctr()
                {
                    let (sealed_g, _, _) = repair_cross_style_junctions_and_counters(
                        &target,
                        ref_u8.as_deref(),
                        &g,
                        &store,
                        2,
                    );
                    let sealed_kage = sealed_g.to_kage_string();
                    if sealed_kage != kage
                        && let Some(sg) = checked_worker_budget(&sealed_kage, &store, 0, &mut 128)
                    {
                        let sq = evaluate_kage(&target, &sg, &store, style);
                        let (sga, sgvalid) = gothic_acute_and_valid(&sg, &store);
                        let scs = evaluate_cross_style(&target, ref_u8.as_deref(), &sg, &store);
                        if sq.naturalness.p0_count <= q.naturalness.p0_count
                            && sgvalid
                            && scs.is_complete
                            && scs.gothic_valid_path
                            && !scs.gothic_zero_ctr()
                            && seen_kage.insert(sealed_kage.clone())
                        {
                            kage = sealed_kage;
                            g = sg;
                            q = sq;
                            ga = sga;
                            gvalid = sgvalid;
                            cs = scs;
                            src = Some(with_suffix(src.as_deref(), "+xseal"));
                        }
                    }
                }
                let _ = &g;
                let src_lbl = src.as_deref().unwrap_or("");
                if !gvalid
                    || !cs.is_complete
                    || !cs.gothic_valid_path
                    || (!orig_cs.gothic_zero_ctr() && cs.gothic_zero_ctr())
                {
                    if dbg {
                        eprintln!(
                            "[dbg] {fig_name} src={src_lbl} c={} iou={:.3}/{:.3} p0={}/{} {:?} topo={}/{} -> REJECT(gothic gvalid={} cs_comp={} cs_gv={} gzero={}/{})",
                            q.component_count,
                            q.iou,
                            orig_q.iou,
                            q.naturalness.p0_count,
                            orig_q.naturalness.p0_count,
                            q.status,
                            q.topology.errors(),
                            orig_q.topology.errors(),
                            gvalid,
                            cs.is_complete,
                            cs.gothic_valid_path,
                            cs.gothic_zero_ctr(),
                            orig_cs.gothic_zero_ctr(),
                        );
                    }
                    return;
                }
                let (b_ga, b_gvalid) =
                    gothic_acute_and_valid_with_params(&g, &store, bunsen_gothic);
                let b_cs = evaluate_cross_style_with_params(
                    &target,
                    ref_u8.as_deref(),
                    &g,
                    &store,
                    bunsen_mincho,
                    bunsen_gothic,
                );
                if !b_gvalid
                    || !b_cs.gothic_valid_path
                    || (!orig_b_cs.gothic_zero_ctr() && b_cs.gothic_zero_ctr())
                    || (b_ga > orig_b_ga && b_ga > 0)
                {
                    if dbg {
                        eprintln!(
                            "[dbg] {fig_name} src={src_lbl} -> REJECT(bunsen b_gvalid={} b_ga={}/{} b_gv={} b_gzero={}/{})",
                            b_gvalid,
                            b_ga,
                            orig_b_ga,
                            b_cs.gothic_valid_path,
                            b_cs.gothic_zero_ctr(),
                            orig_b_cs.gothic_zero_ctr(),
                        );
                    }
                    return;
                }
                let topo_ok = q.topology.errors() <= orig_q.topology.errors()
                    || (orig_q.naturalness.p0_count > 0
                        && q.naturalness.p0_count == 0
                        && q.topology.errors() == 0);
                if !topo_ok {
                    if dbg {
                        eprintln!(
                            "[dbg] {fig_name} src={src_lbl} c={} iou={:.3}/{:.3} p0={}/{} {:?} topo={}/{} -> REJECT(topo)",
                            q.component_count,
                            q.iou,
                            orig_q.iou,
                            q.naturalness.p0_count,
                            orig_q.naturalness.p0_count,
                            q.status,
                            q.topology.errors(),
                            orig_q.topology.errors(),
                        );
                    }
                    return;
                }
                let min_iou_abs = if orig_q.iou < 0.72 {
                    orig_q.iou - 0.01
                } else {
                    0.72
                };
                if q.iou < min_iou_abs {
                    if dbg {
                        eprintln!(
                            "[dbg] {fig_name} src={src_lbl} c={} iou={:.3}/{:.3} p0={}/{} {:?} -> REJECT(min_iou_abs={:.3})",
                            q.component_count,
                            q.iou,
                            orig_q.iou,
                            q.naturalness.p0_count,
                            orig_q.naturalness.p0_count,
                            q.status,
                            min_iou_abs,
                        );
                    }
                    return;
                }

                let p0_drop = q.naturalness.p0_count < orig_q.naturalness.p0_count;
                let comp_recover_hc = orig_q.component_count == 0
                    && q.component_count > 0
                    && q.naturalness.p0_count == 0
                    && q.status == TriageStatus::HighConfidence
                    && q.iou >= 0.80;
                let comp_recover = orig_q.component_count == 0
                    && q.component_count > 0
                    && q.naturalness.p0_count == 0;
                let massive_p0_hc = orig_q.naturalness.p0_count >= 5
                    && q.naturalness.p0_count == 0
                    && q.status == TriageStatus::HighConfidence
                    && q.iou >= 0.78;
                let no_demotion = !matches!(
                    (orig_q.status, q.status),
                    (
                        TriageStatus::HighConfidence,
                        TriageStatus::NeedsReview | TriageStatus::Abstain
                    ) | (TriageStatus::NeedsReview, TriageStatus::Abstain)
                );
                let hc_promo = orig_q.status != TriageStatus::HighConfidence
                    && q.status == TriageStatus::HighConfidence
                    && q.naturalness.p0_count <= orig_q.naturalness.p0_count
                    && (q.iou + 0.020 >= orig_q.iou
                        || (q.iou >= 0.82 && q.iou + 0.040 >= orig_q.iou));
                let cand_excess =
                    q.max_extra_blob.saturating_sub(22) + q.max_missing_blob.saturating_sub(18);
                let orig_excess = orig_q.max_extra_blob.saturating_sub(22)
                    + orig_q.max_missing_blob.saturating_sub(18);
                let nr_blob_or_tile_gain = orig_q.status != TriageStatus::HighConfidence
                    && q.naturalness.p0_count <= orig_q.naturalness.p0_count
                    && no_demotion
                    && ((cand_excess + 2 <= orig_excess && q.iou + 0.008 >= orig_q.iou)
                        || (orig_q.local_worst_tile_err > 0.42
                            && q.local_worst_tile_err + 0.025 <= orig_q.local_worst_tile_err
                            && q.iou + 0.008 >= orig_q.iou)
                        || (orig_q.iou < 0.78 && q.iou >= orig_q.iou + 0.005));
                let accepted = if massive_p0_hc {
                    q.iou + 0.075 >= orig_q.iou
                } else if comp_recover_hc {
                    q.iou + 0.055 >= orig_q.iou
                } else if hc_promo {
                    true
                } else if p0_drop {
                    let slack = if q.naturalness.p0_count == 0
                        || orig_q.naturalness.p0_count.saturating_sub(q.naturalness.p0_count) >= 3
                    {
                        0.055
                    } else {
                        0.030
                    };
                    q.iou + slack >= orig_q.iou
                } else if comp_recover {
                    let slack = if q.status == TriageStatus::HighConfidence {
                        0.050
                    } else {
                        0.030
                    };
                    q.iou + slack >= orig_q.iou
                } else if nr_blob_or_tile_gain {
                    true
                } else if q.naturalness.p0_count == orig_q.naturalness.p0_count && no_demotion {
                    let comp_same_p0 = orig_q.component_count == 0
                        && q.component_count > 0
                        && q.iou + 0.015 >= orig_q.iou;
                    let p1_dropped = orig_q
                        .naturalness
                        .p1_count
                        .saturating_sub(q.naturalness.p1_count);
                    let p1_drop = p1_dropped > 0;
                    let ga_drop = ga < orig_ga;
                    let p1_slack = if q.iou >= 0.80 {
                        0.012 + 0.005 * p1_dropped.saturating_sub(1).min(3) as f32
                    } else {
                        0.012
                    };
                    let polish_gain = (p1_drop || ga_drop)
                        && q.naturalness.p1_count <= orig_q.naturalness.p1_count
                        && ga <= orig_ga
                        && q.iou + p1_slack >= orig_q.iou;
                    let metric_gain = (ga < orig_ga || q.composite_score > orig_q.composite_score)
                        && q.iou + 0.005 >= orig_q.iou;
                    comp_same_p0 || polish_gain || metric_gain
                } else {
                    false
                };
                if !accepted {
                    if dbg {
                        eprintln!(
                            "[dbg] {fig_name} src={src_lbl} c={} iou={:.3}/{:.3} p0={}/{} {:?} ga={}/{} score={:.3}/{:.3} nat={:?} -> REJECT(accepted=false)",
                            q.component_count,
                            q.iou,
                            orig_q.iou,
                            q.naturalness.p0_count,
                            orig_q.naturalness.p0_count,
                            q.status,
                            ga,
                            orig_ga,
                            q.composite_score,
                            orig_q.composite_score,
                            q.naturalness,
                        );
                    }
                    return;
                }

                let mut rank_score = effective_rank_score(&DerivedCandidate {
                    strategy: parse_strategy(Some(strategy.as_str())),
                    kage: kage.clone(),
                    source_reference: src.clone(),
                    quality: q.clone(),
                });
                if comp_recover_hc {
                    rank_score += 0.030;
                } else if comp_recover {
                    rank_score += 0.020;
                }
                if dbg {
                    eprintln!(
                        "[dbg] {fig_name} src={src_lbl} c={} iou={:.3}/{:.3} p0={}/{} {:?} topo={}/{} ga={}/{} rank={:.4} -> ACCEPTED",
                        q.component_count,
                        q.iou,
                        orig_q.iou,
                        q.naturalness.p0_count,
                        orig_q.naturalness.p0_count,
                        q.status,
                        q.topology.errors(),
                        orig_q.topology.errors(),
                        ga,
                        orig_ga,
                        rank_score,
                    );
                }
                pool.push(EvaluatedCand {
                    kage,
                    strategy,
                    source_reference: src,
                    q,
                    gothic_acute: ga,
                    rank_score,
                });
            };

            let best_state = |pool: &[EvaluatedCand]| -> (usize, TriageStatus, usize) {
                if let Some(b) = pool
                    .iter()
                    .chain(std::iter::once(&orig_cand))
                    .min_by(|a, b| cmp_evaluated_best_first(a, b))
                {
                    (b.q.naturalness.p0_count, b.q.status, b.q.component_count)
                } else {
                    (
                        orig_q.naturalness.p0_count,
                        orig_q.status,
                        orig_q.component_count,
                    )
                }
            };

            let skip_all = (args.only_p0 && orig_q.naturalness.p0_count == 0)
                || (args.only_needs_review && orig_q.status == TriageStatus::HighConfidence)
                || (args.p1_polish
                    && orig_q.naturalness.p0_count == 0
                    && orig_q.naturalness.p1_count == 0
                    && orig_ga == 0);
            let fast_p1_only = args.p1_polish && orig_q.naturalness.p0_count == 0;
            if !skip_all {
            // Pass 1: Fast purify of current catalog draft (skip expensive v2pol if cur_c1 is already clean HC or fast_p1_only).
            let (cur_c1, cur_c1_q) = canonicalize_if_acceptable(&target, &orig_g, &store, style);
            let cur_c1_kage = cur_c1.to_kage_string();
            try_push(
                &mut pool,
                &mut seen_kage,
                cur_c1_kage.clone(),
                orig_strategy_str.clone(),
                Some(with_suffix(item.source_reference.as_deref(), "+purify")),
            );
            if !fast_p1_only
                && (cur_c1_q.naturalness.p0_count > 0
                    || cur_c1_q.status != TriageStatus::HighConfidence
                    || cur_c1_q.iou + 0.015 < orig_q.iou)
            {
                let (cur_pol, _) = polish_final_mincho_v2(&target, &cur_c1, &store, style);
                if orig_q.status != TriageStatus::HighConfidence {
                    try_push(
                        &mut pool,
                        &mut seen_kage,
                        cur_pol.to_kage_string(),
                        orig_strategy_str.clone(),
                        Some(with_suffix(item.source_reference.as_deref(), "+purify")),
                    );
                }
                let (cur_c2, _) = canonicalize_if_acceptable(&target, &cur_pol, &store, style);
                try_push(
                    &mut pool,
                    &mut seen_kage,
                    cur_c2.to_kage_string(),
                    orig_strategy_str.clone(),
                    Some(with_suffix(item.source_reference.as_deref(), "+purify")),
                );
                if cur_c1_kage != item.kage && orig_q.naturalness.p0_count == 0 {
                    let (orig_pol, _) = polish_final_mincho_v2(&target, &orig_g, &store, style);
                    try_push(
                        &mut pool,
                        &mut seen_kage,
                        orig_pol.to_kage_string(),
                        orig_strategy_str.clone(),
                        Some(with_suffix(item.source_reference.as_deref(), "+purify")),
                    );
                }
            }
            if !fast_p1_only && orig_q.naturalness.p0_count > 0 && best_state(&pool).0 > 0 {
                let seed_kage = pool
                    .iter()
                    .chain(std::iter::once(&orig_cand))
                    .min_by(|a, b| cmp_evaluated_best_first(a, b))
                    .map(|c| c.kage.clone())
                    .unwrap_or_else(|| item.kage.clone());
                let (seed_g, _) = parse_kage_lossy(&seed_kage);
                if let Some((repaired_g, _)) =
                    repair_stubborn_p0_with_repolish(&target, &seed_g, &store, style)
                {
                    try_push(
                        &mut pool,
                        &mut seen_kage,
                        repaired_g.to_kage_string(),
                        orig_strategy_str.clone(),
                        Some(with_suffix(item.source_reference.as_deref(), "+p0clean")),
                    );
                }
            }

            if !fast_p1_only {
            // Pass 2: Fast component re-absorption on flat or still-P0/non-HC GW-backed glyphs.
            let (bp0, bstatus, bcomps) = best_state(&pool);
            let need_base_recovery = bcomps == 0 || bp0 > 0 || bstatus != TriageStatus::HighConfidence;
            if need_base_recovery
                && let Some(base_ref) = item
                    .source_reference
                    .as_deref()
                    .and_then(|s| s.split('+').next())
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                && let Some(base_def) = store.get(base_ref)
            {
                let (base_glyph, _) = parse_kage_lossy(base_def);
                let best_kage_so_far = pool
                    .iter()
                    .chain(std::iter::once(&orig_cand))
                    .min_by(|a, b| cmp_evaluated_best_first(a, b))
                    .map(|c| c.kage.clone())
                    .unwrap_or_else(|| item.kage.clone());
                let (best_glyph_so_far, _) = parse_kage_lossy(&best_kage_so_far);

                // Fast ~40ms component re-absorption: recover matching 99: parts while keeping differing strokes.
                if let Some(cand) = reabsorb_base_components(
                    &target,
                    &best_glyph_so_far,
                    base_ref,
                    &base_glyph,
                    &store,
                    style,
                ) {
                    try_push(
                        &mut pool,
                        &mut seen_kage,
                        cand.kage,
                        cand.strategy.as_str().to_string(),
                        cand.source_reference,
                    );
                } else if dbg {
                    eprintln!(
                        "[dbg] {fig_name} base_ref={base_ref} base_has_99={} -> reabsorb_base_components returned None",
                        base_def.contains("99:")
                    );
                }

                // Only if still flat, P0 > 0, or non-HC: try fast box-only derive_clean_base_ref.
                let (bp0_after, bstatus_after, bcomps_after) = best_state(&pool);
                if bcomps_after == 0 || bp0_after > 0 || bstatus_after != TriageStatus::HighConfidence {
                    let mut refs_to_try = vec![(base_ref.to_string(), base_glyph.clone())];
                    let base_has_comp = base_def.contains("99:");
                    let base_mask64 = rasterize_doc_glyph(&base_glyph, &store, params64, 64);
                    let base_e = fast_energy_64(&target.features_64, &base_mask64);

                    if (!base_has_comp || base_e > 0.22)
                        && let Some(prefix) = unicode_base_prefix(base_ref)
                        && let Some(siblings) = prefix_map.get(&prefix)
                    {
                        let mut best_sib: Option<(f32, String, moji_kage_format::doc::KageGlyph)> =
                            None;
                        for sib_name in siblings.iter().take(24) {
                            if sib_name == base_ref {
                                continue;
                            }
                            if let Some(def) = store.get(sib_name) {
                                let (sg, _) = parse_kage_lossy(def);
                                let sm = rasterize_doc_glyph(&sg, &store, params64, 64);
                                let e = fast_energy_64(&target.features_64, &sm);
                                if e + 0.01 < base_e
                                    && best_sib.as_ref().is_none_or(|b| e < b.0)
                                {
                                    best_sib = Some((e, sib_name.clone(), sg));
                                }
                            }
                        }
                        if let Some((_, name, sg)) = best_sib {
                            refs_to_try.push((name, sg));
                        }
                    }

                    for (rname, rg) in &refs_to_try {
                        if let Some(cand) = derive_clean_base_ref(&target, rname, rg, &store, style)
                        {
                            try_push(
                                &mut pool,
                                &mut seen_kage,
                                cand.kage,
                                cand.strategy.as_str().to_string(),
                                cand.source_reference,
                            );
                        }
                    }
                }
            }

            // Pass 3: Fresh skeleton trace for skeleton_trace items or low-IoU (< 0.78) non-HC glyphs.
            let best_iou_f = pool
                .iter()
                .chain(std::iter::once(&orig_cand))
                .min_by(|a, b| cmp_evaluated_best_first(a, b))
                .map(|c| c.q.iou)
                .unwrap_or(orig_q.iou);
            let (bp0_f, bstatus_f, _) = best_state(&pool);
            let need_low_iou_trace = bstatus_f != TriageStatus::HighConfidence && best_iou_f < 0.78;
            let need_sk_trace = item.strategy.as_deref() == Some("skeleton_trace")
                && (bp0_f > 0 || bstatus_f != TriageStatus::HighConfidence);
            if need_sk_trace || need_low_iou_trace {
                let mut trace_targets = vec![target.clone()];
                if need_low_iou_trace && orig_q.component_count == 0 {
                    trace_targets.push(build_target_glyph(
                        "reference",
                        target.features_128.ink.clone(),
                        ScriptHint::Kana,
                        0.4,
                        1,
                        false,
                    ));
                }
                for trace_t in &trace_targets {
                    let sk_cands = derive_skeleton_candidates(trace_t, &store, style);
                    if let Some((src, kage, _)) = sk_cands.into_iter().next() {
                        let (sk_g, _) = parse_kage_lossy(&kage);
                        try_push(
                            &mut pool,
                            &mut seen_kage,
                            kage,
                            "skeleton_trace".to_string(),
                            Some(src.clone()),
                        );
                        let (sk_pol, _) = polish_final_mincho_v2(&target, &sk_g, &store, style);
                        let (sk_c, _) = canonicalize_if_acceptable(&target, &sk_pol, &store, style);
                        try_push(
                            &mut pool,
                            &mut seen_kage,
                            sk_c.to_kage_string(),
                            "skeleton_trace".to_string(),
                            Some(format!("{src}+v2pol")),
                        );
                    }
                }
            }
            }
            }

            pool.push(orig_cand);
            pool.sort_by(cmp_evaluated_best_first);
            let winner = pool.into_iter().next().unwrap();
            let changed = winner.kage != item.kage;
            let need_preview = preview_id_set
                .as_ref()
                .is_some_and(|s| s.contains(&item.figure_name));
            let ref_png_data_url = if need_preview {
                Some(moji_glyph_io::encode_ink_to_png_data_url(
                    &target.features_128.ink,
                    128,
                    [0, 0, 0],
                ))
            } else {
                None
            };
            let (new_gvalid, new_b_iou, new_b_ga, new_b_gvalid) = if changed {
                let (wg, _) = parse_kage_lossy(&winner.kage);
                let bq = evaluate_kage_with_params(&target, &wg, &store, bunsen_mincho);
                let (bga, bgv) = gothic_acute_and_valid_with_params(&wg, &store, bunsen_gothic);
                (gothic_acute_and_valid(&wg, &store).1, bq.iou, bga, bgv)
            } else {
                (orig_gvalid, orig_b_q.iou, orig_b_ga, orig_b_gvalid)
            };

            let done = done_ctr.fetch_add(1, Ordering::Relaxed) + 1;
            if done.is_multiple_of(100) || done == total_sel {
                let elapsed = proc_t0.elapsed().as_secs_f64();
                let rate = done as f64 / elapsed.max(1e-3);
                let eta = (total_sel.saturating_sub(done) as f64) / rate.max(1e-3);
                eprintln!(
                    "  purified {done}/{total_sel} ({rate:.1}/s, ETA {:.0}s)",
                    eta
                );
            }

            Some(ItemOutcome {
                index: idx,
                figure_name: item.figure_name.clone(),
                changed,
                old_kage: item.kage.clone(),
                new_kage: winner.kage,
                old_src: item.source_reference.clone(),
                new_src: winner.source_reference,
                new_strategy: Some(winner.strategy),
                old_q: orig_q,
                new_q: winner.q,
                old_b_iou: orig_b_q.iou,
                new_b_iou,
                old_ga: orig_ga,
                new_ga: winner.gothic_acute,
                new_gvalid,
                new_b_ga,
                new_b_gvalid,
                ref_png_data_url,
            })
        })
        .collect();

    // Summarize before/after
    let n = outcomes.len();
    let mut changed_n = 0usize;
    let mut b_p0_glyphs = 0usize;
    let mut a_p0_glyphs = 0usize;
    let mut b_p0_sum = 0usize;
    let mut a_p0_sum = 0usize;
    let mut b_p1_sum = 0usize;
    let mut a_p1_sum = 0usize;
    let mut b_clean = 0usize;
    let mut a_clean = 0usize;
    let mut b_hc = 0usize;
    let mut a_hc = 0usize;
    let mut b_nr = 0usize;
    let mut a_nr = 0usize;
    let mut b_99 = 0usize;
    let mut a_99 = 0usize;
    let mut b_ga_glyphs = 0usize;
    let mut a_ga_glyphs = 0usize;
    let mut a_ginvalid = 0usize;
    let mut a_b_ga_glyphs = 0usize;
    let mut a_b_ginvalid = 0usize;
    let mut b_iou_sum = 0.0f64;
    let mut a_iou_sum = 0.0f64;
    let mut b_biou_sum = 0.0f64;
    let mut a_biou_sum = 0.0f64;
    let mut b_topo_err = 0usize;
    let mut a_topo_err = 0usize;

    for o in &outcomes {
        if o.changed {
            changed_n += 1;
        }
        if o.old_q.naturalness.p0_count > 0 {
            b_p0_glyphs += 1;
        }
        if o.new_q.naturalness.p0_count > 0 {
            a_p0_glyphs += 1;
        }
        b_p0_sum += o.old_q.naturalness.p0_count;
        a_p0_sum += o.new_q.naturalness.p0_count;
        b_p1_sum += o.old_q.naturalness.p1_count;
        a_p1_sum += o.new_q.naturalness.p1_count;
        if o.old_q.naturalness.p0_count == 0 && o.old_q.naturalness.p1_count == 0 {
            b_clean += 1;
        }
        if o.new_q.naturalness.p0_count == 0 && o.new_q.naturalness.p1_count == 0 {
            a_clean += 1;
        }
        if o.old_q.status == TriageStatus::HighConfidence {
            b_hc += 1;
        } else {
            b_nr += 1;
        }
        if o.new_q.status == TriageStatus::HighConfidence {
            a_hc += 1;
        } else {
            a_nr += 1;
        }
        if o.old_q.component_count > 0 {
            b_99 += 1;
        }
        if o.new_q.component_count > 0 {
            a_99 += 1;
        }
        if o.old_ga > 0 {
            b_ga_glyphs += 1;
        }
        if o.new_ga > 0 {
            a_ga_glyphs += 1;
        }
        if !o.new_gvalid {
            a_ginvalid += 1;
        }
        if o.new_b_ga > 0 {
            a_b_ga_glyphs += 1;
        }
        if !o.new_b_gvalid {
            a_b_ginvalid += 1;
        }
        if o.old_q.topology.errors() > 0 {
            b_topo_err += 1;
        }
        if o.new_q.topology.errors() > 0 {
            a_topo_err += 1;
        }
        b_iou_sum += f64::from(o.old_q.iou);
        a_iou_sum += f64::from(o.new_q.iou);
        b_biou_sum += f64::from(o.old_b_iou);
        a_biou_sum += f64::from(o.new_b_iou);
    }

    if n <= 30 {
        println!(
            "{:<10} | {:>11} | {:>7} | {:>7} | {:>5} | {:>5} | Status / Source",
            "GJ", "IoU B->A", "P0 B->A", "GA B->A", "99 B", "99 A"
        );
        println!("{}", "-".repeat(100));
        for o in &outcomes {
            println!(
                "{:<10} | {:.3}->{:.3} | {:>2}->{:<2}   | {:>2}->{:<2}   | {:>5} | {:>5} | {:?}->{:?} {}",
                o.figure_name,
                o.old_q.iou,
                o.new_q.iou,
                o.old_q.naturalness.p0_count,
                o.new_q.naturalness.p0_count,
                o.old_ga,
                o.new_ga,
                o.old_q.component_count,
                o.new_q.component_count,
                o.old_q.status,
                o.new_q.status,
                o.new_src.as_deref().unwrap_or("")
            );
        }
        println!("{}", "-".repeat(100));
    }

    let denom = n.max(1) as f64;
    let summary = json!({
        "processed": n,
        "changed": changed_n,
        "p0_glyphs_before": b_p0_glyphs,
        "p0_glyphs_after": a_p0_glyphs,
        "p0_rate_before": b_p0_glyphs as f64 / denom,
        "p0_rate_after": a_p0_glyphs as f64 / denom,
        "p0_total_before": b_p0_sum,
        "p0_total_after": a_p0_sum,
        "p1_total_before": b_p1_sum,
        "p1_total_after": a_p1_sum,
        "clean_glyphs_before": b_clean,
        "clean_glyphs_after": a_clean,
        "high_confidence_before": b_hc,
        "high_confidence_after": a_hc,
        "needs_review_before": b_nr,
        "needs_review_after": a_nr,
        "has_99_before": b_99,
        "has_99_after": a_99,
        "has_99_rate_before": b_99 as f64 / denom,
        "has_99_rate_after": a_99 as f64 / denom,
        "gothic_acute_glyphs_before": b_ga_glyphs,
        "gothic_acute_glyphs_after": a_ga_glyphs,
        "gothic_invalid_after": a_ginvalid,
        "bunsen_gothic_acute_after": a_b_ga_glyphs,
        "bunsen_gothic_invalid_after": a_b_ginvalid,
        "topo_err_glyphs_before": b_topo_err,
        "topo_err_glyphs_after": a_topo_err,
        "mean_iou_before": b_iou_sum / denom,
        "mean_iou_after": a_iou_sum / denom,
        "bunsen_mean_iou_before": b_biou_sum / denom,
        "bunsen_mean_iou_after": a_biou_sum / denom,
        "elapsed_secs": t0.elapsed().as_secs_f64(),
    });
    println!("{}", serde_json::to_string_pretty(&summary).unwrap());

    // Build optional preview JSON (with auto-picked recovered 99: and remaining P0/NeedsReview samples when preview_ids not set)
    if let Some(preview_path) = &args.out_preview_json {
        let mut chosen: Vec<&ItemOutcome> = Vec::new();
        let mut seen_fig: HashSet<&str> = HashSet::new();

        if let Some(pset) = &preview_id_set {
            for o in &outcomes {
                if pset.contains(&o.figure_name) && seen_fig.insert(&o.figure_name) {
                    chosen.push(o);
                }
            }
        } else {
            // 1. Key Phase 1 worst glyphs including GJ008108
            for fid in [
                "GJ008108", "GJ001511", "GJ002819", "GJ003033", "GJ003097", "GJ003152", "GJ003219",
                "GJ003497", "GJ003684", "GJ003830", "GJ003865", "GJ004504",
            ] {
                if let Some(o) = outcomes.iter().find(|o| o.figure_name == fid)
                    && seen_fig.insert(&o.figure_name)
                {
                    chosen.push(o);
                }
            }
            // 2. Up to 8 newly-recovered 99: glyphs with P0 == 0 and high IoU
            let mut recovered: Vec<&ItemOutcome> = outcomes
                .iter()
                .filter(|o| {
                    o.old_q.component_count == 0
                        && o.new_q.component_count > 0
                        && o.new_q.naturalness.p0_count == 0
                        && !seen_fig.contains(o.figure_name.as_str())
                })
                .collect();
            recovered.sort_by(|a, b| {
                b.new_q
                    .component_count
                    .cmp(&a.new_q.component_count)
                    .then_with(|| b.new_q.iou.total_cmp(&a.new_q.iou))
            });
            for o in recovered.into_iter().take(8) {
                if seen_fig.insert(&o.figure_name) {
                    chosen.push(o);
                }
            }
            // 3. Up to 8 worst remaining NeedsReview / P0 glyphs
            let mut worst_rem: Vec<&ItemOutcome> = outcomes
                .iter()
                .filter(|o| {
                    o.new_q.naturalness.p0_count > 0
                        && !seen_fig.contains(o.figure_name.as_str())
                })
                .collect();
            worst_rem.sort_by(|a, b| {
                b.new_q
                    .naturalness
                    .p0_count
                    .cmp(&a.new_q.naturalness.p0_count)
                    .then_with(|| a.new_q.iou.total_cmp(&b.new_q.iou))
            });
            for o in worst_rem.into_iter().take(8) {
                if seen_fig.insert(&o.figure_name) {
                    chosen.push(o);
                }
            }
        }

        let mut records = Vec::with_capacity(chosen.len());
        for o in chosen {
            let ref_png = if let Some(url) = &o.ref_png_data_url {
                url.clone()
            } else {
                let it = &pack.items[o.index];
                let cp = crate::parse_codepoint(&it.provisional_codepoint_hex)?;
                let (_, target) = build_worker_parity_target(&acgjm_ref, cp)?;
                moji_glyph_io::encode_ink_to_png_data_url(&target.features_128.ink, 128, [0, 0, 0])
            };
            records.push(json!({
                "figure_name": o.figure_name,
                "kage_before": o.old_kage,
                "kage_after": o.new_kage,
                "source_before": o.old_src,
                "source_after": o.new_src,
                "before": {
                    "iou": o.old_q.iou,
                    "local_worst_tile_err": o.old_q.local_worst_tile_err,
                    "status": o.old_q.status.as_str(),
                    "component_count": o.old_q.component_count,
                    "stroke_count": o.old_q.stroke_count,
                    "naturalness": o.old_q.naturalness,
                    "gothic_acute": o.old_ga,
                    "mincho_png": render_mask_png_data_url(&o.old_kage, &store, FontStyle::Mincho),
                    "gothic_png": render_mask_png_data_url(&o.old_kage, &store, FontStyle::Gothic),
                },
                "after": {
                    "iou": o.new_q.iou,
                    "local_worst_tile_err": o.new_q.local_worst_tile_err,
                    "status": o.new_q.status.as_str(),
                    "component_count": o.new_q.component_count,
                    "stroke_count": o.new_q.stroke_count,
                    "naturalness": o.new_q.naturalness,
                    "gothic_acute": o.new_ga,
                    "mincho_png": render_mask_png_data_url(&o.new_kage, &store, FontStyle::Mincho),
                    "gothic_png": render_mask_png_data_url(&o.new_kage, &store, FontStyle::Gothic),
                },
                "ref_png": ref_png,
            }));
        }
        let payload = json!({ "summary": summary, "items": records });
        let text = serde_json::to_string_pretty(&payload).map_err(|e| e.to_string())?;
        fs::write(preview_path, text)
            .map_err(|e| format!("write {}: {e}", preview_path.display()))?;
        eprintln!("Wrote preview JSON: {}", preview_path.display());
    }

    if !args.write {
        return Ok(());
    }

    // Apply outcomes to catalog
    for o in outcomes {
        let item = &mut pack.items[o.index];
        if o.changed {
            item.kage = o.new_kage;
            item.source_reference = o.new_src;
            item.strategy = o.new_strategy;
            item.render_fit = Some(json!({
                "source": "catalog_updated",
                "applies_to_item": false,
            }));
        }
        item.quality = o.new_q;
        item.reviewer_status = item.quality.status.as_str().to_string();
    }
    pack.generated_phase = args.phase.clone();

    // Rebuild exact transitive dependencies closure for catalog
    let mut cat_deps: BTreeMap<String, String> = BTreeMap::new();
    let mut visited: HashSet<String> = HashSet::new();
    for item in &pack.items {
        collect_transitive_deps_into(&item.kage, &store, &mut cat_deps, &mut visited, 0);
        for cand in &item.candidates {
            collect_transitive_deps_into(&cand.kage, &store, &mut cat_deps, &mut visited, 0);
        }
    }
    pack.dependencies = cat_deps;

    let cat_val = serde_json::to_value(&pack).map_err(|e| e.to_string())?;
    let cat_bytes = serde_json::to_vec(&cat_val).map_err(|e| e.to_string())?;
    write_json_atomic(&args.catalog, &cat_bytes)?;
    eprintln!(
        "Wrote compact catalog {} ({} bytes, {} deps)",
        args.catalog.display(),
        cat_bytes.len(),
        pack.dependencies.len()
    );

    if let Some(showcase_path) = &args.showcase {
        let raw_show = fs::read(showcase_path)
            .map_err(|e| format!("read {}: {e}", showcase_path.display()))?;
        let mut show: GjShowcasePack = serde_json::from_slice(&raw_show)
            .map_err(|e| format!("parse {}: {e}", showcase_path.display()))?;
        let by_id: HashMap<&str, &crate::kage_output::GjShowcaseItem> = pack
            .items
            .iter()
            .map(|it| (it.figure_name.as_str(), it))
            .collect();

        show.generated_phase = pack.generated_phase.clone();
        show.render_snapshot = pack.render_snapshot.clone();
        for sitem in &mut show.items {
            let Some(&citem) = by_id.get(sitem.figure_name.as_str()) else {
                continue;
            };
            sitem.kage = citem.kage.clone();
            sitem.quality = citem.quality.clone();
            sitem.reviewer_status = citem.reviewer_status.clone();
            sitem.source_reference = citem.source_reference.clone();
            sitem.strategy = citem.strategy.clone();
            sitem.render_fit = citem.render_fit.clone();

            let winner_cand = DerivedCandidate {
                strategy: parse_strategy(citem.strategy.as_deref()),
                kage: citem.kage.clone(),
                source_reference: citem.source_reference.clone(),
                quality: citem.quality.clone(),
            };
            let target_opt = crate::parse_codepoint(&sitem.provisional_codepoint_hex)
                .ok()
                .and_then(|cp| build_worker_parity_target(&acgjm_ref, cp).ok())
                .map(|(_, t)| t);
            let mut new_cands = vec![winner_cand];
            for mut old in sitem.candidates.drain(..) {
                if old.kage == citem.kage {
                    continue;
                }
                let Some(og) = checked_worker_budget(&old.kage, &store, 0, &mut 128) else {
                    continue;
                };
                let exp = expand_doc_glyph(&og, &store, 12);
                if exp.truncated_depth || !exp.missing_refs.is_empty() || exp.strokes.is_empty() {
                    continue;
                }
                let ink = rasterize_doc_glyph(
                    &og,
                    &store,
                    StyleParams::for_style(FontStyle::Mincho),
                    128,
                );
                if !ink.iter().any(|v| *v > 0.1) {
                    continue;
                }
                if let Some(target) = target_opt.as_ref() {
                    old.quality = evaluate_kage(target, &og, &store, FontStyle::Mincho);
                    new_cands.push(old);
                }
            }
            sitem.candidates = new_cands;
        }

        let mut show_deps: BTreeMap<String, String> = BTreeMap::new();
        let mut s_visited: HashSet<String> = HashSet::new();
        for sitem in &show.items {
            collect_transitive_deps_into(&sitem.kage, &store, &mut show_deps, &mut s_visited, 0);
            for cand in &sitem.candidates {
                collect_transitive_deps_into(&cand.kage, &store, &mut show_deps, &mut s_visited, 0);
            }
        }
        show.dependencies = show_deps;

        let show_val = serde_json::to_value(&show).map_err(|e| e.to_string())?;
        let show_bytes = serde_json::to_vec(&show_val).map_err(|e| e.to_string())?;
        write_json_atomic(showcase_path, &show_bytes)?;
        eprintln!(
            "Wrote synced showcase {} ({} bytes, {} deps)",
            showcase_path.display(),
            show_bytes.len(),
            show.dependencies.len()
        );
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::ref_ink_4bit_from_mask;
    use moji_kage_eval::raster::encode_png_gray4;

    #[test]
    fn ref_ink_4bit_matches_gray4_png_decode_for_all_bytes() {
        let ink_u8: Vec<u8> = (0u8..=255u8).collect();
        let gray: Vec<u8> = ink_u8.iter().map(|&v| 255u8 - v).collect();
        let png_bytes = encode_png_gray4(16, 16, &gray).expect("encode gray4 png");
        let decoded = image::load_from_memory_with_format(&png_bytes, image::ImageFormat::Png)
            .expect("decode gray4 png")
            .into_luma8()
            .into_raw();
        let from_png: Vec<f32> = decoded
            .into_iter()
            .map(|v| (255 - v) as f32 / 255.0)
            .collect();
        let fast = ref_ink_4bit_from_mask(&ink_u8);
        assert_eq!(fast.len(), from_png.len());
        for (i, (a, b)) in fast.iter().zip(from_png.iter()).enumerate() {
            assert_eq!(a.to_bits(), b.to_bits(), "mismatch at ink_u8={i}: {a} vs {b}");
        }
    }
}

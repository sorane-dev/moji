use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;

use kurbo::{BezPath, Shape};
use moji_kage_engine::{
    GothicParamSpec, GothicParams, GothicRenderOptions, render_gothic_strokes,
};
use moji_kage_format::{ExpandedStroke, GlyphStore, expand_glyph};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use skrifa::GlyphId;

use crate::EvalError;
use crate::audit::{
    AuditTarget, classify_block, collect_font_targets, fast_aligned_iou_64, has_oob,
    mask_geometry_kage,
};
use crate::corpus::{SourceSet, stroke_features};
use crate::metrics::{
    AggregateSummary, GapCause, IvsPairResult, chamfer_and_hausdorff95, classify_gap_cause,
    coarse_aligned_iou, compute_ious, compute_ssim, count_enclosed_counters, mask_geometry,
};
use crate::optimize::{TuneConfig, TuneScope, sha256_file};
use crate::raster::{ContactSheetRow, rasterize_kage_path, render_contact_sheet, write_png_rgba};
use crate::ref_font::RefFont;

const GOTHIC_SPECIMENS: &str = "あ い の ら 口 永 国 漢 東 鬱 ｜ ＋ 心 乙 力 \
一 三 十 人 大 木 水 火 日 月 金 土 田 山 川 上 下 左 右 中 辻 葛 骨 直 海 羽 今 \
書 飛 鷹 龍 鳳 風 九 乃 及 久 也 \
カ キ コ サ シ セ ソ タ チ ツ ナ ニ ネ ハ ヒ フ ヘ ホ マ ミ ム メ モ ヤ ユ ヨ ラ リ ル レ ロ ワ ヲ ン \
か き さ た ち つ な は ひ ふ へ ほ ま み む め も や ゆ よ り る れ わ を ん";

#[derive(Clone)]
pub struct GothicCorpusEntry {
    pub id: String,
    pub ref_name: String,
    pub stratum: String,
    pub split: String,
    pub label: String,
    pub strokes: Vec<ExpandedStroke>,
    pub stroke_count: usize,
    pub is_kana: bool,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub ref_128: Vec<u8>,
    pub ref_24: Vec<u8>,
}

#[derive(Clone)]
pub struct GothicIvsPair {
    pub base_char: String,
    pub glyph_a: String,
    pub glyph_b: String,
    pub strokes_a: Vec<ExpandedStroke>,
    pub strokes_b: Vec<ExpandedStroke>,
    pub ref_a_128: Vec<u8>,
    pub ref_b_128: Vec<u8>,
}

pub struct GothicCorpus {
    pub entries: Vec<GothicCorpusEntry>,
    pub ivs_pairs: Vec<GothicIvsPair>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicGlyphEval {
    pub id: String,
    pub ref_name: String,
    pub stratum: String,
    pub split: String,
    pub label: String,
    pub stroke_count: usize,
    pub is_kana: bool,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub iou: f64,
    pub soft_iou: f64,
    pub aligned_iou: f64,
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
    pub counters_gen_128: usize,
    pub counters_ref_128: usize,
    pub counters_gen_24: usize,
    pub counters_ref_24: usize,
    pub counter_preservation: f64,
    pub gap_cause: GapCause,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicEvalReport {
    pub overall: AggregateSummary,
    pub tuning: AggregateSummary,
    pub holdout: AggregateSummary,
    pub specimens: AggregateSummary,
    pub kana: AggregateSummary,
    pub kana_tuning: AggregateSummary,
    pub kana_holdout: AggregateSummary,
    pub kanji_tuning: AggregateSummary,
    pub kanji_holdout: AggregateSummary,
    pub by_bucket: BTreeMap<String, AggregateSummary>,
    pub ivs_pairs: Vec<IvsPairResult>,
    pub ivs_preservation_rate: f64,
    pub items: Vec<GothicGlyphEval>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicTuneProvenance {
    pub dump_path: String,
    pub dump_sha256: String,
    pub ref_font_path: String,
    pub ref_font_sha256: String,
    pub tuning_glyphs: usize,
    pub holdout_glyphs: usize,
    pub kana_tuning_glyphs: usize,
    pub kana_holdout_glyphs: usize,
    pub scope: String,
    pub rounds: usize,
    pub objective_before: f64,
    pub objective_after: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicTuneResult {
    pub initial_params: GothicParams,
    pub tuned_params: GothicParams,
    pub provenance: GothicTuneProvenance,
    pub before: GothicEvalReport,
    pub after: GothicEvalReport,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicCoverageSummary {
    pub source: String,
    pub cmap_cps: usize,
    pub ivs_mappings: usize,
    pub distinct_reachable_gids: usize,
    pub matched_total: usize,
    pub evaluated: usize,
    pub ref_empty: usize,
    pub kage_empty: usize,
    pub with_missing_refs: usize,
    pub unmatched: usize,
    pub match_kind_counts: BTreeMap<String, usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicIntrinsicAuditSummary {
    pub total_targets: usize,
    pub clean_rendered: usize,
    pub kage_empty: usize,
    pub with_missing_refs: usize,
    pub truncated_depth: usize,
    pub with_oob_coords: usize,
    pub non_finite_or_empty_path: usize,
    pub mean_ink: f64,
    pub p95_ink: f64,
    pub max_ink: f64,
    pub over_dark_count: usize,
    pub dense_count: usize,
    pub dense_mean_ink: f64,
    pub counters_128_nonzero: usize,
    pub counters_24_retained: usize,
    pub counter_24_retention_rate: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicAuditReport {
    pub tier1_coverage: GothicCoverageSummary,
    pub tier1_overall: AggregateSummary,
    pub tier1_kanji: AggregateSummary,
    pub tier1_kana: AggregateSummary,
    pub tier1_high_density: AggregateSummary,
    pub tier1_nonkanji: AggregateSummary,
    pub tier1_fullwidth_all: AggregateSummary,
    pub tier2_intrinsic: Option<GothicIntrinsicAuditSummary>,
}

/// Resolve a Unicode scalar into the canonical Japanese GlyphWiki glyph name (`-j` preferred).
pub fn resolve_jp_kage_name<S: GlyphStore + ?Sized>(store: &S, ch: char) -> Option<String> {
    let cp = ch as u32;
    let j_name = format!("u{cp:04x}-j");
    if store.get(&j_name).is_some() {
        return Some(j_name);
    }
    let base_name = format!("u{cp:04x}");
    if store.get(&base_name).is_some() {
        return Some(base_name);
    }
    None
}

fn is_kana_char(ch: char) -> bool {
    let cp = ch as u32;
    (0x3041..=0x3096).contains(&cp)
        || (0x309B..=0x309F).contains(&cp)
        || (0x30A1..=0x30FA).contains(&cp)
        || (0x30FC..=0x30FF).contains(&cp)
        || (0x31F0..=0x31FF).contains(&cp)
}

fn is_fullwidth_cjk_or_kana(ch: char) -> bool {
    let cp = ch as u32;
    is_kana_char(ch)
        || (0x3400..=0x4DBF).contains(&cp)
        || (0x4E00..=0x9FFF).contains(&cp)
        || (0xF900..=0xFAFF).contains(&cp)
        || (0xFF01..=0xFF60).contains(&cp)
        || (0x20000..=0x323AF).contains(&cp)
}

fn mix64(mut x: u64) -> u64 {
    x = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
    x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    x ^ (x >> 31)
}

struct CorpusEntrySpec<'a> {
    gid: GlyphId,
    kage_name: String,
    ref_name: String,
    stratum: &'a str,
    split: &'a str,
    label: String,
    is_kana: bool,
}

fn build_corpus_entry<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    spec: CorpusEntrySpec<'_>,
) -> Result<Option<GothicCorpusEntry>, EvalError> {
    let exp = expand_glyph(store, &spec.kage_name, 12);
    if exp.strokes.is_empty() || !exp.missing_refs.is_empty() {
        return Ok(None);
    }
    let ref_path = ref_font.extract_kage_outline(spec.gid)?;
    if ref_path.elements().is_empty() {
        return Ok(None);
    }
    let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
    let ref_128 = rasterize_kage_path(&ref_path, 128);
    let ref_24 = rasterize_kage_path(&ref_path, 24);
    let stroke_count = exp.strokes.len();

    Ok(Some(GothicCorpusEntry {
        id: spec.kage_name,
        ref_name: spec.ref_name,
        stratum: spec.stratum.to_string(),
        split: spec.split.to_string(),
        label: spec.label,
        strokes: exp.strokes,
        stroke_count,
        is_kana: spec.is_kana,
        has_quad,
        has_bend_otsu,
        has_cubic,
        has_vert_sweep,
        ref_128,
        ref_24,
    }))
}

/// Build a stratified Gothic evaluation corpus (`specimens` + disjoint `tuning` and `holdout` sets).
pub fn build_gothic_corpus<S: GlyphStore + Sync>(
    store: &S,
    ref_font: &RefFont,
    tuning_n: usize,
    holdout_n: usize,
) -> Result<GothicCorpus, EvalError> {
    let rev_post = ref_font.reverse_post_names();
    let mut entries = Vec::new();
    let mut seen_ids = BTreeSet::new();

    // 1. Fixed diagnostic and visual inspection specimens
    for token in GOTHIC_SPECIMENS.split_whitespace() {
        let Some(ch) = token.chars().next() else {
            continue;
        };
        let Some(kage_name) = resolve_jp_kage_name(store, ch) else {
            continue;
        };
        if !seen_ids.insert(kage_name.clone()) {
            continue;
        }
        let Some(gid) = ref_font.glyph_id_by_char(ch) else {
            continue;
        };
        let ref_name = rev_post
            .get(&gid)
            .cloned()
            .unwrap_or_else(|| format!("U+{:04X}", ch as u32));
        if let Some(entry) = build_corpus_entry(
            store,
            ref_font,
            CorpusEntrySpec {
                gid,
                kage_name,
                ref_name,
                stratum: "specimen",
                split: "specimen",
                label: ch.to_string(),
                is_kana: is_kana_char(ch),
            },
        )? {
            entries.push(entry);
        }
    }

    // 2. Stratified sampling from NotoSansCJKjp codepoints (preferring fullwidth Kana/Kanji/Symbols)
    let mut mappings: Vec<(char, GlyphId)> = ref_font.codepoint_mappings().collect();
    mappings.sort_by_key(|(ch, _)| *ch as u32);

    let fullwidth_candidates: Vec<(char, GlyphId)> = mappings
        .iter()
        .copied()
        .filter(|(ch, _)| is_fullwidth_cjk_or_kana(*ch))
        .collect();
    let pool = if fullwidth_candidates.len() >= 50 {
        fullwidth_candidates
    } else {
        mappings
    };

    #[derive(Clone)]
    struct Candidate {
        hash: u64,
        ch: char,
        gid: GlyphId,
        kage_name: String,
        ref_name: String,
        stratum: &'static str,
        is_kana: bool,
    }

    let mut buckets: [Vec<Candidate>; 6] = Default::default();
    let mut seen_cand_ids = seen_ids.clone();

    for (ch, gid) in pool {
        if ch.is_control() || ch.is_whitespace() {
            continue;
        }
        let Some(kage_name) = resolve_jp_kage_name(store, ch) else {
            continue;
        };
        if !seen_cand_ids.insert(kage_name.clone()) {
            continue;
        }
        let exp = expand_glyph(store, &kage_name, 12);
        if exp.strokes.is_empty() || !exp.missing_refs.is_empty() || has_oob(&exp.strokes) {
            continue;
        }
        let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
        let is_kana = is_kana_char(ch);
        let bucket_idx = if is_kana {
            0
        } else if has_cubic || has_bend_otsu {
            1
        } else if has_quad || has_vert_sweep {
            2
        } else if exp.strokes.len() <= 5 {
            3
        } else if exp.strokes.len() <= 12 {
            4
        } else {
            5
        };
        let stratum = match bucket_idx {
            0 => "kana",
            1 => "cubic_bend",
            2 => "quad_sweep",
            3 => "low",
            4 => "mid",
            _ => "high",
        };
        let ref_name = rev_post
            .get(&gid)
            .cloned()
            .unwrap_or_else(|| format!("U+{:04X}", ch as u32));
        buckets[bucket_idx].push(Candidate {
            hash: mix64(ch as u64 ^ 0xA5A5_5A5A_1234_5678),
            ch,
            gid,
            kage_name,
            ref_name,
            stratum,
            is_kana,
        });
    }

    for bucket in &mut buckets {
        bucket.sort_by_key(|c| (c.hash, c.ch as u32));
    }

    let total_needed = tuning_n + holdout_n;
    let weights = [18usize, 18, 18, 15, 16, 15];
    let mut bucket_quotas = [0usize; 6];
    let mut assigned = 0usize;
    for i in 0..6 {
        let q = (total_needed * weights[i]) / 100;
        bucket_quotas[i] = q;
        assigned += q;
    }
    let mut wi = 0usize;
    while assigned < total_needed {
        bucket_quotas[wi % 6] += 1;
        assigned += 1;
        wi += 1;
    }

    let mut chosen: [Vec<Candidate>; 6] = Default::default();
    let mut leftovers = Vec::new();
    let mut selected_total = 0usize;

    for i in 0..6 {
        let take = bucket_quotas[i].min(buckets[i].len());
        chosen[i].extend(buckets[i].iter().take(take).cloned());
        selected_total += take;
        if buckets[i].len() > take {
            leftovers.extend(buckets[i].iter().skip(take).cloned());
        }
    }
    leftovers.sort_by_key(|c| (c.hash, c.ch as u32));

    let mut tuning_cands = Vec::with_capacity(tuning_n);
    let mut holdout_cands = Vec::with_capacity(holdout_n);
    let mut toggle = true;
    for group in chosen {
        for cand in group {
            if toggle && tuning_cands.len() < tuning_n {
                tuning_cands.push(cand);
            } else if holdout_cands.len() < holdout_n {
                holdout_cands.push(cand);
            } else if tuning_cands.len() < tuning_n {
                tuning_cands.push(cand);
            }
            toggle = !toggle;
        }
    }

    for cand in leftovers {
        if selected_total >= total_needed
            && tuning_cands.len() >= tuning_n
            && holdout_cands.len() >= holdout_n
        {
            break;
        }
        if tuning_cands.len() < tuning_n
            && (holdout_cands.len() >= holdout_n || tuning_cands.len() <= holdout_cands.len())
        {
            tuning_cands.push(cand);
        } else if holdout_cands.len() < holdout_n {
            holdout_cands.push(cand);
        }
        selected_total += 1;
    }

    for (split_name, cands) in [("tuning", tuning_cands), ("holdout", holdout_cands)] {
        for cand in cands {
            if let Some(entry) = build_corpus_entry(
                store,
                ref_font,
                CorpusEntrySpec {
                    gid: cand.gid,
                    kage_name: cand.kage_name,
                    ref_name: cand.ref_name,
                    stratum: cand.stratum,
                    split: split_name,
                    label: cand.ch.to_string(),
                    is_kana: cand.is_kana,
                },
            )? {
                entries.push(entry);
            }
        }
    }

    // 3. IVS discrimination pairs present in both the reference font and GlyphWiki
    let mut ivs_pairs = Vec::new();
    let mut ivs_bases: Vec<(char, Vec<(char, GlyphId)>)> = ref_font
        .ivs_entries()
        .iter()
        .map(|(&ch, v)| (ch, v.clone()))
        .collect();
    ivs_bases.sort_by_key(|(ch, _)| *ch as u32);

    for (base, variants) in ivs_bases {
        if ivs_pairs.len() >= 40 {
            break;
        }
        if variants.len() < 2 {
            continue;
        }
        let mut resolved_variants = Vec::new();
        for (vs, gid) in variants {
            let kname = format!("u{:04x}-u{:04x}", base as u32, vs as u32);
            if store.get(&kname).is_none() {
                continue;
            }
            let exp = expand_glyph(store, &kname, 12);
            if exp.strokes.is_empty() || !exp.missing_refs.is_empty() {
                continue;
            }
            let ref_path = ref_font.extract_kage_outline(gid)?;
            if ref_path.elements().is_empty() {
                continue;
            }
            resolved_variants.push((kname, exp.strokes, rasterize_kage_path(&ref_path, 128)));
            if resolved_variants.len() == 2 {
                break;
            }
        }
        if resolved_variants.len() == 2 {
            let (glyph_b, strokes_b, ref_b_128) = resolved_variants.pop().unwrap();
            let (glyph_a, strokes_a, ref_a_128) = resolved_variants.pop().unwrap();
            if glyph_a != glyph_b {
                ivs_pairs.push(GothicIvsPair {
                    base_char: base.to_string(),
                    glyph_a,
                    glyph_b,
                    strokes_a,
                    strokes_b,
                    ref_a_128,
                    ref_b_128,
                });
            }
        }
    }

    Ok(GothicCorpus { entries, ivs_pairs })
}

fn summarize_gothic<'a>(items: impl Iterator<Item = &'a GothicGlyphEval>) -> AggregateSummary {
    let vec: Vec<&GothicGlyphEval> = items.collect();
    let n = vec.len();
    if n == 0 {
        return AggregateSummary {
            count: 0,
            mean_iou: 0.0,
            median_iou: 0.0,
            p10_iou: 0.0,
            mean_soft_iou: 0.0,
            mean_aligned_iou: 0.0,
            mean_chamfer_px: 0.0,
            mean_hausdorff95_px: 0.0,
            mean_ssim: 0.0,
            mean_abs_ink_diff: 0.0,
            mean_ink_diff: 0.0,
            mean_counter_preservation: 0.0,
            cause_counts: BTreeMap::new(),
        };
    }

    let mut ious: Vec<f64> = vec.iter().map(|g| g.iou).collect();
    ious.sort_by(f64::total_cmp);
    let median_iou = ious[n / 2];
    let p10_iou = ious[n / 10];

    let mut cause_counts = BTreeMap::new();
    for g in &vec {
        *cause_counts
            .entry(g.gap_cause.as_str().to_string())
            .or_insert(0) += 1;
    }

    let nf = n as f64;
    AggregateSummary {
        count: n,
        mean_iou: vec.iter().map(|g| g.iou).sum::<f64>() / nf,
        median_iou,
        p10_iou,
        mean_soft_iou: vec.iter().map(|g| g.soft_iou).sum::<f64>() / nf,
        mean_aligned_iou: vec.iter().map(|g| g.aligned_iou).sum::<f64>() / nf,
        mean_chamfer_px: vec.iter().map(|g| g.chamfer_px).sum::<f64>() / nf,
        mean_hausdorff95_px: vec.iter().map(|g| g.hausdorff95_px).sum::<f64>() / nf,
        mean_ssim: vec.iter().map(|g| g.ssim).sum::<f64>() / nf,
        mean_abs_ink_diff: vec.iter().map(|g| g.ink_diff.abs()).sum::<f64>() / nf,
        mean_ink_diff: vec.iter().map(|g| g.ink_diff).sum::<f64>() / nf,
        mean_counter_preservation: vec.iter().map(|g| g.counter_preservation).sum::<f64>() / nf,
        cause_counts,
    }
}

fn evaluate_gothic_entry_rasters(
    entry: &GothicCorpusEntry,
    gen_128: &[u8],
    ref_128: &[u8],
    gen_24: &[u8],
    ref_24: &[u8],
) -> GothicGlyphEval {
    let (iou, soft_iou) = compute_ious(gen_128, ref_128);
    let (chamfer_px, hausdorff95_px) = chamfer_and_hausdorff95(gen_128, ref_128, 128);
    let ssim = compute_ssim(gen_128, ref_128, 128);
    let (ink_gen, cx_g, cy_g, bw_g, bh_g) = mask_geometry(gen_128, 128);
    let (ink_ref, cx_r, cy_r, bw_r, bh_r) = mask_geometry(ref_128, 128);
    let ink_diff = ink_gen - ink_ref;

    let (cg_128, _) = count_enclosed_counters(gen_128, 128);
    let (cr_128, _) = count_enclosed_counters(ref_128, 128);
    let (cg_24, _) = count_enclosed_counters(gen_24, 24);
    let (cr_24, _) = count_enclosed_counters(ref_24, 24);

    let pres_128 = if cr_128 > 0 {
        (cg_128.min(cr_128) as f64) / (cr_128 as f64)
    } else {
        1.0
    };
    let pres_24 = if cr_24 > 0 {
        (cg_24.min(cr_24) as f64) / (cr_24 as f64)
    } else {
        1.0
    };
    let counter_preservation = 0.6 * pres_128 + 0.4 * pres_24;
    let aligned_iou = coarse_aligned_iou(gen_128, ref_128, 128);
    let gap_cause = classify_gap_cause(iou, aligned_iou, chamfer_px, ink_diff);

    GothicGlyphEval {
        id: entry.id.clone(),
        ref_name: entry.ref_name.clone(),
        stratum: entry.stratum.clone(),
        split: entry.split.clone(),
        label: entry.label.clone(),
        stroke_count: entry.stroke_count,
        is_kana: entry.is_kana,
        has_quad: entry.has_quad,
        has_bend_otsu: entry.has_bend_otsu,
        has_cubic: entry.has_cubic,
        has_vert_sweep: entry.has_vert_sweep,
        iou,
        soft_iou,
        aligned_iou,
        chamfer_px,
        hausdorff95_px,
        ssim,
        ink_gen,
        ink_ref,
        ink_diff,
        centroid_dx: cx_g - cx_r,
        centroid_dy: cy_g - cy_r,
        bbox_dw: bw_g - bw_r,
        bbox_dh: bh_g - bh_r,
        counters_gen_128: cg_128,
        counters_ref_128: cr_128,
        counters_gen_24: cg_24,
        counters_ref_24: cr_24,
        counter_preservation,
        gap_cause,
    }
}

/// Evaluate all entries and IVS pairs in `corpus` using Gothic `params`.
pub fn evaluate_gothic_corpus(
    corpus: &GothicCorpus,
    params: &GothicParams,
    remove_overlaps: bool,
) -> GothicEvalReport {
    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps,
    };

    let items: Vec<GothicGlyphEval> = corpus
        .entries
        .par_iter()
        .map(|entry| {
            let gen_path = render_gothic_strokes(&entry.strokes, &opts).unwrap_or_default();
            let gen_128 = rasterize_kage_path(&gen_path, 128);
            let gen_24 = rasterize_kage_path(&gen_path, 24);
            evaluate_gothic_entry_rasters(entry, &gen_128, &entry.ref_128, &gen_24, &entry.ref_24)
        })
        .collect();

    let ivs_pairs: Vec<IvsPairResult> = corpus
        .ivs_pairs
        .par_iter()
        .map(|pair| {
            let pa = render_gothic_strokes(&pair.strokes_a, &opts).unwrap_or_default();
            let pb = render_gothic_strokes(&pair.strokes_b, &opts).unwrap_or_default();
            let ga = rasterize_kage_path(&pa, 128);
            let gb = rasterize_kage_path(&pb, 128);
            let (gen_iou, _) = compute_ious(&ga, &gb);
            let (ref_iou, _) = compute_ious(&pair.ref_a_128, &pair.ref_b_128);
            let gen_diff = 1.0 - gen_iou;
            let ref_diff = 1.0 - ref_iou;
            let preserved = gen_diff > 0.01 && (ref_diff < 0.02 || gen_diff >= ref_diff * 0.35);
            IvsPairResult {
                base_char: pair.base_char.clone(),
                glyph_a: pair.glyph_a.clone(),
                glyph_b: pair.glyph_b.clone(),
                ref_diff,
                gen_diff,
                preserved,
            }
        })
        .collect();

    let ivs_preservation_rate = if ivs_pairs.is_empty() {
        1.0
    } else {
        ivs_pairs.iter().filter(|p| p.preserved).count() as f64 / ivs_pairs.len() as f64
    };

    let mut by_bucket = BTreeMap::new();
    by_bucket.insert(
        "kana".into(),
        summarize_gothic(items.iter().filter(|g| g.is_kana)),
    );
    by_bucket.insert(
        "kanji".into(),
        summarize_gothic(items.iter().filter(|g| !g.is_kana)),
    );
    by_bucket.insert(
        "straight_only".into(),
        summarize_gothic(
            items
                .iter()
                .filter(|g| !g.has_quad && !g.has_bend_otsu && !g.has_cubic && !g.has_vert_sweep),
        ),
    );
    by_bucket.insert(
        "has_quad".into(),
        summarize_gothic(items.iter().filter(|g| g.has_quad)),
    );
    by_bucket.insert(
        "has_bend_otsu".into(),
        summarize_gothic(items.iter().filter(|g| g.has_bend_otsu)),
    );
    by_bucket.insert(
        "has_cubic".into(),
        summarize_gothic(items.iter().filter(|g| g.has_cubic)),
    );
    by_bucket.insert(
        "has_vert_sweep".into(),
        summarize_gothic(items.iter().filter(|g| g.has_vert_sweep)),
    );
    by_bucket.insert(
        "low_density".into(),
        summarize_gothic(items.iter().filter(|g| g.stroke_count <= 5)),
    );
    by_bucket.insert(
        "mid_density".into(),
        summarize_gothic(items.iter().filter(|g| (6..=12).contains(&g.stroke_count))),
    );
    by_bucket.insert(
        "high_density".into(),
        summarize_gothic(items.iter().filter(|g| g.stroke_count >= 13)),
    );

    GothicEvalReport {
        overall: summarize_gothic(items.iter()),
        tuning: summarize_gothic(items.iter().filter(|g| g.split == "tuning")),
        holdout: summarize_gothic(items.iter().filter(|g| g.split == "holdout")),
        specimens: summarize_gothic(items.iter().filter(|g| g.split == "specimen")),
        kana: summarize_gothic(items.iter().filter(|g| g.is_kana)),
        kana_tuning: summarize_gothic(items.iter().filter(|g| g.split == "tuning" && g.is_kana)),
        kana_holdout: summarize_gothic(items.iter().filter(|g| g.split == "holdout" && g.is_kana)),
        kanji_tuning: summarize_gothic(items.iter().filter(|g| g.split == "tuning" && !g.is_kana)),
        kanji_holdout: summarize_gothic(
            items.iter().filter(|g| g.split == "holdout" && !g.is_kana),
        ),
        by_bucket,
        ivs_pairs,
        ivs_preservation_rate,
        items,
    }
}

/// Write `metrics.json`, `per_glyph.tsv`, `specimens.png`, and `worst.png` for a Gothic evaluation.
pub fn write_gothic_eval_outputs(
    out_dir: &Path,
    corpus: &GothicCorpus,
    report: &GothicEvalReport,
    params: &GothicParams,
    remove_overlaps: bool,
    title: &str,
) -> Result<(), EvalError> {
    fs::create_dir_all(out_dir)?;

    #[derive(Serialize)]
    struct SummaryJson<'a> {
        title: &'a str,
        params: &'a GothicParams,
        overall: &'a AggregateSummary,
        tuning: &'a AggregateSummary,
        holdout: &'a AggregateSummary,
        specimens: &'a AggregateSummary,
        kana: &'a AggregateSummary,
        kana_tuning: &'a AggregateSummary,
        kana_holdout: &'a AggregateSummary,
        kanji_tuning: &'a AggregateSummary,
        kanji_holdout: &'a AggregateSummary,
        by_bucket: &'a BTreeMap<String, AggregateSummary>,
        ivs_preservation_rate: f64,
    }

    let summary_json = SummaryJson {
        title,
        params,
        overall: &report.overall,
        tuning: &report.tuning,
        holdout: &report.holdout,
        specimens: &report.specimens,
        kana: &report.kana,
        kana_tuning: &report.kana_tuning,
        kana_holdout: &report.kana_holdout,
        kanji_tuning: &report.kanji_tuning,
        kanji_holdout: &report.kanji_holdout,
        by_bucket: &report.by_bucket,
        ivs_preservation_rate: report.ivs_preservation_rate,
    };
    fs::write(
        out_dir.join("metrics.json"),
        serde_json::to_string_pretty(&summary_json)?,
    )?;

    let mut tsv = BufWriter::new(File::create(out_dir.join("per_glyph.tsv"))?);
    writeln!(
        tsv,
        "id\tref_name\tstratum\tsplit\tlabel\tstrokes\tis_kana\tiou\tsoft_iou\taligned_iou\tchamfer_px\th95_px\tssim\tink_gen\tink_ref\tink_diff\tcx_dx\tcy_dy\tbbox_dw\tbbox_dh\tcg_128\tcr_128\tcg_24\tcr_24\tcounter_pres\tcause"
    )?;
    for it in &report.items {
        writeln!(
            tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{:.4}\t{:.4}\t{:.3}\t{:.3}\t{:.4}\t{:.4}\t{:.4}\t{:+.4}\t{:+.2}\t{:+.2}\t{:+.4}\t{:+.4}\t{}\t{}\t{}\t{}\t{:.3}\t{}",
            it.id,
            it.ref_name,
            it.stratum,
            it.split,
            it.label,
            it.stroke_count,
            it.is_kana,
            it.iou,
            it.soft_iou,
            it.aligned_iou,
            it.chamfer_px,
            it.hausdorff95_px,
            it.ssim,
            it.ink_gen,
            it.ink_ref,
            it.ink_diff,
            it.centroid_dx,
            it.centroid_dy,
            it.bbox_dw,
            it.bbox_dh,
            it.counters_gen_128,
            it.counters_ref_128,
            it.counters_gen_24,
            it.counters_ref_24,
            it.counter_preservation,
            it.gap_cause.as_str(),
        )?;
    }
    tsv.flush()?;

    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps,
    };
    let entry_map: BTreeMap<(&str, &str), &GothicCorpusEntry> = corpus
        .entries
        .iter()
        .map(|e| ((e.split.as_str(), e.id.as_str()), e))
        .collect();

    let render_sheet_for = |selected: &[&GothicGlyphEval],
                            filename: &str,
                            sheet_title: &str|
     -> Result<(), EvalError> {
        let mut bufs = Vec::with_capacity(selected.len());
        for ev in selected {
            let Some(entry) = entry_map.get(&(ev.split.as_str(), ev.id.as_str())) else {
                continue;
            };
            let gen_path = render_gothic_strokes(&entry.strokes, &opts).unwrap_or_default();
            let g128 = rasterize_kage_path(&gen_path, 128);
            let g24 = rasterize_kage_path(&gen_path, 24);
            let label = format!(
                "{} ({})\nIOU={:.3} ALN={:.3}\nINK={:+.3} {}",
                ev.id,
                ev.ref_name,
                ev.iou,
                ev.aligned_iou,
                ev.ink_diff,
                ev.gap_cause.as_str()
            );
            bufs.push((
                label,
                g128,
                entry.ref_128.clone(),
                g24,
                entry.ref_24.clone(),
            ));
        }
        let rows: Vec<ContactSheetRow<'_>> = bufs
            .iter()
            .map(|(label, g128, r128, g24, r24)| ContactSheetRow {
                label: label.as_str(),
                gen_128: g128.as_slice(),
                ref_128: r128.as_slice(),
                gen_24: g24.as_slice(),
                ref_24: r24.as_slice(),
            })
            .collect();
        let (w, h, rgba) = render_contact_sheet(&rows, sheet_title);
        write_png_rgba(&out_dir.join(filename), w, h, &rgba)
    };

    let specimens: Vec<&GothicGlyphEval> = report
        .items
        .iter()
        .filter(|g| g.split == "specimen")
        .take(36)
        .collect();
    render_sheet_for(
        &specimens,
        "specimens.png",
        &format!("{title} - SPECIMENS"),
    )?;

    let mut worst: Vec<&GothicGlyphEval> = report
        .items
        .iter()
        .filter(|g| g.split != "specimen")
        .collect();
    worst.sort_by(|a, b| a.iou.total_cmp(&b.iou));
    worst.truncate(24);
    render_sheet_for(&worst, "worst.png", &format!("{title} - WORST 24"))?;

    Ok(())
}

struct GothicTuneTarget {
    strokes: Vec<ExpandedStroke>,
    stroke_count: usize,
    is_kana: bool,
    ref_mask: Vec<u8>,
    ref_ink: f64,
    ref_counters: usize,
}

fn resample_mask(mask_128: &[u8], dst_side: u32) -> Vec<u8> {
    if dst_side == 128 {
        return mask_128.to_vec();
    }
    let dst = dst_side as usize;
    let mut out = vec![0u8; dst * dst];
    for y in 0..dst {
        let y0 = (y * 128) / dst;
        let y1 = (((y + 1) * 128) / dst).max(y0 + 1).min(128);
        for x in 0..dst {
            let x0 = (x * 128) / dst;
            let x1 = (((x + 1) * 128) / dst).max(x0 + 1).min(128);
            let mut sum = 0u32;
            let mut cnt = 0u32;
            for sy in y0..y1 {
                for sx in x0..x1 {
                    sum += u32::from(mask_128[sy * 128 + sx]);
                    cnt += 1;
                }
            }
            out[y * dst + x] = (sum / cnt.max(1)) as u8;
        }
    }
    out
}

fn mask_ink_fraction(mask: &[u8]) -> f64 {
    let sum: u64 = mask.iter().map(|&v| u64::from(v)).sum();
    sum as f64 / (mask.len() as f64 * 255.0)
}

fn score_gothic_params(
    targets: &[GothicTuneTarget],
    params: &GothicParams,
    eval_size: u32,
) -> f64 {
    if targets.is_empty() {
        return 0.0;
    }
    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps: false,
    };
    let side = eval_size as usize;

    #[derive(Default)]
    struct Acc {
        iou_sum: f64,
        soft_iou_sum: f64,
        ssim_sum: f64,
        abs_ink_sum: f64,
        ink_diff_sum: f64,
        counter_pres_sum: f64,
        counter_ref_nonzero: usize,
        sparse_ink_diff_sum: f64,
        sparse_abs_ink_sum: f64,
        sparse_count: usize,
        dense_abs_ink_sum: f64,
        dense_over_ink_sq_sum: f64,
        dense_count: usize,
        very_dense_ink_diff_sum: f64,
        very_dense_abs_ink_sum: f64,
        very_dense_count: usize,
        kana_iou_sum: f64,
        kana_soft_iou_sum: f64,
        kana_abs_ink_sum: f64,
        kana_ink_diff_sq_sum: f64,
        kana_count: usize,
    }

    let totals = targets
        .par_iter()
        .map(|t| {
            let path = render_gothic_strokes(&t.strokes, &opts).unwrap_or_default();
            let gen_m = rasterize_kage_path(&path, eval_size);
            let (iou, soft_iou) = compute_ious(&gen_m, &t.ref_mask);
            let ssim = compute_ssim(&gen_m, &t.ref_mask, side);
            let ink_gen = mask_ink_fraction(&gen_m);
            let ink_diff = ink_gen - t.ref_ink;
            let abs_ink = ink_diff.abs();

            let mut a = Acc {
                iou_sum: iou,
                soft_iou_sum: soft_iou,
                ssim_sum: ssim,
                abs_ink_sum: abs_ink,
                ink_diff_sum: ink_diff,
                ..Default::default()
            };

            if t.ref_counters > 0 {
                let (cg, _) = count_enclosed_counters(&gen_m, side);
                a.counter_pres_sum = (cg.min(t.ref_counters) as f64) / (t.ref_counters as f64);
                a.counter_ref_nonzero = 1;
            }
            if !t.is_kana && t.stroke_count <= 9 {
                a.sparse_ink_diff_sum = ink_diff;
                a.sparse_abs_ink_sum = abs_ink;
                a.sparse_count = 1;
            }
            if t.stroke_count >= 13 {
                let over = ink_diff.max(0.0);
                a.dense_abs_ink_sum = abs_ink;
                a.dense_over_ink_sq_sum = over * over;
                a.dense_count = 1;
            }
            if !t.is_kana && t.stroke_count >= 22 {
                a.very_dense_ink_diff_sum = ink_diff;
                a.very_dense_abs_ink_sum = abs_ink;
                a.very_dense_count = 1;
            }
            if t.is_kana {
                a.kana_iou_sum = iou;
                a.kana_soft_iou_sum = soft_iou;
                a.kana_abs_ink_sum = abs_ink;
                a.kana_ink_diff_sq_sum = ink_diff * ink_diff;
                a.kana_count = 1;
            }
            a
        })
        .reduce(Acc::default, |mut acc, x| {
            acc.iou_sum += x.iou_sum;
            acc.soft_iou_sum += x.soft_iou_sum;
            acc.ssim_sum += x.ssim_sum;
            acc.abs_ink_sum += x.abs_ink_sum;
            acc.ink_diff_sum += x.ink_diff_sum;
            acc.counter_pres_sum += x.counter_pres_sum;
            acc.counter_ref_nonzero += x.counter_ref_nonzero;
            acc.sparse_ink_diff_sum += x.sparse_ink_diff_sum;
            acc.sparse_abs_ink_sum += x.sparse_abs_ink_sum;
            acc.sparse_count += x.sparse_count;
            acc.dense_abs_ink_sum += x.dense_abs_ink_sum;
            acc.dense_over_ink_sq_sum += x.dense_over_ink_sq_sum;
            acc.dense_count += x.dense_count;
            acc.very_dense_ink_diff_sum += x.very_dense_ink_diff_sum;
            acc.very_dense_abs_ink_sum += x.very_dense_abs_ink_sum;
            acc.very_dense_count += x.very_dense_count;
            acc.kana_iou_sum += x.kana_iou_sum;
            acc.kana_soft_iou_sum += x.kana_soft_iou_sum;
            acc.kana_abs_ink_sum += x.kana_abs_ink_sum;
            acc.kana_ink_diff_sq_sum += x.kana_ink_diff_sq_sum;
            acc.kana_count += x.kana_count;
            acc
        });

    let nf = targets.len() as f64;
    let mean_iou = totals.iou_sum / nf;
    let mean_soft_iou = totals.soft_iou_sum / nf;
    let mean_ssim = totals.ssim_sum / nf;
    let mean_abs_ink = totals.abs_ink_sum / nf;
    let mean_ink_diff = totals.ink_diff_sum / nf;
    let counter_score = if totals.counter_ref_nonzero > 0 {
        totals.counter_pres_sum / totals.counter_ref_nonzero as f64
    } else {
        1.0
    };
    let sparse_penalty = if totals.sparse_count > 0 {
        let sf = totals.sparse_count as f64;
        1.6 * (totals.sparse_abs_ink_sum / sf) + 2.4 * (totals.sparse_ink_diff_sum / sf).abs()
    } else {
        0.0
    };
    let dense_penalty = if totals.dense_count > 0 {
        let df = totals.dense_count as f64;
        1.8 * (totals.dense_abs_ink_sum / df) + 24.0 * (totals.dense_over_ink_sq_sum / df)
    } else {
        0.0
    };
    let very_dense_penalty = if totals.very_dense_count > 0 {
        let vf = totals.very_dense_count as f64;
        1.8 * (totals.very_dense_abs_ink_sum / vf)
            + 2.6 * (totals.very_dense_ink_diff_sum / vf).abs()
    } else {
        0.0
    };
    let kana_bonus = if totals.kana_count > 0 {
        let kf = totals.kana_count as f64;
        let k_iou = totals.kana_iou_sum / kf;
        let k_soft = totals.kana_soft_iou_sum / kf;
        let k_abs = totals.kana_abs_ink_sum / kf;
        let k_sq = totals.kana_ink_diff_sq_sum / kf;
        0.16 * (0.5 * k_soft + 0.5 * k_iou) - 1.2 * k_abs - 10.0 * k_sq
    } else {
        0.0
    };

    0.45 * mean_soft_iou + 0.35 * mean_iou + 0.18 * mean_ssim + 0.10 * counter_score
        - 0.35 * mean_abs_ink
        - 0.80 * mean_ink_diff.abs()
        + kana_bonus
        - sparse_penalty
        - dense_penalty
        - very_dense_penalty
}

fn scale_gothic_stem_weights(p: &GothicParams, factor: f64) -> GothicParams {
    let mut out = *p;
    out.horiz_half_w = (p.horiz_half_w * factor).clamp(3.0, 9.5);
    out.vert_half_w = (p.vert_half_w * factor).clamp(3.5, 10.5);
    out.curve_half_w = (p.curve_half_w * factor).clamp(3.5, 10.5);
    out
}

/// Coordinate pattern search optimization over `GothicParams` using the `tuning` split.
pub fn tune_gothic_params(
    corpus: &GothicCorpus,
    initial: &GothicParams,
    cfg: &TuneConfig,
    dump_path: &Path,
    ref_font_path: &Path,
) -> Result<GothicTuneResult, EvalError> {
    let targets: Vec<GothicTuneTarget> = corpus
        .entries
        .iter()
        .filter(|e| e.split == "tuning")
        .map(|e| {
            let ref_mask = resample_mask(&e.ref_128, cfg.eval_size);
            let ref_ink = mask_ink_fraction(&ref_mask);
            let (ref_counters, _) = count_enclosed_counters(&ref_mask, cfg.eval_size as usize);
            GothicTuneTarget {
                strokes: e.strokes.clone(),
                stroke_count: e.stroke_count,
                is_kana: e.is_kana,
                ref_mask,
                ref_ink,
                ref_counters,
            }
        })
        .collect();

    let mut current = *initial;
    let objective_before = score_gothic_params(&targets, &current, cfg.eval_size);
    let mut best_score = objective_before;

    let specs: &[GothicParamSpec] = match cfg.scope {
        TuneScope::Full => GothicParams::tunable_specs(),
        TuneScope::WeightDensity => GothicParams::tunable_weight_density_specs(),
    };

    // Coarse coupled density-threshold + global stem scale pre-sweep so initial curve aligns before fine search.
    let mut best_pre: Option<GothicParams> = None;
    match cfg.scope {
        TuneScope::Full => {
            for thresh in [4.5, 6.5, 8.5, 10.5, current.density_global_thresh] {
                for factor in [0.95, 1.00, 1.05, 1.10, 1.15] {
                    let mut cand = scale_gothic_stem_weights(&current, factor);
                    cand.density_global_thresh = thresh;
                    let sc = score_gothic_params(&targets, &cand, cfg.eval_size);
                    if sc > best_score + 1e-5 {
                        best_score = sc;
                        best_pre = Some(cand);
                    }
                }
            }
        }
        TuneScope::WeightDensity => {
            for factor in [0.85, 0.90, 0.95, 1.05, 1.10, 1.15] {
                let cand = scale_gothic_stem_weights(&current, factor);
                let sc = score_gothic_params(&targets, &cand, cfg.eval_size);
                if sc > best_score + 1e-5 {
                    best_score = sc;
                    best_pre = Some(cand);
                }
            }
        }
    }
    if let Some(cand) = best_pre {
        current = cand;
    }

    let mut step_scale = 1.0_f64;
    for round in 0..cfg.rounds {
        let mut improved = false;
        for spec in specs {
            let cur_val = (spec.get)(&current);
            let delta = spec.step * step_scale;
            let mut best_cand: Option<GothicParams> = None;
            let mut best_dir = 0.0_f64;
            for dir in [-1.0_f64, 1.0_f64] {
                let next_val = (cur_val + dir * delta).clamp(spec.min, spec.max);
                if (next_val - cur_val).abs() < 1e-9 {
                    continue;
                }
                let mut cand = current;
                (spec.set)(&mut cand, next_val);
                let sc = score_gothic_params(&targets, &cand, cfg.eval_size);
                if sc > best_score + 1e-5 {
                    best_score = sc;
                    best_cand = Some(cand);
                    best_dir = dir;
                }
            }
            if let Some(cand) = best_cand {
                current = cand;
                improved = true;
                for _step in 0..3 {
                    let v = (spec.get)(&current);
                    let next_val = (v + best_dir * delta).clamp(spec.min, spec.max);
                    if (next_val - v).abs() < 1e-9 {
                        break;
                    }
                    let mut next_cand = current;
                    (spec.set)(&mut next_cand, next_val);
                    let sc = score_gothic_params(&targets, &next_cand, cfg.eval_size);
                    if sc > best_score + 1e-5 {
                        best_score = sc;
                        current = next_cand;
                    } else {
                        break;
                    }
                }
            }
        }

        let post_factors = [
            1.0 - 0.015 * step_scale,
            1.0 - 0.0075 * step_scale,
            1.0 + 0.0075 * step_scale,
            1.0 + 0.015 * step_scale,
        ];
        let mut best_post: Option<GothicParams> = None;
        for factor in post_factors {
            let cand = scale_gothic_stem_weights(&current, factor);
            let sc = score_gothic_params(&targets, &cand, cfg.eval_size);
            if sc > best_score + 1e-5 {
                best_score = sc;
                best_post = Some(cand);
            }
        }
        if let Some(cand) = best_post {
            current = cand;
            improved = true;
        }

        eprintln!(
            "  gothic tune round {}/{} | step_scale={:.3} best_obj={:.5}",
            round + 1,
            cfg.rounds,
            step_scale,
            best_score
        );
        if !improved {
            step_scale *= 0.5;
        } else {
            step_scale *= 0.65;
        }
    }

    let before = evaluate_gothic_corpus(corpus, initial, cfg.remove_overlaps);
    let after = evaluate_gothic_corpus(corpus, &current, cfg.remove_overlaps);

    let dump_sha256 = sha256_file(dump_path)?;
    let ref_font_sha256 = sha256_file(ref_font_path)?;
    let provenance = GothicTuneProvenance {
        dump_path: dump_path.display().to_string(),
        dump_sha256,
        ref_font_path: ref_font_path.display().to_string(),
        ref_font_sha256,
        tuning_glyphs: before.tuning.count,
        holdout_glyphs: before.holdout.count,
        kana_tuning_glyphs: before.kana_tuning.count,
        kana_holdout_glyphs: before.kana_holdout.count,
        scope: match cfg.scope {
            TuneScope::Full => "full".to_string(),
            TuneScope::WeightDensity => "weight-density".to_string(),
        },
        rounds: cfg.rounds,
        objective_before,
        objective_after: best_score,
    };

    Ok(GothicTuneResult {
        initial_params: *initial,
        tuned_params: current,
        provenance,
        before,
        after,
    })
}

struct GidReach {
    base_cps: Vec<char>,
    ivs_pairs: Vec<(char, char)>,
}

struct GothicAuditTarget {
    gid: GlyphId,
    ref_name: String,
    kage_name: String,
    match_kind: String,
    cp_str: String,
    unicode_block: String,
    is_ivs: bool,
    is_kana: bool,
    ref_advance_width: u16,
}

struct GothicAuditRow {
    gid: u32,
    ref_name: String,
    kage_name: String,
    match_kind: String,
    cp_str: String,
    unicode_block: String,
    is_ivs: bool,
    is_kana: bool,
    ref_advance_width: u16,
    stroke_count: usize,
    ref_count: usize,
    missing_ref_count: usize,
    truncated_depth: bool,
    used_99_stretch: bool,
    used_99_opt_stretch: bool,
    used_box_transform: bool,
    has_oob_coords: bool,
    eval: GothicGlyphEval,
    best_dx_kage: f64,
    best_dy_kage: f64,
    best_scale: f64,
    gen_bbox: [f64; 4],
    ref_bbox: [f64; 4],
}

enum GothicOutcome {
    RefEmpty,
    Evaluated(Box<GothicAuditRow>),
}

fn collect_gothic_audit_targets<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
) -> (Vec<GothicAuditTarget>, GothicCoverageSummary) {
    let rev_post = ref_font.reverse_post_names();
    let mut by_gid: BTreeMap<u32, GidReach> = BTreeMap::new();

    let mut cmap_cps = 0usize;
    for (ch, gid) in ref_font.codepoint_mappings() {
        cmap_cps += 1;
        by_gid
            .entry(gid.to_u32())
            .or_insert_with(|| GidReach {
                base_cps: Vec::new(),
                ivs_pairs: Vec::new(),
            })
            .base_cps
            .push(ch);
    }

    let mut ivs_mappings = 0usize;
    for (&base, variants) in ref_font.ivs_entries() {
        for &(vs, gid) in variants {
            ivs_mappings += 1;
            by_gid
                .entry(gid.to_u32())
                .or_insert_with(|| GidReach {
                    base_cps: Vec::new(),
                    ivs_pairs: Vec::new(),
                })
                .ivs_pairs
                .push((base, vs));
        }
    }

    let distinct_reachable_gids = by_gid.len();
    let mut targets = Vec::new();
    let mut match_kind_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut unmatched = 0usize;

    for (gid_u32, mut reach) in by_gid {
        reach.base_cps.sort_unstable();
        reach.base_cps.dedup();
        reach.ivs_pairs.sort_unstable();
        reach.ivs_pairs.dedup();

        let gid = GlyphId::new(gid_u32);
        let post_nm = rev_post.get(&gid).cloned().unwrap_or_default();

        let resolved = reach
            .base_cps
            .iter()
            .find_map(|&cp| {
                let kname = resolve_jp_kage_name(store, cp)?;
                let kind = if kname.ends_with("-j") {
                    "jp_j"
                } else {
                    "jp_base"
                };
                Some((
                    kname,
                    kind,
                    format!("U+{:04X}", cp as u32),
                    classify_block(cp).to_string(),
                    false,
                    is_kana_char(cp),
                    cp.to_string(),
                ))
            })
            .or_else(|| {
                reach.ivs_pairs.iter().find_map(|&(b, vs)| {
                    let kname = format!("u{:04x}-u{:04x}", b as u32, vs as u32);
                    store.get(&kname)?;
                    Some((
                        kname,
                        "ivs",
                        format!("U+{:04X}_U+{:04X}", b as u32, vs as u32),
                        classify_block(b).to_string(),
                        true,
                        is_kana_char(b),
                        b.to_string(),
                    ))
                })
            });

        if let Some((kage_name, kind, cp_str, unicode_block, is_ivs, is_kana, _label)) = resolved {
            *match_kind_counts.entry(kind.to_string()).or_insert(0) += 1;
            targets.push(GothicAuditTarget {
                gid,
                ref_name: if post_nm.is_empty() {
                    format!("gid{gid_u32}")
                } else {
                    post_nm
                },
                kage_name,
                match_kind: kind.to_string(),
                cp_str,
                unicode_block,
                is_ivs,
                is_kana,
                ref_advance_width: ref_font.advance_width(gid),
            });
        } else {
            unmatched += 1;
            *match_kind_counts.entry("unmatched".to_string()).or_insert(0) += 1;
        }
    }

    let summary = GothicCoverageSummary {
        source: "NotoSansCJKjp".to_string(),
        cmap_cps,
        ivs_mappings,
        distinct_reachable_gids,
        matched_total: targets.len(),
        evaluated: 0,
        ref_empty: 0,
        kage_empty: 0,
        with_missing_refs: 0,
        unmatched,
        match_kind_counts,
    };
    (targets, summary)
}

fn evaluate_gothic_audit_target<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    target: &GothicAuditTarget,
    opts: &GothicRenderOptions,
) -> Result<GothicOutcome, EvalError> {
    let ref_path = ref_font.extract_kage_outline(target.gid)?;
    if ref_path.elements().is_empty() {
        return Ok(GothicOutcome::RefEmpty);
    }
    let exp = expand_glyph(store, &target.kage_name, opts.max_depth);
    let ref_128 = rasterize_kage_path(&ref_path, 128);
    let ref_24 = rasterize_kage_path(&ref_path, 24);
    let (ink_ref, cx_r, cy_r, bw_r, bh_r, ref_bbox) = mask_geometry_kage(&ref_128, 128);
    let (cr_128, _) = count_enclosed_counters(&ref_128, 128);
    let (cr_24, _) = count_enclosed_counters(&ref_24, 24);

    if exp.strokes.is_empty() {
        let eval = GothicGlyphEval {
            id: target.kage_name.clone(),
            ref_name: target.ref_name.clone(),
            stratum: target.unicode_block.clone(),
            split: target.match_kind.clone(),
            label: target.cp_str.clone(),
            stroke_count: 0,
            is_kana: target.is_kana,
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            iou: 0.0,
            soft_iou: 0.0,
            aligned_iou: 0.0,
            chamfer_px: 128.0,
            hausdorff95_px: 128.0,
            ssim: 0.0,
            ink_gen: 0.0,
            ink_ref,
            ink_diff: -ink_ref,
            centroid_dx: 100.0 - cx_r,
            centroid_dy: 100.0 - cy_r,
            bbox_dw: -bw_r,
            bbox_dh: -bh_r,
            counters_gen_128: 0,
            counters_ref_128: cr_128,
            counters_gen_24: 0,
            counters_ref_24: cr_24,
            counter_preservation: if cr_128 == 0 && cr_24 == 0 { 1.0 } else { 0.0 },
            gap_cause: GapCause::KageStructure,
        };
        return Ok(GothicOutcome::Evaluated(Box::new(GothicAuditRow {
            gid: target.gid.to_u32(),
            ref_name: target.ref_name.clone(),
            kage_name: target.kage_name.clone(),
            match_kind: target.match_kind.clone(),
            cp_str: target.cp_str.clone(),
            unicode_block: target.unicode_block.clone(),
            is_ivs: target.is_ivs,
            is_kana: target.is_kana,
            ref_advance_width: target.ref_advance_width,
            stroke_count: 0,
            ref_count: exp.ref_count,
            missing_ref_count: exp.missing_refs.len(),
            truncated_depth: exp.truncated_depth,
            used_99_stretch: exp.used_99_stretch,
            used_99_opt_stretch: exp.used_99_opt_stretch,
            used_box_transform: exp.used_box_transform,
            has_oob_coords: false,
            eval,
            best_dx_kage: 0.0,
            best_dy_kage: 0.0,
            best_scale: 1.0,
            gen_bbox: [0.0; 4],
            ref_bbox,
        })));
    }

    let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
    let has_oob_coords = has_oob(&exp.strokes);
    let gen_path = render_gothic_strokes(&exp.strokes, opts).unwrap_or_default();
    let gen_128 = rasterize_kage_path(&gen_path, 128);
    let gen_24 = rasterize_kage_path(&gen_path, 24);

    let (iou, soft_iou) = compute_ious(&gen_128, &ref_128);
    let (chamfer_px, hausdorff95_px) = chamfer_and_hausdorff95(&gen_128, &ref_128, 128);
    let ssim = compute_ssim(&gen_128, &ref_128, 128);
    let (ink_gen, cx_g, cy_g, bw_g, bh_g, gen_bbox) = mask_geometry_kage(&gen_128, 128);
    let ink_diff = ink_gen - ink_ref;

    let (cg_128, _) = count_enclosed_counters(&gen_128, 128);
    let (cg_24, _) = count_enclosed_counters(&gen_24, 24);
    let pres_128 = if cr_128 > 0 {
        (cg_128.min(cr_128) as f64) / (cr_128 as f64)
    } else {
        1.0
    };
    let pres_24 = if cr_24 > 0 {
        (cg_24.min(cr_24) as f64) / (cr_24 as f64)
    } else {
        1.0
    };
    let counter_preservation = 0.6 * pres_128 + 0.4 * pres_24;
    let (aligned_iou, best_dx_kage, best_dy_kage, best_scale) =
        fast_aligned_iou_64(&gen_128, &ref_128, iou);
    let gap_cause = classify_gap_cause(iou, aligned_iou, chamfer_px, ink_diff);

    let eval = GothicGlyphEval {
        id: target.kage_name.clone(),
        ref_name: target.ref_name.clone(),
        stratum: target.unicode_block.clone(),
        split: target.match_kind.clone(),
        label: target.cp_str.clone(),
        stroke_count: exp.strokes.len(),
        is_kana: target.is_kana,
        has_quad,
        has_bend_otsu,
        has_cubic,
        has_vert_sweep,
        iou,
        soft_iou,
        aligned_iou,
        chamfer_px,
        hausdorff95_px,
        ssim,
        ink_gen,
        ink_ref,
        ink_diff,
        centroid_dx: cx_g - cx_r,
        centroid_dy: cy_g - cy_r,
        bbox_dw: bw_g - bw_r,
        bbox_dh: bh_g - bh_r,
        counters_gen_128: cg_128,
        counters_ref_128: cr_128,
        counters_gen_24: cg_24,
        counters_ref_24: cr_24,
        counter_preservation,
        gap_cause,
    };

    Ok(GothicOutcome::Evaluated(Box::new(GothicAuditRow {
        gid: target.gid.to_u32(),
        ref_name: target.ref_name.clone(),
        kage_name: target.kage_name.clone(),
        match_kind: target.match_kind.clone(),
        cp_str: target.cp_str.clone(),
        unicode_block: target.unicode_block.clone(),
        is_ivs: target.is_ivs,
        is_kana: target.is_kana,
        ref_advance_width: target.ref_advance_width,
        stroke_count: exp.strokes.len(),
        ref_count: exp.ref_count,
        missing_ref_count: exp.missing_refs.len(),
        truncated_depth: exp.truncated_depth,
        used_99_stretch: exp.used_99_stretch,
        used_99_opt_stretch: exp.used_99_opt_stretch,
        used_box_transform: exp.used_box_transform,
        has_oob_coords,
        eval,
        best_dx_kage,
        best_dy_kage,
        best_scale,
        gen_bbox,
        ref_bbox,
    })))
}

fn path_has_finite_nonempty_bounds(path: &BezPath) -> bool {
    if path.elements().is_empty() {
        return false;
    }
    let bbox = path.bounding_box();
    bbox.x0.is_finite()
        && bbox.y0.is_finite()
        && bbox.x1.is_finite()
        && bbox.y1.is_finite()
        && (bbox.width() > 0.0 || bbox.height() > 0.0)
}

fn write_tier1_sheet<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    opts: &GothicRenderOptions,
    out_dir: &Path,
    filename: &str,
    title: &str,
    selected: &[&GothicAuditRow],
) -> Result<(), EvalError> {
    let mut bufs = Vec::with_capacity(selected.len());
    for row in selected {
        let exp = expand_glyph(store, &row.kage_name, opts.max_depth);
        let gen_path = if exp.strokes.is_empty() {
            BezPath::new()
        } else {
            render_gothic_strokes(&exp.strokes, opts).unwrap_or_default()
        };
        let ref_path = ref_font.extract_kage_outline(GlyphId::new(row.gid))?;
        let g128 = rasterize_kage_path(&gen_path, 128);
        let r128 = rasterize_kage_path(&ref_path, 128);
        let g24 = rasterize_kage_path(&gen_path, 24);
        let r24 = rasterize_kage_path(&ref_path, 24);
        let label = format!(
            "{} ({})\nIOU={:.3} ALN={:.3}\n{}",
            row.kage_name,
            row.cp_str,
            row.eval.iou,
            row.eval.aligned_iou,
            row.eval.gap_cause.as_str()
        );
        bufs.push((label, g128, r128, g24, r24));
    }
    let sheet_rows: Vec<ContactSheetRow<'_>> = bufs
        .iter()
        .map(|(label, g128, r128, g24, r24)| ContactSheetRow {
            label: label.as_str(),
            gen_128: g128.as_slice(),
            ref_128: r128.as_slice(),
            gen_24: g24.as_slice(),
            ref_24: r24.as_slice(),
        })
        .collect();
    let (w, h, rgba) = render_contact_sheet(&sheet_rows, title);
    write_png_rgba(&out_dir.join(filename), w, h, &rgba)
}

/// Run the 2-tier Gothic audit:
/// - Tier 1: Full reference fit/gap audit across all codepoints/IVS in `ref_font` (Noto Sans CJK JP).
/// - Tier 2: Optional intrinsic Gothic structure/density/counter audit across all IPAmj/acgjm glyphs.
pub fn run_gothic_audit<S: GlyphStore + Sync>(
    store: &S,
    ref_font: &RefFont,
    ipamj: Option<&RefFont>,
    acgjm: Option<&RefFont>,
    params: &GothicParams,
    out_dir: &Path,
) -> Result<GothicAuditReport, EvalError> {
    fs::create_dir_all(out_dir)?;

    // Tier 1: Reference font fit/gap audit
    let (targets, mut cov) = collect_gothic_audit_targets(store, ref_font);
    let opts = GothicRenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps: false,
    };

    let outcomes: Vec<Result<GothicOutcome, EvalError>> = targets
        .par_iter()
        .map(|t| evaluate_gothic_audit_target(store, ref_font, t, &opts))
        .collect();

    let mut rows = Vec::with_capacity(targets.len());
    for res in outcomes {
        match res? {
            GothicOutcome::RefEmpty => cov.ref_empty += 1,
            GothicOutcome::Evaluated(row) => {
                if row.stroke_count == 0 {
                    cov.kage_empty += 1;
                }
                if row.missing_ref_count > 0 {
                    cov.with_missing_refs += 1;
                }
                cov.evaluated += 1;
                rows.push(*row);
            }
        }
    }
    rows.sort_by_key(|a| a.gid);

    let mut t1_tsv = BufWriter::new(File::create(out_dir.join("tier1_noto_per_glyph.tsv"))?);
    writeln!(
        t1_tsv,
        "gid\tref_name\tkage_name\tmatch_kind\tcp\tblock\tivs\tkana\tadv_w\tstrokes\tmissing_refs\ttrunc\toob\tiou\tsoft_iou\taligned_iou\tdx\tdy\tscale\tchamfer_px\th95_px\tssim\tink_gen\tink_ref\tink_diff\tcg_128\tcr_128\tcg_24\tcr_24\tcounter_pres\tcause"
    )?;
    for r in &rows {
        let e = &r.eval;
        writeln!(
            t1_tsv,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{:.4}\t{:.4}\t{:.2}\t{:.2}\t{:.2}\t{:.3}\t{:.3}\t{:.4}\t{:.4}\t{:.4}\t{:+.4}\t{}\t{}\t{}\t{}\t{:.3}\t{}",
            r.gid,
            r.ref_name,
            r.kage_name,
            r.match_kind,
            r.cp_str,
            r.unicode_block,
            r.is_ivs,
            r.is_kana,
            r.ref_advance_width,
            r.stroke_count,
            r.missing_ref_count,
            r.truncated_depth,
            r.has_oob_coords,
            e.iou,
            e.soft_iou,
            e.aligned_iou,
            r.best_dx_kage,
            r.best_dy_kage,
            r.best_scale,
            e.chamfer_px,
            e.hausdorff95_px,
            e.ssim,
            e.ink_gen,
            e.ink_ref,
            e.ink_diff,
            e.counters_gen_128,
            e.counters_ref_128,
            e.counters_gen_24,
            e.counters_ref_24,
            e.counter_preservation,
            e.gap_cause.as_str(),
        )?;
    }
    t1_tsv.flush()?;

    let mut tsv = BufWriter::new(File::create(out_dir.join("results.tsv"))?);
    writeln!(
        tsv,
        "source\tgid\tref_name\tkage_name\tmatch_kind\tcp\tunicode_block\tis_ivs\tref_advance_width\tstroke_count\tref_count\tmissing_ref_count\ttruncated_depth\tused_99_stretch\tused_99_opt_stretch\tused_box_transform\thas_quad\thas_bend_otsu\thas_cubic\thas_vert_sweep\thas_oob_coords\tiou\tsoft_iou\taligned_iou\tbest_dx_kage\tbest_dy_kage\tbest_scale\tchamfer_px\thausdorff95_px\tssim\tink_gen\tink_ref\tink_diff\tcentroid_dx\tcentroid_dy\tbbox_dw\tbbox_dh\tgen_x0\tgen_y0\tgen_x1\tgen_y1\tref_x0\tref_y0\tref_x1\tref_y1\tcounters_gen_128\tcounters_ref_128\tcounters_gen_24\tcounters_ref_24\tcounter_preservation\tgap_cause"
    )?;
    for r in &rows {
        let e = &r.eval;
        writeln!(
            tsv,
            "NotoSansCJKjp\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.5}\t{:.5}\t{:.5}\t{:.2}\t{:.2}\t{:.2}\t{:.3}\t{:.3}\t{:.5}\t{:.5}\t{:.5}\t{:+.5}\t{:+.3}\t{:+.3}\t{:+.4}\t{:+.4}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{:.2}\t{}\t{}\t{}\t{}\t{:.4}\t{}",
            r.gid,
            r.ref_name,
            r.kage_name,
            r.match_kind,
            r.cp_str,
            r.unicode_block,
            r.is_ivs as u8,
            r.ref_advance_width,
            r.stroke_count,
            r.ref_count,
            r.missing_ref_count,
            r.truncated_depth as u8,
            r.used_99_stretch as u8,
            r.used_99_opt_stretch as u8,
            r.used_box_transform as u8,
            e.has_quad as u8,
            e.has_bend_otsu as u8,
            e.has_cubic as u8,
            e.has_vert_sweep as u8,
            r.has_oob_coords as u8,
            e.iou,
            e.soft_iou,
            e.aligned_iou,
            r.best_dx_kage,
            r.best_dy_kage,
            r.best_scale,
            e.chamfer_px,
            e.hausdorff95_px,
            e.ssim,
            e.ink_gen,
            e.ink_ref,
            e.ink_diff,
            e.centroid_dx,
            e.centroid_dy,
            e.bbox_dw,
            e.bbox_dh,
            r.gen_bbox[0],
            r.gen_bbox[1],
            r.gen_bbox[2],
            r.gen_bbox[3],
            r.ref_bbox[0],
            r.ref_bbox[1],
            r.ref_bbox[2],
            r.ref_bbox[3],
            e.counters_gen_128,
            e.counters_ref_128,
            e.counters_gen_24,
            e.counters_ref_24,
            e.counter_preservation,
            e.gap_cause.as_str(),
        )?;
    }
    tsv.flush()?;

    let is_clean = |r: &GothicAuditRow| {
        r.stroke_count > 0 && r.missing_ref_count == 0 && !r.truncated_depth && !r.has_oob_coords
    };
    let is_kanji_block = |b: &str| {
        matches!(
            b,
            "CJK_URO" | "CJK_ExtA" | "CJK_Compat" | "CJK_SIP_TIP"
        )
    };
    let fullwidth_min_adv = (ref_font.units_per_em() * 0.75) as u16;
    let tier1_overall = summarize_gothic(rows.iter().filter(|r| is_clean(r)).map(|r| &r.eval));
    let tier1_fullwidth_all = summarize_gothic(
        rows.iter()
            .filter(|r| {
                is_clean(r)
                    && r.unicode_block != "ASCII"
                    && r.ref_advance_width >= fullwidth_min_adv
            })
            .map(|r| &r.eval),
    );
    let tier1_kanji = summarize_gothic(
        rows.iter()
            .filter(|r| {
                is_clean(r)
                    && is_kanji_block(&r.unicode_block)
                    && r.ref_advance_width >= fullwidth_min_adv
            })
            .map(|r| &r.eval),
    );
    let tier1_kana = summarize_gothic(
        rows.iter()
            .filter(|r| is_clean(r) && r.is_kana && r.ref_advance_width >= fullwidth_min_adv)
            .map(|r| &r.eval),
    );
    let tier1_high_density = summarize_gothic(
        rows.iter()
            .filter(|r| {
                is_clean(r) && r.stroke_count >= 13 && r.ref_advance_width >= fullwidth_min_adv
            })
            .map(|r| &r.eval),
    );
    let tier1_nonkanji = summarize_gothic(
        rows.iter()
            .filter(|r| is_clean(r) && !is_kanji_block(&r.unicode_block) && !r.is_kana)
            .map(|r| &r.eval),
    );

    let mut worst_kanji: Vec<&GothicAuditRow> = rows
        .iter()
        .filter(|r| {
            is_clean(r)
                && is_kanji_block(&r.unicode_block)
                && r.ref_advance_width >= fullwidth_min_adv
        })
        .collect();
    worst_kanji.sort_by(|a, b| a.eval.iou.total_cmp(&b.eval.iou));
    worst_kanji.truncate(20);
    write_tier1_sheet(
        store,
        ref_font,
        &opts,
        out_dir,
        "contact_worst_noto_kanji.png",
        "WORST NOTO SANS CJK JP KANJI (BY IOU)",
        &worst_kanji,
    )?;

    let mut worst_kana: Vec<&GothicAuditRow> = rows
        .iter()
        .filter(|r| is_clean(r) && r.is_kana && r.ref_advance_width >= fullwidth_min_adv)
        .collect();
    worst_kana.sort_by(|a, b| a.eval.iou.total_cmp(&b.eval.iou));
    worst_kana.truncate(20);
    write_tier1_sheet(
        store,
        ref_font,
        &opts,
        out_dir,
        "contact_worst_noto_kana.png",
        "WORST NOTO SANS CJK JP KANA (BY IOU)",
        &worst_kana,
    )?;

    let mut worst_aligned: Vec<&GothicAuditRow> = rows
        .iter()
        .filter(|r| {
            is_clean(r) && r.unicode_block != "ASCII" && r.ref_advance_width >= fullwidth_min_adv
        })
        .collect();
    worst_aligned.sort_by(|a, b| a.eval.aligned_iou.total_cmp(&b.eval.aligned_iou));
    worst_aligned.truncate(20);
    write_tier1_sheet(
        store,
        ref_font,
        &opts,
        out_dir,
        "contact_worst_noto_low_aligned.png",
        "WORST NOTO SANS CJK JP (BY ALIGNED IOU)",
        &worst_aligned,
    )?;

    // Tier 2: Optional intrinsic MJ/GJ Gothic structural, density & counter audit
    let mut tier2_targets: Vec<AuditTarget> = Vec::new();
    if let Some(ip) = ipamj {
        let (t, _) = collect_font_targets(store, ip, SourceSet::Ipamj, None);
        tier2_targets.extend(t);
    }
    if let Some(gj) = acgjm {
        let (t, _) = collect_font_targets(store, gj, SourceSet::Acgjm, None);
        tier2_targets.extend(t);
    }

    let tier2_intrinsic = if !tier2_targets.is_empty() {
        struct IntrinsicRow {
            source: &'static str,
            kage_name: String,
            cp_str: String,
            unicode_block: String,
            stroke_count: usize,
            missing_refs: usize,
            truncated_depth: bool,
            has_oob: bool,
            valid_path: bool,
            ink_gen: f64,
            cg_128: usize,
            cg_24: usize,
        }

        let i_rows: Vec<IntrinsicRow> = tier2_targets
            .par_iter()
            .map(|t| {
                let exp = expand_glyph(store, &t.kage_name, opts.max_depth);
                let src = match t.source {
                    SourceSet::Ipamj => "IPAmj",
                    SourceSet::Acgjm => "acgjm",
                };
                if exp.strokes.is_empty() {
                    return IntrinsicRow {
                        source: src,
                        kage_name: t.kage_name.clone(),
                        cp_str: t.cp_str.clone(),
                        unicode_block: t.unicode_block.clone(),
                        stroke_count: 0,
                        missing_refs: exp.missing_refs.len(),
                        truncated_depth: exp.truncated_depth,
                        has_oob: false,
                        valid_path: false,
                        ink_gen: 0.0,
                        cg_128: 0,
                        cg_24: 0,
                    };
                }
                let oob = has_oob(&exp.strokes);
                let path = render_gothic_strokes(&exp.strokes, &opts).unwrap_or_default();
                let valid_path = path_has_finite_nonempty_bounds(&path);
                let g128 = rasterize_kage_path(&path, 128);
                let g24 = rasterize_kage_path(&path, 24);
                let ink_gen = mask_ink_fraction(&g128);
                let (cg_128, _) = count_enclosed_counters(&g128, 128);
                let (cg_24, _) = count_enclosed_counters(&g24, 24);
                IntrinsicRow {
                    source: src,
                    kage_name: t.kage_name.clone(),
                    cp_str: t.cp_str.clone(),
                    unicode_block: t.unicode_block.clone(),
                    stroke_count: exp.strokes.len(),
                    missing_refs: exp.missing_refs.len(),
                    truncated_depth: exp.truncated_depth,
                    has_oob: oob,
                    valid_path,
                    ink_gen,
                    cg_128,
                    cg_24,
                }
            })
            .collect();

        let mut t2_tsv = BufWriter::new(File::create(out_dir.join("tier2_mj_gj_intrinsic.tsv"))?);
        writeln!(
            t2_tsv,
            "source\tkage_name\tcp\tblock\tstrokes\tmissing_refs\ttrunc\toob\tvalid_path\tink_gen\tcg_128\tcg_24"
        )?;
        for r in &i_rows {
            writeln!(
                t2_tsv,
                "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{}\t{}",
                r.source,
                r.kage_name,
                r.cp_str,
                r.unicode_block,
                r.stroke_count,
                r.missing_refs,
                r.truncated_depth,
                r.has_oob,
                r.valid_path,
                r.ink_gen,
                r.cg_128,
                r.cg_24
            )?;
        }
        t2_tsv.flush()?;

        let mut clean_rendered = 0usize;
        let mut kage_empty = 0usize;
        let mut with_missing_refs = 0usize;
        let mut truncated_depth = 0usize;
        let mut with_oob_coords = 0usize;
        let mut non_finite_or_empty_path = 0usize;
        let mut over_dark_count = 0usize;
        let mut clean_inks = Vec::new();
        let mut dense_count = 0usize;
        let mut dense_ink_sum = 0.0;
        let mut counters_128_nonzero = 0usize;
        let mut counters_24_retained = 0usize;

        for r in &i_rows {
            if r.stroke_count == 0 {
                kage_empty += 1;
                continue;
            }
            if r.missing_refs > 0 {
                with_missing_refs += 1;
            }
            if r.truncated_depth {
                truncated_depth += 1;
            }
            if r.has_oob {
                with_oob_coords += 1;
            }
            if !r.valid_path {
                non_finite_or_empty_path += 1;
            }
            if r.missing_refs == 0 && !r.truncated_depth && !r.has_oob && r.valid_path {
                clean_rendered += 1;
                clean_inks.push(r.ink_gen);
                if r.ink_gen > 0.55 {
                    over_dark_count += 1;
                }
                if r.stroke_count >= 13 {
                    dense_count += 1;
                    dense_ink_sum += r.ink_gen;
                }
                if r.cg_128 > 0 {
                    counters_128_nonzero += 1;
                    if r.cg_24 > 0 {
                        counters_24_retained += 1;
                    }
                }
            }
        }

        clean_inks.sort_by(f64::total_cmp);
        let mean_ink = if clean_inks.is_empty() {
            0.0
        } else {
            clean_inks.iter().sum::<f64>() / clean_inks.len() as f64
        };
        let p95_ink = clean_inks
            .get(((clean_inks.len().saturating_sub(1)) * 95) / 100)
            .copied()
            .unwrap_or(0.0);
        let max_ink = clean_inks.last().copied().unwrap_or(0.0);
        let dense_mean_ink = if dense_count > 0 {
            dense_ink_sum / dense_count as f64
        } else {
            0.0
        };
        let counter_24_retention_rate = if counters_128_nonzero > 0 {
            counters_24_retained as f64 / counters_128_nonzero as f64
        } else {
            1.0
        };

        Some(GothicIntrinsicAuditSummary {
            total_targets: i_rows.len(),
            clean_rendered,
            kage_empty,
            with_missing_refs,
            truncated_depth,
            with_oob_coords,
            non_finite_or_empty_path,
            mean_ink,
            p95_ink,
            max_ink,
            over_dark_count,
            dense_count,
            dense_mean_ink,
            counters_128_nonzero,
            counters_24_retained,
            counter_24_retention_rate,
        })
    } else {
        None
    };

    fs::write(
        out_dir.join("coverage.json"),
        serde_json::to_string_pretty(&serde_json::json!({
            "noto_sans_cjk_jp": &cov,
        }))?,
    )?;

    let report = GothicAuditReport {
        tier1_coverage: cov,
        tier1_overall,
        tier1_kanji,
        tier1_kana,
        tier1_high_density,
        tier1_nonkanji,
        tier1_fullwidth_all,
        tier2_intrinsic,
    };
    fs::write(
        out_dir.join("summary.json"),
        serde_json::to_string_pretty(&report)?,
    )?;

    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::MemoryGlyphStore;

    #[test]
    fn resolve_jp_kage_name_prefers_j_variant_then_base() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u6f22", "1:0:0:40:40:160:40");
        store.insert("u6f22-j", "1:0:0:42:42:158:42");
        store.insert("u3042", "7:0:7:60:40:60:90:50:150");

        assert_eq!(
            resolve_jp_kage_name(&store, '漢'),
            Some("u6f22-j".to_string())
        );
        assert_eq!(
            resolve_jp_kage_name(&store, 'あ'),
            Some("u3042".to_string())
        );
        assert_eq!(resolve_jp_kage_name(&store, '字'), None);
    }

    #[test]
    fn gothic_corpus_eval_scores_identical_mouth_high_and_detects_counters() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u53e3-j",
            "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
        );
        let entry = GothicCorpusEntry {
            id: "u53e3-j".into(),
            ref_name: "U+53E3".into(),
            stratum: "low".into(),
            split: "tuning".into(),
            label: "口".into(),
            strokes: expand_glyph(&store, "u53e3-j", 12).strokes,
            stroke_count: 4,
            is_kana: false,
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            ref_128: {
                let p = render_gothic_strokes(
                    &expand_glyph(&store, "u53e3-j", 12).strokes,
                    &GothicRenderOptions::default(),
                )
                .unwrap();
                rasterize_kage_path(&p, 128)
            },
            ref_24: {
                let p = render_gothic_strokes(
                    &expand_glyph(&store, "u53e3-j", 12).strokes,
                    &GothicRenderOptions::default(),
                )
                .unwrap();
                rasterize_kage_path(&p, 24)
            },
        };
        let corpus = GothicCorpus {
            entries: vec![entry],
            ivs_pairs: Vec::new(),
        };
        let rep = evaluate_gothic_corpus(&corpus, &GothicParams::default(), false);
        assert_eq!(rep.tuning.count, 1);
        assert!((rep.tuning.mean_iou - 1.0).abs() < 1e-6);
        assert_eq!(rep.items[0].counters_gen_128, 1);
        assert_eq!(rep.items[0].counters_gen_24, 1);
    }
}

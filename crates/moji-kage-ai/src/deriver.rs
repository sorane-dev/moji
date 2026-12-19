use std::time::Instant;

use moji_glyph_io::{ScriptHint, TargetGlyph};
use moji_kage_engine::FontStyle;
use moji_kage_format::GlyphStore as ComponentStore;
use moji_kage_format::doc::parse_kage_lossy;
use serde::{Deserialize, Serialize};

use crate::eval::{TriageStatus, evaluate_kage};
use crate::index::GlyphIndex;
use crate::optimizer::polish_final_mincho_v2;
#[cfg(feature = "burn-ml")]
use crate::optimizer::{OptimizeConfig, optimize_kage};
use crate::strategies::{
    DerivationStrategy, DerivedCandidate, RegionEmbedder, derive_component_compose,
    derive_skeleton_trace, derive_whole_glyph_edit,
};

#[cfg(feature = "burn-ml")]
use crate::neural::{GlyphEncoderNet, KageStrokeNet, features_to_tensor};
#[cfg(feature = "burn-ml")]
use burn::prelude::Device;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DerivationResult {
    pub target_id: String,
    pub script_hint: ScriptHint,
    pub best: DerivedCandidate,
    pub alternatives: Vec<DerivedCandidate>,
    pub elapsed_ms: u64,
}

pub struct HybridKageDeriver<'a> {
    pub index: &'a GlyphIndex,
    pub store: &'a dyn ComponentStore,
    pub style: FontStyle,
    #[cfg(feature = "burn-ml")]
    pub encoder_net: Option<&'a GlyphEncoderNet>,
    #[cfg(feature = "burn-ml")]
    pub stroke_net: Option<&'a KageStrokeNet>,
}

impl<'a> HybridKageDeriver<'a> {
    pub fn new(index: &'a GlyphIndex, store: &'a dyn ComponentStore, style: FontStyle) -> Self {
        Self {
            index,
            store,
            style,
            #[cfg(feature = "burn-ml")]
            encoder_net: None,
            #[cfg(feature = "burn-ml")]
            stroke_net: None,
        }
    }

    pub fn derive(&self, target: &TargetGlyph, top_k: usize) -> DerivationResult {
        self.derive_ranked(target, top_k, None)
    }

    pub fn derive_ranked(
        &self,
        target: &TargetGlyph,
        top_k: usize,
        ranker: Option<&crate::ReviewRanker>,
    ) -> DerivationResult {
        let t0 = Instant::now();
        let mut all_candidates = Vec::new();

        #[cfg(feature = "burn-ml")]
        let query_neural: Option<Vec<f32>> = self.encoder_net.map(|net| {
            let dev = Device::flex();
            let tensor = features_to_tensor(&target.features_64, &dev);
            net.embed_to_vec(tensor)
        });
        #[cfg(not(feature = "burn-ml"))]
        let query_neural: Option<Vec<f32>> = None;

        #[cfg(feature = "burn-ml")]
        let region_embed_fn = self.encoder_net.map(|net| {
            let dev = Device::flex();
            move |feat: &moji_glyph_io::GlyphFeatures| {
                let t = features_to_tensor(feat, &dev);
                net.embed_to_vec(t)
            }
        });
        #[cfg(feature = "burn-ml")]
        let region_embedder: Option<RegionEmbedder<'_>> =
            region_embed_fn.as_ref().map(|f| f as RegionEmbedder<'_>);
        #[cfg(not(feature = "burn-ml"))]
        let region_embedder: Option<RegionEmbedder<'_>> = None;

        // 1. Whole-glyph retrieval + residual stroke surgery
        all_candidates.extend(derive_whole_glyph_edit(
            target,
            self.index,
            self.store,
            query_neural.as_deref(),
            region_embedder,
            self.style,
        ));
        let best_wge_hc_iou = all_candidates
            .iter()
            .filter(|c| c.quality.status == TriageStatus::HighConfidence)
            .map(|c| c.quality.iou)
            .fold(0.0f32, f32::max);

        // 2. Structural spatial decomposition + positional `99:...` component composition
        let best_match = all_candidates
            .iter()
            .max_by(|a, b| a.quality.iou.total_cmp(&b.quality.iou));
        if best_wge_hc_iou < 0.84
            || best_match.is_some_and(|c| {
                c.quality.topology.errors() > 0
                    || c.quality.max_missing_blob > 18
                    || c.quality.max_extra_blob > 22
            })
        {
            all_candidates.extend(derive_component_compose(
                target,
                self.index,
                self.store,
                region_embedder,
                self.style,
            ));
        }

        // 3. Medial-axis skeleton tracing + Bezier/ornament fitting (essential for Kana & Kuzushiji)
        if best_wge_hc_iou < 0.86
            || target.curve_ratio >= 0.72
            || crate::skeleton_trace::effective_script_hint(target) != ScriptHint::Kanji
        {
            all_candidates.extend(derive_skeleton_trace(target, self.store, self.style));
        }

        // 4. Burn neural autoregressive stroke inference (when checkpoint loaded)
        #[cfg(feature = "burn-ml")]
        if let Some(stroke_net) = self.stroke_net {
            let any_hc = all_candidates
                .iter()
                .any(|c| c.quality.status == TriageStatus::HighConfidence);
            let best_iou_so_far = all_candidates
                .iter()
                .map(|c| c.quality.iou)
                .fold(0.0f32, f32::max);
            if !any_hc && best_iou_so_far < 0.74 {
                let raw_neural = stroke_net.decode_kage(&target.features_64, 22);
                if !raw_neural.entries.is_empty() {
                    let opt_cfg = OptimizeConfig {
                        style: self.style,
                        max_rounds: 2,
                        global_align: true,
                        optimize_components: false,
                        optimize_strokes: true,
                        optimize_ornaments: true,
                        prune_redundant_strokes: true,
                    };
                    let (opt_g, opt_q) = optimize_kage(target, &raw_neural, self.store, &opt_cfg);
                    let raw_q = evaluate_kage(target, &raw_neural, self.store, self.style);
                    if raw_q.composite_score > opt_q.composite_score {
                        all_candidates.push(DerivedCandidate {
                            strategy: DerivationStrategy::NeuralStroke,
                            kage: raw_neural.to_kage_string(),
                            source_reference: Some("KageStrokeNet_raw".into()),
                            quality: raw_q,
                        });
                    } else {
                        all_candidates.push(DerivedCandidate {
                            strategy: DerivationStrategy::NeuralStroke,
                            kage: opt_g.to_kage_string(),
                            source_reference: Some("KageStrokeNet+optimize".into()),
                            quality: opt_q,
                        });
                    }
                }
            }
        }

        // Deduplicate by canonical KAGE string and rank by composite score + structural MDL bonus
        all_candidates.sort_by(|a, b| {
            let sa = effective_rank_score(a);
            let sb = effective_rank_score(b);
            sb.partial_cmp(&sa).unwrap_or(std::cmp::Ordering::Equal)
        });

        let mut deduped: Vec<DerivedCandidate> = Vec::new();
        for cand in all_candidates {
            if cand.kage.trim().is_empty() {
                continue;
            }
            if !deduped.iter().any(|existing| existing.kage == cand.kage) {
                deduped.push(cand);
            }
            if deduped.len() >= top_k.max(4) {
                break;
            }
        }

        if deduped.is_empty() {
            let fallback = parse_kage_lossy("1:0:0:20:100:180:100").0;
            let q = evaluate_kage(target, &fallback, self.store, self.style);
            deduped.push(DerivedCandidate {
                strategy: DerivationStrategy::SkeletonTrace,
                kage: fallback.to_kage_string(),
                source_reference: Some("empty_fallback".into()),
                quality: q,
            });
        } else {
            let top_hc = deduped[0].quality.status == TriageStatus::HighConfidence;
            let top_rank = effective_rank_score(&deduped[0]);
            for (rank_idx, cand) in deduped.iter_mut().take(3).enumerate() {
                if rank_idx > 0 && top_hc && effective_rank_score(cand) + 0.035 < top_rank {
                    continue;
                }
                let (parsed, _) = parse_kage_lossy(&cand.kage);
                let (pol_g, pol_q) =
                    polish_final_mincho_v2(target, &parsed, self.store, self.style);
                let pol_kage = pol_g.to_kage_string();
                if pol_kage != cand.kage {
                    cand.kage = pol_kage;
                    cand.quality = pol_q;
                    match &mut cand.source_reference {
                        Some(src) if !src.ends_with("+v2pol") => src.push_str("+v2pol"),
                        None => cand.source_reference = Some("+v2pol".into()),
                        _ => {}
                    }
                }
            }
            // Rounding coordinates can open a counter. Rank the actual exported definitions.
            for cand in &mut deduped {
                let (glyph, _) = parse_kage_lossy(&cand.kage);
                cand.quality = evaluate_kage(target, &glyph, self.store, self.style);
            }
            deduped.sort_by(|a, b| {
                let sa = effective_rank_score(a);
                let sb = effective_rank_score(b);
                sb.partial_cmp(&sa).unwrap_or(std::cmp::Ordering::Equal)
            });
            let mut merged: Vec<DerivedCandidate> = Vec::with_capacity(deduped.len());
            for cand in deduped {
                if !merged.iter().any(|existing| existing.kage == cand.kage) {
                    merged.push(cand);
                }
            }
            if let Some(model) = ranker {
                rerank(&mut merged, model);
            }
            // Reuse placements from competing decompositions before inventing
            // strokes. Keep the original candidate available for inspection.
            if crate::effective_script_hint(target) == ScriptHint::Kanji
                && merged[0].quality.status != TriageStatus::HighConfidence
            {
                let parts: Vec<_> = merged
                    .iter()
                    .take(32)
                    .flat_map(|c| parse_kage_lossy(&c.kage).0.entries)
                    .filter(|e| matches!(e, moji_kage_format::doc::KageEntry::Component(c) if self.store.get(&c.name).is_some()))
                    .collect();
                let initial = parse_kage_lossy(&merged[0].kage).0;
                let (recon_raw, _, steps) =
                    crate::reconstruct(target, &initial, self.store, self.style, &parts, ranker);
                if !steps.is_empty() {
                    let (glyph, quality) =
                        crate::canonicalize_if_acceptable(target, &recon_raw, self.store, self.style);
                    if quality.naturalness.p0_count <= merged[0].quality.naturalness.p0_count
                        && (quality.composite_score >= merged[0].quality.composite_score
                            || quality.topology.errors() < merged[0].quality.topology.errors()
                            || quality.naturalness.p0_count
                                < merged[0].quality.naturalness.p0_count)
                    {
                        let mut candidate = merged[0].clone();
                        candidate.kage = glyph.to_kage_string();
                        candidate.quality = quality;
                        candidate
                            .source_reference
                            .get_or_insert_with(String::new)
                            .push_str("+reconstruct");
                        merged.retain(|c| c.kage != candidate.kage);
                        merged.insert(0, candidate);
                    }
                }
            }
            merged.truncate(top_k.max(1));
            deduped = merged;
        }

        let best = deduped.remove(0);
        DerivationResult {
            target_id: target.id.clone(),
            script_hint: target.script_hint,
            best,
            alternatives: deduped,
            elapsed_ms: t0.elapsed().as_millis() as u64,
        }
    }
}

pub fn effective_rank_score(c: &DerivedCandidate) -> f32 {
    let hc = c.quality.status == TriageStatus::HighConfidence;
    let p0 = c.quality.naturalness.p0_count;
    let mdl_scale = if hc { 1.0 } else { 0.45 };
    let mdl_bonus = match c.strategy {
        DerivationStrategy::ComponentCompose if c.quality.component_count >= 2 => {
            if p0 == 0 {
                0.018
            } else {
                0.011 * mdl_scale
            }
        }
        DerivationStrategy::ComponentCompose if c.quality.component_count == 1 => {
            if p0 == 0 {
                0.012
            } else {
                0.008 * mdl_scale
            }
        }
        DerivationStrategy::WholeGlyphEdit if c.quality.component_count >= 2 => {
            if p0 == 0 {
                0.018
            } else {
                0.011 * mdl_scale
            }
        }
        DerivationStrategy::WholeGlyphEdit if c.quality.component_count == 1 => {
            if p0 == 0 {
                0.012
            } else {
                0.007 * mdl_scale
            }
        }
        DerivationStrategy::WholeGlyphEdit if c.quality.stroke_count <= 36 => 0.003 * mdl_scale,
        _ => 0.0,
    };
    let triage_bonus = match c.quality.status {
        TriageStatus::HighConfidence => 0.016,
        TriageStatus::NeedsReview => 0.0,
        TriageStatus::Abstain => -0.025,
    };
    let p0_penalty = -0.045 * (p0.min(5) as f32);
    let clean_bonus = if p0 == 0 { 0.025 } else { 0.0 };
    let local_penalty = -0.025 * (c.quality.local_worst_tile_err - 0.30).max(0.0);
    c.quality.composite_score + mdl_bonus + triage_bonus + p0_penalty + clean_bonus + local_penalty
}

/// Only reorder near ties with the same review status and structure as the winner.
fn rerank(candidates: &mut [DerivedCandidate], model: &crate::ReviewRanker) {
    let Some(top) = candidates.first() else {
        return;
    };
    let base = model.preference(&top.quality);
    let slots: Vec<_> = candidates
        .iter()
        .enumerate()
        .filter_map(|(idx, c)| {
            (c.quality.status == top.quality.status
                && c.quality.topology == top.quality.topology
                && effective_rank_score(c) >= effective_rank_score(top) - 0.015)
                .then_some(idx)
        })
        .collect();
    let score = |c: &DerivedCandidate| {
        effective_rank_score(c) + 0.015 * (model.preference(&c.quality) - base).tanh()
    };
    for (pos, &slot) in slots.iter().enumerate() {
        let best = slots[pos..]
            .iter()
            .copied()
            .max_by(|&a, &b| {
                score(&candidates[a])
                    .total_cmp(&score(&candidates[b]))
                    .then(b.cmp(&a))
            })
            .unwrap();
        candidates.swap(slot, best);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::{ScriptHint, build_target_glyph};
    use moji_kage_format::MemoryGlyphStore;

    #[test]
    fn approved_pairs_reorder_close_candidates_only_within_the_same_triage() {
        let target = build_target_glyph(
            "fixture",
            vec![0.; 128 * 128],
            ScriptHint::Kanji,
            0.,
            0,
            false,
        );
        let mut q = evaluate_kage(
            &target,
            &parse_kage_lossy("").0,
            &MemoryGlyphStore::new(),
            FontStyle::Mincho,
        );
        q.tiny_stroke_count = 4;
        let mut chosen = q.clone();
        chosen.tiny_stroke_count = 0;
        chosen.composite_score -= 0.002;
        let model = crate::ReviewRanker::fit(&[(chosen.clone(), q.clone())]).unwrap();
        let candidate = |quality| DerivedCandidate {
            strategy: DerivationStrategy::SkeletonTrace,
            source_reference: None,
            kage: String::new(),
            quality,
        };
        let mut candidates = [candidate(q.clone()), candidate(chosen.clone())];
        rerank(&mut candidates, &model);
        assert_eq!(candidates[0].quality, chosen);
        chosen.status = TriageStatus::NeedsReview;
        chosen.composite_score += 0.016;
        let mut candidates = [candidate(q.clone()), candidate(chosen)];
        rerank(&mut candidates, &model);
        assert_eq!(candidates[0].quality, q);
    }
}

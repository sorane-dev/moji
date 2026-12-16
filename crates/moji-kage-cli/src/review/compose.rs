//! Forward proposed part identities through the same existing two-hand proof.
//! The learned prior can select which drafts to try. It cannot override a warning.
use super::{Result, Row, Setting, diagnostics, hash, print};
use moji_kage_ai::{
    CrossStyleEval, accepts_cross_style_edit,
    structure::{Draft, Fit, Reference, Trial},
};
use moji_kage_engine::{
    optical::{self, Pressure, Treatment},
    raster::rasterize_layers,
};
use moji_kage_format::{GlyphStore, expand_kage};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Query {
    figure: String,
    source: String,
    pub(super) drafts: Vec<Draft>,
}

pub(super) struct Run {
    pub(super) data: BTreeMap<String, Query>,
    pub(super) digest: String,
    pub(super) fit_count: usize,
    pub(super) print_count: usize,
}

impl Run {
    pub(super) fn load(path: &Path, fit_count: usize, print_count: usize) -> Result<Self> {
        if !(1..=64).contains(&fit_count) || !(1..=fit_count).contains(&print_count) {
            return Err("expected 1 <= print-count <= fit-count <= 64".into());
        }
        let bytes = fs::read(path)?;
        let mut data = BTreeMap::new();
        for s in std::str::from_utf8(&bytes)?.lines() {
            let q: Query = serde_json::from_str(s)?;
            if q.source.len() != 64
                || !(1..=512).contains(&q.drafts.len())
                || q.drafts
                    .iter()
                    .map(|d| &d.id)
                    .collect::<BTreeSet<_>>()
                    .len()
                    != q.drafts.len()
                || q.drafts.iter().any(|d| d.kage().is_none())
            {
                return Err(format!("invalid or duplicate placements for {}", q.figure).into());
            }
            if data.insert(q.figure.clone(), q).is_some() {
                return Err("duplicate query".into());
            }
        }
        if data.is_empty() {
            return Err("empty part queries".into());
        }
        Ok(Self {
            data,
            digest: hash(bytes),
            fit_count,
            print_count,
        })
    }
}

#[derive(Serialize)]
struct OptionProof {
    fit: Trial,
    #[serde(skip_serializing_if = "Option::is_none")]
    graft: Option<moji_kage_ai::structure::graft::Graft>,
    #[serde(skip_serializing_if = "Option::is_none")]
    spacing: Option<moji_kage_ai::structure::spacing::Spacing>,
    expanded: String,
    score: Value,
    passes_existing_rule: bool,
    tile: u32,
    proof: print::Report,
}

#[derive(Serialize)]
pub(super) struct Comparison {
    initial: Fit,
    #[serde(skip_serializing_if = "Option::is_none")]
    grafts_evaluated: Option<usize>,
    alternatives: Vec<OptionProof>,
}

impl Comparison {
    pub(super) fn outcome(&self) -> &'static str {
        self.alternatives
            .first()
            .map(|p| p.proof.outcome())
            .unwrap_or("no_match")
    }
}

// Scope the additional placements to this record only. Neither the original
// root nor the catalog is ever replaced. Names in drafts must refer to the
// source library. Changes to the catalog are detected by the source hash.
impl Setting {
    pub(super) fn compose<F>(
        &self,
        row: &mut Row,
        source: &[u8],
        base: &CrossStyleEval,
        assess: F,
        run: &Run,
    ) -> Result<()>
    where
        F: Fn(&str) -> Result<CrossStyleEval>,
    {
        let inputs = run.data.get(&row.figure).ok_or("missing parts request")?;
        if inputs.source != row.original {
            return Err("stale part proposal".into());
        }
        let target = Reference::new(source.to_vec(), 128).ok_or("missing print")?;
        let raw = self.store.get(&row.name).ok_or("missing baseline")?;
        let draw = |text: &str| {
            let e = expand_kage(&self.store, text, 12);
            if e.strokes.is_empty()
                || !e.cycle_refs.is_empty()
                || !e.missing_refs.is_empty()
                || e.truncated_depth
            {
                return None;
            }
            let items = optical::analyze(&e.strokes, &self.mp);
            let layers = Pressure::Regular.layers(&items, &self.mp, Treatment::Balanced);
            Some(rasterize_layers(layers.iter(), 128))
        };
        let initial = target
            .compare(&draw(raw).ok_or("incomplete original")?)
            .ok_or("size")?;
        let mut all = vec![];
        for draft in &inputs.drafts {
            if draft
                .parts
                .iter()
                .any(|p| !p.name.starts_with('u') || self.store.get(&p.name).is_none())
            {
                return Err(format!("invalid library reference in {}", draft.id).into());
            }
            let trial = target
                .refine(draft.clone(), &[], draw)
                .ok_or_else(|| format!("cannot expand {}", draft.id))?;
            all.push(trial);
        }
        row.tried = all.len();
        let rank = |a: &Trial| a.fitted.likeness + 0.24 * a.draft.confidence;
        all.sort_by(|a, b| rank(b).total_cmp(&rank(a)));
        let mut fits = Vec::new();
        for entry in all.into_iter().take(run.fit_count) {
            let trial = target
                .refine(entry.draft, &[6, 3, 2, 1, 1], draw)
                .ok_or("cannot adjust components")?;
            fits.push(trial);
        }
        fits.sort_by(|a, b| rank(b).total_cmp(&rank(a)));
        fits.truncate(run.print_count);
        let draw_copy = |strokes: &[moji_kage_format::ExpandedStroke]| {
            let items = optical::analyze(strokes, &self.mp);
            let layers = Pressure::Regular.layers(&items, &self.mp, Treatment::Balanced);
            rasterize_layers(layers.iter(), 128)
        };
        let name = &row.name;
        let cp = char::from_u32(row.cp).ok_or("invalid scalar")?;
        let gid = self
            .reference
            .glyph_id_by_char(cp)
            .ok_or("missing target")?;
        let path = self.reference.extract_kage_outline(gid)?;
        let reference = moji_kage_eval::rasterize_kage_path(&path, 128);
        let sheet = self.balance_prints.then(|| super::paper::Paper::new(&path));
        let copies = fits
            .iter()
            .map(|f| {
                self.spacing.and_then(|weight| {
                    let e = expand_kage(&self.store, &f.kage, 12);
                    if let Some(sheet) = &sheet {
                        target.fit_with_readback(
                            &e,
                            draw_copy,
                            weight,
                            Some(&|strokes| sheet.read(self, strokes)),
                        )
                    } else {
                        target.fit_spacing(&e, draw_copy, weight)
                    }
                })
            })
            .collect::<Vec<_>>();

        let mut choices: Vec<_> = (0..fits.len()).map(|j| (j, None)).collect();
        let mut grafts_evaluated = None;
        if let Some(limit) = self.graft_count {
            use moji_kage_ai::structure::graft;
            let e = expand_kage(&self.store, raw, 12);
            let mut proposals = Vec::new();
            let mut known = BTreeSet::new();
            for (j, (fit, copy)) in fits.iter().zip(&copies).enumerate() {
                let Some(copy) = copy else { continue };
                for edit in graft::propose(raw, &e, fit, copy) {
                    if !known.insert(edit.kage.clone()) {
                        continue;
                    }
                    let eval = assess(&edit.kage)?;
                    if accepts_cross_style_edit(base, base, &eval) {
                        let score = eval.mincho.composite_score;
                        proposals.push((j, score, edit));
                    }
                }
            }
            grafts_evaluated = Some(known.len());
            // Prefer simple repairs that pass the existing criteria.
            proposals.sort_by(|(_, a, x), (_, b, y)| {
                x.remove
                    .len()
                    .cmp(&y.remove.len())
                    .then_with(|| b.total_cmp(a))
            });
            choices.extend(
                proposals
                    .into_iter()
                    .take(usize::from(limit))
                    .map(|(j, _, g)| (j, Some(g))),
            );
        }
        let texts = std::iter::once(raw)
            .chain(choices.iter().map(|(j, g)| {
                g.as_ref()
                    .map(|a| a.kage.as_str())
                    .or_else(|| copies[*j].as_ref().map(|s| s.kage.as_str()))
                    .unwrap_or(&fits[*j].kage)
            }))
            .collect::<Vec<_>>();
        let reports = print::check(self, name, &texts, &reference, &path, &mut row.proof_files)?;
        if reports.len() != choices.len() {
            return Err("proof count".into());
        }
        let mut alternatives = vec![];
        for (i, ((j, graft), proof)) in choices.iter().zip(reports).enumerate() {
            let actual = texts[i + 1];
            let fit = fits[*j].clone();
            let spacing = copies[*j].clone();
            let test = assess(actual)?;
            let passes_existing_rule = accepts_cross_style_edit(base, base, &test);
            row.native += usize::from(passes_existing_rule);
            let expanded = hash(serde_json::to_vec(
                &expand_kage(&self.store, actual, 12).strokes,
            )?);
            alternatives.push(OptionProof {
                graft: graft.clone(),
                fit,
                spacing,
                expanded,
                score: diagnostics(&test),
                passes_existing_rule,
                tile: 0xe001 + i as u32,
                proof,
            });
        }
        row.composition = Some(Comparison {
            initial,
            grafts_evaluated,
            alternatives,
        });
        Ok(())
    }
}

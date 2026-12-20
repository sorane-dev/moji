use std::collections::{BTreeMap, HashSet};

use moji_kage_format::{ExpandedStroke, GlyphStore, expand_glyph};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::EvalError;
use crate::raster::rasterize_kage_path;
use crate::ref_font::RefFont;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
pub enum SourceSet {
    Ipamj,
    Acgjm,
}

#[derive(Debug, Clone)]
pub struct CorpusEntry {
    pub id: String,
    pub ref_name: String,
    pub source: SourceSet,
    pub split: String,
    pub label: String,
    pub strokes: Vec<ExpandedStroke>,
    pub stroke_count: usize,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub ref_128: Vec<u8>,
    pub ref_96: Vec<u8>,
    pub ref_24: Vec<u8>,
}

#[derive(Debug, Clone)]
pub struct IvsPair {
    pub base_char: String,
    pub glyph_a: String,
    pub glyph_b: String,
    pub strokes_a: Vec<ExpandedStroke>,
    pub strokes_b: Vec<ExpandedStroke>,
    pub ref_a_128: Vec<u8>,
    pub ref_b_128: Vec<u8>,
}

#[derive(Debug, Clone)]
pub struct Corpus {
    pub entries: Vec<CorpusEntry>,
    pub ivs_pairs: Vec<IvsPair>,
}

pub fn stroke_features(strokes: &[ExpandedStroke]) -> (bool, bool, bool, bool) {
    let mut has_quad = false;
    let mut has_bend_otsu = false;
    let mut has_cubic = false;
    let mut has_vert_sweep = false;
    for s in strokes {
        match s {
            ExpandedStroke::Straight { .. } | ExpandedStroke::FillShape { .. } => {}
            ExpandedStroke::QuadCurve { .. } => has_quad = true,
            ExpandedStroke::Bend { .. } | ExpandedStroke::OtsuCurve { .. } => has_bend_otsu = true,
            ExpandedStroke::CubicCurve { .. } => has_cubic = true,
            ExpandedStroke::VertSweep { .. } => has_vert_sweep = true,
        }
    }
    (has_quad, has_bend_otsu, has_cubic, has_vert_sweep)
}

fn density_bin(strokes: usize) -> usize {
    match strokes {
        0..=5 => 0,
        6..=10 => 1,
        11..=16 => 2,
        _ => 3,
    }
}

fn feature_stratum(strokes: &[ExpandedStroke]) -> usize {
    let (q, b, c, v) = stroke_features(strokes);
    let d = density_bin(strokes.len());
    let feat = if b {
        1
    } else if c {
        2
    } else if v {
        3
    } else if q {
        4
    } else {
        0
    };
    d * 5 + feat
}

struct RawCandidate {
    kage_name: String,
    ref_name: String,
    gid: skrifa::GlyphId,
    strokes: Vec<ExpandedStroke>,
    stratum: usize,
}

fn collect_stratified<S: GlyphStore + Sync>(
    store: &S,
    ref_font: &RefFont,
    pairs: Vec<(String, String, skrifa::GlyphId)>,
    source: SourceSet,
    tuning_n: usize,
    holdout_n: usize,
    used_ids: &mut HashSet<String>,
) -> Result<Vec<CorpusEntry>, EvalError> {
    // Downsample candidate list evenly if huge so expansion stays <1s while scanning across full range
    let cap = (tuning_n + holdout_n).max(1) * 10;
    let stride = (pairs.len() / cap.max(1)).max(1);
    let sampled: Vec<_> = pairs.into_iter().step_by(stride).take(cap * 2).collect();

    let expanded: Vec<RawCandidate> = sampled
        .into_par_iter()
        .filter_map(|(kage_name, ref_name, gid)| {
            let res = expand_glyph(store, &kage_name, 12);
            if res.strokes.is_empty() || !res.missing_refs.is_empty() || res.truncated_depth {
                return None;
            }
            let stratum = feature_stratum(&res.strokes);
            Some(RawCandidate {
                kage_name,
                ref_name,
                gid,
                strokes: res.strokes,
                stratum,
            })
        })
        .collect();

    let mut by_stratum: BTreeMap<usize, Vec<RawCandidate>> = BTreeMap::new();
    for c in expanded {
        by_stratum.entry(c.stratum).or_default().push(c);
    }

    // Round-robin pick across strata so tuning and holdout cover all stroke types & densities
    let mut selected_tuning = Vec::with_capacity(tuning_n);
    let mut selected_holdout = Vec::with_capacity(holdout_n);
    let mut iterators: Vec<std::vec::IntoIter<RawCandidate>> =
        by_stratum.into_values().map(Vec::into_iter).collect();

    let mut turn = 0usize;
    loop {
        if selected_tuning.len() >= tuning_n && selected_holdout.len() >= holdout_n {
            break;
        }
        let mut progressed = false;
        for it in iterators.iter_mut() {
            if selected_tuning.len() >= tuning_n && selected_holdout.len() >= holdout_n {
                break;
            }
            if let Some(cand) = it.next() {
                if !used_ids.insert(cand.kage_name.clone()) {
                    continue;
                }
                progressed = true;
                if turn.is_multiple_of(2) && selected_tuning.len() < tuning_n {
                    selected_tuning.push(cand);
                } else if selected_holdout.len() < holdout_n {
                    selected_holdout.push(cand);
                } else if selected_tuning.len() < tuning_n {
                    selected_tuning.push(cand);
                }
                turn += 1;
            }
        }
        if !progressed {
            break;
        }
    }

    let mut all_selected: Vec<(&str, RawCandidate)> = Vec::new();
    for c in selected_tuning {
        all_selected.push(("tuning", c));
    }
    for c in selected_holdout {
        all_selected.push(("holdout", c));
    }

    let mut out = Vec::with_capacity(all_selected.len());
    for (split, c) in all_selected {
        let ref_path = ref_font.extract_kage_outline(c.gid)?;
        if ref_path.elements().is_empty() {
            continue;
        }
        let ref_128 = rasterize_kage_path(&ref_path, 128);
        let ref_96 = rasterize_kage_path(&ref_path, 96);
        let ref_24 = rasterize_kage_path(&ref_path, 24);
        let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&c.strokes);
        let label = format!("{} ({})", c.kage_name, c.ref_name);
        out.push(CorpusEntry {
            id: c.kage_name,
            ref_name: c.ref_name,
            source,
            split: split.to_string(),
            label,
            stroke_count: c.strokes.len(),
            strokes: c.strokes,
            has_quad,
            has_bend_otsu,
            has_cubic,
            has_vert_sweep,
            ref_128,
            ref_96,
            ref_24,
        });
    }
    Ok(out)
}

/// Build a deterministic stratified corpus across IPAmj, acgjm, classic kanji specimens, and IVS pairs.
pub fn build_corpus<S: GlyphStore + Sync>(
    store: &S,
    ipamj: &RefFont,
    acgjm: Option<&RefFont>,
    ipamj_tuning: usize,
    ipamj_holdout: usize,
    acgjm_tuning: usize,
    acgjm_holdout: usize,
) -> Result<Corpus, EvalError> {
    let mut entries = Vec::new();
    let mut used_ids = HashSet::new();

    // 1. Classic kanji specimens (referenced against IPAmj)
    let specimen_chars: &[(char, &str)] = &[
        ('一', "U+4E00"),
        ('口', "U+53E3"),
        ('日', "U+65E5"),
        ('木', "U+6728"),
        ('水', "U+6C34"),
        ('心', "U+5FC3"),
        ('乙', "U+4E59"),
        ('力', "U+529B"),
        ('国', "U+56FD"),
        ('永', "U+6C38"),
        ('月', "U+6708"),
        ('鬱', "U+9B31"),
    ];
    let rev_ipamj = ipamj.reverse_post_names();
    for &(ch, ulabel) in specimen_chars {
        let Some(gid) = ipamj.glyph_id_by_char(ch) else {
            continue;
        };
        let Some(mj_name) = rev_ipamj.get(&gid) else {
            continue;
        };
        let kage_name = if let Some(rest) = mj_name.strip_prefix("mj") {
            let candidate = format!("jmj-{rest}");
            if store.get(&candidate).is_some() {
                candidate
            } else {
                format!("u{:04x}-j", ch as u32)
            }
        } else {
            format!("u{:04x}-j", ch as u32)
        };
        let exp = expand_glyph(store, &kage_name, 12);
        if exp.strokes.is_empty() || !exp.missing_refs.is_empty() {
            continue;
        }
        let ref_path = ipamj.extract_kage_outline(gid)?;
        if ref_path.elements().is_empty() {
            continue;
        }
        used_ids.insert(kage_name.clone());
        let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
        entries.push(CorpusEntry {
            id: kage_name,
            ref_name: mj_name.clone(),
            source: SourceSet::Ipamj,
            split: "specimen".into(),
            label: format!("{ulabel} {mj_name}"),
            stroke_count: exp.strokes.len(),
            strokes: exp.strokes,
            has_quad,
            has_bend_otsu,
            has_cubic,
            has_vert_sweep,
            ref_128: rasterize_kage_path(&ref_path, 128),
            ref_96: rasterize_kage_path(&ref_path, 96),
            ref_24: rasterize_kage_path(&ref_path, 24),
        });
    }

    // 2. IPAmj stratified tuning + holdout
    let mut mj_pairs: Vec<(String, String, skrifa::GlyphId)> = ipamj
        .post_names()
        .filter_map(|(post_nm, gid)| {
            let rest = post_nm.strip_prefix("mj")?;
            if rest.len() == 6 && rest.chars().all(|c| c.is_ascii_digit()) {
                let kage_name = format!("jmj-{rest}");
                if store.get(&kage_name).is_some() {
                    return Some((kage_name, post_nm.to_string(), gid));
                }
            }
            None
        })
        .collect();
    mj_pairs.sort_by(|a, b| a.0.cmp(&b.0));
    entries.extend(collect_stratified(
        store,
        ipamj,
        mj_pairs,
        SourceSet::Ipamj,
        ipamj_tuning,
        ipamj_holdout,
        &mut used_ids,
    )?);

    // 3. acgjm stratified tuning + holdout
    if let Some(gj_font) = acgjm {
        let mut gj_pairs: Vec<(String, String, skrifa::GlyphId)> = gj_font
            .post_names()
            .filter_map(|(post_nm, gid)| {
                let rest = post_nm.strip_prefix("gj")?;
                if rest.len() == 6 && rest.chars().all(|c| c.is_ascii_digit()) {
                    let kage_name = format!("jgj-{rest}");
                    if store.get(&kage_name).is_some() {
                        return Some((kage_name, post_nm.to_string(), gid));
                    }
                }
                None
            })
            .collect();
        gj_pairs.sort_by(|a, b| a.0.cmp(&b.0));
        entries.extend(collect_stratified(
            store,
            gj_font,
            gj_pairs,
            SourceSet::Acgjm,
            acgjm_tuning,
            acgjm_holdout,
            &mut used_ids,
        )?);
    }

    // 4. IVS discrimination pairs from IPAmj (strided across Unicode, up to 60 pairs)
    let mut ivs_bases: Vec<char> = ipamj.ivs_entries().keys().copied().collect();
    ivs_bases.sort();
    let mut ivs_pairs = Vec::new();
    let mut seen_ivs_bases = HashSet::new();
    let try_collect_ivs = |base: char, ivs_pairs: &mut Vec<IvsPair>| -> Result<(), EvalError> {
        let vars = &ipamj.ivs_entries()[&base];
        if vars.len() < 2 {
            return Ok(());
        }
        let mut matched = Vec::new();
        for &(_vs, gid) in vars {
            if let Some(mj_name) = rev_ipamj.get(&gid)
                && let Some(rest) = mj_name.strip_prefix("mj")
                && rest.len() == 6
                && rest.chars().all(|c| c.is_ascii_digit())
            {
                let kage_name = format!("jmj-{rest}");
                let exp = expand_glyph(store, &kage_name, 12);
                if !exp.strokes.is_empty() && exp.missing_refs.is_empty() {
                    matched.push((kage_name, gid, exp.strokes));
                    if matched.len() == 2 {
                        break;
                    }
                }
            }
        }
        if matched.len() == 2 && matched[0].0 != matched[1].0 {
            let (ka, ga, sa) = &matched[0];
            let (kb, gb, sb) = &matched[1];
            let pa = ipamj.extract_kage_outline(*ga)?;
            let pb = ipamj.extract_kage_outline(*gb)?;
            if pa.elements().is_empty() || pb.elements().is_empty() {
                return Ok(());
            }
            ivs_pairs.push(IvsPair {
                base_char: format!("U+{:04X}", base as u32),
                glyph_a: ka.clone(),
                glyph_b: kb.clone(),
                strokes_a: sa.clone(),
                strokes_b: sb.clone(),
                ref_a_128: rasterize_kage_path(&pa, 128),
                ref_b_128: rasterize_kage_path(&pb, 128),
            });
        }
        Ok(())
    };
    let ivs_stride = (ivs_bases.len() / 180).max(1);
    for &base in ivs_bases.iter().step_by(ivs_stride) {
        if ivs_pairs.len() >= 60 {
            break;
        }
        seen_ivs_bases.insert(base);
        try_collect_ivs(base, &mut ivs_pairs)?;
    }
    if ivs_pairs.len() < 60 {
        for &base in &ivs_bases {
            if ivs_pairs.len() >= 60 {
                break;
            }
            if !seen_ivs_bases.insert(base) {
                continue;
            }
            try_collect_ivs(base, &mut ivs_pairs)?;
        }
    }

    Ok(Corpus { entries, ivs_pairs })
}

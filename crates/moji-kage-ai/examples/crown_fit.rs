//! Offline fitter for scripts/crown_search.py. Only --oracle accepts held-out definitions for evaluation.
use moji_glyph_io::{ScriptHint, build_target_glyph, encode_ink_to_png_data_url};
use moji_kage_ai::{OptimizeConfig, QualityReport, evaluate_kage, optimize_kage};
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{KageEntry, KageGlyph, expand_doc_glyph, parse_kage_doc},
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::io::{self, BufRead};

#[path = "crown_fit/missing.rs"]
mod missing;
#[path = "crown_fit/oracle.rs"]
mod oracle;
#[path = "crown_fit/pair.rs"]
mod pair;
#[path = "crown_fit/spacing.rs"]
mod spacing;
#[path = "crown_fit/strokes.rs"]
mod strokes;
#[path = "crown_fit/transfer.rs"]
mod transfer;

#[derive(Deserialize)]
struct Job {
    id: String,
    prior: Option<String>,
    transfer: Option<transfer::Transfer>,
    ink: Vec<u8>,
    crown: String,
    bar: u8,
    cut: u8,
    body: String,
    deps: BTreeMap<String, String>,
}

fn seed(job: &Job, top: f32, height: f32) -> Option<KageGlyph> {
    // Both crown templates have their crossbar at y=39 on a 200-unit canvas.
    let y = (f32::from(job.bar) + 1.) * 200. / 128. - 39. * height / 200.;
    let mut glyph =
        parse_kage_doc(&format!("99:0:0:0:{y}:200:{}:{}", y + height, job.crown)).ok()?;
    let body = parse_kage_doc(job.deps.get(&job.body)?).ok()?;
    // Leave mixed stroke/component definitions intact behind a single reference.
    // A shallow composite such as 晴 may instead move 日 and 青 independently.
    if (2..=3).contains(&body.entries.len()) && body.component_count() == body.entries.len() {
        for mut e in body.entries {
            if let KageEntry::Component(c) = &mut e {
                c.y1 = top + c.y1 * (200. - top) / 200.;
                c.y2 = top + c.y2 * (200. - top) / 200.;
            }
            glyph.entries.push(e);
        }
    } else {
        glyph.entries.extend(
            parse_kage_doc(&format!("99:0:0:0:{top}:200:200:{}", job.body))
                .ok()?
                .entries,
        );
    }
    Some(glyph)
}

fn errors(q: &QualityReport) -> usize {
    q.topology.errors() + q.connectivity.breaks + q.connectivity.joins
}

fn neighbors(glyph: &KageGlyph) -> bool {
    matches!(&glyph.entries[..], [_, KageEntry::Component(l), KageEntry::Component(r)]
        if r.x1 + r.x2 - l.x1 - l.x2 > (r.y1 + r.y2 - l.y1 - l.y2).abs())
}

fn fit(job: &Job) -> Option<Value> {
    if job.ink.len() != 128 * 128 {
        return None;
    }
    let mut store = MemoryGlyphStore::new();
    if job.transfer.is_some() {
        store.ignore_version = false;
    }
    for (k, v) in &job.deps {
        store.insert(k, v);
    }
    let target = build_target_glyph(
        &job.id,
        job.ink.iter().map(|&v| f32::from(v) / 255.).collect(),
        ScriptHint::Kanji,
        0.4,
        1,
        false,
    );
    if let Some(raw) = &job.prior {
        if let Some(request) = &job.transfer {
            return transfer::fit(request, raw, &target, &store);
        }
        return spacing::refine(raw, &target, &store);
    }
    let cfg = OptimizeConfig {
        max_rounds: 3,
        optimize_strokes: false,
        optimize_ornaments: false,
        prune_redundant_strokes: false,
        ..Default::default()
    };
    let assess = |candidate: &KageGlyph| {
        // Use exactly the serialized boxes for both ranking and the report.
        let glyph = parse_kage_doc(&candidate.to_kage_string()).ok()?;
        let q = evaluate_kage(&target, &glyph, &store, FontStyle::Mincho);
        Some((glyph, q))
    };
    let top = f32::from(job.cut) * 200. / 128. - 9.;
    let mut trials = Vec::new();
    for (offset, h) in [(0., 152.), (-6., 172.), (6., 124.)] {
        let initial = seed(job, top + offset, h)?;
        let expanded = expand_doc_glyph(&initial, &store, 12);
        if expanded.strokes.is_empty()
            || expanded.truncated_depth
            || !expanded.missing_refs.is_empty()
        {
            return None;
        }
        let (candidate, _) = optimize_kage(&target, &initial, &store, &cfg);
        trials.push(assess(&candidate)?);
    }
    // Prioritize structure within a limited range of visually plausible fits.
    let floor = trials.iter().map(|t| t.1.iou).fold(0., f32::max) - 0.14;
    let better = |a: &QualityReport, b: &QualityReport| {
        a.iou >= floor && (errors(a) < errors(b) || (errors(a) == errors(b) && a.iou > b.iou))
    };
    let mut best = trials
        .iter()
        .filter(|t| t.1.iou >= floor)
        .cloned()
        .reduce(|a, b| if better(&b.1, &a.1) { b } else { a })?;
    let original = best.1.clone();
    if errors(&original) > 0 {
        // Shorten the crown around its crossbar, leaving room above the body.
        for (base, _) in &trials {
            for dy in [0., 4., 8.] {
                let mut alt = base.clone();
                for (i, e) in alt.entries.iter_mut().enumerate() {
                    if let KageEntry::Component(c) = e {
                        if i == 0 {
                            c.y1 += 8.;
                            c.y2 -= 32.;
                        } else {
                            c.y1 += dy;
                        }
                    }
                }
                let pair = assess(&alt)?;
                if better(&pair.1, &best.1) {
                    best = pair;
                }
            }
        }
    }
    // Refine the editable component boxes, never individual strokes.
    for step in [5., 2., 1.] {
        if best.1.connectivity.joins > 0 && neighbors(&best.0) {
            // A simultaneous move can separate two neighbors where moving
            // either one alone would still leave them joined.
            let base = best.0.clone();
            for gap in [step, 2. * step] {
                for dy in [0., step, 2. * step] {
                    let mut alt = base.clone();
                    for (i, e) in alt.entries.iter_mut().enumerate().skip(1) {
                        if let KageEntry::Component(c) = e {
                            if i == 1 {
                                c.x2 -= gap;
                            } else {
                                c.x1 += gap;
                            }
                            c.y1 += dy;
                        }
                    }
                    let pair = assess(&alt)?;
                    if better(&pair.1, &best.1) {
                        best = pair;
                    }
                }
            }
        }
        for i in 0..best.0.entries.len() {
            for axis in 0..4 {
                let base = best.0.clone();
                for sign in [-1., 1.] {
                    let mut alt = base.clone();
                    if let KageEntry::Component(c) = &mut alt.entries[i] {
                        let coord = [&mut c.x1, &mut c.y1, &mut c.x2, &mut c.y2];
                        *coord[axis] += sign * step;
                    }
                    let pair = assess(&alt)?;
                    if better(&pair.1, &best.1) {
                        best = pair;
                    }
                }
            }
        }
    }
    let (glyph, q) = best;
    let ink = rasterize_doc_glyph(&glyph, &store, StyleParams::for_style(cfg.style), 128);
    let png = |ink: &[f32]| encode_ink_to_png_data_url(ink, 128, [26, 35, 32]);
    Some(
        json!({"kage": glyph.to_kage_string(), "before": original, "quality": q,
        "image":png(&ink), "reference":png(&target.features_128.ink)}),
    )
}

fn main() -> io::Result<()> {
    match std::env::args().nth(1).as_deref() {
        Some("--pair") => return strokes::run(strokes::Mode::Pair),
        Some("--oracle") => return strokes::run(strokes::Mode::Oracle),
        Some("--strokes") => return strokes::run(strokes::Mode::Adjust),
        Some("--missing") => return strokes::run(strokes::Mode::Missing),
        Some("--rank") => return strokes::run(strokes::Mode::Rank),
        _ => (),
    }
    let mut lines = io::stdin().lock().lines();
    loop {
        let batch = lines.by_ref().take(32).collect::<Result<Vec<_>, _>>()?;
        if batch.is_empty() {
            return Ok(());
        }
        let jobs = batch
            .iter()
            .map(|s| serde_json::from_str::<Job>(s))
            .collect::<Result<Vec<_>, _>>()?;
        let results: Vec<_> = jobs
            .par_iter()
            .map(|j| json!({"id":j.id,"fit":fit(j)}))
            .collect();
        for r in results {
            println!("{r}");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample(raw: &str) -> Job {
        Job {
            id: "test".into(),
            prior: None,
            transfer: None,
            ink: vec![0; 128 * 128],
            crown: "crown".into(),
            bar: 20,
            cut: 30,
            body: "body".into(),
            deps: BTreeMap::from([
                ("crown".into(), "1:0:0:13:39:187:39".into()),
                ("body".into(), raw.into()),
            ]),
        }
    }

    #[test]
    fn preserve_versions_and_stretch_when_moving_children() {
        let job = sample("99:0:0:0:0:100:200:left@3:0:5:0$99:0:0:100:0:200:200:right");
        let glyph = seed(&job, 40., 150.).unwrap();
        assert!(neighbors(&glyph));
        assert_eq!(glyph.component_count(), 3);
        let KageEntry::Component(left) = &glyph.entries[1] else {
            panic!()
        };
        assert_eq!(left.name, "left@3");
        assert_eq!((left.y1, left.y2), (40., 200.));
        assert_eq!(left.stretch, Some([0., 5., 0.]));
        assert!(fit(&job).is_none()); // Unresolved references must not yield a partial draft.
    }

    #[test]
    fn keep_mixed_body_as_one_reference() {
        let job = sample("1:0:0:10:40:40:50$99:0:0:30:0:200:200:right");
        let glyph = seed(&job, 40., 150.).unwrap();
        assert_eq!(glyph.component_count(), 2);
        assert!(glyph.to_kage_string().ends_with(":body"));
    }
}

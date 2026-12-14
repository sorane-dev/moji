//! A draft has an editable skeleton and a separate optical program.
//! TTF and SVG share the same outlines.
use crate::{
    draft::{Controls, Mode, Plan, Proposal, combine},
    expand, jp_name,
    measure::Metrics,
    model::Designer,
    profile::{Profile, standard},
};
use kurbo::BezPath;
use moji_kage_engine::{StyleParams, rasterize_path_u8, to_svg_path};
use moji_kage_font::{FontBuildOptions, GlyphEntry, build_ttf};
use moji_kage_format::{
    GlyphStore,
    doc::{KageEntry, KageGlyph, KageStroke},
};
use serde::Serialize;

#[derive(Serialize)]
pub struct Proof {
    pub source: String,
    pub kage: String,
    pub flat_kage: String,
    pub controls: Controls,
    pub groups: Vec<usize>,
    pub topology: [usize; 2],
    pub standard_topology: [usize; 2],
    pub contact_risks: Vec<[usize; 2]>,
    pub clearance: Option<i32>,
    pub component_gaps: Vec<i32>,
    pub profile: Profile,
    pub plan: Plan,
    pub strokes: Vec<KageStroke>,
    pub standard: Metrics,
    pub calibrated: Metrics,
    pub measured: Metrics,
    pub paths: Vec<String>,
    pub skeleton: Vec<String>,
    pub baseline: String,
}

pub fn resolve(db: &impl GlyphStore, ch: char) -> Result<(String, String), String> {
    let key =
        jp_name(db, ch).ok_or_else(|| format!("辞書にありません {ch} U+{:04X}", ch as u32))?;
    Ok((key.clone(), db.get(&key).unwrap().into()))
}

/// Omit the proof sheet, SVG strings and diagnostics for long runs of type.
pub fn outline(
    db: &impl GlyphStore,
    raw: &str,
    model: &Designer,
    p: Profile,
    c: &Controls,
) -> Result<BezPath, String> {
    p.check()?;
    let g = expand(db, raw)?;
    let d = Proposal::new(&g, p, model, c.seed).draft(Mode::Flow, c)?;
    Ok(combine(&d.paths))
}

pub fn proof(
    db: &impl GlyphStore,
    input: (String, String),
    model: &Designer,
    profile: Profile,
    controls: Controls,
) -> Result<(Proof, BezPath), String> {
    let (source, kage) = input;
    profile.check()?;
    let g = expand(db, &kage)?;
    let baseline = standard(
        &g,
        if profile.mincho {
            StyleParams::mincho()
        } else {
            StyleParams::gothic()
        },
    );
    let proposal = Proposal::new(&g, profile, model, controls.seed);
    let draft = proposal.draft(Mode::Flow, &controls)?;
    let path = combine(&draft.paths);
    let ink = rasterize_path_u8(&path, 200);
    let original = rasterize_path_u8(&baseline, 200);
    let component_gaps = if source.starts_with(['⿰', '⿱']) {
        crate::layout::component_gaps(&source, &draft.paths, &g.source_entry_indices)?
    } else {
        vec![]
    };
    let clearance = component_gaps.iter().copied().min();
    let strokes: Vec<_> = g
        .strokes
        .iter()
        .map(KageStroke::from_expanded_stroke)
        .collect();
    let flat = KageGlyph {
        entries: strokes.iter().cloned().map(KageEntry::Stroke).collect(),
    };
    let calibrated = proposal.base;
    let contact_risks = crate::spacing::contacts(&draft.paths, &proposal.connections);
    let proof = Proof {
        flat_kage: flat.to_kage_string(),
        groups: g.source_entry_indices,
        topology: crate::measure::topology(&ink),
        standard_topology: crate::measure::topology(&original),
        calibrated,
        contact_risks,
        clearance,
        component_gaps,
        source,
        kage,
        controls,
        profile,
        plan: draft.plan,
        strokes,
        measured: Metrics::measure(&ink),
        standard: Metrics::measure(&original),
        paths: draft.paths.iter().map(to_svg_path).collect(),
        skeleton: draft.skeleton.iter().map(to_svg_path).collect(),
        baseline: to_svg_path(&baseline),
    };
    Ok((proof, path))
}

pub fn entry(ch: char, path: BezPath) -> GlyphEntry {
    GlyphEntry {
        name: format!("u{:04X}", ch as u32),
        path,
        codepoints: vec![ch],
        advance_width: None,
        advance_height: None,
        has_overlaps: Some(true),
    }
}

pub fn typeface(
    entries: &[GlyphEntry],
    profile: Profile,
    controls: &Controls,
) -> Result<Vec<u8>, String> {
    let mincho = profile.mincho;
    // Give each specimen a distinct name so unrelated single-glyph drafts do
    // not silently replace each other in a font menu.
    let mut id = 2166136261_u32;
    let mut hash = |bytes: &[u8]| {
        for b in bytes {
            id = (id ^ u32::from(*b)).wrapping_mul(16777619);
        }
    };
    hash(&serde_json::to_vec(&(profile, controls)).map_err(|e| e.to_string())?);
    for e in entries {
        hash(e.name.as_bytes());
        hash(to_svg_path(&e.path).as_bytes());
    }
    let weight = match profile.vertical * controls.vertical {
        v if v >= 20. => 700,
        v if v >= 16. => 500,
        v if v < 11. => 300,
        _ => 400,
    };
    let opts=FontBuildOptions {
        weight_class:weight,
        family_name:format!("Moji Draft {} {id:08X}",if mincho {"Mincho"} else {"Gothic"}),
        family_name_ja:Some(format!("作字試作 {} {id:08X}",if mincho {"明朝"} else {"ゴシック"})),
        designer:Some("moji-type-lab".into()),
        copyright:"Moji Type Lab. GlyphWiki data Copyright 2009 GlyphWiki Project.".into(),
        license_description:"Experimental output. GlyphWiki data may be used, copied and distributed with or without modification, without warranty. Custom input retains its own terms.".into(),
        license_url:None,
        ..Default::default()
    };
    build_ttf(entries, &[], &opts).map_err(|e| e.to_string())
}

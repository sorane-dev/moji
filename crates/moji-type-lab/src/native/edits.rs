//! Replay browser adjustments on the original character only. Rebuild the
//! outline and check both the root and the expanded drawing order, so that a
//! change deep in the dictionary cannot silently reassign a per-stroke edit.
use moji_kage_format::{
    GlyphStore,
    doc::{KageEntry, KageGlyph, KageStroke},
};
use moji_type_lab::{draft::Controls, expand, profile::Profile};
use serde::Deserialize;
use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
};

#[derive(Deserialize)]
struct Design {
    format: String,
    versions: Versions,
    request: Request,
    proof: Skeleton,
}
#[derive(Deserialize)]
struct Versions {
    optics: String,
}
#[derive(Deserialize)]
struct Request {
    kind: String,
    text: String,
    profile: Profile,
    controls: Controls,
}
#[derive(Deserialize)]
struct Skeleton {
    kage: String,
    flat_kage: String,
}

fn read(path: &Path, model: &str) -> Result<Design, String> {
    let bytes = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    if bytes.len() > 3_000_000 {
        return Err("design exceeds 3 MB".into());
    }
    let d: Design =
        serde_json::from_slice(&bytes).map_err(|e| format!("{}: {e}", path.display()))?;
    if d.format != "moji-type-lab/1" || d.versions.optics != model {
        return Err(format!(
            "incompatible design version or model in {}",
            path.display()
        ));
    }
    d.request.profile.check()?;
    Ok(d)
}

pub fn settings(path: &Path, model: &str) -> Result<(Profile, Controls), String> {
    let mut r = read(path, model)?.request;
    r.controls.clear_local();
    r.controls.check(0)?;
    Ok((r.profile, r.controls))
}

pub fn load(
    paths: &[PathBuf],
    db: &impl GlyphStore,
    inputs: &[(char, (String, String))],
    model: &str,
    profile: Profile,
) -> Result<BTreeMap<char, Controls>, String> {
    let mut edits = BTreeMap::new();
    if paths.is_empty() {
        return Ok(edits);
    }
    let originals: BTreeMap<_, _> = inputs.iter().map(|(ch, (_, raw))| (*ch, raw)).collect();
    for path in paths {
        let d = read(path, model)?;
        let r = d.request;
        let mut chars = r.text.trim().chars();
        let ("char", Some(ch), None) = (r.kind.as_str(), chars.next(), chars.next()) else {
            return Err(format!(
                "--edit requires a single dictionary character in {}",
                path.display()
            ));
        };
        if r.profile != profile {
            return Err(format!("wrong reference style for {ch}"));
        }
        let raw = originals
            .get(&ch)
            .ok_or_else(|| format!("edited {ch} missing from output repertoire"))?;
        let g = expand(db, raw)?;
        let strokes = KageGlyph {
            entries: g
                .strokes
                .iter()
                .map(KageStroke::from_expanded_stroke)
                .map(KageEntry::Stroke)
                .collect(),
        };
        if d.proof.kage != raw.as_str() || d.proof.flat_kage != strokes.to_kage_string() {
            return Err(format!("skeleton of {ch} has changed"));
        }
        r.controls.check(g.strokes.len())?;
        if edits.insert(ch, r.controls).is_some() {
            return Err(format!("duplicate edit for {ch}"));
        }
    }
    Ok(edits)
}

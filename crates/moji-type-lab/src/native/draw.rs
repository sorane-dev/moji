use clap::{Args, ValueEnum};
use moji_kage_engine::{StyleParams, to_svg_document};
use moji_kage_font::{verify_ttf, verify_ttf_raster_parity};
use moji_type_lab::{
    draft::{Controls, Mode, Proposal, combine},
    expand,
    layout::Layout,
    model::Designer,
    profile::{Profile, standard},
    proof::{entry, outline, proof, resolve, typeface},
    store,
};
use rayon::prelude::*;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::PathBuf,
};

#[derive(Clone, Copy, ValueEnum)]
enum Comparison {
    /// Stock KAGE for the same genre and skeleton.
    Standard,
    /// Common face-level measurements, no learned optical changes.
    Probes,
    /// Also use a common pressure profile and rule-based spacing.
    Sampled,
    /// Learned optical plan with local contact protection disabled.
    Unprotected,
}

#[derive(Args)]
pub struct Draw {
    #[arg(long, default_value = "work/type-lab/dictionary.json")]
    dict: PathBuf,
    #[arg(long, default_value = "presets/type-lab/optics.safetensors")]
    model: PathBuf,
    #[arg(long, default_value = "presets/type-lab/profiles.json")]
    profiles: PathBuf,
    #[arg(long, default_value = "NotoSerifCJK-Regular")]
    face: String,
    /// Override the built-in profile with JSON from the sample command.
    #[arg(long)]
    profile: Option<PathBuf>,
    /// JSON control values (seed, aperture, horizontal, vertical, terminals, size, overrides).
    #[arg(long)]
    controls: Option<PathBuf>,
    /// Use a browser design's style, global controls and taught preferences for every glyph.
    #[arg(long,conflicts_with_all=["face","profile","controls","comparison"])]
    settings: Option<PathBuf>,
    /// Use a saved one-character design for just that glyph. May be repeated.
    #[arg(long,conflicts_with_all=["ids","kage","comparison"])]
    edit: Vec<PathBuf>,
    /// Try size-specific changes and record the selected controls in proof.json.
    #[arg(long, conflicts_with_all=["comparison","edit","ids","kage"])]
    screen_size: Option<usize>,
    #[arg(long,conflicts_with_all=["kage","chars"])]
    text: Option<String>,
    #[arg(long, conflicts_with = "kage")]
    chars: Option<PathBuf>,
    /// Raw KAGE file. Its draft is mapped only to the private U+E000.
    #[arg(long)]
    kage: Option<PathBuf>,
    /// Binary IDS of up to four parts, e.g. ⿰木月 or ⿱⿰木木心. Output uses U+E000.
    #[arg(long,conflicts_with_all=["kage","text","chars"])]
    ids: Option<String>,
    #[arg(long, default_value = "presets/type-lab/layout.safetensors")]
    layout: PathBuf,
    #[arg(long, default_value_t = 0., allow_hyphen_values = true)]
    balance: f32,
    #[arg(long)]
    out: PathBuf,
    /// Omit individual SVGs and JSON for large specimen fonts.
    #[arg(long)]
    font_only: bool,
    /// Make a baseline TTF for an independent typesetting or recognition test.
    #[arg(long, requires = "font_only", conflicts_with_all = ["controls", "ids", "kage"])]
    comparison: Option<Comparison>,
}

pub fn run(a: Draw) -> Result<(), Box<dyn std::error::Error>> {
    let db = store(&serde_json::from_slice(&fs::read(&a.dict)?)?);
    let bytes = fs::read(a.model)?;
    let model = Designer::load(&bytes)?;
    let digest = format!("{:x}", Sha256::digest(&bytes));
    let settings = a
        .settings
        .map(|p| super::edits::settings(&p, &digest))
        .transpose()?;
    let profile = if let Some((profile, _)) = &settings {
        *profile
    } else if let Some(path) = a.profile {
        serde_json::from_slice(&fs::read(path)?)?
    } else {
        let all: BTreeMap<String, Profile> = serde_json::from_slice(&fs::read(a.profiles)?)?;
        *all.get(&a.face)
            .ok_or_else(|| format!("unknown face {}", a.face))?
    };
    profile.check()?;
    let controls: Controls = if let Some((_, controls)) = settings {
        controls
    } else if let Some(path) = a.controls {
        serde_json::from_slice(&fs::read(path)?)?
    } else {
        Controls::default()
    };
    let mut inputs = Vec::new();
    if let Some(ids) = a.ids {
        let layout = Layout::load(&fs::read(a.layout)?)?;
        let raw = layout.compose(&db, &ids, a.balance, &model, profile, &controls)?;
        inputs.push(('\u{e000}', (ids, raw)));
    } else if let Some(path) = a.kage {
        inputs.push((
            '\u{e000}',
            (
                "custom".to_string(),
                fs::read_to_string(path)?.trim().replace('\n', "$"),
            ),
        ));
    } else {
        let s = if let Some(path) = a.chars {
            fs::read_to_string(path)?
        } else {
            a.text.unwrap_or_else(|| "永木林森明曜田書鬱".into())
        };
        let mut used = BTreeSet::new();
        for ch in s.chars().filter(|ch| !ch.is_whitespace()) {
            if used.insert(ch) {
                inputs.push((ch, resolve(&db, ch)?));
            }
        }
    }
    if inputs.is_empty() {
        return Err("no characters specified".into());
    }
    let mut edits = super::edits::load(&a.edit, &db, &inputs, &digest, profile)?;
    fs::create_dir_all(&a.out)?;
    if let Some(size) = a.screen_size {
        let tests = inputs
            .par_iter()
            .map(|(ch, (_, raw))| {
                let g = expand(&db, raw)?;
                let proposal = Proposal::new(&g, profile, &model, controls.seed);
                let v = moji_type_lab::screen::trial(&proposal, &controls, size)?;
                let base = v.before.contrast;
                let candidate = v.after.map(|s| s.contrast).unwrap_or(base);
                Ok::<_, String>((
                    *ch,
                    v.chosen,
                    serde_json::json!({"before":base,"after":candidate,"ink":v.ink}),
                ))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let mut samples = BTreeMap::new();
        for (ch, choice, stats) in tests {
            samples.insert(ch, stats);
            if let Some(c) = choice {
                edits.insert(ch, c);
            }
        }
        fs::write(
            a.out.join("screen.json"),
            serde_json::to_vec(&serde_json::json!({"size":size,"samples":samples}))?,
        )?;
    }
    let entries = inputs
        .into_par_iter()
        .map(|(ch, input)| {
            let local = edits.get(&ch).unwrap_or(&controls);
            if let Some(method) = a.comparison {
                let g = expand(&db, &input.1)?;
                let path = match method {
                    Comparison::Standard => standard(
                        &g,
                        if profile.mincho {
                            StyleParams::mincho()
                        } else {
                            StyleParams::gothic()
                        },
                    ),
                    Comparison::Probes => standard(&g, profile.params()),
                    Comparison::Sampled | Comparison::Unprotected => {
                        let p = Proposal::new(&g, profile, &model, 0);
                        let sampled = matches!(method, Comparison::Sampled);
                        let mode = if sampled { Mode::Sampled } else { Mode::Flow };
                        combine(
                            &p.draft(
                                mode,
                                &Controls {
                                    protect: sampled,
                                    ..Default::default()
                                },
                            )?
                            .paths,
                        )
                    }
                };
                return Ok(entry(ch, path));
            }
            if a.font_only {
                let path = outline(&db, &input.1, &model, profile, local)
                    .map_err(|e| format!("{ch}: {e}"))?;
                return Ok::<_, String>(entry(ch, path));
            }
            let (details, path) = proof(&db, input, &model, profile, local.clone())
                .map_err(|e| format!("{ch}: {e}"))?;
            let glyph = entry(ch, path);
            let base = a.out.join(&glyph.name);
            fs::write(
                base.with_extension("svg"),
                to_svg_document(&glyph.path, 512.),
            )
            .map_err(|e| e.to_string())?;
            let json = serde_json::to_vec_pretty(&details).map_err(|e| e.to_string())?;
            fs::write(base.with_extension("json"), json).map_err(|e| e.to_string())?;
            Ok::<_, String>(glyph)
        })
        .collect::<Result<Vec<_>, _>>()?;
    let ttf = typeface(&entries, profile, &controls)?;
    let expected: Vec<_> = entries
        .iter()
        .map(|g| (g.codepoints[0], g.name.as_str()))
        .collect();
    let check = verify_ttf(&ttf, &expected, &[])?;
    if check.checked_cmap_failed
        + check.outline_draw_errors
        + check.non_finite_coords
        + check.empty_glyphs
        > 0
    {
        return Err(format!("failed TTF verification: {check:?}").into());
    }
    let samples: Vec<_> = entries.iter().map(|g| (g.name.as_str(), &g.path)).collect();
    let parity = verify_ttf_raster_parity(&ttf, &samples, 128)?;
    fs::write(a.out.join("proof.ttf"), ttf)?;
    let report = serde_json::json!({"ttf":check,"raster":parity,"profile":profile,"controls":controls,"optics":digest,"edits":edits});
    fs::write(
        a.out.join("proof.json"),
        serde_json::to_vec_pretty(&report)?,
    )?;
    println!(
        "{} glyphs, TTF mean raster IoU {:.5}",
        entries.len(),
        parity.mean_iou
    );
    Ok(())
}

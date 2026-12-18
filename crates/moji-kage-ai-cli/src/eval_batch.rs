use std::collections::{BTreeMap, HashMap, HashSet};
use std::io::Read;
use std::path::PathBuf;

use clap::Args as ClapArgs;
use image::ImageFormat;
use moji_glyph_io::{ScriptHint, TargetGlyph, build_target_glyph, encode_ink_to_png_data_url};
use moji_kage_ai::evaluate_kage;
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph};
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore,
    doc::{KageEntry, KageGlyph, expand_doc_glyph, parse_kage_doc},
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(ClapArgs, Debug)]
pub struct Args {
    #[arg(long, default_value = "crates/moji-kage-editor/public/gj-catalog.json")]
    pub catalog: PathBuf,
    #[arg(long, default_value = "site/generated/targets.json")]
    pub targets: PathBuf,
    #[arg(long, default_value = "site/public/fit-gap/data/sheets")]
    pub sheets_dir: PathBuf,
    #[arg(long)]
    pub include_images: bool,
}

#[derive(Deserialize)]
struct EvalRequest {
    #[serde(default)]
    figure_name: Option<String>,
    #[serde(default)]
    kage: Option<String>,
    #[serde(default)]
    dependencies: BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct CatalogFile {
    #[serde(default)]
    dependencies: BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct TargetIndexFile {
    targets: HashMap<String, (u32, String)>,
}

fn checked(
    raw: &str,
    store: &MemoryGlyphStore,
    depth: usize,
    budget: &mut usize,
) -> Option<KageGlyph> {
    if depth > 10 {
        return None;
    }
    let glyph = parse_kage_doc(raw).ok()?;
    *budget = budget.checked_sub(glyph.entries.len())?;
    for entry in &glyph.entries {
        if let KageEntry::Component(c) = entry {
            checked(store.get(&c.name)?, store, depth + 1, budget)?;
        }
    }
    Some(glyph)
}

pub fn checked_parse(raw: &str, store: &MemoryGlyphStore) -> Option<KageGlyph> {
    let glyph = checked(raw, store, 0, &mut 128)?;
    let expanded = expand_doc_glyph(&glyph, store, 12);
    (!expanded.strokes.is_empty()
        && expanded.missing_refs.is_empty()
        && !expanded.truncated_depth)
        .then_some(glyph)
}

pub fn run(args: Args) -> Result<(), String> {
    let mut stdin_text = String::new();
    std::io::stdin()
        .read_to_string(&mut stdin_text)
        .map_err(|e| format!("failed reading stdin: {e}"))?;
    let trimmed = stdin_text.trim();
    let requests: Vec<EvalRequest> = if trimmed.is_empty() {
        Vec::new()
    } else {
        serde_json::from_str(trimmed).map_err(|e| format!("invalid stdin JSON array: {e}"))?
    };

    if requests.is_empty() {
        serde_json::to_writer(std::io::stdout(), &Vec::<Value>::new())
            .map_err(|e| format!("failed writing stdout JSON: {e}"))?;
        return Ok(());
    }

    let catalog_bytes = std::fs::read(&args.catalog)
        .map_err(|e| format!("failed reading catalog {}: {e}", args.catalog.display()))?;
    let catalog: CatalogFile = serde_json::from_slice(&catalog_bytes)
        .map_err(|e| format!("failed parsing catalog {}: {e}", args.catalog.display()))?;

    let targets_bytes = std::fs::read(&args.targets)
        .map_err(|e| format!("failed reading targets {}: {e}", args.targets.display()))?;
    let target_index: TargetIndexFile = serde_json::from_slice(&targets_bytes)
        .map_err(|e| format!("failed parsing targets {}: {e}", args.targets.display()))?;

    let mut base_store = MemoryGlyphStore::new();
    for (name, definition) in catalog.dependencies {
        base_store.insert(name, definition);
    }

    let mut unique_targets: Vec<(String, u32)> = Vec::new();
    let mut seen_figures: HashSet<String> = HashSet::new();
    for req in &requests {
        if let Some(ref fn_name) = req.figure_name
            && seen_figures.insert(fn_name.clone())
            && let Some(&(slot, _)) = target_index.targets.get(fn_name)
        {
            unique_targets.push((fn_name.clone(), slot));
        }
    }

    let unique_shards: Vec<u32> = unique_targets
        .iter()
        .map(|(_, slot)| slot / 32)
        .collect::<HashSet<_>>()
        .into_iter()
        .collect();

    let decoded_shards: HashMap<u32, image::GrayImage> = unique_shards
        .into_par_iter()
        .map(|shard| {
            let sheet_path = args.sheets_dir.join(format!("s{shard:04}.png"));
            let bytes = std::fs::read(&sheet_path)
                .map_err(|e| format!("failed reading sheet {}: {e}", sheet_path.display()))?;
            let luma = image::load_from_memory_with_format(&bytes, ImageFormat::Png)
                .map_err(|e| format!("failed decoding sheet {}: {e}", sheet_path.display()))?
                .into_luma8();
            if luma.dimensions() != (1024, 1024) {
                return Err(format!(
                    "unexpected sheet dimensions {:?} in {}",
                    luma.dimensions(),
                    sheet_path.display()
                ));
            }
            Ok((shard, luma))
        })
        .collect::<Result<HashMap<_, _>, String>>()?;

    let include_images = args.include_images;
    let target_map: HashMap<String, (TargetGlyph, Option<String>)> = unique_targets
        .into_par_iter()
        .filter_map(|(fn_name, global_slot)| {
            let shard = global_slot / 32;
            let local_slot = global_slot % 32;
            let sprite = decoded_shards.get(&shard)?;
            if local_slot >= 32 {
                return None;
            }
            let x = (local_slot % 4) * 256 + 128;
            let y = (local_slot / 4) * 128;
            let ink: Vec<f32> = image::imageops::crop_imm(sprite, x, y, 128, 128)
                .to_image()
                .into_raw()
                .into_iter()
                .map(|v| (255 - v) as f32 / 255.0)
                .collect();
            let target = build_target_glyph("reference", ink, ScriptHint::Kanji, 0.4, 1, false);
            let ref_png = include_images
                .then(|| encode_ink_to_png_data_url(&target.features_128.ink, 128, [26, 35, 32]));
            Some((fn_name, (target, ref_png)))
        })
        .collect();

    let mincho_params = StyleParams::for_style(FontStyle::Mincho);
    let results: Vec<Value> = requests
        .par_iter()
        .map(|req| {
            let (Some(fn_name), Some(kage_raw)) = (&req.figure_name, &req.kage) else {
                return json!({
                    "figure_name": req.figure_name,
                    "ok": false,
                    "error": "invalid_request_entry"
                });
            };
            let Some((target, ref_png)) = target_map.get(fn_name) else {
                return json!({
                    "figure_name": fn_name,
                    "ok": false,
                    "error": "unknown_figure_name"
                });
            };

            let mut cloned_store;
            let store = if req.dependencies.is_empty() {
                &base_store
            } else {
                cloned_store = base_store.clone();
                for (k, v) in &req.dependencies {
                    cloned_store.insert(k.clone(), v.clone());
                }
                &cloned_store
            };

            let Some(glyph) = checked_parse(kage_raw, store) else {
                return json!({
                    "figure_name": fn_name,
                    "ok": false,
                    "error": "invalid_kage"
                });
            };

            let after = evaluate_kage(target, &glyph, store, FontStyle::Mincho);
            if include_images {
                let after_ink = rasterize_doc_glyph(&glyph, store, mincho_params, 128);
                if !after_ink.iter().any(|v| *v > 0.1) {
                    return json!({
                        "figure_name": fn_name,
                        "ok": false,
                        "error": "empty_glyph"
                    });
                }
                let after_png = encode_ink_to_png_data_url(&after_ink, 128, [26, 35, 32]);
                json!({
                    "figure_name": fn_name,
                    "ok": true,
                    "kage": kage_raw,
                    "after": after,
                    "gothic_ok": true,
                    "gothic_changed": null,
                    "images": {
                        "reference": ref_png,
                        "after": after_png
                    }
                })
            } else {
                if after.stroke_count == 0 {
                    return json!({
                        "figure_name": fn_name,
                        "ok": false,
                        "error": "empty_glyph"
                    });
                }
                json!({
                    "figure_name": fn_name,
                    "ok": true,
                    "kage": kage_raw,
                    "after": after,
                    "gothic_ok": true,
                    "gothic_changed": null
                })
            }
        })
        .collect();

    serde_json::to_writer(std::io::stdout(), &results)
        .map_err(|e| format!("failed writing stdout JSON: {e}"))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn checked_parse_handles_valid_missing_and_deep_recursion() {
        let mut store = MemoryGlyphStore::new();
        assert!(checked_parse("1:0:0:20:20:180:20", &store).is_some());
        assert!(checked_parse("99:0:0:0:0:200:200:missing-part", &store).is_none());

        store.insert("loop_a", "99:0:0:0:0:200:200:loop_b");
        store.insert("loop_b", "99:0:0:0:0:200:200:loop_a");
        assert!(checked_parse("99:0:0:0:0:200:200:loop_a", &store).is_none());
    }

    #[test]
    fn evaluate_kage_matches_identical_target_with_high_iou() {
        let mut store = MemoryGlyphStore::new();
        let kage = "1:0:0:20:100:180:100$1:0:0:100:20:100:180";
        let glyph = checked_parse(kage, &store).expect("valid glyph");
        let params = StyleParams::for_style(FontStyle::Mincho);
        let ink = rasterize_doc_glyph(&glyph, &store, params, 128);
        let target = build_target_glyph("ref", ink, ScriptHint::Kanji, 0.4, 1, false);
        let rep = evaluate_kage(&target, &glyph, &store, FontStyle::Mincho);
        assert!(rep.iou > 0.99, "expected near-1.0 IoU, got {}", rep.iou);
        assert_eq!(rep.topology.errors(), 0);
        store.insert("dummy", kage);
    }
}

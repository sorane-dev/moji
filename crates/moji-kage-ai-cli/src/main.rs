mod server;

use std::collections::HashMap;
use std::fs::File;
use std::io::{BufWriter, Write};
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::{Arc, RwLock};

use clap::{Parser, Subcommand, ValueEnum};
use moji_glyph_io::{
    audit_missing_gj, extract_acgjm_ttf_from_zip, extract_font_glyph_by_codepoint_opts,
    is_non_empty_kage, load_gj_codes_csv, load_glyphwiki_dump, load_image_bytes,
    load_missing_gj_jsonl, write_audit_outputs, FontAlignMode, ScriptHint,
};
use moji_kage::{
    parse_kage_lossy, rasterize_glyph, render_glyph, resolve_glyph, to_svg, FontStyle,
    MemoryComponentStore, StyleParams,
};
use moji_kage_ai::neural::dataset::apply_elastic_kuzushiji_warp;
use moji_kage_ai::neural::{
    features_to_tensor, load_module_bpk, resolve_burn_device, train_encoder, train_stroke_net,
    GlyphEncoderNet, KageStrokeNet, TrainConfig,
};
use moji_kage_ai::{
    classify_glyphwiki_name, DerivationResult, GlyphCategory, GlyphIndex, HybridKageDeriver,
    TriageStatus,
};

use crate::server::{build_router, load_drafts_jsonl, persist_drafts_jsonl, SavedDraftRecord, ServerState};

#[derive(Parser)]
#[command(name = "moji-kage", version, about = "Pure Rust KAGE AI Engine, GJ Auditor & Web Editor Server")]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Clone, Copy, ValueEnum)]
enum StyleArg {
    Mincho,
    Gothic,
    Wireframe,
}

impl From<StyleArg> for FontStyle {
    fn from(s: StyleArg) -> Self {
        match s {
            StyleArg::Mincho => FontStyle::Mincho,
            StyleArg::Gothic => FontStyle::Gothic,
            StyleArg::Wireframe => FontStyle::Wireframe,
        }
    }
}

#[derive(Clone, Copy, ValueEnum)]
enum ScriptArg {
    Kanji,
    Kana,
    Kuzushiji,
    Unknown,
}

impl From<ScriptArg> for ScriptHint {
    fn from(s: ScriptArg) -> Self {
        match s {
            ScriptArg::Kanji => ScriptHint::Kanji,
            ScriptArg::Kana => ScriptHint::Kana,
            ScriptArg::Kuzushiji => ScriptHint::Kuzushiji,
            ScriptArg::Unknown => ScriptHint::Unknown,
        }
    }
}

#[derive(Clone, Copy, ValueEnum)]
enum TrainModelArg {
    Encoder,
    Stroke,
}

#[derive(Subcommand)]
enum Commands {
    /// Audit official GJ characters against GlyphWiki dump to list missing KAGE definitions
    AuditGj {
        #[arg(long)]
        originals: PathBuf,
        #[arg(long)]
        gj_codes: Option<PathBuf>,
        #[arg(long)]
        out_dir: PathBuf,
    },
    /// Build compact Pure Rust retrieval index (.mki) from GlyphWiki dump
    IndexGlyphwiki {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        max_entries: Option<usize>,
        #[arg(long)]
        all: bool,
        #[arg(long)]
        encoder_model: Option<PathBuf>,
    },
    /// Train Pure Rust Burn neural model (GlyphEncoderNet or KageStrokeNet)
    Train {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long, value_enum)]
        model: TrainModelArg,
        #[arg(long)]
        out: PathBuf,
        #[arg(long, default_value_t = 4)]
        epochs: usize,
        #[arg(long, default_value_t = 12)]
        batch_size: usize,
        #[arg(long, default_value_t = 600)]
        max_samples: usize,
        #[arg(long, default_value = "flex")]
        device: String,
        #[arg(long, default_value_t = 1e-3)]
        lr: f64,
    },
    /// Derive KAGE definitions from image, font glyph, or missing-GJ list
    Derive {
        #[arg(long)]
        index: PathBuf,
        #[arg(long)]
        dump: Option<PathBuf>,
        #[arg(long)]
        stroke_model: Option<PathBuf>,
        #[arg(long)]
        encoder_model: Option<PathBuf>,
        #[arg(long)]
        image: Option<PathBuf>,
        #[arg(long)]
        font: Option<PathBuf>,
        #[arg(long)]
        codepoint: Option<String>,
        #[arg(long)]
        missing_gj: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long, default_value_t = 0)]
        offset: usize,
        #[arg(long, default_value_t = 30)]
        limit: usize,
        #[arg(long, value_enum, default_value_t = ScriptArg::Unknown)]
        script: ScriptArg,
        #[arg(long, value_enum, default_value_t = StyleArg::Mincho)]
        style: StyleArg,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        html: Option<PathBuf>,
    },
    /// Evaluate derivation accuracy on held-out Kanji, Kana/Hentaigana, and Kuzushiji samples
    Eval {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        index: PathBuf,
        #[arg(long)]
        stroke_model: Option<PathBuf>,
        #[arg(long)]
        encoder_model: Option<PathBuf>,
        #[arg(long, default_value_t = 30)]
        samples: usize,
    },
    /// Render a KAGE string to an SVG file
    Render {
        #[arg(long)]
        kage: String,
        #[arg(long, value_enum, default_value_t = StyleArg::Mincho)]
        style: StyleArg,
        #[arg(long, default_value_t = 200)]
        size: u32,
        #[arg(long)]
        out: PathBuf,
    },
    /// Serve Web KAGE Editor static bundle and Axum derivation/review API
    Serve {
        #[arg(long)]
        dist: Option<PathBuf>,
        #[arg(long)]
        originals: PathBuf,
        #[arg(long)]
        index: PathBuf,
        #[arg(long)]
        drafts: PathBuf,
        #[arg(long)]
        stroke_model: Option<PathBuf>,
        #[arg(long)]
        encoder_model: Option<PathBuf>,
        #[arg(long, default_value_t = 8787)]
        port: u16,
    },
}

fn load_store_from_dump_or_index(
    dump_opt: Option<&PathBuf>,
    index: &GlyphIndex,
) -> Result<MemoryComponentStore, String> {
    if let Some(dump_path) = dump_opt {
        let ds = load_glyphwiki_dump(dump_path).map_err(|e| e.to_string())?;
        return Ok(ds.store);
    }
    let mut store = MemoryComponentStore::new();
    index.populate_component_store(&mut store);
    Ok(store)
}

fn load_optional_encoder(path: Option<&PathBuf>) -> Result<Option<GlyphEncoderNet>, String> {
    let Some(p) = path else { return Ok(None) };
    let device = resolve_burn_device("flex");
    let mut model = GlyphEncoderNet::new(&device);
    load_module_bpk(&mut model, p)?;
    Ok(Some(model))
}

fn load_optional_stroke(path: Option<&PathBuf>) -> Result<Option<KageStrokeNet>, String> {
    let Some(p) = path else { return Ok(None) };
    let device = resolve_burn_device("flex");
    let mut model = KageStrokeNet::new(&device);
    load_module_bpk(&mut model, p)?;
    Ok(Some(model))
}

fn parse_codepoint(s: &str) -> Result<u32, String> {
    let clean = s.trim().trim_start_matches("U+").trim_start_matches("u+");
    u32::from_str_radix(clean, 16).map_err(|e| format!("invalid codepoint {s}: {e}"))
}

#[tokio::main]
async fn main() {
    if let Err(err) = run().await {
        eprintln!("moji-kage error: {err}");
        std::process::exit(1);
    }
}

async fn run() -> Result<(), String> {
    let cli = Cli::parse();
    match cli.command {
        Commands::AuditGj {
            originals,
            gj_codes,
            out_dir,
        } => {
            let dump_path = originals.join("glyphwiki/dump.tar.gz");
            let zip_path = originals.join("gj-reference-font/acgjm-20260818.zip");
            let csv_path = gj_codes.unwrap_or_else(|| originals.join("gj-codes.csv"));

            eprintln!("Loading GJ codes from {}...", csv_path.display());
            let codes = load_gj_codes_csv(&csv_path).map_err(|e| e.to_string())?;
            eprintln!("Extracting acgjm.ttf from {}...", zip_path.display());
            let acgjm = extract_acgjm_ttf_from_zip(&zip_path).map_err(|e| e.to_string())?;
            eprintln!("Streaming GlyphWiki dump {}...", dump_path.display());
            let gw = load_glyphwiki_dump(&dump_path).map_err(|e| e.to_string())?;
            eprintln!("Loaded {} GlyphWiki definitions. Auditing {} GJ entries...", gw.names.len(), codes.len());

            let report = audit_missing_gj(&codes, &gw, &acgjm).map_err(|e| e.to_string())?;
            write_audit_outputs(&report, &out_dir).map_err(|e| e.to_string())?;

            let summary = serde_json::json!({
                "total_gj": report.total_gj,
                "defined_in_glyphwiki": report.defined_in_glyphwiki,
                "missing_in_glyphwiki": report.missing_in_glyphwiki,
                "broken_or_empty_target": report.broken_or_empty_target,
                "missing_kanji_count": report.missing_kanji_count,
                "missing_kana_count": report.missing_kana_count,
                "out_dir": out_dir.display().to_string(),
            });
            println!("{}", serde_json::to_string_pretty(&summary).unwrap());
        }

        Commands::IndexGlyphwiki {
            dump,
            out,
            max_entries,
            all,
            encoder_model,
        } => {
            eprintln!("Loading GlyphWiki dump {}...", dump.display());
            let gw = load_glyphwiki_dump(&dump).map_err(|e| e.to_string())?;
            eprintln!("Building visual+structural index (max_entries={max_entries:?})...");
            let mut index = GlyphIndex::build_from_dataset(&gw, max_entries, all);

            if let Some(enc) = load_optional_encoder(encoder_model.as_ref())? {
                eprintln!("Computing Burn GlyphEncoderNet 128-d embeddings...");
                let dev = resolve_burn_device("flex");
                let params = StyleParams::mincho();
                for entry in &mut index.entries {
                    let (parsed, _) = parse_kage_lossy(&entry.kage);
                    let mask = rasterize_glyph(&parsed, &gw.store, params, 64);
                    let feat = moji_glyph_io::extract_features_from_ink(&mask, 64);
                    let emb = enc.embed_to_vec(features_to_tensor(&feat, &dev));
                    entry.neural_emb = Some(emb);
                }
            }

            index.save_to_file(&out).map_err(|e| e.to_string())?;
            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::json!({
                    "indexed_entries": index.entries.len(),
                    "out": out.display().to_string(),
                }))
                .unwrap()
            );
        }

        Commands::Train {
            dump,
            model,
            out,
            epochs,
            batch_size,
            max_samples,
            device,
            lr,
        } => {
            eprintln!("Loading GlyphWiki dump {}...", dump.display());
            let gw = load_glyphwiki_dump(&dump).map_err(|e| e.to_string())?;
            let cfg = TrainConfig {
                epochs,
                batch_size,
                max_samples,
                learning_rate: lr,
                device_name: device,
                seed: 42,
            };
            let metrics = match model {
                TrainModelArg::Encoder => train_encoder(&gw, &cfg, &out)?,
                TrainModelArg::Stroke => train_stroke_net(&gw, &cfg, &out)?,
            };
            let metrics_path = out.with_extension("metrics.json");
            std::fs::write(&metrics_path, serde_json::to_string_pretty(&metrics).unwrap())
                .map_err(|e| e.to_string())?;
            println!("{}", serde_json::to_string_pretty(&metrics).unwrap());
        }

        Commands::Derive {
            index: index_path,
            dump,
            stroke_model,
            encoder_model,
            image,
            font,
            codepoint,
            missing_gj,
            acgjm,
            offset,
            limit,
            script,
            style,
            out,
            html,
        } => {
            let index = GlyphIndex::load_from_file(&index_path).map_err(|e| e.to_string())?;
            let store = load_store_from_dump_or_index(dump.as_ref(), &index)?;
            let enc = load_optional_encoder(encoder_model.as_ref())?;
            let snet = load_optional_stroke(stroke_model.as_ref())?;
            let fstyle: FontStyle = style.into();

            let mut deriver = HybridKageDeriver::new(&index, &store, fstyle);
            if let Some(ref e) = enc {
                deriver.encoder_net = Some(e);
            }
            if let Some(ref s) = snet {
                deriver.stroke_net = Some(s);
            }

            let mut records: Vec<(SavedDraftRecord, Option<String>)> = Vec::new();

            if let Some(img_path) = image {
                let bytes = std::fs::read(&img_path).map_err(|e| e.to_string())?;
                let id = img_path
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("image");
                let target = load_image_bytes(id, &bytes, script.into()).map_err(|e| e.to_string())?;
                let res = deriver.derive(&target, 5);
                let rec = record_from_result(&res, None, None);
                records.push((rec, target.preview_png_data_url));
            } else if let Some(font_path) = font {
                let bytes = std::fs::read(&font_path).map_err(|e| e.to_string())?;
                let cp_hex = codepoint.ok_or("--codepoint required with --font")?;
                let cp = parse_codepoint(&cp_hex)?;
                let target = extract_font_glyph_by_codepoint_opts(
                    &format!("U+{cp:04X}"),
                    &bytes,
                    cp,
                    FontAlignMode::EmBox,
                    if matches!(script, ScriptArg::Unknown) {
                        None
                    } else {
                        Some(script.into())
                    },
                    true,
                )
                .map_err(|e| e.to_string())?;
                let res = deriver.derive(&target, 5);
                let rec = record_from_result(&res, None, Some(format!("U+{cp:04X}")));
                records.push((rec, target.preview_png_data_url));
            } else if let Some(gj_jsonl) = missing_gj {
                let acgjm_zip = acgjm.ok_or("--acgjm required with --missing-gj")?;
                let ttf = extract_acgjm_ttf_from_zip(&acgjm_zip).map_err(|e| e.to_string())?;
                let entries = load_missing_gj_jsonl(&gj_jsonl).map_err(|e| e.to_string())?;
                let slice: Vec<_> = entries.into_iter().skip(offset).take(limit).collect();
                eprintln!("Deriving {} missing GJ entries...", slice.len());
                let derived: Vec<(SavedDraftRecord, Option<String>)> = slice
                    .iter()
                    .filter_map(|entry| {
                        let target = extract_font_glyph_by_codepoint_opts(
                            &entry.figure_name,
                            &ttf,
                            entry.provisional_codepoint,
                            FontAlignMode::EmBox,
                            Some(entry.script_hint),
                            true,
                        )
                        .ok()?;
                        let res = deriver.derive(&target, 5);
                        let rec = record_from_result(
                            &res,
                            Some(entry.figure_name.clone()),
                            Some(entry.provisional_codepoint_hex.clone()),
                        );
                        Some((rec, target.preview_png_data_url))
                    })
                    .collect();
                records.extend(derived);
            } else {
                return Err("specify --image, --font, or --missing-gj".into());
            }

            let mut drafts_map: HashMap<String, SavedDraftRecord> = HashMap::new();
            for (rec, _) in &records {
                drafts_map.insert(rec.id.clone(), rec.clone());
            }
            persist_drafts_jsonl(&out, &drafts_map).map_err(|e| e.to_string())?;

            if let Some(html_path) = html {
                write_html_report(&html_path, &records, &store, fstyle)?;
            }

            let n = records.len().max(1) as f32;
            let mean_iou: f32 = records.iter().map(|(r, _)| r.quality.iou).sum::<f32>() / n;
            let mean_chamfer: f32 =
                records.iter().map(|(r, _)| r.quality.chamfer_kage).sum::<f32>() / n;
            let high = records
                .iter()
                .filter(|(r, _)| r.quality.status == TriageStatus::HighConfidence)
                .count();
            let review = records
                .iter()
                .filter(|(r, _)| r.quality.status == TriageStatus::NeedsReview)
                .count();
            let abstain = records
                .iter()
                .filter(|(r, _)| r.quality.status == TriageStatus::Abstain)
                .count();

            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::json!({
                    "count": records.len(),
                    "mean_iou": mean_iou,
                    "mean_chamfer_kage": mean_chamfer,
                    "high_confidence": high,
                    "needs_review": review,
                    "abstain": abstain,
                    "out": out.display().to_string(),
                }))
                .unwrap()
            );
        }

        Commands::Eval {
            dump,
            index: index_path,
            stroke_model,
            encoder_model,
            samples,
        } => {
            let gw = load_glyphwiki_dump(&dump).map_err(|e| e.to_string())?;
            let index = GlyphIndex::load_from_file(&index_path).map_err(|e| e.to_string())?;
            let indexed_names: std::collections::HashSet<&str> =
                index.entries.iter().map(|e| e.name.as_str()).collect();
            let enc = load_optional_encoder(encoder_model.as_ref())?;
            let snet = load_optional_stroke(stroke_model.as_ref())?;

            let mut deriver = HybridKageDeriver::new(&index, &gw.store, FontStyle::Mincho);
            if let Some(ref e) = enc {
                deriver.encoder_net = Some(e);
            }
            if let Some(ref s) = snet {
                deriver.stroke_net = Some(s);
            }

            // Collect 3 balanced eval splits: held-out Kanji (not in index), Kana/Hentaigana, and Kuzushiji-warped glyphs
            let per_split = (samples / 3).max(4);
            let mut held_kanji = Vec::new();
            let mut held_kana = Vec::new();
            let mut kuzushiji_seeds = Vec::new();

            for name in &gw.names {
                let Some(kage) = gw.lookup(name) else {
                    continue;
                };
                if !is_non_empty_kage(kage) {
                    continue;
                }
                if let Some((cat, _)) = classify_glyphwiki_name(name) {
                    match cat {
                        GlyphCategory::WholeKanji | GlyphCategory::GjExisting
                            if !indexed_names.contains(name.as_str()) && held_kanji.len() < per_split =>
                        {
                            held_kanji.push((name.clone(), kage.to_string(), ScriptHint::Kanji, false));
                        }
                        GlyphCategory::Kana | GlyphCategory::Hentaigana => {
                            if !indexed_names.contains(name.as_str()) && held_kana.len() < per_split {
                                held_kana.push((name.clone(), kage.to_string(), ScriptHint::Kana, false));
                            } else if kuzushiji_seeds.len() < per_split {
                                kuzushiji_seeds.push((format!("{name}-kuzushiji"), kage.to_string(), ScriptHint::Kuzushiji, true));
                            }
                        }
                        _ => {}
                    }
                }
                if held_kanji.len() >= per_split
                    && held_kana.len() >= per_split
                    && kuzushiji_seeds.len() >= per_split
                {
                    break;
                }
            }
            // Top up held_kana / kuzushiji if index contained most kana
            if held_kana.len() < per_split {
                for name in &gw.names {
                    if let Some((GlyphCategory::Kana | GlyphCategory::Hentaigana, _)) =
                        classify_glyphwiki_name(name)
                    {
                        if let Some(kage) = gw.lookup(name) {
                            if is_non_empty_kage(kage) && held_kana.len() < per_split {
                                held_kana.push((name.clone(), kage.to_string(), ScriptHint::Kana, false));
                            }
                        }
                    }
                }
            }

            let mut all_eval = Vec::new();
            all_eval.extend(held_kanji);
            all_eval.extend(held_kana);
            all_eval.extend(kuzushiji_seeds);

            let results: Vec<(ScriptHint, DerivationResult)> = all_eval
                .iter()
                .enumerate()
                .filter_map(|(i, (name, kage, hint, warp))| {
                    let (mut parsed, _) = parse_kage_lossy(kage);
                    let style = if *warp {
                        let exp = resolve_glyph(&parsed, &gw.store, 12);
                        let mut strokes: Vec<_> = exp.into_iter().map(|e| e.stroke).collect();
                        apply_elastic_kuzushiji_warp(&mut strokes, i as u64 + 99);
                        parsed = moji_kage::KageGlyph {
                            entries: strokes.into_iter().map(moji_kage::KageEntry::Stroke).collect(),
                        };
                        let mut p = StyleParams::mincho();
                        p.min_half_h = 3.2;
                        p.min_half_v = 6.5;
                        p
                    } else {
                        StyleParams::mincho()
                    };
                    let mask128 = rasterize_glyph(&parsed, &gw.store, style, 128);
                    let target = moji_glyph_io::build_target_glyph(
                        name,
                        mask128,
                        *hint,
                        if *hint == ScriptHint::Kanji { 0.2 } else { 0.85 },
                        1,
                        false,
                    );
                    if target.features_128.ink_ratio < 0.005 {
                        return None;
                    }
                    Some((*hint, deriver.derive(&target, 3)))
                })
                .collect();

            let mut by_script: HashMap<&'static str, Vec<&DerivationResult>> = HashMap::new();
            for (hint, res) in &results {
                by_script.entry(hint.as_str()).or_default().push(res);
            }

            let mut summary = serde_json::Map::new();
            for (k, items) in by_script {
                let n = items.len().max(1) as f32;
                let mean_iou: f32 = items.iter().map(|r| r.best.quality.iou).sum::<f32>() / n;
                let mean_chamfer: f32 =
                    items.iter().map(|r| r.best.quality.chamfer_kage).sum::<f32>() / n;
                let mean_blob: f32 =
                    items.iter().map(|r| r.best.quality.max_missing_blob as f32).sum::<f32>() / n;
                let high = items
                    .iter()
                    .filter(|r| r.best.quality.status == TriageStatus::HighConfidence)
                    .count();
                summary.insert(
                    k.to_string(),
                    serde_json::json!({
                        "count": items.len(),
                        "mean_iou": mean_iou,
                        "mean_chamfer_kage": mean_chamfer,
                        "mean_max_missing_blob": mean_blob,
                        "high_confidence": high,
                    }),
                );
            }
            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::Value::Object(summary)).unwrap()
            );
        }

        Commands::Render {
            kage,
            style,
            size,
            out,
        } => {
            let (glyph, diags) = parse_kage_lossy(&kage);
            if !diags.is_empty() {
                eprintln!("warnings: {diags:?}");
            }
            let store = MemoryComponentStore::new();
            let rendered = render_glyph(&glyph, &store, StyleParams::for_style(style.into()));
            let svg = to_svg(&rendered, size);
            std::fs::write(&out, svg).map_err(|e| e.to_string())?;
            println!("Wrote {}", out.display());
        }

        Commands::Serve {
            dist,
            originals,
            index: index_path,
            drafts,
            stroke_model,
            encoder_model,
            port,
        } => {
            let index = GlyphIndex::load_from_file(&index_path).map_err(|e| e.to_string())?;
            let dump_path = originals.join("glyphwiki/dump.tar.gz");
            let store = if dump_path.exists() {
                eprintln!("Loading full GlyphWiki component store from {}...", dump_path.display());
                load_glyphwiki_dump(&dump_path)
                    .map_err(|e| e.to_string())?
                    .store
            } else {
                let mut s = MemoryComponentStore::new();
                index.populate_component_store(&mut s);
                s
            };

            let zip_path = originals.join("gj-reference-font/acgjm-20260818.zip");
            let acgjm_ttf = if zip_path.exists() {
                Some(extract_acgjm_ttf_from_zip(&zip_path).map_err(|e| e.to_string())?)
            } else {
                None
            };

            let missing_path = drafts
                .parent()
                .unwrap_or(std::path::Path::new("."))
                .join("missing-gj.jsonl");
            let missing_gj = if missing_path.exists() {
                load_missing_gj_jsonl(&missing_path).unwrap_or_default()
            } else {
                Vec::new()
            };

            let drafts_map = load_drafts_jsonl(&drafts);
            let enc = load_optional_encoder(encoder_model.as_ref())?.map(Arc::new);
            let snet = load_optional_stroke(stroke_model.as_ref())?.map(Arc::new);

            let state = Arc::new(ServerState {
                index,
                store,
                acgjm_ttf,
                missing_gj,
                drafts_path: drafts,
                drafts: RwLock::new(drafts_map),
                encoder_net: enc,
                stroke_net: snet,
            });

            let app = build_router(state, dist);
            let addr: SocketAddr = format!("0.0.0.0:{port}").parse().unwrap();
            eprintln!("Listening on http://{addr}");
            let listener = tokio::net::TcpListener::bind(addr)
                .await
                .map_err(|e| e.to_string())?;
            axum::serve(listener, app)
                .await
                .map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}

fn record_from_result(
    res: &moji_kage_ai::DerivationResult,
    figure_name: Option<String>,
    provisional_codepoint_hex: Option<String>,
) -> SavedDraftRecord {
    let mut cands = vec![res.best.clone()];
    cands.extend(res.alternatives.clone());
    SavedDraftRecord {
        id: res.target_id.clone(),
        figure_name,
        provisional_codepoint_hex,
        script_hint: res.script_hint,
        kage: res.best.kage.clone(),
        reviewer_status: res.best.quality.status.as_str().to_string(),
        note: None,
        quality: res.best.quality.clone(),
        source_reference: res.best.source_reference.clone(),
        strategy: Some(res.best.strategy.as_str().to_string()),
        candidates: cands,
    }
}

fn write_html_report(
    path: &std::path::Path,
    records: &[(SavedDraftRecord, Option<String>)],
    store: &MemoryComponentStore,
    style: FontStyle,
) -> Result<(), String> {
    let f = File::create(path).map_err(|e| e.to_string())?;
    let mut w = BufWriter::new(f);
    writeln!(
        w,
        "<!doctype html><html lang='ja'><head><meta charset='utf-8'><title>moji KAGE Derivation Report</title>
        <style>body{{font-family:sans-serif;background:#0f172a;color:#e2e8f0;padding:24px}}
        .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:16px}}
        .card{{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:12px}}
        .imgs{{display:flex;gap:12px;align-items:center;margin:8px 0}}
        .box{{width:128px;height:128px;background:#fff;border-radius:6px;display:flex;align-items:center;justify-content:center;color:#0f172a}}
        .box img,.box svg{{width:120px;height:120px}}
        code{{font-size:11px;word-break:break-all;color:#94a3b8;display:block;margin-top:6px}}
        </style></head><body><h1>moji KAGE Derivation Report ({} glyphs)</h1><div class='grid'>",
        records.len()
    )
    .map_err(|e| e.to_string())?;
    let params = StyleParams::for_style(style);
    for (rec, png_opt) in records {
        let (parsed, _) = parse_kage_lossy(&rec.kage);
        let rendered = render_glyph(&parsed, store, params);
        let svg = to_svg(&rendered, 120);
        let img_html = png_opt
            .as_ref()
            .map(|u| format!("<img src='{u}' style='filter:brightness(0)'>"))
            .unwrap_or_default();
        writeln!(
            w,
            "<div class='card'><strong>{}</strong> ({})<br>IoU: {:.3} | Chamfer: {:.2} | MaxMissing: {} | {}<div class='imgs'><div class='box'>{img_html}</div><div class='box'>{svg}</div></div><code>{}</code></div>",
            rec.id,
            rec.strategy.as_deref().unwrap_or("-"),
            rec.quality.iou,
            rec.quality.chamfer_kage,
            rec.quality.max_missing_blob,
            rec.reviewer_status,
            rec.kage
        )
        .map_err(|e| e.to_string())?;
    }
    writeln!(w, "</div></body></html>").map_err(|e| e.to_string())?;
    w.flush().map_err(|e| e.to_string())
}

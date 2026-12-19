mod audit_naturalness;
mod cursive;
mod eval_batch;
mod holdout;
mod kage_output;
mod purify_catalog;
mod reviews;
mod server;

use std::collections::{BTreeMap, HashMap};
use std::fs::File;
use std::io::{BufWriter, Write};
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, RwLock};

use clap::{Parser, Subcommand, ValueEnum};
use moji_glyph_io::{
    FontAlignMode, ScriptHint, audit_missing_gj, extract_acgjm_ttf_from_zip,
    extract_font_glyph_by_codepoint_opts, is_non_empty_kage, load_gj_codes_csv,
    load_glyphwiki_dump, load_image_bytes, load_missing_gj_jsonl, write_audit_outputs,
};
use moji_kage_ai::neural::dataset::apply_elastic_kuzushiji_warp;
use moji_kage_ai::neural::{
    GlyphEncoderNet, KageStrokeNet, TrainConfig, batch_features_to_tensor, load_module_bpk,
    resolve_burn_device, train_encoder, train_stroke_net,
};
use moji_kage_ai::{
    DerivationResult, GlyphIndex, HybridKageDeriver, TriageStatus, merge_approved_into_dataset,
    quantize_unit_emb,
};
use moji_kage_engine::{
    FontStyle, StyleParams, raster::rasterize_doc_glyph as rasterize_glyph,
    render_doc_glyph as render_glyph, rendered_to_svg as to_svg,
};
use moji_kage_format::MemoryGlyphStore as MemoryComponentStore;
use moji_kage_format::doc::{KageEntry, KageGlyph, parse_kage_lossy, resolve_glyph};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::server::{
    SavedDraftRecord, ServerState, build_router, canonical_gj_glyphwiki_name,
    collect_export_bundle, load_drafts_jsonl, persist_drafts_jsonl,
};

#[derive(Parser)]
#[command(
    name = "moji-kage-ai",
    version,
    about = "Pure Rust KAGE AI Engine, GJ Auditor & Web Editor Server"
)]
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
    /// Compare Mincho refinements with and without brush guidance.
    FitMincho(cursive::mincho_fit::Args),
    /// Repair split T junctions in a frozen selection without changing standard KAGE.
    FitJunctions(cursive::mincho_fit::junction::Args),
    /// Rerender a frozen Fit-Gap corpus with independent references.
    RenderMilestone(cursive::milestone::Args),
    /// Fast batch Mincho evaluator matching WASM Fit-Gap quality parity.
    EvalBatch(eval_batch::Args),
    /// Audit KAGE grammar/ornament naturalness across gj-catalog.json and optionally re-triage.
    AuditNaturalness(audit_naturalness::Args),
    /// v0.4.0 Phase 3: component-preserving re-derivation and catalog purification across gj-catalog.json.
    PurifyCatalog(purify_catalog::Args),
    /// Experimental cursive fitting using expanded KAGE and IPAmj or GJ outlines.
    FitCursive {
        /// Keep the input KAGE skeleton fixed as fallback and measure width-only fitting.
        #[arg(long)]
        lock_standard: bool,
        /// Refit displaced pen runs and subdivide long curves.
        #[arg(long)]
        refine: bool,
        #[arg(long)]
        input: PathBuf,
        #[arg(long, required_unless_present = "acgjm", conflicts_with = "acgjm")]
        ipamj: Option<PathBuf>,
        /// GJ reference font. Verify each PUA mapping against its glyph name.
        #[arg(long, requires = "lock_standard")]
        acgjm: Option<PathBuf>,
        /// Generate a separate GJ reinspection candidate without unsupported connecting strokes.
        #[arg(long, requires_all = ["acgjm","refine"])]
        trim_strays: bool,
        #[arg(long)]
        out_dir: PathBuf,
    },
    /// Isolate GJ pen trimming from subsequent refitting.
    AuditTrim {
        #[arg(long)]
        input: PathBuf,
        #[arg(long)]
        acgjm: PathBuf,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        previews: bool,
        /// Apply the cut directly to a matching gj_cursive.py selected.json.
        #[arg(long)]
        selected: Option<PathBuf>,
        /// Propose a separate upright hook repair on the stored brush.
        #[arg(long, requires = "selected")]
        recover_hooks: bool,
        /// Fit exposed Mincho serifs and square feet on the selected brush.
        #[arg(long, requires = "selected")]
        fit_terminals: bool,
    },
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
        #[arg(long)]
        approved_drafts: Option<PathBuf>,
        #[arg(long)]
        include_high_confidence: bool,
    },
    /// Train Pure Rust Burn neural model (GlyphEncoderNet or KageStrokeNet)
    Train {
        /// Reserve the same number of families per script as eval or bench
        #[arg(long, default_value_t = 0)]
        holdout_per_script: usize,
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
        #[arg(long)]
        approved_drafts: Option<PathBuf>,
        #[arg(long)]
        include_high_confidence: bool,
    },
    /// Export approved/high-confidence GJ drafts plus transitive 99: dependencies and optional Mincho TTF
    ExportKage {
        #[arg(long, required = true)]
        drafts: Vec<PathBuf>,
        #[arg(long)]
        dump: Option<PathBuf>,
        #[arg(long)]
        index: Option<PathBuf>,
        #[arg(long, default_value = "high_confidence")]
        min_status: String,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        ttf: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
    },
    /// Export static browser-reviewable GJ showcase JSON bundle (ref PNGs + candidates + 99: dependencies)
    ExportShowcase {
        #[arg(long, required = true)]
        drafts: Vec<PathBuf>,
        #[arg(long)]
        missing_gj: PathBuf,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        dump: Option<PathBuf>,
        #[arg(long)]
        index: Option<PathBuf>,
        #[arg(long)]
        out: PathBuf,
        #[arg(long, default_value = "Phase 4")]
        phase: String,
        #[arg(long)]
        no_ref_png: bool,
        #[arg(long, default_value_t = 2)]
        max_candidates: usize,
    },
    /// Recheck an existing GJ catalog and repair structural errors in machine drafts
    RefineCatalog {
        #[arg(long)]
        catalog: PathBuf,
        /// Optionally compare the repaired glyphs with a fresh derive JSONL
        #[arg(long, requires = "dump")]
        drafts: Option<PathBuf>,
        #[arg(long, requires = "drafts")]
        dump: Option<PathBuf>,
        #[arg(long)]
        acgjm: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long, default_value = "GJ-2026-12-13.3")]
        phase: String,
        /// Run reference-verified Mincho+Gothic junction and counter-leak repair across catalog
        #[arg(long)]
        cross_style: bool,
    },
    /// Derive KAGE definitions from image, font glyph, or missing-GJ list
    Derive {
        /// Editor review JSONL for learning preferences between close GJ candidates
        #[arg(long, requires_all = ["rank_drafts", "missing_gj", "acgjm"], conflicts_with_all = ["image", "font"])]
        rank_reviews: Option<PathBuf>,
        /// Original draft JSONL containing the alternatives shown to reviewers
        #[arg(long, requires = "rank_reviews")]
        rank_drafts: Option<PathBuf>,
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
        resume: bool,
        #[arg(long)]
        jobs: Option<usize>,
        #[arg(long, default_value_t = 50)]
        checkpoint_every: usize,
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
    /// Run deterministic multi-cohort benchmark (Missing GJ + held-out scripts) with optional baseline comparison
    Bench {
        #[arg(long)]
        index: PathBuf,
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        missing_gj: PathBuf,
        #[arg(long)]
        acgjm: PathBuf,
        #[arg(long)]
        encoder_model: Option<PathBuf>,
        #[arg(long)]
        stroke_model: Option<PathBuf>,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        compare: Option<PathBuf>,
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
        dump: Option<PathBuf>,
        #[arg(long)]
        index: Option<PathBuf>,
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

fn load_approved_pairs_from_jsonl(
    path: &std::path::Path,
    include_high_confidence: bool,
) -> Vec<(String, String)> {
    let drafts = load_drafts_jsonl(path);
    let mut pairs: Vec<(String, String)> = drafts
        .into_values()
        .filter(|r| {
            is_non_empty_kage(&r.kage)
                && (r.reviewer_status == "approved"
                    || (include_high_confidence
                        && (r.reviewer_status == "high_confidence"
                            || r.quality.status == TriageStatus::HighConfidence)))
        })
        .map(|r| (canonical_gj_glyphwiki_name(&r.id), r.kage))
        .collect();
    pairs.sort_by(|a, b| a.0.cmp(&b.0));
    pairs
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
        Commands::FitJunctions(args) => cursive::mincho_fit::junction::run(args)?,
        Commands::FitMincho(args) => cursive::mincho_fit::run(args)?,
        Commands::RenderMilestone(args) => cursive::milestone::run(args)?,
        Commands::EvalBatch(args) => eval_batch::run(args)?,
        Commands::AuditNaturalness(args) => audit_naturalness::run(args)?,
        Commands::PurifyCatalog(args) => purify_catalog::run(args)?,
        Commands::FitCursive {
            lock_standard,
            refine,
            input,
            ipamj,
            acgjm,
            trim_strays,
            out_dir,
        } => {
            let gj = acgjm.is_some();
            let font = acgjm.or(ipamj).ok_or("missing reference font")?;
            cursive::run(
                &input,
                &font,
                &out_dir,
                refine,
                lock_standard,
                gj,
                trim_strays,
            )?;
        }
        Commands::AuditTrim {
            input,
            acgjm,
            out_dir,
            previews,
            selected,
            recover_hooks,
            fit_terminals,
        } => cursive::audit::run(
            &input,
            &acgjm,
            &out_dir,
            previews,
            selected.as_deref(),
            recover_hooks,
            fit_terminals,
        )?,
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
            eprintln!(
                "Loaded {} GlyphWiki definitions. Auditing {} GJ entries...",
                gw.names.len(),
                codes.len()
            );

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
            approved_drafts,
            include_high_confidence,
        } => {
            eprintln!("Loading GlyphWiki dump {}...", dump.display());
            let mut gw = load_glyphwiki_dump(&dump).map_err(|e| e.to_string())?;
            if let Some(ref dp) = approved_drafts {
                let pairs = load_approved_pairs_from_jsonl(dp, include_high_confidence);
                let merged = merge_approved_into_dataset(&mut gw, &pairs);
                eprintln!(
                    "Merged {merged} approved drafts from {} into dataset",
                    dp.display()
                );
            }
            eprintln!("Building visual+structural index (max_entries={max_entries:?})...");
            let mut index = GlyphIndex::build_from_dataset(&gw, max_entries, all);

            if let Some(enc) = load_optional_encoder(encoder_model.as_ref())? {
                eprintln!(
                    "Computing Burn GlyphEncoderNet 128-d quantized embeddings across {} entries...",
                    index.entries.len()
                );
                let dev = resolve_burn_device("flex");
                let params = StyleParams::mincho();
                let total = index.entries.len();
                for (chunk_idx, chunk) in index.entries.chunks_mut(64).enumerate() {
                    let feats: Vec<moji_glyph_io::GlyphFeatures> = chunk
                        .par_iter()
                        .map(|entry| {
                            let (parsed, _) = parse_kage_lossy(&entry.kage);
                            let mask = rasterize_glyph(&parsed, &gw.store, params, 64);
                            moji_glyph_io::extract_features_from_ink(&mask, 64)
                        })
                        .collect();
                    let refs: Vec<&moji_glyph_io::GlyphFeatures> = feats.iter().collect();
                    let embs = enc.embed_batch(batch_features_to_tensor(&refs, &dev));
                    for (entry, emb) in chunk.iter_mut().zip(embs) {
                        entry.neural_emb = None;
                        entry.neural_emb_i8 = Some(quantize_unit_emb(&emb));
                    }
                    let done = ((chunk_idx + 1) * 64).min(total);
                    if done % 5120 < 64 || done == total {
                        eprintln!("  embedded {done}/{total}");
                    }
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
            holdout_per_script,
            dump,
            model,
            out,
            epochs,
            batch_size,
            max_samples,
            device,
            lr,
            approved_drafts,
            include_high_confidence,
        } => {
            eprintln!("Loading GlyphWiki dump {}...", dump.display());
            let mut gw = load_glyphwiki_dump(&dump).map_err(|e| e.to_string())?;
            let held = holdout::Holdout::select(&gw, holdout_per_script);
            let mut priority_names = if let Some(ref dp) = approved_drafts {
                let pairs = load_approved_pairs_from_jsonl(dp, include_high_confidence);
                let merged = merge_approved_into_dataset(&mut gw, &pairs);
                eprintln!(
                    "Merged {merged} approved drafts for Burn retraining from {}",
                    dp.display()
                );
                pairs.into_iter().map(|(n, _)| n).collect()
            } else {
                Vec::new()
            };
            if holdout_per_script > 0 {
                held.exclude_training(&mut gw, &mut priority_names);
            }
            let cfg = TrainConfig {
                epochs,
                batch_size,
                max_samples,
                learning_rate: lr,
                device_name: device,
                seed: 42,
                priority_names,
            };
            let metrics = match model {
                TrainModelArg::Encoder => train_encoder(&gw, &cfg, &out)?,
                TrainModelArg::Stroke => train_stroke_net(&gw, &cfg, &out)?,
            };
            let metrics_path = out.with_extension("metrics.json");
            std::fs::write(
                &metrics_path,
                serde_json::to_string_pretty(&metrics).unwrap(),
            )
            .map_err(|e| e.to_string())?;
            println!("{}", serde_json::to_string_pretty(&metrics).unwrap());
        }

        Commands::ExportKage {
            drafts,
            dump,
            index,
            min_status,
            out_dir,
            ttf,
            acgjm,
        } => {
            let mut merged_drafts: HashMap<String, SavedDraftRecord> = HashMap::new();
            for dp in &drafts {
                let loaded = load_drafts_jsonl(dp);
                for (id, rec) in loaded {
                    merged_drafts.insert(id, rec);
                }
            }
            let draft_vec: Vec<SavedDraftRecord> = merged_drafts.into_values().collect();
            let store = if let Some(ref dump_path) = dump {
                load_glyphwiki_dump(dump_path)
                    .map_err(|e| e.to_string())?
                    .store
            } else if let Some(ref idx_path) = index {
                let gidx = GlyphIndex::load_from_file(idx_path).map_err(|e| e.to_string())?;
                let mut s = MemoryComponentStore::new();
                gidx.populate_component_store(&mut s);
                s
            } else {
                MemoryComponentStore::new()
            };

            let bundle = collect_export_bundle(&draft_vec, &store, &min_status);
            std::fs::create_dir_all(&out_dir).map_err(|e| e.to_string())?;
            let dump_out = out_dir.join("gj-kage-dump.txt");
            let manifest_out = out_dir.join("gj-kage-manifest.json");
            std::fs::write(&dump_out, &bundle.dump_text).map_err(|e| e.to_string())?;
            let manifest_json = serde_json::to_string_pretty(&bundle.manifest).unwrap();
            std::fs::write(&manifest_out, manifest_json).map_err(|e| e.to_string())?;

            let mut summary = serde_json::json!({
                "exported_count": bundle.exported_count,
                "dependency_count": bundle.dependency_count,
                "unresolved_dependencies": bundle.unresolved_dependencies,
                "dump_path": dump_out.display().to_string(),
                "manifest_path": manifest_out.display().to_string(),
            });
            if let Some(ref ttf_out) = ttf {
                let acgjm_bytes = if let Some(ref zpath) = acgjm {
                    Some(extract_acgjm_ttf_from_zip(zpath).map_err(|e| e.to_string())?)
                } else {
                    None
                };
                let by_gw: HashMap<String, &SavedDraftRecord> = draft_vec
                    .iter()
                    .filter(|r| crate::server::draft_matches_min_status(r, &min_status))
                    .map(|r| (canonical_gj_glyphwiki_name(&r.id), r))
                    .collect();
                let ttf_summary = kage_output::build_bundle_ttf(
                    &bundle,
                    &by_gw,
                    &store,
                    acgjm_bytes.as_deref(),
                    ttf_out,
                )?;
                summary["ttf"] = serde_json::to_value(&ttf_summary).unwrap();
            }
            println!("{}", serde_json::to_string_pretty(&summary).unwrap());
        }

        Commands::ExportShowcase {
            drafts,
            missing_gj,
            acgjm,
            dump,
            index,
            out,
            phase,
            no_ref_png,
            max_candidates,
        } => {
            let mut merged_drafts: HashMap<String, SavedDraftRecord> = HashMap::new();
            for dp in &drafts {
                let loaded = load_drafts_jsonl(dp);
                for (id, rec) in loaded {
                    merged_drafts.insert(id, rec);
                }
            }
            let draft_vec: Vec<SavedDraftRecord> = merged_drafts.into_values().collect();
            let missing_entries = load_missing_gj_jsonl(&missing_gj).map_err(|e| e.to_string())?;
            let acgjm_ttf = if no_ref_png {
                None
            } else {
                let zpath = acgjm.ok_or("--acgjm required unless --no-ref-png is set")?;
                Some(extract_acgjm_ttf_from_zip(&zpath).map_err(|e| e.to_string())?)
            };
            let store = if let Some(ref dump_path) = dump {
                load_glyphwiki_dump(dump_path)
                    .map_err(|e| e.to_string())?
                    .store
            } else if let Some(ref idx_path) = index {
                let gidx = GlyphIndex::load_from_file(idx_path).map_err(|e| e.to_string())?;
                let mut s = MemoryComponentStore::new();
                gidx.populate_component_store(&mut s);
                s
            } else {
                MemoryComponentStore::new()
            };

            let pack = kage_output::build_showcase_pack(
                &draft_vec,
                &missing_entries,
                acgjm_ttf.as_deref(),
                &store,
                &phase,
                !no_ref_png,
                max_candidates,
            );
            if let Some(parent) = out.parent() {
                std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
            }
            let json_str = serde_json::to_string(&pack).map_err(|e| e.to_string())?;
            std::fs::write(&out, json_str.as_bytes()).map_err(|e| e.to_string())?;
            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::json!({
                    "items": pack.items.len(),
                    "dependencies": pack.dependencies.len(),
                    "bytes": json_str.len(),
                    "out": out.display().to_string(),
                }))
                .unwrap()
            );
        }

        Commands::RefineCatalog {
            catalog,
            acgjm,
            drafts,
            dump,
            out,
            phase,
            cross_style,
        } => {
            let raw = std::fs::read(&catalog).map_err(|e| e.to_string())?;
            let mut pack = serde_json::from_slice(&raw).map_err(|e| e.to_string())?;
            let font = extract_acgjm_ttf_from_zip(&acgjm).map_err(|e| e.to_string())?;
            let store = match dump {
                Some(path) => load_glyphwiki_dump(&path).map_err(|e| e.to_string())?.store,
                None => MemoryComponentStore::new(),
            };
            let changed = if cross_style {
                let summary =
                    kage_output::cross_style_repair_catalog(&mut pack, &font, store, &phase)?;
                eprintln!("{summary}");
                summary.changed_items
            } else {
                let drafts = drafts
                    .as_deref()
                    .map(reviews::records)
                    .transpose()?
                    .unwrap_or_default();
                kage_output::refine_catalog(&mut pack, &font, &drafts, store, &phase)?
            };
            let data = serde_json::to_vec(&pack).map_err(|e| e.to_string())?;
            let mut temp = out.as_os_str().to_owned();
            temp.push(".tmp");
            let mut file = File::create_new(&temp).map_err(|e| e.to_string())?;
            if let Err(e) = file
                .write_all(&data)
                .and_then(|_| std::fs::rename(&temp, &out))
            {
                let _ = std::fs::remove_file(&temp);
                return Err(e.to_string());
            }
            eprintln!("Updated {changed} definitions in {}", out.display());
        }
        Commands::Derive {
            rank_reviews,
            rank_drafts,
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
            resume,
            jobs,
            checkpoint_every,
            out,
            html,
        } => {
            let index = GlyphIndex::load_from_file(&index_path).map_err(|e| e.to_string())?;
            let store = load_store_from_dump_or_index(dump.as_ref(), &index)?;
            let enc = load_optional_encoder(encoder_model.as_ref())?;
            let snet = load_optional_stroke(stroke_model.as_ref())?;
            let fstyle: FontStyle = style.into();

            let mut drafts_map: HashMap<String, SavedDraftRecord> = if resume && out.exists() {
                load_drafts_jsonl(&out)
            } else {
                HashMap::new()
            };
            let mut records: Vec<(SavedDraftRecord, Option<String>)> = Vec::new();
            let mut newly_derived_count = 0usize;

            if let Some(img_path) = image {
                let mut deriver = HybridKageDeriver::new(&index, &store, fstyle);
                if let Some(ref e) = enc {
                    deriver.encoder_net = Some(e);
                }
                if let Some(ref s) = snet {
                    deriver.stroke_net = Some(s);
                }
                let bytes = std::fs::read(&img_path).map_err(|e| e.to_string())?;
                let id = img_path
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("image");
                let target =
                    load_image_bytes(id, &bytes, script.into()).map_err(|e| e.to_string())?;
                let res = deriver.derive(&target, 5);
                let rec = record_from_result(&res, None, None);
                records.push((rec, target.preview_png_data_url));
                for (rec, _) in &records {
                    drafts_map.insert(rec.id.clone(), rec.clone());
                }
                newly_derived_count = records.len();
                persist_drafts_jsonl(&out, &drafts_map).map_err(|e| e.to_string())?;
            } else if let Some(font_path) = font {
                let mut deriver = HybridKageDeriver::new(&index, &store, fstyle);
                if let Some(ref e) = enc {
                    deriver.encoder_net = Some(e);
                }
                if let Some(ref s) = snet {
                    deriver.stroke_net = Some(s);
                }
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
                for (rec, _) in &records {
                    drafts_map.insert(rec.id.clone(), rec.clone());
                }
                newly_derived_count = records.len();
                persist_drafts_jsonl(&out, &drafts_map).map_err(|e| e.to_string())?;
            } else if let Some(gj_jsonl) = missing_gj {
                let acgjm_zip = acgjm.ok_or("--acgjm required with --missing-gj")?;
                let ttf = extract_acgjm_ttf_from_zip(&acgjm_zip).map_err(|e| e.to_string())?;
                let ranker = match (rank_reviews, rank_drafts) {
                    (Some(reviews), Some(drafts)) => {
                        Some(reviews::train(&reviews, &drafts, &ttf, &store, fstyle)?)
                    }
                    _ => None,
                };
                let entries = load_missing_gj_jsonl(&gj_jsonl).map_err(|e| e.to_string())?;
                let limit_take = if limit == 0 { usize::MAX } else { limit };
                let slice: Vec<_> = entries.into_iter().skip(offset).take(limit_take).collect();
                let todo: Vec<_> = slice
                    .into_iter()
                    .filter(|entry| !drafts_map.contains_key(&entry.figure_name))
                    .collect();
                let total_todo = todo.len();
                let need_preview = html.is_some();
                eprintln!(
                    "Deriving {total_todo} missing GJ entries (resumed {} existing, checkpoint_every={checkpoint_every})...",
                    drafts_map.len()
                );
                let batch_t0 = std::time::Instant::now();
                let done_ctr = AtomicUsize::new(0);
                let derive_chunk =
                    |chunk: &[moji_glyph_io::GjAuditEntry]| -> Vec<(SavedDraftRecord, Option<String>)> {
                        chunk
                            .par_iter()
                            .filter_map(|entry| {
                                let target = extract_font_glyph_by_codepoint_opts(
                                    &entry.figure_name,
                                    &ttf,
                                    entry.provisional_codepoint,
                                    FontAlignMode::EmBox,
                                    Some(entry.script_hint),
                                    need_preview,
                                )
                                .ok()?;
                                let mut local_deriver =
                                    HybridKageDeriver::new(&index, &store, fstyle);
                                if let Some(ref e) = enc {
                                    local_deriver.encoder_net = Some(e);
                                }
                                if let Some(ref s) = snet {
                                    local_deriver.stroke_net = Some(s);
                                }
                                let res = local_deriver.derive_ranked(&target, 5, ranker.as_ref());
                                let rec = record_from_result(
                                    &res,
                                    Some(entry.figure_name.clone()),
                                    Some(entry.provisional_codepoint_hex.clone()),
                                );
                                let done = done_ctr.fetch_add(1, Ordering::Relaxed) + 1;
                                if done.is_multiple_of(10) || done == total_todo {
                                    eprintln!("  derived {done}/{total_todo}");
                                }
                                Some((rec, target.preview_png_data_url))
                            })
                            .collect()
                    };
                let pool = jobs
                    .map(|n| {
                        rayon::ThreadPoolBuilder::new()
                            .num_threads(n.max(1))
                            .build()
                            .map_err(|e| e.to_string())
                    })
                    .transpose()?;
                let step = checkpoint_every.max(1);
                for chunk in todo.chunks(step) {
                    let chunk_res = if let Some(ref p) = pool {
                        p.install(|| derive_chunk(chunk))
                    } else {
                        derive_chunk(chunk)
                    };
                    let mut chunk_new = 0usize;
                    for (rec, preview) in chunk_res {
                        drafts_map.insert(rec.id.clone(), rec.clone());
                        if need_preview {
                            records.push((rec, preview));
                        }
                        chunk_new += 1;
                        newly_derived_count += 1;
                    }
                    persist_drafts_jsonl(&out, &drafts_map).map_err(|e| e.to_string())?;
                    let done_now = done_ctr.load(Ordering::Relaxed);
                    let total_n = drafts_map.len();
                    let high_n = drafts_map
                        .values()
                        .filter(|r| r.quality.status == TriageStatus::HighConfidence)
                        .count();
                    let mean_iou_now: f32 = drafts_map.values().map(|r| r.quality.iou).sum::<f32>()
                        / total_n.max(1) as f32;
                    let elapsed_min = (batch_t0.elapsed().as_secs_f64() / 60.0).max(1e-4);
                    let rate_per_min = done_now as f64 / elapsed_min;
                    let rem_min = if rate_per_min > 0.0 {
                        (total_todo.saturating_sub(done_now) as f64) / rate_per_min
                    } else {
                        0.0
                    };
                    eprintln!(
                        "  checkpoint {done_now}/{total_todo} (+{chunk_new}) | total={total_n}, high={high_n} ({:.1}%), mean_iou={mean_iou_now:.3}, {rate_per_min:.1}/min, ETA {:.1}m",
                        100.0 * (high_n as f64 / total_n.max(1) as f64),
                        rem_min,
                    );
                }
                if todo.is_empty() {
                    persist_drafts_jsonl(&out, &drafts_map).map_err(|e| e.to_string())?;
                }
            } else {
                return Err("specify --image, --font, or --missing-gj".into());
            }

            if let Some(html_path) = html {
                write_html_report(&html_path, &records, &store, fstyle)?;
            }

            let n = drafts_map.len().max(1) as f32;
            let mean_iou: f32 = drafts_map.values().map(|r| r.quality.iou).sum::<f32>() / n;
            let mean_chamfer: f32 = drafts_map
                .values()
                .map(|r| r.quality.chamfer_kage)
                .sum::<f32>()
                / n;
            let high = drafts_map
                .values()
                .filter(|r| r.quality.status == TriageStatus::HighConfidence)
                .count();
            let review = drafts_map
                .values()
                .filter(|r| r.quality.status == TriageStatus::NeedsReview)
                .count();
            let abstain = drafts_map
                .values()
                .filter(|r| r.quality.status == TriageStatus::Abstain)
                .count();

            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::json!({
                    "count": drafts_map.len(),
                    "newly_derived": newly_derived_count,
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
            let mut index = GlyphIndex::load_from_file(&index_path).map_err(|e| e.to_string())?;
            let all_eval =
                holdout::Holdout::select(&gw, (samples / 3).max(4)).reserve(&gw, &mut index);
            let enc = load_optional_encoder(encoder_model.as_ref())?;
            let snet = load_optional_stroke(stroke_model.as_ref())?;

            let mut deriver = HybridKageDeriver::new(&index, &gw.store, FontStyle::Mincho);
            if let Some(ref e) = enc {
                deriver.encoder_net = Some(e);
            }
            if let Some(ref s) = snet {
                deriver.stroke_net = Some(s);
            }

            let results: Vec<(ScriptHint, DerivationResult)> = all_eval
                .iter()
                .enumerate()
                .filter_map(|(i, (name, kage, hint, warp))| {
                    let (mut parsed, _) = parse_kage_lossy(kage);
                    let style = if *warp {
                        let exp = resolve_glyph(&parsed, &gw.store, 12);
                        let mut strokes: Vec<_> = exp.into_iter().map(|e| e.stroke).collect();
                        apply_elastic_kuzushiji_warp(&mut strokes, i as u64 + 99);
                        parsed = KageGlyph {
                            entries: strokes.into_iter().map(KageEntry::Stroke).collect(),
                        };
                        let mut p = StyleParams::mincho();
                        p.mincho.horiz_half_w = 3.2;
                        p.mincho.vert_half_w = 7.4;
                        p
                    } else {
                        StyleParams::mincho()
                    };
                    let mask128 = rasterize_glyph(&parsed, &gw.store, style, 128);
                    let target = moji_glyph_io::build_target_glyph(
                        name,
                        mask128,
                        *hint,
                        if *hint == ScriptHint::Kanji {
                            0.2
                        } else {
                            0.85
                        },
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
                let mean_chamfer: f32 = items
                    .iter()
                    .map(|r| r.best.quality.chamfer_kage)
                    .sum::<f32>()
                    / n;
                let mean_blob: f32 = items
                    .iter()
                    .map(|r| r.best.quality.max_missing_blob as f32)
                    .sum::<f32>()
                    / n;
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

        Commands::Bench {
            index: index_path,
            dump,
            missing_gj,
            acgjm,
            encoder_model,
            stroke_model,
            out,
            compare,
        } => {
            let gw = load_glyphwiki_dump(&dump).map_err(|e| e.to_string())?;
            let mut index = GlyphIndex::load_from_file(&index_path).map_err(|e| e.to_string())?;
            let held_all = holdout::Holdout::select(&gw, 6).reserve(&gw, &mut index);
            let ttf = extract_acgjm_ttf_from_zip(&acgjm).map_err(|e| e.to_string())?;
            let missing_entries = load_missing_gj_jsonl(&missing_gj).map_err(|e| e.to_string())?;
            let enc = load_optional_encoder(encoder_model.as_ref())?;
            let snet = load_optional_stroke(stroke_model.as_ref())?;

            let target_names: std::collections::HashSet<_> = missing_entries
                .iter()
                .map(|row| row.glyphwiki_name.as_str())
                .collect();
            index
                .entries
                .retain(|e| !target_names.contains(e.name.as_str()));
            let run_gj_slice = |offset: usize, limit: usize| -> Vec<BenchItem> {
                let slice: Vec<_> = missing_entries.iter().skip(offset).take(limit).collect();
                slice
                    .into_par_iter()
                    .filter_map(|entry| {
                        let target = extract_font_glyph_by_codepoint_opts(
                            &entry.figure_name,
                            &ttf,
                            entry.provisional_codepoint,
                            FontAlignMode::EmBox,
                            Some(entry.script_hint),
                            false,
                        )
                        .ok()?;
                        let mut local_deriver =
                            HybridKageDeriver::new(&index, &gw.store, FontStyle::Mincho);
                        if let Some(ref e) = enc {
                            local_deriver.encoder_net = Some(e);
                        }
                        if let Some(ref s) = snet {
                            local_deriver.stroke_net = Some(s);
                        }
                        let res = local_deriver.derive(&target, 3);
                        Some(bench_item_from_result(&res))
                    })
                    .collect()
            };

            let early_items = run_gj_slice(0, 15);
            let kanji_items = run_gj_slice(800, 15);
            let complex_items = run_gj_slice(1600, 15);

            let held_items: Vec<BenchItem> = held_all
                .into_par_iter()
                .enumerate()
                .filter_map(|(i, (name, kage, hint, warp))| {
                    let (mut parsed, _) = parse_kage_lossy(&kage);
                    let style = if warp {
                        let exp = resolve_glyph(&parsed, &gw.store, 12);
                        let mut strokes: Vec<_> = exp.into_iter().map(|e| e.stroke).collect();
                        apply_elastic_kuzushiji_warp(&mut strokes, i as u64 + 99);
                        parsed = KageGlyph {
                            entries: strokes.into_iter().map(KageEntry::Stroke).collect(),
                        };
                        let mut p = StyleParams::mincho();
                        p.mincho.horiz_half_w = 3.2;
                        p.mincho.vert_half_w = 7.4;
                        p
                    } else {
                        StyleParams::mincho()
                    };
                    let mask128 = rasterize_glyph(&parsed, &gw.store, style, 128);
                    let target = moji_glyph_io::build_target_glyph(
                        name,
                        mask128,
                        hint,
                        if hint == ScriptHint::Kanji { 0.2 } else { 0.85 },
                        1,
                        false,
                    );
                    if target.features_128.ink_ratio < 0.005 {
                        return None;
                    }
                    let mut local_deriver =
                        HybridKageDeriver::new(&index, &gw.store, FontStyle::Mincho);
                    if let Some(ref e) = enc {
                        local_deriver.encoder_net = Some(e);
                    }
                    if let Some(ref s) = snet {
                        local_deriver.stroke_net = Some(s);
                    }
                    let res = local_deriver.derive(&target, 3);
                    Some(bench_item_from_result(&res))
                })
                .collect();

            let report = BenchReport {
                cohorts: vec![
                    summarize_cohort("gj_early_15", early_items),
                    summarize_cohort("gj_kanji_15", kanji_items),
                    summarize_cohort("gj_complex_15", complex_items),
                    summarize_cohort("heldout_multi", held_items),
                ],
            };

            if let Some(parent) = out.parent() {
                std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
            }
            let f = File::create(&out).map_err(|e| e.to_string())?;
            serde_json::to_writer_pretty(BufWriter::new(f), &report).map_err(|e| e.to_string())?;

            if let Some(base_path) = compare {
                let bf = File::open(&base_path).map_err(|e| e.to_string())?;
                let base: BenchReport = serde_json::from_reader(bf).map_err(|e| e.to_string())?;
                print_bench_comparison(&base, &report);
            } else {
                print_bench_summary(&report);
            }
            eprintln!("Wrote benchmark report to {}", out.display());
        }

        Commands::Render {
            kage,
            style,
            size,
            dump,
            index,
            out,
        } => {
            let (glyph, diags) = parse_kage_lossy(&kage);
            if !diags.is_empty() {
                eprintln!("warnings: {diags:?}");
            }
            let rendered = if let Some(dump_path) = dump {
                let gw = load_glyphwiki_dump(&dump_path).map_err(|e| e.to_string())?;
                render_glyph(&glyph, &gw.store, StyleParams::for_style(style.into()))
            } else if let Some(idx_path) = index {
                let gidx = GlyphIndex::load_from_file(&idx_path).map_err(|e| e.to_string())?;
                let mut store = MemoryComponentStore::new();
                gidx.populate_component_store(&mut store);
                render_glyph(&glyph, &store, StyleParams::for_style(style.into()))
            } else {
                let store = MemoryComponentStore::new();
                render_glyph(&glyph, &store, StyleParams::for_style(style.into()))
            };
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
                eprintln!(
                    "Loading full GlyphWiki component store from {}...",
                    dump_path.display()
                );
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

#[derive(Debug, Clone, Serialize, Deserialize)]
struct BenchReport {
    cohorts: Vec<CohortReport>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct CohortReport {
    name: String,
    count: usize,
    mean_iou: f32,
    median_iou: f32,
    mean_chamfer_kage: f32,
    mean_max_missing_blob: f32,
    mean_strokes: f32,
    median_strokes: usize,
    max_strokes: usize,
    mean_tiny_strokes: f32,
    component_reuse_rate: f32,
    high_confidence: usize,
    needs_review: usize,
    abstain: usize,
    strategies: BTreeMap<String, usize>,
    items: Vec<BenchItem>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct BenchItem {
    id: String,
    script: String,
    strategy: String,
    source_reference: Option<String>,
    iou: f32,
    chamfer_kage: f32,
    max_missing_blob: usize,
    stroke_count: usize,
    component_count: usize,
    tiny_strokes: usize,
    #[serde(default)]
    topology: moji_kage_ai::Topology,
    status: TriageStatus,
}

fn count_tiny_chord_strokes(kage: &str, max_chord: f32) -> usize {
    let (glyph, _) = parse_kage_lossy(kage);
    glyph
        .entries
        .iter()
        .filter(|e| match e {
            KageEntry::Stroke(s) if s.points.len() >= 2 => {
                let p0 = s.points[0];
                let p1 = *s.points.last().unwrap();
                p0.dist(p1) < max_chord
            }
            _ => false,
        })
        .count()
}

fn bench_item_from_result(res: &DerivationResult) -> BenchItem {
    let q = &res.best.quality;
    let tiny_strokes = count_tiny_chord_strokes(&res.best.kage, 9.0);
    BenchItem {
        id: res.target_id.clone(),
        script: res.script_hint.as_str().to_string(),
        strategy: res.best.strategy.as_str().to_string(),
        source_reference: res.best.source_reference.clone(),
        iou: q.iou,
        chamfer_kage: q.chamfer_kage,
        max_missing_blob: q.max_missing_blob,
        stroke_count: q.stroke_count,
        component_count: q.component_count,
        tiny_strokes,
        topology: q.topology,
        status: q.status,
    }
}

fn summarize_cohort(name: &str, items: Vec<BenchItem>) -> CohortReport {
    let count = items.len();
    let n = count.max(1) as f32;
    let mean_iou = items.iter().map(|i| i.iou).sum::<f32>() / n;
    let mean_chamfer_kage = items.iter().map(|i| i.chamfer_kage).sum::<f32>() / n;
    let mean_max_missing_blob = items.iter().map(|i| i.max_missing_blob as f32).sum::<f32>() / n;
    let mean_strokes = items.iter().map(|i| i.stroke_count as f32).sum::<f32>() / n;
    let mean_tiny_strokes = items.iter().map(|i| i.tiny_strokes as f32).sum::<f32>() / n;
    let comp_used = items.iter().filter(|i| i.component_count > 0).count();
    let component_reuse_rate = comp_used as f32 / n;

    let mut ious: Vec<f32> = items.iter().map(|i| i.iou).collect();
    ious.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let median_iou = if ious.is_empty() {
        0.0
    } else {
        ious[ious.len() / 2]
    };

    let mut strokes: Vec<usize> = items.iter().map(|i| i.stroke_count).collect();
    strokes.sort_unstable();
    let median_strokes = if strokes.is_empty() {
        0
    } else {
        strokes[strokes.len() / 2]
    };
    let max_strokes = strokes.last().copied().unwrap_or(0);

    let high_confidence = items
        .iter()
        .filter(|i| i.status == TriageStatus::HighConfidence)
        .count();
    let needs_review = items
        .iter()
        .filter(|i| i.status == TriageStatus::NeedsReview)
        .count();
    let abstain = items
        .iter()
        .filter(|i| i.status == TriageStatus::Abstain)
        .count();

    let mut strategies = BTreeMap::new();
    for it in &items {
        *strategies.entry(it.strategy.clone()).or_insert(0) += 1;
    }

    CohortReport {
        name: name.to_string(),
        count,
        mean_iou,
        median_iou,
        mean_chamfer_kage,
        mean_max_missing_blob,
        mean_strokes,
        median_strokes,
        max_strokes,
        mean_tiny_strokes,
        component_reuse_rate,
        high_confidence,
        needs_review,
        abstain,
        strategies,
        items,
    }
}

fn print_bench_summary(report: &BenchReport) {
    println!(
        "{:<16} | {:>5} | {:>8} | {:>7} | {:>11} | {:>9} | {:>6} | {:>8}",
        "Cohort", "Count", "MeanIoU", "Chamfer", "Med/MaxStrk", "MeanTiny", "Comp%", "HighConf"
    );
    println!("{}", "-".repeat(86));
    for c in &report.cohorts {
        println!(
            "{:<16} | {:>5} | {:>8.3} | {:>7.2} | {:>5}/{:<5} | {:>9.1} | {:>5.1}% | {:>3}/{:<4}",
            c.name,
            c.count,
            c.mean_iou,
            c.mean_chamfer_kage,
            c.median_strokes,
            c.max_strokes,
            c.mean_tiny_strokes,
            c.component_reuse_rate * 100.0,
            c.high_confidence,
            c.count
        );
    }
}

fn print_bench_comparison(base: &BenchReport, cur: &BenchReport) {
    let base_map: HashMap<&str, &CohortReport> =
        base.cohorts.iter().map(|c| (c.name.as_str(), c)).collect();
    println!(
        "{:<14} | {:<17} | {:<15} | {:<15} | {:<13} | {:<12}",
        "Cohort", "Mean IoU (v0->v1)", "MedStrokes", "MeanTiny", "Comp%", "HighConf"
    );
    println!("{}", "-".repeat(100));
    for c in &cur.cohorts {
        if let Some(b) = base_map.get(c.name.as_str()) {
            if !b
                .items
                .iter()
                .map(|v| &v.id)
                .eq(c.items.iter().map(|v| &v.id))
            {
                eprintln!("{}: skipped comparison because target IDs differ", c.name);
                continue;
            }
            println!(
                "{:<14} | {:>5.3} -> {:>5.3}    | {:>4} -> {:>4}    | {:>5.1} -> {:>5.1}  | {:>4.1} -> {:>4.1}% | {:>3} -> {:>3}/{}",
                c.name,
                b.mean_iou,
                c.mean_iou,
                b.median_strokes,
                c.median_strokes,
                b.mean_tiny_strokes,
                c.mean_tiny_strokes,
                b.component_reuse_rate * 100.0,
                c.component_reuse_rate * 100.0,
                b.high_confidence,
                c.high_confidence,
                c.count
            );
        } else {
            println!(
                "{:<14} | N/A -> {:>5.3}      | N/A -> {:>4}     | N/A -> {:>5.1}   | N/A -> {:>4.1}% | N/A -> {}/{}",
                c.name,
                c.mean_iou,
                c.median_strokes,
                c.mean_tiny_strokes,
                c.component_reuse_rate * 100.0,
                c.high_confidence,
                c.count
            );
        }
    }
}

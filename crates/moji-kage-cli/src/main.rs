mod ai_catalog;
#[cfg(feature = "terminal-trace")]
mod atlas;
mod build_font;
mod command;
#[cfg(feature = "definition-review")]
mod compose_ink;
mod export_site;
mod kage_overlay;
mod option;
mod parts_profile;
mod plan;
#[cfg(feature = "definition-review")]
mod review;
mod serve;
#[cfg(feature = "terminal-trace")]
mod trace;

use std::collections::BTreeSet;
use std::fs;
use std::path::PathBuf;

use clap::{Parser, Subcommand, ValueEnum};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_glyph,
    render_gothic_glyph, to_svg_document,
};
use moji_kage_eval::gothic::{
    build_gothic_corpus, evaluate_gothic_corpus, tune_gothic_params, write_gothic_eval_outputs,
};
use moji_kage_eval::optimize::{TuneConfig, TuneScope};
use moji_kage_eval::raster::{grayscale_ink_to_rgba, rasterize_kage_path, write_png_rgba};
use moji_kage_eval::{RefFont, build_corpus, evaluate_corpus, tune_params, write_eval_outputs};
use moji_kage_format::{
    ProfiledGlyphStore, expand_glyph, inspect_glyphs_with_profile, load_dump_with_history,
};

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
enum CliStyle {
    Mincho,
    Gothic,
}

#[derive(Parser)]
#[command(
    name = "moji-kage",
    about = "Clean-room Rust KAGE Engine & evaluator CLI"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Fit reference-only KAGE drafts to independent prints, with no input definition.
    #[cfg(feature = "definition-review")]
    ComposeInk(compose_ink::Request),
    /// Suggest reversible AI-catalog endpoint edits and print diagnostic test glyphs in memory.
    #[cfg(feature = "definition-review")]
    ReviewDefinitions(review::Review),
    /// Local component atlas and binary training splits from explicit KAGE references.
    #[cfg(feature = "terminal-trace")]
    ComponentAtlas(atlas::Request),
    /// Record stroke-local Mincho trials for a list of actual KAGE roots.
    #[cfg(feature = "terminal-trace")]
    TraceMincho(trace::Request),
    /// Render a single KAGE glyph to SVG or PNG
    Render {
        #[command(flatten)]
        optical: option::OpticalArgs,
        /// Only apply terminal changes to the reviewed, matching outlines.
        #[arg(long)]
        finish_plan: Option<PathBuf>,
        /// Take AI roots from the frozen catalog, just as in build-font.
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        glyph: String,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        parts_config: Option<PathBuf>,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        report_json: Option<PathBuf>,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long, value_enum, default_value_t = CliStyle::Mincho)]
        style: CliStyle,
        #[arg(long, default_value_t = false)]
        remove_overlaps: bool,
        #[arg(long, default_value_t = 256)]
        size: u32,
    },
    /// Evaluate fit/gap against IPAmj and acgjm reference fonts
    Eval {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ipamj: PathBuf,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long, default_value_t = 200)]
        tuning_count: usize,
        #[arg(long, default_value_t = 200)]
        holdout_count: usize,
        #[arg(long, default_value_t = false)]
        remove_overlaps: bool,
    },
    /// Optimize global MinchoParams on the tuning split and verify on holdout
    Tune {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ipamj: PathBuf,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long, default_value_t = 4)]
        rounds: usize,
        #[arg(long, default_value = "full")]
        scope: String,
        #[arg(long, default_value_t = 200)]
        tuning_count: usize,
        #[arg(long, default_value_t = 200)]
        holdout_count: usize,
        #[arg(long, default_value_t = 128)]
        eval_size: u32,
    },
    /// Build TrueType .ttf font(s) from KAGE glyphs (sample, full MJ, full GJ, or split MJ+GJ all volumes)
    BuildFont {
        #[command(flatten)]
        optical: option::OpticalArgs,
        /// Only apply terminal changes to the reviewed, matching outlines.
        #[arg(long)]
        finish_plan: Option<PathBuf>,
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        glyphs: Option<PathBuf>,
        #[arg(long)]
        ipamj: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        parts_config: Option<PathBuf>,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long, value_enum, default_value_t = CliStyle::Mincho)]
        style: CliStyle,
        #[arg(long, value_enum, default_value_t = build_font::CliFontFormat::Ttf)]
        format: build_font::CliFontFormat,
        #[arg(long, value_enum, default_value_t = build_font::CliTrueTypeHinting::None)]
        tt_hinting: build_font::CliTrueTypeHinting,
        #[arg(long, value_enum, default_value_t = build_font::CliCffHinting::Auto)]
        cff_hinting: build_font::CliCffHinting,
        #[arg(long, value_enum, default_value_t = build_font::CliFontSet::Sample)]
        set: build_font::CliFontSet,
        #[arg(long)]
        limit: Option<usize>,
        #[arg(long)]
        family: Option<String>,
        #[arg(long)]
        family_ja: Option<String>,
        #[arg(long)]
        version_str: Option<String>,
        #[arg(long, default_value_t = false)]
        remove_overlaps: bool,
        #[arg(long)]
        manifest: Option<PathBuf>,
        #[arg(long, default_value_t = true, action = clap::ArgAction::Set)]
        verify: bool,
    },
    /// Audit ALL codepoints and IVS mappings in IPAmj and acgjm against KAGE definitions
    AuditAll {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ipamj: PathBuf,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        parts_config: Option<PathBuf>,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
    },
    /// Evaluate Kaku-Gothic fit/gap against a reference Gothic font (e.g. Noto Sans CJK JP)
    EvalGothic {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ref_font: PathBuf,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long, default_value_t = 300)]
        tuning_count: usize,
        #[arg(long, default_value_t = 300)]
        holdout_count: usize,
        #[arg(long, default_value_t = false)]
        remove_overlaps: bool,
    },
    /// Optimize global GothicParams on the tuning split and verify on holdout
    TuneGothic {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ref_font: PathBuf,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long, default_value_t = 4)]
        rounds: usize,
        #[arg(long, default_value = "full")]
        scope: String,
        #[arg(long, default_value_t = 300)]
        tuning_count: usize,
        #[arg(long, default_value_t = 300)]
        holdout_count: usize,
        #[arg(long, default_value_t = 96)]
        eval_size: u32,
    },
    /// Run a 2-tier Gothic audit: full reference fit/gap audit + optional MJ/GJ intrinsic check
    AuditGothic {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ref_font: PathBuf,
        #[arg(long)]
        ipamj: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        parts_config: Option<PathBuf>,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        out_dir: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
    },
    /// Unified 70k multi-axis Mincho + Gothic quality audit (topology, T-junction gaps, IVS, multi-size uniformity, AI GJ cross-style & asset hazards)
    QualityAudit {
        #[command(flatten)]
        optical: option::OpticalArgs,
        /// Only apply terminal changes to the reviewed, matching outlines.
        #[arg(long)]
        finish_plan: Option<PathBuf>,
        /// Test a compiled Mincho MJ TTF/OTF instead of rendering Mincho locally.
        #[arg(long)]
        proof_mj: Option<PathBuf>,
        /// Matching compiled GJ volume. Required with --proof-mj and --acgjm.
        #[arg(long, requires = "proof_mj", requires = "acgjm")]
        proof_gj: Option<PathBuf>,
        /// Export quality_glyphs.jsonl with one record per glyph and warning locations.
        #[arg(long)]
        by_glyph: bool,
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ipamj: PathBuf,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        parts_config: Option<PathBuf>,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        mincho_params: Option<PathBuf>,
        #[arg(long)]
        gothic_params: Option<PathBuf>,
        #[arg(long)]
        out_dir: PathBuf,
    },
    /// Validate a part substitution profile, diagnose missing/cyclic targets, and list affected parent glyphs
    InspectParts {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        parts_config: PathBuf,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        ipamj: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        glyphs: Option<PathBuf>,
        #[arg(long)]
        limit: Option<usize>,
        #[arg(long)]
        out_json: Option<PathBuf>,
        #[arg(long, default_value_t = false)]
        all_affected: bool,
    },
    /// Discover and strictly multi-glyph verify patches for public GlyphWiki KAGE definitions
    AuditPublicPatches {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ipamj: PathBuf,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        mincho_params: Option<PathBuf>,
        #[arg(long)]
        gothic_params: Option<PathBuf>,
        #[arg(long)]
        out_dir: PathBuf,
    },
    /// Serve an interactive fit/gap viewer web UI over an audit directory or pre-built static directory
    Serve {
        #[arg(long, value_enum, default_value_t = CliStyle::Mincho)]
        style: CliStyle,
        #[arg(long)]
        audit_dir: Option<PathBuf>,
        #[arg(long)]
        dump: Option<PathBuf>,
        #[arg(long)]
        ipamj: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ref_font: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        parts_config: Option<PathBuf>,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        params: Option<PathBuf>,
        /// Serve a pre-built static site directory instead of live API rendering
        #[arg(long)]
        static_dir: Option<PathBuf>,
        /// Optional built moji-kage-editor dist directory to serve at /kage-editor/ in live API mode
        #[arg(long)]
        editor_dist: Option<PathBuf>,
        #[arg(long, default_value = "127.0.0.1")]
        host: String,
        #[arg(long, default_value_t = 8787)]
        port: u16,
    },
    /// Export a static Cloudflare-ready fit/gap viewer site and sprite sheets
    ExportSite {
        #[arg(long, value_enum, default_value_t = CliStyle::Mincho)]
        style: CliStyle,
        #[arg(long)]
        audit_dir: PathBuf,
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ipamj: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ref_font: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        overlay_kage: Option<PathBuf>,
        #[arg(long)]
        parts_config: Option<PathBuf>,
        #[arg(long)]
        parts_profile: Option<String>,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        data_subdir: Option<String>,
        #[arg(long, default_value_t = 128)]
        tile_size: u32,
        #[arg(long, default_value_t = 32)]
        pairs_per_sheet: usize,
        #[arg(long, default_value_t = 256)]
        detail_shard_size: usize,
        #[arg(long, default_value_t = false)]
        data_only: bool,
        #[arg(long)]
        dump_note: Option<String>,
    },
    /// Verify SFNT tables, cmap/IVS mappings, and all glyph outlines of a compiled TTF font
    VerifyFont {
        #[arg(long)]
        font: PathBuf,
        #[arg(long)]
        json: Option<PathBuf>,
    },
}

fn load_params(path: Option<&PathBuf>) -> Result<MinchoParams, Box<dyn std::error::Error>> {
    match path {
        Some(p) => {
            let txt = fs::read_to_string(p)?;
            // Accept either raw MinchoParams JSON or preset wrapper with `params` field
            if let Ok(v) = serde_json::from_str::<serde_json::Value>(&txt)
                && let Some(inner) = v.get("params")
            {
                return Ok(serde_json::from_value(inner.clone())?);
            }
            Ok(serde_json::from_str(&txt)?)
        }
        None => Ok(MinchoParams::default()),
    }
}

fn load_gothic_params(path: Option<&PathBuf>) -> Result<GothicParams, Box<dyn std::error::Error>> {
    match path {
        Some(p) => {
            let txt = fs::read_to_string(p)?;
            if let Ok(v) = serde_json::from_str::<serde_json::Value>(&txt)
                && let Some(inner) = v.get("params")
            {
                return Ok(serde_json::from_value(inner.clone())?);
            }
            Ok(serde_json::from_str(&txt)?)
        }
        None => Ok(GothicParams::default()),
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let cli = Cli::parse();
    match cli.command {
        #[cfg(feature = "definition-review")]
        Command::ReviewDefinitions(args) => review::run(args)?,
        #[cfg(feature = "definition-review")]
        Command::ComposeInk(args) => compose_ink::run(args)?,
        #[cfg(feature = "terminal-trace")]
        Command::TraceMincho(args) => trace::run(args)?,
        #[cfg(feature = "terminal-trace")]
        Command::ComponentAtlas(args) => atlas::run(args)?,
        Command::Render {
            optical,
            finish_plan,
            ai_catalog,
            dump,
            glyph,
            out,
            overlay_kage,
            parts_config,
            parts_profile,
            report_json,
            params,
            style,
            remove_overlaps,
            size,
        } => {
            let drawing = option::Config::new(optical, style == CliStyle::Gothic)?
                .with_plan(finish_plan.as_deref())?;
            let mut store = load_dump_with_history(&dump)?;
            let overlay = ai_catalog
                .as_ref()
                .map(|p| ai_catalog::overlay_ai_catalog(&mut store, p))
                .transpose()?;
            if let Some(ref ov_path) = overlay_kage {
                let rep = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
                println!(
                    "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
                    ov_path.display(),
                    rep.applied,
                    rep.skipped_upstream_changed
                );
            }
            let prepared_profile = parts_profile::prepare_active_profile(
                &mut store,
                &dump,
                parts_config.as_deref(),
                parts_profile.as_deref(),
                false,
            )?;
            let active_profile = prepared_profile.as_ref().map(|p| &p.profile);
            let ai = overlay
                .as_ref()
                .filter(|f| f.ai_match_kinds.contains_key(&glyph));
            let profiled = if let Some(v) = ai {
                ProfiledGlyphStore::new(&v.frozen, None)
            } else {
                ProfiledGlyphStore::new(&store, active_profile)
            };
            let exp = expand_glyph(&profiled, &glyph, 12);
            let mut marks = Vec::new();
            let path = match style {
                CliStyle::Mincho => {
                    let p = load_params(params.as_ref())?;
                    let opts = RenderOptions {
                        params: p,
                        max_depth: 12,
                        remove_overlaps,
                    };
                    if let Some(proof) =
                        drawing.named_proof(&glyph, &exp.strokes, &opts.params, None)
                    {
                        let raw = proof.outline();
                        marks = proof.marks;
                        if remove_overlaps {
                            moji_kage_engine::remove_overlaps_checked(&raw).0
                        } else {
                            raw
                        }
                    } else {
                        render_glyph(&profiled, &glyph, &opts)?
                    }
                }
                CliStyle::Gothic => {
                    let p = load_gothic_params(params.as_ref())?;
                    let opts = GothicRenderOptions {
                        params: p,
                        max_depth: 12,
                        remove_overlaps,
                    };
                    render_gothic_glyph(&profiled, &glyph, &opts)?
                }
            };
            if let Some(parent) = out.parent()
                && !parent.as_os_str().is_empty()
            {
                fs::create_dir_all(parent)?;
            }
            if out.extension().and_then(|e| e.to_str()) == Some("png") {
                let mask = rasterize_kage_path(&path, size);
                let rgba = grayscale_ink_to_rgba(&mask);
                write_png_rgba(&out, size, size, &rgba)?;
            } else {
                let svg = to_svg_document(&path, f64::from(size));
                fs::write(&out, svg)?;
            }
            if let Some(ref rj) = report_json {
                let report = serde_json::json!({
                    "glyph": glyph,
                    "style": match style {
                        CliStyle::Mincho => "mincho",
                        CliStyle::Gothic => "gothic",
                    },
                    "profile": active_profile.map(|p| p.name.as_str()),
                    "optical": optical,
                    "finish_plan": drawing.summary(),
                    "ai_frozen": ai.is_some(),
                    "terminals": marks,
                    "expanded_strokes": exp.strokes.len(),
                    "missing_refs": exp.missing_refs,
                    "cycle_refs": exp.cycle_refs,
                    "substitutions": exp.substitutions,
                });
                if let Some(parent) = rj.parent()
                    && !parent.as_os_str().is_empty()
                {
                    fs::create_dir_all(parent)?;
                }
                fs::write(rj, serde_json::to_string_pretty(&report)?)?;
            }
            println!(
                "Rendered '{glyph}' -> {} (profile={}, substitutions={})",
                out.display(),
                active_profile.map(|p| p.name.as_str()).unwrap_or("none"),
                exp.substitutions.len()
            );
        }
        Command::Eval {
            dump,
            ipamj,
            acgjm,
            out_dir,
            params,
            tuning_count,
            holdout_count,
            remove_overlaps,
        } => {
            let store = load_dump_with_history(&dump)?;
            println!("Loaded {} glyphs from dump", store.len());
            let ipamj_ref = RefFont::load(&ipamj, "IPAmj")?;
            let acgjm_ref = acgjm
                .as_ref()
                .map(|p| RefFont::load(p, "acgjm"))
                .transpose()?;

            let corpus = build_corpus(
                &store,
                &ipamj_ref,
                acgjm_ref.as_ref(),
                tuning_count,
                holdout_count,
                tuning_count / 2,
                holdout_count / 2,
            )?;
            println!(
                "Built corpus: {} entries, {} IVS pairs",
                corpus.entries.len(),
                corpus.ivs_pairs.len()
            );

            let p = load_params(params.as_ref())?;
            let report = evaluate_corpus(&corpus, &p, remove_overlaps);
            write_eval_outputs(
                &out_dir,
                &corpus,
                &report,
                &p,
                remove_overlaps,
                "moji-kage eval",
            )?;

            println!(
                "OVERALL N={} | mean_iou={:.4} med_iou={:.4} p10={:.4} chamfer={:.2}px ssim={:.4} ink_diff={:+.4} counter={:.3}",
                report.overall.count,
                report.overall.mean_iou,
                report.overall.median_iou,
                report.overall.p10_iou,
                report.overall.mean_chamfer_px,
                report.overall.mean_ssim,
                report.overall.mean_ink_diff,
                report.overall.mean_counter_preservation
            );
            println!(
                "  IPAmj holdout N={} mean_iou={:.4} chamfer={:.2}px | acgjm holdout N={} mean_iou={:.4} chamfer={:.2}px | IVS preserved={:.1}%",
                report.ipamj_holdout.count,
                report.ipamj_holdout.mean_iou,
                report.ipamj_holdout.mean_chamfer_px,
                report.acgjm_holdout.count,
                report.acgjm_holdout.mean_iou,
                report.acgjm_holdout.mean_chamfer_px,
                report.ivs_preservation_rate * 100.0
            );
        }
        Command::Tune {
            dump,
            ipamj,
            acgjm,
            ai_catalog,
            overlay_kage,
            out_dir,
            params,
            rounds,
            scope,
            tuning_count,
            holdout_count,
            eval_size,
        } => {
            let tune_scope = match scope.as_str() {
                "full" => TuneScope::Full,
                "weight-density" => TuneScope::WeightDensity,
                "multi-objective" => TuneScope::MultiObjective,
                other => {
                    return Err(format!(
                        "invalid --scope '{other}' (expected 'full', 'weight-density', or 'multi-objective')"
                    )
                    .into());
                }
            };
            let mut store = load_dump_with_history(&dump)?;
            if let Some(ref p) = ai_catalog {
                let ov = ai_catalog::overlay_ai_catalog(&mut store, p)?;
                println!(
                    "Overlaid AI GJ catalog{}: applied={}, skipped_existing={}, deps_added={}",
                    ov.phase
                        .as_deref()
                        .map(|s| format!(" ({s})"))
                        .unwrap_or_default(),
                    ov.applied_count,
                    ov.skipped_existing,
                    ov.deps_added
                );
            }
            if let Some(ref ov_path) = overlay_kage {
                let rep = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
                println!(
                    "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
                    ov_path.display(),
                    rep.applied,
                    rep.skipped_upstream_changed
                );
            }
            let ipamj_ref = RefFont::load(&ipamj, "IPAmj")?;
            let acgjm_ref = acgjm
                .as_ref()
                .map(|p| RefFont::load(p, "acgjm"))
                .transpose()?;
            let corpus = build_corpus(
                &store,
                &ipamj_ref,
                acgjm_ref.as_ref(),
                tuning_count,
                holdout_count,
                tuning_count / 2,
                holdout_count / 2,
            )?;
            let init = load_params(params.as_ref())?;
            let res = tune_params(
                &corpus,
                &init,
                &TuneConfig {
                    rounds,
                    eval_size,
                    remove_overlaps: false,
                    scope: tune_scope,
                },
                &dump,
                &ipamj,
                acgjm.as_deref(),
            )?;

            write_eval_outputs(
                &out_dir,
                &corpus,
                &res.after,
                &res.tuned_params,
                false,
                "moji-kage tune (after)",
            )?;

            let tuned_preset = serde_json::json!({
                "schema_version": 1,
                "provenance": res.provenance,
                "params": res.tuned_params,
            });
            fs::write(
                out_dir.join("tuned-params.json"),
                serde_json::to_string_pretty(&tuned_preset)?,
            )?;

            println!(
                "Tuning complete ({} rounds, scope={}): obj {:.5} -> {:.5}",
                rounds, scope, res.provenance.objective_before, res.provenance.objective_after
            );
            println!(
                "  Tuning:        IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px | Ink {:+.4} -> {:+.4}",
                res.before.tuning.mean_iou,
                res.after.tuning.mean_iou,
                res.before.tuning.mean_chamfer_px,
                res.after.tuning.mean_chamfer_px,
                res.before.tuning.mean_ink_diff,
                res.after.tuning.mean_ink_diff
            );
            println!(
                "  IPAmj Holdout: IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px | Ink {:+.4} -> {:+.4}",
                res.before.ipamj_holdout.mean_iou,
                res.after.ipamj_holdout.mean_iou,
                res.before.ipamj_holdout.mean_chamfer_px,
                res.after.ipamj_holdout.mean_chamfer_px,
                res.before.ipamj_holdout.mean_ink_diff,
                res.after.ipamj_holdout.mean_ink_diff
            );
            println!(
                "  acgjm Holdout: IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px | Ink {:+.4} -> {:+.4}",
                res.before.acgjm_holdout.mean_iou,
                res.after.acgjm_holdout.mean_iou,
                res.before.acgjm_holdout.mean_chamfer_px,
                res.after.acgjm_holdout.mean_chamfer_px,
                res.before.acgjm_holdout.mean_ink_diff,
                res.after.acgjm_holdout.mean_ink_diff
            );
            println!(
                "  IVS preserved ({} pairs): {:.1}% -> {:.1}%",
                corpus.ivs_pairs.len(),
                res.before.ivs_preservation_rate * 100.0,
                res.after.ivs_preservation_rate * 100.0
            );
        }
        Command::BuildFont {
            optical,
            finish_plan,
            dump,
            out,
            glyphs,
            ipamj,
            acgjm,
            ai_catalog,
            overlay_kage,
            parts_config,
            parts_profile,
            params,
            style,
            format,
            tt_hinting,
            cff_hinting,
            set,
            limit,
            family,
            family_ja,
            version_str,
            remove_overlaps,
            manifest,
            verify,
        } => {
            let mincho_params = if style == CliStyle::Mincho {
                Some(load_params(params.as_ref())?)
            } else {
                None
            };
            let gothic_params = if style == CliStyle::Gothic {
                Some(load_gothic_params(params.as_ref())?)
            } else {
                None
            };
            build_font::run_build_font(
                build_font::BuildFontArgs {
                    optical,
                    finish_plan,
                    dump,
                    out,
                    glyphs,
                    ipamj,
                    acgjm,
                    ai_catalog,
                    overlay_kage,
                    parts_config,
                    parts_profile,
                    params,
                    style,
                    format,
                    tt_hinting,
                    cff_hinting,
                    set,
                    limit,
                    family,
                    family_ja,
                    version_str,
                    remove_overlaps,
                    manifest,
                    verify,
                },
                mincho_params,
                gothic_params,
            )?;
        }
        Command::AuditAll {
            dump,
            ipamj,
            acgjm,
            ai_catalog,
            overlay_kage,
            parts_config,
            parts_profile,
            out_dir,
            params,
        } => {
            let mut store = load_dump_with_history(&dump)?;
            println!("Loaded {} glyphs from dump", store.len());
            let overlay = ai_catalog
                .as_ref()
                .map(|p| ai_catalog::overlay_ai_catalog(&mut store, p))
                .transpose()?;
            if let Some(ref ov) = overlay {
                println!(
                    "Overlaid AI GJ catalog{}: applied={}, skipped_existing={}, deps_added={}",
                    ov.phase
                        .as_deref()
                        .map(|s| format!(" ({s})"))
                        .unwrap_or_default(),
                    ov.applied_count,
                    ov.skipped_existing,
                    ov.deps_added
                );
            }
            if let Some(ref ov_path) = overlay_kage {
                let rep = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
                println!(
                    "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
                    ov_path.display(),
                    rep.applied,
                    rep.skipped_upstream_changed
                );
            }
            let prepared_profile = parts_profile::prepare_active_profile(
                &mut store,
                &dump,
                parts_config.as_deref(),
                parts_profile.as_deref(),
                false,
            )?;
            let active_profile = prepared_profile.as_ref().map(|p| &p.profile);
            let profiled = ProfiledGlyphStore::new(&store, active_profile);
            let profiled_frozen = overlay
                .as_ref()
                .map(|ov| ProfiledGlyphStore::new(&ov.frozen, None));
            let ipamj_ref = RefFont::load(&ipamj, "IPAmj")?;
            let acgjm_ref = acgjm
                .as_ref()
                .map(|p| RefFont::load(p, "acgjm"))
                .transpose()?;
            let p = load_params(params.as_ref())?;
            let cov = moji_kage_eval::audit::run_full_audit_with_catalog(
                &profiled,
                &ipamj_ref,
                acgjm_ref.as_ref(),
                &p,
                &out_dir,
                overlay.as_ref().map(|ov| &ov.ai_match_kinds),
                profiled_frozen.as_ref(),
            )?;
            println!(
                "Full audit IPAmj: reachable={}, matched={}, evaluated={}, ref_empty={}, kage_empty={}, missing_refs={}, unmatched={}",
                cov.ipamj.distinct_reachable_gids,
                cov.ipamj.matched_total,
                cov.ipamj.evaluated,
                cov.ipamj.ref_empty,
                cov.ipamj.kage_empty,
                cov.ipamj.with_missing_refs,
                cov.ipamj.unmatched
            );
            if let Some(ref gj) = cov.acgjm {
                println!(
                    "Full audit acgjm: reachable={}, matched={}, evaluated={}, ref_empty={}, kage_empty={}, missing_refs={}, unmatched={}",
                    gj.distinct_reachable_gids,
                    gj.matched_total,
                    gj.evaluated,
                    gj.ref_empty,
                    gj.kage_empty,
                    gj.with_missing_refs,
                    gj.unmatched
                );
            }
            println!(
                "\nAudit cohort summary (results written to {}):",
                out_dir.join("summary.json").display()
            );
            println!(
                "  {:<22} {:>7}  {:>7}  {:>7}  {:>7}  {:>7}  {:>7}  {:>7}  {:>9}  {:>7}",
                "Cohort",
                "N",
                "MeanIoU",
                "p50IoU",
                "p10IoU",
                "p90IoU",
                "AlnIoU",
                "Champx",
                "InkDiff",
                "Ctrs"
            );
            let print_cohort = |name: &str, c: &moji_kage_eval::AuditCohortStats| {
                println!(
                    "  {:<22} {:>7}  {:>7.4}  {:>7.4}  {:>7.4}  {:>7.4}  {:>7.4}  {:>7.2}  {:>+9.5}  {:>7.4}",
                    name,
                    c.count,
                    c.mean_iou,
                    c.median_iou,
                    c.p10_iou,
                    c.p90_iou,
                    c.mean_aligned_iou,
                    c.mean_chamfer_px,
                    c.mean_ink_diff,
                    c.mean_counter_preservation
                );
            };
            print_cohort("ipamj_total", &cov.summary.ipamj_total);
            print_cohort("ipamj_kanji_clean", &cov.summary.ipamj_kanji_clean);
            if let Some(ref gj_t) = cov.summary.acgjm_total {
                print_cohort("acgjm_total", gj_t);
            }
            if let Some(ref gj_c) = cov.summary.acgjm_clean {
                print_cohort("acgjm_clean", gj_c);
            }
            if let Some(ref gj_ai) = cov.summary.acgjm_ai {
                print_cohort("acgjm_ai", gj_ai);
            }
            if let Some(ref gj_rev) = cov.summary.acgjm_ai_review {
                print_cohort("acgjm_ai_review", gj_rev);
            }
            print_cohort("nonkanji_fullwidth", &cov.summary.nonkanji_fullwidth);
            print_cohort("nonkanji_halfwidth", &cov.summary.nonkanji_halfwidth);
            print_cohort("used_99_stretch", &cov.summary.used_99_stretch);
            print_cohort("used_box_transform", &cov.summary.used_box_transform);
            println!(
                "  data_defects: {} ({})",
                cov.summary.data_defects_count,
                cov.summary.data_defect_ids.join(", ")
            );
        }
        Command::EvalGothic {
            dump,
            ref_font,
            out_dir,
            params,
            tuning_count,
            holdout_count,
            remove_overlaps,
        } => {
            let store = load_dump_with_history(&dump)?;
            println!("Loaded {} glyphs from dump", store.len());
            let ref_f = RefFont::load(&ref_font, "NotoSansCJKjp")?;
            let corpus = build_gothic_corpus(&store, &ref_f, tuning_count, holdout_count)?;
            println!(
                "Built Gothic corpus: {} entries (tuning={}, holdout={}, kana={}), {} IVS pairs",
                corpus.entries.len(),
                corpus
                    .entries
                    .iter()
                    .filter(|e| e.split == "tuning")
                    .count(),
                corpus
                    .entries
                    .iter()
                    .filter(|e| e.split == "holdout")
                    .count(),
                corpus.entries.iter().filter(|e| e.is_kana).count(),
                corpus.ivs_pairs.len()
            );
            let p = load_gothic_params(params.as_ref())?;
            let report = evaluate_gothic_corpus(&corpus, &p, remove_overlaps);
            write_gothic_eval_outputs(
                &out_dir,
                &corpus,
                &report,
                &p,
                remove_overlaps,
                "moji-kage eval-gothic",
            )?;

            let mean_cy_dy = if report.items.is_empty() {
                0.0
            } else {
                report.items.iter().map(|g| g.centroid_dy).sum::<f64>() / report.items.len() as f64
            };
            println!(
                "OVERALL N={} | mean_iou={:.4} med_iou={:.4} p10={:.4} chamfer={:.2}px ssim={:.4} ink_diff={:+.4} cy_dy={:+.2} counter={:.3}",
                report.overall.count,
                report.overall.mean_iou,
                report.overall.median_iou,
                report.overall.p10_iou,
                report.overall.mean_chamfer_px,
                report.overall.mean_ssim,
                report.overall.mean_ink_diff,
                mean_cy_dy,
                report.overall.mean_counter_preservation
            );
            println!(
                "  Tuning N={} mean_iou={:.4} | Holdout N={} mean_iou={:.4} (Kanji N={} {:.4}, Kana N={} {:.4}) | IVS preserved={:.1}%",
                report.tuning.count,
                report.tuning.mean_iou,
                report.holdout.count,
                report.holdout.mean_iou,
                report.kanji_holdout.count,
                report.kanji_holdout.mean_iou,
                report.kana_holdout.count,
                report.kana_holdout.mean_iou,
                report.ivs_preservation_rate * 100.0
            );
        }
        Command::TuneGothic {
            dump,
            ref_font,
            overlay_kage,
            out_dir,
            params,
            rounds,
            scope,
            tuning_count,
            holdout_count,
            eval_size,
        } => {
            let tune_scope = match scope.as_str() {
                "full" => TuneScope::Full,
                "weight-density" => TuneScope::WeightDensity,
                "kana-balance" => TuneScope::KanaBalance,
                "kana-only" => TuneScope::KanaOnly,
                "multi-objective" => TuneScope::MultiObjective,
                other => {
                    return Err(format!(
                        "invalid --scope '{other}' (expected 'full', 'weight-density', 'kana-balance', 'kana-only', or 'multi-objective')"
                    )
                    .into());
                }
            };
            let mut store = load_dump_with_history(&dump)?;
            if let Some(ref ov_path) = overlay_kage {
                let rep = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
                println!(
                    "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
                    ov_path.display(),
                    rep.applied,
                    rep.skipped_upstream_changed
                );
            }
            let ref_f = RefFont::load(&ref_font, "NotoSansCJKjp")?;
            let corpus = build_gothic_corpus(&store, &ref_f, tuning_count, holdout_count)?;
            let init = load_gothic_params(params.as_ref())?;
            let res = tune_gothic_params(
                &corpus,
                &init,
                &TuneConfig {
                    rounds,
                    eval_size,
                    remove_overlaps: false,
                    scope: tune_scope,
                },
                &dump,
                &ref_font,
            )?;

            write_gothic_eval_outputs(
                &out_dir,
                &corpus,
                &res.after,
                &res.tuned_params,
                false,
                "moji-kage tune-gothic (after)",
            )?;

            let tuned_preset = serde_json::json!({
                "schema_version": 1,
                "style": "gothic",
                "provenance": res.provenance,
                "params": res.tuned_params,
            });
            fs::write(
                out_dir.join("tuned-params.json"),
                serde_json::to_string_pretty(&tuned_preset)?,
            )?;

            println!(
                "Gothic tuning complete ({} rounds, scope={}): obj {:.5} -> {:.5}",
                rounds, scope, res.provenance.objective_before, res.provenance.objective_after
            );
            println!(
                "  Tuning:        IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px | Ink {:+.4} -> {:+.4}",
                res.before.tuning.mean_iou,
                res.after.tuning.mean_iou,
                res.before.tuning.mean_chamfer_px,
                res.after.tuning.mean_chamfer_px,
                res.before.tuning.mean_ink_diff,
                res.after.tuning.mean_ink_diff
            );
            println!(
                "  Holdout:       IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px | Ink {:+.4} -> {:+.4}",
                res.before.holdout.mean_iou,
                res.after.holdout.mean_iou,
                res.before.holdout.mean_chamfer_px,
                res.after.holdout.mean_chamfer_px,
                res.before.holdout.mean_ink_diff,
                res.after.holdout.mean_ink_diff
            );
            println!(
                "  Kana Holdout:  IoU {:.4} -> {:.4} (Ink {:+.4} -> {:+.4}) | Kanji Holdout: IoU {:.4} -> {:.4} (Ink {:+.4} -> {:+.4})",
                res.before.kana_holdout.mean_iou,
                res.after.kana_holdout.mean_iou,
                res.before.kana_holdout.mean_ink_diff,
                res.after.kana_holdout.mean_ink_diff,
                res.before.kanji_holdout.mean_iou,
                res.after.kanji_holdout.mean_iou,
                res.before.kanji_holdout.mean_ink_diff,
                res.after.kanji_holdout.mean_ink_diff
            );
        }
        Command::AuditGothic {
            dump,
            ref_font,
            ipamj,
            acgjm,
            ai_catalog,
            overlay_kage,
            parts_config,
            parts_profile,
            out_dir,
            params,
        } => {
            let mut store = load_dump_with_history(&dump)?;
            println!("Loaded {} glyphs from dump", store.len());
            let overlay = ai_catalog
                .as_ref()
                .map(|p| ai_catalog::overlay_ai_catalog(&mut store, p))
                .transpose()?;
            if let Some(ref ov) = overlay {
                println!(
                    "Overlaid AI GJ catalog{}: applied={}, skipped_existing={}, deps_added={}",
                    ov.phase
                        .as_deref()
                        .map(|s| format!(" ({s})"))
                        .unwrap_or_default(),
                    ov.applied_count,
                    ov.skipped_existing,
                    ov.deps_added
                );
            }
            if let Some(ref ov_path) = overlay_kage {
                let rep = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
                println!(
                    "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
                    ov_path.display(),
                    rep.applied,
                    rep.skipped_upstream_changed
                );
            }
            let prepared_profile = parts_profile::prepare_active_profile(
                &mut store,
                &dump,
                parts_config.as_deref(),
                parts_profile.as_deref(),
                false,
            )?;
            let active_profile = prepared_profile.as_ref().map(|p| &p.profile);
            let profiled = ProfiledGlyphStore::new(&store, active_profile);
            let profiled_frozen = overlay
                .as_ref()
                .map(|ov| ProfiledGlyphStore::new(&ov.frozen, None));
            let ref_f = RefFont::load(&ref_font, "NotoSansCJKjp")?;
            let ipamj_ref = ipamj
                .as_ref()
                .map(|p| RefFont::load(p, "IPAmj"))
                .transpose()?;
            let acgjm_ref = acgjm
                .as_ref()
                .map(|p| RefFont::load(p, "acgjm"))
                .transpose()?;
            let p = load_gothic_params(params.as_ref())?;
            let rep = moji_kage_eval::gothic::run_gothic_audit_with_catalog(
                &profiled,
                &ref_f,
                ipamj_ref.as_ref(),
                acgjm_ref.as_ref(),
                &p,
                &out_dir,
                overlay.as_ref().map(|ov| &ov.ai_match_kinds),
                profiled_frozen.as_ref(),
            )?;

            println!(
                "Gothic Audit Tier 1 (NotoSansCJKjp): reachable={}, matched={}, evaluated={}, ref_empty={}, kage_empty={}, missing_refs={}, unmatched={}",
                rep.tier1_coverage.distinct_reachable_gids,
                rep.tier1_coverage.matched_total,
                rep.tier1_coverage.evaluated,
                rep.tier1_coverage.ref_empty,
                rep.tier1_coverage.kage_empty,
                rep.tier1_coverage.with_missing_refs,
                rep.tier1_coverage.unmatched
            );
            let print_s = |name: &str, s: &moji_kage_eval::metrics::AggregateSummary| {
                println!(
                    "  {:<18} N={:>6} MeanIoU={:.4} p50={:.4} p10={:.4} AlnIoU={:.4} Cham={:.2}px Ink={:+.4} Ctrs={:.3}",
                    name,
                    s.count,
                    s.mean_iou,
                    s.median_iou,
                    s.p10_iou,
                    s.mean_aligned_iou,
                    s.mean_chamfer_px,
                    s.mean_ink_diff,
                    s.mean_counter_preservation
                );
            };
            print_s("tier1_overall", &rep.tier1_overall);
            print_s("tier1_fullwidth", &rep.tier1_fullwidth_all);
            print_s("tier1_kanji", &rep.tier1_kanji);
            print_s("tier1_kana", &rep.tier1_kana);
            print_s("tier1_dense", &rep.tier1_high_density);
            print_s("tier1_nonkanji", &rep.tier1_nonkanji);
            if let Some(ref t2) = rep.tier2_intrinsic {
                println!(
                    "Gothic Audit Tier 2 (MJ/GJ intrinsic): total={}, clean={}, kage_empty={}, missing_refs={}, invalid_path={}, mean_ink={:.4}, p95_ink={:.4}, max_ink={:.4}, dense(N={})_mean_ink={:.4}, ctrs24_ret={:.2}% ({}/{})",
                    t2.total_targets,
                    t2.clean_rendered,
                    t2.kage_empty,
                    t2.with_missing_refs,
                    t2.non_finite_or_empty_path,
                    t2.mean_ink,
                    t2.p95_ink,
                    t2.max_ink,
                    t2.dense_count,
                    t2.dense_mean_ink,
                    t2.counter_24_retention_rate * 100.0,
                    t2.counters_24_retained,
                    t2.counters_128_nonzero
                );
                if let Some(ref ai) = t2.ai_gj_summary {
                    println!(
                        "Gothic Tier 2 AI GJ: total={}, clean={}, kage_empty={}, missing_refs={}, invalid_path={}, mean_ink={:.4}, p95_ink={:.4}, max_ink={:.4}, over_dark={}, dense(N={})_mean_ink={:.4}, ctrs24_ret={:.2}% ({}/{}), zero_ctr128_when_ref_nonzero={}, ctr_loss_ge2={}",
                        ai.total_targets,
                        ai.clean_rendered,
                        ai.kage_empty,
                        ai.with_missing_refs,
                        ai.non_finite_or_empty_path,
                        ai.mean_ink,
                        ai.p95_ink,
                        ai.max_ink,
                        ai.over_dark_count,
                        ai.dense_count,
                        ai.dense_mean_ink,
                        ai.counter_24_retention_rate * 100.0,
                        ai.counters_24_retained,
                        ai.counters_128_nonzero,
                        ai.zero_counter_128_when_ref_nonzero,
                        ai.counter_loss_ge2_count
                    );
                }
            }
        }
        Command::QualityAudit {
            optical,
            finish_plan,
            proof_mj,
            proof_gj,
            by_glyph,
            dump,
            ipamj,
            acgjm,
            ai_catalog,
            overlay_kage,
            parts_config,
            parts_profile,
            mincho_params,
            gothic_params,
            out_dir,
        } => {
            let mut store = load_dump_with_history(&dump)?;
            println!("Loaded {} glyphs from dump", store.len());
            let overlay = ai_catalog
                .as_ref()
                .map(|p| ai_catalog::overlay_ai_catalog(&mut store, p))
                .transpose()?;
            if let Some(ref ov) = overlay {
                println!(
                    "Overlaid AI GJ catalog{}: applied={}, skipped_existing={}, deps_added={}",
                    ov.phase
                        .as_deref()
                        .map(|s| format!(" ({s})"))
                        .unwrap_or_default(),
                    ov.applied_count,
                    ov.skipped_existing,
                    ov.deps_added
                );
            }
            if let Some(ref ov_path) = overlay_kage {
                let rep = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
                println!(
                    "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
                    ov_path.display(),
                    rep.applied,
                    rep.skipped_upstream_changed
                );
            }
            let prepared_profile = parts_profile::prepare_active_profile(
                &mut store,
                &dump,
                parts_config.as_deref(),
                parts_profile.as_deref(),
                false,
            )?;
            let active_profile = prepared_profile.as_ref().map(|p| &p.profile);
            let profiled = ProfiledGlyphStore::new(&store, active_profile);
            let profiled_frozen = overlay
                .as_ref()
                .map(|ov| ProfiledGlyphStore::new(&ov.frozen, None));
            let ipamj_ref = RefFont::load(&ipamj, "IPAmj")?;
            let acgjm_ref = acgjm
                .as_ref()
                .map(|p| RefFont::load(p, "acgjm"))
                .transpose()?;
            let mp = load_params(mincho_params.as_ref())?;
            let gp = load_gothic_params(gothic_params.as_ref())?;
            let compiled = if let Some(mj) = proof_mj.as_ref() {
                if optical.finish != command::Finish::Original
                    || optical.weight != option::Weight::Regular
                    || optical.response != option::Method::Balanced
                    || finish_plan.is_some()
                {
                    return Err(
                        "compiled audits use the supplied font and cannot apply a drawing option"
                            .into(),
                    );
                }
                let gj = match (acgjm_ref.as_ref(), proof_gj.as_ref()) {
                    (Some(reference), Some(path)) => {
                        Some((reference, RefFont::load(path, "GJ proof")?))
                    }
                    (None, None) => None,
                    _ => {
                        return Err("compiled GJ audit requires both --acgjm and --proof-gj".into());
                    }
                };
                Some(moji_kage_eval::printed::Compiled::new(
                    (&ipamj_ref, RefFont::load(mj, "MJ proof")?),
                    gj,
                ))
            } else {
                None
            };
            let pen = option::Config::new(optical, false)?.with_plan(finish_plan.as_deref())?;
            let ledger = by_glyph.then(plan::Ledger::default);
            let paint = |name: &str,
                         strokes: &[moji_kage_format::ExpandedStroke],
                         p: &moji_kage_engine::MinchoParams| {
                pen.named_proof(name, strokes, p, ledger.as_ref())
                    .map(|draw| draw.layers)
            };
            let rep = moji_kage_eval::quality::run_quality_audit_with_options(
                &profiled,
                &ipamj_ref,
                acgjm_ref.as_ref(),
                &mp,
                &gp,
                &out_dir,
                overlay.as_ref().map(|ov| &ov.ai_match_kinds),
                profiled_frozen.as_ref(),
                moji_kage_eval::quality::AuditOptions {
                    layers: if compiled.is_none() {
                        Some(&paint)
                    } else {
                        None
                    },
                    compiled: compiled.as_ref(),
                    by_glyph,
                },
            )?;
            if let Some(log) = ledger {
                log.save(&out_dir)?;
                let fingerprint = |p: &PathBuf| -> std::io::Result<String> {
                    use sha2::{Digest, Sha256};
                    let mut hash = Sha256::new();
                    std::io::copy(&mut fs::File::open(p)?, &mut hash)?;
                    Ok(format!("{:x}", hash.finalize()))
                };
                let files = match proof_mj.as_ref() {
                    None => None,
                    Some(p) => Some(
                        serde_json::json!({"mj":fingerprint(p)?,"gj":proof_gj.as_ref().map(fingerprint).transpose()?}),
                    ),
                };
                fs::write(
                    out_dir.join("quality_drawing.json"),
                    serde_json::to_vec_pretty(&serde_json::json!({
                        "references":{"mj":fingerprint(&ipamj)?,"gj":acgjm.as_ref().map(fingerprint).transpose()?},
                        "optical":compiled.is_none().then_some(optical),"compiled":files,"finish_plan":pen.summary(),"part_profile":active_profile.map(|p|p.name.as_str()),
                        "mincho_params":mp,"gothic_params":gp,"glyph_count":rep.total_evaluated
                    }))?,
                )?;
            }
            println!(
                "QualityAudit complete: queued={}, evaluated={}, ref_empty={} -> {}",
                rep.total_queued,
                rep.total_evaluated,
                rep.ref_empty_count,
                out_dir.join("quality_summary.json").display()
            );
            println!(
                "  {:<18} {:>7} {:>6} {:>6} {:>6} {:>6} {:>7} {:>7} {:>6} {:>5} {:>5} {:>6} {:>7} {:>6} {:>6}",
                "Cohort",
                "N",
                "IoU128",
                "IoU48",
                "IoU24",
                "IoU16",
                "MInkSD",
                "TopoErr",
                "TGaps",
                "DeclT",
                "ProxT",
                "MC24%",
                "GMeanIk",
                "GTGaps",
                "GC24%"
            );
            for c in [
                &rep.overall_all,
                &rep.kanji_1_6,
                &rep.kanji_7_12,
                &rep.kanji_13_18,
                &rep.kanji_19_24,
                &rep.kanji_25_plus,
                &rep.kana,
                &rep.ascii_halfwidth,
                &rep.nonkanji_fullwidth,
                &rep.acgjm_clean,
                &rep.acgjm_ai,
            ] {
                println!(
                    "  {:<18} {:>7} {:.4} {:.4} {:.4} {:.4}  {:.4} {:>7} {:>6} {:>5} {:>5} {:>5.1}%  {:.4} {:>6} {:>5.1}%",
                    c.name,
                    c.clean_count,
                    c.mean_iou_128,
                    c.mean_iou_48,
                    c.mean_iou_24,
                    c.mean_iou_16,
                    c.mincho_ink_stddev,
                    c.topo_error_glyphs,
                    c.t_junction_gap_glyphs,
                    c.declared_t_gap_glyphs,
                    c.proximity_t_gap_glyphs,
                    c.mincho_counter_24_retention * 100.0,
                    c.gothic_mean_ink,
                    c.gothic_t_gap_glyphs,
                    c.gothic_counter_24_retention * 100.0,
                );
            }
            println!(
                "  IVS Audit: bases={}/{}, pairs={}, distinct_kage={}, mean_ref_iou={:.4}, mean_mincho_iou={:.4}, mean_gothic_iou={:.4}, mean_min_margin={:+.4}, confused={}, collapsed(M/G)={}/{}",
                rep.ivs_summary.base_codepoints_evaluated,
                rep.ivs_summary.base_codepoints_total,
                rep.ivs_summary.pair_count,
                rep.ivs_summary.distinct_kage_pair_count,
                rep.ivs_summary.mincho_mean_ref_pair_iou,
                rep.ivs_summary.mincho_mean_gen_pair_iou,
                rep.ivs_summary.gothic_mean_gen_pair_iou,
                rep.ivs_summary.mincho_mean_min_margin,
                rep.ivs_summary.mincho_confused_count,
                rep.ivs_summary.mincho_collapsed_count,
                rep.ivs_summary.gothic_collapsed_count,
            );
            println!(
                "  AI GJ Cross-Style: N={}, clean={}, M_IoU128={:.4}, M_IoU24={:.4}, M_topo_err={}, TGaps={}(d={},p={}), GTGaps={}, M_ink={:.4}, G_ink={:.4}, G_over_dark={}, zero_ctr(M/G)={}/{}, G_loss>=2={}, G_invalid={}",
                rep.ai_gj_cross_style.total_targets,
                rep.ai_gj_cross_style.clean_rendered,
                rep.ai_gj_cross_style.mincho_mean_iou_128,
                rep.ai_gj_cross_style.mincho_mean_iou_24,
                rep.ai_gj_cross_style.mincho_topo_error_glyphs,
                rep.ai_gj_cross_style.t_junction_gap_glyphs,
                rep.ai_gj_cross_style.declared_t_gap_glyphs,
                rep.ai_gj_cross_style.proximity_t_gap_glyphs,
                rep.ai_gj_cross_style.gothic_t_gap_glyphs,
                rep.ai_gj_cross_style.mincho_mean_ink,
                rep.ai_gj_cross_style.gothic_mean_ink,
                rep.ai_gj_cross_style.gothic_over_dark_count,
                rep.ai_gj_cross_style.mincho_zero_ctr_when_ref_nonzero,
                rep.ai_gj_cross_style.gothic_zero_ctr_when_ref_nonzero,
                rep.ai_gj_cross_style.gothic_ctr_loss_ge2_count,
                rep.ai_gj_cross_style.gothic_invalid_path_count,
            );
            println!(
                "  Asset Hazards: IPAmj(curve22={}, tiny={}, oob={}), acgjm_clean(curve22={}, tiny={}, oob={}), acgjm_ai(curve22={}, tiny={}, oob={})",
                rep.asset_hazards.ipamj.curve_start_22_glyphs,
                rep.asset_hazards.ipamj.tiny_stroke_glyphs,
                rep.asset_hazards.ipamj.oob_glyphs,
                rep.asset_hazards.acgjm_clean.curve_start_22_glyphs,
                rep.asset_hazards.acgjm_clean.tiny_stroke_glyphs,
                rep.asset_hazards.acgjm_clean.oob_glyphs,
                rep.asset_hazards.acgjm_ai.curve_start_22_glyphs,
                rep.asset_hazards.acgjm_ai.tiny_stroke_glyphs,
                rep.asset_hazards.acgjm_ai.oob_glyphs,
            );
        }
        Command::AuditPublicPatches {
            dump,
            ipamj,
            acgjm,
            ai_catalog,
            mincho_params,
            gothic_params,
            out_dir,
        } => {
            let mut store = load_dump_with_history(&dump)?;
            println!("Loaded {} glyphs from dump", store.len());
            let overlay = ai_catalog
                .as_ref()
                .map(|p| ai_catalog::overlay_ai_catalog(&mut store, p))
                .transpose()?;
            if let Some(ref ov) = overlay {
                println!(
                    "Overlaid AI GJ catalog{}: applied={}, skipped_existing={}, deps_added={}",
                    ov.phase
                        .as_deref()
                        .map(|s| format!(" ({s})"))
                        .unwrap_or_default(),
                    ov.applied_count,
                    ov.skipped_existing,
                    ov.deps_added
                );
            }
            let ipamj_ref = RefFont::load(&ipamj, "IPAmj")?;
            let acgjm_ref = acgjm
                .as_ref()
                .map(|p| RefFont::load(p, "acgjm"))
                .transpose()?;
            let mp = load_params(mincho_params.as_ref())?;
            let gp = load_gothic_params(gothic_params.as_ref())?;
            let rep = moji_kage_eval::public_patches::run_public_patch_audit(
                &store,
                &ipamj_ref,
                acgjm_ref.as_ref(),
                overlay.as_ref().map(|ov| &ov.ai_match_kinds),
                &mp,
                &gp,
                None,
                &out_dir,
            )?;
            println!(
                "AuditPublicPatches complete: scanned={}, evaluated={}, candidate_nodes={}, patches_accepted={}, unique_affected_targets={}, total_target_hits={}, public_missing_marks={}",
                rep.public_targets_scanned,
                rep.public_evaluated,
                rep.candidate_nodes_checked,
                rep.patches_accepted,
                rep.unique_affected_targets,
                rep.total_affected_target_hits,
                rep.public_missing_marks_glyphs
            );
            for (cat, count) in &rep.by_category {
                println!("  category {:<18}: {}", cat, count);
            }
            println!(
                "  outputs: {}, {}",
                out_dir.join("public-kage-patches.json").display(),
                out_dir.join("public_kage_patches_report.md").display()
            );
        }
        Command::InspectParts {
            dump,
            parts_config,
            parts_profile,
            overlay_kage,
            ai_catalog,
            ipamj,
            acgjm,
            glyphs,
            limit,
            out_json,
            all_affected,
        } => {
            let mut store = load_dump_with_history(&dump)?;
            println!("Loaded {} glyphs from dump", store.len());
            let overlay = ai_catalog
                .as_ref()
                .map(|p| ai_catalog::overlay_ai_catalog(&mut store, p))
                .transpose()?;
            if let Some(ref ov) = overlay {
                println!(
                    "Overlaid AI GJ catalog{}: applied={}, skipped_existing={}, deps_added={}",
                    ov.phase
                        .as_deref()
                        .map(|s| format!(" ({s})"))
                        .unwrap_or_default(),
                    ov.applied_count,
                    ov.skipped_existing,
                    ov.deps_added
                );
            }
            if let Some(ref ov_path) = overlay_kage {
                let rep = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
                println!(
                    "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
                    ov_path.display(),
                    rep.applied,
                    rep.skipped_upstream_changed
                );
            }
            let prepared = parts_profile::prepare_active_profile(
                &mut store,
                &dump,
                Some(&parts_config),
                parts_profile.as_deref(),
                true,
            )?
            .expect("parts_config was provided");

            let ai_keys = overlay.as_ref().map(|ov| &ov.ai_match_kinds);
            let mut target_set: BTreeSet<String> = BTreeSet::new();
            if let Some(ref list_path) = glyphs {
                let text = fs::read_to_string(list_path)?;
                for line in text.lines() {
                    let gname = line.trim();
                    if !gname.is_empty() && !gname.starts_with('#') {
                        target_set.insert(gname.to_string());
                    }
                }
            } else if ipamj.is_some() || acgjm.is_some() {
                if let Some(ref p) = ipamj {
                    let ipamj_ref = RefFont::load(p, "IPAmj")?;
                    for name in build_font::collect_mj_kage_names(&store, &ipamj_ref) {
                        if !ai_keys.is_some_and(|m| m.contains_key(&name)) {
                            target_set.insert(name);
                        }
                    }
                }
                if let Some(ref p) = acgjm {
                    let acgjm_ref = RefFont::load(p, "acgjm")?;
                    let empty_ai = std::collections::HashMap::new();
                    let ai_map = ai_keys.unwrap_or(&empty_ai);
                    for name in build_font::collect_gj_kage_names(&store, &acgjm_ref, ai_map) {
                        if !ai_keys.is_some_and(|m| m.contains_key(&name)) {
                            target_set.insert(name);
                        }
                    }
                }
            } else {
                for name in store.names() {
                    if !name.contains('@') && !ai_keys.is_some_and(|m| m.contains_key(name)) {
                        target_set.insert(name.to_string());
                    }
                }
            }

            let mut targets: Vec<String> = target_set.into_iter().collect();
            if let Some(lim) = limit {
                targets.truncate(lim);
            }

            let summary = inspect_glyphs_with_profile(
                &store,
                &prepared.profile,
                targets.iter().map(String::as_str),
                12,
                16,
                all_affected,
            );

            println!(
                "InspectParts summary: profile='{}', valid={}, diagnostics={}, checked_glyphs={}, affected_glyphs={}, total_hits={}",
                summary.profile,
                prepared.validation.is_valid,
                summary.diagnostics.len(),
                summary.total_glyphs_checked,
                summary.affected_glyph_count,
                summary.total_substitution_hits
            );
            for rule in &summary.rule_hits {
                let pair_strs: Vec<String> = rule
                    .resolved_pairs
                    .iter()
                    .map(|p| {
                        format!(
                            "{} (src={}) -> {} (tgt={})",
                            p.requested_ref,
                            p.source_resolved_key.as_deref().unwrap_or("missing"),
                            rule.target,
                            p.target_resolved_key.as_deref().unwrap_or("missing")
                        )
                    })
                    .collect();
                println!(
                    "  rule #{} [{} ({}) -> {}]: hits={}, affected_glyphs={}, pairs=[{}], samples={:?}",
                    rule.rule_index,
                    rule.source,
                    rule.selector.describe(),
                    rule.target,
                    rule.hit_count,
                    rule.affected_glyph_count,
                    pair_strs.join("; "),
                    rule.sample_parent_glyphs
                );
            }

            if let Some(ref out_path) = out_json {
                if let Some(parent) = out_path.parent()
                    && !parent.as_os_str().is_empty()
                {
                    fs::create_dir_all(parent)?;
                }
                fs::write(out_path, serde_json::to_string_pretty(&summary)?)?;
                println!("Wrote InspectParts JSON -> {}", out_path.display());
            }
        }
        Command::Serve {
            style,
            audit_dir,
            dump,
            ipamj,
            acgjm,
            ref_font,
            ai_catalog,
            overlay_kage,
            parts_config,
            parts_profile,
            params,
            static_dir,
            editor_dist,
            host,
            port,
        } => {
            if let Some(dir) = static_dir {
                serve::run_serve_static(dir, host, port)?;
            } else {
                let audit_dir = audit_dir.ok_or(
                    "--audit-dir and --dump are required unless --static-dir is specified",
                )?;
                let dump = dump.ok_or(
                    "--audit-dir and --dump are required unless --static-dir is specified",
                )?;
                let render_opts = match style {
                    CliStyle::Mincho => {
                        if ipamj.is_none() {
                            return Err("--ipamj is required for --style mincho unless --static-dir is specified".into());
                        }
                        let p = load_params(params.as_ref())?;
                        serve::RenderStyleOptions::Mincho(RenderOptions {
                            params: p,
                            max_depth: 12,
                            remove_overlaps: false,
                        })
                    }
                    CliStyle::Gothic => {
                        if ref_font.is_none() {
                            return Err("--ref-font is required for --style gothic unless --static-dir is specified".into());
                        }
                        let p = load_gothic_params(params.as_ref())?;
                        serve::RenderStyleOptions::Gothic(GothicRenderOptions {
                            params: p,
                            max_depth: 12,
                            remove_overlaps: false,
                        })
                    }
                };
                serve::run_serve(serve::ServeArgs {
                    audit_dir,
                    dump,
                    ipamj,
                    acgjm,
                    ref_font,
                    ai_catalog,
                    overlay_kage,
                    parts_config,
                    parts_profile,
                    editor_dist,
                    render_opts,
                    host,
                    port,
                })?;
            }
        }
        Command::ExportSite {
            style,
            audit_dir,
            dump,
            ipamj,
            acgjm,
            ref_font,
            ai_catalog,
            overlay_kage,
            parts_config,
            parts_profile,
            params,
            out,
            data_subdir,
            tile_size,
            pairs_per_sheet,
            detail_shard_size,
            data_only,
            dump_note,
        } => {
            let preset_name = params
                .as_ref()
                .and_then(|p| p.file_stem())
                .and_then(|s| s.to_str())
                .unwrap_or("default")
                .to_string();
            let (render_opts, default_subdir) = match style {
                CliStyle::Mincho => {
                    if ipamj.is_none() {
                        return Err("--ipamj is required for --style mincho".into());
                    }
                    let p = load_params(params.as_ref())?;
                    (
                        serve::RenderStyleOptions::Mincho(RenderOptions {
                            params: p,
                            max_depth: 12,
                            remove_overlaps: false,
                        }),
                        "data",
                    )
                }
                CliStyle::Gothic => {
                    if ref_font.is_none() {
                        return Err("--ref-font is required for --style gothic".into());
                    }
                    let p = load_gothic_params(params.as_ref())?;
                    (
                        serve::RenderStyleOptions::Gothic(GothicRenderOptions {
                            params: p,
                            max_depth: 12,
                            remove_overlaps: false,
                        }),
                        "data-gothic",
                    )
                }
            };
            export_site::run_export_site(export_site::ExportSiteArgs {
                audit_dir,
                dump,
                ipamj,
                acgjm,
                ref_font,
                ai_catalog,
                overlay_kage,
                parts_config,
                parts_profile,
                render_opts,
                out_dir: out,
                data_subdir: data_subdir.unwrap_or_else(|| default_subdir.to_string()),
                tile_size,
                pairs_per_sheet,
                detail_shard_size,
                data_only,
                preset_name,
                dump_note,
            })?;
        }
        Command::VerifyFont { font, json } => {
            build_font::run_verify_font(&font, json.as_deref())?;
        }
    }
    Ok(())
}

mod ai_catalog;
mod export_site;
mod serve;

use std::fs;
use std::path::PathBuf;

use clap::{Parser, Subcommand};
use moji_kage_engine::{MinchoParams, RenderOptions, render_glyph, to_svg_document};
use moji_kage_eval::optimize::{TuneConfig, TuneScope};
use moji_kage_eval::raster::{grayscale_ink_to_rgba, rasterize_kage_path, write_png_rgba};
use moji_kage_eval::{
    RefFont, build_corpus, evaluate_corpus, run_full_audit_with_ai_kinds, tune_params,
    write_eval_outputs,
};
use moji_kage_font::{FontBuildOptions, GlyphEntry, IvsMapping, build_ttf};
use moji_kage_format::{GlyphStore, load_dump_with_history};

#[derive(Parser)]
#[command(name = "moji-kage", about = "Clean-room Rust KAGE Engine & evaluator CLI")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Render a single KAGE glyph to SVG or PNG
    Render {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        glyph: String,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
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
    },
    /// Build a TrueType .ttf font from KAGE glyphs (optionally mapping UCS & IVS from reference fonts)
    BuildFont {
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
        params: Option<PathBuf>,
        #[arg(long, default_value_t = 500)]
        limit: usize,
        #[arg(long, default_value = "Moji KAGE Mincho")]
        family: String,
        #[arg(long, default_value_t = false)]
        remove_overlaps: bool,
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
        out_dir: PathBuf,
        #[arg(long)]
        params: Option<PathBuf>,
    },
    /// Serve an interactive fit/gap viewer web UI over an audit directory or pre-built static directory
    Serve {
        #[arg(long)]
        audit_dir: Option<PathBuf>,
        #[arg(long)]
        dump: Option<PathBuf>,
        #[arg(long)]
        ipamj: Option<PathBuf>,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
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
        #[arg(long)]
        audit_dir: PathBuf,
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        ipamj: PathBuf,
        #[arg(long)]
        acgjm: Option<PathBuf>,
        #[arg(long)]
        ai_catalog: Option<PathBuf>,
        #[arg(long)]
        params: Option<PathBuf>,
        #[arg(long)]
        out: PathBuf,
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

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let cli = Cli::parse();
    match cli.command {
        Command::Render {
            dump,
            glyph,
            out,
            params,
            remove_overlaps,
            size,
        } => {
            let store = load_dump_with_history(&dump)?;
            let p = load_params(params.as_ref())?;
            let opts = RenderOptions {
                params: p,
                max_depth: 12,
                remove_overlaps,
            };
            let path = render_glyph(&store, &glyph, &opts)?;
            if out.extension().and_then(|e| e.to_str()) == Some("png") {
                let mask = rasterize_kage_path(&path, size);
                let rgba = grayscale_ink_to_rgba(&mask);
                write_png_rgba(&out, size, size, &rgba)?;
            } else {
                let svg = to_svg_document(&path, f64::from(size));
                fs::write(&out, svg)?;
            }
            println!("Rendered '{glyph}' -> {}", out.display());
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
            write_eval_outputs(&out_dir, &corpus, &report, &p, remove_overlaps, "moji-kage eval")?;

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
            out_dir,
            params,
            rounds,
            scope,
            tuning_count,
            holdout_count,
        } => {
            let tune_scope = match scope.as_str() {
                "full" => TuneScope::Full,
                "weight-density" => TuneScope::WeightDensity,
                other => {
                    return Err(format!(
                        "invalid --scope '{other}' (expected 'full' or 'weight-density')"
                    )
                    .into());
                }
            };
            let store = load_dump_with_history(&dump)?;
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
                    eval_size: 128,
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
                "Tuning complete ({} rounds): obj {:.5} -> {:.5}",
                rounds, res.provenance.objective_before, res.provenance.objective_after
            );
            println!(
                "  Tuning:        IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px",
                res.before.tuning.mean_iou,
                res.after.tuning.mean_iou,
                res.before.tuning.mean_chamfer_px,
                res.after.tuning.mean_chamfer_px
            );
            println!(
                "  IPAmj Holdout: IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px",
                res.before.ipamj_holdout.mean_iou,
                res.after.ipamj_holdout.mean_iou,
                res.before.ipamj_holdout.mean_chamfer_px,
                res.after.ipamj_holdout.mean_chamfer_px
            );
            println!(
                "  acgjm Holdout: IoU {:.4} -> {:.4} | Chamfer {:.2} -> {:.2}px",
                res.before.acgjm_holdout.mean_iou,
                res.after.acgjm_holdout.mean_iou,
                res.before.acgjm_holdout.mean_chamfer_px,
                res.after.acgjm_holdout.mean_chamfer_px
            );
        }
        Command::BuildFont {
            dump,
            out,
            glyphs,
            ipamj,
            acgjm,
            params,
            limit,
            family,
            remove_overlaps,
        } => {
            let store = load_dump_with_history(&dump)?;
            let p = load_params(params.as_ref())?;
            let opts = RenderOptions {
                params: p,
                max_depth: 12,
                remove_overlaps,
            };

            let mut entries: Vec<GlyphEntry> = Vec::new();
            let mut ivs_list: Vec<IvsMapping> = Vec::new();

            if let Some(list_path) = glyphs {
                let text = fs::read_to_string(&list_path)?;
                for line in text.lines() {
                    let gname = line.trim();
                    if gname.is_empty() || gname.starts_with('#') {
                        continue;
                    }
                    let path = render_glyph(&store, gname, &opts)?;
                    entries.push(GlyphEntry {
                        name: gname.to_string(),
                        path,
                        codepoints: vec![],
                        advance_width: None,
                        advance_height: None,
                    });
                    if entries.len() >= limit {
                        break;
                    }
                }
            } else {
                // Build a representative sample font combining classic CJK + MJ + IVS + GJ glyphs
                use std::collections::{BTreeMap, HashMap};
                let mut kage_to_entry: BTreeMap<String, (Vec<char>, String)> = BTreeMap::new();

                if let Some(ipamj_path) = ipamj.as_ref() {
                    let ipamj_ref = RefFont::load(ipamj_path, "IPAmj")?;
                    let rev = ipamj_ref.reverse_post_names();
                    let sample_chars = [
                        '一', '口', '日', '月', '木', '水', '火', '心', '乙', '力', '国', '永',
                        '高', '東', '京', '漢', '字', '文', '明', '朝', '法', '行', '政', '鬱',
                    ];
                    for ch in sample_chars {
                        if let Some(gid) = ipamj_ref.glyph_id_by_char(ch)
                            && let Some(mj_nm) = rev.get(&gid)
                            && let Some(rest) = mj_nm.strip_prefix("mj")
                        {
                            let kn = format!("jmj-{rest}");
                            if store.get(&kn).is_some() {
                                kage_to_entry
                                    .entry(kn)
                                    .or_insert_with(|| (vec![], mj_nm.clone()))
                                    .0
                                    .push(ch);
                            }
                        }
                    }
                    // Add IVS pairs from IPAmj
                    let mut bases: Vec<char> = ipamj_ref.ivs_entries().keys().copied().collect();
                    bases.sort();
                    let mut ivs_count = 0usize;
                    for base in bases {
                        if ivs_count >= 25 {
                            break;
                        }
                        if let Some(b_gid) = ipamj_ref.glyph_id_by_char(base)
                            && let Some(mj_b) = rev.get(&b_gid)
                            && let Some(rest_b) = mj_b.strip_prefix("mj")
                        {
                            let kn_b = format!("jmj-{rest_b}");
                            if store.get(&kn_b).is_some() {
                                let ent = kage_to_entry
                                    .entry(kn_b)
                                    .or_insert_with(|| (vec![], mj_b.clone()));
                                if !ent.0.contains(&base) {
                                    ent.0.push(base);
                                }
                            }
                        }
                        for &(vs, v_gid) in &ipamj_ref.ivs_entries()[&base] {
                            if let Some(mj_v) = rev.get(&v_gid)
                                && let Some(rest_v) = mj_v.strip_prefix("mj")
                            {
                                let kn_v = format!("jmj-{rest_v}");
                                if store.get(&kn_v).is_some() {
                                    kage_to_entry
                                        .entry(kn_v)
                                        .or_insert_with(|| (vec![], mj_v.clone()));
                                    ivs_list.push(IvsMapping {
                                        base,
                                        selector: vs,
                                        glyph_name: mj_v.clone(),
                                    });
                                    ivs_count += 1;
                                }
                            }
                        }
                    }
                    // Fill remaining up to 75% of limit with jmj entries
                    let mj_target = (limit * 3) / 4;
                    let mut names: Vec<&str> = store
                        .names()
                        .filter(|n| n.starts_with("jmj-") && !n.contains('@'))
                        .collect();
                    names.sort_unstable();
                    for kn in names {
                        if kage_to_entry.len() >= mj_target {
                            break;
                        }
                        let post_nm = format!("mj{}", &kn[4..]);
                        kage_to_entry
                            .entry(kn.to_string())
                            .or_insert_with(|| (vec![], post_nm));
                    }
                }

                let mut gj_names: Vec<&str> = store
                    .names()
                    .filter(|n| n.starts_with("jgj-") && !n.contains('@'))
                    .collect();
                gj_names.sort_unstable();
                let mut gj_char_map: HashMap<String, char> = HashMap::new();
                if let Some(acgjm_path) = acgjm.as_ref() {
                    let gj_ref = RefFont::load(acgjm_path, "acgjm")?;
                    let rev = gj_ref.reverse_post_names();
                    for cp_u32 in 0x10_0000_u32..=0x10_3000_u32 {
                        if let Some(ch) = char::from_u32(cp_u32)
                            && let Some(gid) = gj_ref.glyph_id_by_char(ch)
                            && let Some(pnm) = rev.get(&gid)
                        {
                            gj_char_map.insert(pnm.clone(), ch);
                        }
                    }
                }
                for kn in gj_names {
                    if kage_to_entry.len() >= limit {
                        break;
                    }
                    let post_nm = format!("gj{}", &kn[4..]);
                    let cps = gj_char_map.get(&post_nm).copied().into_iter().collect();
                    kage_to_entry
                        .entry(kn.to_string())
                        .or_insert_with(|| (cps, post_nm));
                }

                // Fallback if neither ipamj nor acgjm was provided
                if kage_to_entry.is_empty() {
                    let mut names: Vec<&str> = store
                        .names()
                        .filter(|n| n.starts_with('u') && !n.contains('@'))
                        .collect();
                    names.sort_unstable();
                    for kn in names.into_iter().take(limit) {
                        kage_to_entry.insert(kn.to_string(), (vec![], kn.to_string()));
                    }
                }

                for (kn, (cps, post_nm)) in kage_to_entry {
                    let path = render_glyph(&store, &kn, &opts)?;
                    entries.push(GlyphEntry {
                        name: post_nm,
                        path,
                        codepoints: cps,
                        advance_width: None,
                        advance_height: None,
                    });
                }
            }

            let font_opts = FontBuildOptions {
                family_name: family,
                has_overlaps: !remove_overlaps,
                ..Default::default()
            };
            let ttf_bytes = build_ttf(&entries, &ivs_list, &font_opts)?;
            if let Some(parent) = out.parent() {
                fs::create_dir_all(parent)?;
            }
            fs::write(&out, &ttf_bytes)?;
            println!(
                "Built font {} ({} glyphs, {} IVS mappings, {} bytes)",
                out.display(),
                entries.len() + 1,
                ivs_list.len(),
                ttf_bytes.len()
            );
        }
        Command::AuditAll {
            dump,
            ipamj,
            acgjm,
            ai_catalog,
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
            let ipamj_ref = RefFont::load(&ipamj, "IPAmj")?;
            let acgjm_ref = acgjm
                .as_ref()
                .map(|p| RefFont::load(p, "acgjm"))
                .transpose()?;
            let p = load_params(params.as_ref())?;
            let cov = run_full_audit_with_ai_kinds(
                &store,
                &ipamj_ref,
                acgjm_ref.as_ref(),
                &p,
                &out_dir,
                overlay.as_ref().map(|ov| &ov.ai_match_kinds),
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
            println!("\nAudit cohort summary (results written to {}):", out_dir.join("summary.json").display());
            println!(
                "  {:<22} {:>7}  {:>7}  {:>7}  {:>7}  {:>7}  {:>7}  {:>7}  {:>9}  {:>7}",
                "Cohort", "N", "MeanIoU", "p50IoU", "p10IoU", "p90IoU", "AlnIoU", "Champx", "InkDiff", "Ctrs"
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
        Command::Serve {
            audit_dir,
            dump,
            ipamj,
            acgjm,
            ai_catalog,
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
                    "--audit-dir, --dump, and --ipamj are required unless --static-dir is specified",
                )?;
                let dump = dump.ok_or(
                    "--audit-dir, --dump, and --ipamj are required unless --static-dir is specified",
                )?;
                let ipamj = ipamj.ok_or(
                    "--audit-dir, --dump, and --ipamj are required unless --static-dir is specified",
                )?;
                let p = load_params(params.as_ref())?;
                serve::run_serve(serve::ServeArgs {
                    audit_dir,
                    dump,
                    ipamj,
                    acgjm,
                    ai_catalog,
                    editor_dist,
                    params: p,
                    host,
                    port,
                })?;
            }
        }
        Command::ExportSite {
            audit_dir,
            dump,
            ipamj,
            acgjm,
            ai_catalog,
            params,
            out,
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
            let p = load_params(params.as_ref())?;
            export_site::run_export_site(export_site::ExportSiteArgs {
                audit_dir,
                dump,
                ipamj,
                acgjm,
                ai_catalog,
                params: p,
                out_dir: out,
                tile_size,
                pairs_per_sheet,
                detail_shard_size,
                data_only,
                preset_name,
                dump_note,
            })?;
        }
    }
    Ok(())
}

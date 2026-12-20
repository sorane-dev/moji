use std::fs::{self, File};
use std::io::BufWriter;
use std::path::PathBuf;

use clap::{Parser, Subcommand, ValueEnum};
use moji_search_core::license::LicenseLayer;
use moji_search_ingest::codemap::export_codemap_json;
use moji_search_ingest::eval_diff::eval_diff;
use moji_search_ingest::export::export_d1_sql;
use moji_search_ingest::relate::{RelateSlice, export_relate_bundle};
use moji_search_ingest::{BuildOptions, build_register, query_counts};
use rusqlite::Connection;

#[derive(Debug, Parser)]
#[command(name = "moji-search-ingest", about = "Build and export moji Kanji search indexes")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum LayerMode {
    /// SA-free base data layer only
    Base,
    /// Base layer + MJ CC BY-SA 2.1 JP layer
    All,
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum SliceArg {
    Variants,
    Core,
}

#[derive(Debug, Subcommand)]
enum Command {
    /// Build a versioned SQLite register (migrations 0001..0007) from pinned originals
    Build {
        #[arg(long)]
        originals: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        version: String,
        #[arg(long)]
        label: Option<String>,
        #[arg(long, value_enum, default_value_t = LayerMode::All)]
        layer: LayerMode,
        /// Opt-in to importing cjkvi-ids/ids.txt (CHISE upstream / GPLv2 review note)
        #[arg(long)]
        include_ids: bool,
        #[arg(long)]
        activate: bool,
    },
    /// Export a D1-compatible deterministic SQL seed file
    ExportD1 {
        sqlite: PathBuf,
        #[arg(long)]
        out: PathBuf,
    },
    /// Export a Relate JSON slice and loader manifest for browser Web Worker WASM
    ExportRelate {
        sqlite: PathBuf,
        #[arg(long)]
        version: String,
        #[arg(long, value_enum, default_value_t = SliceArg::Variants)]
        slice: SliceArg,
        #[arg(long, value_enum, default_value_t = LayerMode::All)]
        layer: LayerMode,
        #[arg(long)]
        out: PathBuf,
    },
    /// Export Unicode block coverage JSON for /codemap
    ExportCodemap {
        sqlite: PathBuf,
        #[arg(long)]
        version: String,
        #[arg(long)]
        out: PathBuf,
    },
    /// Compare a candidate register against a baseline gjs.db
    EvalDiff {
        #[arg(long)]
        candidate: PathBuf,
        #[arg(long)]
        version: String,
        #[arg(long)]
        baseline_db: PathBuf,
        #[arg(long)]
        json: bool,
    },
    /// Print row counts for a publication key
    Stats {
        sqlite: PathBuf,
        #[arg(long)]
        version: String,
    },
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let cli = Cli::parse();
    match cli.command {
        Command::Build {
            originals,
            out,
            version,
            label,
            layer,
            include_ids,
            activate,
        } => {
            if let Some(parent) = out.parent()
                && !parent.as_os_str().is_empty()
            {
                fs::create_dir_all(parent)?;
            }
            let mut conn = Connection::open(&out)?;
            let opts = BuildOptions {
                label: label.unwrap_or_else(|| version.clone()),
                publication_key: version,
                include_mj_cc_by_sa: matches!(layer, LayerMode::All),
                include_ids,
                activate,
            };
            let report = build_register(&mut conn, &originals, &opts)?;
            println!("{report:#?}");
        }
        Command::ExportD1 { sqlite, out } => {
            let conn = Connection::open(&sqlite)?;
            let mut writer = BufWriter::new(File::create(&out)?);
            let rows = export_d1_sql(&conn, &mut writer)?;
            println!("Exported {rows} rows to {}", out.display());
        }
        Command::ExportRelate {
            sqlite,
            version,
            slice,
            layer,
            out,
        } => {
            let conn = Connection::open(&sqlite)?;
            let s = match slice {
                SliceArg::Variants => RelateSlice::Variants,
                SliceArg::Core => RelateSlice::Core,
            };
            let l = match layer {
                LayerMode::Base => Some(LicenseLayer::Base),
                LayerMode::All => None,
            };
            let (data_file, manifest) = export_relate_bundle(&conn, &version, s, l, &out)?;
            println!(
                "Exported {data_file}: {} nodes, {} readings, {} variant edges, {} reading edges",
                manifest.node_count,
                manifest.reading_count,
                manifest.variant_edge_count,
                manifest.reading_edge_count
            );
        }
        Command::ExportCodemap {
            sqlite,
            version,
            out,
        } => {
            let conn = Connection::open(&sqlite)?;
            let export = export_codemap_json(&conn, &version, &out)?;
            println!(
                "Exported {} Unicode blocks to {}",
                export.blocks.len(),
                out.display()
            );
        }
        Command::EvalDiff {
            candidate,
            version,
            baseline_db,
            json,
        } => {
            let conn = Connection::open(&candidate)?;
            let report = eval_diff(&conn, &version, &baseline_db)?;
            if json {
                println!("{}", serde_json::to_string_pretty(&report)?);
            } else {
                println!("eval-diff for publication '{version}':");
                for d in &report.counts {
                    let base = d
                        .baseline
                        .map_or_else(|| "n/a".to_owned(), |v| v.to_string());
                    println!("  {:<15} candidate={:>8}  baseline={:>8}", d.metric, d.candidate, base);
                }
                if let Some(co) = &report.cluster_overlap {
                    println!(
                        "  cluster_overlap shared={}/{} (baseline={}), pairs_matched={}/{}",
                        co.shared_members,
                        co.candidate_members,
                        co.baseline_members,
                        co.same_group_pairs_matched,
                        co.same_group_pairs_total
                    );
                }
            }
        }
        Command::Stats { sqlite, version } => {
            let conn = Connection::open(&sqlite)?;
            let report = query_counts(&conn, &version)?;
            println!("{report:#?}");
        }
    }
    Ok(())
}

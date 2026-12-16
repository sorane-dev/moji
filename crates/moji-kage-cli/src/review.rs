//! Local AI-catalog review. Generate *new* suggestions from the live expanded
//! glyph or print a separate list of component proposals. No catalog writes.
use crate::{
    ai_catalog::overlay_ai_catalog,
    command::Finish,
    option::{Config, OpticalArgs, Weight},
};
use moji_glyph_io::{
    FontAlignMode, ScriptHint, build_target_glyph, extract_acgjm_ttf_from_zip,
    rasterize_font_glyph_by_codepoint,
};
use moji_kage_ai::{
    CrossStyleEval, accepts_cross_style_edit,
    endpoint::{Edit, Focus, propose},
    evaluate_cross_style,
};
use moji_kage_engine::{GothicParams, MinchoParams};
use moji_kage_eval::{RefFont, quality::topology_with_regions, rasterize_kage_path};
use moji_kage_format::{GlyphStore, MemoryGlyphStore, doc::parse_kage_doc, expand_kage};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::PathBuf,
};
mod compose;
mod paper;
mod print;
type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;

#[derive(Debug, clap::Args)]
pub struct Review {
    #[arg(long)]
    dump: PathBuf,
    #[arg(long)]
    acgjm: PathBuf,
    #[arg(long)]
    ai_catalog: PathBuf,
    #[arg(long)]
    mincho_params: PathBuf,
    #[arg(long)]
    gothic_params: PathBuf,
    /// Include paired lower corners and combined designs in the component review.
    #[cfg(feature = "terminal-trace")]
    #[arg(long, requires = "component_proposals")]
    frame_checks: bool,
    /// Limit to one or more GJ figure names, e.g. --glyph GJ006562.
    #[arg(long)]
    glyph: Vec<String>,
    /// Fit and print a JSONL shortlist of component identities and boxes.
    /// Output format 2. No change in acceptance policy, including for rejected drafts.
    #[arg(long,conflicts_with_all=["glyph","max_points"])]
    component_proposals: Option<PathBuf>,
    /// Test a private expanded copy. Weight on the loss of internal white channels, 0..2.
    /// Omitting this option keeps the component references intact.
    #[arg(long, requires = "component_proposals")]
    spacing: Option<f64>,
    /// After fitting internal placement, inspect paper at multiple sizes in both hands.
    #[arg(long, requires = "spacing")]
    balance_prints: bool,
    /// Use the inferred KAGE parts to propose a smaller edit to the current
    /// root. Limit additional print trials per figure. Requires --spacing.
    #[arg(long,requires="spacing",value_parser=clap::value_parser!(u16).range(1..=96))]
    graft_count: Option<u16>,
    /// Refine at most this many shortlisted component programs per glyph.
    #[arg(long, default_value_t = 8, requires = "component_proposals")]
    fit_count: usize,
    /// Print the leading component drafts, even when their defects rule them out.
    #[arg(long, default_value_t = 2, requires = "component_proposals")]
    print_count: usize,
    /// Maximum number of distinct nearby endpoints per glyph.
    #[arg(long, default_value_t = 12)]
    max_points: usize,
    /// Write review-only JSON to a new file. Never overwrite an existing file.
    #[arg(long)]
    out: PathBuf,
    /// Private TTF/CFF test tiles, original U+E000 then the listed alternatives.
    #[arg(long)]
    proofs_dir: Option<PathBuf>,
}
#[derive(Deserialize)]
struct Catalog {
    items: Vec<Item>,
}
#[derive(Deserialize)]
struct Item {
    figure_name: String,
    glyphwiki_name: String,
    provisional_codepoint_hex: String,
    reviewer_status: Option<String>,
}

struct Setting {
    store: MemoryGlyphStore,
    reference: RefFont,
    bytes: Vec<u8>,
    mp: MinchoParams,
    gp: GothicParams,
    styles: Vec<(&'static str, Config)>,
    search: Option<compose::Run>,
    spacing: Option<f64>,
    balance_prints: bool,
    graft_count: Option<u16>,
    limit: usize,
    proofs_dir: Option<PathBuf>,
}

fn lenses(include_frame: bool) -> std::result::Result<Vec<(&'static str, Config)>, String> {
    use Finish::*;
    use Weight::*;
    let stock = [
        ("regular", Regular, Original),
        ("light", Light, Original),
        ("medium", Medium, Original),
        ("book", Regular, Book),
        ("book-light", Light, Book),
        ("book-medium", Medium, Book),
        ("wide", Regular, Wide),
    ];
    #[cfg(feature = "terminal-trace")]
    let extra = [
        ("frame", Regular, BookFrame),
        ("frame-wide", Regular, WideFrame),
        ("combined", Regular, BookCombined),
        ("combined-wide", Regular, WideCombined),
        ("combined-light", Light, BookCombined),
        ("combined-medium", Medium, BookCombined),
    ];
    #[cfg(not(feature = "terminal-trace"))]
    let extra: [(&'static str, Weight, Finish); 0] = [];
    stock
        .into_iter()
        .chain(extra.into_iter().filter(|_| include_frame))
        .map(|(name, weight, finish)| {
            Ok((
                name,
                Config::new(
                    OpticalArgs {
                        weight,
                        finish,
                        ..Default::default()
                    },
                    false,
                )?,
            ))
        })
        .collect()
}

fn diagnostics(e: &CrossStyleEval) -> Value {
    json!({"status":e.mincho.status.as_str(),"topology":e.mincho.topology,
        "declared":e.total_decl_tgaps(),"gaps":e.total_tgaps(),"iou":e.mincho.iou,
        "chamfer":e.mincho.chamfer_kage,"score":e.mincho.composite_score,
        "gothic_counter_loss":e.gothic_ctr_loss(),"gothic_ink":e.gothic_ink})
}

fn nearby(e: &CrossStyleEval, raw: &str, store: &MemoryGlyphStore) -> Vec<Focus> {
    let mut boxes = Vec::new();
    let scale = 200. / 128.;
    for mask in [&e.mincho_u8, &e.gothic_u8] {
        let (_, regions) = topology_with_regions(&e.ref_u8, mask);
        for r in regions {
            let [left, top, right, bottom] = r.rect.map(|v| v as f64 * scale);
            boxes.push(Focus {
                left,
                top,
                right,
                bottom,
            });
        }
    }
    let exp = expand_kage(store, raw, 12);
    for gap in e.mincho_gap_details.iter().chain(&e.gothic_gap_details) {
        if let Some(s) = exp.strokes.get(gap.stroke_idx) {
            let p = if gap.is_head {
                s.start_point()
            } else {
                s.end_point()
            };
            boxes.push(Focus {
                left: p.x,
                top: p.y,
                right: p.x,
                bottom: p.y,
            });
        }
    }
    boxes
}

#[derive(Serialize)]
struct Row {
    figure: String,
    cp: u32,
    proof_files: BTreeMap<String, String>,
    name: String,
    status: Option<String>,
    original: String,
    expanded: String,
    eligible: bool,
    tried: usize,
    native: usize,
    baseline: Value,
    proposals: Vec<Attempt>,
    #[serde(skip_serializing_if = "Option::is_none")]
    composition: Option<compose::Comparison>,
}
#[derive(Serialize)]
struct Attempt {
    edit: Edit,
    candidate: String,
    tile: u32,
    score: Value,
    proof: print::Report,
}

fn hash(data: impl AsRef<[u8]>) -> String {
    format!("{:x}", Sha256::digest(data.as_ref()))
}

impl Setting {
    fn evaluate(&self, item: &Item) -> Result<Row> {
        let name = &item.glyphwiki_name;
        let raw = self.store.get(name).ok_or("catalog root missing")?;
        let cp = u32::from_str_radix(
            item.provisional_codepoint_hex
                .strip_prefix("U+")
                .ok_or("invalid codepoint")?,
            16,
        )?;
        let gid = self
            .reference
            .glyph_id_by_char(char::from_u32(cp).ok_or("invalid codepoint")?)
            .ok_or("unmapped target")?;
        let ref_path = self.reference.extract_kage_outline(gid)?;
        let reference = rasterize_kage_path(&ref_path, 128);
        // Mirror the two precisions used by the existing derivation policy.
        let mut f = rasterize_font_glyph_by_codepoint(&self.bytes, cp, FontAlignMode::EmBox, 128)?;
        let full: Vec<_> = f
            .iter()
            .map(|x| (x.clamp(0., 1.) * 255.).round() as u8)
            .collect();
        for x in &mut f {
            *x = (*x * 15.).round() / 15.;
        }
        let target = build_target_glyph(&item.figure_name, f, ScriptHint::Kanji, 0.4, 1, false);
        let assess = |text: &str| -> Result<CrossStyleEval> {
            Ok(evaluate_cross_style(
                &target,
                Some(&full),
                &parse_kage_doc(text)?,
                &self.store,
            ))
        };
        let base = assess(raw)?;
        let mut row = Row {
            figure: item.figure_name.clone(),
            cp,
            proof_files: BTreeMap::new(),
            name: name.clone(),
            status: item.reviewer_status.clone(),
            original: hash(raw),
            expanded: hash(serde_json::to_vec(
                &expand_kage(&self.store, raw, 12).strokes,
            )?),
            eligible: matches!(
                item.reviewer_status.as_deref(),
                Some("high_confidence" | "needs_review" | "ai_draft" | "abstain")
            ) && base.is_complete
                && base.gothic_valid_path
                && base.needs_repair(),
            tried: 0,
            native: 0,
            baseline: diagnostics(&base),
            proposals: vec![],
            composition: None,
        };
        if let Some(run) = &self.search {
            row.eligible = matches!(
                item.reviewer_status.as_deref(),
                Some("high_confidence" | "needs_review" | "ai_draft" | "abstain")
            ) && base.is_complete
                && base.gothic_valid_path;
            if row.eligible {
                self.compose(&mut row, &full, &base, assess, run)?;
            }
            return Ok(row);
        }
        if !row.eligible {
            return Ok(row);
        }
        let areas = nearby(&base, raw, &self.store);
        let mut approved = Vec::new();
        for edit in propose(raw, &self.store, &areas, self.limit) {
            row.tried += 1;
            let text = edit
                .replay(raw, &self.store)
                .ok_or("candidate failed internal replay")?;
            let cand = assess(&text)?;
            if accepts_cross_style_edit(&base, &base, &cand) {
                approved.push((edit, text, diagnostics(&cand)));
            }
        }
        row.native = approved.len();
        if !approved.is_empty() {
            let texts = std::iter::once(raw)
                .chain(approved.iter().map(|a| a.1.as_str()))
                .collect::<Vec<_>>();
            let reports = print::check(
                self,
                name,
                &texts,
                &reference,
                &ref_path,
                &mut row.proof_files,
            )?;
            for (slot, ((edit, text, score), proof)) in
                approved.into_iter().zip(reports).enumerate()
            {
                row.proposals.push(Attempt {
                    edit,
                    candidate: hash(text),
                    tile: 0xe001 + slot as u32,
                    score,
                    proof,
                });
            }
            row.proposals.sort_by(|a, b| {
                a.proof
                    .rank()
                    .cmp(&b.proof.rank())
                    .then_with(|| a.edit.distance().total_cmp(&b.edit.distance()))
            });
        }
        Ok(row)
    }
}

pub fn run(args: Review) -> std::result::Result<(), Box<dyn std::error::Error>> {
    if args.max_points == 0 || args.max_points > 64 {
        return Err("choose 1 to 64 endpoints".into());
    }
    if args.out.exists() {
        return Err("review output path exists".into());
    }
    if args.spacing.is_some_and(|v| !(0.0..=2.0).contains(&v)) {
        return Err("expected a spacing weight from 0 to 2".into());
    }
    let mut store = moji_kage_format::load_dump_with_history(&args.dump)?;
    let overlay = overlay_ai_catalog(&mut store, &args.ai_catalog)?;
    let bytes = extract_acgjm_ttf_from_zip(&args.acgjm)?;
    let search = args
        .component_proposals
        .as_deref()
        .map(|path| compose::Run::load(path, args.fit_count, args.print_count))
        .transpose()
        .map_err(|e| e.to_string())?;
    // For part proposals, add the full source library behind the
    // original frozen definitions. Never overwrite a frozen dependency.
    let library = if search.is_some() {
        for name in overlay.frozen.names() {
            store.insert(name, overlay.frozen.get(name).ok_or("missing frozen root")?);
        }
        store
    } else {
        overlay.frozen
    };
    let settings = Setting {
        store: library,
        search,
        spacing: args.spacing,
        balance_prints: args.balance_prints,
        graft_count: args.graft_count,
        reference: RefFont::from_bytes(bytes.clone(), "acgjm")?,
        bytes,
        mp: crate::load_params(Some(&args.mincho_params))?,
        gp: crate::load_gothic_params(Some(&args.gothic_params))?,
        styles: lenses({
            #[cfg(feature = "terminal-trace")]
            {
                args.frame_checks
            }
            #[cfg(not(feature = "terminal-trace"))]
            {
                false
            }
        })?,
        limit: args.max_points,
        proofs_dir: args.proofs_dir,
    };
    let data = fs::read(&args.ai_catalog)?;
    let catalog: Catalog = serde_json::from_slice(&data)?;
    let names: BTreeSet<_> = if let Some(run) = &settings.search {
        run.data.keys().collect()
    } else {
        args.glyph.iter().collect()
    };
    let items: Vec<_> = catalog
        .items
        .iter()
        .filter(|r| {
            overlay.ai_match_kinds.contains_key(&r.glyphwiki_name)
                && (names.is_empty() || names.contains(&r.figure_name))
        })
        .collect();
    if items.is_empty() || (!names.is_empty() && names.len() != items.len()) {
        return Err("unknown, duplicate, or upstream-owned GJ figure".into());
    }
    if let Some(dir) = &settings.proofs_dir {
        fs::create_dir(dir)?;
    }
    let rows: Vec<_> = items
        .par_iter()
        .map(|r| {
            settings
                .evaluate(r)
                .map_err(|e| format!("{}: {e}", r.figure_name))
        })
        .collect::<std::result::Result<_, _>>()?;
    let mut groups = BTreeMap::<&str, usize>::new();
    for r in &rows {
        let result = if let Some(c) = &r.composition {
            c.outcome()
        } else {
            r.proposals
                .first()
                .map(|p| p.proof.outcome())
                .unwrap_or(if r.eligible { "no_match" } else { "no_trigger" })
        };
        *groups.entry(result).or_default() += 1;
    }
    let summary = json!({"roots":rows.len(),"tried":rows.iter().map(|r|r.tried).sum::<usize>(),
        "native":rows.iter().map(|r|r.native).sum::<usize>(),"groups":groups});
    let mut report = json!({"format":1,"review_only":true,"summary":summary,
        "source":hash(data),"reference":hash(&settings.bytes),"phase":overlay.phase,"max_points":settings.limit,
        "mincho":settings.mp,"gothic":settings.gp,"rows":rows});
    if let Some(run) = &settings.search {
        report["format"] = json!(2);
        #[cfg(feature = "terminal-trace")]
        if args.frame_checks {
            report["frame_checks"] = json!(true);
        }
        report["spacing"] = json!(settings.spacing);
        report["balance_prints"] = json!(settings.balance_prints);
        report["fit_count"] = json!(run.fit_count);
        report["print_count"] = json!(run.print_count);
        report["component_proposals"] = json!(run.digest);
        if let Some(n) = settings.graft_count {
            report["graft_count"] = json!(n);
        }
    }
    if let Some(parent) = args.out.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut file = std::io::BufWriter::new(fs::File::create_new(&args.out)?);
    serde_json::to_writer(&mut file, &report)?;
    std::io::Write::flush(&mut file)?;
    println!("{summary}");
    Ok(())
}

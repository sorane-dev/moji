use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::path::{Path, PathBuf};

use clap::Args as ClapArgs;
use kurbo::{BezPath, PathEl, Vec2};
use moji_kage_ai::NaturalnessSummary;
use moji_kage_engine::{GothicParams, GothicRenderOptions, render_gothic_strokes};
use moji_kage_format::doc::{expand_doc_glyph, parse_kage_lossy};
use moji_kage_format::{GlyphStore, MemoryGlyphStore, analyze_expanded_strokes, analyze_kage_doc};
use rayon::prelude::*;
use serde_json::{Value, json};

#[derive(ClapArgs, Debug)]
pub struct Args {
    /// Path to gj-catalog.json to audit (and optionally re-triage with --write-catalog).
    #[arg(long, default_value = "crates/moji-kage-editor/public/gj-catalog.json")]
    pub catalog: PathBuf,
    /// Optional GlyphWiki dump (dump_newest_only.txt) for Human CJK URO calibration baseline.
    #[arg(long)]
    pub glyphwiki_dump: Option<PathBuf>,
    /// Number of Human GlyphWiki CJK URO glyphs to sample when --glyphwiki-dump is provided.
    #[arg(long, default_value_t = 3000)]
    pub human_sample: usize,
    /// Also render each glyph in Gothic and count outline acute reversals / invalid paths.
    #[arg(long)]
    pub check_gothic: bool,
    /// Atomically update gj-catalog.json with quality.naturalness, quality.status, and reviewer_status.
    #[arg(long)]
    pub write_catalog: bool,
    /// Optional path to write JSON summary report (including worst high-IoU glyphs).
    #[arg(long)]
    pub out_json: Option<PathBuf>,
}

#[derive(Default, Clone)]
struct BucketStats {
    total: usize,
    clean: usize,
    p1_only: usize,
    p0_defect: usize,
    interior_uroko: usize,
    split_bar_uroko: usize,
    reversed_strokes: usize,
    illegal_horiz_orn: usize,
    hairpin_or_loop: usize,
    micro_patch: usize,
    buried_patch: usize,
    tiny_line_stub: usize,
    tilted_stem: usize,
    unconnected_vert_top: usize,
    unnecessary_flatten: usize,
    gothic_acute_glyphs: usize,
    gothic_invalid_glyphs: usize,
    nat_score_sum: f64,
}

impl BucketStats {
    fn record(&mut self, s: &NaturalnessSummary, gothic_acute: usize, gothic_invalid: bool) {
        self.total += 1;
        if s.p0_count > 0 {
            self.p0_defect += 1;
        } else if s.p1_count > 0 {
            self.p1_only += 1;
        } else {
            self.clean += 1;
        }
        if s.interior_uroko > 0 {
            self.interior_uroko += 1;
        }
        if s.split_bar_uroko > 0 {
            self.split_bar_uroko += 1;
        }
        if s.reversed_strokes > 0 {
            self.reversed_strokes += 1;
        }
        if s.illegal_horiz_ornaments > 0 {
            self.illegal_horiz_orn += 1;
        }
        if s.hairpin_or_loops > 0 {
            self.hairpin_or_loop += 1;
        }
        if s.micro_patches > 0 {
            self.micro_patch += 1;
        }
        if s.buried_patches > 0 {
            self.buried_patch += 1;
        }
        if s.tiny_line_stubs > 0 {
            self.tiny_line_stub += 1;
        }
        if s.tilted_stems > 0 {
            self.tilted_stem += 1;
        }
        if s.unconnected_vert_tops > 0 {
            self.unconnected_vert_top += 1;
        }
        if s.unnecessary_flatten {
            self.unnecessary_flatten += 1;
        }
        if gothic_acute > 0 {
            self.gothic_acute_glyphs += 1;
        }
        if gothic_invalid {
            self.gothic_invalid_glyphs += 1;
        }
        self.nat_score_sum += f64::from(s.naturalness_score);
    }

    fn to_json(&self) -> Value {
        let denom = self.total.max(1) as f64;
        json!({
            "total": self.total,
            "clean": self.clean,
            "p1_only": self.p1_only,
            "p0_defect": self.p0_defect,
            "p0_rate": self.p0_defect as f64 / denom,
            "interior_uroko_glyphs": self.interior_uroko,
            "split_bar_uroko_glyphs": self.split_bar_uroko,
            "reversed_stroke_glyphs": self.reversed_strokes,
            "illegal_horiz_orn_glyphs": self.illegal_horiz_orn,
            "hairpin_or_loop_glyphs": self.hairpin_or_loop,
            "micro_patch_glyphs": self.micro_patch,
            "buried_patch_glyphs": self.buried_patch,
            "tiny_line_stub_glyphs": self.tiny_line_stub,
            "tilted_stem_glyphs": self.tilted_stem,
            "unconnected_vert_top_glyphs": self.unconnected_vert_top,
            "unnecessary_flatten_glyphs": self.unnecessary_flatten,
            "gothic_acute_glyphs": self.gothic_acute_glyphs,
            "gothic_invalid_glyphs": self.gothic_invalid_glyphs,
            "mean_naturalness_score": self.nat_score_sum / denom,
        })
    }
}

fn check_turn(d: Vec2, acute: &mut usize, prev: &mut Option<Vec2>) {
    let len = d.hypot();
    if len < 1e-4 {
        return;
    }
    let u = d / len;
    if let Some(p) = *prev
        && p.dot(u) < -0.92
    {
        *acute += 1;
    }
    *prev = Some(u);
}

fn count_path_acute_reversals(path: &BezPath) -> usize {
    let mut acute = 0usize;
    let mut cur = kurbo::Point::ZERO;
    let mut start = kurbo::Point::ZERO;
    let mut prev: Option<Vec2> = None;
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                cur = p;
                start = p;
                prev = None;
            }
            PathEl::LineTo(p) => {
                check_turn(p - cur, &mut acute, &mut prev);
                cur = p;
            }
            PathEl::QuadTo(p1, p2) => {
                check_turn(p1 - cur, &mut acute, &mut prev);
                check_turn(p2 - p1, &mut acute, &mut prev);
                cur = p2;
            }
            PathEl::CurveTo(p1, p2, p3) => {
                check_turn(p1 - cur, &mut acute, &mut prev);
                check_turn(p3 - p2, &mut acute, &mut prev);
                cur = p3;
            }
            PathEl::ClosePath => {
                if (cur - start).hypot() > 1e-4 {
                    check_turn(start - cur, &mut acute, &mut prev);
                }
                cur = start;
                prev = None;
            }
        }
    }
    acute
}

fn check_gothic_outline(
    kage: &str,
    store: &dyn GlyphStore,
) -> (usize, bool) {
    let (glyph, _) = parse_kage_lossy(kage);
    let expanded = expand_doc_glyph(&glyph, store, 12);
    let opts = GothicRenderOptions {
        params: GothicParams::default(),
        remove_overlaps: false,
        max_depth: 12,
    };
    match render_gothic_strokes(&expanded.strokes, &opts) {
        Ok(path) => (count_path_acute_reversals(&path), path.elements().is_empty()),
        Err(_) => (0, true),
    }
}

fn load_human_sample(path: &Path, limit: usize) -> Result<(MemoryGlyphStore, Vec<String>), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    let mut store = MemoryGlyphStore::new();
    let mut candidates = Vec::new();
    for line in text.lines() {
        let Some((name, rest)) = line.split_once('|') else {
            continue;
        };
        let Some((_, data)) = rest.split_once('|') else {
            continue;
        };
        let name = name.trim();
        let data = data.trim();
        if name.is_empty() || data.is_empty() || name == "name" || name.starts_with('-') {
            continue;
        }
        store.insert(name, data);
        let b = name.as_bytes();
        if b.len() == 5
            && b[0] == b'u'
            && matches!(b[1], b'4'..=b'9')
            && b[2..].iter().all(|c| c.is_ascii_hexdigit())
        {
            candidates.push(name.to_string());
        }
    }
    candidates.sort();
    // Deterministic stride sampling across CJK URO
    if candidates.len() <= limit || limit == 0 {
        return Ok((store, candidates));
    }
    let step = candidates.len() as f64 / limit as f64;
    let sampled: Vec<String> = (0..limit)
        .map(|i| candidates[((i as f64 * step) as usize).min(candidates.len() - 1)].clone())
        .collect();
    Ok((store, sampled))
}

fn pct(num: usize, den: usize) -> f64 {
    if den == 0 {
        0.0
    } else {
        100.0 * num as f64 / den as f64
    }
}

fn print_comparison_row(label: &str, ai: usize, ai_n: usize, hum: Option<(usize, usize)>) {
    if let Some((h, hn)) = hum {
        let ap = pct(ai, ai_n);
        let hp = pct(h, hn);
        let ratio = if hp > 0.01 {
            format!("{:.1}x", ap / hp)
        } else if ap > 0.0 {
            "inf".to_string()
        } else {
            "-".to_string()
        };
        println!("{label:<24} | {ai:>5} ({ap:>5.1}%) | {h:>5} ({hp:>5.1}%) | {ratio:>6}");
    } else {
        println!("{label:<24} | {ai:>5} ({:>5.1}%)", pct(ai, ai_n));
    }
}

pub fn run(args: Args) -> Result<(), String> {
    let raw = fs::read_to_string(&args.catalog)
        .map_err(|e| format!("read {}: {e}", args.catalog.display()))?;
    let mut doc: Value =
        serde_json::from_str(&raw).map_err(|e| format!("parse {}: {e}", args.catalog.display()))?;

    let mut store = MemoryGlyphStore::new();
    if let Some(deps) = doc.get("dependencies").and_then(Value::as_object) {
        for (k, v) in deps {
            if let Some(s) = v.as_str() {
                store.insert(k, s);
            }
        }
    }

    let items = doc
        .get("items")
        .and_then(Value::as_array)
        .ok_or("catalog missing items array")?;

    let check_gothic = args.check_gothic;
    let results: Vec<(String, String, f64, String, moji_kage_format::NaturalnessReport, usize, bool)> =
        items
            .par_iter()
            .map(|it| {
                let fid = it
                    .get("figure_name")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string();
                let strat = it
                    .get("strategy")
                    .and_then(Value::as_str)
                    .unwrap_or("unknown")
                    .to_string();
                let iou = it
                    .get("quality")
                    .and_then(|q| q.get("iou"))
                    .and_then(Value::as_f64)
                    .unwrap_or(0.0);
                let prev_status = it
                    .get("reviewer_status")
                    .and_then(Value::as_str)
                    .unwrap_or("needs_review")
                    .to_string();
                let kage = it.get("kage").and_then(Value::as_str).unwrap_or("");
                let (glyph, _) = parse_kage_lossy(kage);
                let rep = analyze_kage_doc(&glyph, &store);
                let (g_acute, g_inv) = if check_gothic {
                    check_gothic_outline(kage, &store)
                } else {
                    (0, false)
                };
                (fid, strat, iou, prev_status, rep, g_acute, g_inv)
            })
            .collect();

    let mut ai_stats = BucketStats::default();
    let mut by_strategy: BTreeMap<String, BucketStats> = BTreeMap::new();
    let mut before_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut after_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut gj8108_detail: Option<(String, moji_kage_format::NaturalnessReport, usize, bool)> = None;
    let mut worst_high_iou: Vec<Value> = Vec::new();
    let mut res_by_fid: HashMap<String, (NaturalnessSummary, String)> = HashMap::new();

    for (fid, strat, iou, prev_status, rep, g_acute, g_inv) in &results {
        ai_stats.record(&rep.summary, *g_acute, *g_inv);
        by_strategy
            .entry(strat.clone())
            .or_default()
            .record(&rep.summary, *g_acute, *g_inv);
        *before_counts.entry(prev_status.clone()).or_default() += 1;

        let new_status = if prev_status == "approved" {
            "approved".to_string()
        } else if prev_status == "high_confidence" && rep.summary.p0_count == 0 {
            "high_confidence".to_string()
        } else if iou >= &0.56 {
            "needs_review".to_string()
        } else {
            "abstain".to_string()
        };
        *after_counts.entry(new_status.clone()).or_default() += 1;
        res_by_fid.insert(fid.clone(), (rep.summary.clone(), new_status));

        if fid == "GJ008108" {
            gj8108_detail = Some((prev_status.clone(), rep.clone(), *g_acute, *g_inv));
        }
        if *iou >= 0.85 && rep.summary.p0_count > 0 {
            worst_high_iou.push(json!({
                "figure_name": fid,
                "iou": iou,
                "strategy": strat,
                "p0_count": rep.summary.p0_count,
                "p1_count": rep.summary.p1_count,
                "naturalness_score": rep.summary.naturalness_score,
                "gothic_acute_reversals": g_acute,
                "summary": rep.summary,
            }));
        }
    }
    worst_high_iou.sort_by(|a, b| {
        let pa = a["p0_count"].as_u64().unwrap_or(0);
        let pb = b["p0_count"].as_u64().unwrap_or(0);
        pb.cmp(&pa).then_with(|| {
            let ia = a["iou"].as_f64().unwrap_or(0.0);
            let ib = b["iou"].as_f64().unwrap_or(0.0);
            ib.total_cmp(&ia)
        })
    });
    worst_high_iou.truncate(50);

    let hum_stats = if let Some(dump_path) = &args.glyphwiki_dump {
        let (hstore, hnames) = load_human_sample(dump_path, args.human_sample)?;
        let hres: Vec<(NaturalnessSummary, usize, bool)> = hnames
            .par_iter()
            .filter_map(|name| {
                let raw = hstore.get(name)?;
                let (glyph, _) = parse_kage_lossy(raw);
                let exp = expand_doc_glyph(&glyph, &hstore, 12);
                if exp.strokes.is_empty() {
                    return None;
                }
                let rep = analyze_expanded_strokes(&exp.strokes, glyph.component_count(), false);
                let (g_acute, g_inv) = if check_gothic {
                    check_gothic_outline(raw, &hstore)
                } else {
                    (0, false)
                };
                Some((rep.summary, g_acute, g_inv))
            })
            .collect();
        let mut hs = BucketStats::default();
        for (s, ga, gi) in hres {
            hs.record(&s, ga, gi);
        }
        Some(hs)
    } else {
        None
    };

    let n = ai_stats.total;
    println!("=== KAGE NATURALNESS AUDIT: AI GJ (n={n}) ===");
    if let Some(ref hs) = hum_stats {
        println!(
            "{:<24} | {:>14} | {:>14} | {:>6}",
            "Metric",
            format!("AI GJ (n={n})"),
            format!("Human GW (n={})", hs.total),
            "Ratio"
        );
        println!("{}", "-".repeat(68));
    }
    let hpair = |f: fn(&BucketStats) -> usize| hum_stats.as_ref().map(|h| (f(h), h.total));
    print_comparison_row("CLEAN (p0=0,p1=0)", ai_stats.clean, n, hpair(|h| h.clean));
    print_comparison_row("P1_only", ai_stats.p1_only, n, hpair(|h| h.p1_only));
    print_comparison_row("P0_defect", ai_stats.p0_defect, n, hpair(|h| h.p0_defect));
    print_comparison_row("interior_uroko", ai_stats.interior_uroko, n, hpair(|h| h.interior_uroko));
    print_comparison_row("split_bar_uroko", ai_stats.split_bar_uroko, n, hpair(|h| h.split_bar_uroko));
    print_comparison_row("reversed_strokes", ai_stats.reversed_strokes, n, hpair(|h| h.reversed_strokes));
    print_comparison_row("illegal_horiz_orn", ai_stats.illegal_horiz_orn, n, hpair(|h| h.illegal_horiz_orn));
    print_comparison_row("hairpin_or_loop", ai_stats.hairpin_or_loop, n, hpair(|h| h.hairpin_or_loop));
    print_comparison_row("micro_patch", ai_stats.micro_patch, n, hpair(|h| h.micro_patch));
    print_comparison_row("buried_patch", ai_stats.buried_patch, n, hpair(|h| h.buried_patch));
    print_comparison_row("tiny_line_stub", ai_stats.tiny_line_stub, n, hpair(|h| h.tiny_line_stub));
    print_comparison_row("tilted_stem", ai_stats.tilted_stem, n, hpair(|h| h.tilted_stem));
    print_comparison_row("unconnected_vert_top", ai_stats.unconnected_vert_top, n, hpair(|h| h.unconnected_vert_top));
    print_comparison_row("unnecessary_flatten", ai_stats.unnecessary_flatten, n, hpair(|h| h.unnecessary_flatten));
    if check_gothic {
        print_comparison_row("gothic_acute_glyphs", ai_stats.gothic_acute_glyphs, n, hpair(|h| h.gothic_acute_glyphs));
        print_comparison_row("gothic_invalid_glyphs", ai_stats.gothic_invalid_glyphs, n, hpair(|h| h.gothic_invalid_glyphs));
    }
    println!(
        "Mean naturalness_score: AI={:.3}{}",
        ai_stats.nat_score_sum / n.max(1) as f64,
        hum_stats
            .as_ref()
            .map(|h| format!(", Human={:.3}", h.nat_score_sum / h.total.max(1) as f64))
            .unwrap_or_default()
    );

    println!("\n=== BY STRATEGY ===");
    for (st, bs) in &by_strategy {
        println!(
            "  {st:<20} n={:>4} | clean={:>5.1}% | p0={:>5.1}% | uroko={:>4.1}% | patch={:>4.1}% | rev={:>4.1}%",
            bs.total,
            pct(bs.clean, bs.total),
            pct(bs.p0_defect, bs.total),
            pct(bs.interior_uroko, bs.total),
            pct(bs.buried_patch, bs.total),
            pct(bs.reversed_strokes, bs.total),
        );
    }

    println!("\n=== TRIAGE STATUS BEFORE -> AFTER ===");
    println!("  before: {before_counts:?}");
    println!("  after : {after_counts:?}");

    if let Some((prev, rep, ga, gi)) = gj8108_detail {
        println!(
            "\n=== GJ008108 DETAIL (prev_status={prev}, p0={}, p1={}, score={:.3}, gothic_acute={ga}, gothic_inv={gi}) ===",
            rep.summary.p0_count, rep.summary.p1_count, rep.summary.naturalness_score
        );
        for d in &rep.defects {
            println!("  [{:?}] {}: {}", d.severity, d.kind.as_str(), d.detail);
        }
    }

    if args.write_catalog {
        if let Some(items_mut) = doc.get_mut("items").and_then(Value::as_array_mut) {
            for it in items_mut.iter_mut() {
                let Some(fid) = it.get("figure_name").and_then(Value::as_str) else {
                    continue;
                };
                let Some((summary, new_status)) = res_by_fid.get(fid) else {
                    continue;
                };
                if let Some(q) = it.get_mut("quality").and_then(Value::as_object_mut) {
                    q.insert(
                        "naturalness".to_string(),
                        serde_json::to_value(summary).map_err(|e| e.to_string())?,
                    );
                    let q_status = match new_status.as_str() {
                        "high_confidence" | "approved" => "HighConfidence",
                        "abstain" => "Abstain",
                        _ => "NeedsReview",
                    };
                    q.insert("status".to_string(), Value::String(q_status.to_string()));
                }
                if let Some(obj) = it.as_object_mut() {
                    obj.insert(
                        "reviewer_status".to_string(),
                        Value::String(new_status.clone()),
                    );
                }
            }
        }
        let tmp_path = args.catalog.with_extension("json.tmp");
        let serialized = serde_json::to_string(&doc).map_err(|e| e.to_string())?;
        fs::write(&tmp_path, serialized)
            .map_err(|e| format!("write {}: {e}", tmp_path.display()))?;
        fs::rename(&tmp_path, &args.catalog)
            .map_err(|e| format!("rename {}: {e}", args.catalog.display()))?;
        println!("\nUpdated catalog atomically: {}", args.catalog.display());
    }

    if let Some(out_json) = &args.out_json {
        let report = json!({
            "catalog": args.catalog,
            "ai_gj": ai_stats.to_json(),
            "human_gw": hum_stats.as_ref().map(BucketStats::to_json),
            "by_strategy": by_strategy.iter().map(|(k, v)| (k.clone(), v.to_json())).collect::<BTreeMap<_, _>>(),
            "triage_before": before_counts,
            "triage_after": after_counts,
            "worst_high_iou": worst_high_iou,
        });
        let text = serde_json::to_string_pretty(&report).map_err(|e| e.to_string())?;
        fs::write(out_json, text).map_err(|e| format!("write {}: {e}", out_json.display()))?;
        println!("Wrote JSON report: {}", out_json.display());
    }

    Ok(())
}

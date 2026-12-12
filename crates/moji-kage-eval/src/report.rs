use std::collections::HashMap;
use std::fmt::Write as _;
use std::fs;
use std::path::Path;

use moji_kage_engine::{MinchoParams, RenderOptions, render_strokes};

use crate::EvalError;
use crate::corpus::{Corpus, CorpusEntry};
use crate::metrics::{AggregateSummary, EvalReport, GlyphEval};
use crate::raster::{ContactSheetRow, rasterize_kage_path, render_contact_sheet, write_png_rgba};

/// Write `metrics.json`, `contact_sheet.png`, and `report.html` into `out_dir`.
pub fn write_eval_outputs(
    out_dir: &Path,
    corpus: &Corpus,
    report: &EvalReport,
    params: &MinchoParams,
    remove_overlaps: bool,
    title: &str,
) -> Result<(), EvalError> {
    fs::create_dir_all(out_dir)?;

    // 1. Write metrics.json
    let metrics_json = serde_json::to_string_pretty(report)?;
    fs::write(out_dir.join("metrics.json"), metrics_json)?;

    // 2. Build contact sheet rows: specimens + worst 12 + best 6
    let entry_map: HashMap<&str, &CorpusEntry> =
        corpus.entries.iter().map(|e| (e.id.as_str(), e)).collect();

    let mut sorted_by_iou: Vec<&GlyphEval> = report
        .items
        .iter()
        .filter(|g| g.split != "specimen")
        .collect();
    sorted_by_iou.sort_by(|a, b| a.iou.total_cmp(&b.iou));

    let mut selected_evals: Vec<&GlyphEval> = report
        .items
        .iter()
        .filter(|g| g.split == "specimen")
        .take(10)
        .collect();
    selected_evals.extend(sorted_by_iou.iter().take(10).copied());
    selected_evals.extend(sorted_by_iou.iter().rev().take(6).copied());

    let opts = RenderOptions {
        params: params.clone(),
        max_depth: 12,
        remove_overlaps,
    };

    type SheetBuffer = (String, Vec<u8>, Vec<u8>, Vec<u8>, Vec<u8>);
    let mut rendered_buffers: Vec<SheetBuffer> = Vec::with_capacity(selected_evals.len());
    for g in &selected_evals {
        let Some(entry) = entry_map.get(g.id.as_str()) else {
            continue;
        };
        let path = render_strokes(&entry.strokes, &opts).unwrap_or_default();
        let g128 = rasterize_kage_path(&path, 128);
        let g24 = rasterize_kage_path(&path, 24);
        let label = format!(
            "{}\nIOU={:.3} CH={:.2}\n{}",
            g.id,
            g.iou,
            g.chamfer_px,
            g.gap_cause.as_str()
        );
        rendered_buffers.push((
            label,
            g128,
            entry.ref_128.clone(),
            g24,
            entry.ref_24.clone(),
        ));
    }

    let sheet_rows: Vec<ContactSheetRow<'_>> = rendered_buffers
        .iter()
        .map(|(label, g128, r128, g24, r24)| ContactSheetRow {
            label,
            gen_128: g128,
            ref_128: r128,
            gen_24: g24,
            ref_24: r24,
        })
        .collect();

    let (w, h, rgba) = render_contact_sheet(&sheet_rows, title);
    write_png_rgba(&out_dir.join("contact_sheet.png"), w, h, &rgba)?;

    // 3. Write concise self-contained report.html
    let mut html = String::new();
    let _ = writeln!(
        html,
        r#"<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>{title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 24px; color: #1a1a1a; background: #fafafa; }}
table {{ border-collapse: collapse; margin: 12px 0 24px; background: #fff; }}
th, td {{ border: 1px solid #ddd; padding: 6px 10px; text-align: right; font-size: 13px; }}
th:first-child, td:first-child {{ text-align: left; }}
img {{ max-width: 100%; border: 1px solid #ccc; background: #fff; }}
</style></head><body><h1>{title}</h1>"#
    );

    let push_summary_row = |buf: &mut String, name: &str, s: &AggregateSummary| {
        let _ = writeln!(
            buf,
            "<tr><td>{}</td><td>{}</td><td>{:.4}</td><td>{:.4}</td><td>{:.4}</td><td>{:.3}</td><td>{:.3}</td><td>{:.4}</td><td>{:+.4}</td><td>{:.3}</td></tr>",
            name,
            s.count,
            s.mean_iou,
            s.median_iou,
            s.p10_iou,
            s.mean_chamfer_px,
            s.mean_hausdorff95_px,
            s.mean_ssim,
            s.mean_ink_diff,
            s.mean_counter_preservation
        );
    };

    html.push_str("<h2>Summary</h2><table><tr><th>Split</th><th>N</th><th>Mean IoU</th><th>Med IoU</th><th>P10 IoU</th><th>Chamfer px</th><th>H95 px</th><th>SSIM</th><th>Ink Diff</th><th>Counter</th></tr>");
    push_summary_row(&mut html, "Overall", &report.overall);
    push_summary_row(&mut html, "IPAmj Tuning", &report.ipamj_tuning);
    push_summary_row(&mut html, "IPAmj Holdout", &report.ipamj_holdout);
    push_summary_row(&mut html, "acgjm Tuning", &report.acgjm_tuning);
    push_summary_row(&mut html, "acgjm Holdout", &report.acgjm_holdout);
    push_summary_row(&mut html, "Specimens", &report.specimens);
    html.push_str("</table>");

    html.push_str("<h2>By Stroke Feature Bucket</h2><table><tr><th>Bucket</th><th>N</th><th>Mean IoU</th><th>Med IoU</th><th>P10 IoU</th><th>Chamfer px</th><th>H95 px</th><th>SSIM</th><th>Ink Diff</th><th>Counter</th></tr>");
    for (k, v) in &report.by_bucket {
        push_summary_row(&mut html, k, v);
    }
    html.push_str("</table>");

    let _ = writeln!(
        html,
        "<p>IVS Pair Discrimination Rate: <strong>{:.1}%</strong> ({} pairs)</p>",
        report.ivs_preservation_rate * 100.0,
        report.ivs_pairs.len()
    );
    html.push_str("<h2>Visual Contact Sheet</h2><img src=\"contact_sheet.png\" alt=\"Contact Sheet\"></body></html>");
    fs::write(out_dir.join("report.html"), html)?;

    Ok(())
}

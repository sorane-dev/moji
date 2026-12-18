use std::fmt::Write;

use kurbo::BezPath;
use moji_kage_engine::to_svg_path;

use crate::intrinsic::IntrinsicReport;

fn escape_xml(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&#39;"),
            _ => out.push(ch),
        }
    }
    out
}

pub fn render_intrinsic_specimen_svg(
    report: &IntrinsicReport,
    samples: &[(String, BezPath)],
) -> String {
    let cols = 8usize;
    let cell = 112usize;
    let pad = 20usize;
    let header_h = 250usize;
    let shown = samples.len().min(48);
    let rows = shown.div_ceil(cols).max(1);
    let width = pad * 2 + cols * cell;
    let height = header_h + rows * cell + pad;

    let mut svg = format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" style="background:#f8fafc;font-family:system-ui,-apple-system,sans-serif">"##
    );

    let _ = write!(
        svg,
        r##"<rect x="0" y="0" width="{width}" height="{height}" fill="#f8fafc"/><text x="{pad}" y="30" font-size="18" font-weight="700" fill="#0f172a">Bunsen Intrinsic Quality Proof — mode={} style={} targets={} overall={:.2}</text>"##,
        escape_xml(&report.mode),
        escape_xml(&report.style),
        report.target_count,
        report.overall_score
    );

    for (i, ax) in report.axes.iter().enumerate() {
        let y = 58 + i * 26;
        let bar_x = 300usize;
        let bar_max = 360usize;
        let (bar_w, label, fill) = match ax.score {
            Some(s) => {
                let w = ((s.clamp(0.0, 100.0) / 100.0) * bar_max as f64).round() as usize;
                let color = if s >= 85.0 {
                    "#16a34a"
                } else if s >= 70.0 {
                    "#ca8a04"
                } else {
                    "#dc2626"
                };
                (w, format!("{s:.2}"), color)
            }
            None => (0, "N/A".to_string(), "#94a3b8"),
        };
        let _ = write!(
            svg,
            r##"<text x="{pad}" y="{}" font-size="12" font-weight="600" fill="#1e293b">{}</text><rect x="{bar_x}" y="{}" width="{bar_max}" height="14" rx="3" fill="#e2e8f0"/><rect x="{bar_x}" y="{}" width="{bar_w}" height="14" rx="3" fill="{fill}"/><text x="{}" y="{}" font-size="11" fill="#334155">{} — {}</text>"##,
            y + 11,
            escape_xml(&ax.name),
            y,
            y,
            bar_x + bar_max + 10,
            y + 11,
            escape_xml(&label),
            escape_xml(&ax.summary)
        );
    }

    for (idx, (lbl, path)) in samples.iter().take(shown).enumerate() {
        let col = idx % cols;
        let row = idx / cols;
        let x = pad + col * cell;
        let y = header_h + row * cell;
        let scale = 84.0 / 200.0;
        let gx = x as f64 + 14.0;
        let gy = y as f64 + 8.0;
        let d = to_svg_path(path);
        let _ = write!(
            svg,
            r##"<rect x="{x}" y="{y}" width="{}" height="{}" rx="6" fill="#ffffff" stroke="#cbd5e1"/><g transform="translate({gx:.1},{gy:.1}) scale({scale:.4})"><path d="{d}" fill="#0f172a"/></g><text x="{}" y="{}" font-size="10" text-anchor="middle" fill="#475569">{}</text>"##,
            cell - 6,
            cell - 6,
            x + (cell - 6) / 2,
            y + cell - 12,
            escape_xml(lbl)
        );
    }

    svg.push_str("</svg>");
    svg
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::intrinsic::{AxisScore, IntrinsicReport};
    use kurbo::{Rect, Shape};

    #[test]
    fn renders_svg_with_all_seven_axes_and_samples() {
        let report = IntrinsicReport {
            schema_version: 1,
            mode: "kage".into(),
            style: "mincho".into(),
            target_count: 1,
            overall_score: 91.5,
            axes: vec![
                "Structure Integrity",
                "Aperture & Micro-Legibility",
                "Typographic Color Balance",
                "Family & Component Consistency",
                "Typesetting, Yakumono, Latin & IVS",
                "Outline & Engineering Hygiene",
                "KAGE Craftsmanship",
            ]
            .into_iter()
            .enumerate()
            .map(|(i, name)| AxisScore {
                id: format!("ax{i}"),
                name: name.to_string(),
                score: Some(90.0),
                summary: "ok".to_string(),
                metrics: serde_json::json!({}),
            })
            .collect(),
            font_tables: None,
            worst_glyphs: Vec::new(),
        };
        let path = Rect::new(20.0, 20.0, 180.0, 180.0).to_path(0.1);
        let svg = render_intrinsic_specimen_svg(&report, &[("u53e3 口".into(), path)]);
        assert!(svg.starts_with("<svg "));
        assert!(svg.ends_with("</svg>"));
        for ax in &report.axes {
            assert!(svg.contains(&escape_xml(&ax.name)));
        }
        assert!(svg.contains("u53e3 口"));
    }
}

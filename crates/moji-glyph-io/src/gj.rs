use std::fs::File;
use std::io::{BufReader, Read, Write};
use std::path::Path;

use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use ttf_parser::Face;
use zip::ZipArchive;

use crate::error::GlyphIoError;
use crate::font::{FontAlignMode, extract_font_glyph_by_codepoint_opts};
use crate::glyphwiki::GlyphWikiDataset;
use crate::target::ScriptHint;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GjCodeEntry {
    pub figure_name: String,
    pub provisional_codepoint: u32,
    pub provisional_codepoint_hex: String,
    pub repertoire_pdf_page: u32,
    pub encoding_pdf_page: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum GjGlyphStatus {
    DefinedInGlyphWiki,
    MissingInGlyphWiki,
    BrokenOrEmptyTarget,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GjAuditEntry {
    pub figure_name: String,
    pub glyphwiki_name: String,
    pub provisional_codepoint: u32,
    pub provisional_codepoint_hex: String,
    pub repertoire_pdf_page: u32,
    pub encoding_pdf_page: u32,
    pub status: GjGlyphStatus,
    pub script_hint: ScriptHint,
    pub curve_ratio: f32,
    pub contour_count: usize,
    pub ink_ratio: f32,
    pub existing_kage: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GjAuditReport {
    pub total_gj: usize,
    pub defined_in_glyphwiki: usize,
    pub missing_in_glyphwiki: usize,
    pub broken_or_empty_target: usize,
    pub missing_kanji_count: usize,
    pub missing_kana_count: usize,
    pub missing_entries: Vec<GjAuditEntry>,
}

pub fn load_gj_codes_csv(path: &Path) -> Result<Vec<GjCodeEntry>, GlyphIoError> {
    let mut reader =
        csv::Reader::from_path(path).map_err(|e| GlyphIoError::Format(e.to_string()))?;
    let mut out = Vec::new();
    for rec_res in reader.records() {
        let rec = rec_res.map_err(|e| GlyphIoError::Format(e.to_string()))?;
        if rec.len() < 4 {
            continue;
        }
        let figure_name = rec[0].trim().to_string();
        let cp_hex = rec[1].trim().to_string();
        let cp_str = cp_hex.strip_prefix("U+").unwrap_or(&cp_hex);
        let provisional_codepoint = u32::from_str_radix(cp_str, 16)
            .map_err(|e| GlyphIoError::Format(format!("bad codepoint {cp_hex}: {e}")))?;
        let repertoire_pdf_page = rec[2].trim().parse::<u32>().unwrap_or(0);
        let encoding_pdf_page = rec[3].trim().parse::<u32>().unwrap_or(0);
        out.push(GjCodeEntry {
            figure_name,
            provisional_codepoint,
            provisional_codepoint_hex: cp_hex,
            repertoire_pdf_page,
            encoding_pdf_page,
        });
    }
    Ok(out)
}

pub fn extract_acgjm_ttf_from_zip(zip_path: &Path) -> Result<Vec<u8>, GlyphIoError> {
    let file = File::open(zip_path)?;
    let mut archive =
        ZipArchive::new(BufReader::new(file)).map_err(|e| GlyphIoError::Format(e.to_string()))?;
    for i in 0..archive.len() {
        let mut entry = archive
            .by_index(i)
            .map_err(|e| GlyphIoError::Format(e.to_string()))?;
        let name = entry
            .name()
            .map_err(|e| GlyphIoError::Format(e.to_string()))?;
        if name.ends_with("acgjm.ttf") {
            let mut buf = Vec::with_capacity(entry.size() as usize);
            entry.read_to_end(&mut buf)?;
            return Ok(buf);
        }
    }
    Err(GlyphIoError::Format("acgjm.ttf not found in zip".into()))
}

pub fn gj_to_glyphwiki_name(figure_name: &str) -> String {
    if let Some(num) = figure_name.strip_prefix("GJ") {
        format!("jgj-{num}")
    } else {
        format!("j{}", figure_name.to_lowercase())
    }
}

pub fn audit_missing_gj(
    gj_codes: &[GjCodeEntry],
    gw: &GlyphWikiDataset,
    acgjm_ttf_bytes: &[u8],
) -> Result<GjAuditReport, GlyphIoError> {
    // Validate font parses cleanly up front.
    let _face =
        Face::parse(acgjm_ttf_bytes, 0).map_err(|e| GlyphIoError::FontParse(e.to_string()))?;

    let audited: Vec<GjAuditEntry> = gj_codes
        .par_iter()
        .map(|gj| {
            let gw_name = gj_to_glyphwiki_name(&gj.figure_name);
            let existing = gw.lookup(&gw_name);
            let status = match existing {
                None => GjGlyphStatus::MissingInGlyphWiki,
                Some(_) if gw.resolves_non_empty(&gw_name) => GjGlyphStatus::DefinedInGlyphWiki,
                Some(_) => GjGlyphStatus::BrokenOrEmptyTarget,
            };

            let (script_hint, curve_ratio, contour_count, ink_ratio) =
                if status != GjGlyphStatus::DefinedInGlyphWiki {
                    match extract_font_glyph_by_codepoint_opts(
                        &gj.figure_name,
                        acgjm_ttf_bytes,
                        gj.provisional_codepoint,
                        FontAlignMode::EmBox,
                        None,
                        false,
                    ) {
                        Ok(target) => (
                            target.script_hint,
                            target.curve_ratio,
                            target.contour_count,
                            target.features_128.ink_ratio,
                        ),
                        Err(_) => (ScriptHint::Unknown, 0.0, 0, 0.0),
                    }
                } else {
                    (ScriptHint::Kanji, 0.0, 0, 0.0)
                };

            GjAuditEntry {
                figure_name: gj.figure_name.clone(),
                glyphwiki_name: gw_name,
                provisional_codepoint: gj.provisional_codepoint,
                provisional_codepoint_hex: gj.provisional_codepoint_hex.clone(),
                repertoire_pdf_page: gj.repertoire_pdf_page,
                encoding_pdf_page: gj.encoding_pdf_page,
                status,
                script_hint,
                curve_ratio,
                contour_count,
                ink_ratio,
                existing_kage: existing.map(|s| s.to_string()),
            }
        })
        .collect();

    let mut defined_in_glyphwiki = 0usize;
    let mut missing_in_glyphwiki = 0usize;
    let mut broken_or_empty_target = 0usize;
    let mut missing_kanji_count = 0usize;
    let mut missing_kana_count = 0usize;
    let mut missing_entries = Vec::new();

    for entry in audited {
        match entry.status {
            GjGlyphStatus::DefinedInGlyphWiki => defined_in_glyphwiki += 1,
            GjGlyphStatus::MissingInGlyphWiki => {
                missing_in_glyphwiki += 1;
                if entry.script_hint == ScriptHint::Kana {
                    missing_kana_count += 1;
                } else {
                    missing_kanji_count += 1;
                }
                missing_entries.push(entry);
            }
            GjGlyphStatus::BrokenOrEmptyTarget => {
                broken_or_empty_target += 1;
                if entry.script_hint == ScriptHint::Kana {
                    missing_kana_count += 1;
                } else {
                    missing_kanji_count += 1;
                }
                missing_entries.push(entry);
            }
        }
    }

    Ok(GjAuditReport {
        total_gj: gj_codes.len(),
        defined_in_glyphwiki,
        missing_in_glyphwiki,
        broken_or_empty_target,
        missing_kanji_count,
        missing_kana_count,
        missing_entries,
    })
}

pub fn write_audit_outputs(report: &GjAuditReport, out_dir: &Path) -> Result<(), GlyphIoError> {
    std::fs::create_dir_all(out_dir)?;
    let csv_path = out_dir.join("missing-gj.csv");
    let mut wtr =
        csv::Writer::from_path(&csv_path).map_err(|e| GlyphIoError::Format(e.to_string()))?;
    wtr.write_record([
        "figure_name",
        "glyphwiki_name",
        "provisional_codepoint_hex",
        "repertoire_pdf_page",
        "encoding_pdf_page",
        "status",
        "script_hint",
        "curve_ratio",
        "contour_count",
        "ink_ratio",
    ])
    .map_err(|e| GlyphIoError::Format(e.to_string()))?;
    for e in &report.missing_entries {
        wtr.write_record([
            &e.figure_name,
            &e.glyphwiki_name,
            &e.provisional_codepoint_hex,
            &e.repertoire_pdf_page.to_string(),
            &e.encoding_pdf_page.to_string(),
            &format!("{:?}", e.status),
            e.script_hint.as_str(),
            &format!("{:.3}", e.curve_ratio),
            &e.contour_count.to_string(),
            &format!("{:.4}", e.ink_ratio),
        ])
        .map_err(|err| GlyphIoError::Format(err.to_string()))?;
    }
    wtr.flush()
        .map_err(|e| GlyphIoError::Format(e.to_string()))?;

    let jsonl_path = out_dir.join("missing-gj.jsonl");
    let mut f = File::create(jsonl_path)?;
    for e in &report.missing_entries {
        let line = serde_json::to_string(e).map_err(|err| GlyphIoError::Format(err.to_string()))?;
        writeln!(f, "{line}")?;
    }

    Ok(())
}

pub fn load_missing_gj_jsonl(path: &Path) -> Result<Vec<GjAuditEntry>, GlyphIoError> {
    let raw = std::fs::read_to_string(path)?;
    let mut out = Vec::new();
    for line in raw.lines() {
        let t = line.trim();
        if t.is_empty() {
            continue;
        }
        let item: GjAuditEntry =
            serde_json::from_str(t).map_err(|e| GlyphIoError::Format(e.to_string()))?;
        out.push(item);
    }
    Ok(out)
}

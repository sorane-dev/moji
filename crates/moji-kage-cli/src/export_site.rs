use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};

use moji_kage_eval::RefFont;
use moji_kage_eval::raster::{rasterize_kage_path, write_png_gray4};
use moji_kage_format::{GlyphStore, expand_glyph, load_dump_with_history};
use rayon::prelude::*;
use serde::Serialize;
use skrifa::GlyphId;

use crate::serve::{
    DirectRefItem, IndexedRow, MetaPayload, RenderStyleOptions, VIEWER_HTML, build_meta_payload,
    collect_direct_refs, collect_nested_refs, load_results_tsv,
};

pub struct ExportSiteArgs {
    pub audit_dir: PathBuf,
    pub dump: PathBuf,
    pub ipamj: Option<PathBuf>,
    pub acgjm: Option<PathBuf>,
    pub ref_font: Option<PathBuf>,
    pub ai_catalog: Option<PathBuf>,
    pub overlay_kage: Option<PathBuf>,
    pub parts_config: Option<PathBuf>,
    pub parts_profile: Option<String>,
    pub render_opts: RenderStyleOptions,
    pub out_dir: PathBuf,
    pub data_subdir: String,
    pub tile_size: u32,
    pub pairs_per_sheet: usize,
    pub detail_shard_size: usize,
    pub data_only: bool,
    pub preset_name: String,
    pub dump_note: Option<String>,
}

#[derive(Serialize)]
struct StaticDicts {
    match_kinds: Vec<String>,
    blocks: Vec<String>,
    causes: Vec<String>,
}

#[derive(Serialize)]
struct StaticSpriteConfig {
    tile_size: u32,
    pairs_per_sheet: usize,
    cols: usize,
    rows: usize,
    detail_shard_size: usize,
}

#[derive(Serialize)]
struct StaticBuildInfo {
    preset: String,
    tile_size: u32,
    dump_note: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    ai_catalog_note: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    overlay_kage_note: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    parts_profile_note: Option<String>,
}

#[derive(Serialize)]
struct StaticMetaPayload {
    #[serde(flatten)]
    base: MetaPayload,
    dicts: StaticDicts,
    sprite: StaticSpriteConfig,
    build_info: StaticBuildInfo,
}

#[derive(Serialize)]
struct DetailEntry {
    soft_iou: f64,
    best_dx_kage: f64,
    best_dy_kage: f64,
    best_scale: f64,
    hausdorff95_px: f64,
    ssim: f64,
    ink_gen: f64,
    ink_ref: f64,
    centroid_dx: f64,
    centroid_dy: f64,
    bbox_dw: f64,
    bbox_dh: f64,
    gen_bbox: [f64; 4],
    ref_bbox: [f64; 4],
    counters_gen_128: u16,
    counters_ref_128: u16,
    counters_gen_24: u16,
    counters_ref_24: u16,
    ref_count: u16,
    expanded_stroke_count: usize,
    missing_refs: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    review_iou: Option<f64>,
    raw_kage: Option<String>,
    direct_refs: Vec<DirectRefItem>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    nested_refs: BTreeMap<String, String>,
}

#[inline]
fn round4(v: f64) -> f64 {
    if v.is_finite() {
        (v * 10_000.0).round() / 10_000.0
    } else {
        0.0
    }
}

#[inline]
fn round3(v: f64) -> f64 {
    if v.is_finite() {
        (v * 1_000.0).round() / 1_000.0
    } else {
        0.0
    }
}

#[inline]
fn round2(v: f64) -> f64 {
    if v.is_finite() {
        (v * 100.0).round() / 100.0
    } else {
        0.0
    }
}

pub(crate) fn encode_row_flags(r: &IndexedRow) -> u16 {
    let mut flags = 0u16;
    if r.is_ivs {
        flags |= 1 << 0;
    }
    if r.truncated_depth {
        flags |= 1 << 1;
    }
    if r.used_99_stretch {
        flags |= 1 << 2;
    }
    if r.used_99_opt_stretch {
        flags |= 1 << 3;
    }
    if r.used_box_transform {
        flags |= 1 << 4;
    }
    if r.has_quad {
        flags |= 1 << 5;
    }
    if r.has_bend_otsu {
        flags |= 1 << 6;
    }
    if r.has_cubic {
        flags |= 1 << 7;
    }
    if r.has_vert_sweep {
        flags |= 1 << 8;
    }
    if r.has_oob_coords {
        flags |= 1 << 9;
    }
    flags
}

pub(crate) fn format_index_row(
    r: &IndexedRow,
    mk_idx: usize,
    blk_idx: usize,
    cause_idx: usize,
) -> String {
    let flags = encode_row_flags(r);
    let ref_diff = if r.ref_name == r.kage_name {
        ""
    } else {
        r.ref_name.as_str()
    };
    format!(
        "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:.4}\t{:.4}\t{:.3}\t{:+.5}\t{:.4}\t{}\t{}\t{}\t{:.3}",
        r.source_id,
        r.gid,
        ref_diff,
        r.kage_name,
        mk_idx,
        r.cp,
        blk_idx,
        flags,
        r.ref_advance_width,
        r.stroke_count,
        r.missing_ref_count,
        r.iou,
        r.aligned_iou,
        r.chamfer_px,
        r.ink_diff,
        r.counter_preservation,
        cause_idx,
        r.naturalness_p0,
        r.naturalness_p1,
        r.naturalness_score,
    )
}

fn clean_stale_files(
    dir: &Path,
    prefix: &str,
    ext: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    if !dir.exists() {
        return Ok(());
    }
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let p = entry.path();
        if p.is_file()
            && let Some(name) = p.file_name().and_then(|s| s.to_str())
            && name.starts_with(prefix)
            && p.extension().and_then(|e| e.to_str()) == Some(ext)
        {
            fs::remove_file(p)?;
        }
    }
    Ok(())
}

fn blit_ink_as_luminance(
    sheet: &mut [u8],
    sheet_w: usize,
    x0: usize,
    y0: usize,
    tile_size: usize,
    ink_mask: &[u8],
) {
    for py in 0..tile_size {
        let src_off = py * tile_size;
        let dst_off = (y0 + py) * sheet_w + x0;
        for px in 0..tile_size {
            let ink = ink_mask[src_off + px];
            if ink > 0 {
                sheet[dst_off + px] = 255 - ink;
            }
        }
    }
}

fn collect_file_stats(
    dir: &Path,
    file_count: &mut usize,
    total_bytes: &mut u64,
    largest_name: &mut String,
    largest_bytes: &mut u64,
) -> Result<(), Box<dyn std::error::Error>> {
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let p = entry.path();
        if p.is_dir() {
            collect_file_stats(&p, file_count, total_bytes, largest_name, largest_bytes)?;
        } else if p.is_file() {
            let len = entry.metadata()?.len();
            *file_count += 1;
            *total_bytes += len;
            if len > *largest_bytes {
                *largest_bytes = len;
                *largest_name = p.display().to_string();
            }
        }
    }
    Ok(())
}

pub fn run_export_site(args: ExportSiteArgs) -> Result<(), Box<dyn std::error::Error>> {
    const CF_MAX_FILES: usize = 20_000;
    const CF_MAX_FILE_BYTES: u64 = 25 * 1024 * 1024;
    const SHEET_COLS: usize = 4;

    if !(24..=256).contains(&args.tile_size) {
        return Err("--tile-size must be between 24 and 256".into());
    }
    if args.pairs_per_sheet == 0 || !args.pairs_per_sheet.is_multiple_of(SHEET_COLS) {
        return Err("--pairs-per-sheet must be a positive multiple of 4".into());
    }
    if args.detail_shard_size == 0 {
        return Err("--detail-shard-size must be positive".into());
    }

    let tsv_path = args.audit_dir.join("results.tsv");
    let mut rows = load_results_tsv(&tsv_path)?;
    if rows.is_empty() {
        return Err(format!("no rows loaded from {}", tsv_path.display()).into());
    }

    rows.sort_by(|a, b| {
        a.iou
            .total_cmp(&b.iou)
            .then_with(|| a.source_id.cmp(&b.source_id))
            .then_with(|| a.gid.cmp(&b.gid))
    });

    let mut store = load_dump_with_history(&args.dump)?;
    let overlay = args
        .ai_catalog
        .as_ref()
        .map(|p| crate::ai_catalog::overlay_ai_catalog(&mut store, p))
        .transpose()?;
    let overlay_kage_note = if let Some(ref ov_path) = args.overlay_kage {
        let rep = crate::kage_overlay::load_kage_overlay(&mut store, ov_path)?;
        println!(
            "Loaded custom KAGE overlay {}: applied={}, skipped_upstream_changed={}",
            ov_path.display(),
            rep.applied,
            rep.skipped_upstream_changed
        );
        let label = ov_path
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("overlay");
        Some(format!("kage-patches:{} ({})", rep.applied, label))
    } else {
        None
    };
    let ai_catalog_note = overlay.as_ref().map(|ov| match &ov.phase {
        Some(phase) => format!("ai-gj:{} ({})", ov.applied_count, phase),
        None => format!("ai-gj:{}", ov.applied_count),
    });
    let prepared_profile = crate::parts_profile::prepare_active_profile(
        &mut store,
        &args.dump,
        args.parts_config.as_deref(),
        args.parts_profile.as_deref(),
        false,
    )?;
    let parts_profile_note = prepared_profile.as_ref().map(|p| {
        format!(
            "parts-profile:{} ({} rules)",
            p.profile.name,
            p.profile.rules.len()
        )
    });
    let active_profile = prepared_profile.as_ref().map(|p| &p.profile);
    let ipamj = args
        .ipamj
        .as_ref()
        .map(|p| RefFont::load(p, "IPAmj"))
        .transpose()?;
    let acgjm = args
        .acgjm
        .as_ref()
        .map(|p| RefFont::load(p, "acgjm"))
        .transpose()?;
    let ref_font = args
        .ref_font
        .as_ref()
        .map(|p| RefFont::load(p, "NotoSansCJKjp"))
        .transpose()?;

    let mut mk_set = BTreeSet::new();
    let mut blk_set = BTreeSet::new();
    let mut cause_set = BTreeSet::new();
    for r in &rows {
        mk_set.insert(r.match_kind.clone());
        blk_set.insert(r.unicode_block.clone());
        cause_set.insert(r.gap_cause.clone());
    }
    let match_kinds: Vec<String> = mk_set.into_iter().collect();
    let blocks_dict: Vec<String> = blk_set.into_iter().collect();
    let causes_dict: Vec<String> = cause_set.into_iter().collect();

    let mk_map: HashMap<&str, usize> = match_kinds
        .iter()
        .enumerate()
        .map(|(i, s)| (s.as_str(), i))
        .collect();
    let blk_map: HashMap<&str, usize> = blocks_dict
        .iter()
        .enumerate()
        .map(|(i, s)| (s.as_str(), i))
        .collect();
    let cause_map: HashMap<&str, usize> = causes_dict
        .iter()
        .enumerate()
        .map(|(i, s)| (s.as_str(), i))
        .collect();

    let data_dir = args.out_dir.join(&args.data_subdir);
    let sheets_dir = data_dir.join("sheets");
    let details_dir = data_dir.join("details");
    fs::create_dir_all(&sheets_dir)?;
    fs::create_dir_all(&details_dir)?;
    clean_stale_files(&sheets_dir, "s", "png")?;
    clean_stale_files(&details_dir, "d", "json")?;

    if !args.data_only {
        fs::create_dir_all(&args.out_dir)?;
        fs::write(args.out_dir.join("index.html"), VIEWER_HTML)?;
    }

    let style_str = args.render_opts.style_str();
    let sheet_rows = args.pairs_per_sheet / SHEET_COLS;
    let base_meta = build_meta_payload(&args.audit_dir, &rows, style_str);
    let static_meta = StaticMetaPayload {
        base: base_meta,
        dicts: StaticDicts {
            match_kinds: match_kinds.clone(),
            blocks: blocks_dict.clone(),
            causes: causes_dict.clone(),
        },
        sprite: StaticSpriteConfig {
            tile_size: args.tile_size,
            pairs_per_sheet: args.pairs_per_sheet,
            cols: SHEET_COLS,
            rows: sheet_rows,
            detail_shard_size: args.detail_shard_size,
        },
        build_info: StaticBuildInfo {
            preset: args.preset_name,
            tile_size: args.tile_size,
            dump_note: args.dump_note,
            ai_catalog_note,
            overlay_kage_note,
            parts_profile_note,
        },
    };
    fs::write(
        data_dir.join("meta.json"),
        serde_json::to_string(&static_meta)?,
    )?;

    {
        let idx_file = File::create(data_dir.join("index.tsv"))?;
        let mut w = BufWriter::new(idx_file);
        writeln!(
            w,
            "src\tgid\tref_diff\tkage\tmk\tcp\tblk\tflags\tadv\tstrokes\tmissing\tiou\taln\tchamfer\tink_diff\tcpres\tcause\tp0\tp1\tnat"
        )?;
        for r in &rows {
            let mk_i = mk_map[r.match_kind.as_str()];
            let blk_i = blk_map[r.unicode_block.as_str()];
            let cause_i = cause_map[r.gap_cause.as_str()];
            writeln!(w, "{}", format_index_row(r, mk_i, blk_i, cause_i))?;
        }
        w.flush()?;
    }

    let max_depth = args.render_opts.max_depth();
    let tile_px = args.tile_size as usize;
    let sheet_w = SHEET_COLS * 2 * tile_px;
    let sheet_h = sheet_rows * tile_px;
    let total_sheets = rows.len().div_ceil(args.pairs_per_sheet);
    let done_sheets = AtomicUsize::new(0);

    println!(
        "Exporting {} {} glyphs into {} sheets ({}x{} 4-bit gray PNGs, subdir={})...",
        rows.len(),
        style_str,
        total_sheets,
        sheet_w,
        sheet_h,
        args.data_subdir
    );

    let sheet_chunks: Vec<(usize, &[IndexedRow])> =
        rows.chunks(args.pairs_per_sheet).enumerate().collect();
    sheet_chunks
        .par_iter()
        .try_for_each(|&(sheet_idx, chunk)| -> Result<(), String> {
            let mut gray = vec![255u8; sheet_w * sheet_h];
            for (pair_idx, row) in chunk.iter().enumerate() {
                let pair_col = pair_idx % SHEET_COLS;
                let pair_row = pair_idx / SHEET_COLS;
                let x_gen = pair_col * 2 * tile_px;
                let x_ref = (pair_col * 2 + 1) * tile_px;
                let y0 = pair_row * tile_px;

                let profiled =
                    crate::serve::row_profiled_store(&store, overlay.as_ref(), row, active_profile);
                let exp = expand_glyph(&profiled, &row.kage_name, max_depth);
                let gen_path = args.render_opts.render_strokes(&exp.strokes);
                let gen_mask =
                    args.render_opts
                        .rasterize(&profiled, row, &gen_path, args.tile_size);
                blit_ink_as_luminance(&mut gray, sheet_w, x_gen, y0, tile_px, &gen_mask);

                let ref_font = match row.source_id {
                    0 => ipamj.as_ref(),
                    1 => acgjm.as_ref(),
                    2 => ref_font.as_ref(),
                    _ => None,
                };
                let ref_path = ref_font
                    .and_then(|rf| rf.extract_kage_outline(GlyphId::new(row.gid)).ok())
                    .unwrap_or_default();
                let ref_mask = rasterize_kage_path(&ref_path, args.tile_size);
                blit_ink_as_luminance(&mut gray, sheet_w, x_ref, y0, tile_px, &ref_mask);
            }

            let out_path = sheets_dir.join(format!("s{sheet_idx:04}.png"));
            write_png_gray4(&out_path, sheet_w as u32, sheet_h as u32, &gray)
                .map_err(|e| format!("{}: {e}", out_path.display()))?;

            let count = done_sheets.fetch_add(1, Ordering::Relaxed) + 1;
            if count.is_multiple_of(250) || count == total_sheets {
                println!("  sheets: {count}/{total_sheets}");
            }
            Ok(())
        })?;

    let total_shards = rows.len().div_ceil(args.detail_shard_size);
    println!("Writing {total_shards} detail JSON shards...");
    let detail_chunks: Vec<(usize, &[IndexedRow])> =
        rows.chunks(args.detail_shard_size).enumerate().collect();
    detail_chunks
        .par_iter()
        .try_for_each(|&(shard_idx, chunk)| -> Result<(), String> {
            let entries: Vec<DetailEntry> = chunk
                .iter()
                .map(|r| {
                    let profiled = crate::serve::row_profiled_store(
                        &store,
                        overlay.as_ref(),
                        r,
                        active_profile,
                    );
                    let exp = expand_glyph(&profiled, &r.kage_name, max_depth);
                    let raw_kage = profiled.get(&r.kage_name).map(str::to_string);
                    let direct_refs = collect_direct_refs(&profiled, raw_kage.as_deref());
                    let nested_refs = collect_nested_refs(&profiled, &direct_refs, max_depth);
                    DetailEntry {
                        soft_iou: round4(r.soft_iou),
                        best_dx_kage: round2(r.best_dx_kage),
                        best_dy_kage: round2(r.best_dy_kage),
                        best_scale: round4(r.best_scale),
                        hausdorff95_px: round3(r.hausdorff95_px),
                        ssim: round4(r.ssim),
                        ink_gen: round4(r.ink_gen),
                        ink_ref: round4(r.ink_ref),
                        centroid_dx: round2(r.centroid_dx),
                        centroid_dy: round2(r.centroid_dy),
                        bbox_dw: round4(r.bbox_dw),
                        bbox_dh: round4(r.bbox_dh),
                        gen_bbox: r.gen_bbox.map(round2),
                        ref_bbox: r.ref_bbox.map(round2),
                        counters_gen_128: r.counters_gen_128,
                        counters_ref_128: r.counters_ref_128,
                        counters_gen_24: r.counters_gen_24,
                        counters_ref_24: r.counters_ref_24,
                        ref_count: r.ref_count,
                        expanded_stroke_count: exp.strokes.len(),
                        missing_refs: exp.missing_refs,
                        review_iou: overlay
                            .as_ref()
                            .and_then(|ov| ov.review_ious.get(&r.kage_name).copied()),
                        raw_kage,
                        direct_refs,
                        nested_refs,
                    }
                })
                .collect();
            let shard_path = details_dir.join(format!("d{shard_idx:03}.json"));
            let json = serde_json::to_string(&entries).map_err(|e| e.to_string())?;
            fs::write(&shard_path, json).map_err(|e| format!("{}: {e}", shard_path.display()))?;
            Ok(())
        })?;

    let mut file_count = 0usize;
    let mut total_bytes = 0u64;
    let mut largest_name = String::new();
    let mut largest_bytes = 0u64;
    collect_file_stats(
        &data_dir,
        &mut file_count,
        &mut total_bytes,
        &mut largest_name,
        &mut largest_bytes,
    )?;
    if !args.data_only {
        let html_path = args.out_dir.join("index.html");
        if html_path.is_file() {
            let len = fs::metadata(&html_path)?.len();
            file_count += 1;
            total_bytes += len;
            if len > largest_bytes {
                largest_bytes = len;
                largest_name = html_path.display().to_string();
            }
        }
    }

    println!(
        "Export complete: {} glyphs | {} sheets | {} detail shards | {} total files ({:.2} MiB) | largest: {} ({:.2} MiB)",
        rows.len(),
        total_sheets,
        total_shards,
        file_count,
        total_bytes as f64 / (1024.0 * 1024.0),
        largest_name,
        largest_bytes as f64 / (1024.0 * 1024.0),
    );

    if file_count >= CF_MAX_FILES {
        return Err(format!(
            "exported file count ({file_count}) reaches or exceeds Cloudflare Free limit ({CF_MAX_FILES})"
        )
        .into());
    }
    if largest_bytes > CF_MAX_FILE_BYTES {
        return Err(format!(
            "largest file {largest_name} ({largest_bytes} bytes) exceeds Cloudflare 25 MiB limit"
        )
        .into());
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_row() -> IndexedRow {
        IndexedRow {
            source_id: 0,
            source: "IPAmj",
            gid: 15039,
            ref_name: "mj015039".to_string(),
            kage_name: "jmj-015039".to_string(),
            match_kind: "post_jmj".to_string(),
            cp: "U+6C38".to_string(),
            ch: "永".to_string(),
            base_ch: "永".to_string(),
            is_pua: false,
            unicode_block: "CJK Unified Ideographs".to_string(),
            is_ivs: true,
            ref_advance_width: 2048,
            stroke_count: 5,
            ref_count: 1,
            missing_ref_count: 0,
            truncated_depth: false,
            used_99_stretch: true,
            used_99_opt_stretch: false,
            used_box_transform: false,
            has_quad: true,
            has_bend_otsu: false,
            has_cubic: true,
            has_vert_sweep: false,
            has_oob_coords: true,
            iou: 0.65432,
            soft_iou: 0.75,
            aligned_iou: 0.71234,
            best_dx_kage: -1.5,
            best_dy_kage: 2.0,
            best_scale: 1.02,
            chamfer_px: 1.2345,
            hausdorff95_px: 2.5,
            ssim: 0.85,
            ink_gen: 0.25,
            ink_ref: 0.24,
            ink_diff: 0.01,
            centroid_dx: -0.5,
            centroid_dy: 0.5,
            bbox_dw: 0.01,
            bbox_dh: -0.02,
            gen_bbox: [10.0, 10.0, 190.0, 190.0],
            ref_bbox: [11.0, 11.0, 189.0, 189.0],
            counters_gen_128: 0,
            counters_ref_128: 0,
            counters_gen_24: 0,
            counters_ref_24: 0,
            counter_preservation: 1.0,
            gap_cause: "good_fit".to_string(),
            naturalness_p0: 2,
            naturalness_p1: 1,
            naturalness_score: 0.51,
            kage_lc: "jmj-015039".to_string(),
            ref_lc: "mj015039".to_string(),
            cp_lc: "u+6c38".to_string(),
            gid_str: "15039".to_string(),
        }
    }

    #[test]
    fn encodes_flags_and_formats_index_row() {
        let mut r = sample_row();
        // Set bits: 0(is_ivs)=1, 2(99_stretch)=4, 5(quad)=32, 7(cubic)=128, 9(oob)=512 -> 677
        let flags = encode_row_flags(&r);
        assert_eq!(flags, (1 << 0) | (1 << 2) | (1 << 5) | (1 << 7) | (1 << 9));
        let line = format_index_row(&r, 2, 1, 0);
        let cols: Vec<&str> = line.split('\t').collect();
        assert_eq!(cols.len(), 20);
        assert_eq!(cols[0], "0");
        assert_eq!(cols[1], "15039");
        assert_eq!(cols[2], "mj015039");
        assert_eq!(cols[3], "jmj-015039");
        assert_eq!(cols[4], "2");
        assert_eq!(cols[5], "U+6C38");
        assert_eq!(cols[6], "1");
        assert_eq!(cols[7], "677");
        assert_eq!(cols[11], "0.6543");
        assert_eq!(cols[12], "0.7123");
        assert_eq!(cols[13], "1.234");
        assert_eq!(cols[14], "+0.01000");
        assert_eq!(cols[15], "1.0000");
        assert_eq!(cols[16], "0");
        assert_eq!(cols[17], "2");
        assert_eq!(cols[18], "1");
        assert_eq!(cols[19], "0.510");

        // When ref_name == kage_name, ref_diff column is empty
        r.ref_name = "jmj-015039".to_string();
        let line2 = format_index_row(&r, 0, 0, 0);
        assert_eq!(line2.split('\t').nth(2), Some(""));
    }

    #[test]
    fn static_build_info_serializes_overlay_note_only_when_present() {
        let with_note = StaticBuildInfo {
            preset: "mincho-v6".to_string(),
            tile_size: 128,
            dump_note: Some("dump".to_string()),
            ai_catalog_note: Some("ai-gj:2706 (GJ-2026-12-15.1)".to_string()),
            overlay_kage_note: Some("kage-patches:8 (public-kage-patches)".to_string()),
            parts_profile_note: Some("parts-profile:approved-tgap (3 rules)".to_string()),
        };
        let v_with: serde_json::Value = serde_json::to_value(&with_note).unwrap();
        assert_eq!(
            v_with["overlay_kage_note"],
            "kage-patches:8 (public-kage-patches)"
        );
        assert_eq!(
            v_with["parts_profile_note"],
            "parts-profile:approved-tgap (3 rules)"
        );

        let without_note = StaticBuildInfo {
            overlay_kage_note: None,
            parts_profile_note: None,
            ..with_note
        };
        let v_without: serde_json::Value = serde_json::to_value(&without_note).unwrap();
        assert!(v_without.get("overlay_kage_note").is_none());
        assert!(v_without.get("parts_profile_note").is_none());
    }
}

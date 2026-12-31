use std::fs;
use std::path::{Path, PathBuf};
use std::time::Instant;

use moji_kage_font::{
    build_sfnt_collection, verify_collection, verify_font, verify_font_with_gids,
};

pub fn run_verify_font(
    font_path: &Path,
    json_out: Option<&Path>,
) -> Result<(), Box<dyn std::error::Error>> {
    let raw_bytes = fs::read(font_path)?;
    let bytes = if raw_bytes.starts_with(b"wOF2") {
        crate::woff2_io::decode_woff2_to_sfnt(&raw_bytes)?
    } else {
        raw_bytes
    };
    if bytes.starts_with(b"ttcf") {
        let rep = verify_collection(&bytes)?;
        println!(
            "Verified SFNT Collection: {} ({} face(s), {} total glyphs, {} bytes)",
            font_path.display(),
            rep.num_faces,
            rep.total_glyphs,
            rep.file_bytes
        );
        for (idx, face) in rep.faces.iter().enumerate() {
            println!(
                "  face[{idx}]: format={}, glyphs={} ({} non-empty, {} empty), upem={}, cmap={}, ivs={}, families={:?}",
                face.outline_format,
                face.num_glyphs,
                face.non_empty_glyphs,
                face.empty_glyphs,
                face.units_per_em,
                face.cmap_mappings,
                face.ivs_mappings,
                face.family_names
            );
            println!(
                "    outlines: contours={}, commands={}, cubics={}, quads={}, draw_err={}, hinted_err={}, non_finite={}",
                face.total_contours,
                face.total_commands,
                face.total_cubic_commands,
                face.total_quad_commands,
                face.outline_draw_errors,
                face.hinted_draw_errors,
                face.non_finite_coords
            );
            if let Some(ref ch) = face.cff_hinting {
                println!(
                    "    cff: is_cid={}, fds={}, gsubrs={}, lsubrs={}, hinted_glyphs={}, h_stems={}, v_stems={}, hintmasks={}, cntrmasks={}, lang_group={:?}, StdHW={:?}, StdVW={:?}",
                    ch.is_cid,
                    ch.fd_count,
                    ch.global_subrs,
                    ch.local_subrs_total,
                    ch.hinted_glyphs,
                    ch.total_h_stems,
                    ch.total_v_stems,
                    ch.hintmask_glyphs,
                    ch.cntrmask_glyphs,
                    ch.language_group,
                    ch.std_hw,
                    ch.std_vw
                );
            }
            if let Some(ref v) = face.vertical {
                println!(
                    "    vert: vhea={} (long={}), vmtx={}, vorg={:?} (overrides={}, sorted={}), gsub_vert={}, scripts={:?}, invalid_targets={}",
                    v.has_vhea,
                    v.vhea_num_long_ver_metrics,
                    v.has_vmtx,
                    v.vorg_default_y,
                    v.vorg_override_count,
                    v.vorg_sorted_ok,
                    v.gsub_vert_count,
                    v.gsub_scripts,
                    v.gsub_invalid_target_gids
                );
            }
            if let Some(ref g) = face.gpos {
                println!(
                    "    gpos: present={}, features={:?}, lookups={}, single={}, pair1={}, pair2={}, invalid_gids={}, os2_max_ctx={}",
                    g.present,
                    g.features,
                    g.lookup_count,
                    g.single_pos_subtables,
                    g.pair_pos_format1_subtables,
                    g.pair_pos_format2_subtables,
                    g.invalid_gids,
                    g.os2_max_context
                );
            }
            if let Some(ref vr) = face.variable {
                println!(
                    "    variable: axes={:?}, instances={}, avar={}, STAT={}, HVAR={}, VVAR={}, gvar={}, cff2={} (gsubrs={}, lsubrs={}), sampled_draw_err={}, sampled_non_finite={}",
                    vr.axes,
                    vr.instance_count,
                    vr.has_avar,
                    vr.has_stat,
                    vr.has_hvar,
                    vr.has_vvar,
                    vr.has_gvar,
                    vr.has_cff2,
                    vr.cff2_global_subrs,
                    vr.cff2_local_subrs_total,
                    vr.sampled_draw_errors,
                    vr.sampled_non_finite_coords
                );
            }
        }

        if let Some(out_path) = json_out {
            if let Some(parent) = out_path.parent()
                && !parent.as_os_str().is_empty()
            {
                fs::create_dir_all(parent)?;
            }
            fs::write(out_path, serde_json::to_string_pretty(&rep)?)?;
            println!("Wrote collection verification JSON -> {}", out_path.display());
        }

        for (idx, face) in rep.faces.iter().enumerate() {
            let vert_bad = face.vertical.as_ref().is_some_and(|v| {
                v.gsub_invalid_target_gids > 0 || (v.has_vorg && !v.vorg_sorted_ok)
            });
            let gpos_bad = face.gpos.as_ref().is_some_and(|g| {
                g.present
                    && (g.invalid_gids > 0
                        || !g.scripts_sorted
                        || !g.features_sorted
                        || !g.os2_max_context_valid)
            });
            let var_bad = face
                .variable
                .as_ref()
                .is_some_and(|vr| vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0);
            if face.outline_draw_errors > 0
                || face.hinted_draw_errors > 0
                || face.non_finite_coords > 0
                || vert_bad
                || gpos_bad
                || var_bad
            {
                return Err(format!(
                    "collection verification failed at face {idx}: outline_draw_errors={}, hinted_draw_errors={}, non_finite_coords={}, vert_bad={vert_bad}, gpos_bad={gpos_bad}, var_bad={var_bad}",
                    face.outline_draw_errors, face.hinted_draw_errors, face.non_finite_coords
                )
                .into());
            }
        }
        return Ok(());
    }

    let report = verify_font(&bytes, &[], &[])?;

    println!(
        "Verified SFNT font ({}): {}",
        report.outline_format,
        font_path.display()
    );
    println!(
        "  size: {} bytes | upem: {} | families: {:?}",
        report.file_bytes, report.units_per_em, report.family_names
    );
    println!(
        "  glyphs: {} total ({} non-empty, {} empty)",
        report.num_glyphs, report.non_empty_glyphs, report.empty_glyphs
    );
    println!(
        "  mappings: {} cmap, {} IVS (Format 14)",
        report.cmap_mappings, report.ivs_mappings
    );
    println!(
        "  widths: {} halfwidth, {} fullwidth, {} other/zero",
        report.halfwidth_glyphs, report.fullwidth_glyphs, report.other_width_glyphs
    );
    println!(
        "  outlines: {} contours, {} commands (cubics={}, quads={}, max_pts={}, max_ctrs={}, max_instr={})",
        report.total_contours,
        report.total_commands,
        report.total_cubic_commands,
        report.total_quad_commands,
        report.max_points,
        report.max_contours,
        report.max_size_of_instructions
    );
    if let Some(ref ch) = report.cff_hinting {
        println!(
            "  cff: is_cid={}, fds={}, gsubrs={}, lsubrs={}, hinted_glyphs={}, h_stems={}, v_stems={}, hintmasks={}, cntrmasks={}, lang_group={:?}, StdHW={:?}, StdVW={:?}, StemSnapH={:?}, StemSnapV={:?}",
            ch.is_cid,
            ch.fd_count,
            ch.global_subrs,
            ch.local_subrs_total,
            ch.hinted_glyphs,
            ch.total_h_stems,
            ch.total_v_stems,
            ch.hintmask_glyphs,
            ch.cntrmask_glyphs,
            ch.language_group,
            ch.std_hw,
            ch.std_vw,
            ch.stem_snap_h,
            ch.stem_snap_v
        );
    }
    if let Some(ref v) = report.vertical {
        println!(
            "  vert: vhea={} (long={}), vmtx={}, vorg={:?} (overrides={}, sorted={}), gsub_vert={}, scripts={:?}, invalid_targets={}",
            v.has_vhea,
            v.vhea_num_long_ver_metrics,
            v.has_vmtx,
            v.vorg_default_y,
            v.vorg_override_count,
            v.vorg_sorted_ok,
            v.gsub_vert_count,
            v.gsub_scripts,
            v.gsub_invalid_target_gids
        );
    }
    if let Some(ref g) = report.gpos {
        println!(
            "  gpos: present={}, features={:?}, lookups={}, single={}, pair1={}, pair2={}, invalid_gids={}, os2_max_ctx={}",
            g.present,
            g.features,
            g.lookup_count,
            g.single_pos_subtables,
            g.pair_pos_format1_subtables,
            g.pair_pos_format2_subtables,
            g.invalid_gids,
            g.os2_max_context
        );
    }
    if let Some(ref vr) = report.variable {
        println!(
            "  variable: axes={:?}, instances={}, avar={}, STAT={}, HVAR={}, VVAR={}, gvar={}, varc={} (glyphs={}), cff2={} (gsubrs={}, lsubrs={}), sampled_draw_err={}, sampled_non_finite={}",
            vr.axes,
            vr.instance_count,
            vr.has_avar,
            vr.has_stat,
            vr.has_hvar,
            vr.has_vvar,
            vr.has_gvar,
            vr.has_varc,
            vr.varc_glyph_count,
            vr.has_cff2,
            vr.cff2_global_subrs,
            vr.cff2_local_subrs_total,
            vr.sampled_draw_errors,
            vr.sampled_non_finite_coords
        );
    }
    println!(
        "  OS/2 ulUnicodeRange: [0x{:08x}, 0x{:08x}, 0x{:08x}, 0x{:08x}]",
        report.os2_unicode_ranges[0],
        report.os2_unicode_ranges[1],
        report.os2_unicode_ranges[2],
        report.os2_unicode_ranges[3]
    );
    println!(
        "  checks: outline_draw_errors={}, hinted_draw_errors={}, non_finite_coords={}",
        report.outline_draw_errors, report.hinted_draw_errors, report.non_finite_coords
    );

    if let Some(out_path) = json_out {
        if let Some(parent) = out_path.parent()
            && !parent.as_os_str().is_empty()
        {
            fs::create_dir_all(parent)?;
        }
        fs::write(out_path, serde_json::to_string_pretty(&report)?)?;
        println!("Wrote verification JSON -> {}", out_path.display());
    }

    let vert_bad = report.vertical.as_ref().is_some_and(|v| {
        v.gsub_invalid_target_gids > 0 || (v.has_vorg && !v.vorg_sorted_ok)
    });
    let gpos_bad = report.gpos.as_ref().is_some_and(|g| {
        g.present
            && (g.invalid_gids > 0
                || !g.scripts_sorted
                || !g.features_sorted
                || !g.os2_max_context_valid)
    });
    let var_bad = report
        .variable
        .as_ref()
        .is_some_and(|vr| vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0);
    if report.outline_draw_errors > 0
        || report.hinted_draw_errors > 0
        || report.non_finite_coords > 0
        || vert_bad
        || gpos_bad
        || var_bad
    {
        return Err(format!(
            "font verification failed: outline_draw_errors={}, hinted_draw_errors={}, non_finite_coords={}, vert_bad={vert_bad}, gpos_bad={gpos_bad}, var_bad={var_bad}",
            report.outline_draw_errors, report.hinted_draw_errors, report.non_finite_coords
        )
        .into());
    }
    Ok(())
}

pub fn run_to_woff2(
    input: &Path,
    out: Option<&Path>,
    quality: u8,
    verify: bool,
) -> Result<(), Box<dyn std::error::Error>> {
    let sfnt_bytes = fs::read(input)?;
    let out_path = out
        .map(PathBuf::from)
        .unwrap_or_else(|| input.with_extension("woff2"));
    let q = quality.clamp(1, 11);
    let t0 = Instant::now();
    let woff2_bytes = crate::woff2_io::encode_sfnt_to_woff2(&sfnt_bytes, q)?;
    if let Some(parent) = out_path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    fs::write(&out_path, &woff2_bytes)?;
    let elapsed = t0.elapsed().as_secs_f64();
    let ratio = if sfnt_bytes.is_empty() {
        100.0
    } else {
        100.0 * woff2_bytes.len() as f64 / sfnt_bytes.len() as f64
    };
    if verify {
        let unpacked = crate::woff2_io::decode_woff2_to_sfnt(&woff2_bytes)?;
        let rep = verify_font_with_gids(&unpacked, &[], &[])?;
        let var_bad = rep
            .variable
            .as_ref()
            .is_some_and(|vr| vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0);
        if rep.outline_draw_errors > 0
            || rep.hinted_draw_errors > 0
            || rep.non_finite_coords > 0
            || var_bad
        {
            return Err(format!(
                "WOFF2 roundtrip verification failed for {}: draw_errors={}, hinted_draw_errors={}, non_finite={}, var_bad={var_bad}",
                out_path.display(),
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }
        println!(
            "Converted {} -> {} (q={}, {} -> {} bytes, {:.1}%, {:.2}s; verified format={}, {} glyphs, draw_err=0)",
            input.display(),
            out_path.display(),
            q,
            sfnt_bytes.len(),
            woff2_bytes.len(),
            ratio,
            elapsed,
            rep.outline_format,
            rep.num_glyphs,
        );
    } else {
        println!(
            "Converted {} -> {} (q={}, {} -> {} bytes, {:.1}%, {:.2}s)",
            input.display(),
            out_path.display(),
            q,
            sfnt_bytes.len(),
            woff2_bytes.len(),
            ratio,
            elapsed,
        );
    }
    Ok(())
}

pub fn run_pack_otc(
    inputs: &[PathBuf],
    out: &Path,
    verify: bool,
) -> Result<(), Box<dyn std::error::Error>> {
    if inputs.is_empty() {
        return Err("pack-otc requires at least one input font path".into());
    }
    let t0 = Instant::now();
    let mut blobs = Vec::with_capacity(inputs.len());
    for p in inputs {
        let bytes = fs::read(p)?;
        blobs.push(bytes);
    }
    let refs: Vec<&[u8]> = blobs.iter().map(Vec::as_slice).collect();
    let col_bytes = build_sfnt_collection(&refs)?;
    if let Some(parent) = out.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    fs::write(out, &col_bytes)?;

    if verify {
        let rep = verify_collection(&col_bytes)?;
        for (face_idx, f) in rep.faces.iter().enumerate() {
            let vert_bad = f.vertical.as_ref().is_some_and(|v| {
                v.gsub_invalid_target_gids > 0 || (v.has_vorg && !v.vorg_sorted_ok)
            });
            let gpos_bad = f.gpos.as_ref().is_some_and(|g| {
                g.present
                    && (g.invalid_gids > 0
                        || !g.scripts_sorted
                        || !g.features_sorted
                        || !g.os2_max_context_valid)
            });
            let var_bad = f.variable.as_ref().is_some_and(|vr| {
                vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0
            });
            if f.outline_draw_errors > 0
                || f.hinted_draw_errors > 0
                || f.non_finite_coords > 0
                || vert_bad
                || gpos_bad
                || var_bad
            {
                return Err(format!(
                    "collection face {face_idx} failed verification for {}: draw_errors={}, hinted_draw_errors={}, non_finite={}, vert_bad={vert_bad}, gpos_bad={gpos_bad}, var_bad={var_bad}",
                    out.display(),
                    f.outline_draw_errors,
                    f.hinted_draw_errors,
                    f.non_finite_coords
                )
                .into());
            }
        }
        println!(
            "  Verified collection {}: {} face(s), {} total glyphs, {} bytes, draw_err=0, hinted_err=0",
            out.display(),
            rep.num_faces,
            rep.total_glyphs,
            rep.file_bytes
        );
    }
    println!(
        "Packed collection {} ({} face(s), {} bytes, {:.2}s)",
        out.display(),
        blobs.len(),
        col_bytes.len(),
        t0.elapsed().as_secs_f64()
    );
    Ok(())
}

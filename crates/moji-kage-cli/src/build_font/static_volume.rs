use std::collections::{BTreeMap, HashSet};
use std::fs;
#[cfg(test)]
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use kurbo::BezPath;
use moji_kage_engine::remove_overlaps_checked;
use moji_kage_font::{
    FontBuildOptions, FontFormat, GlyphEntry, IvsMapping, build_font,
    verify_font_raster_parity_by_gid, verify_font_with_gids,
};
use moji_kage_format::{
    ExpandResult, GlyphStore, ProfiledGlyphStore, SubstitutionImpactBuilder, expand_glyph,
};
#[cfg(test)]
use moji_kage_format::{MemoryGlyphStore, ProfileDiagnostic, ResolvedPartProfile};
use rayon::prelude::*;

use crate::CliStyle;

use super::latin::adjust_glyph_metrics_for_latin;
use super::targets::uses_versioned_history;
use super::vertical::collect_vertical_alternates;
use super::{
    CliGposMode, CliLatinMetrics, CliVerticalMode, GlyphTarget, StyleRenderConfig,
    VolumeBuildContext, VolumeBuildRequest, VolumeManifest, maybe_write_woff2,
};
#[cfg(test)]
use super::{CliCffHinting, CliCffKeying, CliFontFormat, CliTrueTypeHinting};

pub(super) struct RenderedTarget {
    pub(super) target: GlyphTarget,
    pub(super) entry: GlyphEntry,
    pub(super) used_history: bool,
    pub(super) missing_refs: bool,
    pub(super) empty_path: bool,
    pub(super) overlap_removed: bool,
    pub(super) overlap_fallback: bool,
    pub(super) expanded: ExpandResult,
}

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
pub(super) fn build_single_volume(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    active_profile: Option<&ResolvedPartProfile>,
    validation_diagnostics: &[ProfileDiagnostic],
    render_cfg: &StyleRenderConfig,
    style: CliStyle,
    format: CliFontFormat,
    tt_hinting: CliTrueTypeHinting,
    cff_hinting: CliCffHinting,
    cff_keying: CliCffKeying,
    cff_simplify: bool,
    cff_subroutinize: bool,
    woff2: bool,
    woff2_quality: u8,
    vertical: CliVerticalMode,
    gpos_mode: CliGposMode,
    latin_metrics: CliLatinMetrics,
    set_kind: &str,
    volume_name: &str,
    out_ttf: Option<&Path>,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    remove_overlaps: bool,
    verify: bool,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    build_single_volume_with_revision(
        store,
        ai_frozen,
        active_profile,
        validation_diagnostics,
        render_cfg,
        style,
        format,
        tt_hinting,
        cff_hinting,
        cff_keying,
        cff_simplify,
        cff_subroutinize,
        woff2,
        woff2_quality,
        vertical,
        gpos_mode,
        latin_metrics,
        set_kind,
        volume_name,
        out_ttf,
        targets,
        unmatched_count,
        family_en,
        family_ja,
        version_str,
        remove_overlaps,
        verify,
        None,
    )
}

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
pub(super) fn build_single_volume_with_revision(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    active_profile: Option<&ResolvedPartProfile>,
    validation_diagnostics: &[ProfileDiagnostic],
    render_cfg: &StyleRenderConfig,
    style: CliStyle,
    format: CliFontFormat,
    tt_hinting: CliTrueTypeHinting,
    cff_hinting: CliCffHinting,
    cff_keying: CliCffKeying,
    cff_simplify: bool,
    cff_subroutinize: bool,
    woff2: bool,
    woff2_quality: u8,
    vertical: CliVerticalMode,
    gpos_mode: CliGposMode,
    latin_metrics: CliLatinMetrics,
    set_kind: &str,
    volume_name: &str,
    out_ttf: Option<&Path>,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    remove_overlaps: bool,
    verify: bool,
    font_revision_override: Option<f64>,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    let ctx = VolumeBuildContext {
        store,
        ai_frozen,
        active_profile,
        validation_diagnostics,
        style,
        format,
        tt_hinting,
        cff_hinting,
        cff_keying,
        cff_simplify,
        cff_subroutinize,
        woff2,
        woff2_quality,
        vertical,
        gpos_mode,
        latin_metrics,
        remove_overlaps,
        verify,
        font_revision_override,
    };
    let req = VolumeBuildRequest {
        set_kind,
        volume_name,
        out_path: out_ttf,
        targets,
        jp90_substitutions: Vec::new(),
        unmatched_count,
        family_en,
        family_ja,
        version_str,
    };
    build_static_volume(&ctx, render_cfg, req)
}

pub(super) fn build_static_volume(
    ctx: &VolumeBuildContext<'_>,
    render_cfg: &StyleRenderConfig,
    req: VolumeBuildRequest<'_>,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    let VolumeBuildContext {
        store,
        ai_frozen,
        active_profile,
        validation_diagnostics,
        style,
        format,
        tt_hinting,
        cff_hinting,
        cff_keying,
        cff_simplify,
        cff_subroutinize,
        woff2,
        woff2_quality,
        vertical,
        gpos_mode,
        latin_metrics,
        remove_overlaps,
        verify,
        font_revision_override,
    } = *ctx;
    let VolumeBuildRequest {
        set_kind,
        volume_name,
        out_path: out_ttf,
        targets,
        jp90_substitutions,
        unmatched_count,
        family_en,
        family_ja,
        version_str,
    } = req;
    let t0 = Instant::now();
    let total_targets = targets.len();
    let done = AtomicUsize::new(0);
    let finish_opts = render_cfg.finish_options();
    let finish_terminals_changed = AtomicUsize::new(0);
    let finish_feet_changed = AtomicUsize::new(0);
    let finish_crossbar_changed = AtomicUsize::new(0);
    let metrics = format.metrics();
    let upem = metrics.units_per_em;
    let out_label = out_ttf
        .map(|p| p.display().to_string())
        .unwrap_or_else(|| format!("(in-memory:{volume_name})"));

    println!(
        "Rendering {} {} ({}, {}, tt_hinting={}, cff_hinting={}, cff_keying={}, cff_simplify={}, cff_subr={}, finish={}, vertical={}, gpos={}, latin={}) glyphs -> {} (remove_overlaps={remove_overlaps})...",
        total_targets,
        volume_name,
        match style {
            CliStyle::Mincho => "mincho",
            CliStyle::Gothic => "gothic",
        },
        format.volume_ext(),
        tt_hinting.as_str(),
        cff_hinting.as_str(),
        cff_keying.as_str(),
        cff_simplify,
        cff_subroutinize,
        finish_opts.mode.as_str(),
        vertical.as_str(),
        gpos_mode.as_str(),
        latin_metrics.as_str(),
        out_label
    );

    let rendered: Vec<RenderedTarget> = targets
        .into_par_iter()
        .map(|target| -> Result<RenderedTarget, String> {
            let glyph_store = if target.provenance.starts_with("ai_")
                && let Some(frozen) = ai_frozen.filter(|f| f.get(&target.kage_name).is_some())
            {
                ProfiledGlyphStore::new(frozen, None)
            } else {
                ProfiledGlyphStore::new(store, active_profile)
            };
            let exp = expand_glyph(&glyph_store, &target.kage_name, 12);
            let missing_refs = !exp.missing_refs.is_empty();
            let used_history = uses_versioned_history(&glyph_store, &target.kage_name);
            let (raw, f_tel) = render_cfg.render_with_telemetry(&exp)?;
            if f_tel.terminals_changed > 0 {
                finish_terminals_changed.fetch_add(f_tel.terminals_changed, Ordering::Relaxed);
            }
            if f_tel.feet_changed > 0 {
                finish_feet_changed.fetch_add(f_tel.feet_changed, Ordering::Relaxed);
            }
            if f_tel.crossbar_changed > 0 {
                finish_crossbar_changed.fetch_add(f_tel.crossbar_changed, Ordering::Relaxed);
            }
            let empty_raw = raw.elements().is_empty();

            let (mut path, has_overlaps_flag, overlap_removed, overlap_fallback) =
                if remove_overlaps && !empty_raw {
                    let (cleaned, ok) = remove_overlaps_checked(&raw);
                    if ok {
                        (cleaned, Some(false), true, false)
                    } else {
                        (cleaned, Some(true), false, true)
                    }
                } else {
                    (raw, None, false, false)
                };
            let aw = adjust_glyph_metrics_for_latin(
                &target,
                &mut path,
                upem,
                metrics.ascender,
                latin_metrics,
            );

            let empty_path = path.elements().is_empty();
            let entry = GlyphEntry {
                name: target.post_name.clone(),
                path,
                codepoints: target.base_cps.clone(),
                advance_width: Some(aw),
                advance_height: Some(upem),
                has_overlaps: has_overlaps_flag,
            };

            let n = done.fetch_add(1, Ordering::Relaxed) + 1;
            if n.is_multiple_of(10_000) || n == total_targets {
                println!("  {volume_name}: rendered {n}/{total_targets}");
            }

            Ok(RenderedTarget {
                target,
                entry,
                used_history,
                missing_refs,
                empty_path,
                overlap_removed,
                overlap_fallback,
                expanded: exp,
            })
        })
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| -> Box<dyn std::error::Error> { e.into() })?;

    let mut entries: Vec<GlyphEntry> = Vec::with_capacity(rendered.len());
    let mut ivs_list: Vec<IvsMapping> = Vec::new();
    let mut expected_cmap_gids: Vec<(char, u16)> = Vec::new();
    let mut expected_ivs_gids: Vec<(char, char, u16)> = Vec::new();
    let mut seen_cps: HashSet<char> = HashSet::new();
    let mut seen_ivs: HashSet<(char, char)> = HashSet::new();
    let mut used_post_names: HashSet<String> = HashSet::new();
    used_post_names.insert(".notdef".to_string());

    let mut provenance_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut halfwidth_glyphs = 0usize;
    let mut fullwidth_glyphs = 0usize;
    let mut zero_or_other_width_glyphs = 0usize;
    let mut empty_glyphs = 0usize;
    let mut versioned_history_glyphs = 0usize;
    let mut missing_ref_glyphs = 0usize;
    let mut overlap_removed_count = 0usize;
    let mut overlap_fallback_count = 0usize;
    let mut overlap_fallback_samples: Vec<String> = Vec::new();
    let mut subst_builder =
        active_profile.map(|prof| SubstitutionImpactBuilder::new(prof, 12, false));

    if unmatched_count > 0 {
        provenance_counts.insert("unmatched_skipped".to_string(), unmatched_count);
    }

    for mut item in rendered {
        if let Some(ref mut sb) = subst_builder {
            sb.record(&item.target.kage_name, &item.expanded);
        }
        let gid = (entries.len() + 1) as u16;
        if !used_post_names.insert(item.entry.name.clone()) {
            let mut cand = format!("{}.{gid}", item.entry.name);
            let mut n = 1usize;
            while !used_post_names.insert(cand.clone()) {
                n += 1;
                cand = format!("{}.{gid}_{n}", item.entry.name);
            }
            item.entry.name = cand;
        }
        let post_nm = item.entry.name.clone();

        *provenance_counts
            .entry(item.target.provenance.clone())
            .or_insert(0) += 1;
        if item.used_history {
            versioned_history_glyphs += 1;
        }
        if item.missing_refs {
            missing_ref_glyphs += 1;
        }
        if item.empty_path {
            empty_glyphs += 1;
        }
        if item.overlap_removed {
            overlap_removed_count += 1;
        }
        if item.overlap_fallback {
            overlap_fallback_count += 1;
            if overlap_fallback_samples.len() < 50 {
                overlap_fallback_samples.push(post_nm.clone());
            }
        }

        let hw = upem / 2;
        match item.entry.advance_width {
            Some(w) if w == hw => halfwidth_glyphs += 1,
            Some(w) if w == upem => fullwidth_glyphs += 1,
            None => fullwidth_glyphs += 1,
            Some(_) => zero_or_other_width_glyphs += 1,
        }

        let mut dedup_cps = Vec::new();
        for ch in item.entry.codepoints {
            if seen_cps.insert(ch) {
                dedup_cps.push(ch);
                expected_cmap_gids.push((ch, gid));
            }
        }
        item.entry.codepoints = dedup_cps;

        for (base, vs) in item.target.ivs_pairs {
            if seen_ivs.insert((base, vs)) {
                expected_ivs_gids.push((base, vs, gid));
                ivs_list.push(IvsMapping {
                    base,
                    selector: vs,
                    glyph_name: post_nm.clone(),
                });
            }
        }

        entries.push(item.entry);
    }

    let (vertical_substitutions, vertical_glyphs_added) = match vertical {
        CliVerticalMode::Auto => collect_vertical_alternates(
            store,
            active_profile,
            render_cfg,
            upem,
            remove_overlaps,
            &mut entries,
            &mut used_post_names,
            &mut provenance_counts,
            &mut fullwidth_glyphs,
            &mut versioned_history_glyphs,
            &mut overlap_removed_count,
            &mut overlap_fallback_count,
            &mut overlap_fallback_samples,
        ),
        CliVerticalMode::None => (Vec::new(), 0),
    };
    let vertical_subst_count = vertical_substitutions.len();
    let gpos = match gpos_mode {
        CliGposMode::Auto => crate::gpos_gen::collect_gpos_spec(
            &entries,
            &vertical_substitutions,
            &metrics,
            latin_metrics == CliLatinMetrics::Proportional,
        ),
        CliGposMode::None => moji_kage_font::GposSpec::default(),
    };

    let (panose, default_font_revision) = match style {
        CliStyle::Mincho => ([2, 2, 5, 0, 0, 0, 0, 0, 0, 0], 0.5),
        CliStyle::Gothic => ([2, 11, 5, 0, 0, 0, 0, 0, 0, 0], 0.3),
    };
    let font_revision = font_revision_override.unwrap_or(default_font_revision);
    let (style_name, weight_class) = render_cfg.metadata();
    let font_opts = FontBuildOptions {
        weight_class,
        family_name: family_en.clone(),
        style_name: style_name.to_owned(),
        family_name_ja: family_ja.clone(),
        style_name_ja: family_ja.as_ref().map(|_| style_name.to_owned()),
        version_str: version_str.clone(),
        metrics,
        panose,
        font_revision,
        has_overlaps: !remove_overlaps,
        tt_hinting: tt_hinting.tt_hinting(),
        cff_hinting: cff_hinting.cff_hinting(),
        cff_keying: cff_keying.cff_keying(),
        cff_simplify,
        cff_subroutinize,
        emit_vorg: true,
        vertical_substitutions,
        jp90_substitutions,
        gpos,
        ..Default::default()
    };

    let font_bytes = if weight_class != 400 && matches!(format.font_format(), FontFormat::Otf) {
        moji_kage_font::build_otf_with_retrace_trim(&entries, &ivs_list, &font_opts)?
    } else {
        build_font(&entries, &ivs_list, &font_opts, format.font_format())?
    };
    if let Some(out_path) = out_ttf {
        if let Some(parent) = out_path.parent()
            && !parent.as_os_str().is_empty()
        {
            fs::create_dir_all(parent)?;
        }
        fs::write(out_path, &font_bytes)?;
    }

    let (woff2_path, woff2_bytes) = maybe_write_woff2(
        out_ttf,
        &font_bytes,
        &expected_cmap_gids,
        &expected_ivs_gids,
        woff2,
        woff2_quality,
        verify,
    )?;

    let mut verification_report = None;
    let mut raster_parity_report = None;

    if verify {
        let rep = verify_font_with_gids(&font_bytes, &expected_cmap_gids, &expected_ivs_gids)?;
        if rep.checked_cmap_failed > 0
            || rep.checked_ivs_failed > 0
            || rep.outline_draw_errors > 0
            || rep.hinted_draw_errors > 0
            || rep.non_finite_coords > 0
        {
            return Err(format!(
                "font verification failed for {out_label}: cmap_failed={}, ivs_failed={}, draw_errors={}, hinted_draw_errors={}, non_finite={}",
                rep.checked_cmap_failed,
                rep.checked_ivs_failed,
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }
        if let Some(ref v) = rep.vertical {
            let expect_vorg = matches!(format.font_format(), FontFormat::Otf);
            if v.gsub_invalid_target_gids > 0
                || (v.has_vorg && !v.vorg_sorted_ok)
                || v.has_vorg != expect_vorg
            {
                return Err(format!(
                    "vertical table verification failed for {out_label}: has_vorg={} (expected {expect_vorg}), vorg_sorted_ok={}, gsub_invalid_targets={}",
                    v.has_vorg, v.vorg_sorted_ok, v.gsub_invalid_target_gids
                )
                .into());
            }
        }
        if let Some(ref g) = rep.gpos
            && g.present
            && (g.invalid_gids > 0
                || !g.scripts_sorted
                || !g.features_sorted
                || !g.os2_max_context_valid)
        {
            return Err(format!(
                "GPOS verification failed for {out_label}: invalid_gids={}, scripts_sorted={}, features_sorted={}, os2_max_context={} (valid={})",
                g.invalid_gids,
                g.scripts_sorted,
                g.features_sorted,
                g.os2_max_context,
                g.os2_max_context_valid
            )
            .into());
        }

        // Stratified 64-glyph sample across non-empty glyphs matched by exact GID
        let non_empty: Vec<(u16, &GlyphEntry)> = entries
            .iter()
            .enumerate()
            .filter(|(_, e)| !e.path.elements().is_empty())
            .map(|(i, e)| ((i + 1) as u16, e))
            .collect();
        let mut parity_samples: Vec<(u16, &str, &BezPath)> = Vec::new();
        if !non_empty.is_empty() {
            let target_n = 64usize.min(non_empty.len());
            for i in 0..target_n {
                let idx = (i * non_empty.len()) / target_n;
                let (gid, e) = non_empty[idx];
                parity_samples.push((gid, e.name.as_str(), &e.path));
            }
        }
        let parity = verify_font_raster_parity_by_gid(&font_bytes, &parity_samples, 128)?;
        if parity.sample_count > 0 && (parity.mean_iou < 0.95 || parity.min_iou < 0.85) {
            return Err(format!(
                "font raster parity below threshold for {out_label}: mean_iou={:.4}, min_iou={:.4} (worst={:?})",
                parity.mean_iou, parity.min_iou, parity.worst_glyph
            )
            .into());
        }
        println!(
            "  Verified {out_label}: format={}, {} glyphs, cmap={}, ivs={}, halfwidth={}, max_instr={}, draw_err=0, hinted_err=0, parity mean={:.4} min={:.4}",
            rep.outline_format,
            rep.num_glyphs,
            rep.cmap_mappings,
            rep.ivs_mappings,
            rep.halfwidth_glyphs,
            rep.max_size_of_instructions,
            parity.mean_iou,
            parity.min_iou,
        );
        if let Some(ref ch) = rep.cff_hinting {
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
                ch.std_vw,
            );
        }
        if let Some(ref v) = rep.vertical {
            println!(
                "    vert: vhea={}, vmtx={}, vorg={:?} (overrides={}, sorted={}), gsub_vert={}, scripts={:?}, invalid_targets={}",
                v.has_vhea,
                v.has_vmtx,
                v.vorg_default_y,
                v.vorg_override_count,
                v.vorg_sorted_ok,
                v.gsub_vert_count,
                v.gsub_scripts,
                v.gsub_invalid_target_gids,
            );
        }
        if let Some(ref g) = rep.gpos {
            println!(
                "    gpos: present={}, features={:?}, lookups={}, single={}, pair1={}, pair2={}, invalid_gids={}, os2_max_ctx={}",
                g.present,
                g.features,
                g.lookup_count,
                g.single_pos_subtables,
                g.pair_pos_format1_subtables,
                g.pair_pos_format2_subtables,
                g.invalid_gids,
                g.os2_max_context,
            );
        }
        verification_report = Some(rep);
        raster_parity_report = Some(parity);
    }

    let elapsed = t0.elapsed().as_secs_f64();
    println!(
        "Built {out_label} [{}, tt_hint={}, cff_hint={}] ({} glyphs, {} cmap, {} IVS, {} vert, {} bytes, {:.2}s)",
        format.volume_ext(),
        tt_hinting.as_str(),
        cff_hinting.as_str(),
        entries.len() + 1,
        expected_cmap_gids.len(),
        ivs_list.len(),
        vertical_subst_count,
        font_bytes.len(),
        elapsed
    );

    let fin_terminals = finish_terminals_changed.load(Ordering::Relaxed);
    let fin_feet = finish_feet_changed.load(Ordering::Relaxed);
    let fin_crossbar = finish_crossbar_changed.load(Ordering::Relaxed);
    if finish_opts.is_active() {
        println!(
            "    finish: mode={}, feet={}, crossbar={}, changed=(terminals={}, feet={}, crossbar={})",
            finish_opts.mode.as_str(),
            finish_opts.feet,
            finish_opts.crossbar,
            fin_terminals,
            fin_feet,
            fin_crossbar
        );
    }

    let substitution_summary = subst_builder.map(|sb| sb.finish(validation_diagnostics.to_vec()));
    let substituted_glyph_count = substitution_summary
        .as_ref()
        .map(|s| s.affected_glyph_count);

    let manifest = VolumeManifest {
        volume_name: volume_name.to_string(),
        style: match style {
            CliStyle::Mincho => "mincho".to_string(),
            CliStyle::Gothic => "gothic".to_string(),
        },
        format: format.volume_ext().to_string(),
        tt_hinting: tt_hinting.as_str().to_string(),
        cff_hinting: cff_hinting.as_str().to_string(),
        cff_keying: cff_keying.as_str().to_string(),
        cff_simplify,
        cff_subroutinize,
        finish_mode: finish_opts.mode.as_str().to_string(),
        finish_feet: finish_opts.feet,
        finish_crossbar: finish_opts.crossbar,
        finish_terminals_changed: fin_terminals,
        finish_feet_changed: fin_feet,
        finish_crossbar_changed: fin_crossbar,
        vertical_mode: vertical.as_str().to_string(),
        gpos_mode: gpos_mode.as_str().to_string(),
        latin_metrics: latin_metrics.as_str().to_string(),
        vertical_glyphs_added,
        vertical_subst_count,
        units_per_em: upem,
        set_kind: set_kind.to_string(),
        ttf_path: out_label,
        family_name: family_en,
        family_name_ja: family_ja,
        version_str,
        glyph_count: entries.len() + 1,
        character_glyph_count: entries.len(),
        empty_glyphs,
        cmap_count: expected_cmap_gids.len(),
        ivs_count: ivs_list.len(),
        halfwidth_glyphs,
        fullwidth_glyphs,
        zero_or_other_width_glyphs,
        versioned_history_glyphs,
        missing_ref_glyphs,
        overlap_removal_enabled: remove_overlaps,
        overlap_removed_count,
        overlap_fallback_count,
        overlap_fallback_samples,
        provenance_counts,
        substituted_glyph_count,
        substitution_summary,
        variable: false,
        variable_incompatible_parts: 0,
        file_bytes: font_bytes.len(),
        woff2_path,
        woff2_bytes,
        build_seconds: elapsed,
        verification: verification_report,
        raster_parity: raster_parity_report,
    };
    Ok((manifest, font_bytes))
}

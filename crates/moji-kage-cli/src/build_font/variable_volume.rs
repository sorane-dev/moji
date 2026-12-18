use std::collections::{BTreeMap, HashSet};
use std::fs;
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use kurbo::BezPath;
use moji_kage_font::{
    FontFormat, GlyphEntry, IvsMapping, TrueTypeHinting, VariableFontSpec, VariableGlyphEntry,
    build_variable_font, verify_font_raster_parity_by_gid, verify_font_with_gids,
};
use moji_kage_format::{
    ExpandResult, GlyphStore, MemoryGlyphStore, ProfileDiagnostic, ProfiledGlyphStore,
    ResolvedPartProfile, SubstitutionImpactBuilder, expand_glyph,
};
use rayon::prelude::*;

use crate::CliStyle;

use super::latin::adjust_variable_glyph_metrics_for_latin;
use super::targets::uses_versioned_history;
use super::vertical::collect_vertical_alternates_variable;
use super::{
    CliCffHinting, CliCffKeying, CliFontFormat, CliGposMode, CliLatinMetrics,
    CliVerticalMode, FontBuildOptions, GlyphTarget, VariableRenderConfig, VolumeManifest,
    maybe_write_woff2,
};

pub(super) struct RenderedVariableTarget {
    pub(super) target: GlyphTarget,
    pub(super) var_entry: VariableGlyphEntry,
    pub(super) used_history: bool,
    pub(super) missing_refs: bool,
    pub(super) empty_path: bool,
    pub(super) incompatible_parts: usize,
    pub(super) expanded: ExpandResult,
}

#[allow(clippy::too_many_arguments)]
pub(super) fn build_single_variable_volume_with_revision(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    active_profile: Option<&ResolvedPartProfile>,
    validation_diagnostics: &[ProfileDiagnostic],
    var_cfg: &VariableRenderConfig,
    style: CliStyle,
    format: CliFontFormat,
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
    out_path: Option<&Path>,
    targets: Vec<GlyphTarget>,
    unmatched_count: usize,
    family_en: String,
    family_ja: Option<String>,
    version_str: String,
    verify: bool,
    font_revision_override: Option<f64>,
) -> Result<(VolumeManifest, Vec<u8>), Box<dyn std::error::Error>> {
    let t0 = Instant::now();
    let total_targets = targets.len();
    let done = AtomicUsize::new(0);
    let finish_terminals_changed = AtomicUsize::new(0);
    let finish_feet_changed = AtomicUsize::new(0);
    let finish_crossbar_changed = AtomicUsize::new(0);
    let metrics = format.metrics();
    let upem = metrics.units_per_em;
    let out_label = out_path
        .map(|p| p.display().to_string())
        .unwrap_or_else(|| format!("(in-memory:{volume_name}-VF)"));
    let finish_opts = var_cfg.finish_options();

    println!(
        "Rendering {} {} VF ({}, {}, masters=300/400/500/700, finish={}(feet={},crossbar={}), cff_hinting={}, cff_keying={}, cff_simplify={}, cff_subr={}, vertical={}, gpos={}, latin={}) -> {}...",
        total_targets,
        volume_name,
        match style {
            CliStyle::Mincho => "mincho",
            CliStyle::Gothic => "gothic",
        },
        format.volume_ext(),
        finish_opts.mode.as_str(),
        finish_opts.feet,
        finish_opts.crossbar,
        cff_hinting.as_str(),
        cff_keying.as_str(),
        cff_simplify,
        cff_subroutinize,
        vertical.as_str(),
        gpos_mode.as_str(),
        latin_metrics.as_str(),
        out_label
    );

    let rendered: Vec<RenderedVariableTarget> = targets
        .into_par_iter()
        .map(|target| -> Result<RenderedVariableTarget, String> {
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
            let mut mm = var_cfg.render_masters(&exp);
            if mm.finish_terminals_changed > 0 {
                finish_terminals_changed.fetch_add(mm.finish_terminals_changed, Ordering::Relaxed);
            }
            if mm.finish_feet_changed > 0 {
                finish_feet_changed.fetch_add(mm.finish_feet_changed, Ordering::Relaxed);
            }
            if mm.finish_crossbar_changed > 0 {
                finish_crossbar_changed.fetch_add(mm.finish_crossbar_changed, Ordering::Relaxed);
            }
            let incompatible_parts = mm.fallback_parts;
            let def_idx = mm.default_index;
            let master_advances = adjust_variable_glyph_metrics_for_latin(
                &target,
                &mut mm.paths,
                def_idx,
                upem,
                metrics.ascender,
                latin_metrics,
            );
            let empty_path = mm.paths[def_idx].elements().is_empty();
            let def_entry = GlyphEntry {
                name: target.post_name.clone(),
                path: mm.paths[def_idx].clone(),
                codepoints: target.base_cps.clone(),
                advance_width: Some(master_advances[def_idx]),
                advance_height: Some(upem),
                has_overlaps: Some(true),
            };
            let var_entry = VariableGlyphEntry {
                default_entry: def_entry,
                master_paths: mm.paths,
                master_advances,
            };

            let n = done.fetch_add(1, Ordering::Relaxed) + 1;
            if n.is_multiple_of(10_000) || n == total_targets {
                println!("  {volume_name}-VF: rendered {n}/{total_targets}");
            }

            Ok(RenderedVariableTarget {
                target,
                var_entry,
                used_history,
                missing_refs,
                empty_path,
                incompatible_parts,
                expanded: exp,
            })
        })
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| -> Box<dyn std::error::Error> { e.into() })?;

    let mut var_entries: Vec<VariableGlyphEntry> = Vec::with_capacity(rendered.len());
    let mut default_entries: Vec<GlyphEntry> = Vec::with_capacity(rendered.len());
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
    let mut incompatible_parts = 0usize;
    let mut subst_builder =
        active_profile.map(|prof| SubstitutionImpactBuilder::new(prof, 12, false));

    if unmatched_count > 0 {
        provenance_counts.insert("unmatched_skipped".to_string(), unmatched_count);
    }

    for mut item in rendered {
        if let Some(ref mut sb) = subst_builder {
            sb.record(&item.target.kage_name, &item.expanded);
        }
        let gid = (var_entries.len() + 1) as u16;
        if !used_post_names.insert(item.var_entry.default_entry.name.clone()) {
            let mut cand = format!("{}.{gid}", item.var_entry.default_entry.name);
            let mut n = 1usize;
            while !used_post_names.insert(cand.clone()) {
                n += 1;
                cand = format!("{}.{gid}_{n}", item.var_entry.default_entry.name);
            }
            item.var_entry.default_entry.name = cand;
        }
        let post_nm = item.var_entry.default_entry.name.clone();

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
        incompatible_parts += item.incompatible_parts;

        let hw = upem / 2;
        match item.var_entry.default_entry.advance_width {
            Some(w) if w == hw => halfwidth_glyphs += 1,
            Some(w) if w == upem => fullwidth_glyphs += 1,
            None => fullwidth_glyphs += 1,
            Some(_) => zero_or_other_width_glyphs += 1,
        }

        let mut dedup_cps = Vec::new();
        for ch in item.var_entry.default_entry.codepoints {
            if seen_cps.insert(ch) {
                dedup_cps.push(ch);
                expected_cmap_gids.push((ch, gid));
            }
        }
        item.var_entry.default_entry.codepoints = dedup_cps;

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

        default_entries.push(item.var_entry.default_entry.clone());
        var_entries.push(item.var_entry);
    }

    let (vertical_substitutions, vertical_glyphs_added, vert_fin) = match vertical {
        CliVerticalMode::Auto => collect_vertical_alternates_variable(
            store,
            active_profile,
            var_cfg,
            upem,
            &mut var_entries,
            &mut default_entries,
            &mut used_post_names,
            &mut provenance_counts,
            &mut fullwidth_glyphs,
            &mut versioned_history_glyphs,
            &mut incompatible_parts,
        ),
        CliVerticalMode::None => (Vec::new(), 0, [0; 3]),
    };
    finish_terminals_changed.fetch_add(vert_fin[0], Ordering::Relaxed);
    finish_feet_changed.fetch_add(vert_fin[1], Ordering::Relaxed);
    finish_crossbar_changed.fetch_add(vert_fin[2], Ordering::Relaxed);
    let vertical_subst_count = vertical_substitutions.len();
    let gpos = match gpos_mode {
        CliGposMode::Auto => crate::gpos_gen::collect_gpos_spec(
            &default_entries,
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
    let font_opts = FontBuildOptions {
        weight_class: 400,
        family_name: family_en.clone(),
        style_name: "Regular".to_string(),
        family_name_ja: family_ja.clone(),
        style_name_ja: family_ja.as_ref().map(|_| "Regular".to_string()),
        version_str: version_str.clone(),
        metrics,
        panose,
        font_revision,
        has_overlaps: true,
        tt_hinting: TrueTypeHinting::None,
        cff_hinting: cff_hinting.cff_hinting(),
        cff_keying: cff_keying.cff_keying(),
        cff_simplify,
        cff_subroutinize,
        emit_vorg: true,
        vertical_substitutions,
        gpos,
        ..Default::default()
    };

    let vf_spec = VariableFontSpec::default_wght_300_700();
    let font_bytes = build_variable_font(
        &var_entries,
        &ivs_list,
        &font_opts,
        &vf_spec,
        format.font_format(),
    )?;
    if let Some(p) = out_path {
        if let Some(parent) = p.parent()
            && !parent.as_os_str().is_empty()
        {
            fs::create_dir_all(parent)?;
        }
        fs::write(p, &font_bytes)?;
    }

    let (woff2_path, woff2_bytes) = maybe_write_woff2(
        out_path,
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
                "variable font verification failed for {out_label}: cmap_failed={}, ivs_failed={}, draw_errors={}, hinted_draw_errors={}, non_finite={}",
                rep.checked_cmap_failed,
                rep.checked_ivs_failed,
                rep.outline_draw_errors,
                rep.hinted_draw_errors,
                rep.non_finite_coords
            )
            .into());
        }
        let vr = rep.variable.as_ref().ok_or_else(|| {
            format!("missing variable font tables (fvar/avar/STAT/HVAR) in {out_label}")
        })?;
        if vr.sampled_draw_errors > 0 || vr.sampled_non_finite_coords > 0 {
            return Err(format!(
                "variable font sweep verification failed for {out_label}: sampled_draw_errors={}, sampled_non_finite={}",
                vr.sampled_draw_errors, vr.sampled_non_finite_coords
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
                    "variable font vertical verification failed for {out_label}: has_vorg={} (expected {expect_vorg}), vorg_sorted_ok={}, gsub_invalid_targets={}",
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
                "variable font GPOS verification failed for {out_label}: invalid_gids={}, scripts_sorted={}, features_sorted={}, os2_max_context={} (valid={})",
                g.invalid_gids,
                g.scripts_sorted,
                g.features_sorted,
                g.os2_max_context,
                g.os2_max_context_valid
            )
            .into());
        }

        let non_empty: Vec<(u16, &GlyphEntry)> = default_entries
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
                "variable font raster parity below threshold for {out_label}: mean_iou={:.4}, min_iou={:.4} (worst={:?})",
                parity.mean_iou, parity.min_iou, parity.worst_glyph
            )
            .into());
        }
        println!(
            "  Verified {out_label}: format={}, {} glyphs, cmap={}, ivs={}, halfwidth={}, draw_err=0, hinted_err=0, parity mean={:.4} min={:.4}",
            rep.outline_format,
            rep.num_glyphs,
            rep.cmap_mappings,
            rep.ivs_mappings,
            rep.halfwidth_glyphs,
            parity.mean_iou,
            parity.min_iou,
        );
        println!(
            "    variable: axes={:?}, instances={}, avar={}, STAT={}, HVAR={}, VVAR={}, gvar={}, cff2={} (gsubrs={}, lsubrs={}), sampled_draw_err=0, incompatible_parts={incompatible_parts}",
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
        );
        verification_report = Some(rep);
        raster_parity_report = Some(parity);
    }

    let elapsed = t0.elapsed().as_secs_f64();
    println!(
        "Built {out_label} [VF {}, cff_hint={}, simplify={}, subr={}, incompatible_parts={incompatible_parts}] ({} glyphs, {} cmap, {} IVS, {} vert, {} bytes, {:.2}s)",
        format.volume_ext(),
        cff_hinting.as_str(),
        cff_simplify,
        cff_subroutinize,
        default_entries.len() + 1,
        expected_cmap_gids.len(),
        ivs_list.len(),
        vertical_subst_count,
        font_bytes.len(),
        elapsed
    );

    let substitution_summary = subst_builder.map(|sb| sb.finish(validation_diagnostics.to_vec()));
    let substituted_glyph_count = substitution_summary
        .as_ref()
        .map(|s| s.affected_glyph_count);

    let finish_opts = var_cfg.finish_options();
    let manifest = VolumeManifest {
        volume_name: volume_name.to_string(),
        style: match style {
            CliStyle::Mincho => "mincho".to_string(),
            CliStyle::Gothic => "gothic".to_string(),
        },
        format: format.volume_ext().to_string(),
        tt_hinting: "none".to_string(),
        cff_hinting: cff_hinting.as_str().to_string(),
        cff_keying: cff_keying.as_str().to_string(),
        cff_simplify,
        cff_subroutinize,
        finish_mode: finish_opts.mode.as_str().to_string(),
        finish_feet: finish_opts.feet,
        finish_crossbar: finish_opts.crossbar,
        finish_terminals_changed: finish_terminals_changed.load(Ordering::Relaxed),
        finish_feet_changed: finish_feet_changed.load(Ordering::Relaxed),
        finish_crossbar_changed: finish_crossbar_changed.load(Ordering::Relaxed),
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
        glyph_count: default_entries.len() + 1,
        character_glyph_count: default_entries.len(),
        empty_glyphs,
        cmap_count: expected_cmap_gids.len(),
        ivs_count: ivs_list.len(),
        halfwidth_glyphs,
        fullwidth_glyphs,
        zero_or_other_width_glyphs,
        versioned_history_glyphs,
        missing_ref_glyphs,
        overlap_removal_enabled: false,
        overlap_removed_count: 0,
        overlap_fallback_count: 0,
        overlap_fallback_samples: Vec::new(),
        provenance_counts,
        substituted_glyph_count,
        substitution_summary,
        variable: true,
        variable_incompatible_parts: incompatible_parts,
        file_bytes: font_bytes.len(),
        woff2_path,
        woff2_bytes,
        build_seconds: elapsed,
        verification: verification_report,
        raster_parity: raster_parity_report,
    };
    Ok((manifest, font_bytes))
}

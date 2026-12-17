//! TrueType `glyf` + `gvar` Variable Font builder with synchronized cubic-to-quadratic lowering
//! and IUP delta optimization across all masters.

use kurbo::{Affine, BezPath, CubicBez, ParamCurve, PathEl, Point, Shape, Vec2};
use write_fonts::FontBuilder;
use write_fonts::tables::glyf::{Bbox, GlyfLocaBuilder, Glyph, SimpleGlyph};
use write_fonts::tables::gvar::iup::iup_delta_optimize;
use write_fonts::tables::gvar::{GlyphDelta, GlyphDeltas, GlyphVariations, Gvar, Tent};
use write_fonts::tables::maxp::Maxp;
use write_fonts::tables::post::Post;
use write_fonts::types::{F2Dot14, GlyphId};

use crate::FontBuildError;
use crate::builder::{FontBuildOptions, build_shared_tables, notdef_kage_path};
use crate::metrics::FontMetrics;
use crate::variable::{
    VariableFontSpec, VariableGlyphEntry, append_variable_name_records, build_avar_table,
    build_fvar_table, build_hvar_table, build_stat_table, build_vvar_table,
};

#[inline]
fn is_finite_point(p: Point) -> bool {
    p.x.is_finite() && p.y.is_finite()
}

/// Convert synchronized cubic/quadratic KAGE `BezPath`s across `M` masters into interpolation-compatible
/// quadratic-only EM `BezPath`s (y-up, TrueType CW outer / CCW hole winding).
pub(crate) fn bezpaths_to_synced_quad_paths(
    name: &str,
    master_paths: &[BezPath],
    metrics: &FontMetrics,
    quad_tolerance_em: f64,
    default_idx: usize,
) -> Result<Vec<BezPath>, FontBuildError> {
    let m_count = master_paths.len();
    if m_count == 0 {
        return Ok(Vec::new());
    }
    let ref_idx = default_idx.min(m_count - 1);
    if master_paths.iter().all(|p| p.elements().is_empty()) {
        return Ok(vec![BezPath::new(); m_count]);
    }

    let scale = f64::from(metrics.units_per_em) / 200.0;
    let to_em = Affine::translate(Vec2::new(0.0, f64::from(metrics.ascender)))
        * Affine::scale_non_uniform(scale, -scale);

    let em_paths: Vec<BezPath> = master_paths
        .iter()
        .map(|p| {
            let mut ep = p.clone();
            ep.apply_affine(to_em);
            ep
        })
        .collect();

    let ref_len = em_paths[ref_idx].elements().len();
    let elements_compatible = em_paths.iter().all(|p| {
        let els = p.elements();
        els.len() == ref_len
            && els.iter().zip(em_paths[ref_idx].elements()).all(|(a, b)| {
                matches!(
                    (a, b),
                    (PathEl::MoveTo(_), PathEl::MoveTo(_))
                        | (PathEl::LineTo(_), PathEl::LineTo(_))
                        | (PathEl::QuadTo(..), PathEl::QuadTo(..))
                        | (PathEl::CurveTo(..), PathEl::CurveTo(..))
                        | (PathEl::ClosePath, PathEl::ClosePath)
                )
            })
    });

    if !elements_compatible {
        return Err(FontBuildError::InvalidGlyph {
            name: name.to_string(),
            reason: "master BezPaths have incompatible command topology".into(),
        });
    }

    let upem_scale = f64::from(metrics.units_per_em) / 1000.0;
    let tol = (quad_tolerance_em * upem_scale * 2.0)
        .max(quad_tolerance_em)
        .max(0.5);
    let mut quad_paths = vec![BezPath::new(); m_count];
    let mut sub_els: Vec<Vec<PathEl>> = vec![Vec::new(); m_count];
    let mut cursors = vec![Point::ZERO; m_count];
    let mut sub_starts = vec![Point::ZERO; m_count];
    let mut in_sub = false;

    let flush_sub = |els_by_m: &mut [Vec<PathEl>], starts: &[Point], out: &mut [BezPath]| {
        // Synchronized closing line drop based on reference master.
        while els_by_m.iter().enumerate().all(|(m, els)| {
            matches!(els.last(), Some(PathEl::LineTo(p)) if (*p - starts[m]).hypot() < 0.5)
        }) {
            for els in els_by_m.iter_mut() {
                els.pop();
            }
        }

        if els_by_m[ref_idx].len() < 3 {
            for els in els_by_m.iter_mut() {
                els.clear();
            }
            return;
        }
        let mut ref_sub = BezPath::new();
        for el in &els_by_m[ref_idx] {
            ref_sub.push(*el);
        }
        ref_sub.close_path();
        let area = ref_sub.area();
        let bb = ref_sub.bounding_box();
        if !area.is_finite()
            || area.abs() < 4.0
            || !bb.width().is_finite()
            || !bb.height().is_finite()
            || (bb.width() < 0.5 && bb.height() < 0.5)
        {
            for els in els_by_m.iter_mut() {
                els.clear();
            }
            return;
        }

        for m in 0..els_by_m.len() {
            for el in &els_by_m[m] {
                out[m].push(*el);
            }
            out[m].push(PathEl::ClosePath);
            els_by_m[m].clear();
        }
    };

    for idx in 0..ref_len {
        let ref_el = em_paths[ref_idx].elements()[idx];
        match ref_el {
            PathEl::MoveTo(_) => {
                if in_sub {
                    flush_sub(&mut sub_els, &sub_starts, &mut quad_paths);
                }
                for m in 0..m_count {
                    let PathEl::MoveTo(p) = em_paths[m].elements()[idx] else {
                        unreachable!()
                    };
                    if !is_finite_point(p) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite MoveTo coordinate".into(),
                        });
                    }
                    sub_els[m].push(PathEl::MoveTo(p));
                    cursors[m] = p;
                    sub_starts[m] = p;
                }
                in_sub = true;
            }
            PathEl::LineTo(_) => {
                for emp in &em_paths {
                    let PathEl::LineTo(p) = emp.elements()[idx] else {
                        unreachable!()
                    };
                    if !is_finite_point(p) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite LineTo coordinate".into(),
                        });
                    }
                }
                if !in_sub {
                    for m in 0..m_count {
                        let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        sub_els[m].push(PathEl::MoveTo(p));
                        sub_starts[m] = p;
                        cursors[m] = p;
                    }
                    in_sub = true;
                } else {
                    let skip_all = (0..m_count).all(|m| {
                        let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        (p - cursors[m]).hypot() < 0.5
                    });
                    if !skip_all {
                        for m in 0..m_count {
                            let PathEl::LineTo(p) = em_paths[m].elements()[idx] else {
                                unreachable!()
                            };
                            sub_els[m].push(PathEl::LineTo(p));
                            cursors[m] = p;
                        }
                    }
                }
            }
            PathEl::QuadTo(..) => {
                for m in 0..m_count {
                    let PathEl::QuadTo(p1, p2) = em_paths[m].elements()[idx] else {
                        unreachable!()
                    };
                    if !is_finite_point(p1) || !is_finite_point(p2) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite QuadTo coordinate".into(),
                        });
                    }
                    if !in_sub {
                        sub_els[m].push(PathEl::MoveTo(p2));
                        sub_starts[m] = p2;
                    } else {
                        sub_els[m].push(PathEl::QuadTo(p1, p2));
                    }
                    cursors[m] = p2;
                }
                in_sub = true;
            }
            PathEl::CurveTo(..) => {
                for emp in &em_paths {
                    let PathEl::CurveTo(p1, p2, p3) = emp.elements()[idx] else {
                        unreachable!()
                    };
                    if !is_finite_point(p1) || !is_finite_point(p2) || !is_finite_point(p3) {
                        return Err(FontBuildError::InvalidGlyph {
                            name: name.to_string(),
                            reason: "non-finite CurveTo coordinate".into(),
                        });
                    }
                }
                if !in_sub {
                    for m in 0..m_count {
                        let PathEl::CurveTo(_, _, p3) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        sub_els[m].push(PathEl::MoveTo(p3));
                        sub_starts[m] = p3;
                        cursors[m] = p3;
                    }
                    in_sub = true;
                } else {
                    // Synchronize equal-parameter cubic subdivision count k = max_m(k_m) across all masters.
                    let mut max_splits = 1usize;
                    for m in 0..m_count {
                        let PathEl::CurveTo(p1, p2, p3) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        let err = (cursors[m].to_vec2() - p1.to_vec2() * 3.0 + p2.to_vec2() * 3.0
                            - p3.to_vec2())
                        .hypot();
                        let splits = ((err / (62.3538 * tol)).cbrt().ceil() as usize).clamp(1, 8);
                        max_splits = max_splits.max(splits);
                    }
                    for m in 0..m_count {
                        let PathEl::CurveTo(p1, p2, p3) = em_paths[m].elements()[idx] else {
                            unreachable!()
                        };
                        let cb = CubicBez::new(cursors[m], p1, p2, p3);
                        for s in 0..max_splits {
                            let t0 = s as f64 / max_splits as f64;
                            let t1 = (s + 1) as f64 / max_splits as f64;
                            let sub = cb.subsegment(t0..t1);
                            let q_ctrl0 = sub.p0.lerp(sub.p1, 0.75);
                            let q_ctrl1 = sub.p3.lerp(sub.p2, 0.75);
                            let q_mid = q_ctrl0.midpoint(q_ctrl1);
                            sub_els[m].push(PathEl::QuadTo(q_ctrl0, q_mid));
                            sub_els[m].push(PathEl::QuadTo(q_ctrl1, sub.p3));
                        }
                        cursors[m] = p3;
                    }
                }
            }
            PathEl::ClosePath => {
                if in_sub {
                    flush_sub(&mut sub_els, &sub_starts, &mut quad_paths);
                    in_sub = false;
                }
            }
        }
    }

    if in_sub {
        flush_sub(&mut sub_els, &sub_starts, &mut quad_paths);
    }

    Ok(quad_paths)
}

#[allow(clippy::too_many_arguments)]
fn compile_variable_glyph(
    gid: u16,
    name: &str,
    master_paths: &[BezPath],
    master_advances: &[u16],
    ah: u16,
    metrics: &FontMetrics,
    quad_tolerance_em: f64,
    has_overlaps: bool,
    spec: &VariableFontSpec,
) -> Result<(Glyph, GlyphVariations), FontBuildError> {
    let def_idx = spec.default_master_index;
    let quad_paths = bezpaths_to_synced_quad_paths(
        name,
        master_paths,
        metrics,
        quad_tolerance_em,
        def_idx,
    )?;

    let def_aw = i32::from(master_advances[def_idx]);
    let asc = f64::from(metrics.ascender);
    let phantom_coords = [
        Point::new(0.0, 0.0),
        Point::new(f64::from(def_aw), 0.0),
        Point::new(0.0, asc),
        Point::new(0.0, asc - f64::from(ah)),
    ];

    if quad_paths[def_idx].elements().is_empty() {
        let mut tuple_vars = Vec::new();
        for region in &spec.regions {
            let m = region.master_index;
            let dx_aw = i32::from(master_advances[m]) - def_aw;
            if dx_aw == 0 {
                continue;
            }
            let deltas = vec![
                GlyphDelta::optional(0, 0),
                GlyphDelta::required(dx_aw as i16, 0),
                GlyphDelta::optional(0, 0),
                GlyphDelta::optional(0, 0),
            ];
            let tent = Tent::new(
                F2Dot14::from_f32(region.peak),
                Some((F2Dot14::from_f32(region.start), F2Dot14::from_f32(region.end))),
            );
            tuple_vars.push(GlyphDeltas::new(vec![tent], deltas));
        }
        return Ok((Glyph::Empty, GlyphVariations::new(GlyphId::new(gid.into()), tuple_vars)));
    }

    let mut simple_masters = SimpleGlyph::interpolatable_glyphs_from_bezpaths(&quad_paths).map_err(
        |e| FontBuildError::InvalidGlyph {
            name: name.to_string(),
            reason: format!("interpolatable SimpleGlyph build: {e:?}"),
        },
    )?;

    let mut default_sg = simple_masters[def_idx].clone();
    default_sg.overlaps = has_overlaps;
    default_sg.recompute_bounding_box();

    let mut def_points: Vec<Point> = Vec::new();
    let mut contour_ends: Vec<usize> = Vec::with_capacity(default_sg.contours.len());
    for c in &default_sg.contours {
        for pt in c.iter() {
            def_points.push(Point::new(f64::from(pt.x), f64::from(pt.y)));
        }
        contour_ends.push(def_points.len() - 1);
    }
    let mut iup_coords = def_points.clone();
    iup_coords.extend_from_slice(&phantom_coords);

    let master_flat_points: Vec<Vec<(i16, i16)>> = simple_masters
        .iter_mut()
        .map(|sg| {
            sg.contours
                .iter()
                .flat_map(|c| c.iter().map(|pt| (pt.x, pt.y)))
                .collect()
        })
        .collect();

    let mut tuple_vars = Vec::with_capacity(spec.regions.len());
    for region in &spec.regions {
        let m = region.master_index;
        let dx_aw = i32::from(master_advances[m]) - def_aw;
        let pts_m = &master_flat_points[m];
        let mut raw_deltas = Vec::with_capacity(pts_m.len() + 4);
        let mut any_nonzero = dx_aw != 0;
        for (idx, p_def) in default_sg
            .contours
            .iter()
            .flat_map(|c| c.iter())
            .enumerate()
        {
            let (mx, my) = pts_m[idx];
            let dx = i32::from(mx) - i32::from(p_def.x);
            let dy = i32::from(my) - i32::from(p_def.y);
            if dx != 0 || dy != 0 {
                any_nonzero = true;
            }
            raw_deltas.push(Vec2::new(f64::from(dx), f64::from(dy)));
        }
        if !any_nonzero {
            continue;
        }
        raw_deltas.push(Vec2::ZERO);
        raw_deltas.push(Vec2::new(f64::from(dx_aw), 0.0));
        raw_deltas.push(Vec2::ZERO);
        raw_deltas.push(Vec2::ZERO);

        let iup_tol = (f64::from(metrics.units_per_em) / 1000.0 * 1.5).max(0.5);
        let opt_deltas = iup_delta_optimize(raw_deltas.clone(), iup_coords.clone(), iup_tol, &contour_ends)
            .unwrap_or_else(|_| {
                raw_deltas
                    .iter()
                    .map(|d| GlyphDelta::required(d.x.round() as i16, d.y.round() as i16))
                    .collect()
            });
        let tent = Tent::new(
            F2Dot14::from_f32(region.peak),
            Some((F2Dot14::from_f32(region.start), F2Dot14::from_f32(region.end))),
        );
        tuple_vars.push(GlyphDeltas::new(vec![tent], opt_deltas));
    }

    Ok((
        Glyph::Simple(default_sg),
        GlyphVariations::new(GlyphId::new(gid.into()), tuple_vars),
    ))
}

/// Compile a TrueType Variable Font (`.ttf` with `glyf`, `loca`, `gvar`, `fvar`, `avar`, `STAT`, `HVAR`).
pub fn build_variable_ttf(
    entries: &[VariableGlyphEntry],
    ivs_mappings: &[crate::builder::IvsMapping],
    options: &FontBuildOptions,
    spec: &VariableFontSpec,
) -> Result<Vec<u8>, FontBuildError> {
    let total_glyphs = 1 + entries.len();
    if total_glyphs > u16::MAX as usize {
        return Err(FontBuildError::TooManyGlyphs {
            count: total_glyphs,
        });
    }

    let m = &options.metrics;
    let m_count = spec.master_weights.len();
    let notdef_paths = vec![notdef_kage_path(); m_count];
    let notdef_advs = vec![m.default_advance_width; m_count];
    let (notdef_glyph, notdef_vars) = compile_variable_glyph(
        0,
        ".notdef",
        &notdef_paths,
        &notdef_advs,
        m.default_advance_height,
        m,
        options.quad_tolerance_em,
        false,
        spec,
    )?;

    let compile_entry = |idx: usize, entry: &VariableGlyphEntry| -> Result<(Glyph, GlyphVariations), FontBuildError> {
        let gid = (idx + 1) as u16;
        let has_overlaps = entry.default_entry.has_overlaps.unwrap_or(options.has_overlaps);
        let ah = entry
            .default_entry
            .advance_height
            .unwrap_or(m.default_advance_height);
        compile_variable_glyph(
            gid,
            &entry.default_entry.name,
            &entry.master_paths,
            &entry.master_advances,
            ah,
            m,
            options.quad_tolerance_em,
            has_overlaps,
            spec,
        )
    };

    #[cfg(feature = "parallel")]
    let compiled: Vec<(Glyph, GlyphVariations)> = {
        use rayon::prelude::*;
        entries
            .par_iter()
            .enumerate()
            .map(|(i, e)| compile_entry(i, e))
            .collect::<Result<Vec<_>, _>>()?
    };

    #[cfg(not(feature = "parallel"))]
    let compiled: Vec<(Glyph, GlyphVariations)> = entries
        .iter()
        .enumerate()
        .map(|(i, e)| compile_entry(i, e))
        .collect::<Result<Vec<_>, _>>()?;

    let mut glyf_builder = GlyfLocaBuilder::new();
    glyf_builder
        .add_glyph(&notdef_glyph)
        .map_err(|e| FontBuildError::Build(format!("adding .notdef: {e}")))?;

    let mut glyph_variations = Vec::with_capacity(total_glyphs);
    glyph_variations.push(notdef_vars);

    let mut max_points: u16 = 8;
    let mut max_contours: u16 = 2;
    let mut glyph_bboxes: Vec<Option<Bbox>> = Vec::with_capacity(entries.len());
    let mut per_gid_advances: Vec<Vec<u16>> = Vec::with_capacity(total_glyphs);
    per_gid_advances.push(notdef_advs);

    for (entry, (glyph, gvar)) in entries.iter().zip(compiled) {
        if let Glyph::Simple(ref sg) = glyph {
            let pts: usize = sg.contours.iter().map(|c| c.iter().count()).sum();
            max_points = max_points.max(pts.min(usize::from(u16::MAX)) as u16);
            max_contours = max_contours.max(sg.contours.len().min(usize::from(u16::MAX)) as u16);
        }
        glyf_builder
            .add_glyph(&glyph)
            .map_err(|e| FontBuildError::Build(format!("adding '{}': {e}", entry.default_entry.name)))?;
        glyph_bboxes.push(glyph.bbox());
        glyph_variations.push(gvar);
        per_gid_advances.push(entry.master_advances.clone());
    }

    let (glyf, loca, loca_format) = glyf_builder.build();
    let default_entries: Vec<_> = entries.iter().map(|e| e.default_entry.clone()).collect();
    let mut shared = build_shared_tables(
        &default_entries,
        ivs_mappings,
        options,
        notdef_glyph.bbox(),
        &glyph_bboxes,
        loca_format as i16,
    )?;

    let name_ids = append_variable_name_records(&mut shared.name, &shared.ps_name, spec);
    let fvar = build_fvar_table(spec, &name_ids);
    let avar = build_avar_table(spec);
    let stat = build_stat_table(spec, &name_ids);
    let hvar = build_hvar_table(spec, &per_gid_advances);
    let vvar = build_vvar_table();
    let gvar = Gvar::new(glyph_variations, 1)
        .map_err(|e| FontBuildError::Build(format!("gvar: {e}")))?;

    let num_glyphs = total_glyphs as u16;
    let mut maxp = Maxp::new(num_glyphs);
    maxp.max_points = Some(max_points);
    maxp.max_contours = Some(max_contours);
    maxp.max_composite_points = Some(0);
    maxp.max_composite_contours = Some(0);
    maxp.max_zones = Some(2);
    maxp.max_twilight_points = Some(0);
    maxp.max_storage = Some(0);
    maxp.max_function_defs = Some(0);
    maxp.max_instruction_defs = Some(0);
    maxp.max_stack_elements = Some(0);
    maxp.max_size_of_instructions = Some(0);
    maxp.max_component_elements = Some(0);
    maxp.max_component_depth = Some(0);

    let post_refs: Vec<&str> = shared.glyph_order.iter().map(String::as_str).collect();
    let post = Post::new_v2(post_refs);

    let mut builder = FontBuilder::new();
    builder
        .add_table(&shared.head)
        .map_err(|e| FontBuildError::Build(format!("head: {e}")))?
        .add_table(&shared.hhea)
        .map_err(|e| FontBuildError::Build(format!("hhea: {e}")))?
        .add_table(&maxp)
        .map_err(|e| FontBuildError::Build(format!("maxp: {e}")))?
        .add_table(&shared.os2)
        .map_err(|e| FontBuildError::Build(format!("OS/2: {e}")))?
        .add_table(&shared.hmtx)
        .map_err(|e| FontBuildError::Build(format!("hmtx: {e}")))?
        .add_table(&shared.vhea)
        .map_err(|e| FontBuildError::Build(format!("vhea: {e}")))?
        .add_table(&shared.vmtx)
        .map_err(|e| FontBuildError::Build(format!("vmtx: {e}")))?
        .add_table(&shared.cmap)
        .map_err(|e| FontBuildError::Build(format!("cmap: {e}")))?
        .add_table(&loca)
        .map_err(|e| FontBuildError::Build(format!("loca: {e}")))?
        .add_table(&glyf)
        .map_err(|e| FontBuildError::Build(format!("glyf: {e}")))?
        .add_table(&shared.name)
        .map_err(|e| FontBuildError::Build(format!("name: {e}")))?
        .add_table(&post)
        .map_err(|e| FontBuildError::Build(format!("post: {e}")))?
        .add_table(&fvar)
        .map_err(|e| FontBuildError::Build(format!("fvar: {e}")))?
        .add_table(&avar)
        .map_err(|e| FontBuildError::Build(format!("avar: {e}")))?
        .add_table(&stat)
        .map_err(|e| FontBuildError::Build(format!("STAT: {e}")))?
        .add_table(&hvar)
        .map_err(|e| FontBuildError::Build(format!("HVAR: {e}")))?
        .add_table(&vvar)
        .map_err(|e| FontBuildError::Build(format!("VVAR: {e}")))?
        .add_table(&gvar)
        .map_err(|e| FontBuildError::Build(format!("gvar: {e}")))?;

    if let Some(ref gsub) = shared.gsub {
        builder
            .add_table(gsub)
            .map_err(|e| FontBuildError::Build(format!("GSUB: {e}")))?;
    }
    if let Some(ref gpos) = shared.gpos {
        builder
            .add_table(gpos)
            .map_err(|e| FontBuildError::Build(format!("GPOS: {e}")))?;
    }

    Ok(builder.build())
}

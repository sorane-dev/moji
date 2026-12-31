#[cfg(feature = "verify-raster")]
use std::collections::HashMap;
use std::collections::HashSet;

use read_fonts::tables::gsub::{SingleSubst, SubstitutionSubtables};
use read_fonts::types::{MajorMinor, NameId, Tag, Version16Dot16};
use read_fonts::{FontRef, TableProvider};
use serde::Serialize;
use skrifa::MetadataProvider;
use skrifa::charmap::MapVariant;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{
    DrawSettings, Engine, HintingInstance, HintingOptions, OutlinePen, SmoothMode,
};

use crate::FontBuildError;
use crate::builder::IvsMapping;

/// Per-FD Private DICT and LocalSubr summary inside a CFF `FDArray` (or single Name-keyed FD).
#[derive(Debug, Clone, Serialize)]
pub struct CffFdPrivateSummary {
    pub fd_index: usize,
    pub language_group: Option<i32>,
    pub std_hw: Option<i32>,
    pub std_vw: Option<i32>,
    pub local_subrs: usize,
}

/// CFF hinting, keyspace, FD, and subroutine diagnostics parsed from `CFF `.
#[derive(Debug, Clone, Serialize)]
pub struct CffHintingReport {
    #[serde(default)]
    pub is_cid: bool,
    #[serde(default)]
    pub fd_count: usize,
    #[serde(default)]
    pub global_subrs: usize,
    #[serde(default)]
    pub local_subrs_total: usize,
    pub language_group: Option<i32>,
    pub blue_values: Vec<i32>,
    pub std_hw: Option<i32>,
    pub std_vw: Option<i32>,
    pub stem_snap_h: Vec<i32>,
    pub stem_snap_v: Vec<i32>,
    pub hinted_glyphs: usize,
    pub total_h_stems: usize,
    pub total_v_stems: usize,
    pub hintmask_glyphs: usize,
    pub cntrmask_glyphs: usize,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub fd_private_dicts: Vec<CffFdPrivateSummary>,
}

/// Structural diagnostics for vertical writing tables (`vhea`/`VHEA`, `vmtx`/`VMTX`, `VORG`, `GSUB` `vert`).
#[derive(Debug, Clone, Serialize)]
pub struct VerticalTableReport {
    pub has_vhea: bool,
    pub vhea_num_long_ver_metrics: u32,
    pub has_vmtx: bool,
    pub has_vorg: bool,
    pub vorg_default_y: Option<i16>,
    pub vorg_override_count: usize,
    pub vorg_sorted_ok: bool,
    pub has_gsub: bool,
    pub gsub_vert_count: usize,
    #[serde(default)]
    pub gsub_jp90_count: usize,
    pub gsub_scripts: Vec<String>,
    pub gsub_invalid_target_gids: usize,
}

/// Structural and multi-weight outline diagnostics for OpenType variable fonts (`fvar`).
#[derive(Debug, Clone, Serialize)]
pub struct VariableFontReport {
    pub axes: Vec<String>,
    pub instance_count: usize,
    pub has_avar: bool,
    pub has_stat: bool,
    pub has_hvar: bool,
    pub has_vvar: bool,
    pub has_gvar: bool,
    #[serde(default)]
    pub has_varc: bool,
    #[serde(default)]
    pub varc_glyph_count: usize,
    pub has_cff2: bool,
    #[serde(default)]
    pub cff2_global_subrs: usize,
    #[serde(default)]
    pub cff2_local_subrs_total: usize,
    pub sampled_weights: Vec<f32>,
    pub sampled_draw_errors: usize,
    pub sampled_non_finite_coords: usize,
}

/// Structural, table, outline, and mapping verification report for a built TTF or OTF font.
#[derive(Debug, Clone, Serialize)]
pub struct FontVerificationReport {
    pub outline_format: String,
    pub num_glyphs: u32,
    pub non_empty_glyphs: usize,
    pub empty_glyphs: usize,
    pub cmap_mappings: usize,
    pub ivs_mappings: usize,
    pub checked_cmap_ok: usize,
    pub checked_cmap_failed: usize,
    pub checked_ivs_ok: usize,
    pub checked_ivs_failed: usize,
    pub outline_draw_errors: usize,
    pub non_finite_coords: usize,
    pub max_points: u16,
    pub max_contours: u16,
    pub max_size_of_instructions: u16,
    pub hinted_draw_errors: usize,
    pub total_contours: usize,
    pub total_commands: usize,
    pub total_cubic_commands: usize,
    pub total_quad_commands: usize,
    pub halfwidth_glyphs: usize,
    pub fullwidth_glyphs: usize,
    pub other_width_glyphs: usize,
    pub units_per_em: u16,
    pub os2_unicode_ranges: [u32; 4],
    pub family_names: Vec<String>,
    pub file_bytes: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cff_hinting: Option<CffHintingReport>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub vertical: Option<VerticalTableReport>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gpos: Option<GposTableReport>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub variable: Option<VariableFontReport>,
}

/// Verification report for an OpenType / TrueType font collection (`.otc` / `.ttc`).
#[derive(Debug, Clone, Serialize)]
pub struct CollectionVerificationReport {
    pub file_bytes: usize,
    pub num_faces: usize,
    pub total_glyphs: usize,
    pub faces: Vec<FontVerificationReport>,
}

#[derive(Default)]
struct StatsPen {
    contours: usize,
    commands: usize,
    cubics: usize,
    quads: usize,
    non_finite: usize,
}

impl StatsPen {
    #[inline]
    fn check(&mut self, x: f32, y: f32) {
        if !x.is_finite() || !y.is_finite() {
            self.non_finite += 1;
        }
    }
}

impl OutlinePen for StatsPen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.check(x, y);
        self.contours += 1;
        self.commands += 1;
    }

    fn line_to(&mut self, x: f32, y: f32) {
        self.check(x, y);
        self.commands += 1;
    }

    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.check(cx0, cy0);
        self.check(x, y);
        self.quads += 1;
        self.commands += 1;
    }

    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.check(cx0, cy0);
        self.check(cx1, cy1);
        self.check(x, y);
        self.cubics += 1;
        self.commands += 1;
    }

    fn close(&mut self) {
        self.commands += 1;
    }
}

struct GlyphInspectStats {
    non_empty: bool,
    contours: usize,
    commands: usize,
    cubics: usize,
    quads: usize,
    draw_err: bool,
    hinted_draw_err: bool,
    non_finite: usize,
}

fn inspect_glyph(
    outlines: &skrifa::outline::OutlineGlyphCollection<'_>,
    hinter: Option<&HintingInstance>,
    gid_u32: u32,
) -> GlyphInspectStats {
    let gid = skrifa::GlyphId::new(gid_u32);
    let Some(og) = outlines.get(gid) else {
        return GlyphInspectStats {
            non_empty: false,
            contours: 0,
            commands: 0,
            cubics: 0,
            quads: 0,
            draw_err: false,
            hinted_draw_err: false,
            non_finite: 0,
        };
    };
    let mut pen = StatsPen::default();
    let draw_err = og
        .draw(
            DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
            &mut pen,
        )
        .is_err();
    let mut non_finite = pen.non_finite;
    let hinted_draw_err = if let Some(h) = hinter {
        let mut hpen = StatsPen::default();
        let herr = og.draw(DrawSettings::hinted(h, false), &mut hpen).is_err();
        non_finite += hpen.non_finite;
        herr
    } else {
        false
    };
    GlyphInspectStats {
        non_empty: pen.contours > 0,
        contours: pen.contours,
        commands: pen.commands,
        cubics: pen.cubics,
        quads: pen.quads,
        draw_err,
        hinted_draw_err,
        non_finite,
    }
}

enum CmapExpectation<'a> {
    ByName {
        expected_cmap: &'a [(char, &'a str)],
        expected_ivs: &'a [IvsMapping],
    },
    ByGid {
        expected_cmap: &'a [(char, u16)],
        expected_ivs: &'a [(char, char, u16)],
    },
}

/// Validate SFNT tables (either `glyf` TTF or `CFF ` OTF), every glyph outline via `skrifa`,
/// and expected `cmap`/IVS mappings by glyph name (for TTF / Name-keyed OTF).
pub fn verify_font(
    font_bytes: &[u8],
    expected_cmap: &[(char, &str)],
    expected_ivs: &[IvsMapping],
) -> Result<FontVerificationReport, FontBuildError> {
    let font =
        FontRef::new(font_bytes).map_err(|e| FontBuildError::Build(format!("FontRef: {e}")))?;
    verify_font_ref(
        &font,
        font_bytes.len(),
        CmapExpectation::ByName {
            expected_cmap,
            expected_ivs,
        },
    )
}

/// Validate SFNT tables, every glyph outline via `skrifa`, and exact `cmap`/IVS GIDs
/// (works identically for TTF, Name-keyed OTF, and CID-keyed OTF).
pub fn verify_font_with_gids(
    font_bytes: &[u8],
    expected_cmap: &[(char, u16)],
    expected_ivs: &[(char, char, u16)],
) -> Result<FontVerificationReport, FontBuildError> {
    let font =
        FontRef::new(font_bytes).map_err(|e| FontBuildError::Build(format!("FontRef: {e}")))?;
    verify_font_ref(
        &font,
        font_bytes.len(),
        CmapExpectation::ByGid {
            expected_cmap,
            expected_ivs,
        },
    )
}

pub(crate) fn verify_font_ref_basic(
    font: &FontRef<'_>,
    file_bytes: usize,
) -> Result<FontVerificationReport, FontBuildError> {
    verify_font_ref(
        font,
        file_bytes,
        CmapExpectation::ByGid {
            expected_cmap: &[],
            expected_ivs: &[],
        },
    )
}

/// Verify every SFNT face inside an OpenType/TrueType collection (`.otc` / `.ttc`).
pub fn verify_collection(bytes: &[u8]) -> Result<CollectionVerificationReport, FontBuildError> {
    let collection = read_fonts::CollectionRef::new(bytes)
        .map_err(|e| FontBuildError::Build(format!("CollectionRef: {e}")))?;
    let num_faces = collection.len() as usize;
    if num_faces == 0 {
        return Err(FontBuildError::Build(
            "SFNT collection contains zero faces".into(),
        ));
    }
    let mut faces = Vec::with_capacity(num_faces);
    let mut total_glyphs = 0usize;
    for (idx, face_res) in collection.iter().enumerate() {
        let face = face_res
            .map_err(|e| FontBuildError::Build(format!("Collection face {idx}: {e}")))?;
        let rep = verify_font_ref_basic(&face, bytes.len())
            .map_err(|e| FontBuildError::Build(format!("Collection face {idx}: {e}")))?;
        total_glyphs += rep.num_glyphs as usize;
        faces.push(rep);
    }
    Ok(CollectionVerificationReport {
        file_bytes: bytes.len(),
        num_faces,
        total_glyphs,
        faces,
    })
}

fn verify_font_ref(
    font: &FontRef<'_>,
    file_bytes: usize,
    expectation: CmapExpectation<'_>,
) -> Result<FontVerificationReport, FontBuildError> {
    let head = font
        .head()
        .map_err(|e| FontBuildError::Build(format!("head table: {e}")))?;
    let _hhea = font
        .selected_hhea()
        .map_err(|e| FontBuildError::Build(format!("hhea/HHEA table: {e}")))?;
    let maxp = font
        .selected_maxp()
        .map_err(|e| FontBuildError::Build(format!("maxp/MAXP table: {e}")))?;
    let os2 = font
        .os2()
        .map_err(|e| FontBuildError::Build(format!("OS/2 table: {e}")))?;
    if font.data_for_tag(Tag::new(b"HMTX")).is_some() {
        font.hmtx_extended()
            .map(|_| ())
            .map_err(|e| FontBuildError::Build(format!("HMTX table: {e}")))?;
    } else {
        font.hmtx()
            .map(|_| ())
            .map_err(|e| FontBuildError::Build(format!("hmtx table: {e}")))?;
    }
    let _vhea = font
        .selected_vhea()
        .map_err(|e| FontBuildError::Build(format!("vhea/VHEA table: {e}")))?;
    if font.data_for_tag(Tag::new(b"VMTX")).is_some() {
        font.vmtx_extended()
            .map(|_| ())
            .map_err(|e| FontBuildError::Build(format!("VMTX table: {e}")))?;
    } else {
        font.vmtx()
            .map(|_| ())
            .map_err(|e| FontBuildError::Build(format!("vmtx table: {e}")))?;
    }
    let post = font
        .post()
        .map_err(|e| FontBuildError::Build(format!("post table: {e}")))?;
    let name_tbl = font
        .name()
        .map_err(|e| FontBuildError::Build(format!("name table: {e}")))?;

    let is_cff1 = font.cff().is_ok();
    let is_cff2 = font.cff2().is_ok();
    let is_cff = is_cff1 || is_cff2;
    let outline_format = if is_cff {
        if post.version() != Version16Dot16::VERSION_3_0 {
            return Err(FontBuildError::Build(format!(
                "CFF font expects post version 3.0, found {:?}",
                post.version()
            )));
        }
        if maxp.version() != Version16Dot16::VERSION_0_5 {
            return Err(FontBuildError::Build(format!(
                "CFF font expects maxp version 0.5, found {:?}",
                maxp.version()
            )));
        }
        if is_cff2 {
            "cff2".to_string()
        } else {
            "cff".to_string()
        }
    } else {
        let (_glyf, _loca) = font
            .selected_glyf_loca(None)
            .map_err(|e| FontBuildError::Build(format!("glyf/GLYF+loca/LOCA table: {e}")))?;
        if font.data_for_tag(Tag::new(b"GLYF")).is_some() {
            "GLYF".to_string()
        } else {
            "glyf".to_string()
        }
    };

    let num_glyphs = maxp.num_glyphs();
    let units_per_em = head.units_per_em();
    let os2_unicode_ranges = [
        os2.ul_unicode_range_1(),
        os2.ul_unicode_range_2(),
        os2.ul_unicode_range_3(),
        os2.ul_unicode_range_4(),
    ];

    let str_data = name_tbl.string_data();
    let mut seen_families = HashSet::new();
    let mut family_names = Vec::new();
    for rec in name_tbl.name_record() {
        if rec.name_id() == NameId::FAMILY_NAME
            && let Ok(ns) = rec.string(str_data)
        {
            let s: String = ns.chars().collect();
            if !s.is_empty() && seen_families.insert(s.clone()) {
                family_names.push(s);
            }
        }
    }

    let cff_is_cid = font
        .cff()
        .ok()
        .and_then(|c| {
            read_fonts::ps::cff::CffFontRef::new_cff(
                c.offset_data().as_bytes(),
                0,
                Some(i32::from(units_per_em)),
            )
            .ok()
        })
        .is_some_and(|r| r.is_cid());
    let no_glyph_names = cff_is_cid || is_cff2;

    let charmap = font.charmap();
    let cmap_mappings = charmap.mappings().count();
    let ivs_mappings = charmap.variant_mappings().count();
    let glyph_names = font.glyph_names();

    let mut checked_cmap_ok = 0usize;
    let mut checked_cmap_failed = 0usize;
    let mut checked_ivs_ok = 0usize;
    let mut checked_ivs_failed = 0usize;

    match expectation {
        CmapExpectation::ByName {
            expected_cmap,
            expected_ivs,
        } => {
            for &(ch, expected_name) in expected_cmap {
                if let Some(gid) = charmap.map(ch) {
                    let ok = if no_glyph_names {
                        let _ = expected_name;
                        gid != skrifa::GlyphId::NOTDEF && gid.to_u32() < num_glyphs
                    } else {
                        glyph_names
                            .get(gid)
                            .is_some_and(|nm| nm.as_str() == expected_name)
                    };
                    if ok {
                        checked_cmap_ok += 1;
                    } else {
                        checked_cmap_failed += 1;
                    }
                } else {
                    checked_cmap_failed += 1;
                }
            }

            for ivs in expected_ivs {
                let resolved = match charmap.map_variant(ivs.base, ivs.selector) {
                    Some(MapVariant::UseDefault) => charmap.map(ivs.base),
                    Some(MapVariant::Variant(g)) => Some(g),
                    None => None,
                };
                if let Some(gid) = resolved {
                    let ok = if no_glyph_names {
                        gid != skrifa::GlyphId::NOTDEF && gid.to_u32() < num_glyphs
                    } else {
                        glyph_names
                            .get(gid)
                            .is_some_and(|nm| nm.as_str() == ivs.glyph_name)
                    };
                    if ok {
                        checked_ivs_ok += 1;
                    } else {
                        checked_ivs_failed += 1;
                    }
                } else {
                    checked_ivs_failed += 1;
                }
            }
        }
        CmapExpectation::ByGid {
            expected_cmap,
            expected_ivs,
        } => {
            for &(ch, expected_gid) in expected_cmap {
                if let Some(gid) = charmap.map(ch)
                    && gid.to_u32() == u32::from(expected_gid)
                {
                    checked_cmap_ok += 1;
                } else {
                    checked_cmap_failed += 1;
                }
            }

            for &(base, selector, expected_gid) in expected_ivs {
                let resolved = match charmap.map_variant(base, selector) {
                    Some(MapVariant::UseDefault) => charmap.map(base),
                    Some(MapVariant::Variant(g)) => Some(g),
                    None => None,
                };
                if let Some(gid) = resolved
                    && gid.to_u32() == u32::from(expected_gid)
                {
                    checked_ivs_ok += 1;
                } else {
                    checked_ivs_failed += 1;
                }
            }
        }
    }

    let glyph_metrics = font.glyph_metrics(Size::unscaled(), LocationRef::default());
    let mut halfwidth_glyphs = 0usize;
    let mut fullwidth_glyphs = 0usize;
    let mut other_width_glyphs = 0usize;
    let hw_cap = f32::from(units_per_em / 2);
    let fw_target = f32::from(units_per_em);
    for gid_u32 in 1..num_glyphs {
        let adv = glyph_metrics
            .advance_width(skrifa::GlyphId::new(gid_u32))
            .unwrap_or(fw_target);
        if adv > 0.0 && (adv - hw_cap).abs() <= 1.0 {
            halfwidth_glyphs += 1;
        } else if (adv - fw_target).abs() <= 1.0 {
            fullwidth_glyphs += 1;
        } else {
            other_width_glyphs += 1;
        }
    }

    let max_size_of_instructions = maxp.max_size_of_instructions().unwrap_or(0);
    let outlines = font.outline_glyphs();
    let hinter = if is_cff || max_size_of_instructions > 0 || outlines.prefer_interpreter() {
        Some(
            HintingInstance::new(
                &outlines,
                Size::new(14.0),
                LocationRef::default(),
                HintingOptions {
                    engine: Engine::Interpreter,
                    target: SmoothMode::Normal.into(),
                },
            )
            .map_err(|e| FontBuildError::Build(format!("HintingInstance: {e}")))?,
        )
    } else {
        None
    };

    #[cfg(feature = "parallel")]
    let per_glyph: Vec<GlyphInspectStats> = {
        use rayon::prelude::*;
        (0..num_glyphs)
            .into_par_iter()
            .map(|gid| inspect_glyph(&outlines, hinter.as_ref(), gid))
            .collect()
    };
    #[cfg(not(feature = "parallel"))]
    let per_glyph: Vec<GlyphInspectStats> = (0..num_glyphs)
        .map(|gid| inspect_glyph(&outlines, hinter.as_ref(), gid))
        .collect();

    let mut non_empty_glyphs = 0usize;
    let mut empty_glyphs = 0usize;
    let mut outline_draw_errors = 0usize;
    let mut hinted_draw_errors = 0usize;
    let mut non_finite_coords = 0usize;
    let mut total_contours = 0usize;
    let mut total_commands = 0usize;
    let mut total_cubic_commands = 0usize;
    let mut total_quad_commands = 0usize;
    for st in &per_glyph {
        if st.non_empty {
            non_empty_glyphs += 1;
        } else {
            empty_glyphs += 1;
        }
        if st.draw_err {
            outline_draw_errors += 1;
        }
        if st.hinted_draw_err {
            hinted_draw_errors += 1;
        }
        non_finite_coords += st.non_finite;
        total_contours += st.contours;
        total_commands += st.commands;
        total_cubic_commands += st.cubics;
        total_quad_commands += st.quads;
    }

    let cff_hinting = if is_cff1 {
        let ng16 = u16::try_from(num_glyphs).map_err(|_| {
            FontBuildError::Build(format!("CFF1 font exceeds 65535 glyphs: {num_glyphs}"))
        })?;
        Some(inspect_cff_hinting(font, ng16, units_per_em)?)
    } else {
        None
    };

    let vertical = Some(inspect_vertical_tables(font, is_cff, num_glyphs)?);
    let gpos = Some(inspect_gpos_table(font, num_glyphs, os2.us_max_context())?);
    let variable = inspect_variable_tables(font, &outlines, num_glyphs, units_per_em)?;

    Ok(FontVerificationReport {
        outline_format,
        num_glyphs,
        non_empty_glyphs,
        empty_glyphs,
        cmap_mappings,
        ivs_mappings,
        checked_cmap_ok,
        checked_cmap_failed,
        checked_ivs_ok,
        checked_ivs_failed,
        outline_draw_errors,
        non_finite_coords,
        max_points: maxp.max_points().unwrap_or(0),
        max_contours: maxp.max_contours().unwrap_or(0),
        max_size_of_instructions,
        hinted_draw_errors,
        total_contours,
        total_commands,
        total_cubic_commands,
        total_quad_commands,
        halfwidth_glyphs,
        fullwidth_glyphs,
        other_width_glyphs,
        units_per_em,
        os2_unicode_ranges,
        family_names,
        file_bytes,
        cff_hinting,
        vertical,
        gpos,
        variable,
    })
}

fn inspect_variable_tables(
    font: &FontRef<'_>,
    outlines: &skrifa::outline::OutlineGlyphCollection<'_>,
    num_glyphs: u32,
    units_per_em: u16,
) -> Result<Option<VariableFontReport>, FontBuildError> {
    let Ok(fvar) = font.fvar() else {
        return Ok(None);
    };
    let fvar_axes = fvar
        .axes()
        .map_err(|e| FontBuildError::Build(format!("fvar axes: {e}")))?;
    let axes: Vec<String> = fvar_axes
        .iter()
        .map(|a| a.axis_tag().to_string())
        .collect();
    let instance_count = fvar
        .instances()
        .map_err(|e| FontBuildError::Build(format!("fvar instances: {e}")))?
        .len();

    let has_avar = if font.data_for_tag(Tag::new(b"avar")).is_some() {
        font.avar()
            .map_err(|e| FontBuildError::Build(format!("avar table: {e}")))?;
        true
    } else {
        false
    };
    let has_stat = if font.data_for_tag(Tag::new(b"STAT")).is_some() {
        font.stat()
            .map_err(|e| FontBuildError::Build(format!("STAT table: {e}")))?;
        true
    } else {
        false
    };
    let has_hvar = if font.data_for_tag(Tag::new(b"HVAR")).is_some() {
        font.hvar()
            .map_err(|e| FontBuildError::Build(format!("HVAR table: {e}")))?;
        true
    } else {
        false
    };
    let has_vvar = if font.data_for_tag(Tag::new(b"VVAR")).is_some() {
        font.vvar()
            .map_err(|e| FontBuildError::Build(format!("VVAR table: {e}")))?;
        true
    } else {
        false
    };
    let has_gvar =
        if font.data_for_tag(Tag::new(b"GVAR")).is_some()
            || font.data_for_tag(Tag::new(b"gvar")).is_some()
        {
            font.selected_gvar()
                .map_err(|e| FontBuildError::Build(format!("gvar/GVAR table: {e}")))?;
            true
        } else {
            false
        };
    let (has_varc, varc_glyph_count) = if font.data_for_tag(Tag::new(b"VARC")).is_some() {
        let varc = font
            .varc()
            .map_err(|e| FontBuildError::Build(format!("VARC table: {e}")))?;
        let count = varc
            .coverage()
            .map_err(|e| FontBuildError::Build(format!("VARC coverage: {e}")))?
            .iter()
            .count();
        (true, count)
    } else {
        (false, 0)
    };
    let (has_cff2, cff2_global_subrs, cff2_local_subrs_total) =
        if let Some(cff2_data) = font.data_for_tag(Tag::new(b"CFF2")) {
            font.cff2()
                .map_err(|e| FontBuildError::Build(format!("CFF2 table: {e}")))?;
            let cff2_bytes = cff2_data.as_bytes();
            let cff2_ref = read_fonts::ps::cff::CffFontRef::new_cff2(
                cff2_bytes,
                Some(i32::from(units_per_em)),
            )
            .map_err(|e| FontBuildError::Build(format!("CffFontRef CFF2: {e}")))?;
            let global_subrs = cff2_ref.global_subrs().count() as usize;
            let num_subfonts = cff2_ref.num_subfonts().max(1);
            let mut local_total = 0usize;
            for idx in 0..num_subfonts {
                let sf = cff2_ref
                    .subfont(idx, &[])
                    .map_err(|e| FontBuildError::Build(format!("CFF2 subfont {idx}: {e}")))?;
                if sf.subrs_offset() != 0 {
                    let ix = cff2_bytes
                        .get(sf.subrs_offset() as usize..)
                        .ok_or_else(|| {
                            FontBuildError::Build("CFF2 LocalSubrs out of bounds".into())
                        })
                        .and_then(|d| {
                            read_fonts::ps::cff::index::Index::new(d, true).map_err(|e| {
                                FontBuildError::Build(format!("CFF2 LocalSubrs: {e}"))
                            })
                        })?;
                    local_total += ix.count() as usize;
                }
            }
            (true, global_subrs, local_total)
        } else {
            (false, 0, 0)
        };

    let sampled_weights: Vec<f32> = vec![300.0, 350.0, 400.0, 500.0, 600.0, 700.0];
    let ng_usize = num_glyphs as usize;
    let sample_limit = ng_usize.min(512);
    let step = if ng_usize <= sample_limit || sample_limit == 0 {
        1
    } else {
        ng_usize / sample_limit
    };
    let sampled_gids: Vec<u32> = (0..ng_usize)
        .step_by(step.max(1))
        .take(512)
        .map(|g| g as u32)
        .collect();

    let axis_collection = font.axes();
    let mut sampled_draw_errors = 0usize;
    let mut sampled_non_finite_coords = 0usize;

    for &weight in &sampled_weights {
        let loc = axis_collection.location([(Tag::new(b"wght"), weight)]);
        let loc_ref = LocationRef::from(&loc);
        for &gid_u32 in &sampled_gids {
            let gid = skrifa::GlyphId::new(gid_u32);
            let Some(og) = outlines.get(gid) else {
                continue;
            };
            let mut pen = StatsPen::default();
            if og
                .draw(DrawSettings::unhinted(Size::unscaled(), loc_ref), &mut pen)
                .is_err()
            {
                sampled_draw_errors += 1;
            }
            sampled_non_finite_coords += pen.non_finite;
        }
    }

    Ok(Some(VariableFontReport {
        axes,
        instance_count,
        has_avar,
        has_stat,
        has_hvar,
        has_vvar,
        has_gvar,
        has_varc,
        varc_glyph_count,
        has_cff2,
        cff2_global_subrs,
        cff2_local_subrs_total,
        sampled_weights,
        sampled_draw_errors,
        sampled_non_finite_coords,
    }))
}

fn inspect_vertical_tables(
    font: &FontRef<'_>,
    is_cff: bool,
    num_glyphs: u32,
) -> Result<VerticalTableReport, FontBuildError> {
    let vhea_res = font.selected_vhea();
    let has_vhea = vhea_res.is_ok();
    let vhea_num_long_ver_metrics = vhea_res
        .as_ref()
        .map_or(0, |v| v.number_of_long_ver_metrics());
    let has_vmtx = if font.data_for_tag(Tag::new(b"VMTX")).is_some() {
        font.vmtx_extended().is_ok()
    } else {
        font.vmtx().is_ok()
    };

    let has_raw_vorg = font.data_for_tag(Tag::new(b"VORG")).is_some();
    if !is_cff && (has_raw_vorg || font.vorg().is_ok()) {
        return Err(FontBuildError::Build(
            "TrueType glyf font must not contain a VORG table".into(),
        ));
    }

    let (has_vorg, vorg_default_y, vorg_override_count, vorg_sorted_ok) = if has_raw_vorg {
        let vorg = font
            .vorg()
            .map_err(|e| FontBuildError::Build(format!("VORG table: {e}")))?;
        if vorg.version() != MajorMinor::VERSION_1_0 {
            return Err(FontBuildError::Build(format!(
                "VORG expects version 1.0, found {:?}",
                vorg.version()
            )));
        }
        let metrics = vorg.vert_origin_y_metrics();
        let expected_count = usize::from(vorg.num_vert_origin_y_metrics());
        let mut sorted_ok = metrics.len() == expected_count;
        let mut prev_gid: Option<u32> = None;
        for rec in metrics {
            let gid = rec.glyph_index().to_u32();
            if gid >= num_glyphs || prev_gid.is_some_and(|p| gid <= p) {
                sorted_ok = false;
                break;
            }
            prev_gid = Some(gid);
        }
        (
            true,
            Some(vorg.default_vert_origin_y()),
            metrics.len(),
            sorted_ok,
        )
    } else {
        (false, None, 0, true)
    };

    let has_raw_gsub = font.data_for_tag(Tag::new(b"GSUB")).is_some();
    let mut gsub_scripts = Vec::new();
    let mut gsub_vert_count = 0usize;
    let mut gsub_jp90_count = 0usize;
    let mut gsub_invalid_target_gids = 0usize;
    let has_gsub = if has_raw_gsub {
        let gsub = font
            .gsub()
            .map_err(|e| FontBuildError::Build(format!("GSUB table: {e}")))?;
        let script_list = gsub
            .script_list()
            .map_err(|e| FontBuildError::Build(format!("GSUB script_list: {e}")))?;
        let mut prev_tag: Option<Tag> = None;
        for rec in script_list.script_records() {
            let tag = rec.script_tag();
            if prev_tag.is_some_and(|p| tag <= p) {
                return Err(FontBuildError::Build(format!(
                    "GSUB ScriptRecords are not sorted ascending: {prev_tag:?} before {tag:?}"
                )));
            }
            prev_tag = Some(tag);
            gsub_scripts.push(tag.to_string());
        }

        let feature_list = gsub
            .feature_list()
            .map_err(|e| FontBuildError::Build(format!("GSUB feature_list: {e}")))?;
        let feature_data = feature_list.offset_data();
        let mut vert_lookups: Vec<u16> = Vec::new();
        let mut jp90_lookups: Vec<u16> = Vec::new();
        let mut prev_ftag: Option<Tag> = None;
        for frec in feature_list.feature_records() {
            let ftag = frec.feature_tag();
            if prev_ftag.is_some_and(|p| ftag < p) {
                return Err(FontBuildError::Build(format!(
                    "GSUB FeatureRecords are not sorted ascending: {prev_ftag:?} before {ftag:?}"
                )));
            }
            prev_ftag = Some(ftag);
            if ftag == Tag::new(b"vert") || ftag == Tag::new(b"jp90") {
                let feat = frec
                    .feature(feature_data)
                    .map_err(|e| FontBuildError::Build(format!("GSUB {ftag} feature: {e}")))?;
                let dst = if ftag == Tag::new(b"vert") {
                    &mut vert_lookups
                } else {
                    &mut jp90_lookups
                };
                for li in feat.lookup_list_indices() {
                    let l_idx = li.get();
                    if !dst.contains(&l_idx) {
                        dst.push(l_idx);
                    }
                }
            }
        }

        let count_single_lookups =
            |lookup_indices: &[u16], invalid: &mut usize| -> Result<usize, FontBuildError> {
                if lookup_indices.is_empty() {
                    return Ok(0);
                }
                let lookup_list = gsub
                    .lookup_list()
                    .map_err(|e| FontBuildError::Build(format!("GSUB lookup_list: {e}")))?;
                let lookups = lookup_list.lookups();
                let mut src_gids: HashSet<u32> = HashSet::new();
                for &lookup_idx in lookup_indices {
                    let lookup = lookups.get(usize::from(lookup_idx)).map_err(|e| {
                        FontBuildError::Build(format!("GSUB lookup {lookup_idx}: {e}"))
                    })?;
                    let subtables = lookup.subtables().map_err(|e| {
                        FontBuildError::Build(format!("GSUB subtables {lookup_idx}: {e}"))
                    })?;
                    if let SubstitutionSubtables::Single(subs) = subtables {
                        for sub_res in subs.iter() {
                            let sub = sub_res.map_err(|e| {
                                FontBuildError::Build(format!("GSUB SingleSubst {lookup_idx}: {e}"))
                            })?;
                            match sub {
                                SingleSubst::Format1(f1) => {
                                    let cov = f1.coverage().map_err(|e| {
                                        FontBuildError::Build(format!("GSUB Format1 coverage: {e}"))
                                    })?;
                                    let delta = i32::from(f1.delta_glyph_id());
                                    for src in cov.iter() {
                                        let src_u32 = src.to_u32();
                                        let dst = src_u32 as i64 + i64::from(delta);
                                        if src_u32 < num_glyphs {
                                            src_gids.insert(src_u32);
                                        }
                                        if src_u32 >= num_glyphs
                                            || dst <= 0
                                            || dst >= i64::from(num_glyphs)
                                        {
                                            *invalid += 1;
                                        }
                                    }
                                }
                                SingleSubst::Format2(f2) => {
                                    let cov = f2.coverage().map_err(|e| {
                                        FontBuildError::Build(format!("GSUB Format2 coverage: {e}"))
                                    })?;
                                    let subs_ids = f2.substitute_glyph_ids();
                                    for (idx, src) in cov.iter().enumerate() {
                                        let src_u32 = src.to_u32();
                                        if src_u32 < num_glyphs {
                                            src_gids.insert(src_u32);
                                        }
                                        let Some(dst_be) = subs_ids.get(idx) else {
                                            *invalid += 1;
                                            continue;
                                        };
                                        let dst_u32 = dst_be.get().to_u32();
                                        if src_u32 >= num_glyphs
                                            || dst_u32 == 0
                                            || dst_u32 >= num_glyphs
                                        {
                                            *invalid += 1;
                                        }
                                    }
                                }
                                SingleSubst::Format3(f3) => {
                                    let cov = f3.coverage().map_err(|e| {
                                        FontBuildError::Build(format!("GSUB Format3 coverage: {e}"))
                                    })?;
                                    let delta = i64::from(f3.delta_glyph_id().to_i32());
                                    for src in cov.iter() {
                                        let src_u32 = src.to_u32();
                                        let dst = i64::from(src_u32) + delta;
                                        if src_u32 < num_glyphs {
                                            src_gids.insert(src_u32);
                                        }
                                        if src_u32 >= num_glyphs
                                            || dst <= 0
                                            || dst >= i64::from(num_glyphs)
                                        {
                                            *invalid += 1;
                                        }
                                    }
                                }
                                SingleSubst::Format4(f4) => {
                                    let cov = f4.coverage().map_err(|e| {
                                        FontBuildError::Build(format!("GSUB Format4 coverage: {e}"))
                                    })?;
                                    let subs_ids = f4.substitute_glyph_ids();
                                    for (idx, src) in cov.iter().enumerate() {
                                        let src_u32 = src.to_u32();
                                        if src_u32 < num_glyphs {
                                            src_gids.insert(src_u32);
                                        }
                                        let Some(dst_be) = subs_ids.get(idx) else {
                                            *invalid += 1;
                                            continue;
                                        };
                                        let dst_u32 = dst_be.get().to_u32();
                                        if src_u32 >= num_glyphs
                                            || dst_u32 == 0
                                            || dst_u32 >= num_glyphs
                                        {
                                            *invalid += 1;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                Ok(src_gids.len())
            };

        gsub_vert_count = count_single_lookups(&vert_lookups, &mut gsub_invalid_target_gids)?;
        gsub_jp90_count = count_single_lookups(&jp90_lookups, &mut gsub_invalid_target_gids)?;
        true
    } else {
        false
    };

    Ok(VerticalTableReport {
        has_vhea,
        vhea_num_long_ver_metrics,
        has_vmtx,
        has_vorg,
        vorg_default_y,
        vorg_override_count,
        vorg_sorted_ok,
        has_gsub,
        gsub_vert_count,
        gsub_jp90_count,
        gsub_scripts,
        gsub_invalid_target_gids,
    })
}

#[derive(Default)]
struct CffHintStatsSink {
    h_stems: usize,
    v_stems: usize,
    has_hintmask: bool,
    has_cntrmask: bool,
}

impl read_fonts::ps::charstring::CommandSink for CffHintStatsSink {
    fn move_to(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {}
    fn line_to(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {}
    fn curve_to(
        &mut self,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
    ) {
    }
    fn close(&mut self) {}
    fn hstem(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {
        self.h_stems += 1;
    }
    fn vstem(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {
        self.v_stems += 1;
    }
    fn hint_mask(&mut self, _: &[u8]) {
        self.has_hintmask = true;
    }
    fn counter_mask(&mut self, _: &[u8]) {
        self.has_cntrmask = true;
    }
}

#[derive(Default)]
struct ParsedPrivateDict {
    language_group: Option<i32>,
    blue_values: Vec<i32>,
    std_hw: Option<i32>,
    std_vw: Option<i32>,
    stem_snap_h: Vec<i32>,
    stem_snap_v: Vec<i32>,
}

fn parse_private_dict_bytes(pdict_bytes: &[u8]) -> Result<ParsedPrivateDict, FontBuildError> {
    let mut parsed = ParsedPrivateDict::default();
    for entry in read_fonts::ps::cff::dict::entries(pdict_bytes, None) {
        use read_fonts::ps::cff::dict::Entry::*;
        match entry.map_err(|e| FontBuildError::Build(format!("CFF Private DICT: {e}")))? {
            BlueValues(vals) => {
                for &(lo, hi) in vals.values() {
                    parsed.blue_values.push(lo.to_i32());
                    parsed.blue_values.push(hi.to_i32());
                }
            }
            StdHw(v) => parsed.std_hw = Some(v.to_i32()),
            StdVw(v) => parsed.std_vw = Some(v.to_i32()),
            StemSnapH(vals) => {
                parsed.stem_snap_h = vals.values().iter().map(|v| v.to_i32()).collect();
            }
            StemSnapV(vals) => {
                parsed.stem_snap_v = vals.values().iter().map(|v| v.to_i32()).collect();
            }
            LanguageGroup(lg) => parsed.language_group = Some(lg),
            _ => {}
        }
    }
    Ok(parsed)
}

fn inspect_cff_hinting(
    font: &FontRef<'_>,
    num_glyphs: u16,
    units_per_em: u16,
) -> Result<CffHintingReport, FontBuildError> {
    let cff_table = font
        .cff()
        .map_err(|e| FontBuildError::Build(format!("CFF table: {e}")))?;
    let cff_bytes = cff_table.offset_data().as_bytes();
    let top_dict_data = cff_table
        .top_dicts()
        .get(0)
        .ok_or_else(|| FontBuildError::Build("missing CFF Top DICT".into()))?;

    let mut top_private_range = None;
    let mut fd_array_off = None;
    for entry in read_fonts::ps::cff::dict::entries(top_dict_data, None) {
        match entry.map_err(|e| FontBuildError::Build(format!("CFF Top DICT: {e}")))? {
            read_fonts::ps::cff::dict::Entry::PrivateDictRange(r) => top_private_range = Some(r),
            read_fonts::ps::cff::dict::Entry::FdArrayOffset(off) => fd_array_off = Some(off),
            _ => {}
        }
    }

    let cff_ref =
        read_fonts::ps::cff::CffFontRef::new_cff(cff_bytes, 0, Some(i32::from(units_per_em)))
            .map_err(|e| FontBuildError::Build(format!("CffFontRef: {e}")))?;
    let is_cid = cff_ref.is_cid();
    let global_subrs = cff_ref.global_subrs().count() as usize;
    let num_subfonts = cff_ref.num_subfonts().max(1);
    let subfonts = (0..num_subfonts)
        .map(|idx| cff_ref.subfont(idx, &[]))
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| FontBuildError::Build(format!("CFF subfont: {e}")))?;

    let mut fd_private_ranges: Vec<Option<std::ops::Range<usize>>> =
        vec![None; usize::from(num_subfonts)];
    if let Some(off) = fd_array_off {
        let fd_bytes = cff_bytes
            .get(off..)
            .ok_or_else(|| FontBuildError::Build("CFF FDArray out of bounds".into()))?;
        let fd_idx = read_fonts::ps::cff::index::Index::new(fd_bytes, false)
            .map_err(|e| FontBuildError::Build(format!("CFF FDArray: {e}")))?;
        for (idx, slot) in fd_private_ranges.iter_mut().enumerate() {
            if let Some(fd_entry) = fd_idx.get(idx) {
                for entry in read_fonts::ps::cff::dict::entries(fd_entry, None) {
                    if let Ok(read_fonts::ps::cff::dict::Entry::PrivateDictRange(r)) = entry {
                        *slot = Some(r);
                    }
                }
            }
        }
    } else if !fd_private_ranges.is_empty() {
        fd_private_ranges[0] = top_private_range;
    }

    let mut primary = ParsedPrivateDict::default();
    let mut local_subrs_total = 0usize;
    let mut fd_private_dicts = Vec::with_capacity(usize::from(num_subfonts));

    for (idx, sf) in subfonts.iter().enumerate() {
        let parsed = if let Some(range) = fd_private_ranges.get(idx).and_then(|r| r.clone())
            && let Some(pdict_bytes) = cff_bytes.get(range)
        {
            parse_private_dict_bytes(pdict_bytes)?
        } else {
            ParsedPrivateDict::default()
        };
        if idx == 0 {
            primary.language_group = parsed.language_group;
            primary.blue_values = parsed.blue_values;
            primary.std_hw = parsed.std_hw;
            primary.std_vw = parsed.std_vw;
            primary.stem_snap_h = parsed.stem_snap_h;
            primary.stem_snap_v = parsed.stem_snap_v;
        }
        let lsubr_count = if sf.subrs_offset() != 0 {
            cff_bytes
                .get(sf.subrs_offset() as usize..)
                .and_then(|d| read_fonts::ps::cff::index::Index::new(d, false).ok())
                .map_or(0, |ix| ix.count() as usize)
        } else {
            0
        };
        local_subrs_total += lsubr_count;
        fd_private_dicts.push(CffFdPrivateSummary {
            fd_index: idx,
            language_group: parsed.language_group,
            std_hw: parsed.std_hw,
            std_vw: parsed.std_vw,
            local_subrs: lsubr_count,
        });
    }

    let scan_gid = |gid_u16: u16| -> CffHintStatsSink {
        let gid = read_fonts::types::GlyphId::new(u32::from(gid_u16));
        let sf_idx = usize::from(cff_ref.subfont_index(gid).unwrap_or(0));
        let sf = &subfonts[sf_idx.min(subfonts.len() - 1)];
        let mut sink = CffHintStatsSink::default();
        let _ = cff_ref.evaluate_charstring(sf, gid, &[], &mut sink);
        sink
    };

    #[cfg(feature = "parallel")]
    let per_glyph: Vec<CffHintStatsSink> = {
        use rayon::prelude::*;
        (0..num_glyphs).into_par_iter().map(scan_gid).collect()
    };
    #[cfg(not(feature = "parallel"))]
    let per_glyph: Vec<CffHintStatsSink> = (0..num_glyphs).map(scan_gid).collect();

    let mut hinted_glyphs = 0usize;
    let mut total_h_stems = 0usize;
    let mut total_v_stems = 0usize;
    let mut hintmask_glyphs = 0usize;
    let mut cntrmask_glyphs = 0usize;
    for st in per_glyph {
        if st.h_stems > 0 || st.v_stems > 0 {
            hinted_glyphs += 1;
        }
        total_h_stems += st.h_stems;
        total_v_stems += st.v_stems;
        if st.has_hintmask {
            hintmask_glyphs += 1;
        }
        if st.has_cntrmask {
            cntrmask_glyphs += 1;
        }
    }

    Ok(CffHintingReport {
        is_cid,
        fd_count: usize::from(num_subfonts),
        global_subrs,
        local_subrs_total,
        language_group: primary.language_group,
        blue_values: primary.blue_values,
        std_hw: primary.std_hw,
        std_vw: primary.std_vw,
        stem_snap_h: primary.stem_snap_h,
        stem_snap_v: primary.stem_snap_v,
        hinted_glyphs,
        total_h_stems,
        total_v_stems,
        hintmask_glyphs,
        cntrmask_glyphs,
        fd_private_dicts,
    })
}

/// Backward-compatible alias for [`verify_font`].
pub fn verify_ttf(
    ttf_bytes: &[u8],
    expected_cmap: &[(char, &str)],
    expected_ivs: &[IvsMapping],
) -> Result<FontVerificationReport, FontBuildError> {
    verify_font(ttf_bytes, expected_cmap, expected_ivs)
}

/// Verification summary for OpenType `GPOS` layout tables.
#[derive(Debug, Clone, Serialize)]
pub struct GposTableReport {
    pub present: bool,
    pub scripts: Vec<String>,
    pub features: Vec<String>,
    pub lookup_count: usize,
    pub single_pos_subtables: usize,
    pub pair_pos_format1_subtables: usize,
    pub pair_pos_format2_subtables: usize,
    pub invalid_gids: usize,
    pub scripts_sorted: bool,
    pub features_sorted: bool,
    pub os2_max_context: u16,
    pub os2_max_context_valid: bool,
}

fn inspect_gpos_table(
    font: &FontRef<'_>,
    num_glyphs: u32,
    os2_max_context: Option<u16>,
) -> Result<GposTableReport, FontBuildError> {
    use read_fonts::tables::gpos::{
        PairPos as ReadPairPos, PositionSubtables, SinglePos as ReadSinglePos,
    };

    let os2_ctx = os2_max_context.unwrap_or(0);
    let gpos = match font.gpos() {
        Ok(tbl) => tbl,
        Err(read_fonts::ReadError::TableIsMissing(_)) => {
            return Ok(GposTableReport {
                present: false,
                scripts: Vec::new(),
                features: Vec::new(),
                lookup_count: 0,
                single_pos_subtables: 0,
                pair_pos_format1_subtables: 0,
                pair_pos_format2_subtables: 0,
                invalid_gids: 0,
                scripts_sorted: true,
                features_sorted: true,
                os2_max_context: os2_ctx,
                os2_max_context_valid: true,
            });
        }
        Err(e) => return Err(FontBuildError::Build(format!("GPOS table: {e}"))),
    };

    let script_list = gpos
        .script_list()
        .map_err(|e| FontBuildError::Build(format!("GPOS ScriptList: {e}")))?;
    let mut script_tags_raw: Vec<[u8; 4]> = Vec::new();
    let mut scripts: Vec<String> = Vec::new();
    for rec in script_list.script_records() {
        let tag = rec.script_tag();
        script_tags_raw.push(tag.into_bytes());
        scripts.push(tag.to_string());
    }
    let scripts_sorted = script_tags_raw.windows(2).all(|w| w[0] < w[1]);

    let feature_list = gpos
        .feature_list()
        .map_err(|e| FontBuildError::Build(format!("GPOS FeatureList: {e}")))?;
    let mut feature_tags_raw: Vec<[u8; 4]> = Vec::new();
    let mut features: Vec<String> = Vec::new();
    for rec in feature_list.feature_records() {
        let tag = rec.feature_tag();
        feature_tags_raw.push(tag.into_bytes());
        features.push(tag.to_string());
    }
    let features_sorted = feature_tags_raw.windows(2).all(|w| w[0] <= w[1]);

    let lookup_list = gpos
        .lookup_list()
        .map_err(|e| FontBuildError::Build(format!("GPOS LookupList: {e}")))?;
    let lookup_count = usize::from(lookup_list.lookup_count());

    let mut single_pos_subtables = 0usize;
    let mut pair_pos_format1_subtables = 0usize;
    let mut pair_pos_format2_subtables = 0usize;
    let mut invalid_gids = 0usize;
    let max_gid = num_glyphs;

    for lookup_res in lookup_list.lookups().iter() {
        let lookup = lookup_res
            .map_err(|e| FontBuildError::Build(format!("GPOS Lookup entry: {e}")))?;
        let subtables = lookup
            .subtables()
            .map_err(|e| FontBuildError::Build(format!("GPOS Lookup subtables: {e}")))?;
        match subtables {
            PositionSubtables::Single(subs) => {
                for sub_res in subs.iter() {
                    let sub = sub_res
                        .map_err(|e| FontBuildError::Build(format!("GPOS SinglePos: {e}")))?;
                    single_pos_subtables += 1;
                    match sub {
                        ReadSinglePos::Format1(f1) => {
                            let cov = f1.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS SinglePos1 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                        }
                        ReadSinglePos::Format2(f2) => {
                            let cov = f2.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS SinglePos2 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                        }
                        ReadSinglePos::Format3(f3) => {
                            let cov = f3.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS SinglePos3 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                        }
                        ReadSinglePos::Format4(f4) => {
                            let cov = f4.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS SinglePos4 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                        }
                    }
                }
            }
            PositionSubtables::Pair(subs) => {
                for sub_res in subs.iter() {
                    let sub = sub_res
                        .map_err(|e| FontBuildError::Build(format!("GPOS PairPos: {e}")))?;
                    match sub {
                        ReadPairPos::Format1(f1) => {
                            pair_pos_format1_subtables += 1;
                            let cov = f1.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos1 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                            for ps_res in f1.pair_sets().iter() {
                                let ps = ps_res.map_err(|e| {
                                    FontBuildError::Build(format!("GPOS PairSet: {e}"))
                                })?;
                                for pvr_res in ps.pair_value_records().iter() {
                                    let pvr = pvr_res.map_err(|e| {
                                        FontBuildError::Build(format!("GPOS PairValueRecord: {e}"))
                                    })?;
                                    if pvr.second_glyph().to_u32() >= max_gid {
                                        invalid_gids += 1;
                                    }
                                }
                            }
                        }
                        ReadPairPos::Format2(f2) => {
                            pair_pos_format2_subtables += 1;
                            let cov = f2.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos2 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                            let cd1 = f2.class_def1().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos2 ClassDef1: {e}"))
                            })?;
                            let c1_cnt = f2.class1_count();
                            for (gid, cls) in cd1.iter() {
                                if gid.to_u32() >= max_gid || cls >= u32::from(c1_cnt) {
                                    invalid_gids += 1;
                                }
                            }
                            let cd2 = f2.class_def2().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos2 ClassDef2: {e}"))
                            })?;
                            let c2_cnt = f2.class2_count();
                            for (gid, cls) in cd2.iter() {
                                if gid.to_u32() >= max_gid || cls >= u32::from(c2_cnt) {
                                    invalid_gids += 1;
                                }
                            }
                            if f2.class1_records().len() != usize::from(c1_cnt) {
                                return Err(FontBuildError::Build(format!(
                                    "GPOS PairPos2 class1_records length {} != class1_count {}",
                                    f2.class1_records().len(),
                                    c1_cnt
                                )));
                            }
                        }
                        ReadPairPos::Format3(f3) => {
                            pair_pos_format1_subtables += 1;
                            let cov = f3.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos3 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                            for ps_res in f3.pair_sets().iter() {
                                let ps = ps_res.map_err(|e| {
                                    FontBuildError::Build(format!("GPOS PairSet2: {e}"))
                                })?;
                                for pvr_res in ps.pair_value_records().iter() {
                                    let pvr = pvr_res.map_err(|e| {
                                        FontBuildError::Build(format!("GPOS PairValueRecord2: {e}"))
                                    })?;
                                    if pvr.second_glyph().to_u32() >= max_gid {
                                        invalid_gids += 1;
                                    }
                                }
                            }
                        }
                        ReadPairPos::Format4(f4) => {
                            pair_pos_format2_subtables += 1;
                            let cov = f4.coverage().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos4 coverage: {e}"))
                            })?;
                            for gid in cov.iter() {
                                if gid.to_u32() >= max_gid {
                                    invalid_gids += 1;
                                }
                            }
                            let cd1 = f4.class_def1().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos4 ClassDef1: {e}"))
                            })?;
                            let c1_cnt = f4.class1_count();
                            for (gid, cls) in cd1.iter() {
                                if gid.to_u32() >= max_gid || cls >= u32::from(c1_cnt) {
                                    invalid_gids += 1;
                                }
                            }
                            let cd2 = f4.class_def2().map_err(|e| {
                                FontBuildError::Build(format!("GPOS PairPos4 ClassDef2: {e}"))
                            })?;
                            let c2_cnt = f4.class2_count();
                            for (gid, cls) in cd2.iter() {
                                if gid.to_u32() >= max_gid || cls >= u32::from(c2_cnt) {
                                    invalid_gids += 1;
                                }
                            }
                            if f4.class1_records().len() != usize::from(c1_cnt) {
                                return Err(FontBuildError::Build(format!(
                                    "GPOS PairPos4 class1_records length {} != class1_count {}",
                                    f4.class1_records().len(),
                                    c1_cnt
                                )));
                            }
                        }
                    }
                }
            }
            _ => {}
        }
    }

    let has_pair = pair_pos_format1_subtables + pair_pos_format2_subtables > 0;
    let required_ctx = if has_pair {
        2
    } else if lookup_count > 0 {
        1
    } else {
        0
    };
    let os2_max_context_valid = os2_ctx >= required_ctx;

    Ok(GposTableReport {
        present: true,
        scripts,
        features,
        lookup_count,
        single_pos_subtables,
        pair_pos_format1_subtables,
        pair_pos_format2_subtables,
        invalid_gids,
        scripts_sorted,
        features_sorted,
        os2_max_context: os2_ctx,
        os2_max_context_valid,
    })
}

/// Raster parity report comparing direct `BezPath` fills against `skrifa`-drawn TTF/OTF outlines.
#[cfg(feature = "verify-raster")]
#[derive(Debug, Clone, Serialize)]
pub struct RasterParityReport {
    pub sample_count: usize,
    pub mean_iou: f64,
    pub min_iou: f64,
    pub worst_glyph: Option<String>,
}

#[cfg(feature = "verify-raster")]
struct SkiaBuilderPen(tiny_skia::PathBuilder);

#[cfg(feature = "verify-raster")]
impl OutlinePen for SkiaBuilderPen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.0.move_to(x, y);
    }

    fn line_to(&mut self, x: f32, y: f32) {
        self.0.line_to(x, y);
    }

    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.0.quad_to(cx0, cy0, x, y);
    }

    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.0.cubic_to(cx0, cy0, cx1, cy1, x, y);
    }

    fn close(&mut self) {
        self.0.close();
    }
}

#[cfg(feature = "verify-raster")]
fn rasterize_bezpath_u8(path: &kurbo::BezPath, size: u32) -> Vec<u8> {
    use kurbo::PathEl;
    use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

    let len = (size as usize) * (size as usize);
    if path.elements().is_empty() || size == 0 {
        return vec![0; len];
    }
    let mut pb = PathBuilder::new();
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => pb.move_to(p.x as f32, p.y as f32),
            PathEl::LineTo(p) => pb.line_to(p.x as f32, p.y as f32),
            PathEl::QuadTo(p1, p2) => {
                pb.quad_to(p1.x as f32, p1.y as f32, p2.x as f32, p2.y as f32)
            }
            PathEl::CurveTo(p1, p2, p3) => pb.cubic_to(
                p1.x as f32,
                p1.y as f32,
                p2.x as f32,
                p2.y as f32,
                p3.x as f32,
                p3.y as f32,
            ),
            PathEl::ClosePath => pb.close(),
        }
    }
    let Some(skia_path) = pb.finish() else {
        return vec![0; len];
    };
    let Some(mut pixmap) = Pixmap::new(size, size) else {
        return vec![0; len];
    };
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;
    let s = size as f32 / 200.0;
    pixmap.fill_path(
        &skia_path,
        &paint,
        FillRule::Winding,
        Transform::from_scale(s, s),
        None,
    );
    pixmap.data().iter().skip(3).step_by(4).copied().collect()
}

/// Compare direct KAGE `BezPath` rasterizations against `skrifa`-decoded TTF/OTF outlines by glyph name.
#[cfg(feature = "verify-raster")]
pub fn verify_font_raster_parity(
    font_bytes: &[u8],
    samples: &[(&str, &kurbo::BezPath)],
    size: u32,
) -> Result<RasterParityReport, FontBuildError> {
    let font =
        FontRef::new(font_bytes).map_err(|e| FontBuildError::Build(format!("FontRef: {e}")))?;
    let maxp = font
        .selected_maxp()
        .map_err(|e| FontBuildError::Build(format!("maxp/MAXP table: {e}")))?;
    let glyph_names = font.glyph_names();
    let mut post_to_gid: HashMap<String, u16> = HashMap::with_capacity(maxp.num_glyphs() as usize);
    for (gid, nm) in glyph_names.iter() {
        post_to_gid.insert(nm.as_str().to_string(), gid.to_u32() as u16);
    }

    let mut gid_samples = Vec::with_capacity(samples.len());
    for &(name, direct_path) in samples {
        let Some(&gid) = post_to_gid.get(name) else {
            return Err(FontBuildError::InvalidGlyph {
                name: name.to_string(),
                reason: "glyph name missing from post/CFF table".into(),
            });
        };
        gid_samples.push((gid, name, direct_path));
    }
    verify_font_raster_parity_ref(&font, &gid_samples, size)
}

/// Compare direct KAGE `BezPath` rasterizations against `skrifa`-decoded TTF/OTF outlines by GID
/// (works for CID-keyed OTF as well as Name-keyed OTF and TTF).
#[cfg(feature = "verify-raster")]
pub fn verify_font_raster_parity_by_gid(
    font_bytes: &[u8],
    samples: &[(u16, &str, &kurbo::BezPath)],
    size: u32,
) -> Result<RasterParityReport, FontBuildError> {
    let font =
        FontRef::new(font_bytes).map_err(|e| FontBuildError::Build(format!("FontRef: {e}")))?;
    verify_font_raster_parity_ref(&font, samples, size)
}

#[cfg(feature = "verify-raster")]
fn verify_font_raster_parity_ref(
    font: &FontRef<'_>,
    samples: &[(u16, &str, &kurbo::BezPath)],
    size: u32,
) -> Result<RasterParityReport, FontBuildError> {
    use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

    let head = font
        .head()
        .map_err(|e| FontBuildError::Build(format!("head table: {e}")))?;
    let hhea = font
        .selected_hhea()
        .map_err(|e| FontBuildError::Build(format!("hhea/HHEA table: {e}")))?;

    let upem = f32::from(head.units_per_em());
    let ascender = f32::from(
        font.os2()
            .map(|o| o.s_typo_ascender())
            .unwrap_or_else(|_| hhea.ascender().to_i16()),
    );
    let asc_px = ascender / upem * size as f32;

    let outlines = font.outline_glyphs();
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;

    let mut sum_iou = 0.0f64;
    let mut min_iou = 1.0f64;
    let mut worst_glyph: Option<String> = None;
    let mut count = 0usize;

    for &(gid_u16, name, direct_path) in samples {
        let gid = skrifa::GlyphId::new(u32::from(gid_u16));
        let direct_pix = rasterize_bezpath_u8(direct_path, size);
        let mut pen = SkiaBuilderPen(PathBuilder::new());
        if let Some(og) = outlines.get(gid) {
            og.draw(
                DrawSettings::unhinted(Size::new(size as f32), LocationRef::default()),
                &mut pen,
            )
            .map_err(|e| FontBuildError::InvalidGlyph {
                name: name.to_string(),
                reason: format!("skrifa draw failed: {e}"),
            })?;
        }
        let len = (size as usize) * (size as usize);
        let font_pix: Vec<u8> = if let Some(skia_path) = pen.0.finish() {
            let mut pix = Pixmap::new(size, size)
                .ok_or_else(|| FontBuildError::Build("failed to allocate Pixmap".into()))?;
            pix.fill_path(
                &skia_path,
                &paint,
                FillRule::Winding,
                Transform::from_scale(1.0, -1.0).post_translate(0.0, asc_px),
                None,
            );
            pix.data().iter().skip(3).step_by(4).copied().collect()
        } else {
            vec![0; len]
        };

        let mut inter = 0u64;
        let mut union = 0u64;
        for (&a, &b) in direct_pix.iter().zip(font_pix.iter()) {
            let ba = a >= 128;
            let bb = b >= 128;
            if ba && bb {
                inter += 1;
            }
            if ba || bb {
                union += 1;
            }
        }
        let iou = if union == 0 {
            1.0
        } else {
            inter as f64 / union as f64
        };
        sum_iou += iou;
        if count == 0 || iou < min_iou {
            min_iou = iou;
            worst_glyph = Some(name.to_string());
        }
        count += 1;
    }

    Ok(RasterParityReport {
        sample_count: count,
        mean_iou: if count == 0 {
            1.0
        } else {
            sum_iou / count as f64
        },
        min_iou: if count == 0 { 1.0 } else { min_iou },
        worst_glyph,
    })
}

/// Backward-compatible alias for [`verify_font_raster_parity`].
#[cfg(feature = "verify-raster")]
pub fn verify_ttf_raster_parity(
    ttf_bytes: &[u8],
    samples: &[(&str, &kurbo::BezPath)],
    size: u32,
) -> Result<RasterParityReport, FontBuildError> {
    verify_font_raster_parity(ttf_bytes, samples, size)
}

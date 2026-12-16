use std::collections::HashSet;

use serde::{Deserialize, Serialize};
use write_fonts::tables::gasp::{Gasp, GaspRange, GaspRangeBehavior};
use write_fonts::tables::glyf::{Contour, Glyph, SimpleGlyph};

use crate::metrics::FontMetrics;

/// TrueType hinting strategy applied to generated `glyf` outlines.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum TrueTypeHinting {
    /// Emit unhinted TrueType outlines (`maxp.max_size_of_instructions = 0`, no `fpgm`/`prep`/`cvt `/`gasp`).
    #[default]
    None,
    /// Emit pure-Rust automatic stem/grid alignment bytecode (`fpgm`, `prep`, `cvt `, `gasp`, and per-glyph instructions).
    StemGrid,
}

/// Font-wide hinting tables and `maxp` bytecode limits generated alongside glyph instructions.
#[derive(Debug, Clone)]
pub struct HintingTables {
    pub fpgm: Vec<u8>,
    pub prep: Vec<u8>,
    pub cvt: Vec<u8>,
    pub gasp: Gasp,
    pub max_zones: u16,
    pub max_twilight_points: u16,
    pub max_storage: u16,
    pub max_function_defs: u16,
    pub max_instruction_defs: u16,
    pub max_stack_elements: u16,
    pub max_size_of_instructions: u16,
}

#[derive(Debug, Clone, Copy)]
struct FlatEdge {
    p0: u16,
    p1: u16,
    coord: i32,
    span_lo: i32,
    span_hi: i32,
    dir: i8, // +1: top horizontal (dx > 0) or left vertical (dy > 0); -1: opposite
}

#[derive(Debug, Clone, Copy)]
pub(crate) struct DetectedStem {
    pub p_ref: u16,
    pub p_ref2: u16,
    pub p_opp: u16,
    pub p_opp2: u16,
    pub center: i32,
    pub thickness: i32,
    pub overlap: i32,
}

#[inline]
fn scale_upem(v_2048: i32, upem: u16) -> i32 {
    ((i64::from(v_2048) * i64::from(upem) + 1024) / 2048) as i32
}

fn push_bytes(out: &mut Vec<u8>, bytes: &[u8]) {
    for chunk in bytes.chunks(255) {
        if chunk.len() <= 8 {
            out.push(0xB0 + (chunk.len() as u8 - 1)); // PUSHB[n-1]
        } else {
            out.push(0x40); // NPUSHB
            out.push(chunk.len() as u8);
        }
        out.extend_from_slice(chunk);
    }
}

fn push_values(out: &mut Vec<u8>, values: &[i32]) {
    if values.is_empty() {
        return;
    }
    if values.iter().all(|&v| (0..=255).contains(&v)) {
        let bytes: Vec<u8> = values.iter().map(|&v| v as u8).collect();
        push_bytes(out, &bytes);
        return;
    }
    for chunk in values.chunks(255) {
        if chunk.len() <= 8 {
            out.push(0xB8 + (chunk.len() as u8 - 1)); // PUSHW[n-1]
        } else {
            out.push(0x41); // NPUSHW
            out.push(chunk.len() as u8);
        }
        for &v in chunk {
            let clamped = v.clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
            out.extend_from_slice(&clamped.to_be_bytes());
        }
    }
}

fn collect_contour_edges(
    contours: &[Contour],
    upem: u16,
    horizontal: bool,
) -> (Vec<FlatEdge>, usize) {
    let flat_tol = scale_upem(6, upem).max(2);
    let min_span = scale_upem(24, upem).max(8);

    let mut edges = Vec::new();
    let mut base_idx = 0usize;
    for contour in contours {
        let pts: Vec<_> = contour.iter().copied().collect();
        let len = pts.len();
        if len >= 3 && base_idx + len <= i16::MAX as usize {
            for i in 0..len {
                let next_i = (i + 1) % len;
                let a = pts[i];
                let b = pts[next_i];
                if !a.on_curve || !b.on_curve {
                    continue;
                }
                let p0 = (base_idx + i) as u16;
                let p1 = (base_idx + next_i) as u16;
                if horizontal {
                    let dy = (i32::from(b.y) - i32::from(a.y)).abs();
                    let dx = i32::from(b.x) - i32::from(a.x);
                    if dy <= flat_tol && dx.abs() >= min_span {
                        let coord = (i32::from(a.y) + i32::from(b.y)) / 2;
                        edges.push(FlatEdge {
                            p0,
                            p1,
                            coord,
                            span_lo: i32::from(a.x.min(b.x)),
                            span_hi: i32::from(a.x.max(b.x)),
                            dir: if dx > 0 { 1 } else { -1 },
                        });
                    }
                } else {
                    let dx = (i32::from(b.x) - i32::from(a.x)).abs();
                    let dy = i32::from(b.y) - i32::from(a.y);
                    if dx <= flat_tol && dy.abs() >= min_span {
                        let coord = (i32::from(a.x) + i32::from(b.x)) / 2;
                        edges.push(FlatEdge {
                            p0,
                            p1,
                            coord,
                            span_lo: i32::from(a.y.min(b.y)),
                            span_hi: i32::from(a.y.max(b.y)),
                            dir: if dy > 0 { 1 } else { -1 },
                        });
                    }
                }
            }
        }
        base_idx += len;
    }
    (edges, base_idx)
}

fn select_stems(
    edges: &[FlatEdge],
    horizontal: bool,
    upem: u16,
    max_stems: usize,
) -> Vec<DetectedStem> {
    let thick_min = scale_upem(24, upem).max(8);
    let thick_max = scale_upem(if horizontal { 300 } else { 320 }, upem).max(thick_min + 8);
    let min_center_gap = scale_upem(90, upem).max(16);

    // Pair filled interior edges per TrueType CW outer / CCW hole winding:
    // - Horizontal: dir == -1 is bottom edge (filled ink above), paired with dir == +1 top edge (coord_top > coord_bot).
    // - Vertical:   dir == +1 is left edge (filled ink right),  paired with dir == -1 right edge (coord_right > coord_left).
    let (ref_dir, opp_dir): (i8, i8) = if horizontal { (-1, 1) } else { (1, -1) };

    let mut candidates: Vec<DetectedStem> = Vec::new();
    for (i, ref_e) in edges.iter().enumerate() {
        if ref_e.dir != ref_dir {
            continue;
        }
        let mut best_for_ref: Option<DetectedStem> = None;
        for (j, opp_e) in edges.iter().enumerate() {
            if i == j || opp_e.dir != opp_dir {
                continue;
            }
            let thickness = opp_e.coord - ref_e.coord;
            if thickness < thick_min || thickness > thick_max {
                continue;
            }
            let overlap = ref_e.span_hi.min(opp_e.span_hi) - ref_e.span_lo.max(opp_e.span_lo);
            if overlap <= 0 {
                continue;
            }
            let stem = DetectedStem {
                p_ref: ref_e.p0,
                p_ref2: ref_e.p1,
                p_opp: opp_e.p0,
                p_opp2: opp_e.p1,
                center: ref_e.coord + thickness / 2,
                thickness,
                overlap,
            };
            let better = match best_for_ref {
                None => true,
                Some(prev) => {
                    stem.thickness < prev.thickness
                        || (stem.thickness == prev.thickness && stem.overlap > prev.overlap)
                }
            };
            if better {
                best_for_ref = Some(stem);
            }
        }
        if let Some(stem) = best_for_ref {
            candidates.push(stem);
        }
    }

    // Prefer longer overlaps, then thinner clean strokes, breaking ties deterministically.
    candidates.sort_by(|a, b| {
        b.overlap
            .cmp(&a.overlap)
            .then_with(|| a.thickness.cmp(&b.thickness))
            .then_with(|| a.center.cmp(&b.center))
    });

    let mut accepted: Vec<DetectedStem> = Vec::new();
    let mut used_points: HashSet<u16> = HashSet::new();

    for cand in candidates {
        if accepted.len() >= max_stems {
            break;
        }
        let pts = [cand.p_ref, cand.p_ref2, cand.p_opp, cand.p_opp2];
        // Ensure all 4 points are distinct and not already hinted on this axis.
        if pts[0] == pts[1]
            || pts[2] == pts[3]
            || pts[0] == pts[2]
            || pts[0] == pts[3]
            || pts[1] == pts[2]
            || pts[1] == pts[3]
        {
            continue;
        }
        if pts.iter().any(|p| used_points.contains(p)) {
            continue;
        }
        if accepted
            .iter()
            .any(|s| (s.center - cand.center).abs() < min_center_gap)
        {
            continue;
        }
        for p in pts {
            used_points.insert(p);
        }
        accepted.push(cand);
    }

    accepted.sort_by_key(|s| s.center);
    accepted
}

/// Detect horizontal and vertical stems on a `SimpleGlyph` without mutating contour geometry.
pub(crate) fn detect_stems_on_simple_glyph(
    sg: &SimpleGlyph,
    upem: u16,
) -> (Vec<DetectedStem>, Vec<DetectedStem>, usize) {
    let (h_edges, total_pts) = collect_contour_edges(&sg.contours, upem, true);
    let (v_edges, _) = collect_contour_edges(&sg.contours, upem, false);
    if total_pts == 0 || total_pts > i16::MAX as usize {
        return (Vec::new(), Vec::new(), total_pts);
    }
    let h_stems = select_stems(&h_edges, true, upem, 10);
    let v_stems = select_stems(&v_edges, false, upem, 10);
    (h_stems, v_stems, total_pts)
}

fn encode_axis_stems(out: &mut Vec<u8>, axis_svtca: u8, axis_iup: u8, stems: &[DetectedStem]) {
    if stems.is_empty() {
        return;
    }
    out.push(axis_svtca);
    // Stack order for each stem: push [p_opp2, p_ref2, p_opp, p_ref, 0]
    // CALL pops 0, runs FDEF 0 (MDAP[1] p_ref, MDRP[0,1,1,01] p_opp -> sets rp1=p_ref, rp2=p_opp),
    // SHP[1] pops p_ref2 (shifts by rp1), SHP[0] pops p_opp2 (shifts by rp2).
    for stem in stems {
        push_values(
            out,
            &[
                i32::from(stem.p_opp2),
                i32::from(stem.p_ref2),
                i32::from(stem.p_opp),
                i32::from(stem.p_ref),
                0,
            ],
        );
        out.push(0x2B); // CALL
        out.push(0x33); // SHP[1] (rp1 = p_ref)
        out.push(0x32); // SHP[0] (rp2 = p_opp)
    }
    out.push(axis_iup);
}

/// Generate and attach stem/grid alignment bytecode strictly into `sg.instructions`.
/// Returns `(instruction_len, max_stack_used, h_stems, v_stems)`.
pub fn hint_simple_glyph(sg: &mut SimpleGlyph, upem: u16) -> (u16, u16, Vec<i32>, Vec<i32>) {
    sg.instructions.clear();
    let (h_stems, v_stems, _total_pts) = detect_stems_on_simple_glyph(sg, upem);
    if h_stems.is_empty() && v_stems.is_empty() {
        return (0, 0, Vec::new(), Vec::new());
    }

    let mut instr = Vec::with_capacity((h_stems.len() + v_stems.len()) * 14 + 4);
    encode_axis_stems(&mut instr, 0x00, 0x30, &h_stems); // SVTCA[0] (Y), IUP[0] (Y)
    encode_axis_stems(&mut instr, 0x01, 0x31, &v_stems); // SVTCA[1] (X), IUP[1] (X)

    let len = instr.len().min(usize::from(u16::MAX)) as u16;
    sg.instructions = instr;

    let h_thicks: Vec<i32> = h_stems.iter().map(|s| s.thickness).collect();
    let v_thicks: Vec<i32> = v_stems.iter().map(|s| s.thickness).collect();
    // Each stem pushes 5 values before CALL + SHP[1] + SHP[0].
    (len, 8, h_thicks, v_thicks)
}

fn build_fpgm() -> Vec<u8> {
    // Function 0:
    //   Expects stack: [..., p_opp, p_ref]
    //   MDAP[1] (0x2F): pops p_ref, snaps to grid, sets rp0 = rp1 = p_ref
    //   MDRP[0,1,1,01] (0xCD): pops p_opp, enforces min_distance + grid-round vs rp0, sets rp2 = p_opp
    //   ENDF (0x2D)
    vec![
        0xB0, 0x00, // PUSHB[0] 0
        0x2C, // FDEF
        0x2F, // MDAP[1]
        0xCD, // MDRP[0,1,1,01]
        0x2D, // ENDF
    ]
}

fn build_prep() -> Vec<u8> {
    // Enable smart dropout control across small sizes, set 1px min distance & CVT cut-in,
    // and inhibit gridfitting above 48 ppem.
    vec![
        0xB0, 0x02, // PUSHB[0] 2
        0x8D, // SCANTYPE
        0xB8, 0x01, 0xFF, // PUSHW[0] 0x01FF
        0x85, // SCANCTRL
        0xB0, 0x40, // PUSHB[0] 64 (1.0 px in F26Dot6)
        0x1A, // SMD
        0xB0, 0x44, // PUSHB[0] 68 (~1.0625 px CVT cut-in)
        0x1D, // SCVTCI
        0x4B, // MPPEM
        0xB0, 0x30, // PUSHB[0] 48
        0x52, // GT (MPPEM > 48)
        0x58, // IF
        0xB1, 0x01, 0x01, // PUSHB[1] value=1, selector=1
        0x8E, // INSTCTRL (inhibit grid-fitting when ppem > 48)
        0x59, // EIF
    ]
}

/// Apply `TrueTypeHinting::StemGrid` to all `Simple` glyphs and build font-level `fpgm`/`prep`/`cvt `/`gasp` tables.
pub fn apply_stem_grid_hinting(glyphs: &mut [Glyph], metrics: &FontMetrics) -> HintingTables {
    let upem = metrics.units_per_em;
    let mut max_instr_len: u16 = 0;
    let mut max_stack: u16 = 16;

    let mut all_h_thicks = Vec::new();
    let mut all_v_thicks = Vec::new();
    let mut y_max_samples = Vec::new();
    let mut y_min_samples = Vec::new();

    for glyph in glyphs.iter_mut() {
        if let Glyph::Simple(sg) = glyph {
            y_max_samples.push(i32::from(sg.bbox.y_max));
            y_min_samples.push(i32::from(sg.bbox.y_min));
            let (len, stk, hs, vs) = hint_simple_glyph(sg, upem);
            max_instr_len = max_instr_len.max(len);
            max_stack = max_stack.max(stk);
            all_h_thicks.extend(hs);
            all_v_thicks.extend(vs);
        }
    }

    let median_or = |mut vals: Vec<i32>, fallback: i32| -> i16 {
        if vals.is_empty() {
            fallback.clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16
        } else {
            vals.sort_unstable();
            vals[vals.len() / 2].clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16
        }
    };

    let top_zone = median_or(y_max_samples, i32::from(metrics.ascender) * 9 / 10);
    let bottom_zone = median_or(y_min_samples, i32::from(metrics.descender) / 2);
    let std_h_stem = median_or(all_h_thicks, scale_upem(64, upem));
    let std_v_stem = median_or(all_v_thicks, scale_upem(88, upem));

    let cvt_values: [i16; 5] = [0, top_zone, bottom_zone, std_h_stem, std_v_stem];
    let mut cvt = Vec::with_capacity(cvt_values.len() * 2);
    for v in cvt_values {
        cvt.extend_from_slice(&v.to_be_bytes());
    }

    let gasp = Gasp {
        version: 1,
        num_ranges: 1,
        gasp_ranges: vec![GaspRange {
            range_max_ppem: u16::MAX,
            range_gasp_behavior: GaspRangeBehavior::GASP_GRIDFIT
                | GaspRangeBehavior::GASP_DOGRAY
                | GaspRangeBehavior::GASP_SYMMETRIC_GRIDFIT
                | GaspRangeBehavior::GASP_SYMMETRIC_SMOOTHING,
        }],
    };

    HintingTables {
        fpgm: build_fpgm(),
        prep: build_prep(),
        cvt,
        gasp,
        max_zones: 2,
        max_twilight_points: 0,
        max_storage: 0,
        max_function_defs: 1,
        max_instruction_defs: 0,
        max_stack_elements: max_stack,
        max_size_of_instructions: max_instr_len,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::outline::bezpath_to_simple_glyph;
    use kurbo::BezPath;

    #[test]
    fn detects_stems_on_kanji_cross_and_emits_instructions() {
        // Vertical stroke (kage x=100, width ~10 -> EM x ~900..1100) + horizontal stroke (kage y=100 -> EM y ~750..850)
        // Emitted as CW outer contours matching KAGE outline conversion.
        let mut p = BezPath::new();
        // Horizontal bar in KAGE space (y-down): top y=95, bottom y=105
        p.move_to((20.0, 95.0));
        p.line_to((180.0, 95.0));
        p.line_to((180.0, 105.0));
        p.line_to((20.0, 105.0));
        p.close_path();
        // Vertical bar in KAGE space (y-down): left x=94, right x=106
        p.move_to((94.0, 20.0));
        p.line_to((106.0, 20.0));
        p.line_to((106.0, 180.0));
        p.line_to((94.0, 180.0));
        p.close_path();

        let metrics = FontMetrics::default();
        let g = bezpath_to_simple_glyph("cross", &p, &metrics, 0.5, true).unwrap();
        let Glyph::Simple(mut sg) = g else {
            panic!("expected SimpleGlyph");
        };

        let orig_contours = sg.contours.clone();
        let (h_stems, v_stems, total_pts) = detect_stems_on_simple_glyph(&sg, metrics.units_per_em);
        assert_eq!(total_pts, 8);
        assert_eq!(h_stems.len(), 1, "expected 1 horizontal stem");
        assert_eq!(v_stems.len(), 1, "expected 1 vertical stem");

        let mut glyphs = vec![Glyph::Simple(sg.clone())];
        let tables = apply_stem_grid_hinting(&mut glyphs, &metrics);
        let Glyph::Simple(hinted_sg) = &glyphs[0] else {
            panic!("expected SimpleGlyph");
        };
        assert_eq!(hinted_sg.contours, orig_contours);
        assert!(!hinted_sg.instructions.is_empty());
        assert!(tables.max_size_of_instructions > 0);
        assert_eq!(tables.max_function_defs, 1);
        assert_eq!(tables.cvt.len(), 10);
        assert!(!tables.fpgm.is_empty());
        assert!(!tables.prep.is_empty());
        let (len, stk, _, _) = hint_simple_glyph(&mut sg, metrics.units_per_em);
        assert_eq!(len, hinted_sg.instructions.len() as u16);
        assert!(stk >= 8);
    }

    #[test]
    fn flat_counter_gap_is_not_mistaken_for_solid_stem() {
        // Two separated horizontal bars (top at KAGE y=40..50, bottom at KAGE y=80..90).
        // The 30-KAGE-unit white gap between them (~307 FUnits) has opposite edge winding
        // (top bar bottom is filled-above, bottom bar top is filled-below) and must NOT become a stem.
        let mut p = BezPath::new();
        for (y0, y1) in [(40.0, 50.0), (80.0, 90.0)] {
            p.move_to((20.0, y0));
            p.line_to((180.0, y0));
            p.line_to((180.0, y1));
            p.line_to((20.0, y1));
            p.close_path();
        }
        let metrics = FontMetrics::default();
        let Glyph::Simple(sg) = bezpath_to_simple_glyph("eq", &p, &metrics, 0.5, false).unwrap()
        else {
            panic!("expected SimpleGlyph");
        };
        let (h_stems, v_stems, _) = detect_stems_on_simple_glyph(&sg, metrics.units_per_em);
        assert_eq!(h_stems.len(), 2);
        assert!(v_stems.is_empty());
        for s in &h_stems {
            assert!((s.thickness - 102).abs() <= 2);
        }
    }
}

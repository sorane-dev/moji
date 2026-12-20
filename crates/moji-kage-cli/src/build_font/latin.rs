use kurbo::{BezPath, Shape};

use super::{CliLatinMetrics, GlyphTarget};

#[inline]
pub(super) fn is_combining_zero_width(ch: char, ref_aw: u16) -> bool {
    ref_aw == 0
        && matches!(
            ch as u32,
            0x0300..=0x036F | 0x1DC0..=0x1DFF | 0x20D0..=0x20FF | 0xFE20..=0xFE2F | 0x3099..=0x309A
        )
}

#[inline]
pub(super) fn is_halfwidth_candidate(ch: char, ref_aw: u16) -> bool {
    let cp = ch as u32;
    matches!(
        cp,
        0x0020..=0x007E
            | 0x00A0..=0x036F
            | 0x0370..=0x03FF
            | 0x0400..=0x04FF
            | 0xFF61..=0xFFDC
            | 0xFFE8..=0xFFEE
    ) || (ref_aw < 1500 && !matches!(cp, 0x3000..=0x303F | 0xFF01..=0xFF60))
}

pub(super) fn determine_advance_width(target: &GlyphTarget, path: &BezPath, upem: u16) -> u16 {
    let Some(&ch) = target.base_cps.first() else {
        return upem;
    };
    if is_combining_zero_width(ch, target.ref_advance_width) {
        return 0;
    }
    let hw = is_halfwidth_candidate(ch, target.ref_advance_width);
    if !hw {
        return upem;
    }
    if path.elements().is_empty() || path.bounding_box().x1 <= 108.0 {
        upem / 2
    } else {
        upem
    }
}

pub(super) fn translate_bezpath_x(path: &mut BezPath, dx: f64) {
    if dx.abs() > 1e-9 {
        path.apply_affine(kurbo::Affine::translate((dx, 0.0)));
    }
}

pub(super) fn translate_bezpath_y(path: &mut BezPath, dy: f64) {
    if dy.abs() > 1e-9 {
        path.apply_affine(kurbo::Affine::translate((0.0, dy)));
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum LatinBaselineKind {
    Flat,
    Round,
    UniformShift,
}

const GLYPHWIKI_LATIN_BASELINE_KAGE: f64 = 172.2;
const LATIN_ROUND_OVERSHOOT_KAGE: f64 = 1.4;

pub(super) fn classify_latin_baseline(ch: char) -> Option<LatinBaselineKind> {
    match ch {
        'A' | 'B' | 'D' | 'E' | 'F' | 'H' | 'I' | 'K' | 'L' | 'M' | 'N' | 'P' | 'R' | 'T' | 'V'
        | 'W' | 'X' | 'Y' | 'Z' | 'b' | 'd' | 'f' | 'h' | 'i' | 'k' | 'l' | 'm' | 'n' | 'r'
        | 'v' | 'w' | 'x' | 'z' | '1' | '2' | '4' | '7' | '.' | '!' | '?' | ':' => {
            Some(LatinBaselineKind::Flat)
        }
        'C' | 'G' | 'J' | 'O' | 'S' | 'U' | 'a' | 'c' | 'e' | 'o' | 's' | 't' | 'u' | '0'
        | '3' | '5' | '6' | '8' | '9' => Some(LatinBaselineKind::Round),
        '\u{0021}'..='\u{007E}'
        | '\u{00A1}'..='\u{024F}'
        | '\u{0370}'..='\u{03FF}'
        | '\u{0400}'..='\u{04FF}'
        | '\u{2018}'..='\u{201D}' => Some(LatinBaselineKind::UniformShift),
        _ => None,
    }
}

#[inline]
pub(super) fn latin_baseline_kage_for_metrics(upem: u16, ascender: i16) -> f64 {
    200.0 * f64::from(ascender) / f64::from(upem)
}

pub(super) fn compute_latin_baseline_dy(ch: char, y1_kage: f64, baseline_kage: f64) -> f64 {
    match classify_latin_baseline(ch) {
        Some(LatinBaselineKind::Flat) if (135.0..=192.0).contains(&y1_kage) => {
            (baseline_kage - y1_kage).clamp(-10.0, 24.0)
        }
        Some(LatinBaselineKind::Round) if (135.0..=192.0).contains(&y1_kage) => {
            (baseline_kage + LATIN_ROUND_OVERSHOOT_KAGE - y1_kage).clamp(-10.0, 24.0)
        }
        Some(LatinBaselineKind::UniformShift) if y1_kage <= 208.0 => {
            (baseline_kage - GLYPHWIKI_LATIN_BASELINE_KAGE).clamp(-6.0, 8.0)
        }
        _ => 0.0,
    }
}

pub(super) fn adjust_glyph_metrics_for_latin(
    target: &GlyphTarget,
    path: &mut BezPath,
    upem: u16,
    ascender: i16,
    latin_metrics: CliLatinMetrics,
) -> u16 {
    let base_aw = determine_advance_width(target, path, upem);
    if latin_metrics == CliLatinMetrics::Halfwidth {
        return base_aw;
    }
    let Some(&ch) = target.base_cps.first() else {
        return base_aw;
    };
    if is_combining_zero_width(ch, target.ref_advance_width) {
        return base_aw;
    }
    if target.base_cps.iter().any(|&c| {
        let u = c as u32;
        u >= 0x3000 || (0xFF01..=0xFF60).contains(&u)
    }) {
        return base_aw;
    }

    let upem_f = f64::from(upem);
    let baseline_kage = latin_baseline_kage_for_metrics(upem, ascender);
    if ch == ' ' || ch == '\u{00A0}' {
        return (0.28 * upem_f).round() as u16;
    }
    if ch.is_ascii_digit() {
        let hw = upem / 2;
        if !path.elements().is_empty() {
            let scale = upem_f / 200.0;
            let bb = path.bounding_box();
            let dy = compute_latin_baseline_dy(ch, bb.y1, baseline_kage);
            translate_bezpath_y(path, dy);
            let x0_em = bb.x0 * scale;
            let x1_em = bb.x1 * scale;
            let hw_f = f64::from(hw);
            if x0_em < 0.0 || x1_em > hw_f {
                let ink_w_em = x1_em - x0_em;
                let target_x0_em = ((hw_f - ink_w_em) * 0.5).max(0.0);
                translate_bezpath_x(path, (target_x0_em - x0_em) / scale);
            }
        }
        return hw;
    }

    let cp = ch as u32;
    let is_prop_target = (0x0021..=0x007E).contains(&cp)
        || (((0x00A1..=0x024F).contains(&cp)
            || (0x0370..=0x03FF).contains(&cp)
            || (0x0400..=0x04FF).contains(&cp)
            || (0x2018..=0x201D).contains(&cp))
            && base_aw < upem);
    if !is_prop_target || path.elements().is_empty() {
        return base_aw;
    }

    let scale = upem_f / 200.0;
    let bb = path.bounding_box();
    let x0_em = bb.x0 * scale;
    let x1_em = bb.x1 * scale;
    let ink_w_em = x1_em - x0_em;
    if ink_w_em <= 0.0 || ink_w_em > 0.92 * upem_f {
        return base_aw;
    }

    let (lsb_r, rsb_r) = match ch {
        '_' => (0.0, 0.0),
        '(' | '[' | '{' => (0.065, 0.035),
        ')' | ']' | '}' => (0.035, 0.065),
        '!' | '\'' | '"' | ',' | '.' | ':' | ';' | '|' | '`' | '\u{2018}'..='\u{201D}' => {
            (0.065, 0.065)
        }
        'I' | 'i' | 'j' | 'l' => (0.055, 0.055),
        'A' | 'M' | 'V' | 'W' | 'X' | 'Y' | 'm' | 'n' | 'v' | 'w' | 'y' => (0.040, 0.040),
        _ => (0.048, 0.048),
    };
    let lsb_em = (lsb_r * upem_f).round();
    let rsb_em = (rsb_r * upem_f).round();
    let dy = compute_latin_baseline_dy(ch, bb.y1, baseline_kage);
    translate_bezpath_y(path, dy);
    translate_bezpath_x(path, (lsb_em - x0_em) / scale);
    (lsb_em + ink_w_em + rsb_em).round().clamp(1.0, upem_f) as u16
}

pub(super) fn normalize_variable_latin_y(
    ch: char,
    master_paths: &mut [BezPath],
    def_y1: f64,
    baseline_kage: f64,
) {
    let kind = classify_latin_baseline(ch);
    if matches!(kind, Some(LatinBaselineKind::Flat | LatinBaselineKind::Round)) {
        if (135.0..=192.0).contains(&def_y1) {
            for p in master_paths.iter_mut() {
                if !p.elements().is_empty() {
                    let dy = compute_latin_baseline_dy(ch, p.bounding_box().y1, baseline_kage);
                    translate_bezpath_y(p, dy);
                }
            }
        }
    } else if matches!(kind, Some(LatinBaselineKind::UniformShift)) {
        let dy = compute_latin_baseline_dy(ch, def_y1, baseline_kage);
        if dy.abs() > 1e-9 {
            for p in master_paths.iter_mut() {
                if !p.elements().is_empty() {
                    translate_bezpath_y(p, dy);
                }
            }
        }
    }
}

pub(super) fn adjust_variable_glyph_metrics_for_latin(
    target: &GlyphTarget,
    master_paths: &mut [BezPath],
    default_idx: usize,
    upem: u16,
    ascender: i16,
    latin_metrics: CliLatinMetrics,
) -> Vec<u16> {
    let m_count = master_paths.len();
    let def_path = &master_paths[default_idx];
    let base_aw = determine_advance_width(target, def_path, upem);
    let upem_f = f64::from(upem);
    let scale = upem_f / 200.0;
    let baseline_kage = latin_baseline_kage_for_metrics(upem, ascender);

    if latin_metrics == CliLatinMetrics::Halfwidth {
        if base_aw == upem / 2 {
            let hw = upem / 2;
            let hw_f = f64::from(hw);
            for p in master_paths.iter_mut() {
                if !p.elements().is_empty() {
                    let bb = p.bounding_box();
                    let x0_em = bb.x0 * scale;
                    let x1_em = bb.x1 * scale;
                    if x0_em < 0.0 || x1_em > hw_f {
                        let ink_w_em = x1_em - x0_em;
                        let target_x0_em = ((hw_f - ink_w_em) * 0.5).max(0.0);
                        translate_bezpath_x(p, (target_x0_em - x0_em) / scale);
                    }
                }
            }
        }
        return vec![base_aw; m_count];
    }

    let Some(&ch) = target.base_cps.first() else {
        return vec![base_aw; m_count];
    };
    if is_combining_zero_width(ch, target.ref_advance_width)
        || target
            .base_cps
            .iter()
            .any(|&c| (c as u32) >= 0x3000 || (0xFF01..=0xFF60).contains(&(c as u32)))
    {
        return vec![base_aw; m_count];
    }

    if ch == ' ' || ch == '\u{00A0}' {
        return vec![(0.28 * upem_f).round() as u16; m_count];
    }
    if ch.is_ascii_digit() {
        let hw = upem / 2;
        let hw_f = f64::from(hw);
        if !def_path.elements().is_empty() {
            let def_y1 = def_path.bounding_box().y1;
            normalize_variable_latin_y(ch, master_paths, def_y1, baseline_kage);
        }
        for p in master_paths.iter_mut() {
            if !p.elements().is_empty() {
                let bb = p.bounding_box();
                let x0_em = bb.x0 * scale;
                let x1_em = bb.x1 * scale;
                if x0_em < 0.0 || x1_em > hw_f {
                    let ink_w_em = x1_em - x0_em;
                    let target_x0_em = ((hw_f - ink_w_em) * 0.5).max(0.0);
                    translate_bezpath_x(p, (target_x0_em - x0_em) / scale);
                }
            }
        }
        return vec![hw; m_count];
    }

    let cp = ch as u32;
    let is_prop_target = (0x0021..=0x007E).contains(&cp)
        || (((0x00A1..=0x024F).contains(&cp)
            || (0x0370..=0x03FF).contains(&cp)
            || (0x0400..=0x04FF).contains(&cp)
            || (0x2018..=0x201D).contains(&cp))
            && base_aw < upem);
    if !is_prop_target || def_path.elements().is_empty() {
        return vec![base_aw; m_count];
    }

    let def_bb = def_path.bounding_box();
    let def_ink_w_em = (def_bb.x1 - def_bb.x0) * scale;
    if def_ink_w_em <= 0.0 || def_ink_w_em > 0.92 * upem_f {
        return vec![base_aw; m_count];
    }
    let def_y1 = def_bb.y1;

    let (lsb_r, rsb_r) = match ch {
        '_' => (0.0, 0.0),
        '(' | '[' | '{' => (0.065, 0.035),
        ')' | ']' | '}' => (0.035, 0.065),
        '!' | '\'' | '"' | ',' | '.' | ':' | ';' | '|' | '`' | '\u{2018}'..='\u{201D}' => {
            (0.065, 0.065)
        }
        'I' | 'i' | 'j' | 'l' => (0.055, 0.055),
        'A' | 'M' | 'V' | 'W' | 'X' | 'Y' | 'm' | 'n' | 'v' | 'w' | 'y' => (0.040, 0.040),
        _ => (0.048, 0.048),
    };
    let lsb_em = (lsb_r * upem_f).round();
    let rsb_em = (rsb_r * upem_f).round();

    normalize_variable_latin_y(ch, master_paths, def_y1, baseline_kage);

    let mut advs = Vec::with_capacity(m_count);
    for p in master_paths.iter_mut() {
        if p.elements().is_empty() {
            advs.push(base_aw);
        } else {
            let bb = p.bounding_box();
            let x0_em = bb.x0 * scale;
            let ink_w_em = (bb.x1 - bb.x0) * scale;
            translate_bezpath_x(p, (lsb_em - x0_em) / scale);
            advs.push((lsb_em + ink_w_em + rsb_em).round().clamp(1.0, upem_f) as u16);
        }
    }
    advs
}

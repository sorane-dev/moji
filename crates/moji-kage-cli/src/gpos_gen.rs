//! Clean-room OpenType `GPOS` feature generator for Bunsen fonts.
//!
//! Derives `halt`, `vhal`, `palt`, `vpal`, `chws`, `vchw`, and contour-aware `kern` adjustments
//! strictly from the generated glyph outlines (`GlyphEntry.path` in KAGE 0..200 coordinates),
//! `GlyphEntry.advance_width`, and `vertical_subs` mappings.

use std::collections::{BTreeMap, HashMap, HashSet};

use kurbo::{Affine, PathEl, Point, Shape};
use moji_kage_font::{
    ClassPairPosRule, ClassPairPosTable, FontMetrics, GlyphEntry, GposSpec, GposValue,
    PairPosAdjustment, SinglePosAdjustment, VerticalSubstitution,
};

const OPEN_YAKUMONO: &[char] = &[
    '‘', '“', '〈', '《', '「', '『', '【', '〔', '〖', '〘', '〚', '〝', '（', '［', '｛', '｟',
];

const CLOSE_YAKUMONO: &[char] = &[
    '’', '”', '、', '。', '〉', '》', '」', '』', '】', '〕', '〗', '〙', '〛', '〞', '〟', '）', '，',
    '．', '］', '｝', '｠',
];

const MID_YAKUMONO: &[char] = &['・', '：', '；'];

const OTHER_PALT_PUNCT: &[char] = &['！', '？', '〜', '～'];

const KERN_BANDS: usize = 32;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum YakumonoKind {
    Open,
    Close,
    Mid,
    OtherPunct,
    Kana,
}

#[inline]
fn is_kana(ch: char) -> bool {
    matches!(
        ch as u32,
        0x3041..=0x3096 | 0x309D..=0x309E | 0x30A1..=0x30FA | 0x30FC..=0x30FE
    )
}

#[inline]
fn is_kern_punct(ch: char) -> bool {
    matches!(
        ch,
        '.' | ',' | ':' | ';' | '\'' | '"' | '-' | '/' | '?' | '!' | '‘' | '’' | '“' | '”'
    )
}

#[inline]
fn is_low_or_quote_punct(ch: char) -> bool {
    matches!(ch, '.' | ',' | '\'' | '"' | '‘' | '’' | '“' | '”')
}

#[inline]
fn latin1_base_letter(ch: char) -> Option<char> {
    match ch {
        'À'..='Å' => Some('A'),
        'Ç' => Some('C'),
        'È'..='Ë' => Some('E'),
        'Ì'..='Ï' => Some('I'),
        'Ñ' => Some('N'),
        'Ò'..='Ö' | 'Ø' => Some('O'),
        'Ù'..='Ü' => Some('U'),
        'Ý' => Some('Y'),
        'à'..='å' => Some('a'),
        'ç' => Some('c'),
        'è'..='ë' => Some('e'),
        'ì'..='ï' => Some('i'),
        'ñ' => Some('n'),
        'ò'..='ö' | 'ø' => Some('o'),
        'ù'..='ü' => Some('u'),
        'ý' | 'ÿ' => Some('y'),
        _ => None,
    }
}

#[inline]
fn is_kern_candidate(ch: char) -> bool {
    ch.is_ascii_alphabetic() || is_kern_punct(ch)
}

struct KernGlyphProfile {
    name: String,
    ch: char,
    left_gap: [f64; KERN_BANDS],
    right_gap: [f64; KERN_BANDS],
}

fn build_kern_profile(entry: &GlyphEntry, ch: char, adv_em: f64, metrics: &FontMetrics) -> KernGlyphProfile {
    let upem = f64::from(metrics.units_per_em);
    let scale = upem / 200.0;
    let asc = f64::from(metrics.ascender);
    let y_min = -0.20 * upem;
    let y_max = 0.85 * upem;
    let band_h = (y_max - y_min) / KERN_BANDS as f64;

    let mut min_x = [f64::INFINITY; KERN_BANDS];
    let mut max_x = [f64::NEG_INFINITY; KERN_BANDS];

    let mut record_segment = |p0: Point, p1: Point| {
        let (lo_p, hi_p) = if p0.y <= p1.y { (p0, p1) } else { (p1, p0) };
        if hi_p.y < y_min || lo_p.y > y_max {
            return;
        }
        let b_start = ((lo_p.y - y_min) / band_h).floor().clamp(0.0, (KERN_BANDS - 1) as f64) as usize;
        let b_end = ((hi_p.y - y_min) / band_h).floor().clamp(0.0, (KERN_BANDS - 1) as f64) as usize;
        let dy = hi_p.y - lo_p.y;
        for b in b_start..=b_end {
            let by0 = y_min + b as f64 * band_h;
            let by1 = by0 + band_h;
            let sy0 = lo_p.y.max(by0);
            let sy1 = hi_p.y.min(by1);
            if sy1 < sy0 - 1e-6 {
                continue;
            }
            if dy.abs() < 1e-9 {
                min_x[b] = min_x[b].min(lo_p.x).min(hi_p.x);
                max_x[b] = max_x[b].max(lo_p.x).max(hi_p.x);
            } else {
                let t0 = ((sy0 - lo_p.y) / dy).clamp(0.0, 1.0);
                let t1 = ((sy1 - lo_p.y) / dy).clamp(0.0, 1.0);
                let x0 = lo_p.x + (hi_p.x - lo_p.x) * t0;
                let x1 = lo_p.x + (hi_p.x - lo_p.x) * t1;
                min_x[b] = min_x[b].min(x0).min(x1);
                max_x[b] = max_x[b].max(x0).max(x1);
            }
        }
    };

    // Transform KAGE (0..200, y-down) to EM coordinates (y-up, baseline 0).
    let em_path = Affine::new([scale, 0.0, 0.0, -scale, 0.0, asc]) * &entry.path;
    let mut start = Point::ZERO;
    let mut cur = Point::ZERO;
    let mut has_cur = false;
    kurbo::flatten(&em_path, 0.5, |el| match el {
        PathEl::MoveTo(p) => {
            start = p;
            cur = p;
            has_cur = true;
        }
        PathEl::LineTo(p) => {
            if has_cur {
                record_segment(cur, p);
            }
            cur = p;
            has_cur = true;
        }
        PathEl::ClosePath => {
            if has_cur {
                record_segment(cur, start);
                cur = start;
            }
        }
        PathEl::QuadTo(..) | PathEl::CurveTo(..) => {}
    });

    let mut left_gap = [f64::INFINITY; KERN_BANDS];
    let mut right_gap = [f64::INFINITY; KERN_BANDS];
    for b in 0..KERN_BANDS {
        if min_x[b].is_finite() {
            left_gap[b] = min_x[b];
        }
        if max_x[b].is_finite() {
            right_gap[b] = adv_em - max_x[b];
        }
    }

    KernGlyphProfile {
        name: entry.name.clone(),
        ch,
        left_gap,
        right_gap,
    }
}

fn compute_proportional_trims(
    blank_a: f64,
    blank_b: f64,
    target_a: f64,
    target_b: f64,
    upem: f64,
) -> Option<(i16, i16)> {
    let mut ta = (blank_a - target_a).max(0.0);
    let mut tb = (blank_b - target_b).max(0.0);
    let max_trim = 0.75 * upem;
    let sum = ta + tb;
    if sum > max_trim && sum > 0.0 {
        let factor = max_trim / sum;
        ta *= factor;
        tb *= factor;
    }
    let min_trim = (0.02 * upem).round() as i32;
    let tai = ta.round() as i32;
    let tbi = tb.round() as i32;
    if tai + tbi < min_trim {
        return None;
    }
    Some((tai as i16, tbi as i16))
}

/// Generates a clean-room [`GposSpec`] (`halt`, `vhal`, `chws`, `vchw`, `palt`, `vpal`, `kern`)
/// directly from font glyph geometry, `vertical_subs`, and `metrics`.
pub fn collect_gpos_spec(
    entries: &[GlyphEntry],
    vertical_subs: &[VerticalSubstitution],
    metrics: &FontMetrics,
    proportional_latin: bool,
) -> GposSpec {
    let upem_u16 = metrics.units_per_em;
    let upem = f64::from(upem_u16);
    let scale = upem / 200.0;
    let half = (upem_u16 / 2) as i16;
    let quarter = (upem_u16 / 4) as i16;

    let name_to_idx: HashMap<&str, usize> = entries
        .iter()
        .enumerate()
        .map(|(i, e)| (e.name.as_str(), i))
        .collect();
    let base_to_vert_idx: HashMap<&str, usize> = vertical_subs
        .iter()
        .filter_map(|sub| {
            name_to_idx
                .get(sub.to_glyph.as_str())
                .map(|&idx| (sub.from_glyph.as_str(), idx))
        })
        .collect();

    let mut cp_to_idx: BTreeMap<char, usize> = BTreeMap::new();
    for (idx, entry) in entries.iter().enumerate() {
        for &ch in &entry.codepoints {
            cp_to_idx.entry(ch).or_insert(idx);
        }
    }

    let mut spec = GposSpec::default();
    let mut seen_halt: HashSet<String> = HashSet::new();
    let mut seen_palt: HashSet<String> = HashSet::new();
    let mut seen_chws: HashSet<String> = HashSet::new();
    let mut chws_classes: Vec<(String, u16)> = Vec::new();

    let mut seen_vhal: HashSet<String> = HashSet::new();
    let mut seen_vpal: HashSet<String> = HashSet::new();
    let mut seen_vchw: HashSet<String> = HashSet::new();
    let mut vchw_classes: Vec<(String, u16)> = Vec::new();

    let is_fullwidth_entry = |entry: &GlyphEntry| -> bool {
        entry.advance_width.unwrap_or(upem_u16) == upem_u16 && !entry.path.elements().is_empty()
    };

    let mut yakumono_targets: Vec<(char, YakumonoKind)> = Vec::new();
    for &ch in OPEN_YAKUMONO {
        yakumono_targets.push((ch, YakumonoKind::Open));
    }
    for &ch in CLOSE_YAKUMONO {
        yakumono_targets.push((ch, YakumonoKind::Close));
    }
    for &ch in MID_YAKUMONO {
        yakumono_targets.push((ch, YakumonoKind::Mid));
    }
    for &ch in OTHER_PALT_PUNCT {
        yakumono_targets.push((ch, YakumonoKind::OtherPunct));
    }
    for &ch in cp_to_idx.keys() {
        if is_kana(ch) {
            yakumono_targets.push((ch, YakumonoKind::Kana));
        }
    }

    for (ch, kind) in yakumono_targets {
        let Some(&base_idx) = cp_to_idx.get(&ch) else {
            continue;
        };
        let base_entry = &entries[base_idx];
        if !is_fullwidth_entry(base_entry) {
            continue;
        }

        let bb = base_entry.path.bounding_box();
        let left_blank = bb.x0 * scale;
        let right_blank = upem - bb.x1 * scale;

        // Horizontal `halt` & `chws` with geometric half-em guard (excludes wide 《 / 》).
        match kind {
            YakumonoKind::Open if left_blank >= 0.48 * upem => {
                if seen_halt.insert(base_entry.name.clone()) {
                    spec.halt.push(SinglePosAdjustment::new(
                        base_entry.name.clone(),
                        GposValue::new(-half, 0, -half, 0),
                    ));
                }
                if seen_chws.insert(base_entry.name.clone()) {
                    chws_classes.push((base_entry.name.clone(), 1));
                }
            }
            YakumonoKind::Close if right_blank >= 0.48 * upem => {
                if seen_halt.insert(base_entry.name.clone()) {
                    spec.halt.push(SinglePosAdjustment::new(
                        base_entry.name.clone(),
                        GposValue::x_advance(-half),
                    ));
                }
                if seen_chws.insert(base_entry.name.clone()) {
                    chws_classes.push((base_entry.name.clone(), 2));
                }
            }
            YakumonoKind::Mid if left_blank >= 0.24 * upem && right_blank >= 0.24 * upem => {
                if seen_halt.insert(base_entry.name.clone()) {
                    spec.halt.push(SinglePosAdjustment::new(
                        base_entry.name.clone(),
                        GposValue::new(-quarter, 0, -half, 0),
                    ));
                }
                if seen_chws.insert(base_entry.name.clone()) {
                    chws_classes.push((base_entry.name.clone(), 3));
                }
            }
            _ => {}
        }

        // Horizontal `palt`
        let (target_l, target_r) = match kind {
            YakumonoKind::Open => (0.06 * upem, 0.05 * upem),
            YakumonoKind::Close => (0.05 * upem, 0.06 * upem),
            YakumonoKind::Mid | YakumonoKind::OtherPunct => (0.06 * upem, 0.06 * upem),
            YakumonoKind::Kana => (0.075 * upem, 0.075 * upem),
        };
        if seen_palt.insert(base_entry.name.clone())
            && let Some((tl, tr)) =
                compute_proportional_trims(left_blank, right_blank, target_l, target_r, upem)
        {
            spec.palt.push(SinglePosAdjustment::new(
                base_entry.name.clone(),
                GposValue::new(-tl, 0, -(tl + tr), 0),
            ));
        }

        // Vertical glyph lookup for `vhal` / `vchw` and `vpal`.
        let vert_idx_opt = base_to_vert_idx.get(base_entry.name.as_str()).copied();

        let vhal_idx_opt = match vert_idx_opt {
            Some(vi) => Some(vi),
            None if kind == YakumonoKind::Mid => Some(base_idx),
            None => None,
        };
        if let Some(vi) = vhal_idx_opt {
            let ve = &entries[vi];
            if !ve.path.elements().is_empty() {
                let vbb = ve.path.bounding_box();
                let top_blank = vbb.y0 * scale;
                let bot_blank = upem - vbb.y1 * scale;
                match kind {
                    YakumonoKind::Open if top_blank >= 0.48 * upem => {
                        if seen_vhal.insert(ve.name.clone()) {
                            spec.vhal.push(SinglePosAdjustment::new(
                                ve.name.clone(),
                                GposValue::new(0, half, 0, -half),
                            ));
                        }
                        if seen_vchw.insert(ve.name.clone()) {
                            vchw_classes.push((ve.name.clone(), 1));
                        }
                    }
                    YakumonoKind::Close if bot_blank >= 0.48 * upem => {
                        if seen_vhal.insert(ve.name.clone()) {
                            spec.vhal.push(SinglePosAdjustment::new(
                                ve.name.clone(),
                                GposValue::y_advance(-half),
                            ));
                        }
                        if seen_vchw.insert(ve.name.clone()) {
                            vchw_classes.push((ve.name.clone(), 2));
                        }
                    }
                    YakumonoKind::Mid if top_blank >= 0.24 * upem && bot_blank >= 0.24 * upem => {
                        if seen_vhal.insert(ve.name.clone()) {
                            spec.vhal.push(SinglePosAdjustment::new(
                                ve.name.clone(),
                                GposValue::new(0, quarter, 0, -half),
                            ));
                        }
                        if seen_vchw.insert(ve.name.clone()) {
                            vchw_classes.push((ve.name.clone(), 3));
                        }
                    }
                    _ => {}
                }
            }
        }

        let vpal_idx = vert_idx_opt.unwrap_or(base_idx);
        let vpe = &entries[vpal_idx];
        if !vpe.path.elements().is_empty() && seen_vpal.insert(vpe.name.clone()) {
            let vbb = vpe.path.bounding_box();
            let top_blank = vbb.y0 * scale;
            let bot_blank = upem - vbb.y1 * scale;
            let (target_t, target_b) = match kind {
                YakumonoKind::Open => (0.06 * upem, 0.05 * upem),
                YakumonoKind::Close => (0.05 * upem, 0.06 * upem),
                YakumonoKind::Mid | YakumonoKind::OtherPunct => (0.06 * upem, 0.06 * upem),
                YakumonoKind::Kana => (0.075 * upem, 0.075 * upem),
            };
            if let Some((tt, tb)) =
                compute_proportional_trims(top_blank, bot_blank, target_t, target_b, upem)
            {
                spec.vpal.push(SinglePosAdjustment::new(
                    vpe.name.clone(),
                    GposValue::new(0, tt, 0, -(tt + tb)),
                ));
            }
        }
    }

    if !chws_classes.is_empty() {
        spec.chws_classes = Some(ClassPairPosTable {
            class1_glyphs: chws_classes.clone(),
            class2_glyphs: chws_classes,
            rules: vec![
                ClassPairPosRule::first_only(1, 1, GposValue::x_advance(-half)),
                ClassPairPosRule::first_only(2, 1, GposValue::x_advance(-half)),
                ClassPairPosRule::first_only(2, 2, GposValue::x_advance(-half)),
                ClassPairPosRule::first_only(1, 3, GposValue::x_advance(-quarter)),
                ClassPairPosRule::first_only(2, 3, GposValue::x_advance(-quarter)),
                ClassPairPosRule::first_only(3, 1, GposValue::x_advance(-quarter)),
                ClassPairPosRule::first_only(3, 2, GposValue::x_advance(-quarter)),
                ClassPairPosRule::first_only(3, 3, GposValue::x_advance(-quarter)),
            ],
        });
    }

    if !vchw_classes.is_empty() {
        spec.vchw_classes = Some(ClassPairPosTable {
            class1_glyphs: vchw_classes.clone(),
            class2_glyphs: vchw_classes,
            rules: vec![
                ClassPairPosRule::first_only(1, 1, GposValue::y_advance(-half)),
                ClassPairPosRule::first_only(2, 1, GposValue::y_advance(-half)),
                ClassPairPosRule::first_only(2, 2, GposValue::y_advance(-half)),
                ClassPairPosRule::first_only(1, 3, GposValue::y_advance(-quarter)),
                ClassPairPosRule::first_only(2, 3, GposValue::y_advance(-quarter)),
                ClassPairPosRule::first_only(3, 1, GposValue::y_advance(-quarter)),
                ClassPairPosRule::first_only(3, 2, GposValue::y_advance(-quarter)),
                ClassPairPosRule::first_only(3, 3, GposValue::y_advance(-quarter)),
            ],
        });
    }

    if proportional_latin {
        let mut profiles: Vec<KernGlyphProfile> = Vec::new();
        let mut seen_kern_names: HashSet<String> = HashSet::new();
        let mut base_to_accented: HashMap<char, Vec<String>> = HashMap::new();
        let mut seen_accented: HashSet<String> = HashSet::new();
        for entry in entries {
            let Some(&ch) = entry.codepoints.first() else {
                continue;
            };
            let Some(adv) = entry.advance_width else {
                continue;
            };
            if adv == 0 || adv >= upem_u16 || entry.path.elements().is_empty() {
                continue;
            }
            if is_kern_candidate(ch) {
                if seen_kern_names.insert(entry.name.clone()) {
                    profiles.push(build_kern_profile(entry, ch, f64::from(adv), metrics));
                }
            } else if let Some(base) = latin1_base_letter(ch)
                && seen_accented.insert(entry.name.clone())
            {
                base_to_accented
                    .entry(base)
                    .or_default()
                    .push(entry.name.clone());
            }
        }

        let n = profiles.len();
        let mut matrix = vec![vec![0i16; n]; n];
        let step = (upem / 200.0).round().max(1.0);
        let min_abs_kern = (0.015 * upem).round();
        for (i, g1) in profiles.iter().enumerate() {
            for (j, g2) in profiles.iter().enumerate() {
                if is_kern_punct(g1.ch) && g1.name == g2.name {
                    continue;
                }
                let mut min_dist = f64::INFINITY;
                for (b1, &rg) in g1.right_gap.iter().enumerate() {
                    if !rg.is_finite() {
                        continue;
                    }
                    let lo = b1.saturating_sub(1);
                    let hi = (b1 + 1).min(KERN_BANDS - 1);
                    for (b2, &lg) in g2.left_gap.iter().enumerate().take(hi + 1).skip(lo) {
                        if !lg.is_finite() {
                            continue;
                        }
                        let diag_pad = if b1 == b2 { 0.0 } else { 0.012 * upem };
                        let d = rg + lg + diag_pad;
                        if d < min_dist {
                            min_dist = d;
                        }
                    }
                }
                let target_gap = if is_low_or_quote_punct(g1.ch) || is_low_or_quote_punct(g2.ch) {
                    0.085 * upem
                } else {
                    0.095 * upem
                };
                if min_dist.is_finite() && min_dist > target_gap + 0.015 * upem {
                    let raw = -((min_dist - target_gap) * 0.72).min(0.14 * upem);
                    let rounded = (raw / step).round() * step;
                    if rounded <= -min_abs_kern {
                        matrix[i][j] = rounded as i16;
                    }
                }
            }
        }

        // Deduplicate identical non-zero rows -> class1 (1..=K1) and columns -> class2 (1..=K2).
        let mut row_map: HashMap<Vec<i16>, u16> = HashMap::new();
        let mut row_ids = vec![0u16; n];
        let mut class1_rows: Vec<Vec<i16>> = Vec::new();
        for (i, row) in matrix.iter().enumerate() {
            if row.iter().all(|&v| v == 0) {
                continue;
            }
            let cid = *row_map.entry(row.clone()).or_insert_with(|| {
                let id = (class1_rows.len() + 1) as u16;
                class1_rows.push(row.clone());
                id
            });
            row_ids[i] = cid;
        }

        let mut col_map: HashMap<Vec<i16>, u16> = HashMap::new();
        let mut col_ids = vec![0u16; n];
        let mut k2 = 0usize;
        for j in 0..n {
            let col: Vec<i16> = (0..n).map(|i| matrix[i][j]).collect();
            if col.iter().all(|&v| v == 0) {
                continue;
            }
            let cid = *col_map.entry(col).or_insert_with(|| {
                k2 += 1;
                k2 as u16
            });
            col_ids[j] = cid;
        }

        let k1 = class1_rows.len();
        if k1 > 0 && k2 > 0 {
            let mut class1_glyphs: Vec<(String, u16)> = Vec::new();
            let mut class2_glyphs: Vec<(String, u16)> = Vec::new();
            let mut total_fmt1_pairs = 0usize;
            let mut active_fmt1_first = 0usize;

            for (i, g1) in profiles.iter().enumerate() {
                let row_nz = matrix[i].iter().filter(|&&v| v != 0).count();
                if row_nz > 0 {
                    let g1_copies = 1 + base_to_accented.get(&g1.ch).map_or(0, Vec::len);
                    active_fmt1_first += g1_copies;
                    for (j, g2) in profiles.iter().enumerate() {
                        if matrix[i][j] != 0 {
                            let g2_copies = 1 + base_to_accented.get(&g2.ch).map_or(0, Vec::len);
                            total_fmt1_pairs += g1_copies * g2_copies;
                        }
                    }
                }
                if row_ids[i] != 0 {
                    class1_glyphs.push((g1.name.clone(), row_ids[i]));
                    if let Some(accs) = base_to_accented.get(&g1.ch) {
                        for acc in accs {
                            class1_glyphs.push((acc.clone(), row_ids[i]));
                        }
                    }
                }
                if col_ids[i] != 0 {
                    class2_glyphs.push((g1.name.clone(), col_ids[i]));
                    if let Some(accs) = base_to_accented.get(&g1.ch) {
                        for acc in accs {
                            class2_glyphs.push((acc.clone(), col_ids[i]));
                        }
                    }
                }
            }

            let fmt1_est_bytes = total_fmt1_pairs * 4 + active_fmt1_first * 2 + 12;
            let fmt2_est_bytes =
                ((k1 + 1) * (k2 + 1) * 2) + (class1_glyphs.len() + class2_glyphs.len()) * 4 + 24;

            if fmt2_est_bytes < fmt1_est_bytes {
                let mut rules: Vec<ClassPairPosRule> = Vec::new();
                let mut seen_rule: HashSet<(u16, u16)> = HashSet::new();
                for (i, row) in matrix.iter().enumerate() {
                    let c1 = row_ids[i];
                    if c1 == 0 {
                        continue;
                    }
                    for (j, &val) in row.iter().enumerate() {
                        let c2 = col_ids[j];
                        if c2 != 0 && val != 0 && seen_rule.insert((c1, c2)) {
                            rules.push(ClassPairPosRule::first_only(
                                c1,
                                c2,
                                GposValue::x_advance(val),
                            ));
                        }
                    }
                }
                spec.kern_classes = Some(ClassPairPosTable {
                    class1_glyphs,
                    class2_glyphs,
                    rules,
                });
            } else {
                for (i, g1) in profiles.iter().enumerate() {
                    for (j, g2) in profiles.iter().enumerate() {
                        let val = matrix[i][j];
                        if val == 0 {
                            continue;
                        }
                        spec.kern_pairs.push(PairPosAdjustment::first_only(
                            g1.name.clone(),
                            g2.name.clone(),
                            GposValue::x_advance(val),
                        ));
                        if let Some(accs1) = base_to_accented.get(&g1.ch) {
                            for acc1 in accs1 {
                                spec.kern_pairs.push(PairPosAdjustment::first_only(
                                    acc1.clone(),
                                    g2.name.clone(),
                                    GposValue::x_advance(val),
                                ));
                            }
                        }
                        if let Some(accs2) = base_to_accented.get(&g2.ch) {
                            for acc2 in accs2 {
                                spec.kern_pairs.push(PairPosAdjustment::first_only(
                                    g1.name.clone(),
                                    acc2.clone(),
                                    GposValue::x_advance(val),
                                ));
                            }
                        }
                        if let (Some(accs1), Some(accs2)) =
                            (base_to_accented.get(&g1.ch), base_to_accented.get(&g2.ch))
                        {
                            for acc1 in accs1 {
                                for acc2 in accs2 {
                                    spec.kern_pairs.push(PairPosAdjustment::first_only(
                                        acc1.clone(),
                                        acc2.clone(),
                                        GposValue::x_advance(val),
                                    ));
                                }
                            }
                        }
                    }
                }
            }
        }

        // Conservative CJK yakumono <-> Latin optical adjustments (matches Bunsen Duo).
        if let Some(ref chws) = spec.chws_classes {
            let cjk_latin_kern = -((0.06 * upem).round() as i16);
            if cjk_latin_kern != 0 {
                let mut latin_names: Vec<String> = Vec::new();
                for p in &profiles {
                    if p.ch.is_ascii_alphabetic() {
                        latin_names.push(p.name.clone());
                        if let Some(accs) = base_to_accented.get(&p.ch) {
                            latin_names.extend(accs.iter().cloned());
                        }
                    }
                }
                for (yak_name, cls_id) in &chws.class1_glyphs {
                    if *cls_id == 1 {
                        for lat in &latin_names {
                            spec.kern_pairs.push(PairPosAdjustment::first_only(
                                yak_name.clone(),
                                lat.clone(),
                                GposValue::x_advance(cjk_latin_kern),
                            ));
                        }
                    } else if *cls_id == 2 {
                        for lat in &latin_names {
                            spec.kern_pairs.push(PairPosAdjustment::first_only(
                                lat.clone(),
                                yak_name.clone(),
                                GposValue::x_advance(cjk_latin_kern),
                            ));
                        }
                    }
                }
            }
        }
    }

    spec
}

#[cfg(test)]
mod tests {
    use super::*;
    use kurbo::BezPath;

    fn rect_kage(x0: f64, y0: f64, x1: f64, y1: f64) -> BezPath {
        let mut p = BezPath::new();
        p.move_to((x0, y0));
        p.line_to((x1, y0));
        p.line_to((x1, y1));
        p.line_to((x0, y1));
        p.close_path();
        p
    }

    fn poly_kage(pts: &[(f64, f64)]) -> BezPath {
        let mut p = BezPath::new();
        for (i, &pt) in pts.iter().enumerate() {
            if i == 0 {
                p.move_to(pt);
            } else {
                p.line_to(pt);
            }
        }
        p.close_path();
        p
    }

    #[test]
    fn yakumono_gpos_guards_wide_guillemets_and_keeps_open_close_pair_uncompressed() {
        let metrics = FontMetrics::cff_default();
        let entries = vec![
            // 「: right half ink ([120..185, 40..150]) -> left_blank=600
            GlyphEntry {
                name: "u300c".into(),
                path: rect_kage(120.0, 40.0, 185.0, 150.0),
                codepoints: vec!['「'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            // 」: left half ink ([15..80, 20..110]) -> right_blank=600
            GlyphEntry {
                name: "u300d".into(),
                path: rect_kage(15.0, 20.0, 80.0, 110.0),
                codepoints: vec!['」'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            // 《: wide open bracket ([75..185, 15..165]) -> left_blank=375 < 480 (excluded from halt/chws, kept in palt)
            GlyphEntry {
                name: "u300a".into(),
                path: rect_kage(75.0, 15.0, 185.0, 165.0),
                codepoints: vec!['《'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            // ・: centered middle dot ([82..114, 80..112])
            GlyphEntry {
                name: "u30fb".into(),
                path: rect_kage(82.0, 80.0, 114.0, 112.0),
                codepoints: vec!['・'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            // ぁ: small kana ([36..164, 30..160]) -> palt/vpal trim
            GlyphEntry {
                name: "u3041".into(),
                path: rect_kage(36.0, 30.0, 164.0, 160.0),
                codepoints: vec!['ぁ'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            // 「.vert: bottom half ink ([60..150, 125..185]) -> top_blank=625 >= 480
            GlyphEntry {
                name: "u300c.vert".into(),
                path: rect_kage(60.0, 125.0, 150.0, 185.0),
                codepoints: vec![],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            // 」.vert: top half ink ([50..140, 15..75]) -> bot_blank=625 >= 480
            GlyphEntry {
                name: "u300d.vert".into(),
                path: rect_kage(50.0, 15.0, 140.0, 75.0),
                codepoints: vec![],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            // 《.vert: wide ([15..165, 73..185]) -> top_blank=365 < 480 (excluded from vhal/vchw, kept in vpal)
            GlyphEntry {
                name: "u300a.vert".into(),
                path: rect_kage(15.0, 73.0, 165.0, 185.0),
                codepoints: vec![],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
        ];

        let vsubs = vec![
            VerticalSubstitution {
                from_glyph: "u300c".into(),
                to_glyph: "u300c.vert".into(),
            },
            VerticalSubstitution {
                from_glyph: "u300d".into(),
                to_glyph: "u300d.vert".into(),
            },
            VerticalSubstitution {
                from_glyph: "u300a".into(),
                to_glyph: "u300a.vert".into(),
            },
        ];

        let spec = collect_gpos_spec(&entries, &vsubs, &metrics, false);
        assert!(spec.kern_pairs.is_empty());

        assert!(spec.halt.iter().any(|s| s.glyph == "u300c"));
        assert!(spec.halt.iter().any(|s| s.glyph == "u300d"));
        assert!(spec.halt.iter().any(|s| s.glyph == "u30fb"));
        assert!(!spec.halt.iter().any(|s| s.glyph == "u300a"));

        assert!(spec.vhal.iter().any(|s| s.glyph == "u300c.vert"));
        assert!(spec.vhal.iter().any(|s| s.glyph == "u300d.vert"));
        assert!(spec.vhal.iter().any(|s| s.glyph == "u30fb"));
        assert!(!spec.vhal.iter().any(|s| s.glyph == "u300a.vert"));

        assert!(spec.palt.iter().any(|s| s.glyph == "u300a"));
        assert!(spec.palt.iter().any(|s| s.glyph == "u3041"));
        assert!(spec.vpal.iter().any(|s| s.glyph == "u300a.vert"));
        assert!(spec.vpal.iter().any(|s| s.glyph == "u3041"));

        let chws = spec.chws_classes.as_ref().expect("chws");
        assert!(!chws.class1_glyphs.iter().any(|(n, _)| n == "u300a"));
        assert!(!chws.rules.iter().any(|r| r.class1 == 1 && r.class2 == 2));
        assert!(chws.rules.iter().all(|r| r.second_value.is_zero()));
        assert!(
            chws.rules
                .iter()
                .any(|r| r.class1 == 1 && r.class2 == 1 && r.first_value.x_advance == -500)
        );
        assert!(
            chws.rules
                .iter()
                .any(|r| r.class1 == 2 && r.class2 == 1 && r.first_value.x_advance == -500)
        );
        assert!(
            chws.rules
                .iter()
                .any(|r| r.class1 == 3 && r.class2 == 2 && r.first_value.x_advance == -250)
        );

        let vchw = spec.vchw_classes.as_ref().expect("vchw");
        assert!(!vchw.class1_glyphs.iter().any(|(n, _)| n == "u300a.vert"));
        assert!(!vchw.rules.iter().any(|r| r.class1 == 1 && r.class2 == 2));
        assert!(vchw.rules.iter().all(|r| r.second_value.is_zero()));
    }

    #[test]
    fn optical_kern_generates_diagonal_kerning_and_skips_digits_and_stems() {
        let metrics = FontMetrics::cff_default();
        // KAGE x scale: 1 KAGE = 5 EM at 1000 upem; KAGE y: 20..160 = EM 780..80.
        // 'A' triangle tapering at top, wide at bottom (x in [8, 96] kage => adv ~ 480 + 40*2 -> 520 em).
        let a_path = poly_kage(&[(52.0, 20.0), (14.0, 160.0), (90.0, 160.0)]);
        // 'V' inverted triangle tapering at bottom, wide at top.
        let v_path = poly_kage(&[(10.0, 20.0), (94.0, 20.0), (52.0, 160.0)]);
        // 'H' straight vertical rectangle -> minimal uniform gap, should NOT kern against H.
        let h_path = rect_kage(12.0, 20.0, 88.0, 160.0);
        // '0' tabular digit -> never included in kern.
        let d0_path = rect_kage(20.0, 20.0, 80.0, 160.0);

        let entries = vec![
            GlyphEntry {
                name: "A".into(),
                path: a_path,
                codepoints: vec!['A'],
                advance_width: Some(500),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "V".into(),
                path: v_path,
                codepoints: vec!['V'],
                advance_width: Some(510),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "H".into(),
                path: h_path,
                codepoints: vec!['H'],
                advance_width: Some(480),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "zero".into(),
                path: d0_path,
                codepoints: vec!['0'],
                advance_width: Some(500),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
        ];

        let lookup_kern = |spec: &GposSpec, first: &str, second: &str| -> Option<i16> {
            if let Some(p) = spec
                .kern_pairs
                .iter()
                .find(|p| p.first == first && p.second == second)
            {
                return Some(p.first_value.x_advance);
            }
            if let Some(ref tbl) = spec.kern_classes {
                let c1 = tbl
                    .class1_glyphs
                    .iter()
                    .find(|(n, _)| n == first)
                    .map(|(_, c)| *c)?;
                let c2 = tbl
                    .class2_glyphs
                    .iter()
                    .find(|(n, _)| n == second)
                    .map(|(_, c)| *c)?;
                return tbl
                    .rules
                    .iter()
                    .find(|r| r.class1 == c1 && r.class2 == c2)
                    .map(|r| r.first_value.x_advance);
            }
            None
        };

        let spec = collect_gpos_spec(&entries, &[], &metrics, true);
        let av = lookup_kern(&spec, "A", "V").expect("AV kern");
        assert!(av < 0);
        let va = lookup_kern(&spec, "V", "A").expect("VA kern");
        assert!(va < 0);
        assert!(lookup_kern(&spec, "H", "H").is_none());
        assert!(lookup_kern(&spec, "zero", "V").is_none());
        assert!(lookup_kern(&spec, "A", "zero").is_none());
    }

    #[test]
    fn double_prime_quotes_and_extended_latin_kern_rules() {
        let lookup_kern = |spec: &GposSpec, first: &str, second: &str| -> Option<i16> {
            if let Some(p) = spec
                .kern_pairs
                .iter()
                .find(|p| p.first == first && p.second == second)
            {
                return Some(p.first_value.x_advance);
            }
            if let Some(ref tbl) = spec.kern_classes {
                let c1 = tbl
                    .class1_glyphs
                    .iter()
                    .find(|(n, _)| n == first)
                    .map(|(_, c)| *c)?;
                let c2 = tbl
                    .class2_glyphs
                    .iter()
                    .find(|(n, _)| n == second)
                    .map(|(_, c)| *c)?;
                return tbl
                    .rules
                    .iter()
                    .find(|r| r.class1 == c1 && r.class2 == c2)
                    .map(|r| r.first_value.x_advance);
            }
            None
        };

        let metrics = FontMetrics::cff_default();
        let entries = vec![
            GlyphEntry {
                name: "u301d".into(),
                path: rect_kage(120.0, 20.0, 185.0, 90.0), // left_blank=600
                codepoints: vec!['〝'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "u301e".into(),
                path: rect_kage(15.0, 20.0, 80.0, 90.0), // right_blank=600
                codepoints: vec!['〞'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "u301f".into(),
                path: rect_kage(15.0, 110.0, 80.0, 180.0), // right_blank=600
                codepoints: vec!['〟'],
                advance_width: Some(1000),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "A".into(),
                path: poly_kage(&[(52.0, 20.0), (14.0, 160.0), (90.0, 160.0)]),
                codepoints: vec!['A'],
                advance_width: Some(500),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "Aacute".into(),
                path: poly_kage(&[(52.0, 20.0), (14.0, 160.0), (90.0, 160.0)]),
                codepoints: vec!['Á'],
                advance_width: Some(500),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "V".into(),
                path: poly_kage(&[(10.0, 20.0), (94.0, 20.0), (52.0, 160.0)]),
                codepoints: vec!['V'],
                advance_width: Some(510),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "slash".into(),
                path: poly_kage(&[(80.0, 20.0), (90.0, 20.0), (24.0, 160.0), (14.0, 160.0)]),
                codepoints: vec!['/'],
                advance_width: Some(520),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            },
        ];

        let spec = collect_gpos_spec(&entries, &[], &metrics, true);
        for name in ["u301d", "u301e", "u301f"] {
            assert!(spec.halt.iter().any(|s| s.glyph == name), "missing halt for {name}");
            assert!(spec.palt.iter().any(|s| s.glyph == name), "missing palt for {name}");
        }
        let chws = spec.chws_classes.as_ref().expect("chws");
        assert!(chws.class1_glyphs.iter().any(|(n, c)| n == "u301d" && *c == 1));
        assert!(chws.class1_glyphs.iter().any(|(n, c)| n == "u301e" && *c == 2));
        assert!(chws.class1_glyphs.iter().any(|(n, c)| n == "u301f" && *c == 2));

        assert!(
            lookup_kern(&spec, "Aacute", "V").is_some_and(|v| v < 0),
            "expected accented Latin ÁV kern pair"
        );
        assert!(
            lookup_kern(&spec, "slash", "A").is_some_and(|v| v < 0),
            "expected /A optical kern pair"
        );
        assert!(
            lookup_kern(&spec, "slash", "slash").is_none(),
            "self-pair // must not be kerned"
        );
        assert!(
            lookup_kern(&spec, "u301d", "Aacute").is_some_and(|v| v < 0),
            "expected CJK open yakumono + Latin kern"
        );
        assert!(
            lookup_kern(&spec, "Aacute", "u301e").is_some_and(|v| v < 0),
            "expected Latin + CJK close yakumono kern"
        );
    }
}

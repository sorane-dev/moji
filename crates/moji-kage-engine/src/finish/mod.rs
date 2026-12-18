//! Contextual Mincho terminal design. All source positions, shape codes
//! and reference edges belong to the unchanged KAGE definition.
pub mod cues;
mod codec;
#[cfg(feature = "ink-models")]
pub mod crossbar;
pub mod cut;
mod decode;
pub mod enclosure;
#[cfg(feature = "ink-models")]
pub mod feet;
pub use decode::{Mode, Pen};
mod guard;
mod layout;
mod release;
pub use guard::Decision;
pub use layout::Mark;
#[cfg(feature = "raster")]
mod paper;

#[cfg(feature = "ink-models")]
pub const BOOK: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/book.bin"));
#[cfg(feature = "ink-models")]
pub const WIDE: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/wide.bin"));

#[cfg(feature = "ink-models")]
#[derive(Debug, Clone, Default)]
pub struct FinishSuiteReport {
    pub marks: Vec<Mark>,
    pub terminals_changed: usize,
    pub feet_changed: usize,
    pub crossbar_changed: usize,
}

/// Apply crossbar, contextual terminals, and paired feet finishes in conflict-free order.
/// Crossbar runs first so modified inner crossbars are excluded from `Pen::apply_for_print_skipping`.
#[cfg(feature = "ink-models")]
pub fn apply_suite(
    pen: Option<&Pen>,
    feet: bool,
    crossbar: bool,
    items: &[crate::AnalyzedStroke],
    layers: &mut [kurbo::BezPath],
    weight: i8,
    mode: Mode,
) -> Result<Vec<Mark>, String> {
    Ok(apply_suite_with_summary(pen, feet, crossbar, items, layers, weight, mode)?.marks)
}

/// Variant of [`apply_suite`] that also reports per-component change counts.
#[cfg(feature = "ink-models")]
pub fn apply_suite_with_summary(
    pen: Option<&Pen>,
    feet: bool,
    crossbar: bool,
    items: &[crate::AnalyzedStroke],
    layers: &mut [kurbo::BezPath],
    weight: i8,
    mode: Mode,
) -> Result<FinishSuiteReport, String> {
    if items.len() != layers.len() {
        return Err("expected one layer per stroke".into());
    }
    if feet && pen.is_none() {
        return Err("feet finish requires a terminal pen".into());
    }
    if !(-1..=2).contains(&weight) {
        return Err("unsupported weight coordinate for finish suite".into());
    }

    let mut report = FinishSuiteReport::default();
    let mut skip = vec![false; items.len()];

    if crossbar {
        let cb_marks = crossbar::Stop::bundled().apply(items, layers, weight, mode);
        for m in cb_marks {
            if m.decision == Decision::Changed {
                if let Some(slot) = skip.get_mut(m.index) {
                    *slot = true;
                }
                report.crossbar_changed += 1;
            }
            report.marks.push(m);
        }
    }

    if let Some(p) = pen {
        let pen_marks = p.apply_for_print_skipping(items, layers, weight, mode, &skip)?;
        for m in pen_marks {
            if m.decision == Decision::Changed {
                report.terminals_changed += 1;
            }
            report.marks.push(m);
        }
    }

    if feet {
        let p = pen.expect("validated above");
        let hand = match p.style() {
            "book" => feet::Hand::Book,
            "wide" => feet::Hand::Wide,
            _ => return Err("unknown pen for paired feet".into()),
        };
        let feet_marks = feet::Feet::bundled().apply(items, layers, hand, weight, mode)?;
        for m in feet_marks {
            if m.decision == Decision::Changed {
                report.feet_changed += 1;
            }
            report.marks.push(m);
        }
    }

    report.marks.sort_by_key(|m| m.index);
    Ok(report)
}

/// Apply synchronized multi-master crossbar, contextual terminals, and paired feet finishes
/// across all masters simultaneously, preserving identical outline segment topology across masters.
#[cfg(feature = "ink-models")]
#[allow(clippy::too_many_arguments)]
pub fn apply_suite_synced_with_summary(
    pen: Option<&Pen>,
    feet: bool,
    crossbar: bool,
    items: &[crate::AnalyzedStroke],
    masters: &mut [Vec<kurbo::BezPath>],
    weights: &[i8],
    default_idx: usize,
    mode: Mode,
) -> Result<FinishSuiteReport, String> {
    let m_count = masters.len();
    if m_count == 0
        || weights.len() != m_count
        || default_idx >= m_count
        || masters.iter().any(|l| l.len() != items.len())
        || weights.iter().any(|w| !(-1..=2).contains(w))
    {
        return Err("invalid synchronized finish master inputs".into());
    }
    if feet && pen.is_none() {
        return Err("feet finish requires a terminal pen".into());
    }

    let mut report = FinishSuiteReport::default();
    let mut skip = vec![false; items.len()];

    if crossbar {
        let cb_marks =
            crossbar::Stop::bundled().apply_synced(items, masters, weights, default_idx, mode);
        for m in cb_marks {
            if m.decision == Decision::Changed {
                if let Some(slot) = skip.get_mut(m.index) {
                    *slot = true;
                }
                report.crossbar_changed += 1;
            }
            report.marks.push(m);
        }
    }

    if let Some(p) = pen {
        let pen_marks = p.apply_for_print_synced_skipping(
            items,
            masters,
            weights,
            default_idx,
            mode,
            &skip,
        )?;
        for m in pen_marks {
            if m.decision == Decision::Changed {
                report.terminals_changed += 1;
            }
            report.marks.push(m);
        }
    }

    if feet {
        let p = pen.expect("validated above");
        let hand = match p.style() {
            "book" => feet::Hand::Book,
            "wide" => feet::Hand::Wide,
            _ => return Err("unknown pen for paired feet".into()),
        };
        let feet_marks =
            feet::Feet::bundled().apply_synced(items, masters, hand, weights, default_idx, mode)?;
        for m in feet_marks {
            if m.decision == Decision::Changed {
                report.feet_changed += 1;
            }
            report.marks.push(m);
        }
    }

    report.marks.sort_by_key(|m| m.index);
    Ok(report)
}

#[cfg(all(test, feature = "ink-models"))]
mod tests {
    use super::*;
    use crate::{
        MinchoParams,
        optical::{self, Pressure, Treatment},
    };
    use moji_kage_format::{MemoryGlyphStore, expand_kage};

    #[test]
    fn apply_suite_runs_crossbar_before_pen_without_clobbering() {
        let kage =
            "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168";
        let src = expand_kage(&MemoryGlyphStore::new(), kage, 12);
        let p = MinchoParams::default();
        let a = optical::analyze(&src.strokes, &p);
        let pen = Pen::parse(BOOK).unwrap();

        let mut only_cb = Pressure::Regular.layers(&a, &p, Treatment::Balanced);
        let cb_marks = crossbar::Stop::bundled().apply(&a, &mut only_cb, 0, Mode::Context);
        assert!(cb_marks.iter().any(|m| m.index == 3 && m.decision == Decision::Changed));

        let mut layers = Pressure::Regular.layers(&a, &p, Treatment::Balanced);
        let report =
            apply_suite_with_summary(Some(&pen), true, true, &a, &mut layers, 0, Mode::Context)
                .unwrap();
        assert_eq!(report.crossbar_changed, 1);
        assert_eq!(
            layers[3], only_cb[3],
            "crossbar stroke must not be clobbered by terminal pen"
        );
        assert!(layers.iter().all(kurbo::BezPath::is_finite));
    }

    #[test]
    fn bold_and_synced_4master_finish_suite_preserve_compatibility_and_crossbar() {
        let kage =
            "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168";
        let src = expand_kage(&MemoryGlyphStore::new(), kage, 12);
        let p = MinchoParams::default();
        let a = optical::analyze(&src.strokes, &p);
        let pen = Pen::bundled_book();

        let weight_pen = optical::Pen::parse(optical::WEIGHTS).unwrap();
        let mut bold_layers = crate::variable::render_mincho_bold_layers(&a, &p, &weight_pen);
        let bold_rep =
            apply_suite_with_summary(Some(pen), true, true, &a, &mut bold_layers, 2, Mode::Context)
                .unwrap();
        assert_eq!(bold_rep.crossbar_changed, 1);
        assert!(bold_layers.iter().all(kurbo::BezPath::is_finite));

        let mut masters = vec![
            Pressure::Light(&weight_pen).layers(&a, &p, Treatment::Balanced),
            Pressure::Regular.layers(&a, &p, Treatment::Balanced),
            Pressure::Medium(&weight_pen).layers(&a, &p, Treatment::Balanced),
            bold_layers,
        ];
        // Normalize Bold stroke topology vs Regular using non-finished layers.
        masters[3] = crate::variable::render_mincho_bold_layers(&a, &p, &weight_pen);
        let rep = apply_suite_synced_with_summary(
            Some(pen),
            true,
            true,
            &a,
            &mut masters,
            &[-1, 0, 1, 2],
            1,
            Mode::Context,
        )
        .unwrap();
        assert_eq!(rep.crossbar_changed, 1);
        assert!(rep.feet_changed > 0 || rep.terminals_changed > 0);
        for s in 0..a.len() {
            for m in 0..4 {
                assert!(crate::variable::paths_are_compatible(&masters[1][s], &masters[m][s]));
            }
        }
    }
}


//! Select on the fitting raster only. The larger raster is reserved for reporting.
use super::*;

#[derive(Default)]
struct Measure {
    iou: f64,
    soft: f64,
    // Missing marks, opened/new counters, breaks, joins, component and hole count errors.
    structure: [usize; 7],
    distant: usize,
}

impl Measure {
    fn new(t: &TargetGlyph, reference: &[u8], ink: &[u8]) -> Self {
        let q = quality(t, ink);
        let (iou, soft) = compute_ious(ink, reference);
        Self {
            iou,
            soft,
            structure: [
                q.topology.missing_marks,
                q.topology.opened_counters,
                q.topology.new_counters,
                q.connectivity.breaks,
                q.connectivity.joins,
                q.cc_diff.unsigned_abs(),
                count_enclosed_counters(ink, 128)
                    .0
                    .abs_diff(count_enclosed_counters(reference, 128).0),
            ],
            distant: distant_ink(t, ink),
        }
    }

    fn worsens_structure(&self, best: &Self) -> bool {
        self.structure
            .iter()
            .zip(best.structure)
            .any(|(&a, b)| a > b)
    }

    fn reject(&self, best: &Self, margin: f64) -> Option<&'static str> {
        if self.worsens_structure(best) {
            Some("structure")
        } else if self.distant > best.distant {
            Some("distant_ink")
        } else if self.soft < best.soft || self.iou < best.iou + margin {
            Some("gain")
        } else {
            None
        }
    }
}

pub(super) fn preserves_fit(t: &TargetGlyph, reference: &[u8], next: &[u8], base: &[u8]) -> bool {
    Measure::new(t, reference, next)
        .reject(&Measure::new(t, reference, base), 0.)
        .is_none()
}

// A single radius near a contact can close a counter or break a hairline.
// Keep the change local and bounded. The result still competes against the
// simpler modes with their full overlap and structure requirements.
pub(super) fn repair(t: &TargetGlyph, reference: &[u8], paths: &mut [BrushPath]) {
    let ink = pen::draw(paths, 128);
    let baseline = Measure::new(t, reference, &ink);
    if baseline.structure == [0; 7] {
        return;
    }
    let [marks, opened, closed, breaks, joins, components, holes] = baseline.structure;
    let topo = (marks + opened + closed > 0)
        .then(|| moji_kage_ai::TopologyReference::new(&t.features_128.ink));
    let count = |data: &[u8]| {
        let half = moji_glyph_io::downsample_ink_half(&floats(data), 128);
        let bin = half.iter().map(|&v| v >= 0.40).collect::<Vec<_>>();
        moji_glyph_io::connected_components(&bin, 64, 64).1 as isize
    };
    let bin = t
        .features_64
        .ink
        .iter()
        .map(|&v| v >= 0.4)
        .collect::<Vec<_>>();
    let cc = moji_glyph_io::connected_components(&bin, 64, 64).1 as isize;
    let reference_holes = count_enclosed_counters(reference, 128).0;
    let mut best = None;
    let mut best_cost = f64::INFINITY;
    let mut m = ink.clone();
    for (i, p) in paths.iter().enumerate() {
        let mut rest = pen::draw(&paths[..i], 128);
        paint(&paths[i + 1..], 128, &mut rest).unwrap();
        let mut trial = p.clone();
        for j in 0..=2 * p.curves.len() {
            let radius = |p: &mut BrushPath, delta: f32| {
                let r = if j == 0 {
                    &mut p.radius
                } else if j % 2 == 1 {
                    &mut p.curves[j / 2].mid_radius
                } else {
                    &mut p.curves[j / 2 - 1].end_radius
                };
                *r = (*r + delta).clamp(0.6, 10.);
            };
            for delta in [-0.35, 0.35, -0.8, 0.8, -1.4, 1.4] {
                trial.clone_from(p);
                radius(&mut trial, delta);
                m.copy_from_slice(&rest);
                paint(std::slice::from_ref(&trial), 128, &mut m).unwrap();
                let (iou, soft) = compute_ious(&m, reference);
                if iou + 0.004 < baseline.iou || soft + 0.004 < baseline.soft {
                    continue;
                }
                if -0.5 * (iou + soft) >= best_cost || distant_ink(t, &m) > baseline.distant {
                    continue;
                }
                // No candidate can win without reducing at least one existing error.
                // Test cheap counts first, then confirm all seven with the full scorer.
                if !(components > 0 && (count(&m) - cc).unsigned_abs() < components)
                    && !(holes > 0
                        && count_enclosed_counters(&m, 128).0.abs_diff(reference_holes) < holes)
                {
                    let values = floats(&m);
                    let improves_contact = (breaks + joins > 0) && {
                        let c = moji_kage_ai::eval::connectivity_128(t, &values);
                        c.breaks < breaks || c.joins < joins
                    };
                    if !improves_contact
                        && !topo.as_ref().is_some_and(|r| {
                            let x = r.compare(&values);
                            x.missing_marks < marks
                                || x.opened_counters < opened
                                || x.new_counters < closed
                        })
                    {
                        continue;
                    }
                }
                let q = Measure::new(t, reference, &m);
                if q.distant > baseline.distant
                    || q.structure == baseline.structure
                    || q.worsens_structure(&baseline)
                {
                    continue;
                }
                let cost = q.structure.iter().sum::<usize>() as f64 - 0.5 * (iou + soft);
                if cost < best_cost {
                    best_cost = cost;
                    best = Some((i, trial.clone()));
                }
            }
        }
    }
    if let Some((i, path)) = best {
        paths[i] = path;
    }
}

pub(super) struct Selection {
    pub mode: &'static str,
    best: Measure,
    rejected: BTreeMap<&'static str, &'static str>,
}

impl Selection {
    fn new(source: Measure) -> Self {
        Self {
            mode: "source",
            best: source,
            rejected: BTreeMap::new(),
        }
    }

    fn consider(&mut self, key: &'static str, trial: Measure) {
        let margin = match (self.mode, key) {
            (_, "width_only") => 0.006,
            ("variable", "fine") => 0.002,
            _ => 0.012,
        };
        if let Some(reason) = trial.reject(&self.best, margin) {
            self.rejected.insert(key, reason);
        } else {
            self.mode = key;
            self.best = trial;
        }
    }

    pub fn needs_trace(&self) -> bool {
        self.best.iou < 0.94 || self.best.structure.iter().any(|&n| n > 0)
    }

    pub fn trace(&mut self, key: &'static str, t: &TargetGlyph, reference: &[u8], ink: &[u8]) {
        self.consider(key, Measure::new(t, reference, ink));
    }

    pub fn report(&self) -> Value {
        json!({"mode":self.mode, "rejected":self.rejected, "structure_errors":self.best.structure.iter().sum::<usize>()})
    }
}

fn choose(source: Measure, width: Measure, curve: Measure, fine: Option<Measure>) -> Selection {
    let mut result = Selection::new(source);
    result.consider("width_only", width);
    result.consider("variable", curve);
    if let Some(m) = fine {
        result.consider("fine", m);
    }
    result
}

pub(super) fn select(
    t: &TargetGlyph,
    reference: &[u8],
    source: &[u8],
    width: &[u8],
    variable: &[u8],
    fine: Option<&[u8]>,
) -> Selection {
    let measure = |m| Measure::new(t, reference, m);
    choose(
        measure(source),
        measure(width),
        measure(variable),
        fine.map(measure),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample(iou: f64) -> Measure {
        Measure {
            iou,
            soft: iou,
            ..Default::default()
        }
    }

    #[test]
    fn keep_simplest_within_margin() {
        let pick = |w, c| choose(sample(0.8), sample(w), sample(c), None).mode;
        assert_eq!(pick(0.805, 0.811), "source");
        assert_eq!(pick(0.82, 0.83), "width_only");
        assert_eq!(pick(0.82, 0.84), "variable");
    }

    #[test]
    fn reject_new_damage_even_when_overlap_improves() {
        for i in 0..7 {
            let mut curve = sample(0.97);
            curve.structure[i] = 1;
            let mut fine = sample(0.99);
            fine.distant = 1;
            let result = choose(sample(0.8), sample(0.88), curve, Some(fine)).report();
            assert_eq!(result["mode"], "width_only");
            assert_eq!(result["rejected"]["variable"], "structure");
            assert_eq!(result["rejected"]["fine"], "distant_ink");
        }
    }
}

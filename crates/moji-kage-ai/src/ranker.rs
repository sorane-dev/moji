//! A bounded pairwise preference model for the final shortlist.
use crate::QualityReport;

const DIM: usize = 18;
type Features = [f32; DIM];

fn features(q: &QualityReport) -> Features {
    [
        q.iou,
        (q.chamfer_kage / 2.0).min(1.0),
        (q.max_missing_blob as f32 / 32.0).min(1.0),
        (q.max_extra_blob as f32 / 32.0).min(1.0),
        (q.stroke_count as f32 / 45.0).min(1.0),
        (q.component_count as f32 / 3.0).min(1.0),
        (q.tiny_stroke_count as f32 / 5.0).min(1.0),
        (q.cc_diff.unsigned_abs() as f32 / 6.0).min(1.0),
        (q.topology.missing_marks as f32 / 3.).min(1.),
        (q.topology.opened_counters as f32 / 3.).min(1.),
        (q.topology.new_counters as f32 / 3.).min(1.),
        (q.landmarks.crossings as f32 / 8.).min(1.),
        (q.landmarks.junctions as f32 / 12.).min(1.),
        (q.landmarks.bends as f32 / 12.).min(1.),
        (q.landmarks.sweeps as f32 / 8.).min(1.),
        (q.landmarks.ends as f32 / 12.).min(1.),
        (q.connectivity.breaks as f32 / 3.).min(1.),
        (q.connectivity.joins as f32 / 3.).min(1.),
    ]
}

#[derive(Debug, Default)]
pub struct ReviewRanker {
    weights: Features,
}

impl ReviewRanker {
    /// Fit regularized logistic regression to (approved, alternative) pairs.
    pub fn fit(pairs: &[(QualityReport, QualityReport)]) -> Option<Self> {
        if pairs.is_empty() {
            return None;
        }
        let samples: Vec<Features> = pairs
            .iter()
            .map(|(chosen, other)| {
                let a = features(chosen);
                let b = features(other);
                std::array::from_fn(|j| a[j] - b[j])
            })
            .collect();
        let mut model = Self::default();
        for _ in 0..80 {
            let mut gradient = [0.0; DIM];
            for sample in &samples {
                let residual = 1.0 / (1.0 + model.predict(sample).exp());
                for (g, x) in gradient.iter_mut().zip(sample) {
                    *g += residual * x;
                }
            }
            for (w, g) in model.weights.iter_mut().zip(gradient) {
                *w += 0.5 * (g / samples.len() as f32 - 0.05 * *w);
            }
        }
        Some(model)
    }

    fn predict(&self, x: &Features) -> f32 {
        self.weights.iter().zip(x).map(|(w, v)| w * v).sum()
    }

    pub(crate) fn preference(&self, q: &QualityReport) -> f32 {
        self.predict(&features(q))
    }
}

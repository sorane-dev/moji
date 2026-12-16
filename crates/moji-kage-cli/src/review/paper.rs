//! Additional optical sizes during draft fitting. A spatial match for
//! enclosed paper is different from the total count. The existing vetoes
//! in print::check are evaluated later, unchanged and independently.
use super::Setting;
use kurbo::BezPath;
use moji_kage_engine::{
    GothicRenderOptions,
    optical::{self, Pressure, Treatment},
    raster::rasterize_layers,
    render_gothic_strokes_per_stroke,
};
use moji_kage_eval::{metrics::enclosed_counter_boxes, rasterize_kage_path};
use moji_kage_format::ExpandedStroke;

pub(super) struct Paper {
    samples: Vec<Plane>,
}
type Window = [usize; 5];

struct Plane {
    side: u32,
    areas: Vec<Window>,
    image: Vec<u8>,
    weight: f64,
}

// Match regions by overlap, not ordinal number. Running this both ways
// also penalizes candidates that split one space into several.
fn loss(a: &[Window], b: &[Window]) -> f64 {
    let mut loss = 0.;
    let mut taken = vec![false; b.len()];
    for rect in a {
        let mut best = None;
        let mut overlap = 0.;
        for (i, v) in b.iter().enumerate() {
            if taken[i] {
                continue;
            }
            let x = rect[2].min(v[2]).saturating_sub(rect[0].max(v[0]));
            let y = rect[3].min(v[3]).saturating_sub(rect[1].max(v[1]));
            let area = (rect[2] - rect[0]) * (rect[3] - rect[1]) + (v[2] - v[0]) * (v[3] - v[1]);
            let score = (2 * x * y) as f64 / area.max(1) as f64;
            if score > overlap {
                overlap = score;
                best = Some(i)
            }
        }
        if let Some(i) = best
            && overlap > 0.18
        {
            taken[i] = true;
            loss += (1. - overlap) * 0.14;
        } else {
            loss += 1.;
        }
    }
    loss
}

impl Paper {
    pub(super) fn new(path: &BezPath) -> Self {
        let samples = [
            (20, 0.002),
            (24, 0.009),
            (30, 0.002),
            (128, 0.012),
            (512, 0.008),
        ]
        .into_iter()
        .map(|(side, weight)| {
            let image = rasterize_kage_path(path, side);
            let areas = enclosed_counter_boxes(&image, side as usize);
            Plane {
                side,
                areas,
                image,
                weight,
            }
        })
        .collect();
        Self { samples }
    }

    pub(super) fn read(&self, set: &Setting, strokes: &[ExpandedStroke]) -> f64 {
        let items = optical::analyze(strokes, &set.mp);
        let mincho = Pressure::Regular.layers(&items, &set.mp, Treatment::Balanced);
        let Ok(gothic) = render_gothic_strokes_per_stroke(
            strokes,
            &GothicRenderOptions {
                params: set.gp,
                max_depth: 12,
                remove_overlaps: false,
            },
        ) else {
            return 1.;
        };
        let mut loss_sum = 0.;
        for (m, layers) in [(1., &mincho), (0.62, &gothic)] {
            for plane in &self.samples {
                let ink = rasterize_layers(layers.iter(), plane.side);
                let spots = enclosed_counter_boxes(&ink, plane.side as usize);
                let missing = loss(&plane.areas, &spots);
                let extra = loss(&spots, &plane.areas);
                let penalty = if plane.side <= 30 {
                    let mse = ink
                        .iter()
                        .zip(&plane.image)
                        .map(|(x, y)| u64::from(x.abs_diff(*y)).pow(2))
                        .sum::<u64>() as f64
                        / (255. * 255. * ink.len() as f64);
                    0.09 * mse
                } else {
                    0.
                };
                loss_sum += m * (penalty + plane.weight * (missing + 0.82 * extra));
            }
        }
        loss_sum
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn same_count_at_a_different_location_is_not_a_match() {
        let left = [[1, 2, 6, 3, 5]];
        let right = [[8, 2, 11, 3, 3]];
        assert!(loss(&left, &right) > 0.9);
        assert!(loss(&left, &left) < 1e-8);
        assert!(loss(&[left[0], left[0]], &left) > 0.9);
    }
}

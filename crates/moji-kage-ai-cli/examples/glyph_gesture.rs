//! Predict a family and a normalised quadratic handle for each hidden stroke.
//! Labels are used only for optimisation. Inference sees raster patches alone.
use burn::{prelude::*, tensor::activation::log_softmax};
#[path = "glyph_choice/network.rs"]
mod network;
const CLASSES: usize = 13;
const OUTPUTS: usize = CLASSES + 2;

#[derive(Debug, Clone, Copy)]
struct Target {
    family: usize,
    fraction: f32,
    bend: f32,
}

fn labels(raw: &str, n: usize) -> Result<Vec<(usize, Target)>, String> {
    let mut records = vec![];
    let mut visited = vec![false; n];
    for row in raw.lines() {
        let fields: Vec<_> = row.split_whitespace().collect();
        let [idx, tag, t, b] = fields.as_slice() else {
            return Err("expected index, tag, fraction and bend".into());
        };
        let idx: usize = idx.parse().map_err(|_| "invalid index")?;
        let family: usize = tag.parse().map_err(|_| "invalid pen family")?;
        let fraction: f32 = t.parse().map_err(|_| "invalid projection")?;
        let bend: f32 = b.parse().map_err(|_| "invalid height")?;
        if idx >= n
            || visited[idx]
            || family >= CLASSES
            || !(0.02..=0.98).contains(&fraction)
            || !(-0.66..=0.66).contains(&bend)
        {
            return Err("invalid or repeated training row".into());
        }
        visited[idx] = true;
        records.push((
            idx,
            Target {
                family,
                fraction,
                bend,
            },
        ));
    }
    if records.is_empty() {
        return Err("no training rows".into());
    }
    Ok(records)
}

fn objective(y: Tensor<2>, labels: &[Target], device: &Device) -> Tensor<1> {
    let n = labels.len();
    let mut one_hot = vec![0f32; n * CLASSES];
    let mut handles = Vec::with_capacity(n * 2);
    let mut weights = Vec::with_capacity(n * 2);
    for (i, item) in labels.iter().enumerate() {
        one_hot[i * CLASSES + item.family] = 1.;
        // Tag 0 is an unmodified line. Tags 1 and 2 are dots with no handle.
        let w = if item.family >= 3 { 1. } else { 0. };
        handles.extend([(item.fraction - 0.5) * 5., item.bend * 7.]);
        weights.extend([w * 0.35, w]);
    }
    let matrix = |values: &[f32], cols| Tensor::<1>::from_floats(values, device).reshape([n, cols]);
    let family = log_softmax(y.clone().slice([0..n, 0..CLASSES]), 1);
    let classification = (family * matrix(&one_hot, CLASSES)).sum_dim(1).neg().mean();
    let diff = y.slice([0..n, CLASSES..OUTPUTS]) - matrix(&handles, 2);
    // Pseudo-Huber: robust against large differences in brush modulation.
    let robust = (diff.clone() * diff + 0.04).sqrt() - 0.2;
    let regression = (robust * matrix(&weights, 2)).sum_dim(1).mean();
    classification + regression * 0.55
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    network::run(OUTPUTS, labels, objective)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reject_invalid_rows() {
        for row in [
            "",
            "2 3 0.5 0.",
            "0 13 0.4 0.1",
            "0 2 NaN 0.",
            "1 3 0.5 0.8",
            "0 3 0.5 0.3\n0 4 0.4 -0.1",
        ] {
            assert!(labels(row, 2).is_err());
        }
    }
    #[test]
    fn no_handle_for_dots_and_lines() {
        let dev = Device::flex();
        let loss = |family, bend| {
            let y = Tensor::<2>::zeros([1, OUTPUTS], &dev);
            objective(
                y,
                &[Target {
                    family,
                    fraction: 0.5,
                    bend,
                }],
                &dev,
            )
            .into_scalar::<f32>()
        };
        for i in 0..3 {
            assert_eq!(loss(i, 0.0), loss(i, 0.25));
        }
        assert!(loss(3, 0.) < loss(3, 0.25));
    }
}

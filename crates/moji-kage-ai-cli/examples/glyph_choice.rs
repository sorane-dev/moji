//! Counterfactual endpoint comparison at two physical scales.
//!
//! Each input record contains an ordered pair of variants, a stroke-free
//! context and a guide. The order does not depend on the ground truth.
//! Inference never reads target indices or the original KAGE program.
use burn::{prelude::*, tensor::activation::log_sigmoid};
#[path = "glyph_choice/network.rs"]
mod network;
const HEADS: usize = 2;

type Choice = (usize, f32);

fn labels(raw: &str, n: usize) -> Result<Vec<(usize, Choice)>, String> {
    let mut records = vec![];
    let mut visited = vec![false; n];
    for row in raw.lines() {
        let fields: Vec<_> = row
            .split_whitespace()
            .map(str::parse::<usize>)
            .collect::<Result<_, _>>()
            .map_err(|_| "invalid integer in label file")?;
        let [i, k, y] = fields.as_slice() else {
            return Err("expected three fields".into());
        };
        if *i >= n || *k >= HEADS || *y > 1 || visited[*i] {
            return Err("invalid or repeated label".into());
        }
        visited[*i] = true;
        records.push((*i, (*k, if *y == 1 { 1. } else { -1. })));
    }
    if records.is_empty() {
        return Err("no labels".into());
    }
    Ok(records)
}

fn objective(y: Tensor<2>, signs: &[f32], device: &Device) -> Tensor<1> {
    // One active operation per record. The other logit has zero derivative.
    let count = y.dims()[0];
    let s = Tensor::<1>::from_floats(signs, device).reshape([count, HEADS]);
    let margin = (y * s).sum_dim(1);
    log_sigmoid(margin).neg().mean()
}

fn classify(y: Tensor<2>, labels: &[(usize, f32)], device: &Device) -> Tensor<1> {
    let mut signs = vec![0.; labels.len() * HEADS];
    for (i, &(k, v)) in labels.iter().enumerate() {
        signs[i * HEADS + k] = v;
    }
    objective(y, &signs, device)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    network::run(HEADS, labels, classify)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn wrong_operator_or_duplicate_is_rejected() {
        assert!(labels("0 2 0", 2).is_err());
        assert!(labels("0 0 0\n0 1 0", 2).is_err());
        assert!(labels("2 1 1", 2).is_err());
        assert_eq!(
            labels("1 1 1\n0 0 0", 2).unwrap(),
            vec![(1, (1, 1.)), (0, (0, -1.))]
        );
    }
    #[test]
    fn inactive_logit_is_ignored() {
        let device = Device::flex();
        let val = |z: f32| {
            objective(
                Tensor::<2>::from_floats([[3., z], [-z, -3.]], &device),
                &[1., 0., 0., -1.],
                &device,
            )
            .into_scalar::<f32>()
        };
        assert!(val(15.) < 0.06);
        assert_eq!(val(15.), val(-12.));
    }
}

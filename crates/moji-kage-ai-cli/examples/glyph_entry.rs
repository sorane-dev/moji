//! Recover a masked vertical start from the local reference and stroke context.
//! The input always renders the same start variants, in the same order.
use burn::{prelude::*, tensor::activation::log_softmax};
#[path = "glyph_choice/network.rs"]
mod network;

const STARTS: usize = 4;

fn labels(raw: &str, n: usize) -> Result<Vec<(usize, usize)>, String> {
    let mut rows = Vec::new();
    let mut seen = vec![false; n];
    for line in raw.lines() {
        let fields: Vec<_> = line
            .split_whitespace()
            .map(str::parse::<usize>)
            .collect::<Result<_, _>>()
            .map_err(|_| "expected unsigned integer")?;
        let [i, code] = fields.as_slice() else {
            return Err("expected patch index and known class".into());
        };
        if *i >= n || *code >= STARTS || seen[*i] {
            return Err("invalid or duplicate row".into());
        }
        seen[*i] = true;
        rows.push((*i, *code));
    }
    if rows.is_empty() {
        return Err("no targets".into());
    }
    Ok(rows)
}

fn objective(logits: Tensor<2>, labels: &[usize], device: &Device) -> Tensor<1> {
    let n = labels.len();
    let mut truth = vec![0f32; n * STARTS];
    for (i, &category) in labels.iter().enumerate() {
        truth[STARTS * i + category] = 1.;
    }
    let target = Tensor::<1>::from_floats(truth.as_slice(), device).reshape([n, STARTS]);
    (log_softmax(logits, 1) * target).sum_dim(1).mean().neg()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    network::run(STARTS, labels, objective)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_unique_known_classes() {
        assert_eq!(labels("1 0\n2 3", 3).unwrap(), vec![(1, 0), (2, 3)]);
        for bad in ["", "-1 0", "0 4", "0 0\n0 1", "0 1 2", "9 1"] {
            assert!(labels(bad, 3).is_err());
        }
    }
    #[test]
    fn uniform_cross_entropy_is_log_four() {
        let device = Device::flex();
        let all = Tensor::<2>::zeros([4, 4], &device);
        let actual: f32 = objective(all, &[0, 1, 2, 3], &device).into_scalar();
        assert!((actual - 4f32.ln()).abs() < 1e-5);
    }
}

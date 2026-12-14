//! On-device preference learning in a frozen stroke embedding space.
//! Each opt-in example teaches the residual against the *unedited* neural pen.
//! A separate kernel ridge regressor for each profile and role prevents a
//! change to a dot from applying to a stem or to a different typeface.
use crate::{
    draft::{Controls, Proposal},
    measure::axis,
    nib,
    profile::Profile,
};
use moji_kage_format::ExpandedStroke;
use serde::{Deserialize, Serialize};

const LIMIT: usize = 16;
type Factors = [f32; 4];

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Example {
    profile: Profile,
    role: u8,
    embedding: Vec<f32>,
    factors: Factors,
}

pub fn check(examples: &[Example]) -> Result<(), String> {
    if examples.len() > LIMIT {
        return Err(format!("覚えられる修正は手本ごとに{LIMIT}件です"));
    }
    for ex in examples {
        ex.profile.check()?;
        if ex.embedding.len() != 64
            || ex.embedding.iter().any(|x| !(-1.0..=1.0).contains(x))
            || !(0.4..=1.8).contains(&ex.factors[0])
            || ex.factors[1..].iter().any(|x| !(0.5..=1.5).contains(x))
        {
            return Err("記録した修正が範囲外です".into());
        }
    }
    Ok(())
}

fn role(s: &ExpandedStroke) -> u8 {
    if let Some(n) = nib::role(s) {
        return n as u8;
    }
    match axis(s) {
        Some(0) if s.tail().base == 0 => 3,
        Some(0) => 4,
        Some(1) if matches!(s.tail().base, 4 | 5) => 5,
        Some(1) if matches!(s.head().base, 12 | 22) => 6,
        Some(1) => 7,
        _ => 8 + (s.kind() as u8),
    }
}

fn unit(x: &[f32; 64]) -> [f32; 64] {
    let norm = x.iter().map(|x| x * x).sum::<f32>().sqrt().max(1e-6);
    x.map(|v| v / norm)
}

fn kernel(a: &[f32], b: &[f32]) -> f32 {
    (-1.05 * a.iter().zip(b).map(|(x, y)| (x - y).powi(2)).sum::<f32>()).exp()
}

/// Solve (K + λI)A = log(Y) by Cholesky factorization. The Gram matrix
/// is positive semidefinite, with a positive diagonal regularizer.
fn regression(set: &[&Example]) -> Vec<Factors> {
    let n = set.len();
    let mut l = vec![[0f32; LIMIT]; n];
    let mut a: Vec<Factors> = Vec::with_capacity(n);
    for i in 0..n {
        for j in 0..=i {
            let k = kernel(&set[i].embedding, &set[j].embedding);
            let residual = k - (0..j).map(|t| l[i][t] * l[j][t]).sum::<f32>();
            l[i][j] = if i == j {
                (residual + 0.04).sqrt()
            } else {
                residual / l[j][j]
            };
        }
        let y = set[i].factors.map(f32::ln);
        let row = std::array::from_fn(|k| {
            (y[k] - (0..i).map(|j| l[i][j] * a[j][k]).sum::<f32>()) / l[i][i]
        });
        a.push(row);
    }
    for i in (0..n).rev() {
        a[i] = std::array::from_fn(|k| {
            (a[i][k] - (i + 1..n).map(|j| l[j][i] * a[j][k]).sum::<f32>()) / l[i][i]
        });
    }
    a
}

impl Proposal<'_> {
    pub fn adaptations(&self, ctl: &Controls) -> Result<Vec<Factors>, String> {
        let n = self.glyph.strokes.len();
        ctl.check(n)?;
        let mut edits = vec![[1.; 4]; n];
        if ctl.examples.is_empty() {
            return Ok(edits);
        }
        let mut groups = std::collections::BTreeMap::new();
        for example in &ctl.examples {
            if example.profile == self.profile {
                groups
                    .entry(example.role)
                    .or_insert_with(Vec::new)
                    .push(example);
            }
        }
        for (class, set) in groups {
            let coefficients = regression(&set);
            for (i, s) in self.glyph.strokes.iter().enumerate() {
                if role(s) != class {
                    continue;
                }
                let query = unit(&self.prediction.embeddings[i]);
                let mut sum = [0.; 4];
                let mut exact = None;
                for (example, weight) in set.iter().zip(&coefficients) {
                    let k = kernel(&query, &example.embedding);
                    if k > 0.99999 {
                        exact = Some(example.factors);
                    }
                    for t in 0..4 {
                        sum[t] += k * weight[t];
                    }
                }
                // Interpolate a familiar example exactly. Bound extrapolations
                // on other strokes to keep the correction easy to review.
                edits[i] = exact.unwrap_or_else(|| sum.map(|v| v.exp().clamp(0.68, 1.42)));
            }
        }
        Ok(edits)
    }

    pub fn teach(&self, ctl: &Controls, i: usize) -> Result<Controls, String> {
        let stroke = self.glyph.strokes.get(i).ok_or("画を選んでください")?;
        let mut factors = self.adaptations(ctl)?[i];
        let edit = ctl.overrides.get(i).copied().unwrap_or(1.);
        let pen = ctl.pressure.get(i).copied().unwrap_or([1.; 3]);
        if edit == 1. && pen == [1.; 3] {
            return Err("この画の太さや線幅の変化を調整してください".into());
        }
        factors[0] *= edit;
        for k in 0..3 {
            factors[k + 1] *= pen[k];
        }
        let mut next = ctl.clone();
        let role = role(stroke);
        let embedding = unit(&self.prediction.embeddings[i]).to_vec();
        next.examples.retain(|e| {
            e.profile != self.profile
                || e.role != role
                || kernel(&e.embedding, &embedding) < 0.99999
        });
        next.examples.push(Example {
            profile: self.profile,
            role,
            embedding,
            factors,
        });
        if let Some(f) = next.overrides.get_mut(i) {
            *f = 1.;
        }
        if let Some(p) = next.pressure.get_mut(i) {
            *p = [1.; 3];
        }
        check(&next.examples)?;
        Ok(next)
    }
}

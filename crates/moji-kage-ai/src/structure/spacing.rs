//! Keep the parts and stroke vocabulary of a proposal, and fit the internal
//! spacing on a private expanded copy. There is no way to insert, delete,
//! exchange or rotate strokes. Coordinates shared by a declared join move
//! together. This is an opt-in experiment, never an update to a shared part.
use super::{Fit, Reference};
use moji_kage_format::{
    ExpandResult, ExpandedStroke,
    doc::{KageEntry, KageGlyph, KageStroke},
};
use serde::Serialize;
use std::collections::BTreeSet;

#[derive(Serialize, Clone)]
pub struct Spacing {
    pub kage: String,
    pub origin: Vec<usize>,
    pub fitted: Fit,
    pub renders: usize,
    pub maximum_shift: f32,
    pub paper_loss: f64,
}

#[derive(Clone, Copy)]
struct Link {
    index: usize,
    point: usize,
}

fn read(s: &[KageStroke], link: Link, axis: usize) -> f32 {
    let p = s[link.index].points[link.point];
    if axis == 0 { p.x } else { p.y }
}

fn write(s: &mut [KageStroke], link: Link, axis: usize, x: f32) {
    let p = &mut s[link.index].points[link.point];
    if axis == 0 { p.x = x } else { p.y = x }
}

struct Move {
    axis: usize,
    nodes: Vec<Link>,
}

fn groups(initial: &[KageStroke], origin: &[usize]) -> Vec<Move> {
    let all: Vec<_> = initial
        .iter()
        .enumerate()
        .flat_map(|(index, s)| (0..s.points.len()).map(move |point| Link { index, point }))
        .collect();
    let mut out = vec![];
    for axis in [0, 1] {
        let mut bind: Vec<usize> = (0..all.len()).collect();
        for (i, &a) in all.iter().enumerate() {
            for (j, &b) in all[..i].iter().enumerate() {
                if origin[a.index] != origin[b.index]
                    || read(initial, a, axis) != read(initial, b, axis)
                {
                    continue;
                }
                let same = a.index == b.index;
                let endpoint =
                    |k: Link| k.point == 0 || k.point + 1 == initial[k.index].points.len();
                let corner = |k: Link| {
                    let t = &initial[k.index];
                    let code = if k.point == 0 {
                        t.head_shape()
                    } else {
                        t.tail_shape()
                    };
                    matches!(code, 2 | 12 | 13 | 22 | 23 | 32)
                };
                let shared = endpoint(a)
                    && endpoint(b)
                    && (read(initial, a, 1 - axis) - read(initial, b, 1 - axis)).abs() <= 0.5
                    && (corner(a) || corner(b));
                if same || shared {
                    let old = bind[i];
                    let new = bind[j];
                    for group in &mut bind {
                        if *group == old {
                            *group = new
                        }
                    }
                }
            }
        }
        let mut seen = BTreeSet::new();
        let mut add = |groups: BTreeSet<usize>| {
            let indices: Vec<_> = bind
                .iter()
                .enumerate()
                .filter_map(|(i, g)| groups.contains(g).then_some(i))
                .collect();
            if seen.insert(indices.clone()) {
                out.push(Move {
                    axis,
                    nodes: indices.iter().map(|&i| all[i]).collect(),
                });
            }
        };
        // Start with whole strokes. Independent control points follow.
        for i in 0..initial.len() {
            add(all
                .iter()
                .zip(&bind)
                .filter_map(|(k, g)| (k.index == i).then_some(*g))
                .collect())
        }
        for g in bind.iter() {
            add([*g].into_iter().collect())
        }
    }
    out
}

/// Sample empty runs bounded by ink on both sides, in both directions.
/// Missing these channels can give a good area match and a bad character.
fn paper_samples(ink: &[u8], side: usize) -> Vec<usize> {
    let mut keep = BTreeSet::new();
    for vertical in [false, true] {
        for line in 0..side {
            let at = |i: usize| {
                if vertical {
                    i * side + line
                } else {
                    line * side + i
                }
            };
            let mut last: Option<usize> = None;
            for i in 0..side {
                if ink[at(i)] < 112 {
                    continue;
                }
                if let Some(j) = last
                    && i >= j + 3
                    && i <= j + side / 9
                {
                    for k in [(i + j) / 2, (i + j).div_ceil(2)] {
                        if ink[at(k)] < 32 {
                            keep.insert(at(k));
                        }
                    }
                }
                last = Some(i);
            }
        }
    }
    keep.into_iter().collect()
}

fn valid(t: &KageStroke, original: &KageStroke) -> bool {
    let points = &t.points;
    if points
        .iter()
        .any(|p| !(-8.0..=208.).contains(&p.x) || !(-8.0..=208.).contains(&p.y))
    {
        return false;
    }
    for (a, b) in points.windows(2).zip(original.points.windows(2)) {
        let length = b[0].dist(b[1]);
        if a[0].dist(a[1]) < length.min(9.) * 0.5 {
            return false;
        }
        for (now, was) in [
            (a[1].x - a[0].x, b[1].x - b[0].x),
            (a[1].y - a[0].y, b[1].y - b[0].y),
        ] {
            if was.abs() >= 5. && now * was < 0. {
                return false;
            }
        }
    }
    true
}

/// Additional loss for visible changes at other sizes or in another hand.
/// The callback receives a private candidate, with no access to the target catalog.
pub type Readback<'a> = dyn Fn(&[ExpandedStroke]) -> f64 + 'a;

impl Reference {
    /// In the local expanded copy positions are on a half-unit grid, so
    /// kage text-to-stroke roundtrips do not lose a decimal place.
    pub fn fit_spacing<F>(&self, e: &ExpandResult, render: F, paper: f64) -> Option<Spacing>
    where
        F: Fn(&[ExpandedStroke]) -> Vec<u8>,
    {
        self.fit_with_readback(e, render, paper, None)
    }

    pub fn fit_with_readback<F>(
        &self,
        e: &ExpandResult,
        render: F,
        paper: f64,
        readback: Option<&Readback<'_>>,
    ) -> Option<Spacing>
    where
        F: Fn(&[ExpandedStroke]) -> Vec<u8>,
    {
        if !(0.0..=2.).contains(&paper)
            || e.strokes.len() != e.source_entry_indices.len()
            || !(1..=72).contains(&e.strokes.len())
            || e.truncated_depth
            || !e.cycle_refs.is_empty()
            || !e.missing_refs.is_empty()
        {
            return None;
        }
        let mut strokes = Vec::new();
        for s in &e.strokes {
            let mut k = KageStroke::from_expanded_stroke(s);
            let back = k.to_expanded_stroke()?;
            if back.kind() != s.kind()
                || back.head() != s.head()
                || back.tail() != s.tail()
                || back.modifier() != s.modifier()
            {
                return None;
            }
            for p in &mut k.points {
                p.x = (p.x * 2.).round() * 0.5;
                p.y = (p.y * 2.).round() * 0.5;
            }
            strokes.push(k);
        }
        let samples = paper_samples(&self.hi, self.side);
        let initial = strokes.clone();
        let moves = groups(&strokes, &e.source_entry_indices);
        let mut renders = 0;
        let mut test = |strokes: &[KageStroke], second: bool| -> Option<(f64, Fit, f64)> {
            let copy = strokes
                .iter()
                .map(KageStroke::to_expanded_stroke)
                .collect::<Option<Vec<_>>>()?;
            let pic = render(&copy);
            renders += 1;
            let fit = self.compare(&pic)?;
            let loss = samples
                .iter()
                .map(|&i| u64::from(pic[i]).pow(2))
                .sum::<u64>() as f64
                / (255. * 255. * samples.len().max(1) as f64);
            let drift: f64 = strokes
                .iter()
                .zip(&initial)
                .flat_map(|(a, b)| a.points.iter().zip(&b.points))
                .map(|(p, q)| f64::from(p.dist(*q)).powi(2))
                .sum();
            let extra = if second { readback?(&copy) } else { 0. };
            if !extra.is_finite() {
                return None;
            }
            Some((
                fit.likeness - paper * loss - 0.00009 * drift / strokes.len() as f64 - extra,
                fit,
                loss,
            ))
        };
        let mut best = test(&strokes, false)?;
        for (round, step) in [3., 2., 1., 1., 0.5, 0.5, 1.5, 0.5].into_iter().enumerate() {
            let second = round >= 6;
            if round == 6 {
                if readback.is_none() {
                    break;
                }
                best = test(&strokes, true)?;
            }
            for movement in &moves {
                let a = movement.axis;
                let from = strokes.clone();
                let mut optimum = None;
                for delta in [step, -step] {
                    let mut attempt = from.clone();
                    for &link in &movement.nodes {
                        write(&mut attempt, link, a, read(&from, link, a) + delta);
                    }
                    if movement.nodes.iter().any(|&link| {
                        (read(&attempt, link, a) - read(&initial, link, a)).abs() > 8.0
                            || !valid(&attempt[link.index], &initial[link.index])
                    }) {
                        continue;
                    }
                    let score = test(&attempt, second)?;
                    if score.0 > best.0 + 1e-7 {
                        best = score;
                        optimum = Some(attempt)
                    }
                }
                if let Some(next) = optimum {
                    strokes = next
                }
            }
        }
        let maximum_shift = strokes
            .iter()
            .zip(&initial)
            .flat_map(|(a, b)| a.points.iter().zip(&b.points))
            .map(|(p, q)| p.dist(*q))
            .fold(0., f32::max);
        let kage = KageGlyph {
            entries: strokes.into_iter().map(KageEntry::Stroke).collect(),
        }
        .to_kage_string();
        Some(Spacing {
            kage,
            origin: e.source_entry_indices.clone(),
            fitted: best.1,
            renders,
            maximum_shift,
            paper_loss: best.2,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    #[test]
    fn keeps_shared_corners_axis_and_order() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:2:20:12:86:12$1:22:0:86:12:86:70");
        let e = expand_kage(&store, "99:0:0:0:0:200:200:u4e00", 12);
        let r = Reference::new(vec![255; 32 * 32], 32).unwrap();
        let replay = r
            .fit_spacing(
                &e,
                |s| vec![(s[0].end_point().x * 2.).clamp(0., 255.) as u8; 32 * 32],
                0.,
            )
            .unwrap();
        let g = expand_kage(&store, &replay.kage, 12);
        assert_eq!(g.strokes.len(), 2);
        assert_eq!(replay.origin, [0, 0]);
        assert!(g.strokes[0].end_point().x > 86.);
        assert_eq!(g.strokes[0].end_point(), g.strokes[1].start_point());
        assert_eq!(g.strokes[1].start_point().x, g.strokes[1].end_point().x);
        assert_eq!(g.strokes[0].tail().raw, 2);
    }
    #[test]
    fn no_paper_measurement_outside_the_ink() {
        let mut p = vec![0; 32 * 32];
        p[4] = 255;
        p[7] = 255;
        assert_eq!(paper_samples(&p, 32), [5, 6]);
    }
}

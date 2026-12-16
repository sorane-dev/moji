//! Keep the two chosen forms but reconsider the strip between them.
//!
//! A misplaced dot can pull the bounding box of a whole radical across
//! the other one. Reopen the search along the split axis. Evaluate contact
//! on the actual ink of both parts after context-dependent stroke analysis.
//! The split is a proposal, never a hard clipping line.
use crate::{
    Check, Draft, Library, Placement, Reader, Readout, Reference, Trial,
    image::{self, Rect, SIDE},
    lookup,
    optical::{self, Pressure, Treatment},
};
use moji_kage_engine::raster::rasterize_layers_padded;

pub(crate) fn contact_pressure(score: f64) -> f64 {
    if score >= 0.5 { 0.125 } else { 1.0 }
}

fn contact(a: &[u8], b: &[u8], axis: usize) -> Option<f64> {
    let mut left = 0_u32;
    let mut right = 0_u32;
    let mut overlap = 0_u32;
    let mut near = 0_u32;
    let shift = if axis == 0 { 1 } else { SIDE };
    for (i, (&p, &q)) in a.iter().zip(b).enumerate() {
        left += u32::from(p);
        right += u32::from(q);
        if p == 0 {
            continue;
        }
        overlap += u32::from(p.min(q));
        let xy = if axis == 0 { i % SIDE } else { i / SIDE };
        if xy + 1 < SIDE {
            near += u32::from(p.min(b[i + shift]));
        }
    }
    let area = left.min(right);
    if area < 255 * 6 {
        return None;
    }
    // A boundary touch costs less than actual superposition. Normalize
    // by the smaller part: a detached side dot should not vanish merely
    // because its neighbour is dense.
    Some((0.65 * f64::from(overlap) + 0.18 * f64::from(near)) / f64::from(area))
}

// An ink crop may look like a straight end. Cost must decrease as the
// actual end returns from outside the frame, even while the edge pixels
// remain identical. Control points may extend outside; use curve extrema.
fn bounds(paths: &[kurbo::BezPath]) -> (f64, u32) {
    use kurbo::Shape;
    let mut extra = [0_f64; 4];
    for p in paths.iter().filter(|q| !q.is_empty()) {
        let b = p.bounding_box();
        for (q, v) in extra
            .iter_mut()
            .zip([1.5 - b.x0, 1.5 - b.y0, b.x1 - 198.5, b.y1 - 198.5])
        {
            *q = q.max(v);
        }
    }
    // For the 128 px print allow up to 37.5 KAGE units of bleed, enough
    // for normal search steps. Both halves use exactly the same canvas.
    let margin = if extra.iter().any(|&d| d > 1.5) {
        24
    } else {
        0
    };
    (0.009 * extra.iter().sum::<f64>(), margin)
}

#[cfg(test)]
fn overflow(paths: &[kurbo::BezPath]) -> f64 {
    bounds(paths).0
}

// Discourage touching in the bolder cut. At small sizes even a narrow
// overlap confined to the point of a stroke can connect two components.
fn seam_peak(a: &[u8], b: &[u8], axis: usize) -> f64 {
    let shift = if axis == 0 { 1 } else { SIDE };
    let mut peak = 0;
    for (k, &v) in a.iter().enumerate() {
        if v == 0 {
            continue;
        }
        let x = if axis == 0 { k % SIDE } else { k / SIDE };
        if x + 2 < SIDE {
            peak = peak.max(v.min(b[k + 2 * shift].max(b[k + shift]).max(b[k])));
        }
    }
    f64::from(peak) / 255.
}

fn edge(x: &[u8]) -> f64 {
    let ends = [&x[..SIDE], &x[x.len() - SIDE..]];
    let rim: u32 = ends
        .into_iter()
        .flatten()
        .map(|&v| u32::from(v))
        .sum::<u32>()
        + x.as_chunks::<SIDE>()
            .0
            .iter()
            .map(|row| u32::from(row[0]) + u32::from(row[SIDE - 1]))
            .sum::<u32>();
    0.025 * (f64::from(rim) / 255.).sqrt()
}

fn seams(src: &[u8], axis: usize) -> Vec<[Rect; 2]> {
    let mut mass = [0_u32; SIDE];
    let along = |i: usize| if axis == 0 { i % SIDE } else { i / SIDE };
    for (i, &v) in src.iter().enumerate() {
        mass[along(i)] += u32::from(v);
    }
    let mut cuts: Vec<_> = (16..=SIDE - 16).collect();
    cuts.sort_by_key(|&x| {
        (
            mass[x - 2] + mass[x - 1] * 2 + mass[x] * 2 + mass[x + 1],
            x.abs_diff(SIDE / 2),
        )
    });
    let mut seeds = vec![];
    for x in cuts {
        if seeds.iter().any(|&v| x.abs_diff(v) <= 6) {
            continue;
        }
        seeds.push(x);
        if seeds.len() >= 7 {
            break;
        }
    }
    let mut out = vec![];
    for cut in seeds {
        let mut split = [vec![0u8; src.len()], vec![0u8; src.len()]];
        for (i, &v) in src.iter().enumerate() {
            split[usize::from(along(i) >= cut)][i] = v;
        }
        if let (Ok(a), Ok(b)) = (image::bounds(&split[0]), image::bounds(&split[1])) {
            let pair = [a, b];
            if !out.contains(&pair) {
                out.push(pair);
            }
        }
    }
    out
}

impl Reader {
    fn joint(
        &self,
        lib: &Library,
        txt: &str,
        axis: usize,
        split: usize,
    ) -> Option<(Vec<u8>, f64, f64)> {
        let strokes = lib.expand(txt)?;
        let a = optical::analyze(&strokes, &self.mp);
        let layers = Pressure::Regular.layers(&a, &self.mp, Treatment::Balanced);
        if split >= layers.len() {
            return None;
        }
        let (x, y) = layers.split_at(split);
        let (overflow, margin) = bounds(&layers);
        let left = rasterize_layers_padded(x.iter(), SIDE as u32, margin);
        let right = rasterize_layers_padded(y.iter(), SIDE as u32, margin);
        let cost = contact(&left, &right, axis)?;
        Some((
            rasterize_layers_padded(layers.iter(), SIDE as u32, margin),
            cost,
            overflow,
        ))
    }
    /// Re-evaluate the winning layout in Gothic. Contacts can happen
    /// here even if the lighter Mincho left an apparent slit of paper.
    fn clearance(
        &self,
        src: &[u8],
        candidate: Trial,
        axis: usize,
        skip: Option<u32>,
    ) -> Option<Trial> {
        self.polish(src, candidate, axis, skip, 1.0)
    }

    pub fn polish(
        &self,
        src: &[u8],
        candidate: Trial,
        axis: usize,
        skip: Option<u32>,
        strength: f64,
    ) -> Option<Trial> {
        if axis > 1
            || candidate.draft.parts.len() != 2
            || candidate.draft.kage()? != candidate.kage
            || !(0.0..=1.0).contains(&strength)
            || candidate.renders > 100_000
        {
            return None;
        }
        use moji_kage_engine::{GothicRenderOptions, render_gothic_strokes_per_stroke};
        let lib = self.library(skip);
        let (left, _) = candidate.kage.split_once('$')?;
        let split = lib.expand(left)?.len();
        let config = GothicRenderOptions {
            params: self.gp,
            max_depth: 12,
            remove_overlaps: false,
        };
        let reference = Reference::new(src.to_vec(), SIDE)?;
        let cost = |text: &str| {
            let (print, serif, clip) = self.joint(&lib, text, axis, split)?;
            let strokes = lib.expand(text)?;
            let layers = render_gothic_strokes_per_stroke(&strokes, &config).ok()?;
            if split >= layers.len() {
                return None;
            }
            let (x, y) = layers.split_at(split);
            let (overflow, margin) = bounds(&layers);
            let a = rasterize_layers_padded(x.iter(), SIDE as u32, margin);
            let b = rasterize_layers_padded(y.iter(), SIDE as u32, margin);
            let gothic = contact(&a, &b, axis)?;
            let penalty = strength * (serif + gothic + 0.34 * (gothic + serif).sqrt())
                + edge(&print)
                + 0.5 * (edge(&a) + edge(&b))
                + clip
                + overflow
                + strength * 0.022 * seam_peak(&a, &b, axis);
            Some((print, penalty))
        };
        let (_, penalty) = cost(&candidate.kage)?;
        if penalty < 1e-8 {
            return Some(candidate);
        }
        let (mut t, _) =
            reference.refine_with_cost(candidate.draft, &[14, 8, 5, 3, 2, 1, 1], cost)?;
        t.initial = candidate.initial;
        t.renders += candidate.renders + 1;
        Some(t)
    }

    fn arrange(&self, src: &[u8], draft: Draft, axis: usize, skip: Option<u32>) -> Option<Trial> {
        if axis > 1 || src.len() != image::N || draft.parts.len() != 2 {
            return None;
        }
        let lib = self.library(skip);
        let root = draft.kage()?;
        let (left, _) = root.split_once('$')?;
        let count = lib.expand(left)?.len();
        let reference = Reference::new(src.to_vec(), SIDE)?;
        let draw = |s: &str| self.joint(&lib, s, axis, count).map(|(p, c, _)| (p, c));
        let mut choices = vec![reference.refine_with_cost(draft.clone(), &[], draw)?];
        let first = choices[0].0.initial;
        let a = self.index.bounds(&draft.parts[0].name)?;
        let b = self.index.bounds(&draft.parts[1].name)?;
        for [x, y] in seams(src, axis) {
            let (Some(l), Some(r)) = (lookup::align(a, x), lookup::align(b, y)) else {
                continue;
            };
            let mut start = draft.clone();
            start.parts[0].rect = l;
            start.parts[1].rect = r;
            if let Some(choice) = reference.refine_with_cost(start, &[], draw) {
                choices.push(choice);
            }
        }
        let rank = |v: &(Trial, f64)| v.0.fitted.likeness - v.1;
        choices[1..].sort_by(|a, b| rank(b).total_cmp(&rank(a)));
        let mut renders = choices.len();
        let mut best = choices.remove(0);
        for source in std::iter::once(draft).chain(choices.into_iter().take(2).map(|v| v.0.draft)) {
            if let Some(candidate) = reference.refine_with_cost(source, &[10, 6, 3, 2, 1, 1], draw)
            {
                renders += candidate.0.renders;
                if rank(&candidate) > rank(&best) + 1e-7 {
                    best = candidate;
                }
            }
        }
        let mut trial = best.0;
        trial.initial = first;
        trial.renders = renders;
        Some(trial)
    }

    pub fn place_ink(
        &self,
        src: &[u8],
        parts: Vec<Placement>,
        axis: usize,
        skip: Option<u32>,
    ) -> Check<Trial> {
        if parts.len() != 2 || !parts.iter().all(|p| self.index.has(&p.name)) {
            return Err("unknown parts".into());
        }
        self.arrange(
            src,
            Draft {
                id: "choice".into(),
                confidence: 0.,
                parts,
            },
            axis,
            skip,
        )
        .ok_or("組み直せません。".into())
    }

    /// Re-measure both faces of the same proposed pair before moving it.
    /// The classifier sees the print and the boxes, not the held-out root.
    pub fn adapt(
        &self,
        src: &[u8],
        candidate: Trial,
        axis: usize,
        skip: Option<u32>,
    ) -> Check<(Trial, f64)> {
        let score = self.contact_score(src, &candidate.draft, axis, skip)?;
        let strength = contact_pressure(score);
        self.polish(src, candidate, axis, skip, strength)
            .map(|t| (t, score))
            .ok_or_else(|| "余白を調整できません。".into())
    }

    pub fn adaptive(&self, src: &[u8], axis: Option<usize>, skip: Option<u32>) -> Check<Readout> {
        let mut result = self.spaced(src, axis, skip)?;
        if let Some(first) = result.trials.first_mut() {
            let (chosen, score) = self.adapt(src, first.clone(), result.axis, skip)?;
            *first = chosen;
            result.contact = Some(score);
        }
        Ok(result)
    }

    /// Adjust a specified pair without ever replacing the requested names.
    pub fn place(
        &self,
        src: &[u8],
        parts: Vec<Placement>,
        axis: usize,
        skip: Option<u32>,
    ) -> Check<Trial> {
        if parts.len() != 2 || !parts.iter().all(|p| self.index.has(&p.name)) {
            return Err("unknown parts".into());
        }
        let draft = Draft {
            id: "choice".into(),
            confidence: 0.,
            parts,
        };
        self.arrange(src, draft, axis, skip)
            .and_then(|t| self.clearance(src, t, axis, skip))
            .ok_or("二部品の配置を調整できません。".into())
    }

    pub fn guarded(&self, src: &[u8], axis: Option<usize>, skip: Option<u32>) -> Check<Readout> {
        let mut result = self.spaced(src, axis, skip)?;
        if let Some(first) = result.trials.first_mut()
            && let Some(t) = self.clearance(src, first.clone(), result.axis, skip)
        {
            *first = t;
        }
        Ok(result)
    }

    /// The first pair is frozen before adjusting its placement.
    pub fn spaced(&self, src: &[u8], axis: Option<usize>, skip: Option<u32>) -> Check<Readout> {
        let mut result = self.read(src, axis, skip)?;
        if let Some(first) = result.trials.first_mut()
            && let Some(new) = self.arrange(src, first.draft.clone(), result.axis, skip)
        {
            *first = new;
        }
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn common_margin_preserves_scale_and_trims_both_axes() {
        use kurbo::Shape;
        let p = kurbo::Rect::new(25., -8., 150., 100.).to_path(0.1);
        let (_, pad) = bounds(std::slice::from_ref(&p));
        assert!(pad > 0);
        let pix = |margin| rasterize_layers_padded([&p].into_iter(), 128, margin);
        let mask = pix(pad);
        assert_eq!(mask.len(), 128 * 128);
        assert_eq!(mask, pix(0));
        for (i, &v) in mask.iter().enumerate() {
            assert_eq!(
                v,
                if i / 128 < 64 && (16..96).contains(&(i % 128)) {
                    255
                } else {
                    0
                }
            );
        }
        let a = kurbo::Rect::new(1., 1., 199., 199.).to_path(0.1);
        assert_eq!(bounds(&[a]).1, 0);
    }

    #[test]
    fn inspect_true_extent_of_ink() {
        let mut p = kurbo::BezPath::new();
        p.move_to((10., 10.));
        p.line_to((10., 80.));
        p.line_to((70., 80.));
        assert_eq!(overflow(std::slice::from_ref(&p)), 0.);
        p.line_to((70., -5.));
        let cost = overflow(std::slice::from_ref(&p));
        p.line_to((75., -20.));
        assert!(cost > 0. && overflow(&[p]) > cost);
    }

    #[test]
    fn a_frame_may_extend_beyond_the_em_but_ink_on_the_edge_is_penalized() {
        let mut pixels = vec![0; image::N];
        pixels[3 * SIDE + 4] = 255;
        assert_eq!(edge(&pixels), 0.);
        for i in [4, 8 * SIDE, 3 * SIDE - 1, pixels.len() - 10] {
            pixels[i] = 192;
            assert!(edge(&pixels) > 0.);
            pixels[i] = 0;
        }
    }
    #[test]
    fn keeping_the_same_fill_in_one_part_does_not_excuse_overlap() {
        let mut left = vec![0; image::N];
        left[SIDE * 10..SIDE * 10 + 8].fill(255);
        let moved = |n| {
            let mut other = left.clone();
            other.rotate_right(n);
            other
        };
        let same = contact(&left, &moved(0), 0).unwrap();
        let touch = contact(&left, &moved(8), 0).unwrap();
        assert!(same > touch && touch > 0.);
        assert_eq!(contact(&left, &moved(9), 0), Some(0.0));
        assert_eq!(contact(&left, &vec![0; image::N], 0), None);
    }
}

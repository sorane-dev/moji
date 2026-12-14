//! Draft binary compositions without looking up the composite. Positional
//! variants (e.g. 木 on the left has a dot) are resolved before allocating space.
mod tree;
use crate::{
    expand, jp_name,
    measure::axis,
    model::{Linear, silu},
};
use moji_kage_format::{ExpandedStroke, GlyphStore, Point2};
use safetensors::SafeTensors;

const PART: usize = 16;
const INPUT: usize = PART * 2 + 1;

#[derive(Clone, Copy, Debug)]
pub struct Frame(pub [f32; 4]);

impl Frame {
    /// Edges on the layout axis, then edges across it.
    pub fn bounds<'a>(strokes: impl Iterator<Item = &'a ExpandedStroke>, vertical: bool) -> Self {
        let mut b = [
            f32::INFINITY,
            f32::NEG_INFINITY,
            f32::INFINITY,
            f32::NEG_INFINITY,
        ];
        for p in strokes.flat_map(|s| s.all_points()) {
            let (x, y) = oriented(p, vertical);
            b[0] = b[0].min(x);
            b[1] = b[1].max(x);
            b[2] = b[2].min(y);
            b[3] = b[3].max(y);
        }
        Self(b)
    }

    pub fn separated(self, other: Self) -> bool {
        let [a, b, _, _] = self.0;
        let [x, y, _, _] = other.0;
        self.0.iter().chain(&other.0).all(|v| v.is_finite())
            && a < 48.
            && b < 140.
            && x > 42.
            && y > 147.
            && x - b > -38.
            && x + y - a - b > 112.
    }
}

fn oriented(p: Point2, vertical: bool) -> (f32, f32) {
    if vertical {
        (p.y as f32, p.x as f32)
    } else {
        (p.x as f32, p.y as f32)
    }
}

pub struct Part {
    pub key: String,
    pub bounds: Frame,
    pub nominal: Frame,
    features: [f32; PART],
}

impl Part {
    pub fn new(
        db: &impl GlyphStore,
        ch: char,
        vertical: bool,
        second: bool,
    ) -> Result<Self, String> {
        let pos = 1 + 2 * usize::from(vertical) + usize::from(second);
        let variant = format!("u{:04x}-0{pos}", ch as u32);
        let mut names = vec![variant];
        if let Some(key) = jp_name(db, ch) {
            names.push(key);
        }
        for key in names {
            let Some(raw) = db.get(&key) else {
                continue;
            };
            let Ok(g) = expand(db, raw) else {
                continue;
            };
            return Ok(Self::from_strokes(key, &g.strokes, vertical, second));
        }
        Err(format!("部品が見つかりません {ch}"))
    }
    fn from_strokes(key: String, strokes: &[ExpandedStroke], vertical: bool, second: bool) -> Self {
        let bounds = Frame::bounds(strokes.iter(), vertical);
        let [a, b, c, d] = bounds.0;
        let positional = if second {
            a > 35. && a + b > 215.
        } else {
            b < 155. && a + b < 185.
        };
        let mut features = [0.; PART];
        let offset = if second { 100. } else { 0. };
        let nominal = if positional {
            bounds
        } else {
            Frame([a * 0.5 + offset, b * 0.5 + offset, c, d])
        };
        for (v, x) in features.iter_mut().zip(nominal.0) {
            *v = x / 100. - 1.;
        }
        features[4] = strokes.len() as f32 / 12.;
        features[5] = positional as u8 as f32;
        let (mut total, mut mx, mut my) = (0., 0., 0.);
        for s in strokes {
            let k = match axis(s) {
                Some(k) if k == vertical as usize => 6,
                Some(_) => 7,
                None => 8,
            };
            features[k] += 0.125;
            for pair in s.all_points().windows(2) {
                let (x, y) = oriented(pair[0], vertical);
                let (u, v) = oriented(pair[1], vertical);
                let len = (x - u).hypot(y - v);
                features[9] += (x - u).abs() / 450.;
                features[10] += (y - v).abs() / 450.;
                total += len;
                mx += len * (x + u) * 0.5;
                my += len * (y + v) * 0.5;
                for step in 0..=8 {
                    let t = step as f32 / 8.;
                    let x = (x + (u - x) * t - a) / (b - a).max(1.);
                    let y = (y + (v - y) * t - c) / (d - c).max(1.);
                    let idx = 13 + ((y * 3.) as usize).min(2);
                    features[idx] = features[idx].max(if second { 1. - x } else { x });
                }
            }
        }
        features[11] = (mx / total.max(1.) - a) / (b - a).max(1.);
        features[12] = (my / total.max(1.) - c) / (d - c).max(1.);
        Self {
            key,
            bounds,
            nominal,
            features,
        }
    }

    fn transform(&self, dst: Frame, vertical: bool) -> [i32; 4] {
        let transform = |k: usize| {
            let src = self.bounds.0;
            let target = dst.0;
            let scale = if src[k + 1] - src[k] < 6. {
                1.
            } else {
                ((target[k + 1] - target[k]) / (src[k + 1] - src[k])).clamp(0.25, 2.3)
            };
            let start = 0.5 * (target[k] + target[k + 1] - scale * (src[k] + src[k + 1]));
            (start.round() as i32, (start + 200. * scale).round() as i32)
        };
        let ((x1, x2), (y1, y2)) = if vertical {
            (transform(2), transform(0))
        } else {
            (transform(0), transform(2))
        };
        [x1, y1, x2, y2]
    }
}

pub struct Pair {
    pub first: Part,
    pub second: Part,
    pub vertical: bool,
}

impl Pair {
    pub fn new(db: &impl GlyphStore, ids: &str) -> Result<Self, String> {
        let mut chars = ids.chars();
        let (Some(op @ ('⿰' | '⿱')), Some(left), Some(right), None) =
            (chars.next(), chars.next(), chars.next(), chars.next())
        else {
            return Err("⿰木月・⿱雨田のように左右か上下の二部品で指定してください".into());
        };
        let vertical = op == '⿱';
        let first = Part::new(db, left, vertical, false)?;
        let second = Part::new(db, right, vertical, true)?;
        Ok(Self {
            first,
            second,
            vertical,
        })
    }

    pub fn features(&self) -> Vec<f32> {
        std::iter::once(self.vertical as u8 as f32)
            .chain(self.first.features)
            .chain(self.second.features)
            .collect()
    }

    pub fn nominal(&self) -> [f32; 8] {
        let mut all = [0.; 8];
        all[..4].copy_from_slice(&self.first.nominal.0);
        all[4..].copy_from_slice(&self.second.nominal.0);
        all
    }
}

pub struct Placement {
    pub kage: String,
    pub first_gap: i32,
    pub last_gap: i32,
}

pub struct Layout(Linear<INPUT, 64>, Linear<64, 64>, Linear<64, 8>);

impl Layout {
    pub fn load(bytes: &[u8]) -> Result<Self, String> {
        let f = SafeTensors::deserialize(bytes).map_err(|e| e.to_string())?;
        Ok(Self(
            Linear::load(&f, "0")?,
            Linear::load(&f, "2")?,
            Linear::load(&f, "4")?,
        ))
    }

    pub fn frames(&self, pair: &Pair) -> [f32; 8] {
        let x = pair.features();
        let h = self.0.apply(&x).map(silu);
        let y = self.2.apply(&self.1.apply(&h).map(silu));
        let mut edges = pair.nominal();
        for (edge, d) in edges.iter_mut().zip(y) {
            *edge = (*edge + d * 20.).clamp(11., 189.);
        }
        edges
    }

    /// Part frames can interlock. Check the actual ink of adjacent rows
    /// (or columns), never just the rectangular bounds of the two parts.
    pub fn compose(
        &self,
        db: &impl GlyphStore,
        ids: &str,
        balance: f32,
        model: &crate::model::Designer,
        profile: crate::profile::Profile,
        controls: &crate::draft::Controls,
    ) -> Result<String, String> {
        Ok(self.place(db, ids, balance, model, profile, controls)?.kage)
    }

    pub fn place(
        &self,
        db: &impl GlyphStore,
        ids: &str,
        balance: f32,
        model: &crate::model::Designer,
        profile: crate::profile::Profile,
        controls: &crate::draft::Controls,
    ) -> Result<Placement, String> {
        use crate::draft::{Mode, Proposal};
        if !(-1.0..=1.0).contains(&balance) {
            return Err("部品の配分が範囲外です".into());
        }
        profile.check()?;
        let mut recipe = tree::Recipe::parse(ids)?;
        // Deliberate shifts in the proof are independent from the generated
        // component frames. Report the edited clearance in the proof sheet.
        let mut placement_controls = controls.clone();
        placement_controls.offsets.clear();
        placement_controls.fitting = None;
        let mut result = Placement {
            kage: String::new(),
            first_gap: 0,
            last_gap: 0,
        };
        let steps = if ids.chars().count() == 3 { 8 } else { 12 };
        for step in 0..steps {
            result.kage = recipe.assemble(db, self, balance)?;
            let g = expand(db, &result.kage)?;
            let draft = Proposal::new(&g, profile, model, controls.seed)
                .draft(Mode::Flow, &placement_controls)?;
            let gaps = recipe.gaps(&draft.paths, &g.source_entry_indices);
            let space = gaps.iter().copied().min().ok_or("部品が不足しています")?;
            result.last_gap = space;
            if step == 0 {
                result.first_gap = space;
            }
            if space >= 4 {
                break;
            }
            recipe.adjust(&gaps);
        }
        Ok(result)
    }
}

pub fn division(ids: &str) -> Result<usize, String> {
    Ok(tree::Recipe::parse(ids)?.division())
}

pub fn component_gaps(
    ids: &str,
    paths: &[kurbo::BezPath],
    groups: &[usize],
) -> Result<Vec<i32>, String> {
    Ok(tree::Recipe::parse(ids)?.gaps(paths, groups))
}

fn clearance_between(
    paths: &[kurbo::BezPath],
    groups: &[usize],
    vertical: bool,
    start: usize,
    split: usize,
    end: usize,
) -> i32 {
    let mut parts = [kurbo::BezPath::new(), kurbo::BezPath::new()];
    for (p, &i) in paths.iter().zip(groups) {
        if !(start..end).contains(&i) {
            continue;
        }
        parts[usize::from(i >= split)].extend(p.elements().iter().copied());
    }
    let mut left = [-200; 200];
    let mut right = [400; 200];
    for (part, path) in parts.iter().enumerate() {
        for (i, v) in moji_kage_engine::rasterize_path_u8(path, 200)
            .into_iter()
            .enumerate()
        {
            if v < 96 {
                continue;
            }
            let (x, y) = if vertical {
                (i / 200, i % 200)
            } else {
                (i % 200, i / 200)
            };
            if part == 0 {
                left[y] = left[y].max(x as i32);
            } else {
                right[y] = right[y].min(x as i32);
            }
        }
    }
    let mut gap = 200;
    for (i, edge) in left.iter().enumerate() {
        for x in &right[i.saturating_sub(2)..=(i + 2).min(199)] {
            gap = gap.min(x - edge - 1);
        }
    }
    gap
}

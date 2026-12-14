//! Compose a small binary IDS from the inside out. The layout network sees
//! the two child structures at each step, never the name of a composed glyph.
//! Output is a list of real 99 references, with no synthetic database entries.
use super::{Frame, Layout, Pair, Part, clearance_between};
use crate::expand;
use kurbo::BezPath;
use moji_kage_format::GlyphStore;
use std::ops::Range;

pub(super) struct Recipe {
    leaves: Vec<char>,
    // Post-order: whenever a seam is reached, its children already have frames.
    seams: Vec<Seam>,
}

struct Seam {
    start: usize,
    middle: usize,
    end: usize,
    vertical: bool,
    depth: usize,
    inset: f32,
}

struct Leaf {
    key: String,
    xyxy: [i32; 4],
}
impl Leaf {
    fn transform(&mut self, frame: [i32; 4]) {
        for (i, v) in self.xyxy.iter_mut().enumerate() {
            let axis = i % 2;
            let scale = (frame[axis + 2] - frame[axis]) as f32 / 200.;
            *v = (frame[axis] as f32 + scale * (*v as f32)).round() as i32;
        }
    }
}

fn kage(parts: &[Leaf]) -> String {
    parts
        .iter()
        .map(|part| {
            let [x1, y1, x2, y2] = part.xyxy;
            format!("99:0:0:{x1}:{y1}:{x2}:{y2}:{}", part.key)
        })
        .collect::<Vec<_>>()
        .join("$")
}

impl Recipe {
    pub fn parse(ids: &str) -> Result<Self, String> {
        let mut chars = ids.chars();
        if ids.chars().count() > 7 {
            return Err("部品は4つまで組み合わせられます".into());
        }
        let mut recipe = Self {
            leaves: vec![],
            seams: vec![],
        };
        recipe.subtree(&mut chars, 0)?;
        if chars.next().is_some() || recipe.seams.is_empty() {
            return Err("⿰木永・⿱雨田のような左右か上下の構成を指定してください".into());
        }
        Ok(recipe)
    }

    fn subtree(&mut self, chars: &mut std::str::Chars<'_>, depth: usize) -> Result<(), String> {
        let c = chars.next().ok_or("部品を入力してください")?;
        match c {
            '⿰' | '⿱' => {
                let start = self.leaves.len();
                self.subtree(chars, depth + 1)?;
                let middle = self.leaves.len();
                self.subtree(chars, depth + 1)?;
                self.seams.push(Seam {
                    start,
                    middle,
                    end: self.leaves.len(),
                    vertical: c == '⿱',
                    depth,
                    inset: 0.,
                });
            }
            '⿲'..='⿿' => {
                return Err("この構成記号には対応していません。⿰ か ⿱ をお使いください".into());
            }
            _ => self.leaves.push(c),
        }
        Ok(())
    }

    pub fn gaps(&self, paths: &[BezPath], groups: &[usize]) -> Vec<i32> {
        self.seams
            .iter()
            .map(|s| clearance_between(paths, groups, s.vertical, s.start, s.middle, s.end))
            .collect()
    }

    pub fn division(&self) -> usize {
        self.seams.last().unwrap().middle
    }

    pub fn adjust(&mut self, gaps: &[i32]) {
        for (s, &gap) in self.seams.iter_mut().zip(gaps) {
            if gap < 4 {
                // Inner frames can be compressed again by their parents.
                let compensation = 1. + s.depth as f32 * 0.5;
                s.inset += ((5 - gap) as f32 * 0.60 * compensation).min(10.);
            }
        }
    }

    pub fn assemble(
        &self,
        db: &impl GlyphStore,
        layout: &Layout,
        balance: f32,
    ) -> Result<String, String> {
        let mut parts: Vec<_> = self
            .leaves
            .iter()
            .map(|_| Leaf {
                key: String::new(),
                xyxy: [0, 0, 200, 200],
            })
            .collect();
        for seam in &self.seams {
            let vertical = seam.vertical;
            let mut child = |range: Range<usize>, second| -> Result<Part, String> {
                let i = range.start;
                if range.len() == 1 {
                    let part = Part::new(db, self.leaves[i], vertical, second)?;
                    parts[i].key.clone_from(&part.key);
                    return Ok(part);
                }
                let g = expand(db, &kage(&parts[range]))?;
                Ok(Part::from_strokes(
                    String::new(),
                    &g.strokes,
                    vertical,
                    second,
                ))
            };
            let first = child(seam.start..seam.middle, false)?;
            let second = child(seam.middle..seam.end, true)?;
            let pair = Pair {
                first,
                second,
                vertical,
            };
            let mut edges = layout.frames(&pair);
            let delta = if seam.depth == 0 { balance * 18. } else { 0. };
            edges[1] = (edges[1] + delta).clamp(42., 142.);
            edges[4] = (edges[4] + delta).clamp(42., 156.);
            if seam.inset > 0. {
                edges[1] = (edges[1] - seam.inset).max(edges[0] + 21.);
                edges[4] = (edges[4] + seam.inset).min(edges[5] - 21.);
            }
            let left = pair
                .first
                .transform(Frame(edges[..4].try_into().unwrap()), vertical);
            let right = pair
                .second
                .transform(Frame(edges[4..].try_into().unwrap()), vertical);
            for part in &mut parts[seam.start..seam.middle] {
                part.transform(left);
            }
            for part in &mut parts[seam.middle..seam.end] {
                part.transform(right);
            }
        }
        Ok(kage(&parts))
    }
}

//! Rank normalized printed parts, with position-specific variants left intact.
use crate::{Bytes, Check, image::Segment};
use moji_kage_ai::structure::Placement;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};

#[derive(Deserialize)]
struct Meta {
    keys: Vec<(String, [usize; 4], [u32; 4])>,
    definitions: BTreeMap<String, String>,
}

pub struct Index {
    items: Vec<Item>,
    forms: HashMap<u32, Vec<usize>>,
    codes: HashSet<String>,
    pub definitions: BTreeMap<String, String>,
}
struct Item {
    name: String,
    code: u32,
    bounds: [usize; 4],
    counts: [u32; 4],
    embedding: [i8; 192],
    alpha: f32,
    thumb: [u8; 576],
    beta: f32,
}
#[derive(Clone, Serialize)]
pub struct Candidate {
    pub placement: Placement,
    pub scalar: u32,
    pub score: f32,
    pub neural: f32,
    pub shape: f32,
    pub role: u32,
    pub total: u32,
}

pub fn base(key: &str) -> Option<u32> {
    u32::from_str_radix(key.split(['@', '-']).next()?.strip_prefix('u')?, 16).ok()
}
#[derive(Clone, Copy)]
struct Hit {
    i: usize,
    neural: f32,
    shape: f32,
    blend: f32,
}
fn top(hits: &[Hit], n: usize, key: fn(Hit) -> f32) -> Vec<Hit> {
    let mut best = hits.to_vec();
    let order = |a: &Hit, b: &Hit| key(*b).total_cmp(&key(*a)).then_with(|| a.i.cmp(&b.i));
    if best.len() > n {
        best.select_nth_unstable_by(n, order);
        best.truncate(n)
    }
    best.sort_by(order);
    best
}

pub(crate) fn align(source: [usize; 4], target: [usize; 4]) -> Option<[i32; 4]> {
    let a = target.map(|t| t as f64 * 200. / 128.);
    let s = source.map(|v| v as f64);
    let next = std::array::from_fn(|k| {
        let j = k % 2;
        let end = if k < 2 { 0. } else { 96. };
        (a[j] + (end - s[j]) * a[j + 2] / s[j + 2]).round_ties_even() as i32
    });
    if next.iter().all(|v| (-160..=360).contains(v))
        && (0..2).all(|k| (12..=420).contains(&(next[k + 2] - next[k])))
    {
        Some(next)
    } else {
        None
    }
}

fn length2<A: Into<i32> + Copy>(v: &[A]) -> f32 {
    v.iter()
        .map(|q| {
            let a: i32 = (*q).into();
            (a * a) as f32
        })
        .sum::<f32>()
        .sqrt()
        .max(1.)
        .recip()
}

#[inline(always)]
fn dot8<const N: usize>(a: &[i16; 192], b: &[i8; N]) -> i32 {
    a.iter()
        .zip(b)
        .map(|(&x, &y)| i32::from(x) * i32::from(y))
        .sum()
}

impl Index {
    pub fn load(f: &mut Bytes) -> Check<Self> {
        let n = f.word()? as usize;
        if !(1..=50_000).contains(&n) {
            return Err("invalid dictionary size".into());
        }
        let emb = f.take(192 * n)?;
        let thumb = f.take(288 * n)?;
        let meta: Meta = serde_json::from_slice(f.rest).map_err(|_| "malformed component list")?;
        if meta.keys.len() != n || meta.definitions.len() > 120_000 {
            return Err("inconsistent library".into());
        }
        let mut items = Vec::with_capacity(n);
        let mut forms = HashMap::<u32, Vec<usize>>::new();
        let mut codes = HashSet::new();
        for (i, (name, bounds, counts)) in meta.keys.into_iter().enumerate() {
            let code = base(&name).ok_or("unlabelled component")?;
            if !meta.definitions.contains_key(&name)
                || !codes.insert(name.clone())
                || !name.bytes().all(|t| t.is_ascii_alphanumeric() || t == b'-')
                || bounds.iter().any(|v| *v > 96)
                || bounds[2] == 0
                || bounds[3] == 0
                || counts.iter().any(|v| *v > 200_000)
            {
                return Err("unavailable component".into());
            }
            let embedding: [i8; 192] = std::array::from_fn(|k| emb[i * 192 + k] as i8);
            let chip: [u8; 576] =
                std::array::from_fn(|k| (thumb[i * 288 + k / 2] >> (4 * (k % 2))) & 15);
            forms.entry(code).or_default().push(i);
            items.push(Item {
                name,
                code,
                bounds,
                counts,
                alpha: length2(&embedding),
                beta: length2(&chip),
                embedding,
                thumb: chip,
            });
        }
        Ok(Self {
            items,
            forms,
            codes,
            definitions: meta.definitions,
        })
    }
    pub fn bounds(&self, name: &str) -> Option<[usize; 4]> {
        self.forms
            .get(&base(name)?)?
            .iter()
            .map(|&i| &self.items[i])
            .find(|p| p.name == name)
            .map(|p| p.bounds)
    }
    pub fn has(&self, name: &str) -> bool {
        self.codes.contains(name)
    }
    pub fn count(&self) -> usize {
        self.items.len()
    }
    pub fn variants(&self, scalar: u32, slot: usize, rect: crate::image::Rect) -> Vec<Placement> {
        let Some(group) = self.forms.get(&scalar) else {
            return Vec::new();
        };
        let mut forms = group.iter().map(|&i| &self.items[i]).collect::<Vec<_>>();
        forms.sort_by_key(|v| std::cmp::Reverse(v.counts[slot]));
        forms
            .iter()
            .filter_map(|v| {
                Some(Placement {
                    name: v.name.clone(),
                    rect: align(v.bounds, rect)?,
                })
            })
            .collect()
    }

    pub fn find(
        &self,
        segment: &Segment,
        feature: &[f32],
        slot: usize,
        skip: Option<u32>,
    ) -> Vec<Candidate> {
        let mut thumbnail = [0u16; 576];
        let crop = &segment.chip;
        for (j, v) in thumbnail.iter_mut().enumerate() {
            let at = j / 24 * 96 + j % 24 * 2;
            *v = [0, 1, 48, 49]
                .into_iter()
                .map(|d| u16::from(crop[at + d]))
                .sum();
        }
        let emb: [i16; 192] = std::array::from_fn(|k| (feature[k] * 32767.).round() as i16);
        let a = length2(&emb);
        let b = length2(&thumbnail);
        let hits: Vec<_> = self
            .items
            .iter()
            .enumerate()
            .map(|(i, item)| {
                if skip == Some(item.code) {
                    return Hit {
                        i,
                        neural: -2.,
                        shape: -2.,
                        blend: -2.,
                    };
                }
                let neural = dot8(&emb, &item.embedding) as f32 * item.alpha * a;
                let area = thumbnail
                    .iter()
                    .zip(&item.thumb)
                    .map(|(&x, &y)| u32::from(x) * u32::from(y))
                    .sum::<u32>();
                let shape = area as f32 * b * item.beta;
                Hit {
                    i,
                    neural,
                    shape,
                    blend: 0.70 * neural + 0.30 * shape,
                }
            })
            .collect();
        let leaders = top(&hits, 60, |v| v.blend);
        let mut raw = BTreeMap::<usize, f32>::new();
        for p in &leaders {
            raw.insert(p.i, p.blend);
        }
        let mut variants = HashSet::new();
        for p in &leaders {
            let code = self.items[p.i].code;
            if variants.insert(code) {
                for &i in &self.forms[&code] {
                    raw.entry(i).or_insert(p.blend - 0.105);
                }
                if variants.len() == 3 {
                    break;
                }
            }
        }
        for p in top(&hits, 8, |v| v.neural) {
            let entry = raw.entry(p.i).or_default();
            *entry = entry.max(p.neural - 0.04);
        }
        for p in top(&hits, 8, |v| v.shape) {
            let entry = raw.entry(p.i).or_default();
            *entry = entry.max(p.shape - 0.05);
        }
        let mut results = Vec::new();
        for (i, mut score) in raw {
            let part = &self.items[i];
            if skip == Some(part.code) {
                continue;
            }
            let Some(rect) = align(part.bounds, segment.rect) else {
                continue;
            };
            let form = part.name.split('-').nth(1).unwrap_or("");
            if form == ["01", "02", "03", "07"][slot] {
                score += 0.035
            } else if matches!(form, "" | "j" | "jn") {
                score += 0.025
            }
            let delta = rect
                .iter()
                .zip([0, 0, 200, 200])
                .map(|(x, r)| (x - r).abs())
                .sum::<i32>();
            score -= 0.00017 * delta as f32;
            let total = self.forms[&part.code]
                .iter()
                .map(|&j| self.items[j].counts[slot])
                .sum();
            results.push(Candidate {
                placement: Placement {
                    name: part.name.clone(),
                    rect,
                },
                scalar: part.code,
                score: score.clamp(0., 1.),
                neural: hits[i].neural,
                shape: hits[i].shape,
                role: part.counts[slot],
                total,
            });
        }
        results.sort_by(|a, b| {
            b.score
                .total_cmp(&a.score)
                .then_with(|| a.placement.name.cmp(&b.placement.name))
        });
        results
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn coordinates_are_for_the_design_frame() {
        assert_eq!(
            align([0, 0, 96, 96], [0, 64, 128, 64]),
            Some([0, 100, 200, 200])
        );
        assert_eq!(
            align([48, 0, 48, 96], [0, 0, 64, 128]),
            Some([-100, 0, 100, 200])
        );
        assert_eq!(base("u6c34-01@3"), Some(0x6c34));
    }
}

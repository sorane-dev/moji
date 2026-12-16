//! Rank normalized printed parts, with position-specific variants left intact.
use crate::{Bytes, Check, image::Segment};
use moji_kage_ai::structure::Placement;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};

#[derive(Deserialize)]
struct Meta {
    keys: Vec<(String, [usize; 4], [u32; 4])>,
    #[serde(default)]
    extras: Vec<(String, [usize; 4])>,
    definitions: BTreeMap<String, String>,
}

pub struct Index {
    items: Vec<Item>,
    forms: HashMap<u32, Vec<usize>>,
    codes: HashSet<String>,
    // Alternate drawings are *not* classifier rows. Giving a vote to
    // each alias biases both retrieval and the reading of a pair.
    extras: HashMap<u32, Vec<(String, [usize; 4])>>,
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
fn valid_suffix(name: &str) -> bool {
    let stem = if let Some((short, v)) = name.split_once('@') {
        if !v.bytes().all(|b| b.is_ascii_digit()) || !v.parse::<u32>().is_ok_and(|i| i > 0) {
            return false;
        }
        short
    } else {
        name
    };
    name.len() <= 128 && stem.bytes().all(|v| v.is_ascii_alphanumeric() || v == b'-')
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

/// Manual dictionary queries must not hide a thin radical merely because
/// the suggested ink rectangle would require an out-of-range design box.
/// Keep the exterior ink edge of a half (left/top or right/bottom); on
/// the other axis use the midpoint. Never change the searcher's scores.
fn initial_box(source: [usize; 4], target: crate::image::Rect, slot: usize) -> Option<[i32; 4]> {
    if let Some(rect) = align(source, target) {
        return Some(rect);
    }
    if slot >= 4
        || (0..2).any(|j| {
            source[j + 2] == 0
                || source[j] + source[j + 2] > 96
                || target[j + 2] == 0
                || target[j] + target[j + 2] > 128
        })
    {
        return None;
    }
    let mut rect = [0; 4];
    for j in 0..2 {
        let edge = if j == slot / 2 {
            (slot % 2) as f64
        } else {
            0.5
        };
        let anchor = (target[j] as f64 + edge * target[j + 2] as f64) * 200. / 128.;
        let ratio = (source[j] as f64 + edge * source[j + 2] as f64) / 96.;
        let mut width = 150. * target[j + 2] as f64 / source[j + 2] as f64;
        if ratio > 0. {
            width = width.min((anchor + 160.) / ratio);
        }
        if ratio < 1. {
            width = width.min((360. - anchor) / (1. - ratio));
        }
        let width = (width.round_ties_even() as i32).clamp(12, 420);
        rect[j] =
            ((anchor - ratio * f64::from(width)).round_ties_even() as i32).clamp(-160, 360 - width);
        rect[j + 2] = rect[j] + width;
    }
    Some(rect)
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
        let mut extras = HashMap::<u32, Vec<(String, [usize; 4])>>::new();
        for (name, b) in meta.extras {
            let code = base(&name).ok_or("unlabelled alternate")?;
            if !forms.contains_key(&code)
                || !valid_suffix(&name)
                || !meta.definitions.contains_key(&name)
                || !codes.insert(name.clone())
                || b.iter().any(|p| *p > 96)
                || b[2] == 0
                || b[3] == 0
                || b[0] + b[2] > 96
                || b[1] + b[3] > 96
            {
                return Err("unavailable alternate".into());
            }
            extras.entry(code).or_default().push((name, b));
        }
        Ok(Self {
            items,
            forms,
            codes,
            extras,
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
            .or_else(|| {
                self.extras
                    .get(&base(name)?)?
                    .iter()
                    .find(|(k, _)| k == name)
                    .map(|p| p.1)
            })
    }
    pub fn has(&self, name: &str) -> bool {
        self.codes.contains(name)
    }
    pub fn count(&self) -> usize {
        self.items.len()
    }
    pub fn extra_count(&self) -> usize {
        self.codes.len() - self.items.len()
    }
    pub fn variants(&self, scalar: u32, slot: usize, rect: crate::image::Rect) -> Vec<Placement> {
        let Some(group) = self.forms.get(&scalar) else {
            return Vec::new();
        };
        let mut forms = group.iter().map(|&i| &self.items[i]).collect::<Vec<_>>();
        forms.sort_by_key(|v| std::cmp::Reverse(v.counts[slot]));
        forms
            .iter()
            .map(|v| (v.name.as_str(), v.bounds))
            .chain(
                self.extras
                    .get(&scalar)
                    .into_iter()
                    .flatten()
                    .map(|v| (v.0.as_str(), v.1)),
            )
            .filter_map(|(name, b)| {
                Some(Placement {
                    name: name.to_owned(),
                    rect: initial_box(b, rect, slot)?,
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
    fn sample(key: &str, b: [usize; 4]) -> Check<Index> {
        let mut input = 1u32.to_le_bytes().to_vec();
        input.extend([0u8; 480]);
        let json = serde_json::json!({"keys":[["u5203",[0,0,96,96],[0,0,0,0]]],
          "definitions":{"u5203":"1:0:0:12:34:56:78",(key):"1:0:0:12:12:56:12"},
          "extras":[[key,b]]});
        input.extend(json.to_string().as_bytes());
        Index::load(&mut Bytes { rest: &input })
    }

    #[test]
    fn exact_form_query_is_separate_from_classification() {
        use moji_kage_format::GlyphStore;
        let index = sample("u5203-g02@3", [24, 12, 48, 72]).unwrap();
        assert_eq!(index.count(), 1);
        assert_eq!(index.extra_count(), 1);
        let names = index.variants(0x5203, 1, [32, 16, 64, 96]);
        assert_eq!(names.len(), 2);
        assert_eq!(names[0].name, "u5203");
        assert_eq!(names[1].name, "u5203-g02@3");
        assert_eq!(index.bounds("u5203-g02@3"), Some([24, 12, 48, 72]));
        assert_eq!(names[1].rect, [0, 0, 200, 200]);
        let mut lib = crate::Library {
            index: &index,
            skip: None,
            capture: Default::default(),
        };
        assert!(lib.get_resolved("u5203").is_some());
        assert!(lib.get_resolved("u5203@4").is_none());
        assert!(lib.get_resolved("u5203-g02@3").is_some());
        lib.skip = Some(0x5203);
        assert!(lib.get_resolved("u5203-g02@3").is_none());
    }

    #[test]
    fn invalid_supplements_are_rejected() {
        for n in [
            "u5203@",
            "u5203@0",
            "u5203@3@4",
            "u5203!j",
            "u5203",
            "u5200-g01",
        ] {
            assert!(sample(n, [0, 0, 96, 96]).is_err());
        }
        assert!(sample("u5203-j", [25, 0, 80, 40]).is_err());
    }

    #[test]
    fn thin_roof_is_still_selectable() {
        // u4ea0-03 above a large lower component in 亹 and 兗.
        let source = [4, 6, 86, 21];
        let region = [6, 6, 116, 55];
        assert_eq!(align(source, region), None);
        let [x, y, u, v] = initial_box(source, region, 2).unwrap();
        assert_eq!([x, u], [1, 203]);
        assert_eq!(v, 360);
        let top = f64::from(y) + 6. * f64::from(v - y) / 96.;
        assert!((top - 6. * 200. / 128.).abs() < 0.6);
        for i in 0..=95 {
            for slot in 0..4 {
                let [x, y, u, v] = initial_box([i, i, 1, 1], [0, 0, 128, 128], slot).unwrap();
                assert!(x >= -160 && y >= -160 && u <= 360 && v <= 360);
                assert!((12..=420).contains(&(u - x)) && (12..=420).contains(&(v - y)));
            }
        }
    }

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

//! Paired lower ends of two verticals sharing a crossbar. Measured from
//! the printed lower edge, so the same response works at three weights.
//! Experimental. A shorter foot can deliberately reopen a white interval.
//! Run whole-letter/IVS checks on both exported formats before selection.
use super::{
    Decision, Mark, Mode,
    codec::{MAGIC_FEET, Reader, Writer},
    enclosure::{Frame, frames},
    guard::edges,
};
use crate::AnalyzedStroke;
use kurbo::{BezPath, PathEl, Point, Rect, Shape};
use serde::Deserialize;
use std::sync::OnceLock;

type Corners = [[f64; 4]; 2];

#[cfg(feature = "raster")]
impl super::Pen {
    /// Apply the validated terminal pen first. Then check both feet
    /// against the actual neighboring ink, including the new terminals.
    /// Feet are permitted to reopen counters. A subsequent whole-volume
    /// proof remains necessary before accepting the resulting glyph.
    pub fn apply_with_feet(
        &self,
        items: &[AnalyzedStroke],
        layers: &mut [BezPath],
        weight: i8,
        mode: Mode,
    ) -> Result<Vec<Mark>, String> {
        let hand = match self.style() {
            "book" => Hand::Book,
            "wide" => Hand::Wide,
            _ => return Err("unknown pen for paired feet".into()),
        };
        let mut marks = self.apply_for_print(items, layers, weight, mode)?;
        let feet = Feet::bundled().apply(items, layers, hand, weight, mode)?;
        marks.extend(feet);
        marks.sort_by_key(|m| m.index);
        Ok(marks)
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonDense {
    weight: Vec<Vec<f64>>,
    bias: Vec<f64>,
    activate: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonFeet {
    version: u8,
    prior: [[[f64; 5]; 2]; 4],
    center: [f64; 32],
    scale: [f64; 32],
    layers: [JsonDense; 3],
}

struct Dense {
    in_dim: usize,
    weight: Vec<f64>,
    bias: Vec<f64>,
    activate: bool,
}

pub struct Feet {
    version: u8,
    prior: [[[f64; 5]; 2]; 4],
    center: [f64; 32],
    scale: [f64; 32],
    layers: [Dense; 3],
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Hand {
    Book,
    Wide,
}

fn bounded<'a>(mut values: impl Iterator<Item = &'a f64>) -> bool {
    values.all(|v| v.is_finite() && v.abs() < 1e5)
}

impl Feet {
    pub fn parse(data: &[u8]) -> Result<Self, String> {
        let m = if data.starts_with(&MAGIC_FEET) {
            Self::parse_binary(data)?
        } else {
            let jm: JsonFeet = serde_json::from_slice(data).map_err(|e| e.to_string())?;
            let mut n = 32;
            let mut layers_vec = Vec::with_capacity(3);
            for (j, l) in jm.layers.into_iter().enumerate() {
                let h = [32, 24, 4][j];
                if l.weight.len() != h || l.weight.iter().any(|r| r.len() != n) {
                    return Err("invalid frame layer".into());
                }
                let mut flat = Vec::with_capacity(h * n);
                for r in l.weight {
                    flat.extend_from_slice(&r);
                }
                layers_vec.push(Dense {
                    in_dim: n,
                    weight: flat,
                    bias: l.bias,
                    activate: l.activate,
                });
                n = h;
            }
            let layers: [Dense; 3] = layers_vec
                .try_into()
                .map_err(|_| "invalid frame layer count".to_string())?;
            Self {
                version: jm.version,
                prior: jm.prior,
                center: jm.center,
                scale: jm.scale,
                layers,
            }
        };
        if m.version != 1
            || !bounded(m.prior.iter().flatten().flatten())
            || !bounded(m.center.iter().chain(&m.scale))
            || m.scale.iter().any(|x| *x < 0.)
        {
            return Err("invalid frame model".into());
        }
        let mut n = 32;
        for (j, l) in m.layers.iter().enumerate() {
            let h = [32, 24, 4][j];
            if l.activate != (j < 2)
                || l.in_dim != n
                || l.bias.len() != h
                || l.weight.len() != h * n
                || !bounded(l.weight.iter().chain(&l.bias))
            {
                return Err("invalid frame layer".into());
            }
            n = h;
        }
        Ok(m)
    }

    fn parse_binary(data: &[u8]) -> Result<Self, String> {
        let mut r = Reader::new(data, MAGIC_FEET)?;
        let version = r.read_u8()?;
        let mut prior = [[[0_f64; 5]; 2]; 4];
        for style in &mut prior {
            for side in style {
                *side = r.read_f64_array::<5>()?;
            }
        }
        let center = r.read_f64_array::<32>()?;
        let scale = r.read_f64_array::<32>()?;
        let mut n = 32usize;
        let mut layers_vec = Vec::with_capacity(3);
        for &h in &[32usize, 24, 4] {
            let activate = match r.read_u8()? {
                0 => false,
                1 => true,
                _ => return Err("invalid binary frame activation flag".into()),
            };
            let weight = r.read_f64_vec(h * n)?;
            let bias = r.read_f64_vec(h)?;
            layers_vec.push(Dense {
                in_dim: n,
                weight,
                bias,
                activate,
            });
            n = h;
        }
        r.finish()?;
        let layers: [Dense; 3] = layers_vec
            .try_into()
            .map_err(|_| "invalid binary frame layer count".to_string())?;
        Ok(Self {
            version,
            prior,
            center,
            scale,
            layers,
        })
    }

    pub fn encode_binary(&self) -> Vec<u8> {
        let mut w = Writer::with_header(MAGIC_FEET, 18 * 1024);
        w.write_u8(self.version);
        for style in &self.prior {
            for side in style {
                w.write_f64_slice(side);
            }
        }
        w.write_f64_slice(&self.center);
        w.write_f64_slice(&self.scale);
        for l in &self.layers {
            w.write_u8(u8::from(l.activate));
            w.write_f64_slice(&l.weight);
            w.write_f64_slice(&l.bias);
        }
        w.finish()
    }

    pub fn bundled() -> &'static Self {
        static M: OnceLock<Feet> = OnceLock::new();
        M.get_or_init(|| {
            Self::parse(include_bytes!(concat!(env!("OUT_DIR"), "/feet.bin")))
                .expect("valid bundled frame model")
        })
    }

    /// Cubic y values in 200/em. The two sides share the same context.
    pub fn heights(&self, frame: &Frame, hand: Hand, w: i8, mode: Mode) -> Option<Corners> {
        if !(-1..=2).contains(&w)
            || hand == Hand::Wide && w != 0
            || frame.features.len() != 30
            || !bounded(frame.features.iter())
        {
            return None;
        }
        let style = if hand == Hand::Wide {
            3
        } else {
            (i32::from(w) + 1).clamp(0, 2) as usize
        };
        let mut z = [0_f64; 32];
        if mode == Mode::Context {
            z[..30].copy_from_slice(&frame.features);
            z[30] = if w == 2 { 1.5 } else { f64::from(w) };
            z[31] = if hand == Hand::Wide { 1. } else { 0. };
            for (i, v) in z.iter_mut().enumerate() {
                *v = ((*v - self.center[i]) * self.scale[i]).clamp(-4., 4.);
            }
            for layer in &self.layers {
                let mut next = [0.; 32];
                for (i, (row, b)) in layer
                    .weight
                    .chunks_exact(layer.in_dim)
                    .zip(&layer.bias)
                    .enumerate()
                {
                    let a = row
                        .iter()
                        .zip(&z[..layer.in_dim])
                        .fold(*b, |s, (r, t)| s + r * t);
                    next[i] = if layer.activate { a.tanh() } else { a };
                }
                z = next;
            }
        }
        let mut result = [[0.; 4]; 2];
        for (side, h) in result.iter_mut().enumerate() {
            let shape = self.prior[style][side];
            let level = shape[0] + z[side] * 4.;
            let gain = (1. + z[side + 2] * 0.25).clamp(0.45, 1.65);
            for (a, b) in h.iter_mut().zip(&shape[1..]) {
                *a = (level + gain * b).clamp(0.28, 28.);
            }
        }
        Some(result)
    }

    pub fn apply(
        &self,
        items: &[AnalyzedStroke],
        layers: &mut [BezPath],
        hand: Hand,
        w: i8,
        mode: Mode,
    ) -> Result<Vec<Mark>, String> {
        if items.len() != layers.len() || !(-1..=2).contains(&w) || hand == Hand::Wide && w != 0 {
            return Err("need one path per stroke and a supported hand and weight".into());
        }
        let mut marks = Vec::new();
        for f in frames(items) {
            let values = self.heights(&f, hand, w, mode).ok_or("unsupported frame")?;
            let [a, b] = f.stems;
            let decision = match (
                replace(layers, &f, 0, values[0]),
                replace(layers, &f, 1, values[1]),
            ) {
                (Ok(l), Ok(r)) => {
                    layers[a] = l;
                    layers[b] = r;
                    Decision::Changed
                }
                (Err(e), _) | (_, Err(e)) => e,
            };
            for (side, index) in f.stems.into_iter().enumerate() {
                marks.push(Mark {
                    index,
                    kind: side + 4,
                    decision,
                    retries: 0,
                })
            }
        }
        Ok(marks)
    }

    pub fn apply_synced(
        &self,
        items: &[AnalyzedStroke],
        masters: &mut [Vec<BezPath>],
        hand: Hand,
        weights: &[i8],
        default_idx: usize,
        mode: Mode,
    ) -> Result<Vec<Mark>, String> {
        let m_count = masters.len();
        if m_count == 0
            || weights.len() != m_count
            || default_idx >= m_count
            || masters.iter().any(|l| l.len() != items.len())
            || weights.iter().any(|w| !(-1..=2).contains(w))
        {
            return Err("need matching masters and supported weights".into());
        }
        let mut marks = Vec::new();
        for f in frames(items) {
            let [a, b] = f.stems;
            let mut left_paths = Vec::with_capacity(m_count);
            let mut right_paths = Vec::with_capacity(m_count);
            let mut fail_decision: Option<Decision> = None;

            for (layers, &w) in masters.iter().zip(weights) {
                let eff_w = if hand == Hand::Wide { 0 } else { w };
                let Some(values) = self.heights(&f, hand, eff_w, mode) else {
                    fail_decision = Some(Decision::Unsupported);
                    break;
                };
                match (
                    replace(layers, &f, 0, values[0]),
                    replace(layers, &f, 1, values[1]),
                ) {
                    (Ok(l), Ok(r)) => {
                        left_paths.push(l);
                        right_paths.push(r);
                    }
                    (Err(e), _) | (_, Err(e)) => {
                        fail_decision = Some(e);
                        break;
                    }
                }
            }

            let decision = if let Some(d) = fail_decision {
                d
            } else {
                let ref_l = &left_paths[default_idx];
                let ref_r = &right_paths[default_idx];
                if left_paths
                    .iter()
                    .all(|p| crate::variable::paths_are_compatible(ref_l, p))
                    && right_paths
                        .iter()
                        .all(|p| crate::variable::paths_are_compatible(ref_r, p))
                {
                    for ((layers, l), r) in masters.iter_mut().zip(left_paths).zip(right_paths) {
                        layers[a] = l;
                        layers[b] = r;
                    }
                    Decision::Changed
                } else {
                    Decision::Fold
                }
            };

            for (side, index) in f.stems.into_iter().enumerate() {
                marks.push(Mark {
                    index,
                    kind: side + 4,
                    decision,
                    retries: 0,
                });
            }
        }
        Ok(marks)
    }
}

/// Nearest lower ink inside the strip swept by this foot. Clip each edge
/// to the x extent of the strip before testing y. Never add a bridge into
/// a lower bar, even when the model extrapolates to an unusually long stem.
fn limit(
    layers: &[BezPath],
    frame: &Frame,
    left: f64,
    right: f64,
    y: f64,
) -> Result<f64, Decision> {
    let mut distance = 199.5 - y;
    let x0 = left - 0.3;
    let x1 = right + 0.3;
    let strip = Rect::new(x0, y + 0.08, x1, y + 32.);
    for (i, path) in layers.iter().enumerate() {
        if i == frame.bar || frame.stems.contains(&i) {
            continue;
        }
        if path.bounding_box().intersect(strip).area() <= 0. {
            continue;
        }
        if path.winding(Point::new((x0 + x1) * 0.5, y + 0.1)) != 0 {
            return Err(Decision::Contact);
        }
        for e in edges(path, 0.025) {
            if e.rect.x1 < x0 || e.rect.x0 > x1 || e.rect.y1 < strip.y0 || e.rect.y0 > strip.y1 {
                continue;
            }
            let low = if e.rect.width() < 1e-6 {
                e.rect.y0
            } else {
                let at = |x: f64| {
                    e.a.y + (e.b.y - e.a.y) * ((x - e.a.x) / (e.b.x - e.a.x)).clamp(0., 1.)
                };
                let p = at(x0);
                let q = at(x1);
                if p.max(q) < strip.y0 {
                    continue;
                }
                p.min(q)
            };
            let air = (0.20 * (right - left)).clamp(1.6, 3.2);
            distance = distance.min(low - y - air);
        }
    }
    if distance < 1. {
        Err(Decision::Gap)
    } else {
        Ok(distance)
    }
}

fn replace(
    layers: &[BezPath],
    frame: &Frame,
    side: usize,
    mut height: [f64; 4],
) -> Result<BezPath, Decision> {
    use PathEl::{ClosePath, LineTo, MoveTo};
    let bar = &layers[frame.bar];
    let [MoveTo(p), LineTo(q), LineTo(r), LineTo(s), ClosePath] = bar.elements() else {
        return Err(Decision::Unsupported);
    };
    if (p.y - q.y).abs() > 0.08 || (r.y - s.y).abs() > 0.08 || p.y >= s.y || p.x >= q.x {
        return Err(Decision::Unsupported);
    }
    let y = if side == 0 { s.y } else { r.y };
    let path = &layers[frame.stems[side]];
    let [
        MoveTo(a),
        LineTo(b),
        LineTo(c),
        LineTo(d),
        LineTo(e),
        LineTo(g),
        tail @ ..,
    ] = path.elements()
    else {
        return Err(Decision::Unsupported);
    };
    if a.y >= b.y
        || g.y >= e.y
        || (b.x - e.x) < 2.
        || (c.x - a.x).abs() > 3.
        || (d.x - g.x).abs() > 3.
        || (e.y - y).abs() > 12.
        || (b.y - y).abs() > 12.
        || b.x <= p.x
        || e.x >= q.x
        || (side == 0 && p.x > b.x - 1.)
        || (side == 1 && q.x < e.x + 1.)
    {
        return Err(Decision::NoCut);
    }
    // Keep both sides exactly through the crossbar, shortening the shank
    // if a previous overlap extends past the intended join.
    let anchor = |u: Point, v: Point| u.lerp(v, ((y - 0.08 - u.y) / (v.y - u.y)).clamp(0., 1.));
    let pr = anchor(*a, *b);
    let pl = anchor(*g, *e);
    let span = pr.x - pl.x;
    if !(2.0..=28.).contains(&span) || pr.y <= a.y || pl.y <= g.y {
        return Err(Decision::NoCut);
    }
    let cap = limit(layers, frame, pl.x, pr.x, y)?;
    let high = height.iter().copied().fold(0., f64::max);
    for z in &mut height {
        *z = (*z - (high - cap).max(0.)).max(0.28)
    }
    let mut out = BezPath::new();
    out.move_to(*a);
    out.line_to(pr);
    out.line_to((pr.x, y + height[3]));
    out.curve_to(
        (pr.x - span / 3., y + height[2]),
        (pl.x + span / 3., y + height[1]),
        (pl.x, y + height[0]),
    );
    out.line_to(pl);
    out.line_to(*g);
    out.extend(tail.iter().copied());
    if out.area() * path.area() <= 0. || out.bounding_box().y1 > 200. {
        return Err(Decision::Bounds);
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        MinchoParams,
        optical::{self, Pressure, Treatment},
    };
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    const BOX: &str = "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:2:46:98:154:98$1:2:2:46:168:154:168";
    const BELOW: &str = "1:2:2:35.7:117:164.4:117$1:12:13:49.5:112:49.5:150$1:2:2:48.9:133:157.1:133$1:22:23:151.5:116:151.5:152$1:2:2:42.9:149:157.1:149$1:0:0:18:165.5:184:165.5";

    #[test]
    fn a_shared_bar_only_changes_the_two_verticals() {
        let e = expand_kage(&MemoryGlyphStore::new(), BOX, 12);
        let m = Feet::bundled();
        let p = MinchoParams::default();
        let a = optical::analyze(&e.strokes, &p);
        let base = Pressure::Regular.layers(&a, &p, Treatment::Balanced);
        for h in [Hand::Book, Hand::Wide] {
            let mut layers = base.clone();
            let log = m.apply(&a, &mut layers, h, 0, Mode::Context).unwrap();
            assert_eq!(log.len(), 2);
            for i in 0..layers.len() {
                assert_eq!(layers[i] != base[i], i == 0 || i == 2);
            }
            let heights = m.heights(&frames(&a)[0], h, 0, Mode::Context).unwrap();
            for pair in heights {
                assert_eq!((pair[0] - pair[3]).abs() < 0.01, h == Hand::Wide);
            }
        }
        assert!(
            m.heights(&frames(&a)[0], Hand::Wide, 1, Mode::Context)
                .is_none()
        );
    }

    #[test]
    fn protect_the_following_crossbar_and_reject_unpaired_paths() {
        let e = expand_kage(&MemoryGlyphStore::new(), BELOW, 12);
        let p = MinchoParams::default();
        let a = optical::analyze(&e.strokes, &p);
        let mut base = Pressure::Regular.layers(&a, &p, Treatment::Balanced);
        let m = Feet::bundled();
        let f = &frames(&a)[0];
        let long = replace(&base, f, 0, [20.; 4]).unwrap();
        // The uroko at the far end of the bar is higher than its
        // local upper edge. Sample the actual edge under the left stem.
        let bounds = long.bounding_box();
        let x = bounds.center().x;
        let top = edges(&base[5], 0.01)
            .into_iter()
            .filter(|e| e.rect.x0 < x && e.rect.x1 > x)
            .map(|e| e.a.y + (e.b.y - e.a.y) * (x - e.a.x) / (e.b.x - e.a.x))
            .reduce(f64::min)
            .unwrap();
        assert!(bounds.y1 + 1.5 < top, "{bounds:?}, top {top}");
        base[1] = BezPath::new();
        let old = base.clone();
        let steps = m
            .apply(&a, &mut base, Hand::Book, 0, Mode::Context)
            .unwrap();
        assert!(steps.iter().all(|z| z.decision != Decision::Changed));
        assert_eq!(old, base);
    }

    #[test]
    #[cfg(feature = "raster")]
    fn mixed_pen_keeps_the_stroke_ids_separate() {
        let e = expand_kage(&MemoryGlyphStore::new(), BELOW, 12);
        let p = MinchoParams::default();
        let a = optical::analyze(&e.strokes, &p);
        let pen = crate::finish::Pen::parse(crate::finish::BOOK).unwrap();
        let mut base = Pressure::Regular.layers(&a, &p, Treatment::Balanced);
        let marks = pen
            .apply_with_feet(&a, &mut base, 0, Mode::Context)
            .unwrap();
        assert!(marks.iter().any(|m| m.kind == 0));
        assert_eq!(marks.iter().filter(|m| m.kind >= 4).count(), 2);
        assert!(marks.windows(2).all(|m| m[0].index < m[1].index));
    }

    #[test]
    fn reject_wrong_shape_model() {
        let mut v: serde_json::Value = serde_json::from_slice(include_bytes!("feet.json")).unwrap();
        v["layers"][0]["weight"][0] = serde_json::json!([]);
        assert!(Feet::parse(&serde_json::to_vec(&v).unwrap()).is_err());
    }

    #[test]
    fn binary_feet_matches_json_and_rejects_corrupt_inputs() {
        let bin = include_bytes!(concat!(env!("OUT_DIR"), "/feet.bin"));
        assert!(bin.len() < 18_000, "feet.bin len={}", bin.len());
        let from_json = Feet::parse(include_bytes!("feet.json")).unwrap();
        assert_eq!(from_json.encode_binary(), bin);
        let from_bin = Feet::parse(bin).unwrap();
        assert_eq!(from_bin.encode_binary(), bin);
        assert_eq!(Feet::bundled().encode_binary(), bin);

        assert!(Feet::parse(&bin[..16]).is_err());
        let mut bad_ver = bin.to_vec();
        bad_ver[4] = 99;
        assert!(Feet::parse(&bad_ver).is_err());
        let mut bad_magic = bin.to_vec();
        bad_magic[0] = b'X';
        assert!(Feet::parse(&bad_magic).is_err());
        let mut trailing = bin.to_vec();
        trailing.push(0);
        assert!(Feet::parse(&trailing).is_err());
    }
}

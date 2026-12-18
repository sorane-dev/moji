//! Prediction relative to the surrounding white, for one very specific
//! class of open terminals. Derive the available rectangle from the
//! *actual ink* after weight adjustment. The side of the serif can then
//! move independently of the source endpoint. A joined inner bar cannot
//! enter the predictor, even if its ink looks identical to an open one.
//!
//! Angles, shape, reach and associated widths are learned jointly. No
//! glyph names or reference images are consulted here. Sites and models
//! are expressed in 1000/em; paths are native KAGE (200/em).
use super::{Decision, Mark, Mode, codec::{MAGIC_CROSSBAR, Reader, Writer}, guard::edges};
use crate::{
    AnalyzedStroke,
    aperture::{self, Limit, Passage},
};
use kurbo::{BezPath, PathEl, Point, Rect, Shape};
use moji_kage_format::ExpandedStroke;
use serde::Deserialize;
use std::sync::OnceLock;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonDense {
    weight: Vec<Vec<f64>>,
    bias: Vec<f64>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonStop {
    version: u8,
    center: [f64; 8],
    scale: [f64; 8],
    mean: [f64; 14],
    dev: [f64; 14],
    layers: [JsonDense; 3],
    prior: [[f64; 14]; 3],
}

struct Dense {
    in_dim: usize,
    weight: Vec<f64>,
    bias: Vec<f64>,
}

pub struct Stop {
    version: u8,
    center: [f64; 8],
    scale: [f64; 8],
    mean: [f64; 14],
    dev: [f64; 14],
    layers: [Dense; 3],
    prior: [[f64; 14]; 3],
}

type Prediction = [f64; 14];

fn bounded<'a>(v: impl IntoIterator<Item = &'a f64>) -> bool {
    v.into_iter().all(|x| x.abs() <= 2000.)
}

impl Stop {
    pub fn bundled() -> &'static Self {
        static LOAD: OnceLock<Stop> = OnceLock::new();
        LOAD.get_or_init(|| {
            Self::parse(include_bytes!(concat!(env!("OUT_DIR"), "/crossbar.bin")))
                .expect("validated crossbar pen")
        })
    }
    pub fn parse(bytes: &[u8]) -> Result<Self, String> {
        let pen = if bytes.starts_with(&MAGIC_CROSSBAR) {
            Self::parse_binary(bytes)?
        } else {
            let js: JsonStop = serde_json::from_slice(bytes).map_err(|e| e.to_string())?;
            let mut layers_vec = Vec::with_capacity(3);
            for (l, (input, output)) in js.layers.into_iter().zip([(8, 32), (32, 32), (32, 14)]) {
                if l.weight.len() != output || l.weight.iter().any(|v| v.len() != input) {
                    return Err("invalid open-bar layer".into());
                }
                let mut flat = Vec::with_capacity(output * input);
                for row in l.weight {
                    flat.extend_from_slice(&row);
                }
                layers_vec.push(Dense {
                    in_dim: input,
                    weight: flat,
                    bias: l.bias,
                });
            }
            let layers: [Dense; 3] = layers_vec
                .try_into()
                .map_err(|_| "invalid open-bar layer count".to_string())?;
            Self {
                version: js.version,
                center: js.center,
                scale: js.scale,
                mean: js.mean,
                dev: js.dev,
                layers,
                prior: js.prior,
            }
        };
        if pen.version != 1
            || !bounded(&pen.center)
            || !bounded(&pen.scale)
            || !bounded(&pen.mean)
            || !bounded(&pen.dev)
            || !bounded(pen.prior.iter().flatten())
            || pen.scale.iter().chain(pen.dev.iter()).any(|&s| s < 0.001)
        {
            return Err("invalid open-bar model".into());
        }
        for (layer, (input, output)) in pen.layers.iter().zip([(8, 32), (32, 32), (32, 14)]) {
            if layer.in_dim != input
                || layer.bias.len() != output
                || layer.weight.len() != output * input
                || !bounded(&layer.bias)
                || !bounded(&layer.weight)
            {
                return Err("invalid open-bar layer".into());
            }
        }
        Ok(pen)
    }

    fn parse_binary(bytes: &[u8]) -> Result<Self, String> {
        let mut r = Reader::new(bytes, MAGIC_CROSSBAR)?;
        let version = r.read_u8()?;
        let center = r.read_f64_array::<8>()?;
        let scale = r.read_f64_array::<8>()?;
        let mean = r.read_f64_array::<14>()?;
        let dev = r.read_f64_array::<14>()?;
        let mut prior = [[0_f64; 14]; 3];
        for row in &mut prior {
            *row = r.read_f64_array::<14>()?;
        }
        let mut layers_vec = Vec::with_capacity(3);
        for &(input, output) in &[(8usize, 32usize), (32, 32), (32, 14)] {
            let weight = r.read_f64_vec(output * input)?;
            let bias = r.read_f64_vec(output)?;
            layers_vec.push(Dense {
                in_dim: input,
                weight,
                bias,
            });
        }
        r.finish()?;
        let layers: [Dense; 3] = layers_vec
            .try_into()
            .map_err(|_| "invalid binary open-bar layer count".to_string())?;
        Ok(Self {
            version,
            center,
            scale,
            mean,
            dev,
            layers,
            prior,
        })
    }

    pub fn encode_binary(&self) -> Vec<u8> {
        let mut w = Writer::with_header(MAGIC_CROSSBAR, 16 * 1024);
        w.write_u8(self.version);
        w.write_f64_slice(&self.center);
        w.write_f64_slice(&self.scale);
        w.write_f64_slice(&self.mean);
        w.write_f64_slice(&self.dev);
        for row in &self.prior {
            w.write_f64_slice(row);
        }
        for l in &self.layers {
            w.write_f64_slice(&l.weight);
            w.write_f64_slice(&l.bias);
        }
        w.finish()
    }

    pub fn predict(&self, x: [f64; 8], mode: Mode) -> Option<Prediction> {
        let [w, width, above, below, ink, pu, pd, enc] = x;
        if ![-1., 0., 1., 2.].contains(&w)
            || enc != 1.
            || !bounded(&x)
            || width < 40.
            || [above, below, pu, pd].iter().any(|p| *p <= 1.)
            || !(5.0..=85.0).contains(&ink)
        {
            return None;
        }
        let prior_idx = (w as i32 + 1).clamp(0, 2) as usize;
        let mut pred = self.prior[prior_idx];
        if mode == Mode::Context {
            let mut buf_a = [0_f64; 32];
            let mut buf_b = [0_f64; 32];
            buf_a[..8].copy_from_slice(&x);
            if buf_a[0] == 2.0 {
                buf_a[0] = 1.5;
            }
            for i in [1, 2, 3, 5, 6] {
                buf_a[i] = buf_a[i].ln_1p();
            }
            for i in 0..8 {
                buf_a[i] = (buf_a[i] - self.center[i]) / self.scale[i];
            }
            let mut cur_len = 8usize;
            for (k, layer) in self.layers.iter().enumerate() {
                let out_dim = layer.bias.len();
                debug_assert_eq!(layer.in_dim, cur_len);
                for (ri, (row, b)) in layer
                    .weight
                    .chunks_exact(layer.in_dim)
                    .zip(&layer.bias)
                    .enumerate()
                {
                    let a = row
                        .iter()
                        .zip(&buf_a[..cur_len])
                        .map(|(p, q)| p * q)
                        .sum::<f64>()
                        + b;
                    buf_b[ri] = if k != 2 { a / (1. + (-a).exp()) } else { a };
                }
                buf_a[..out_dim].copy_from_slice(&buf_b[..out_dim]);
                cur_len = out_dim;
            }
            debug_assert_eq!(cur_len, 14);
            for i in 0..14 {
                pred[i] = self.mean[i] + buf_a[i] * self.dev[i];
            }
        }
        if !bounded(&pred) {
            return None;
        }
        // Preserve increasing progress on each side and keep a positive
        // body length. Same constraints in the median control and model.
        let [gap, rise, span, apex, foot, toe, a, _, c, d, e, f, g, h] = pred;
        let gap = gap.clamp(0., (width * 0.52).min(110.));
        let span = span.clamp(8., (width - gap) * 0.985);
        let rise = rise.clamp(1., (above - 0.5).max(1.));
        let apex = apex.clamp(span * 0.18, span * 0.92);
        let foot = foot.max(3.).min(apex * 0.94);
        let toe = toe.clamp(1., ink + rise - 1.);
        let a = a.clamp(0., foot);
        let c = c.clamp(0., a);
        let d = d.clamp(0., toe);
        let e = e.clamp(0., apex);
        let f = f.clamp(toe, rise + ink);
        let g = g.clamp(e, apex);
        let h = h.clamp(f, rise + ink);
        Some([gap, rise, span, apex, foot, toe, a, 0., c, d, e, f, g, h])
    }
}

#[derive(Clone, Copy, Debug, serde::Serialize)]
pub struct Room {
    pub index: usize,
    /// Left upright, right upright, upper bar and lower bar.
    pub bounds: [usize; 4],
    pub cues: [f64; 8],
    /// Left, top, right, bottom of the cavity. All in 1000/em.
    pub white: [f64; 4],
    pub probes: [[f64; 2]; 2],
    pub ink_bottom: f64,
}

#[derive(Debug, serde::Serialize)]
pub struct Trial {
    pub room: Room,
    pub parameters: Prediction,
    pub before: Passage,
    pub after: Passage,
    pub decision: Decision,
}

#[derive(Clone, Copy)]
struct Bar {
    index: usize,
    start: Point,
    end: Point,
}

fn bars(a: &[AnalyzedStroke]) -> Vec<Bar> {
    a.iter()
        .enumerate()
        .filter_map(|(i, s)| {
            let ExpandedStroke::Straight { p1, p2, .. } = s.stroke else {
                return None;
            };
            Some(Bar {
                index: i,
                start: Point::new(p1.x, p1.y),
                end: Point::new(p2.x, p2.y),
            })
        })
        .collect()
}

fn a_bar(s: &AnalyzedStroke) -> bool {
    let ExpandedStroke::Straight {
        head, tail, p1, p2, ..
    } = s.stroke
    else {
        return false;
    };
    head.base == 2 && tail.raw == 0 && (p1.y - p2.y).abs() <= 0.1 && p2.x - p1.x >= 10.
}

fn chamber(bar: &Bar, lines: &[Bar]) -> Option<[usize; 4]> {
    let (x, y, tip) = (bar.start.x, bar.start.y, bar.end.x);
    let posts = || {
        lines.iter().filter(|p| {
            (p.end.x - p.start.x).abs() <= 0.15 && p.start.y < y - 2. && p.end.y > y + 2.
        })
    };
    let l = posts().find(|p| (p.start.x - x).abs() < 0.2)?;
    let r = posts()
        .filter(|p| (-1.0..=32.).contains(&(p.start.x - tip)))
        .min_by(|a, b| a.start.x.total_cmp(&b.start.x))?;
    let rail = || {
        lines.iter().filter(|h| {
            h.index != bar.index
                && (h.end.y - h.start.y).abs() < 0.1
                && h.start.x <= x + 1.
                && h.end.x >= r.start.x - 1.
        })
    };
    let compare = |a: &&Bar, b: &&Bar| a.start.y.total_cmp(&b.start.y);
    let t = rail().filter(|h| h.start.y < y - 2.).max_by(compare)?;
    let b = rail().filter(|h| h.start.y > y + 2.).min_by(compare)?;
    if t.start.y < r.start.y.max(l.start.y) - 2.
        || b.start.y > r.end.y.min(l.end.y) + 2.
        || [t, b]
            .iter()
            .any(|h| (h.start.x - x).abs() >= 1. || (h.end.x - r.start.x).abs() >= 1.)
    {
        return None;
    }
    Some([l.index, r.index, t.index, b.index])
}

/// Range of ink along an axis-aligned cross-section. Avoid measuring a
/// post's head, foot or join when asking where its approaching edge is.
fn strip(path: &BezPath, at: f64, horizontal: bool) -> Option<[f64; 2]> {
    let map = |p: Point| if horizontal { (p.y, p.x) } else { (p.x, p.y) };
    let mut low = f64::INFINITY;
    let mut high = f64::NEG_INFINITY;
    for edge in edges(path, 0.002) {
        let ((x, m), (y, n)) = (map(edge.a), map(edge.b));
        if (at >= x) == (at >= y) {
            continue;
        }
        let s = m + (n - m) * ((at - x) / (y - x));
        low = low.min(s);
        high = high.max(s);
    }
    (low < high).then_some([low, high])
}

fn examine(bar: Bar, bounds: [usize; 4], layers: &[BezPath], weight: i8) -> Option<Room> {
    let i = bar.index;
    use PathEl::*;
    let [
        MoveTo(st),
        LineTo(_),
        QuadTo(_, _),
        QuadTo(_, _),
        LineTo(_),
        LineTo(last),
        ClosePath,
    ] = layers[i].elements()
    else {
        return None;
    };
    if (last.x - st.x).abs() > 0.1 || last.y <= st.y {
        return None;
    }
    let [lo, hi, roof, base] = bounds;
    let h = 0.5 * (st.y + last.y);
    let l = strip(&layers[lo], h, true)?[1];
    let r = strip(&layers[hi], h, true)?[0];
    let at = l + 0.46 * (r - l);
    let t = strip(&layers[roof], at, false)?[1];
    let b = strip(&layers[base], at, false)?[0];
    let width = r - l;
    let above = st.y - t;
    let below = b - last.y;
    if width < 9. || above <= 1. || below <= 1. || st.x > l || last.x > l {
        return None;
    }
    // Do not reinterpret complex interiors. An unrelated path running
    // through the room can represent another required connection.
    let rect = Rect::new(l + 0.2, t + 0.2, r - 0.2, b - 0.2);
    if layers.iter().enumerate().any(|(j, q)| {
        j != i
            && !bounds.contains(&j)
            && q.bounding_box().intersect(rect).area() > 0.
            && (q.winding(rect.center()) != 0
                || edges(q, 0.01).iter().any(|e| {
                    e.rect.x0 < rect.x1
                        && e.rect.x1 > rect.x0
                        && e.rect.y0 < rect.y1
                        && e.rect.y1 > rect.y0
                }))
    }) {
        return None;
    }
    let x = (l + width * 0.21) * 5.;
    Some(Room {
        index: i,
        bounds,
        cues: [
            weight as f64,
            width * 5.,
            above * 5.,
            below * 5.,
            (last.y - st.y) * 5.,
            (h - t) * 5.,
            (b - h) * 5.,
            1.,
        ],
        white: [l * 5., t * 5., r * 5., b * 5.],
        probes: [[x, (t + st.y) * 2.5], [x, (b + last.y) * 2.5]],
        ink_bottom: last.y * 5.,
    })
}

pub fn rooms(a: &[AnalyzedStroke], layers: &[BezPath], weight: i8) -> Vec<Room> {
    if a.len() != layers.len() || !a.iter().any(a_bar) {
        return vec![];
    }
    let all = bars(a);
    all.iter()
        .filter(|bar| a_bar(&a[bar.index]))
        .filter_map(|bar| examine(*bar, chamber(bar, &all)?, layers, weight))
        .collect()
}

impl Room {
    fn draw(&self, current: &BezPath, params: Prediction) -> Option<BezPath> {
        let PathEl::MoveTo(st) = *current.elements().first()? else {
            return None;
        };
        let PathEl::LineTo(last) = *current.elements().iter().rev().nth(1)? else {
            return None;
        };
        let [gap, rise, span, apex, foot, toe, p, q, r, s, t, u, v, w] = params;
        let tip = self.white[2] - gap;
        let thickness = self.cues[4];
        let place = |back: f64, height: f64| {
            Point::new((tip - back) * 0.2, (self.ink_bottom - height) * 0.2)
        };
        let root = place(span, thickness);
        if root.x <= st.x || gap <= 0. || place(foot, 0.).x <= last.x {
            return None;
        }
        let mut z = BezPath::new();
        z.move_to(st);
        z.line_to(root);
        z.line_to(place(apex, thickness + rise));
        z.curve_to(place(v, w), place(t, u), place(0., toe));
        z.curve_to(place(r, s), place(p, q), place(foot, 0.));
        z.line_to(last);
        z.close_path();
        (z.is_finite() && z.area() * current.area() > 0.).then_some(z)
    }

    fn check(&self, layers: &[BezPath], probe: &BezPath) -> Option<Passage> {
        let point = |[x, y]: [f64; 2]| Point::new(x * 0.2, y * 0.2);
        let [p, q] = self.probes.map(point);
        let indices = [
            self.bounds[0],
            self.bounds[1],
            self.bounds[2],
            self.bounds[3],
            self.index,
        ];
        let paths = [
            layers[indices[0]].clone(),
            layers[indices[1]].clone(),
            layers[indices[2]].clone(),
            layers[indices[3]].clone(),
            probe.clone(),
        ];
        let mut report = aperture::measure(&paths, p, Some(q), 0.0006, 200.).ok()?;
        report.diameter *= 5.;
        report.witness = report.witness.map(|pair| pair.map(|xy| xy.map(|t| t * 5.)));
        report.layers = report.layers.map(|pair| pair.map(|j| indices[j]));
        Some(report)
    }
}

impl Stop {
    /// Form the complete trial and measure it *before* changing any layer.
    /// Reject a retreat that shortens the existing passage. Avoid attributing
    /// width to the tip when the probe itself is the limiting factor.
    pub fn propose(&self, room: Room, layers: &[BezPath], mode: Mode) -> Option<(Trial, BezPath)> {
        if room
            .bounds
            .iter()
            .chain([&room.index])
            .any(|&i| i >= layers.len())
        {
            return None;
        }
        let params = self.predict(room.cues, mode)?;
        let source = &layers[room.index];
        let dest = room.draw(source, params)?;
        let before = room.check(layers, source)?;
        let after = room.check(layers, &dest)?;
        let decision = if !matches!(before.limit, Limit::Neck | Limit::Separated)
            || after.limit != Limit::Neck
        {
            Decision::Paper
        } else if after.diameter <= before.diameter + 0.02 {
            Decision::Gap
        } else {
            Decision::Changed
        };
        Some((
            Trial {
                room,
                parameters: params,
                before,
                after,
                decision,
            },
            dest,
        ))
    }

    /// Opt-in experiment. Does not touch the glyph store, connected
    /// horizontals, the left join or the surrounding upright strokes.
    pub fn apply(
        &self,
        a: &[AnalyzedStroke],
        layers: &mut [BezPath],
        weight: i8,
        mode: Mode,
    ) -> Vec<Mark> {
        let mut marks = vec![];
        for room in rooms(a, layers, weight) {
            let decision = if let Some((trial, change)) = self.propose(room, layers, mode) {
                if trial.decision == Decision::Changed {
                    layers[room.index] = change;
                }
                trial.decision
            } else {
                Decision::Unsupported
            };
            marks.push(Mark {
                index: room.index,
                kind: 0,
                decision,
                retries: 0,
            });
        }
        marks
    }

    pub fn apply_synced(
        &self,
        a: &[AnalyzedStroke],
        masters: &mut [Vec<BezPath>],
        weights: &[i8],
        default_idx: usize,
        mode: Mode,
    ) -> Vec<Mark> {
        let m_count = masters.len();
        if m_count == 0
            || weights.len() != m_count
            || default_idx >= m_count
            || masters.iter().any(|l| l.len() != a.len())
            || !a.iter().any(a_bar)
        {
            return vec![];
        }
        let all = bars(a);
        let mut marks = Vec::new();
        for bar in &all {
            if !a_bar(&a[bar.index]) {
                continue;
            }
            let Some(bounds) = chamber(bar, &all) else {
                continue;
            };
            if examine(*bar, bounds, &masters[default_idx], weights[default_idx]).is_none() {
                continue;
            }
            let mut proposals: Vec<BezPath> = Vec::with_capacity(m_count);
            let mut fail_decision: Option<Decision> = None;
            for (layers, &w) in masters.iter().zip(weights) {
                let Some(room) = examine(*bar, bounds, layers, w) else {
                    fail_decision = Some(Decision::Unsupported);
                    break;
                };
                let Some((trial, change)) = self.propose(room, layers, mode) else {
                    fail_decision = Some(Decision::Unsupported);
                    break;
                };
                if trial.decision != Decision::Changed {
                    fail_decision = Some(trial.decision);
                    break;
                }
                proposals.push(change);
            }
            let decision = if let Some(d) = fail_decision {
                d
            } else {
                let ref_path = &proposals[default_idx];
                if proposals
                    .iter()
                    .all(|p| crate::variable::paths_are_compatible(ref_path, p))
                {
                    for (layers, change) in masters.iter_mut().zip(proposals) {
                        layers[bar.index] = change;
                    }
                    Decision::Changed
                } else {
                    Decision::Fold
                }
            };
            marks.push(Mark {
                index: bar.index,
                kind: 0,
                decision,
                retries: 0,
            });
        }
        marks
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        MinchoParams,
        optical::{self, Pressure, Treatment},
    };
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    const PREFIX: &str = "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$";
    const SUFFIX: &str = "$1:2:2:46:168:154:168";
    fn replay(s: &str, change: bool, seen: bool) {
        let src = expand_kage(&MemoryGlyphStore::new(), s, 12);
        let p = MinchoParams::default();
        let a = optical::analyze(&src.strokes, &p);
        let pen = optical::Pen::parse(optical::WEIGHTS).unwrap();
        for w in [
            Pressure::Regular,
            Pressure::Light(&pen),
            Pressure::Medium(&pen),
        ] {
            let old = w.layers(&a, &p, Treatment::Balanced);
            let mut actual = old.clone();
            let num = w.coordinate();
            let positions = rooms(&a, &old, num);
            assert_eq!(!positions.is_empty(), seen);
            let results = Stop::bundled().apply(&a, &mut actual, num, Mode::Context);
            assert_eq!(results.len(), positions.len());
            if change {
                let (trial, z) = Stop::bundled()
                    .propose(positions[0], &old, Mode::Context)
                    .unwrap();
                assert_eq!(trial.decision, Decision::Changed, "{trial:?}");
                assert_eq!(z, actual[3]);
                assert!(trial.after.diameter > trial.before.diameter + 0.02);
                assert_eq!(trial.after.limit, Limit::Neck);
                assert!(trial.after.layers.unwrap().contains(&3));
            }
            for (i, (left, right)) in old.iter().zip(&actual).enumerate() {
                assert_eq!(left != right, change && i == 3);
            }
        }
    }

    #[test]
    fn declared_terminal_overrides_nearness() {
        replay(&format!("{PREFIX}1:2:2:46:98:154:98{SUFFIX}"), false, false);
        replay(&format!("{PREFIX}1:2:0:46:98:150:98{SUFFIX}"), true, true);
        replay(&format!("{PREFIX}1:2:0:46:98:115:98{SUFFIX}"), false, false);
        replay(
            &format!("{PREFIX}1:2:0:46:98:150:98{SUFFIX}$1:0:0:103:54:103:144"),
            false,
            false,
        );
    }

    #[test]
    fn keep_generous_space() {
        replay(&format!("{PREFIX}1:2:0:46:98:125:98{SUFFIX}"), false, true);
    }

    #[test]
    fn output_matches_training_geometry() {
        let x = [0., 331.80, 57.52, 57.52, 27.296, 71.17, 71.24, 1.];
        let v = Stop::bundled().predict(x, Mode::Context).unwrap();
        let reference = [34.67, 39.49, 94.12, 61.39, 24.37, 15.53];
        for (p, q) in v.iter().zip(reference) {
            assert!((p - q).abs() < 0.01, "{v:?}");
        }
        let prior = Stop::bundled().predict(x, Mode::Fixed).unwrap();
        assert_eq!(prior[0], 16.5);
        assert!(Stop::bundled().predict([0.; 8], Mode::Context).is_none());
    }

    #[test]
    fn compressed_approach_uses_the_remaining_paper() {
        let src = expand_kage(
            &MemoryGlyphStore::new(),
            "1:12:13:92:71:92:105$1:2:2:92:71:168:71$1:22:23:168:71:168:105$1:2:0:92:88:161:88$1:2:2:92:105:168:105",
            12,
        );
        let p = MinchoParams::default();
        let a = optical::analyze(&src.strokes, &p);
        let old = Pressure::Regular.layers(&a, &p, Treatment::Balanced);
        let sample = rooms(&a, &old, 0);
        assert_eq!(sample.len(), 1);
        let room = sample[0];
        assert_eq!(room.index, 3);
        assert!(room.white[2] - room.white[0] > 300.);
        let pen = Stop::bundled();
        let (trial, path) = pen.propose(room, &old, Mode::Context).unwrap();
        assert_eq!(trial.decision, Decision::Changed);
        assert!(trial.after.diameter > trial.before.diameter);
        // The stem joint and the back of the bar are anchored even if the
        // rightmost point and both cubic arcs have to move.
        assert_eq!(old[3].elements().first(), path.elements().first());
        assert_eq!(
            old[3].elements().iter().rev().nth(1),
            path.elements().iter().rev().nth(1)
        );
        assert_eq!(
            path.elements()
                .iter()
                .filter(|e| matches!(e, PathEl::CurveTo(..)))
                .count(),
            2
        );
        assert!(pen.propose(room, &old[..4], Mode::Context).is_none());
        assert!(rooms(&a, &old[..4], 0).is_empty());
        let mut other = room;
        other.cues[0] = 0.1;
        assert!(pen.propose(other, &old, Mode::Context).is_none());
        other = room;
        other.cues[1] = f64::NAN;
        assert!(pen.propose(other, &old, Mode::Context).is_none());
    }

    #[test]
    fn reject_other_versions() {
        let src = include_str!("crossbar.json").replace("\"version\":1", "\"version\":2");
        assert!(Stop::parse(src.as_bytes()).is_err());
    }

    #[test]
    fn binary_crossbar_matches_json_and_rejects_corrupt_inputs() {
        let bin = include_bytes!(concat!(env!("OUT_DIR"), "/crossbar.bin"));
        assert!(bin.len() < 17_000, "crossbar.bin len={}", bin.len());
        let from_json = Stop::parse(include_bytes!("crossbar.json")).unwrap();
        assert_eq!(from_json.encode_binary(), bin);
        let from_bin = Stop::parse(bin).unwrap();
        assert_eq!(from_bin.encode_binary(), bin);
        assert_eq!(Stop::bundled().encode_binary(), bin);

        let x = [0., 331.80, 57.52, 57.52, 27.296, 71.17, 71.24, 1.];
        assert_eq!(
            from_json.predict(x, Mode::Context),
            from_bin.predict(x, Mode::Context)
        );

        assert!(Stop::parse(&bin[..16]).is_err());
        let mut bad_ver = bin.to_vec();
        bad_ver[4] = 99;
        assert!(Stop::parse(&bad_ver).is_err());
        let mut bad_magic = bin.to_vec();
        bad_magic[0] = b'X';
        assert!(Stop::parse(&bad_magic).is_err());
        let mut trailing = bin.to_vec();
        trailing.push(0);
        assert!(Stop::parse(&trailing).is_err());
    }
}

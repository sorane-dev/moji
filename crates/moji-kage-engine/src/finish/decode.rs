//! Local contour prediction. The emitted object is a set of Bézier
//! segments in the stroke frame, never a raster or a KAGE parameter.
use super::codec::{MAGIC_PEN, Reader, Writer};
use super::cut::Cut;
use kurbo::{BezPath, Point, Vec2};
use serde::Deserialize;

/// Context and a matched ablation that retains the weight-dependent
/// median geometry but uses no neighbourhood features.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Mode {
    Context,
    Fixed,
}

#[derive(Deserialize)]
struct JsonLayer {
    weight: Vec<Vec<f32>>,
    bias: Vec<f32>,
}

#[derive(Deserialize)]
struct JsonHead {
    knots: usize,
    runs: [bool; 2],
    offset: Vec<f32>,
    scale: Vec<f32>,
    center: Vec<f32>,
    std: Vec<f32>,
    lo: Vec<f32>,
    hi: Vec<f32>,
    fixed: [Vec<f32>; 3],
    layers: [JsonLayer; 3],
}

#[derive(Deserialize)]
struct JsonPen {
    version: u32,
    style: String,
    heads: [JsonHead; 5],
}

struct Layer {
    in_dim: usize,
    weight: Vec<f32>,
    bias: Vec<f32>,
}

struct Head {
    knots: usize,
    runs: [bool; 2],
    offset: Vec<f32>,
    scale: Vec<f32>,
    center: Vec<f32>,
    std: Vec<f32>,
    lo: Vec<f32>,
    hi: Vec<f32>,
    fixed: [Vec<f32>; 3],
    layers: [Layer; 3],
}

pub struct Pen {
    version: u32,
    style: String,
    heads: [Head; 5],
    lift: Option<super::release::Release>,
}

fn valid(v: &[f32], n: usize) -> bool {
    v.len() == n && v.iter().all(|a| a.is_finite() && a.abs() < 1e7)
}

impl Head {
    fn from_json(j: JsonHead) -> Result<Self, String> {
        if !(2..=4).contains(&j.knots) {
            return Err("invalid head knots".into());
        }
        let len = 18 * (j.knots + 1);
        let sizes = [53, 64, 48, len];
        let mut layers_vec = Vec::with_capacity(3);
        for (i, jl) in j.layers.into_iter().enumerate() {
            let in_dim = sizes[i];
            let out_dim = sizes[i + 1];
            if jl.weight.len() != out_dim || jl.weight.iter().any(|r| r.len() != in_dim) {
                return Err("invalid terminal head layer shape".into());
            }
            let mut flat = Vec::with_capacity(out_dim * in_dim);
            for row in jl.weight {
                flat.extend_from_slice(&row);
            }
            layers_vec.push(Layer {
                in_dim,
                weight: flat,
                bias: jl.bias,
            });
        }
        let layers: [Layer; 3] = layers_vec.try_into().map_err(|_| "layer count mismatch")?;
        Ok(Self {
            knots: j.knots,
            runs: j.runs,
            offset: j.offset,
            scale: j.scale,
            center: j.center,
            std: j.std,
            lo: j.lo,
            hi: j.hi,
            fixed: j.fixed,
            layers,
        })
    }

    fn valid(&self) -> bool {
        if !(2..=4).contains(&self.knots) {
            return false;
        }
        let length = 18 * (self.knots + 1);
        let sizes = [53, 64, 48, length];
        valid(&self.offset, sizes[0])
            && valid(&self.scale, sizes[0])
            && self.scale.iter().all(|v| *v > 0.)
            && [&self.center, &self.std, &self.lo, &self.hi]
                .into_iter()
                .chain(self.fixed.iter())
                .all(|row| valid(row, length))
            && self.lo.iter().zip(&self.hi).all(|(a, b)| a <= b)
            && self.std.iter().all(|v| *v > 0.)
            && self.layers.iter().enumerate().all(|(i, l)| {
                l.in_dim == sizes[i]
                    && valid(&l.bias, sizes[i + 1])
                    && valid(&l.weight, sizes[i] * sizes[i + 1])
            })
    }

    fn eval(&self, feat: &[f32], mode: Mode) -> Option<Vec<f32>> {
        if !valid(feat, 53) || ![-1., 0., 1., 2.].contains(&feat[0]) {
            return None;
        }
        if mode == Mode::Fixed {
            let idx = (feat[0] as i32 + 1).clamp(0, 2) as usize;
            return Some(self.fixed[idx].clone());
        }
        let out_len = self.center.len();
        let mut buf_a = [0_f32; 96];
        let mut buf_b = [0_f32; 96];
        for (i, &v) in feat.iter().enumerate() {
            let val = if i == 0 && v == 2.0 { 1.5 } else { v };
            buf_a[i] = ((val - self.offset[i]) / self.scale[i]).clamp(-4., 4.);
        }
        let mut cur_len = 53usize;
        for (i, m) in self.layers.iter().enumerate() {
            let out_dim = m.bias.len();
            debug_assert_eq!(m.in_dim, cur_len);
            for (ri, (row, &b)) in m
                .weight
                .chunks_exact(m.in_dim)
                .zip(&m.bias)
                .enumerate()
            {
                let t = b + row
                    .iter()
                    .zip(&buf_a[..cur_len])
                    .map(|(w, x)| w * x)
                    .sum::<f32>();
                buf_b[ri] = if i == 2 { t } else { t / (1. + (-t).exp()) };
            }
            buf_a[..out_dim].copy_from_slice(&buf_b[..out_dim]);
            cur_len = out_dim;
        }
        debug_assert_eq!(cur_len, out_len);
        let mut out = Vec::with_capacity(out_len);
        for i in 0..out_len {
            let t = (self.center[i] + self.std[i] * buf_a[i]).clamp(self.lo[i], self.hi[i]);
            if !t.is_finite() || t.abs() >= 1e7 {
                return None;
            }
            out.push(t);
        }
        Some(out)
    }
}

impl Pen {
    #[cfg(feature = "ink-models")]
    pub fn bundled_book() -> &'static Self {
        static BOOK_PEN: std::sync::OnceLock<Pen> = std::sync::OnceLock::new();
        BOOK_PEN.get_or_init(|| Self::parse(super::BOOK).expect("validated bundled book pen"))
    }

    #[cfg(feature = "ink-models")]
    pub fn bundled_wide() -> &'static Self {
        static WIDE_PEN: std::sync::OnceLock<Pen> = std::sync::OnceLock::new();
        WIDE_PEN.get_or_init(|| Self::parse(super::WIDE).expect("validated bundled wide pen"))
    }

    pub fn parse(data: &[u8]) -> Result<Self, String> {
        let pen = if data.starts_with(&MAGIC_PEN) {
            Self::parse_binary(data)?
        } else {
            let jp: JsonPen = serde_json::from_slice(data).map_err(|e| e.to_string())?;
            let mut heads_vec = Vec::with_capacity(5);
            for jh in jp.heads {
                heads_vec.push(Head::from_json(jh)?);
            }
            let heads: [Head; 5] = heads_vec
                .try_into()
                .map_err(|_| "invalid terminal head count".to_string())?;
            Self {
                version: jp.version,
                style: jp.style,
                heads,
                lift: None,
            }
        };
        if pen.version != 3
            || !matches!(pen.style.as_str(), "book" | "wide")
            || !pen.heads.iter().all(Head::valid)
        {
            return Err("invalid terminal head".into());
        }
        Ok(pen)
    }

    fn parse_binary(data: &[u8]) -> Result<Self, String> {
        let mut r = Reader::new(data, MAGIC_PEN)?;
        let version = r.read_u32()?;
        let style_code = r.read_u8()?;
        let style = match style_code {
            0 => "book".to_string(),
            1 => "wide".to_string(),
            _ => return Err("unknown binary terminal pen style".into()),
        };
        let head_count = r.read_u8()?;
        if head_count != 5 {
            return Err("invalid binary terminal head count".into());
        }
        let mut heads_vec = Vec::with_capacity(5);
        for _ in 0..5 {
            let knots = usize::from(r.read_u8()?);
            if !(2..=4).contains(&knots) {
                return Err("invalid binary terminal knots".into());
            }
            let runs_mask = r.read_u8()?;
            let runs = [(runs_mask & 1) != 0, (runs_mask & 2) != 0];
            let len = 18 * (knots + 1);
            let offset = r.read_f32_vec(53)?;
            let scale = r.read_f32_vec(53)?;
            let center = r.read_f32_vec(len)?;
            let std = r.read_f32_vec(len)?;
            let lo = r.read_f32_vec(len)?;
            let hi = r.read_f32_vec(len)?;
            let fixed = [
                r.read_f32_vec(len)?,
                r.read_f32_vec(len)?,
                r.read_f32_vec(len)?,
            ];
            let dims = [(53usize, 64usize), (64, 48), (48, len)];
            let mut layers_vec = Vec::with_capacity(3);
            for (in_dim, out_dim) in dims {
                let weight = r.read_f32_vec(in_dim * out_dim)?;
                let bias = r.read_f32_vec(out_dim)?;
                layers_vec.push(Layer {
                    in_dim,
                    weight,
                    bias,
                });
            }
            let layers: [Layer; 3] = layers_vec
                .try_into()
                .map_err(|_| "layer conversion failed".to_string())?;
            heads_vec.push(Head {
                knots,
                runs,
                offset,
                scale,
                center,
                std,
                lo,
                hi,
                fixed,
                layers,
            });
        }
        r.finish()?;
        let heads: [Head; 5] = heads_vec
            .try_into()
            .map_err(|_| "head conversion failed".to_string())?;
        Ok(Self {
            version,
            style,
            heads,
            lift: None,
        })
    }

    pub fn encode_binary(&self) -> Vec<u8> {
        let mut w = Writer::with_header(MAGIC_PEN, 220 * 1024);
        w.write_u32(self.version);
        let style_code = match self.style.as_str() {
            "book" => 0_u8,
            "wide" => 1_u8,
            other => panic!("unsupported pen style for binary encoding: {other}"),
        };
        w.write_u8(style_code);
        w.write_u8(self.heads.len() as u8);
        for h in &self.heads {
            w.write_u8(h.knots as u8);
            w.write_u8(u8::from(h.runs[0]) | (u8::from(h.runs[1]) << 1));
            w.write_f32_slice(&h.offset);
            w.write_f32_slice(&h.scale);
            w.write_f32_slice(&h.center);
            w.write_f32_slice(&h.std);
            w.write_f32_slice(&h.lo);
            w.write_f32_slice(&h.hi);
            for row in &h.fixed {
                w.write_f32_slice(row);
            }
            for layer in &h.layers {
                w.write_f32_slice(&layer.weight);
                w.write_f32_slice(&layer.bias);
            }
        }
        w.finish()
    }

    /// Try the learned two-sided lift in the Book pen only. The reference
    /// rendering, the fixed control and all other stroke roles are unchanged.
    pub fn with_release(mut self, raw: &[u8]) -> Result<Self, String> {
        if self.style() != "book" {
            return Err("release requires Book".to_string());
        }
        self.lift = Some(super::release::Release::read(raw)?);
        Ok(self)
    }
    pub fn style(&self) -> &str {
        &self.style
    }
    fn select(&self, k: usize, x: &[f32]) -> Option<&Head> {
        if k >= 4 || x.len() != 53 {
            return None;
        }
        self.heads
            .get(if k == 3 && x[5].abs().max(x[6].abs()) > 0.035 {
                4
            } else {
                k
            })
    }
    pub fn predict(&self, k: usize, feat: &[f32], mode: Mode) -> Option<Vec<f32>> {
        self.select(k, feat)?.eval(feat, mode)
    }
    pub fn path(&self, cut: &Cut, feat: &[f32], mode: Mode) -> Option<BezPath> {
        self.bounded(cut, feat, mode, 1.)
    }
    pub(super) fn bounded(
        &self,
        cut: &Cut,
        feat: &[f32],
        mode: Mode,
        room: f64,
    ) -> Option<BezPath> {
        if cut.kind == 1
            && mode == Mode::Context
            && let Some(model) = &self.lift
        {
            return model.render(cut, feat);
        }
        let h = self.select(cut.kind, feat)?;
        let raw = h.eval(feat, mode)?;
        let n = h.knots;
        let (start, end) = cut.points();
        let mut seam = [start, end];
        let dir = cut.dir;
        let slope = dir.map(|v| v.y / v.x);
        let mean = (slope[0] + slope[1]) * 0.5;
        let mut out = BezPath::new();
        out.move_to(start);
        for j in 0..2 {
            if h.runs[j] {
                let d = cut.depth - raw[2 * n + j] as f64;
                if d <= 2. || d >= cut.depth {
                    return None;
                }
                seam[j] += dir[j] * (d / dir[j].x);
            }
        }
        if h.runs[0] {
            out.line_to(seam[0])
        }
        let mut knots = vec![seam[0]];
        for (j, q) in raw[..2 * n].as_chunks::<2>().0.iter().enumerate() {
            // If the full extension fails a collision check, an alternative
            // may shorten the shoulder of the serif or the reach of the hook.
            let horizontal = if cut.kind == 0 && j + 2 >= n {
                room
            } else {
                1.
            };
            let x = cut.depth + horizontal * q[0] as f64;
            if x <= 3. || x > cut.depth + 2. {
                return None;
            }
            let mut y = q[1] as f64 + mean * x;
            if cut.kind == 1 {
                y = (if j == 0 { feat[8] as f64 } else { knots[j].y }) + q[1] as f64;
            }
            // A ruled edge must meet its old continuation exactly even
            // if the desired pen width differs from that of this stroke.
            if cut.kind == 0 {
                if j == 0 && !h.runs[0] {
                    y = start.y + slope[0] * x
                }
                if j + 1 == n && !h.runs[1] {
                    y = end.y + slope[1] * x
                }
            }
            if cut.kind == 0 && j + 2 == n {
                let edge = end.y + slope[1] * x;
                y = edge + (y - edge) * room;
            }
            if cut.kind == 3 {
                let edge = start.y + mean * x;
                y = edge + (y - edge) * room;
            }
            knots.push(Point::new(x, y));
        }
        knots.push(seam[1]);
        for (j, row) in raw[2 * n + 2..].as_chunks::<16>().0.iter().enumerate() {
            append(
                &mut out,
                knots[j],
                knots[j + 1],
                row,
                (j == 0).then_some(dir[0]),
                (j == n).then_some(-dir[1]),
            )?;
        }
        if h.runs[1] {
            out.line_to(end)
        }
        out.is_finite().then_some(out)
    }

    #[cfg(feature = "ink-models")]
    pub(super) fn bounded_synced(
        &self,
        cuts: &[Cut],
        feats: &[Vec<f32>],
        default_idx: usize,
        mode: Mode,
        room: f64,
    ) -> Option<Vec<BezPath>> {
        let m_count = cuts.len();
        if m_count == 0 || feats.len() != m_count || default_idx >= m_count {
            return None;
        }
        let ref_cut = &cuts[default_idx];
        if ref_cut.kind == 1
            && mode == Mode::Context
            && let Some(model) = &self.lift
        {
            let mut outs = Vec::with_capacity(m_count);
            for (cut, feat) in cuts.iter().zip(feats) {
                outs.push(model.render(cut, feat)?);
            }
            let ref_out = &outs[default_idx];
            if outs
                .iter()
                .all(|o| o.is_finite() && crate::variable::paths_are_compatible(ref_out, o))
            {
                return Some(outs);
            }
            return None;
        }
        let h = self.select(ref_cut.kind, &feats[default_idx])?;
        let n = h.knots;
        let mut raws = Vec::with_capacity(m_count);
        let mut knots_all = Vec::with_capacity(m_count);
        let mut outs = Vec::with_capacity(m_count);
        let mut dirs_all = Vec::with_capacity(m_count);
        let mut ends_all = Vec::with_capacity(m_count);
        for (cut, feat) in cuts.iter().zip(feats) {
            if cut.kind != ref_cut.kind {
                return None;
            }
            let raw = h.eval(feat, mode)?;
            let (start, end) = cut.points();
            let mut seam = [start, end];
            let dir = cut.dir;
            let slope = dir.map(|v| v.y / v.x);
            let mean = (slope[0] + slope[1]) * 0.5;
            let mut out = BezPath::new();
            out.move_to(start);
            for j in 0..2 {
                if h.runs[j] {
                    let d = cut.depth - raw[2 * n + j] as f64;
                    if d <= 2. || d >= cut.depth {
                        return None;
                    }
                    seam[j] += dir[j] * (d / dir[j].x);
                }
            }
            if h.runs[0] {
                out.line_to(seam[0]);
            }
            let mut knots = Vec::with_capacity(n + 2);
            knots.push(seam[0]);
            for (j, q) in raw[..2 * n].as_chunks::<2>().0.iter().enumerate() {
                let horizontal = if cut.kind == 0 && j + 2 >= n {
                    room
                } else {
                    1.
                };
                let x = cut.depth + horizontal * q[0] as f64;
                if x <= 3. || x > cut.depth + 2. {
                    return None;
                }
                let mut y = q[1] as f64 + mean * x;
                if cut.kind == 1 {
                    y = (if j == 0 { feat[8] as f64 } else { knots[j].y }) + q[1] as f64;
                }
                if cut.kind == 0 {
                    if j == 0 && !h.runs[0] {
                        y = start.y + slope[0] * x;
                    }
                    if j + 1 == n && !h.runs[1] {
                        y = end.y + slope[1] * x;
                    }
                }
                if cut.kind == 0 && j + 2 == n {
                    let edge = end.y + slope[1] * x;
                    y = edge + (y - edge) * room;
                }
                if cut.kind == 3 {
                    let edge = start.y + mean * x;
                    y = edge + (y - edge) * room;
                }
                knots.push(Point::new(x, y));
            }
            knots.push(seam[1]);
            raws.push(raw);
            knots_all.push(knots);
            outs.push(out);
            dirs_all.push(dir);
            ends_all.push(end);
        }

        let chunks_len = n + 1;
        for j in 0..chunks_len {
            let offset = 2 * n + 2 + j * 16;
            let rows: Vec<&[f32]> = raws.iter().map(|r| &r[offset..offset + 16]).collect();
            let ps_pairs: Vec<(Point, Point)> =
                knots_all.iter().map(|k| (k[j], k[j + 1])).collect();
            let firsts: Vec<Option<Vec2>> = dirs_all
                .iter()
                .map(|d| (j == 0).then_some(d[0]))
                .collect();
            let lasts: Vec<Option<Vec2>> = dirs_all
                .iter()
                .map(|d| (j == n).then_some(-d[1]))
                .collect();
            append_synced(&mut outs, &ps_pairs, &rows, &firsts, &lasts)?;
        }

        if h.runs[1] {
            for (out, &end) in outs.iter_mut().zip(&ends_all) {
                out.line_to(end);
            }
        }
        let ref_out = &outs[default_idx];
        if outs
            .iter()
            .all(|o| o.is_finite() && crate::variable::paths_are_compatible(ref_out, o))
        {
            Some(outs)
        } else {
            None
        }
    }
}

#[cfg(feature = "ink-models")]
fn append_synced(
    outs: &mut [BezPath],
    ends: &[(Point, Point)],
    rows: &[&[f32]],
    firsts: &[Option<Vec2>],
    lasts: &[Option<Vec2>],
) -> Option<()> {
    let m_count = outs.len();
    let mut all_ps = Vec::with_capacity(m_count);
    let mut all_ts = Vec::with_capacity(m_count);
    let mut all_collinear = true;

    for m in 0..m_count {
        let (p, q) = ends[m];
        let row = rows[m];
        let axis = q - p;
        let length = axis.hypot();
        if length < 1.0 {
            return None;
        }
        let side = Vec2::new(-axis.y, axis.x);
        let delta = |i: usize| axis * (row[i] as f64) + side * (row[i + 1] as f64);
        let ps = [p, p + delta(0), p + delta(2), p + delta(4), q];
        let mut ts = [6, 8, 10, 12, 14].map(|i| delta(i).normalize());
        if let Some(v) = firsts[m] {
            ts[0] = v;
        }
        if let Some(v) = lasts[m] {
            ts[4] = v;
        }
        if !ts.iter().all(|v| v.is_finite()) {
            return None;
        }
        if !(ts
            .iter()
            .all(|v| v.dot(axis) > 0. && v.dot(side).abs() < 0.0001 * length)
            && [1, 3, 5].iter().all(|&j| row[j].abs() < 1e-5))
        {
            all_collinear = false;
        }
        all_ps.push(ps);
        all_ts.push(ts);
    }

    if all_collinear {
        for (out, &(_, q)) in outs.iter_mut().zip(ends) {
            out.line_to(q);
        }
        return Some(());
    }

    let ps_refs: Vec<&[Point]> = all_ps.iter().map(|p| p.as_slice()).collect();
    let ts_refs: Vec<&[Vec2]> = all_ts.iter().map(|t| t.as_slice()).collect();
    span_synced(outs, &ps_refs, &ts_refs)
}

#[cfg(feature = "ink-models")]
fn span_synced(outs: &mut [BezPath], ps: &[&[Point]], ts: &[&[Vec2]]) -> Option<()> {
    let count = ps[0].len();
    if count > 2 {
        let mut single_fits = Vec::with_capacity(ps.len());
        let mut all_fit = true;
        for (&p_m, &t_m) in ps.iter().zip(ts) {
            if let Some(pair) = handles(p_m, t_m) {
                single_fits.push(pair);
            } else {
                all_fit = false;
                break;
            }
        }
        if all_fit {
            for ((out, &p_m), (a, b)) in outs.iter_mut().zip(ps).zip(single_fits) {
                out.curve_to(a, b, *p_m.last()?);
            }
            return Some(());
        }
        let k = count / 2;
        let left_ps: Vec<&[Point]> = ps.iter().map(|p| &p[..=k]).collect();
        let left_ts: Vec<&[Vec2]> = ts.iter().map(|t| &t[..=k]).collect();
        span_synced(outs, &left_ps, &left_ts)?;
        let right_ps: Vec<&[Point]> = ps.iter().map(|p| &p[k..]).collect();
        let right_ts: Vec<&[Vec2]> = ts.iter().map(|t| &t[k..]).collect();
        return span_synced(outs, &right_ps, &right_ts);
    }

    let mut segments = Vec::with_capacity(ps.len());
    for (&p_m, &t_m) in ps.iter().zip(ts) {
        let chord = p_m[1] - p_m[0];
        let len = chord.hypot();
        if len < 0.08 || t_m[0].dot(chord) < -0.1 * len || t_m[1].dot(chord) < -0.1 * len {
            return None;
        }
        let h = len * (1. / 3. + (1. - t_m[0].dot(t_m[1])) * 0.05);
        segments.push((p_m[0] + t_m[0] * h, p_m[1] - t_m[1] * h, p_m[1]));
    }
    for (out, (a, b, c)) in outs.iter_mut().zip(segments) {
        out.curve_to(a, b, c);
    }
    Some(())
}

fn append(
    out: &mut BezPath,
    p: Point,
    q: Point,
    row: &[f32],
    first: Option<Vec2>,
    last: Option<Vec2>,
) -> Option<()> {
    let axis = q - p;
    let length = axis.hypot();
    if length < 1.0 {
        return None;
    }
    let side = Vec2::new(-axis.y, axis.x);
    let delta = |i: usize| axis * (row[i] as f64) + side * (row[i + 1] as f64);
    let ps = [p, p + delta(0), p + delta(2), p + delta(4), q];
    let mut ts = [6, 8, 10, 12, 14].map(|i| delta(i).normalize());
    if let Some(v) = first {
        ts[0] = v
    }
    if let Some(v) = last {
        ts[4] = v
    }
    if !ts.iter().all(|v| v.is_finite()) {
        return None;
    }
    // Never round a true junction. Collinear stations admit an exact
    // line and do not incur the quadratic conversion cost of four cubics.
    if ts
        .iter()
        .all(|v| v.dot(axis) > 0. && v.dot(side).abs() < 0.0001 * length)
        && [1, 3, 5].iter().all(|&j| row[j].abs() < 1e-5)
    {
        out.line_to(q);
        return Some(());
    }
    span(out, &ps, &ts)
}

// Estimate only the handle lengths. Endpoints, all genuine interruptions
// of tangent and the tangents at the seam stay fixed. A short approximation
// is allowed only if it also respects the learned interior stations.
fn span(out: &mut BezPath, ps: &[Point], ts: &[Vec2]) -> Option<()> {
    if ps.len() > 2 {
        if let Some((a, b)) = handles(ps, ts) {
            out.curve_to(a, b, *ps.last()?);
            return Some(());
        }
        let k = ps.len() / 2;
        span(out, &ps[..=k], &ts[..=k])?;
        return span(out, &ps[k..], &ts[k..]);
    }
    {
        let i = 0;
        let chord = ps[i + 1] - ps[i];
        let len = chord.hypot();
        if len < 0.08 || ts[i].dot(chord) < -0.1 * len || ts[i + 1].dot(chord) < -0.1 * len {
            return None;
        }
        let h = len * (1. / 3. + (1. - ts[i].dot(ts[i + 1])) * 0.05);
        out.curve_to(ps[i] + ts[i] * h, ps[i + 1] - ts[i + 1] * h, ps[i + 1]);
    }
    Some(())
}

fn handles(ps: &[Point], ts: &[Vec2]) -> Option<(Point, Point)> {
    let n = ps.len() - 1;
    let (p, q, f, g) = (ps[0], ps[n], ts[0], ts[n]);
    let v = q - p;
    let length = v.hypot();
    if f.dot(v) < 0.12 * length || g.dot(v) < 0.12 * length {
        return None;
    }
    let mut distance = [0.; 5];
    for i in 1..=n {
        distance[i] = distance[i - 1] + ps[i].distance(ps[i - 1])
    }
    if distance[n] > 1.16 * length || length < 1e-3 {
        return None;
    }
    let ridge = 0.012;
    let mut a = ridge;
    let mut b = 0.;
    let mut c = ridge;
    let mut u = ridge * distance[n] / 3.;
    let mut w = u;
    for i in 1..n {
        let t = distance[i] / distance[n];
        let s = 1. - t;
        let x = f * (3. * t * s * s);
        let y = g * (-3. * t * t * s);
        let r = ps[i] - p.lerp(q, t * t * (3. - 2. * t));
        a += x.hypot2();
        b += x.dot(y);
        c += y.hypot2();
        u += x.dot(r);
        w += y.dot(r);
    }
    let den = a * c - b * b;
    let h = (u * c - w * b) / den;
    let k = (w * a - u * b) / den;
    if h.min(k) < 0.14 * length || h.max(k) > 0.54 * length {
        return None;
    }
    let r = p + f * h;
    let z = q - g * k;
    for i in 1..n {
        let t = distance[i] / distance[n];
        let a = p.lerp(r, t).lerp(r.lerp(z, t), t);
        let b = r.lerp(z, t).lerp(z.lerp(q, t), t);
        let norm = (b - a).normalize();
        let delta = a.lerp(b, t) - ps[i];
        if !norm.is_finite()
            || norm.dot(ts[i]) < 0.989
            || delta.cross(norm).abs() > 0.28 + 0.013 * length
            || delta.hypot() > 0.5 + 0.06 * length
        {
            return None;
        }
    }
    Some((r, z))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(feature = "ink-models")]
    #[test]
    fn binary_pen_matches_json_bit_for_bit_and_rejects_corrupt_inputs() {
        assert!(crate::finish::BOOK.len() < 220_000, "book.bin len={}", crate::finish::BOOK.len());
        assert!(crate::finish::WIDE.len() < 220_000, "wide.bin len={}", crate::finish::WIDE.len());

        for (bin, json) in [
            (crate::finish::BOOK, include_bytes!("book.json").as_slice()),
            (crate::finish::WIDE, include_bytes!("wide.json").as_slice()),
        ] {
            let from_bin = Pen::parse(bin).unwrap();
            let from_json = Pen::parse(json).unwrap();
            assert_eq!(from_bin.style(), from_json.style());
            assert_eq!(from_bin.encode_binary(), bin);
            assert_eq!(from_json.encode_binary(), bin);

            for kind in 0..4 {
                for w in [-1.0_f32, 0.0, 1.0] {
                    if from_bin.style() == "wide" && w != 0.0 {
                        continue;
                    }
                    let mut feat = vec![0.0_f32; 53];
                    feat[0] = w;
                    feat[3] = 179.0;
                    feat[4] = 30.0;
                    feat[5] = 0.01;
                    feat[6] = -0.01;
                    feat[8] = 1.0;
                    assert_eq!(
                        from_bin.predict(kind, &feat, Mode::Context),
                        from_json.predict(kind, &feat, Mode::Context),
                        "style={} kind={kind} w={w}",
                        from_bin.style()
                    );
                }
            }
        }

        assert!(Pen::bundled_book().style() == "book");
        assert!(Pen::bundled_wide().style() == "wide");

        let bin = crate::finish::BOOK;
        assert!(Pen::parse(&bin[..16]).is_err());
        let mut bad_ver = bin.to_vec();
        bad_ver[4] = 99;
        assert!(Pen::parse(&bad_ver).is_err());
        let mut bad_magic = bin.to_vec();
        bad_magic[0] = b'X';
        assert!(Pen::parse(&bad_magic).is_err());
        let mut trailing = bin.to_vec();
        trailing.push(0);
        assert!(Pen::parse(&trailing).is_err());
    }
}


//! A local, two-reference KAGE reader.
//!
//! Fixed model dimensions. No parent dictionary, networking, file system or
//! administrative review interface is used for inference. The input is an ink
//! square. The optional scalar can only deny access to a component.
mod arrange;
mod division;
pub use division::ReadingPair;
mod image;
mod inspect;
mod lookup;
mod network;
mod order;
mod paper;
mod triage;
#[cfg(target_arch = "wasm32")]
mod web;

use lookup::{Candidate, Index, base};
use moji_kage_ai::structure::{Draft, Placement, Reference, Trial};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams,
    finish::{self, Mode},
    optical::{self, Pressure, Treatment},
    raster::rasterize_layers,
    render_gothic_strokes_per_stroke, to_svg_path,
};
use moji_kage_format::{ExpandedStroke, GlyphStore, expand_kage};
use network::Model;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{cell::RefCell, collections::BTreeMap};

pub type Check<T> = Result<T, String>;
struct Bytes<'a> {
    rest: &'a [u8],
}
impl<'a> Bytes<'a> {
    fn take(&mut self, n: usize) -> Check<&'a [u8]> {
        let (value, tail) = self
            .rest
            .split_at_checked(n)
            .ok_or("incomplete component library")?;
        self.rest = tail;
        Ok(value)
    }
    fn word(&mut self) -> Check<u32> {
        Ok(u32::from_le_bytes(
            self.take(4)?.try_into().map_err(|_| "incomplete header")?,
        ))
    }
    fn tensor(&mut self, n: usize) -> Check<Vec<f32>> {
        if self.word()? as usize != n {
            return Err("unexpected model size".into());
        }
        let scale = f32::from_bits(self.word()?);
        if !(1e-12..0.125).contains(&scale) {
            return Err("invalid model scale".into());
        }
        Ok(self
            .take(n * 2)?
            .as_chunks::<2>()
            .0
            .iter()
            .map(|v| i16::from_le_bytes([v[0], v[1]]) as f32 * scale)
            .collect())
    }
}

struct Library<'a> {
    index: &'a Index,
    skip: Option<u32>,
    capture: RefCell<Option<BTreeMap<String, String>>>,
}
impl GlyphStore for Library<'_> {
    fn get(&self, key: &str) -> Option<&str> {
        self.get_resolved(key).map(|(_, text)| text)
    }
    fn get_exact(&self, key: &str) -> Option<&str> {
        if self.skip.is_some() && base(key) == self.skip {
            return None;
        }
        self.index.definitions.get(key).map(String::as_str)
    }
    fn get_resolved<'a>(&self, key: &'a str) -> Option<(&'a str, &str)> {
        let (k, t) = if let Some(def) = self.get_exact(key) {
            (key, def)
        } else {
            let (short, ver) = key.rsplit_once('@')?;
            if ver.parse::<u32>().is_err() {
                return None;
            }
            (short, self.get_exact(short)?)
        };
        if let Some(deps) = self.capture.borrow_mut().as_mut() {
            deps.entry(k.to_string()).or_insert_with(|| t.to_string());
        }
        Some((k, t))
    }
}

impl Library<'_> {
    fn expand(&self, kage: &str) -> Option<Vec<ExpandedStroke>> {
        let e = expand_kage(self, kage, 12);
        if e.strokes.is_empty()
            || e.strokes.len() > 128
            || !e.missing_refs.is_empty()
            || !e.cycle_refs.is_empty()
            || e.truncated_depth
        {
            return None;
        }
        Some(e.strokes)
    }
}

#[derive(Serialize)]
pub struct Readout {
    pub axis: usize,
    pub horizontal: f32,
    pub regions: [image::Rect; 2],
    pub ink: Vec<u8>,
    pub parts: [Vec<Candidate>; 2],
    pub trials: Vec<Trial>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub contact: Option<f64>,
    /// First automatic component pair, before any optional spacing pass.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub inspection: Option<triage::Inspection>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub recovery: Option<Vec<ReadingPair>>,
}

pub struct Reader {
    index: Index,
    model: Model,
    order: order::Ordering,
    seam: paper::Contact,
    triage: triage::Model,
    mp: MinchoParams,
    gp: GothicParams,
    pen: finish::Pen,
    weight: optical::Pen,
}
#[derive(Deserialize)]
struct Preset<P> {
    params: P,
}

impl Reader {
    pub fn load(bytes: &[u8]) -> Check<Self> {
        if bytes.len() > 48 * 1024 * 1024 {
            return Err("oversize library".into());
        }
        let mut f = Bytes { rest: bytes };
        if f.take(8)? != b"MOJIDB10" {
            return Err("wrong model version".into());
        }
        let model = Model::load(&mut f)?;
        let index = Index::load(&mut f)?;
        let mincho = include_bytes!("../../../presets/mincho-v6.json");
        let gothic = include_bytes!("../../../presets/gothic-v4.json");
        let mp = serde_json::from_slice::<Preset<MinchoParams>>(mincho)
            .map_err(|_| "Mincho preset")?
            .params;
        let gp = serde_json::from_slice::<Preset<GothicParams>>(gothic)
            .map_err(|_| "Gothic preset")?
            .params;
        Ok(Self {
            index,
            model,
            order: order::Ordering::load()?,
            triage: triage::Model::load()?,
            seam: paper::Contact::load()?,
            mp,
            gp,
            pen: finish::Pen::parse(finish::BOOK)?,
            weight: optical::Pen::parse(optical::WEIGHTS)?,
        })
    }

    pub fn count(&self) -> usize {
        self.index.count()
    }

    fn library(&self, skip: Option<u32>) -> Library<'_> {
        Library {
            index: &self.index,
            skip,
            capture: RefCell::new(None),
        }
    }
    fn draw(&self, lib: &Library, txt: &str) -> Option<Vec<u8>> {
        let strokes = lib.expand(txt)?;
        let a = optical::analyze(&strokes, &self.mp);
        let ink = Pressure::Regular.layers(&a, &self.mp, Treatment::Balanced);
        Some(rasterize_layers(ink.iter(), image::SIDE as u32))
    }

    pub fn recognize(&self, src: &[u8], axis: Option<usize>, skip: Option<u32>) -> Check<Readout> {
        if src.len() != image::N || axis.is_some_and(|v| v > 1) {
            return Err("画像の大きさか分割方法が違います。".into());
        }
        let total = src.iter().filter(|&&n| n > 90).count();
        if !(24..=12800).contains(&total) {
            return Err("白い背景に、黒い文字を一字入れてください。".into());
        }
        let (horizontal, field) = self.model.divide(&image::down(src));
        let axis = axis.unwrap_or(usize::from(horizontal < 0.5));
        let map = image::split(src, &field, axis)?;
        Ok(self.classify(map, axis, horizontal, skip))
    }
    fn classify(
        &self,
        map: [image::Segment; 2],
        axis: usize,
        horizontal: f32,
        skip: Option<u32>,
    ) -> Readout {
        let get = |i: usize| {
            let z = self.model.embed(&map[i].chip);
            let mut hits = self.index.find(&map[i], &z, axis * 2 + i, skip);
            hits.truncate(24);
            hits
        };
        let parts = [get(0), get(1)];
        let regions = [map[0].rect, map[1].rect];
        let [first, _] = map;
        Readout {
            axis,
            horizontal,
            regions,
            parts,
            trials: Vec::new(),
            contact: None,
            inspection: None,
            recovery: None,
            ink: first.ink,
        }
    }
    pub fn read(&self, src: &[u8], axis: Option<usize>, skip: Option<u32>) -> Check<Readout> {
        let mut row = self.search(src, self.recognize(src, axis, skip)?, skip, true)?;
        if axis.is_none() {
            row.inspection = self.triage.inspect(&row);
        }
        Ok(row)
    }

    pub fn control(&self, src: &[u8], axis: Option<usize>, skip: Option<u32>) -> Check<Readout> {
        self.search(src, self.recognize(src, axis, skip)?, skip, false)
    }

    fn search(
        &self,
        src: &[u8],
        mut result: Readout,
        skip: Option<u32>,
        roles: bool,
    ) -> Check<Readout> {
        if roles {
            for (i, v) in result.parts.iter_mut().enumerate() {
                self.order.apply(v, 2 * result.axis + i);
            }
        }
        let parts = &result.parts;
        let (axis, horizontal) = (result.axis, result.horizontal);
        let reference = Reference::new(src.to_vec(), image::SIDE).ok_or("薄すぎる印影です。")?;
        let library = self.library(skip);
        let draw = |text: &str| self.draw(&library, text);
        // Keep the structure chosen independently of the fit. A different
        // component can imitate the source more closely and still be wrong.
        let primary = |t: &Trial| roles && t.draft.id.ends_with("-000");
        let by_rank = |a: &Trial, b: &Trial| {
            primary(b)
                .cmp(&primary(a))
                .then_with(|| b.rank().total_cmp(&a.rank()))
        };
        let belief = if axis == 0 {
            horizontal
        } else {
            1. - horizontal
        };
        let label = if axis == 0 { "lr" } else { "tb" };
        let mut beam = Vec::new();
        for (i, a) in parts[0].iter().take(8).enumerate() {
            for (j, b) in parts[1].iter().take(8).enumerate() {
                let draft = Draft {
                    id: format!("{label}-{:03}", i * 8 + j),
                    parts: vec![a.placement.clone(), b.placement.clone()],
                    confidence: f64::from(
                        ((a.score + b.score) * 0.5 * (0.8 + 0.2 * belief)).clamp(0., 1.),
                    ),
                };
                if let Some(t) = reference.refine(draft, &[], draw) {
                    beam.push(t);
                }
            }
        }
        beam.sort_by(by_rank);
        let mut trials = Vec::new();
        for t in beam.into_iter().take(8) {
            if let Some(t) = reference.refine(t.draft, &[6, 3, 2, 1, 1], draw) {
                trials.push(t);
            }
        }
        if trials.is_empty() {
            return Err("部品が見つかりません。上下か左右かを指定してみてください。".into());
        }
        trials.sort_by(by_rank);
        result.trials = trials;
        Ok(result)
    }

    pub fn revise(
        &self,
        src: &[u8],
        first: &[u8],
        axis: usize,
        skip: Option<u32>,
    ) -> Check<Readout> {
        if axis > 1 {
            return Err("unknown layout".into());
        }
        let parts = image::edited(src, first)?;
        let q = self.classify(parts, axis, if axis == 0 { 1. } else { 0. }, skip);
        self.search(src, q, skip, true)
    }
    pub fn variants(
        &self,
        scalar: u32,
        slot: usize,
        rect: image::Rect,
        skip: Option<u32>,
    ) -> Check<Vec<Placement>> {
        if slot >= 4 || rect.iter().any(|&v| v > 128) || rect[2] == 0 || rect[3] == 0 {
            return Err("unknown slot".into());
        }
        if Some(scalar) == skip {
            return Err("見本自身は部品に使えません。".into());
        }
        let lib = self.library(skip);
        let mut items = self.index.variants(scalar, slot, rect);
        items.retain(|p| {
            lib.expand(&format!("99:0:0:0:0:200:200:{}", p.name))
                .is_some()
        });
        if items.is_empty() {
            return Err("この部品は辞書にありません。偏の形でもお試しください。".into());
        }
        Ok(items)
    }

    /// Fit the two chosen components without changing either identity.
    pub fn refit(&self, src: &[u8], parts: Vec<Placement>, skip: Option<u32>) -> Check<Trial> {
        if parts.len() != 2 || !parts.iter().all(|p| self.index.has(&p.name)) {
            return Err("unknown parts".into());
        }
        let draft = Draft {
            id: "choice".into(),
            confidence: 0.,
            parts,
        };
        let r = Reference::new(src.to_vec(), image::SIDE).ok_or("印影がありません。")?;
        let lib = self.library(skip);
        r.refine(draft, &[6, 3, 2, 1, 1], |text| self.draw(&lib, text))
            .ok_or("この組み合わせは展開できません。".into())
    }

    pub fn proof(&self, parts: Vec<Placement>, weight: i8, skip: Option<u32>) -> Check<Value> {
        if parts.len() != 2 || !parts.iter().all(|p| self.index.has(&p.name)) {
            return Err("辞書内の二部品を指定してください。".into());
        }
        let d = Draft {
            id: "edit".into(),
            parts,
            confidence: 0.,
        };
        let root = d
            .kage()
            .ok_or("枠を広げるか、文字の範囲に戻してください。")?;
        let store = self.library(skip);
        store.capture.replace(Some(BTreeMap::new()));
        let strokes = store.expand(&root).ok_or("部品の展開に失敗しました。")?;
        let deps = store.capture.take().ok_or("部品情報がありません。")?;
        let (left, right) = root.split_once('$').ok_or("missing component")?;
        let count = store
            .expand(left)
            .ok_or("第一部品を展開できません。")?
            .len();
        let rest = store
            .expand(right)
            .ok_or("第二部品を展開できません。")?
            .len();
        if count + rest != strokes.len() {
            return Err("分割した画数が合いません。".into());
        }
        self.prove(strokes, count, weight, root, deps)
    }

    /// Evaluation only. Run the reference program after all proposed
    /// roots have been recorded, using a separate full dump.
    #[cfg(not(target_arch = "wasm32"))]
    pub fn reference(&self, store: &impl GlyphStore, code: u32) -> Check<Value> {
        let name = format!("u{code:x}");
        use moji_kage_format::{Stroke, parse_kage};
        // The training atlas resolves identity aliases (e.g. 乱 → u4e71-j).
        // Never remove a stretch, translation or an actual placement.
        let mut root = store.get(&name).ok_or("missing reference")?;
        for _ in 0..7 {
            let parsed = parse_kage(root);
            let [
                Stroke::ComponentRef {
                    sx,
                    sy,
                    x1,
                    y1,
                    x2,
                    y2,
                    name: child,
                    sx2,
                    sy2,
                    opt,
                },
            ] = parsed.as_slice()
            else {
                break;
            };
            if [*sx, *sy, *x1, *y1, *x2, *y2, *sx2, *sy2, *opt]
                != [0., 0., 0., 0., 200., 200., 0., 0., 0.]
            {
                break;
            }
            root = store.get(child).ok_or("missing alias target")?;
        }
        let e = expand_kage(store, root, 12);
        if e.truncated_depth
            || !e.cycle_refs.is_empty()
            || !e.missing_refs.is_empty()
            || e.strokes.is_empty()
        {
            return Err(format!("incomplete reference {name}"));
        }
        let count = e
            .source_entry_indices
            .iter()
            .take_while(|&&i| i == 0)
            .count();
        if count == 0
            || count == e.strokes.len()
            || e.source_entry_indices[count..].iter().any(|&i| i != 1)
        {
            return Err(format!("not a two-component reference {name}"));
        }
        let mut proof = self.prove(e.strokes, count, 0, root.to_string(), BTreeMap::new())?;
        Ok(proof["review"].take())
    }

    fn prove(
        &self,
        strokes: Vec<ExpandedStroke>,
        count: usize,
        weight: i8,
        root: String,
        deps: BTreeMap<String, String>,
    ) -> Check<Value> {
        let a = optical::analyze(&strokes, &self.mp);
        let pen = match weight {
            -1 => Pressure::Light(&self.weight),
            0 => Pressure::Regular,
            1 => Pressure::Medium(&self.weight),
            _ => return Err("unknown weight".into()),
        };
        let mut layers = pen.layers(&a, &self.mp, Treatment::Balanced);
        let original = optical::assembled(&layers);
        if strokes.len() != layers.len() || count == 0 || count >= layers.len() {
            return Err("分割した画数が合いません。".into());
        }
        let parts =
            [&layers[..count], &layers[count..]].map(|q| to_svg_path(&optical::assembled(q)));
        let points = a
            .iter()
            .map(|s| {
                let p = s.stroke.end_point();
                [p.x, p.y]
            })
            .collect::<Vec<_>>();
        let standard = inspect::review(&layers, count).ok_or("invalid split")?;
        let marks = self
            .pen
            .apply_with_feet(&a, &mut layers, weight, Mode::Context)
            .map_err(|_| "筆端の試し刷りができません。")?;
        let revised = optical::assembled(&layers);
        let g = render_gothic_strokes_per_stroke(
            &strokes,
            &GothicRenderOptions {
                params: self.gp,
                max_depth: 12,
                remove_overlaps: false,
            },
        )
        .map_err(|_| "ゴシックを描けません。")?;
        let gothic = optical::assembled(&g);
        let review = [
            standard,
            inspect::review(&layers, count).ok_or("invalid split")?,
            inspect::review(&g, count).ok_or("invalid split")?,
        ];
        Ok(
            json!({"review_only":true,"root":root,"dependencies":deps,"strokes":strokes.len(),
          "marks":marks,"review":review,"points":points,"components":parts,"paths":[to_svg_path(&original),to_svg_path(&revised),to_svg_path(&gothic)]}),
        )
    }

    /// Offline audit only. Replay the same text in an unrelated style.
    #[cfg(not(target_arch = "wasm32"))]
    pub fn replay(&self, kage: &str, skip: Option<u32>) -> Check<Vec<u8>> {
        let lib = self.library(skip);
        let mut pixels = self.draw(&lib, kage).ok_or("invalid definition")?;
        let strokes = lib.expand(kage).ok_or("incomplete replay")?;
        let gothic = moji_kage_engine::render_gothic_strokes(
            &strokes,
            &GothicRenderOptions {
                params: self.gp,
                max_depth: 12,
                remove_overlaps: false,
            },
        )
        .map_err(|_| "gothic replay failed")?;
        pixels.extend(moji_kage_engine::raster::rasterize_path_u8(&gothic, 128));
        Ok(pixels)
    }

    pub fn fingerprint(&self, ink: &[u8]) -> Check<Value> {
        if ink.len() != image::N {
            return Err("mask size".into());
        }
        let (axis, pixels) = self.model.divide(&image::down(ink));
        let m = image::split(ink, &pixels, usize::from(axis < 0.5))?;
        let items = m
            .iter()
            .map(|q| json!([q.rect, q.chip, self.model.embed(&q.chip)]))
            .collect::<Vec<_>>();
        Ok(json!([axis, pixels, items]))
    }
}

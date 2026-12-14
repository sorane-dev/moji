//! Stateless drawing requests keep local fonts and edits in the browser.
//! A request is the reproducible part of a saved design sheet.
use crate::{
    Dictionary,
    draft::{Controls, Mode, Proposal, combine},
    expand,
    features::Structure,
    layout::Layout,
    measure::{Metrics, reference_path},
    model::Designer,
    profile::Profile,
    proof::{entry, outline, proof, resolve, typeface},
    rhythm::{Rhythm, edges},
    store,
};
use moji_kage_engine::to_svg_path;
use moji_kage_format::MemoryGlyphStore;
use serde::Deserialize;
use wasm_bindgen::prelude::*;

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Kind {
    Char,
    Parts,
    Kage,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    kind: Kind,
    text: String,
    profile: Profile,
    controls: Controls,
    #[serde(default)]
    balance: f32,
}
impl Request {
    fn read(json: &str) -> Result<Self, String> {
        if json.len() > 65536 {
            return Err("設定ファイルが大きすぎます".into());
        }
        let r: Self =
            serde_json::from_str(json).map_err(|e| format!("作字設定を読めません {e}"))?;
        r.profile.check()?;
        Ok(r)
    }
}

#[wasm_bindgen]
pub struct Lab {
    db: MemoryGlyphStore,
    model: Designer,
    layout: Layout,
    rhythm: Rhythm,
}

impl Lab {
    fn input(&self, r: &Request) -> Result<(char, (String, String)), String> {
        let text = r.text.trim();
        match r.kind {
            Kind::Char => {
                let mut iter = text.chars();
                let (Some(c), None) = (iter.next(), iter.next()) else {
                    return Err("漢字を一字入力してください".into());
                };
                Ok((c, resolve(&self.db, c)?))
            }
            Kind::Parts => {
                let raw = self.layout.compose(
                    &self.db,
                    text,
                    r.balance,
                    &self.model,
                    r.profile,
                    &r.controls,
                )?;
                Ok(('\u{e000}', (text.into(), raw)))
            }
            Kind::Kage => Ok((
                '\u{e000}',
                (
                    "custom".into(),
                    text.lines().map(str::trim).collect::<Vec<_>>().join("$"),
                ),
            )),
        }
    }
}

#[wasm_bindgen]
impl Lab {
    #[wasm_bindgen(constructor)]
    pub fn new(
        dictionary: &str,
        model: &[u8],
        layout: &[u8],
        rhythm: &[u8],
    ) -> Result<Lab, String> {
        let data: Dictionary = serde_json::from_str(dictionary).map_err(|e| e.to_string())?;
        Ok(Self {
            db: store(&data),
            model: Designer::load(model)?,
            layout: Layout::load(layout)?,
            rhythm: Rhythm::load(rhythm)?,
        })
    }

    pub fn sample(&self, font: &[u8], index: u32, mincho: bool) -> Result<String, String> {
        let face = ttf_parser::Face::parse(font, index)
            .map_err(|_| "このフォントまたは収録番号を読めません")?;
        let p = Profile::for_drafting(&self.db, &face, mincho, &self.model)?;
        serde_json::to_string(&p).map_err(|e| e.to_string())
    }

    pub fn teach(&self, json: &str, stroke: usize) -> Result<String, String> {
        let r = Request::read(json)?;
        let (_, (_, raw)) = self.input(&r)?;
        let g = expand(&self.db, &raw)?;
        let proposal = Proposal::new(&g, r.profile, &self.model, r.controls.seed);
        let controls = proposal.teach(&r.controls, stroke)?;
        serde_json::to_string(&controls).map_err(|e| e.to_string())
    }

    pub fn draw(&self, json: &str) -> Result<String, String> {
        let r = Request::read(json)?;
        let (c, input) = self.input(&r)?;
        let (item, _) = proof(&self.db, input, &self.model, r.profile, r.controls)?;
        serde_json::to_string(&(c, item)).map_err(|e| e.to_string())
    }

    /// The browser sends the facing edges of the two neighbouring glyphs.
    pub fn fitting(&self, json: &str, vertical: bool, context: &[u8]) -> Result<String, String> {
        let ([first, last], []) = context.as_chunks::<200>() else {
            return Err("前後の文字を指定してください".into());
        };
        if context.iter().any(|&v| v > 100) {
            return Err("字間の測定範囲を超えました".into());
        }
        let mut r = Request::read(json)?;
        r.controls.fitting = None;
        let (_, (_, raw)) = self.input(&r)?;
        let g = expand(&self.db, &raw)?;
        let d = Proposal::new(&g, r.profile, &self.model, r.controls.seed)
            .draft(Mode::Flow, &r.controls)?;
        let ink = moji_kage_engine::rasterize_path_u8(&combine(&d.paths), 200);
        let c = Structure::new(&g).condition(r.profile, Metrics::measure(&ink));
        let t = self
            .rhythm
            .suggest(&c, &d.paths, &edges(&ink), vertical, [first, last]);
        serde_json::to_string(&t).map_err(|e| e.to_string())
    }

    pub fn screen(&self, json: &str, size: usize) -> Result<String, String> {
        let r = Request::read(json)?;
        let (_, (_, raw)) = self.input(&r)?;
        let glyph = expand(&self.db, &raw)?;
        let p = Proposal::new(&glyph, r.profile, &self.model, r.controls.seed);
        // The editor pins this same skeleton on acceptance, including for IDS.
        let result = crate::screen::trial(&p, &r.controls, size)?;
        serde_json::to_string(&result).map_err(|e| e.to_string())
    }

    pub fn line(&self, json: &str, text: &str) -> Result<String, String> {
        let mut r = Request::read(json)?;
        r.controls.clear_local();
        if text.chars().count() > 32 {
            return Err("組み見本は32字までです".into());
        }
        let mut paths = std::collections::BTreeMap::new();
        for ch in text.chars() {
            if paths.contains_key(&ch) {
                continue;
            }
            let (_, raw) = resolve(&self.db, ch)?;
            let path = outline(&self.db, &raw, &self.model, r.profile, &r.controls)?;
            paths.insert(ch, (to_svg_path(&path), Metrics::of(&path).ink));
        }
        serde_json::to_string(&paths).map_err(|e| e.to_string())
    }

    /// Optional context is read only for the proof, after drafting.
    /// No external outlines are retained by the model or exported.
    pub fn surround(&self, font: &[u8], index: u32, text: &str) -> Result<String, String> {
        if text.chars().count() > 32 {
            return Err("組み見本は32字までです".into());
        }
        let face = ttf_parser::Face::parse(font, index).map_err(|_| "手本を読み込めません")?;
        let mut paths = std::collections::BTreeMap::new();
        for ch in text.chars() {
            let advance = face
                .glyph_index(ch)
                .and_then(|id| face.glyph_hor_advance(id))
                .unwrap_or(0);
            if advance.abs_diff(face.units_per_em()) > face.units_per_em() / 20 {
                return Err(format!("手本に全角の「{ch}」がありません"));
            }
            let p = reference_path(&face, ch)
                .ok_or_else(|| format!("手本に「{ch}」の輪郭がありません"))?;
            paths.insert(ch, (to_svg_path(&p), Metrics::of(&p).ink));
        }
        serde_json::to_string(&paths).map_err(|e| e.to_string())
    }

    pub fn font(&self, json: &str, others: &str) -> Result<Vec<u8>, String> {
        let r = Request::read(json)?;
        let (c, (_, raw)) = self.input(&r)?;
        let path = outline(&self.db, &raw, &self.model, r.profile, &r.controls)?;
        let mut entries = vec![entry(c, path)];
        if others.chars().count() > 32 {
            return Err("組み見本は32字までです".into());
        }
        let mut context = r.controls.clone();
        context.clear_local();
        for ch in others.chars() {
            if entries.iter().any(|e| e.codepoints.contains(&ch)) {
                continue;
            }
            let (_, raw) = resolve(&self.db, ch)?;
            entries.push(entry(
                ch,
                outline(&self.db, &raw, &self.model, r.profile, &context)?,
            ));
        }
        entries.sort_by_key(|e| e.codepoints[0]);
        typeface(&entries, r.profile, &r.controls)
    }
}

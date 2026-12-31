//! Single-character visual search from pen trajectories.
//!
//! A drawing is a list of strokes in canvas coordinates (x right, y down).
//! Stroke order and drawing direction have no effect on the representation.

#[cfg(feature = "handwriting-cli")]
pub mod ridge;
mod shape;
#[cfg(feature = "handwriting-fonts")]
pub mod sources;
#[cfg(all(feature = "handwriting-web", target_arch = "wasm32"))]
mod web;

use std::collections::BTreeMap;
use std::io::{self, Read, Write};

use shape::{Feature, Mask, SIDE, WhitenedQuery};

const MAGIC: &[u8; 8] = b"MOJIHW\x01\0";
const MAX_TEMPLATES: usize = 300_000;
const STAGE1_PREFILTER: usize = 512;
const SHORTLIST: usize = 128;
const MAX_RESULTS: usize = 100;

pub type Point = [f32; 2];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    InvalidPoint,
    TooManyPoints,
    InvalidId,
    EmptyTemplate,
    IndexTooLarge,
    InvalidOptions,
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::InvalidPoint => "point coordinates must be finite",
            Self::TooManyPoints => "a drawing supports at most 128 strokes and 8192 points",
            Self::InvalidId => "a glyph ID must be 1–255 UTF-8 bytes without control characters",
            Self::EmptyTemplate => "a template must contain ink",
            Self::IndexTooLarge => "too many templates in the index",
            Self::InvalidOptions => "use a limit of 0–100 and a maximum distance of 0–1",
        })
    }
}

impl std::error::Error for Error {}

#[derive(Clone, Copy, Debug)]
pub struct SearchOptions {
    /// Maximum number of distinct glyph IDs to return (0–100).
    pub limit: usize,
    /// Discard candidates whose visual distance exceeds this value (0–1).
    pub max_distance: Option<f32>,
}

impl Default for SearchOptions {
    fn default() -> Self {
        Self {
            limit: 20,
            max_distance: None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
#[cfg_attr(feature = "handwriting-cli", derive(serde::Serialize))]
pub struct Match<'index> {
    pub id: &'index str,
    /// A visual distance. Lower values indicate closer shapes.
    pub distance: f32,
}

#[derive(Default)]
pub struct IndexBuilder {
    glyphs: BTreeMap<String, Vec<Mask>>,
    templates: usize,
}

impl IndexBuilder {
    /// IDs are caller-defined. Give IVS, MJ and GJ figures their own IDs to retain
    /// their individual search results. Multiple templates can share an ID.
    pub fn add_strokes(
        &mut self,
        id: impl Into<String>,
        strokes: &[impl AsRef<[Point]>],
    ) -> Result<(), Error> {
        self.add_mask(id.into(), Mask::from_strokes(strokes)?)
    }

    fn add_mask(&mut self, id: String, mask: Mask) -> Result<(), Error> {
        if !valid_id(&id) {
            return Err(Error::InvalidId);
        }
        if mask.is_empty() {
            return Err(Error::EmptyTemplate);
        }
        if self.templates == MAX_TEMPLATES {
            return self
                .glyphs
                .get(&id)
                .filter(|masks| masks.binary_search(&mask).is_ok())
                .map(|_| ())
                .ok_or(Error::IndexTooLarge);
        }
        let masks = self.glyphs.entry(id).or_default();
        match masks.binary_search(&mask) {
            Ok(_) => Ok(()),
            Err(position) if masks.len() < u16::MAX as usize => {
                masks.insert(position, mask);
                self.templates += 1;
                Ok(())
            }
            Err(_) => Err(Error::IndexTooLarge),
        }
    }

    pub fn build(self) -> Index {
        Index {
            glyphs: self
                .glyphs
                .into_iter()
                .map(|(id, masks)| Glyph {
                    id,
                    templates: masks.into_iter().map(Template::new).collect(),
                })
                .collect(),
            templates: self.templates,
        }
    }
}

struct Template {
    mask: Mask,
    feature: Feature,
}

impl Template {
    fn new(mask: Mask) -> Self {
        Self {
            mask,
            feature: mask.feature(),
        }
    }
}

struct Glyph {
    id: String,
    templates: Vec<Template>,
}

pub struct Index {
    glyphs: Vec<Glyph>,
    templates: usize,
}

impl Index {
    pub fn len(&self) -> usize {
        self.glyphs.len()
    }

    pub fn is_empty(&self) -> bool {
        self.glyphs.is_empty()
    }

    pub fn template_count(&self) -> usize {
        self.templates
    }

    pub fn contains(&self, id: &str) -> bool {
        self.glyphs
            .binary_search_by(|glyph| glyph.id.as_str().cmp(id))
            .is_ok()
    }

    /// Shortlist via two-stage ridge-whitened directional features (top-512 fast integer
    /// projection → exact Mahalanobis cosine top-128), then rank by 4-orientation bidirectional
    /// chamfer distance fused equally with Mahalanobis cosine distance.
    pub fn search(
        &self,
        strokes: &[impl AsRef<[Point]>],
        options: SearchOptions,
    ) -> Result<Vec<Match<'_>>, Error> {
        if options.limit > MAX_RESULTS
            || options
                .max_distance
                .is_some_and(|distance| !(0.0..=1.0).contains(&distance))
        {
            return Err(Error::InvalidOptions);
        }
        let query = Mask::from_strokes(strokes)?;
        if query.is_empty() || options.limit == 0 || self.is_empty() {
            return Ok(Vec::new());
        }

        let feature = query.feature();
        let wq = WhitenedQuery::from_feature(&feature);
        let shortlist = self.shortlist(&wq, SHORTLIST.min(self.len()));

        let q_planes = query.orientation_masks();
        let q_fields = std::array::from_fn(|p| q_planes[p].distance_field());
        let max_distance = options.max_distance.unwrap_or(1.0);
        let mut matches = Vec::with_capacity(shortlist.len());
        for (best_mcos, glyph_idx, best_ti) in shortlist {
            let glyph = &self.glyphs[glyph_idx];
            let distance = glyph
                .templates
                .iter()
                .enumerate()
                .map(|(ti, template)| {
                    if template.mask == query {
                        return 0.0;
                    }
                    let mcos = if ti == best_ti {
                        best_mcos
                    } else {
                        let raw = wq.ridge_score(&template.feature);
                        wq.to_mahalanobis_cosine(raw, &template.feature)
                    };
                    let feat_dist = (1.0 - mcos).clamp(0.0, 1.0);
                    let t_planes = template.mask.orientation_masks();
                    let oriented = Mask::oriented_chamfer(&q_planes, &q_fields, &t_planes);
                    (0.5 * oriented + 0.5 * feat_dist).clamp(0.0, 1.0)
                })
                .reduce(f32::min)
                .expect("every glyph has at least one template");
            if distance <= max_distance {
                matches.push(Match {
                    id: &glyph.id,
                    distance,
                });
            }
        }
        matches.sort_unstable_by(|a, b| a.distance.total_cmp(&b.distance).then(a.id.cmp(b.id)));
        matches.truncate(options.limit);
        Ok(matches)
    }

    fn shortlist(&self, wq: &WhitenedQuery, limit: usize) -> Vec<(f32, usize, usize)> {
        let prefilter = STAGE1_PREFILTER.min(self.len()).max(limit);
        let mut top: Vec<(f32, usize, usize)> = Vec::with_capacity(prefilter + 1);
        for (gi, glyph) in self.glyphs.iter().enumerate() {
            let mut best = f32::NEG_INFINITY;
            let mut best_ti = 0;
            for (ti, template) in glyph.templates.iter().enumerate() {
                let s = wq.ridge_score(&template.feature);
                if s > best {
                    best = s;
                    best_ti = ti;
                }
            }
            if top.len() < prefilter {
                top.push((best, gi, best_ti));
                if top.len() == prefilter {
                    top.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(b.1.cmp(&a.1)));
                }
            } else if best > top[0].0 {
                top[0] = (best, gi, best_ti);
                let mut pos = 0;
                while pos + 1 < prefilter
                    && top[pos]
                        .0
                        .total_cmp(&top[pos + 1].0)
                        .then(top[pos + 1].1.cmp(&top[pos].1))
                        .is_gt()
                {
                    top.swap(pos, pos + 1);
                    pos += 1;
                }
            }
        }

        // Refine prefiltered candidates with exact Mahalanobis cosine (zero index-load overhead).
        for item in &mut top {
            let template = &self.glyphs[item.1].templates[item.2];
            item.0 = wq.to_mahalanobis_cosine(item.0, &template.feature);
        }
        top.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(b.1.cmp(&a.1)));
        if top.len() > limit {
            top.drain(..top.len() - limit);
        }
        top
    }

    #[cfg(feature = "handwriting-cli")]
    pub fn shortlist_contains(
        &self,
        strokes: &[impl AsRef<[Point]>],
        id: &str,
    ) -> Result<bool, Error> {
        let query = Mask::from_strokes(strokes)?;
        if query.is_empty() || self.is_empty() {
            return Ok(false);
        }
        let feature = query.feature();
        let wq = WhitenedQuery::from_feature(&feature);
        Ok(self
            .shortlist(&wq, SHORTLIST.min(self.len()))
            .into_iter()
            .any(|(_, i, _)| self.glyphs[i].id == id))
    }

    /// Write a versioned index in deterministic glyph-ID and template order.
    pub fn write(&self, mut output: impl Write) -> io::Result<()> {
        output.write_all(MAGIC)?;
        output.write_all(&(self.glyphs.len() as u32).to_le_bytes())?;
        for glyph in &self.glyphs {
            output.write_all(&[glyph.id.len() as u8])?;
            output.write_all(&(glyph.templates.len() as u16).to_le_bytes())?;
            output.write_all(glyph.id.as_bytes())?;
            for template in &glyph.templates {
                let mut bytes = [0; SIDE * 4];
                for (row, destination) in template.mask.0.iter().zip(bytes.as_chunks_mut::<4>().0) {
                    *destination = row.to_le_bytes();
                }
                output.write_all(&bytes)?;
            }
        }
        Ok(())
    }

    pub fn read(mut input: impl Read) -> io::Result<Self> {
        if &read_bytes::<8>(&mut input)? != MAGIC {
            return Err(invalid_index("unknown handwriting index format or version"));
        }
        let count = u32::from_le_bytes(read_bytes(&mut input)?) as usize;
        if count > MAX_TEMPLATES {
            return Err(invalid_index("too many glyphs"));
        }
        let mut index = Self {
            glyphs: Vec::new(),
            templates: 0,
        };
        for _ in 0..count {
            let [id_len] = read_bytes(&mut input)?;
            let templates = u16::from_le_bytes(read_bytes(&mut input)?) as usize;
            if templates == 0 || templates > MAX_TEMPLATES - index.templates {
                return Err(invalid_index("invalid template count"));
            }
            let mut id_bytes = vec![0; usize::from(id_len)];
            input.read_exact(&mut id_bytes)?;
            let id = String::from_utf8(id_bytes).map_err(io::Error::other)?;
            if !valid_id(&id) || index.glyphs.last().is_some_and(|glyph| glyph.id >= id) {
                return Err(invalid_index("invalid or unsorted glyph ID"));
            }
            let mut glyph = Glyph {
                id,
                templates: Vec::new(),
            };
            for _ in 0..templates {
                let bytes = read_bytes::<{ SIDE * 4 }>(&mut input)?;
                let mask = Mask(std::array::from_fn(|row| {
                    u32::from_le_bytes(bytes[4 * row..4 * row + 4].try_into().unwrap())
                }));
                if mask.is_empty() || glyph.templates.last().is_some_and(|last| last.mask >= mask) {
                    return Err(invalid_index("empty or unsorted template"));
                }
                glyph.templates.push(Template::new(mask));
            }
            index.templates += templates;
            index.glyphs.push(glyph);
        }
        if input.read(&mut [0])? != 0 {
            return Err(invalid_index("trailing data"));
        }
        Ok(index)
    }
}

fn valid_id(id: &str) -> bool {
    !id.is_empty() && id.len() <= u8::MAX as usize && !id.chars().any(char::is_control)
}

fn read_bytes<const N: usize>(input: &mut impl Read) -> io::Result<[u8; N]> {
    let mut bytes = [0; N];
    input.read_exact(&mut bytes)?;
    Ok(bytes)
}

fn invalid_index(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

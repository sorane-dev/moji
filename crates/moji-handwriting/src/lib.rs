//! Single-character visual search from pen trajectories.
//!
//! A drawing is a list of strokes in canvas coordinates (x right, y down).
//! Stroke order and drawing direction have no effect on the representation.

mod shape;
#[cfg(feature = "handwriting-fonts")]
pub mod sources;
#[cfg(all(feature = "handwriting-web", target_arch = "wasm32"))]
mod web;

use std::collections::{BTreeMap, BinaryHeap};
use std::io::{self, Read, Write};

use shape::{FEATURE_SIZE, Mask, SIDE, feature_distance};

const MAGIC: &[u8; 8] = b"MOJIHW\x01\0";
const MAX_TEMPLATES: usize = 300_000;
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
    feature: [u8; FEATURE_SIZE],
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

    /// Shortlist by ink distribution, then rank by the distances between ink pixels.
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
        let limit = SHORTLIST.min(self.len());
        let mut shortlist = BinaryHeap::with_capacity(limit);
        for (i, glyph) in self.glyphs.iter().enumerate() {
            let coarse = glyph
                .templates
                .iter()
                .map(|template| feature_distance(&feature, &template.feature))
                .min()
                .expect("every glyph has at least one template");
            let candidate = (coarse, i);
            if shortlist.len() < limit {
                shortlist.push(candidate);
            } else if let Some(mut worst) = shortlist.peek_mut()
                && candidate < *worst
            {
                *worst = candidate;
            }
        }

        let field = query.distance_field();
        let mut matches = Vec::with_capacity(shortlist.len());
        for (_, i) in shortlist {
            let glyph = &self.glyphs[i];
            let distance = glyph
                .templates
                .iter()
                .map(|template| {
                    let forward = template.mask.distance_to(&field);
                    let reverse = query.distance_to(&template.mask.distance_field());
                    let coarse = feature_distance(&feature, &template.feature) as f32;
                    // Retain orientation and coarse layout in the final ranking.
                    let distribution = coarse / (coarse + 20_000.0);
                    0.4 * forward + 0.4 * reverse + 0.2 * distribution
                })
                .reduce(f32::min)
                .expect("every glyph has at least one template");
            if distance <= options.max_distance.unwrap_or(1.0) {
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

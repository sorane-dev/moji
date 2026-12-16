use std::collections::HashMap;
use std::fs::File;
use std::io::Read;
use std::path::Path;

use kurbo::{BezPath, Point};
use read_fonts::types::GlyphId16;
use read_fonts::{FontRef, TableProvider};
use skrifa::charmap::MapVariant;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{DrawSettings, OutlinePen};
use skrifa::{GlyphId, MetadataProvider};
use zip::ZipArchive;

use crate::EvalError;

/// Loaded reference font (e.g. IPAmj Mincho or acgjm) mapped into KAGE 200x200 space.
pub struct RefFont {
    pub label: String,
    bytes: Vec<u8>,
    pub units_per_em: f64,
    pub ascender: f64,
    pub descender: f64,
    advance_widths: Vec<u16>,
    by_post_name: HashMap<String, GlyphId>,
    by_codepoint: HashMap<char, GlyphId>,
    ivs_variants: HashMap<char, Vec<(char, GlyphId)>>,
}

struct KagePen {
    path: BezPath,
    scale: f64,
    ascender: f64,
}

impl KagePen {
    #[inline]
    fn to_kage(&self, x: f32, y: f32) -> Point {
        Point::new(
            f64::from(x) * self.scale,
            (self.ascender - f64::from(y)) * self.scale,
        )
    }
}

impl OutlinePen for KagePen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.path.move_to(self.to_kage(x, y));
    }

    fn line_to(&mut self, x: f32, y: f32) {
        self.path.line_to(self.to_kage(x, y));
    }

    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.path
            .quad_to(self.to_kage(cx0, cy0), self.to_kage(x, y));
    }

    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.path.curve_to(
            self.to_kage(cx0, cy0),
            self.to_kage(cx1, cy1),
            self.to_kage(x, y),
        );
    }

    fn close(&mut self) {
        self.path.close_path();
    }
}

impl RefFont {
    /// Load a `.ttf` directly or extract the `.ttf` entry from a `.zip` archive.
    pub fn load(path: &Path, label: impl Into<String>) -> Result<Self, EvalError> {
        let label = label.into();
        let bytes = if path.extension().and_then(|e| e.to_str()) == Some("zip") {
            let file = File::open(path)?;
            let mut archive = ZipArchive::new(file)?;
            let mut ttf_bytes = None;
            for i in 0..archive.len() {
                let mut entry = archive.by_index(i)?;
                if entry.name()?.ends_with(".ttf") || entry.name()?.ends_with(".otf") {
                    let mut buf = Vec::with_capacity(entry.size() as usize);
                    entry.read_to_end(&mut buf)?;
                    ttf_bytes = Some(buf);
                    break;
                }
            }
            ttf_bytes.ok_or_else(|| EvalError::MissingTtfInZip(path.display().to_string()))?
        } else {
            std::fs::read(path)?
        };

        Self::from_bytes(bytes, label)
    }

    /// Inspect generated test fonts without writing private glyphs to disk.
    pub fn from_bytes(bytes: Vec<u8>, label: impl Into<String>) -> Result<Self, EvalError> {
        let label = label.into();
        let font = FontRef::new(&bytes).map_err(|e| EvalError::FontRead(e.to_string()))?;
        let head = font
            .head()
            .map_err(|e| EvalError::FontRead(e.to_string()))?;
        let hhea = font
            .hhea()
            .map_err(|e| EvalError::FontRead(e.to_string()))?;
        let maxp = font
            .maxp()
            .map_err(|e| EvalError::FontRead(e.to_string()))?;

        let units_per_em_raw = head.units_per_em();
        let units_per_em = f64::from(units_per_em_raw);
        let (ascender, descender) = if let Ok(os2) = font.os2() {
            let ta = f64::from(os2.s_typo_ascender());
            let td = f64::from(os2.s_typo_descender());
            if ta > 0.0 && (ta - td - units_per_em).abs() <= units_per_em * 0.05 {
                (ta, td)
            } else {
                (
                    f64::from(hhea.ascender().to_i16()),
                    f64::from(hhea.descender().to_i16()),
                )
            }
        } else {
            (
                f64::from(hhea.ascender().to_i16()),
                f64::from(hhea.descender().to_i16()),
            )
        };
        let num_glyphs = maxp.num_glyphs();

        let glyph_metrics = font.glyph_metrics(Size::unscaled(), LocationRef::default());
        let mut advance_widths = Vec::with_capacity(num_glyphs as usize);
        for gid_u16 in 0..num_glyphs {
            let adv = glyph_metrics
                .advance_width(GlyphId::new(u32::from(gid_u16)))
                .map(|w| w.round().clamp(0.0, f32::from(u16::MAX)) as u16)
                .unwrap_or(units_per_em_raw);
            advance_widths.push(adv);
        }

        let mut by_post_name = HashMap::with_capacity(num_glyphs as usize);
        if let Ok(post) = font.post() {
            for gid_u16 in 0..num_glyphs {
                if let Some(name) = post.glyph_name(GlyphId16::new(gid_u16)) {
                    by_post_name.insert(name.to_lowercase(), GlyphId::new(u32::from(gid_u16)));
                }
            }
        }

        let charmap = font.charmap();
        let mut by_codepoint = HashMap::new();
        for (cp, gid) in charmap.mappings() {
            if let Some(ch) = char::from_u32(cp) {
                by_codepoint.insert(ch, gid);
            }
        }

        let mut ivs_variants: HashMap<char, Vec<(char, GlyphId)>> = HashMap::new();
        for (cp, vs, mv) in charmap.variant_mappings() {
            let (Some(base_ch), Some(vs_ch)) = (char::from_u32(cp), char::from_u32(vs)) else {
                continue;
            };
            let resolved = match mv {
                MapVariant::UseDefault => by_codepoint.get(&base_ch).copied(),
                MapVariant::Variant(g) => Some(g),
            };
            if let Some(gid) = resolved {
                ivs_variants.entry(base_ch).or_default().push((vs_ch, gid));
            }
        }

        Ok(Self {
            label,
            bytes,
            units_per_em,
            ascender,
            descender,
            advance_widths,
            by_post_name,
            by_codepoint,
            ivs_variants,
        })
    }

    pub fn glyph_id_by_post_name(&self, name: &str) -> Option<GlyphId> {
        self.by_post_name.get(&name.to_lowercase()).copied()
    }

    pub fn glyph_id_by_char(&self, ch: char) -> Option<GlyphId> {
        self.by_codepoint.get(&ch).copied()
    }

    pub fn units_per_em(&self) -> f64 {
        self.units_per_em
    }

    pub fn advance_width(&self, gid: GlyphId) -> u16 {
        self.advance_widths
            .get(gid.to_u32() as usize)
            .copied()
            .unwrap_or(self.units_per_em as u16)
    }

    pub fn codepoint_mappings(&self) -> impl Iterator<Item = (char, GlyphId)> + '_ {
        self.by_codepoint.iter().map(|(&ch, &gid)| (ch, gid))
    }

    pub fn post_names(&self) -> impl Iterator<Item = (&str, GlyphId)> {
        self.by_post_name.iter().map(|(k, &v)| (k.as_str(), v))
    }

    pub fn ivs_entries(&self) -> &HashMap<char, Vec<(char, GlyphId)>> {
        &self.ivs_variants
    }

    pub fn reverse_post_names(&self) -> HashMap<GlyphId, String> {
        let mut rev = HashMap::with_capacity(self.by_post_name.len());
        for (k, &v) in &self.by_post_name {
            rev.entry(v).or_insert_with(|| k.clone());
        }
        rev
    }

    /// Extract a glyph outline in KAGE `[0, 200]` y-down coordinates.
    pub fn extract_kage_outline(&self, gid: GlyphId) -> Result<BezPath, EvalError> {
        let font = FontRef::new(&self.bytes).map_err(|e| EvalError::FontRead(e.to_string()))?;
        let outlines = font.outline_glyphs();
        let Some(glyph) = outlines.get(gid) else {
            return Ok(BezPath::new());
        };
        let mut pen = KagePen {
            path: BezPath::new(),
            scale: 200.0 / self.units_per_em,
            ascender: self.ascender,
        };
        glyph
            .draw(
                DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
                &mut pen,
            )
            .map_err(|e| EvalError::FontRead(e.to_string()))?;
        Ok(pen.path)
    }
}

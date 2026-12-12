use wasm_bindgen::prelude::*;

use crate::{Index, Match, Point, SearchOptions};
#[cfg(feature = "handwriting-fonts")]
use crate::{
    IndexBuilder,
    sources::{FontIds, add_font},
};

#[wasm_bindgen]
pub struct HandwritingIndex(Index);

#[wasm_bindgen]
impl HandwritingIndex {
    #[wasm_bindgen(constructor)]
    pub fn new(data: &[u8]) -> Result<Self, JsError> {
        Ok(Self(Index::read(data)?))
    }

    pub fn search(&self, drawing: &str) -> Result<String, JsError> {
        let results = self.matches(drawing)?;
        let ids: Vec<_> = results.iter().map(|result| result.id).collect();
        Ok(serde_json::to_string(&ids)?)
    }

    pub fn glyph_count(&self) -> usize {
        self.0.len()
    }

    #[cfg(feature = "handwriting-fonts")]
    pub fn from_fonts(mj: &[u8], gj: &[u8]) -> Result<Self, JsError> {
        let mut builder = IndexBuilder::default();
        for font in [mj, gj] {
            let count = add_font(&mut builder, font, 0, FontIds::FigureNames)
                .map_err(|error| JsError::new(&error.to_string()))?;
            if count == 0 {
                return Err(JsError::new("no MJ or GJ figures in font"));
            }
        }
        Ok(Self(builder.build()))
    }

    #[cfg(feature = "handwriting-fonts")]
    pub fn to_bytes(&self) -> Result<Vec<u8>, JsError> {
        let mut bytes = Vec::new();
        self.0.write(&mut bytes)?;
        Ok(bytes)
    }

    #[cfg(feature = "handwriting-fonts")]
    pub fn search_figures(&self, drawing: &str) -> Result<String, JsError> {
        let mut figures = Vec::new();
        for result in self.matches(drawing)? {
            let position = self
                .0
                .glyphs
                .binary_search_by(|glyph| glyph.id.as_str().cmp(result.id))
                .expect("search returned an indexed glyph");
            // Font figure IDs have a single template.
            let rows = self.0.glyphs[position].templates[0].mask.0;
            figures.push((result.id, rows));
        }
        Ok(serde_json::to_string(&figures)?)
    }

    fn matches(&self, drawing: &str) -> Result<Vec<Match<'_>>, JsError> {
        if drawing.len() > 1024 * 1024 {
            return Err(JsError::new("drawing exceeds 1 MiB"));
        }
        let strokes: Vec<Vec<Point>> = serde_json::from_str(drawing)?;
        Ok(self.0.search(&strokes, SearchOptions::default())?)
    }
}

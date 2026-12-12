use wasm_bindgen::prelude::*;

use crate::{Index, Point, SearchOptions};

#[wasm_bindgen]
pub struct HandwritingIndex(Index);

#[wasm_bindgen]
impl HandwritingIndex {
    #[wasm_bindgen(constructor)]
    pub fn new(data: &[u8]) -> Result<Self, JsError> {
        Ok(Self(Index::read(data)?))
    }

    pub fn search(&self, drawing: &str) -> Result<String, JsError> {
        if drawing.len() > 1024 * 1024 {
            return Err(JsError::new("drawing exceeds 1 MiB"));
        }
        let strokes: Vec<Vec<Point>> = serde_json::from_str(drawing)?;
        let results = self.0.search(&strokes, SearchOptions::default())?;
        let ids: Vec<_> = results.iter().map(|result| result.id).collect();
        Ok(serde_json::to_string(&ids)?)
    }
}

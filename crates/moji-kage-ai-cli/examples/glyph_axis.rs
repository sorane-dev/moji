//! Screen individual stroke alternatives with the same two production presets.
//! Do not average single-glyph grades. Compare additive measurements only,
//! then rerun the real cohort-level intrinsic audit for each complete font.
use moji_kage_ai::bunsen_production_style_params;
use moji_kage_engine::FontStyle;
use moji_kage_eval::intrinsic::{IntrinsicConfig, IntrinsicTarget, evaluate_kage_intrinsic};
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::Value;
use std::{collections::BTreeMap, io};

#[derive(Deserialize)]
struct Input {
    dependencies: BTreeMap<String, String>,
    glyphs: Vec<(String, u32, String)>,
}
type Observation = BTreeMap<String, BTreeMap<String, Value>>;

fn measure(store: &MemoryGlyphStore, row: &(String, u32, String)) -> Result<Observation, String> {
    let (name, number, program) = row;
    let glyph = parse_kage_doc(program).map_err(|e| format!("{name}: {e:?}"))?;
    let exp = expand_doc_glyph(&glyph, store, 12);
    if exp.strokes.is_empty()
        || exp.truncated_depth
        || !exp.missing_refs.is_empty()
        || !exp.cycle_refs.is_empty()
    {
        return Err(format!("incomplete expansion {name}"));
    }
    let target = IntrinsicTarget {
        id: name.clone(),
        label: name.clone(),
        codepoint: Some(char::from_u32(*number).ok_or("invalid codepoint")?),
        cohort: "GJ".into(),
        kage: program.clone(),
        expanded: exp.strokes,
        component_count: exp.ref_count,
        used_box_transform: exp.used_box_transform,
        missing_ref_count: 0,
        depth_truncated: false,
    };
    let mut result = Observation::new();
    for (key, style) in [("mincho", FontStyle::Mincho), ("gothic", FontStyle::Gothic)] {
        let params = bunsen_production_style_params(style);
        let cfg = IntrinsicConfig {
            style,
            mincho: params.mincho,
            gothic: params.gothic,
            check_weights: true,
            aperture_limit: 1,
            max_glyphs: 1,
            ..Default::default()
        };
        let (report, _) = evaluate_kage_intrinsic(std::slice::from_ref(&target), &cfg);
        if report.target_count != 1 || report.axes.len() != 7 {
            return Err(format!("incomplete measurements: {name}"));
        }
        result.insert(
            key.into(),
            report.axes.into_iter().map(|a| (a.id, a.metrics)).collect(),
        );
    }
    Ok(result)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let src: Input = serde_json::from_reader(io::stdin().lock())?;
    let mut store = MemoryGlyphStore::new();
    for (key, value) in src.dependencies {
        store.insert(key, value);
    }
    let results = src
        .glyphs
        .par_iter()
        .map(|v| measure(&store, v))
        .collect::<Result<Vec<_>, _>>()?;
    serde_json::to_writer(io::stdout().lock(), &results)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn one_complete_target_only() {
        let mut store = MemoryGlyphStore::new();
        let line = "1:0:0:20:100:180:100";
        let item = ("sample".into(), 0xf0000, "99:0:0:0:0:200:200:bar".into());
        assert!(measure(&store, &item).is_err());
        store.insert("bar", line);
        let doc = measure(&store, &item).unwrap();
        assert_eq!(doc.len(), 2);
        assert_eq!(doc["mincho"]["structure"]["missing_ref_glyphs"], 0);
        assert_eq!(doc["gothic"]["consistency"]["component_reuse_glyphs"], 1);
    }
}

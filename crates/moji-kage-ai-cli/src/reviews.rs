use crate::{parse_codepoint, server::SavedDraftRecord};
use moji_glyph_io::{FontAlignMode, extract_font_glyph_by_codepoint_opts};
use moji_kage_ai::{ReviewRanker, evaluate_kage};
use moji_kage_engine::FontStyle;
use moji_kage_format::{
    GlyphStore,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use std::{collections::BTreeMap, path::Path};

pub fn records(path: &Path) -> Result<BTreeMap<String, SavedDraftRecord>, String> {
    let raw = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut rows = BTreeMap::new();
    for (n, line) in raw.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let row: SavedDraftRecord =
            serde_json::from_str(line).map_err(|e| format!("{}:{}: {e}", path.display(), n + 1))?;
        rows.insert(row.id.clone(), row);
    }
    Ok(rows)
}

/// Editor exports contain the final selection but can omit alternatives and
/// carry stale metrics. Re-render both sides against the same font and store.
pub fn train(
    reviews: &Path,
    drafts: &Path,
    font: &[u8],
    store: &dyn GlyphStore,
    style: FontStyle,
) -> Result<ReviewRanker, String> {
    let choices = records(reviews)?;
    let originals = records(drafts)?;
    let mut pairs = Vec::new();
    let mut used = 0;
    for (id, choice) in choices {
        if choice.reviewer_status != "approved" {
            continue;
        }
        let Some(original) = originals.get(&id) else {
            continue;
        };
        let hex = original
            .provisional_codepoint_hex
            .as_deref()
            .ok_or_else(|| format!("{id}: missing GJ codepoint"))?;
        let cp = parse_codepoint(hex)?;
        if let Some(review_hex) = choice.provisional_codepoint_hex.as_deref()
            && parse_codepoint(review_hex)? != cp
        {
            return Err(format!("{id}: mismatched GJ codepoint"));
        }
        let target = extract_font_glyph_by_codepoint_opts(
            &id,
            font,
            cp,
            FontAlignMode::EmBox,
            Some(original.script_hint),
            false,
        )
        .map_err(|e| format!("{id}: {e}"))?;
        let score = |raw: &str| {
            let glyph = parse_kage_doc(raw).map_err(|e| format!("{id}: {e}"))?;
            let expanded = expand_doc_glyph(&glyph, store, 16);
            if expanded.strokes.is_empty()
                || !expanded.missing_refs.is_empty()
                || expanded.truncated_depth
            {
                return Err(format!("{id}: incomplete KAGE definition"));
            }
            Ok((
                glyph.to_kage_string(),
                evaluate_kage(&target, &glyph, store, style),
            ))
        };
        let (chosen, positive) = score(&choice.kage)?;
        let mut seen = std::collections::HashSet::from([chosen]);
        let start = pairs.len();
        for raw in
            std::iter::once(&original.kage).chain(original.candidates.iter().map(|c| &c.kage))
        {
            let (definition, negative) = score(raw)?;
            if seen.insert(definition) {
                pairs.push((positive.clone(), negative));
            }
        }
        used += usize::from(pairs.len() > start);
    }
    eprintln!(
        "Review ranking: {used} approved glyphs, {} pairs",
        pairs.len()
    );
    ReviewRanker::fit(&pairs)
        .ok_or_else(|| "No approved GJ reviews with distinct draft alternatives".into())
}

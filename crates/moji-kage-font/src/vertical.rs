use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use write_fonts::tables::gsub::{Gsub, SingleSubst, SubstitutionLookup, SubstitutionLookupList};
use write_fonts::tables::layout::{
    CoverageTable, Feature, FeatureList, FeatureRecord, LangSys, Lookup, LookupFlag, Script,
    ScriptList, ScriptRecord,
};
use write_fonts::types::{GlyphId16, Tag};

/// A single vertical alternate glyph substitution (`from_glyph` -> `to_glyph`) for `GSUB` `vert`.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
pub struct VerticalSubstitution {
    pub from_glyph: String,
    pub to_glyph: String,
}

/// OpenType script tags wired to the `vert` feature (strictly ASCII-sorted ascending).
pub const VERT_SCRIPT_TAGS: [[u8; 4]; 6] = [*b"DFLT", *b"cyrl", *b"grek", *b"hani", *b"kana", *b"latn"];

/// Encode an OpenType `VORG` (Vertical Origin) v1.0 table for CFF fonts.
///
/// Overrides are deduplicated and strictly sorted ascending by `glyphIndex`, and entries
/// equal to `default_vert_origin_y` are omitted per the OpenType specification.
pub fn build_vorg_table(default_vert_origin_y: i16, overrides: &[(u16, i16)]) -> Vec<u8> {
    let mut filtered = BTreeMap::new();
    for &(gid, vy) in overrides {
        if vy == default_vert_origin_y {
            filtered.remove(&gid);
        } else {
            filtered.insert(gid, vy);
        }
    }

    let count = u16::try_from(filtered.len()).unwrap_or(u16::MAX);
    let mut out = Vec::with_capacity(8 + usize::from(count) * 4);
    out.extend_from_slice(&1u16.to_be_bytes()); // majorVersion
    out.extend_from_slice(&0u16.to_be_bytes()); // minorVersion
    out.extend_from_slice(&default_vert_origin_y.to_be_bytes());
    out.extend_from_slice(&count.to_be_bytes());
    for (gid, vy) in filtered.into_iter().take(usize::from(count)) {
        out.extend_from_slice(&gid.to_be_bytes());
        out.extend_from_slice(&vy.to_be_bytes());
    }
    out
}

/// Build an OpenType `GSUB` v1.0 table containing optional `jp90` and `vert` `SingleSubst` features.
///
/// `FeatureList` records are strictly ASCII-sorted ascending (`jp90` before `vert`).
/// Wires every present feature across all scripts in [`VERT_SCRIPT_TAGS`] using each script's default `LangSys`.
pub fn build_gsub_table(
    vert_pairs: &BTreeMap<GlyphId16, GlyphId16>,
    jp90_pairs: &BTreeMap<GlyphId16, GlyphId16>,
) -> Option<Gsub> {
    if vert_pairs.is_empty() && jp90_pairs.is_empty() {
        return None;
    }

    fn make_single_lookup(pairs: &BTreeMap<GlyphId16, GlyphId16>) -> SubstitutionLookup {
        let coverage: CoverageTable = pairs.keys().copied().collect();
        let const_delta = pairs
            .iter()
            .map(|(src, dst)| i32::from(dst.to_u16()) - i32::from(src.to_u16()))
            .reduce(|acc, val| if acc == val { acc } else { i32::MAX })
            .and_then(|d| i16::try_from(d).ok());

        let subtable = if let Some(delta) = const_delta {
            SingleSubst::format_1(coverage, delta)
        } else {
            let substitutes: Vec<GlyphId16> = pairs.values().copied().collect();
            SingleSubst::format_2(coverage, substitutes)
        };
        let lookup = Lookup::new(LookupFlag::empty(), vec![subtable]);
        SubstitutionLookup::from(lookup)
    }

    let mut lookups = Vec::new();
    let mut feature_records = Vec::new();
    let mut feature_indices = Vec::new();

    if !jp90_pairs.is_empty() {
        let li = lookups.len() as u16;
        lookups.push(make_single_lookup(jp90_pairs));
        let fi = feature_records.len() as u16;
        feature_records.push(FeatureRecord::new(
            Tag::new(b"jp90"),
            Feature::new(None, vec![li]),
        ));
        feature_indices.push(fi);
    }

    if !vert_pairs.is_empty() {
        let li = lookups.len() as u16;
        lookups.push(make_single_lookup(vert_pairs));
        let fi = feature_records.len() as u16;
        feature_records.push(FeatureRecord::new(
            Tag::new(b"vert"),
            Feature::new(None, vec![li]),
        ));
        feature_indices.push(fi);
    }

    let lookup_list = SubstitutionLookupList::new(lookups);
    let feature_list = FeatureList::new(feature_records);
    let script_records = VERT_SCRIPT_TAGS
        .iter()
        .map(|tag| {
            let lang_sys = LangSys::new(feature_indices.clone());
            ScriptRecord::new(Tag::new(tag), Script::new(Some(lang_sys), Vec::new()))
        })
        .collect();
    let script_list = ScriptList::new(script_records);

    Some(Gsub::new(script_list, feature_list, lookup_list))
}

/// Build an OpenType `GSUB` v1.0 table containing the `vert` feature with a `SingleSubst` lookup.
///
/// Emits `SingleSubstFormat1` when all pairs share a constant `i16` delta, otherwise `SingleSubstFormat2`.
/// Wires `vert` across all scripts in [`VERT_SCRIPT_TAGS`] using each script's default `LangSys`.
pub fn build_gsub_vert_table(pairs: &BTreeMap<GlyphId16, GlyphId16>) -> Option<Gsub> {
    build_gsub_table(pairs, &BTreeMap::new())
}

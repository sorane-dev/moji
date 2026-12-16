//! Clean-room OpenType `GPOS` table builder.
//!
//! Constructs `SinglePos` (Format 1 / Format 2) and `PairPos` (Format 1 / Format 2)
//! lookups for OpenType layout features:
//!
//! - `halt` — alternate half widths (`SinglePos`)
//! - `vhal` — alternate vertical half metrics (`SinglePos`)
//! - `palt` — proportional alternate widths (`SinglePos`)
//! - `vpal` — proportional alternate vertical metrics (`SinglePos`)
//! - `chws` — contextual half-width spacing (`PairPos`)
//! - `vchw` — vertical contextual half-width spacing (`PairPos`)
//! - `kern` — horizontal pair kerning (`PairPos`)
//! - `vkrn` — vertical pair kerning (`PairPos`)

use std::collections::{BTreeMap, BTreeSet};

use write_fonts::tables::gpos::{
    Class1Record, Class2Record, Gpos, PairPos, PairSet, PairValueRecord, PositionLookup,
    PositionLookupList, SinglePos, ValueFormat, ValueRecord,
};
use write_fonts::tables::layout::{
    ClassDef, CoverageTable, Feature, FeatureList, FeatureRecord, LangSys, Lookup, LookupFlag,
    Script, ScriptList, ScriptRecord,
};
use write_fonts::types::{GlyphId16, Tag};

/// OpenType script tags registered in `GPOS.ScriptList` (sorted strictly ascending).
pub const GPOS_SCRIPT_TAGS: [&[u8; 4]; 6] = [b"DFLT", b"cyrl", b"grek", b"hani", b"kana", b"latn"];

/// Design-unit deltas stored in an OpenType `GPOS` `ValueRecord`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct GposValue {
    pub x_placement: i16,
    pub y_placement: i16,
    pub x_advance: i16,
    pub y_advance: i16,
}

impl GposValue {
    /// Creates a new [`GposValue`].
    #[must_use]
    pub const fn new(x_placement: i16, y_placement: i16, x_advance: i16, y_advance: i16) -> Self {
        Self {
            x_placement,
            y_placement,
            x_advance,
            y_advance,
        }
    }

    /// Horizontal advance-only adjustment (used for `kern`, `chws`, and trailing `halt`).
    #[must_use]
    pub const fn x_advance(delta: i16) -> Self {
        Self::new(0, 0, delta, 0)
    }

    /// Vertical advance-only adjustment (used for `vkrn`, `vchw`, and trailing `vhal`).
    #[must_use]
    pub const fn y_advance(delta: i16) -> Self {
        Self::new(0, 0, 0, delta)
    }

    /// Returns `true` if all four value fields are zero.
    #[must_use]
    pub const fn is_zero(self) -> bool {
        self.x_placement == 0 && self.y_placement == 0 && self.x_advance == 0 && self.y_advance == 0
    }

    /// Minimal `ValueFormat` bitmask covering non-zero fields of `self`.
    #[must_use]
    pub fn value_format(self) -> ValueFormat {
        let mut fmt = ValueFormat::empty();
        if self.x_placement != 0 {
            fmt |= ValueFormat::X_PLACEMENT;
        }
        if self.y_placement != 0 {
            fmt |= ValueFormat::Y_PLACEMENT;
        }
        if self.x_advance != 0 {
            fmt |= ValueFormat::X_ADVANCE;
        }
        if self.y_advance != 0 {
            fmt |= ValueFormat::Y_ADVANCE;
        }
        fmt
    }

    /// Converts to a `write_fonts::tables::gpos::ValueRecord` using `explicit_format`.
    #[must_use]
    pub fn to_value_record(self, explicit_format: ValueFormat) -> ValueRecord {
        let mut rec = ValueRecord::new();
        if explicit_format.contains(ValueFormat::X_PLACEMENT) {
            rec = rec.with_x_placement(self.x_placement);
        }
        if explicit_format.contains(ValueFormat::Y_PLACEMENT) {
            rec = rec.with_y_placement(self.y_placement);
        }
        if explicit_format.contains(ValueFormat::X_ADVANCE) {
            rec = rec.with_x_advance(self.x_advance);
        }
        if explicit_format.contains(ValueFormat::Y_ADVANCE) {
            rec = rec.with_y_advance(self.y_advance);
        }
        rec.with_explicit_value_format(explicit_format)
    }
}

/// Single-glyph `GPOS` positioning adjustment (`halt`, `vhal`, `palt`, `vpal`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SinglePosAdjustment {
    pub glyph: String,
    pub value: GposValue,
}

impl SinglePosAdjustment {
    /// Creates a [`SinglePosAdjustment`].
    #[must_use]
    pub fn new(glyph: impl Into<String>, value: GposValue) -> Self {
        Self {
            glyph: glyph.into(),
            value,
        }
    }
}

/// Explicit glyph-pair `GPOS` adjustment (`PairPosFormat1`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PairPosAdjustment {
    pub first: String,
    pub second: String,
    pub first_value: GposValue,
    pub second_value: GposValue,
}

impl PairPosAdjustment {
    /// Creates a [`PairPosAdjustment`] modifying only the first glyph (keeping `vf2 == 0`).
    #[must_use]
    pub fn first_only(
        first: impl Into<String>,
        second: impl Into<String>,
        first_value: GposValue,
    ) -> Self {
        Self {
            first: first.into(),
            second: second.into(),
            first_value,
            second_value: GposValue::default(),
        }
    }

    /// Creates a [`PairPosAdjustment`] with explicit values for both glyphs.
    #[must_use]
    pub fn new(
        first: impl Into<String>,
        second: impl Into<String>,
        first_value: GposValue,
        second_value: GposValue,
    ) -> Self {
        Self {
            first: first.into(),
            second: second.into(),
            first_value,
            second_value,
        }
    }
}

/// Class-pair rule for a [`ClassPairPosTable`] (`PairPosFormat2`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ClassPairPosRule {
    pub class1: u16,
    pub class2: u16,
    pub first_value: GposValue,
    pub second_value: GposValue,
}

impl ClassPairPosRule {
    /// Creates a class-pair rule modifying only the first glyph class (keeping `vf2 == 0`).
    #[must_use]
    pub const fn first_only(class1: u16, class2: u16, first_value: GposValue) -> Self {
        Self {
            class1,
            class2,
            first_value,
            second_value: GposValue::new(0, 0, 0, 0),
        }
    }
}

/// Class-based pair positioning specification compiled into `PairPosFormat2`.
///
/// Class IDs in `class1_glyphs` and `class2_glyphs` must be non-zero (`0` is reserved for the
/// OpenType default class and is populated with zero `ValueRecord`s automatically). Input non-zero
/// class IDs may be sparse; [`build_gpos_table`] remaps active classes densely to `1..=K`.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct ClassPairPosTable {
    pub class1_glyphs: Vec<(String, u16)>,
    pub class2_glyphs: Vec<(String, u16)>,
    pub rules: Vec<ClassPairPosRule>,
}

/// Declarative specification for building an OpenType `GPOS` table.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct GposSpec {
    pub chws_pairs: Vec<PairPosAdjustment>,
    pub chws_classes: Option<ClassPairPosTable>,
    pub halt: Vec<SinglePosAdjustment>,
    pub kern_pairs: Vec<PairPosAdjustment>,
    pub kern_classes: Option<ClassPairPosTable>,
    pub palt: Vec<SinglePosAdjustment>,
    pub vchw_pairs: Vec<PairPosAdjustment>,
    pub vchw_classes: Option<ClassPairPosTable>,
    pub vhal: Vec<SinglePosAdjustment>,
    pub vkrn_pairs: Vec<PairPosAdjustment>,
    pub vkrn_classes: Option<ClassPairPosTable>,
    pub vpal: Vec<SinglePosAdjustment>,
}

impl GposSpec {
    /// Returns `true` when all feature inputs are empty.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.chws_pairs.is_empty()
            && self
                .chws_classes
                .as_ref()
                .is_none_or(|c| c.rules.is_empty())
            && self.halt.is_empty()
            && self.kern_pairs.is_empty()
            && self
                .kern_classes
                .as_ref()
                .is_none_or(|c| c.rules.is_empty())
            && self.palt.is_empty()
            && self.vchw_pairs.is_empty()
            && self
                .vchw_classes
                .as_ref()
                .is_none_or(|c| c.rules.is_empty())
            && self.vhal.is_empty()
            && self.vkrn_pairs.is_empty()
            && self
                .vkrn_classes
                .as_ref()
                .is_none_or(|c| c.rules.is_empty())
            && self.vpal.is_empty()
    }
}

fn push_single_feature(
    lookups: &mut Vec<PositionLookup>,
    features: &mut Vec<(Tag, u16)>,
    tag: &[u8; 4],
    entries: &[SinglePosAdjustment],
    name_to_gid: &BTreeMap<String, u16>,
) {
    if let Some(subtable) = build_single_pos_subtable(entries, name_to_gid) {
        let lookup_idx = lookups.len() as u16;
        lookups.push(PositionLookup::from(Lookup::new(
            LookupFlag::empty(),
            vec![subtable],
        )));
        features.push((Tag::new(tag), lookup_idx));
    }
}

fn push_pair_feature(
    lookups: &mut Vec<PositionLookup>,
    features: &mut Vec<(Tag, u16)>,
    has_pair: &mut bool,
    tag: &[u8; 4],
    pairs: &[PairPosAdjustment],
    classes: Option<&ClassPairPosTable>,
    name_to_gid: &BTreeMap<String, u16>,
) {
    let mut subtables: Vec<PairPos> = Vec::new();
    if let Some(st) = build_pair_pos_format1_subtable(pairs, name_to_gid) {
        subtables.push(st);
    }
    if let Some(tbl) = classes
        && let Some(st) = build_pair_pos_format2_subtable(tbl, name_to_gid)
    {
        subtables.push(st);
    }
    if !subtables.is_empty() {
        *has_pair = true;
        let lookup_idx = lookups.len() as u16;
        lookups.push(PositionLookup::from(Lookup::new(
            LookupFlag::empty(),
            subtables,
        )));
        features.push((Tag::new(tag), lookup_idx));
    }
}

/// Builds an OpenType `GPOS` table from `spec` and a `glyph_name -> gid` map.
///
/// Returns `Some((gpos, max_context))` when at least one non-empty lookup is generated, where
/// `max_context` is `2` when any `PairPos` lookup exists and `1` otherwise. Returns `None` when
/// no valid non-zero adjustments remain after resolving glyph names.
pub fn build_gpos_table(
    spec: &GposSpec,
    name_to_gid: &BTreeMap<String, u16>,
) -> Option<(Gpos, u16)> {
    let mut lookups: Vec<PositionLookup> = Vec::new();
    let mut features: Vec<(Tag, u16)> = Vec::new();
    let mut has_pair = false;

    // Ordered alphabetically by feature tag (chws < halt < kern < palt < vchw < vhal < vkrn < vpal).
    push_pair_feature(
        &mut lookups,
        &mut features,
        &mut has_pair,
        b"chws",
        &spec.chws_pairs,
        spec.chws_classes.as_ref(),
        name_to_gid,
    );
    push_single_feature(
        &mut lookups,
        &mut features,
        b"halt",
        &spec.halt,
        name_to_gid,
    );
    push_pair_feature(
        &mut lookups,
        &mut features,
        &mut has_pair,
        b"kern",
        &spec.kern_pairs,
        spec.kern_classes.as_ref(),
        name_to_gid,
    );
    push_single_feature(
        &mut lookups,
        &mut features,
        b"palt",
        &spec.palt,
        name_to_gid,
    );
    push_pair_feature(
        &mut lookups,
        &mut features,
        &mut has_pair,
        b"vchw",
        &spec.vchw_pairs,
        spec.vchw_classes.as_ref(),
        name_to_gid,
    );
    push_single_feature(
        &mut lookups,
        &mut features,
        b"vhal",
        &spec.vhal,
        name_to_gid,
    );
    push_pair_feature(
        &mut lookups,
        &mut features,
        &mut has_pair,
        b"vkrn",
        &spec.vkrn_pairs,
        spec.vkrn_classes.as_ref(),
        name_to_gid,
    );
    push_single_feature(
        &mut lookups,
        &mut features,
        b"vpal",
        &spec.vpal,
        name_to_gid,
    );

    if lookups.is_empty() {
        return None;
    }

    features.sort_by_key(|(tag, _)| tag.into_bytes());
    let feature_indices: Vec<u16> = (0..features.len() as u16).collect();
    let feature_records: Vec<FeatureRecord> = features
        .into_iter()
        .map(|(tag, lookup_idx)| FeatureRecord::new(tag, Feature::new(None, vec![lookup_idx])))
        .collect();

    let mut script_tags = GPOS_SCRIPT_TAGS;
    script_tags.sort();
    let script_records: Vec<ScriptRecord> = script_tags
        .iter()
        .map(|tag| {
            let lang_sys = LangSys::new(feature_indices.clone());
            ScriptRecord::new(Tag::new(tag), Script::new(Some(lang_sys), Vec::new()))
        })
        .collect();

    let gpos = Gpos::new(
        ScriptList::new(script_records),
        FeatureList::new(feature_records),
        PositionLookupList::new(lookups),
    );
    let max_context = if has_pair { 2 } else { 1 };
    Some((gpos, max_context))
}

fn build_single_pos_subtable(
    entries: &[SinglePosAdjustment],
    name_to_gid: &BTreeMap<String, u16>,
) -> Option<SinglePos> {
    let mut by_gid: BTreeMap<u16, GposValue> = BTreeMap::new();
    for entry in entries {
        if entry.value.is_zero() {
            continue;
        }
        if let Some(&gid) = name_to_gid.get(&entry.glyph) {
            by_gid.insert(gid, entry.value);
        }
    }
    if by_gid.is_empty() {
        return None;
    }

    let mut union_vf = ValueFormat::empty();
    let mut first_val: Option<GposValue> = None;
    let mut all_equal = true;
    for &val in by_gid.values() {
        union_vf |= val.value_format();
        match first_val {
            None => first_val = Some(val),
            Some(first) if first != val => all_equal = false,
            _ => {}
        }
    }

    let coverage: CoverageTable = by_gid.keys().copied().map(GlyphId16::new).collect();
    if all_equal {
        let val = first_val?;
        Some(SinglePos::format_1(
            coverage,
            val.to_value_record(union_vf),
        ))
    } else {
        let records: Vec<ValueRecord> = by_gid
            .values()
            .map(|val| val.to_value_record(union_vf))
            .collect();
        Some(SinglePos::format_2(coverage, records))
    }
}

fn build_pair_pos_format1_subtable(
    pairs: &[PairPosAdjustment],
    name_to_gid: &BTreeMap<String, u16>,
) -> Option<PairPos> {
    let mut by_first: BTreeMap<u16, BTreeMap<u16, (GposValue, GposValue)>> = BTreeMap::new();
    let mut vf1 = ValueFormat::empty();
    let mut vf2 = ValueFormat::empty();

    for pair in pairs {
        if pair.first_value.is_zero() && pair.second_value.is_zero() {
            continue;
        }
        let Some(&gid1) = name_to_gid.get(&pair.first) else {
            continue;
        };
        let Some(&gid2) = name_to_gid.get(&pair.second) else {
            continue;
        };
        vf1 |= pair.first_value.value_format();
        vf2 |= pair.second_value.value_format();
        by_first
            .entry(gid1)
            .or_default()
            .insert(gid2, (pair.first_value, pair.second_value));
    }

    if by_first.is_empty() || (vf1.is_empty() && vf2.is_empty()) {
        return None;
    }

    let coverage: CoverageTable = by_first.keys().copied().map(GlyphId16::new).collect();
    let pair_sets: Vec<PairSet> = by_first
        .into_values()
        .map(|seconds| {
            let records = seconds
                .into_iter()
                .map(|(gid2, (v1, v2))| {
                    PairValueRecord::new(
                        GlyphId16::new(gid2),
                        v1.to_value_record(vf1),
                        v2.to_value_record(vf2),
                    )
                })
                .collect();
            PairSet::new(records)
        })
        .collect();

    Some(PairPos::format_1(coverage, pair_sets))
}

fn build_pair_pos_format2_subtable(
    table: &ClassPairPosTable,
    name_to_gid: &BTreeMap<String, u16>,
) -> Option<PairPos> {
    let mut glyph_c1: BTreeMap<u16, u16> = BTreeMap::new();
    for (name, c1) in &table.class1_glyphs {
        if *c1 == 0 {
            continue;
        }
        if let Some(&gid) = name_to_gid.get(name) {
            glyph_c1.insert(gid, *c1);
        }
    }

    let mut glyph_c2: BTreeMap<u16, u16> = BTreeMap::new();
    for (name, c2) in &table.class2_glyphs {
        if *c2 == 0 {
            continue;
        }
        if let Some(&gid) = name_to_gid.get(name) {
            glyph_c2.insert(gid, *c2);
        }
    }

    if glyph_c1.is_empty() || glyph_c2.is_empty() {
        return None;
    }

    let present_c1: BTreeSet<u16> = glyph_c1.values().copied().collect();
    let present_c2: BTreeSet<u16> = glyph_c2.values().copied().collect();

    let mut active_rules: BTreeMap<(u16, u16), (GposValue, GposValue)> = BTreeMap::new();
    let mut active_c1: BTreeSet<u16> = BTreeSet::new();
    let mut active_c2: BTreeSet<u16> = BTreeSet::new();
    for rule in &table.rules {
        if rule.class1 == 0 || rule.class2 == 0 {
            continue;
        }
        if rule.first_value.is_zero() && rule.second_value.is_zero() {
            continue;
        }
        if !present_c1.contains(&rule.class1) || !present_c2.contains(&rule.class2) {
            continue;
        }
        active_c1.insert(rule.class1);
        active_c2.insert(rule.class2);
        active_rules.insert((rule.class1, rule.class2), (rule.first_value, rule.second_value));
    }

    if active_rules.is_empty() {
        return None;
    }

    // `write-fonts::tables::layout::ClassDef::class_count()` counts distinct class values
    // (including 0), so non-zero class IDs must be remapped densely to `1..=K`.
    let c1_remap: BTreeMap<u16, u16> = active_c1
        .iter()
        .enumerate()
        .map(|(idx, &orig)| (orig, (idx + 1) as u16))
        .collect();
    let c2_remap: BTreeMap<u16, u16> = active_c2
        .iter()
        .enumerate()
        .map(|(idx, &orig)| (orig, (idx + 1) as u16))
        .collect();

    let mut cov_gids: Vec<GlyphId16> = Vec::new();
    let mut def1_items: Vec<(GlyphId16, u16)> = Vec::new();
    for (gid, orig_c1) in glyph_c1 {
        if let Some(&dense_c1) = c1_remap.get(&orig_c1) {
            let gid16 = GlyphId16::new(gid);
            cov_gids.push(gid16);
            def1_items.push((gid16, dense_c1));
        }
    }
    let def2_items: Vec<(GlyphId16, u16)> = glyph_c2
        .into_iter()
        .filter_map(|(gid, orig_c2)| {
            c2_remap
                .get(&orig_c2)
                .map(|&dense_c2| (GlyphId16::new(gid), dense_c2))
        })
        .collect();

    if cov_gids.is_empty() || def2_items.is_empty() {
        return None;
    }

    let mut vf1 = ValueFormat::empty();
    let mut vf2 = ValueFormat::empty();
    for &(v1, v2) in active_rules.values() {
        vf1 |= v1.value_format();
        vf2 |= v2.value_format();
    }
    if vf1.is_empty() && vf2.is_empty() {
        return None;
    }

    let k1 = c1_remap.len();
    let k2 = c2_remap.len();
    let mut matrix: Vec<Vec<(GposValue, GposValue)>> =
        vec![vec![(GposValue::default(), GposValue::default()); k2 + 1]; k1 + 1];
    for ((orig_c1, orig_c2), val) in active_rules {
        let d1 = c1_remap[&orig_c1] as usize;
        let d2 = c2_remap[&orig_c2] as usize;
        matrix[d1][d2] = val;
    }

    let class1_records: Vec<Class1Record> = matrix
        .into_iter()
        .map(|row| {
            let class2_records = row
                .into_iter()
                .map(|(v1, v2)| Class2Record::new(v1.to_value_record(vf1), v2.to_value_record(vf2)))
                .collect();
            Class1Record::new(class2_records)
        })
        .collect();

    let coverage: CoverageTable = cov_gids.into_iter().collect();
    let class_def1: ClassDef = def1_items.into_iter().collect();
    let class_def2: ClassDef = def2_items.into_iter().collect();

    Some(PairPos::format_2(
        coverage,
        class_def1,
        class_def2,
        class1_records,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use read_fonts::tables::gpos::{
        PairPos as ReadPairPos, PositionSubtables, SinglePos as ReadSinglePos,
    };
    use read_fonts::{FontData, FontRead};

    fn roundtrip_gpos(spec: &GposSpec, name_to_gid: &BTreeMap<String, u16>) -> (Vec<u8>, u16) {
        let (gpos, max_ctx) = build_gpos_table(spec, name_to_gid).expect("non-empty GPOS");
        let bytes = write_fonts::dump_table(&gpos).expect("serialize GPOS");
        (bytes, max_ctx)
    }

    #[test]
    fn empty_spec_returns_none() {
        let map = BTreeMap::from([("A".to_string(), 1)]);
        assert!(build_gpos_table(&GposSpec::default(), &map).is_none());

        let zero_only = GposSpec {
            halt: vec![SinglePosAdjustment::new("A", GposValue::default())],
            kern_pairs: vec![PairPosAdjustment::first_only(
                "A",
                "A",
                GposValue::default(),
            )],
            ..GposSpec::default()
        };
        assert!(build_gpos_table(&zero_only, &map).is_none());
    }

    #[test]
    fn single_pos_format1_and_format2_roundtrip_and_order() {
        let map = BTreeMap::from([
            ("open".to_string(), 5),
            ("close".to_string(), 2),
            ("a".to_string(), 9),
            ("i".to_string(), 3),
        ]);
        let spec = GposSpec {
            // Varying values -> Format2 (`palt`)
            palt: vec![
                SinglePosAdjustment::new("a", GposValue::new(-40, 0, -80, 0)),
                SinglePosAdjustment::new("i", GposValue::new(-60, 0, -120, 0)),
            ],
            // Uniform values -> Format1 (`halt`)
            halt: vec![
                SinglePosAdjustment::new("open", GposValue::x_advance(-500)),
                SinglePosAdjustment::new("close", GposValue::x_advance(-500)),
            ],
            ..GposSpec::default()
        };
        let (bytes, max_ctx) = roundtrip_gpos(&spec, &map);
        assert_eq!(max_ctx, 1);

        let gpos = read_fonts::tables::gpos::Gpos::read(FontData::new(&bytes)).unwrap();
        let scripts: Vec<String> = gpos
            .script_list()
            .unwrap()
            .script_records()
            .iter()
            .map(|r| r.script_tag().to_string())
            .collect();
        assert_eq!(
            scripts,
            vec!["DFLT", "cyrl", "grek", "hani", "kana", "latn"]
        );

        let features: Vec<String> = gpos
            .feature_list()
            .unwrap()
            .feature_records()
            .iter()
            .map(|r| r.feature_tag().to_string())
            .collect();
        // Ascending alphabetical order: halt before palt
        assert_eq!(features, vec!["halt", "palt"]);

        let lookups = gpos.lookup_list().unwrap();
        match lookups.lookups().get(0).unwrap().subtables().unwrap() {
            PositionSubtables::Single(subs) => {
                assert!(matches!(subs.get(0).unwrap(), ReadSinglePos::Format1(_)));
            }
            _ => panic!("expected Single lookup"),
        }
        match lookups.lookups().get(1).unwrap().subtables().unwrap() {
            PositionSubtables::Single(subs) => {
                assert!(matches!(subs.get(0).unwrap(), ReadSinglePos::Format2(_)));
            }
            _ => panic!("expected Single lookup"),
        }
    }

    #[test]
    fn pair_pos_format1_sorts_gids_and_keeps_vf2_empty() {
        let map = BTreeMap::from([
            ("V".to_string(), 20),
            ("A".to_string(), 10),
            ("o".to_string(), 30),
        ]);
        let spec = GposSpec {
            kern_pairs: vec![
                PairPosAdjustment::first_only("V", "o", GposValue::x_advance(-45)),
                PairPosAdjustment::first_only("V", "A", GposValue::x_advance(-70)),
                PairPosAdjustment::first_only("A", "V", GposValue::x_advance(-70)),
            ],
            ..GposSpec::default()
        };
        let (bytes, max_ctx) = roundtrip_gpos(&spec, &map);
        assert_eq!(max_ctx, 2);

        let gpos = read_fonts::tables::gpos::Gpos::read(FontData::new(&bytes)).unwrap();
        let lookup = gpos.lookup_list().unwrap().lookups().get(0).unwrap();
        match lookup.subtables().unwrap() {
            PositionSubtables::Pair(subs) => {
                let ReadPairPos::Format1(f1) = subs.get(0).unwrap() else {
                    panic!("expected PairPosFormat1");
                };
                assert!(f1.value_format1().contains(ValueFormat::X_ADVANCE));
                assert!(f1.value_format2().is_empty());
                let cov_gids: Vec<u32> = f1.coverage().unwrap().iter().map(|g| g.to_u32()).collect();
                assert_eq!(cov_gids, vec![10, 20]);
                let pair_set_20 = f1.pair_sets().get(1).unwrap();
                let second_gids: Vec<u16> = pair_set_20
                    .pair_value_records()
                    .iter()
                    .map(|r| r.unwrap().second_glyph().to_u16())
                    .collect();
                assert_eq!(second_gids, vec![10, 30]);
            }
            _ => panic!("expected Pair lookup"),
        }
    }

    #[test]
    fn pair_pos_format2_remaps_sparse_classes_densely() {
        let map = BTreeMap::from([
            ("open1".to_string(), 101),
            ("close1".to_string(), 102),
            ("mid1".to_string(), 103),
            ("unused".to_string(), 104),
        ]);
        // Sparse class IDs (2, 7, 99) + unused class 99 + missing glyph -> dense remapping
        let table = ClassPairPosTable {
            class1_glyphs: vec![
                ("close1".to_string(), 7),
                ("open1".to_string(), 2),
                ("unused".to_string(), 99),
                ("missing".to_string(), 7),
            ],
            class2_glyphs: vec![
                ("open1".to_string(), 10),
                ("mid1".to_string(), 30),
                ("unused".to_string(), 50),
            ],
            rules: vec![
                ClassPairPosRule::first_only(2, 10, GposValue::x_advance(-500)),
                ClassPairPosRule::first_only(7, 10, GposValue::x_advance(-500)),
                ClassPairPosRule::first_only(7, 30, GposValue::x_advance(-250)),
                // Class 99 has zero adjustment -> pruned from dense classes
                ClassPairPosRule::first_only(99, 50, GposValue::default()),
            ],
        };
        let spec = GposSpec {
            chws_classes: Some(table),
            ..GposSpec::default()
        };
        let (bytes, max_ctx) = roundtrip_gpos(&spec, &map);
        assert_eq!(max_ctx, 2);

        let gpos = read_fonts::tables::gpos::Gpos::read(FontData::new(&bytes)).unwrap();
        let lookup = gpos.lookup_list().unwrap().lookups().get(0).unwrap();
        match lookup.subtables().unwrap() {
            PositionSubtables::Pair(subs) => {
                let ReadPairPos::Format2(f2) = subs.get(0).unwrap() else {
                    panic!("expected PairPosFormat2");
                };
                assert_eq!(f2.class1_count(), 3); // {0, 1 (was 2), 2 (was 7)}
                assert_eq!(f2.class2_count(), 3); // {0, 1 (was 10), 2 (was 30)}
                assert!(f2.value_format1().contains(ValueFormat::X_ADVANCE));
                assert!(f2.value_format2().is_empty());
                assert_eq!(f2.class1_records().len(), 3);
                for rec1 in f2.class1_records().iter() {
                    assert_eq!(rec1.unwrap().class2_records().len(), 3);
                }
            }
            _ => panic!("expected Pair lookup"),
        }
    }
}

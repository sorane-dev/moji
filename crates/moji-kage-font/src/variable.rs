//! Shared OpenType Variable Font specifications and variation tables (`fvar`, `avar`, `STAT`, `HVAR`).

use kurbo::BezPath;
use write_fonts::tables::avar::{Avar, AxisValueMap, SegmentMaps};
use write_fonts::tables::fvar::{AxisInstanceArrays, Fvar, InstanceRecord, VariationAxisRecord};
use write_fonts::tables::hvar::Hvar;
use write_fonts::tables::layout::VariationIndex;
use write_fonts::tables::name::{Name, NameRecord};
use write_fonts::tables::stat::{AxisRecord, AxisValue, AxisValueTableFlags, Stat};
use write_fonts::tables::variations::ivs_builder::VariationStoreBuilder;
use write_fonts::tables::variations::{
    DeltaSetIndexMap, ItemVariationData, ItemVariationStore, RegionAxisCoordinates,
    VariationRegion, VariationRegionList,
};
use write_fonts::tables::vvar::Vvar;
use write_fonts::types::{F2Dot14, Fixed, NameId, Tag};

use crate::builder::GlyphEntry;

/// Specification of a continuous OpenType design-variation axis.
#[derive(Debug, Clone)]
pub struct VariationAxisSpec {
    pub tag: [u8; 4],
    pub name_en: String,
    pub name_ja: Option<String>,
    pub min_value: f64,
    pub default_value: f64,
    pub max_value: f64,
}

/// Named instance entry exposed in `fvar` and `STAT`.
#[derive(Debug, Clone)]
pub struct NamedInstanceSpec {
    pub subfamily_en: String,
    pub subfamily_ja: Option<String>,
    pub ps_suffix: String,
    pub coord: f64,
    pub is_default: bool,
    pub stat_elidable: bool,
    pub stat_linked_value: Option<f64>,
}

/// A non-overlapping piecewise-linear master region in normalized axis space (`-1.0..=1.0`).
#[derive(Debug, Clone, Copy)]
pub struct MasterRegion {
    pub start: f32,
    pub peak: f32,
    pub end: f32,
    pub master_index: usize,
}

/// Complete single-axis Variable Font specification shared by `CFF2` and TrueType `gvar` builders.
#[derive(Debug, Clone)]
pub struct VariableFontSpec {
    pub axis: VariationAxisSpec,
    /// `(from_normalized, to_normalized)` piecewise segments for `avar` (after default linear normalization).
    pub avar_mappings: Vec<(f32, f32)>,
    pub instances: Vec<NamedInstanceSpec>,
    pub master_weights: Vec<u16>,
    pub default_master_index: usize,
    pub regions: Vec<MasterRegion>,
    pub ps_name_prefix: Option<String>,
}

impl VariableFontSpec {
    /// Standard single-axis `wght` (`300..400..700`) specification using 4 masters
    /// `[300, 400, 500, 700]` and `avar` mapping `500` (`1/3`) -> exact `13/32 = 0.40625`.
    pub fn default_wght_300_700() -> Self {
        const MED_AVAR_NORM: f32 = 0.40625; // 13/32, exact in F2Dot14 (6656/16384)
        Self {
            axis: VariationAxisSpec {
                tag: *b"wght",
                name_en: "Weight".to_string(),
                name_ja: Some("ウェイト".to_string()),
                min_value: 300.0,
                default_value: 400.0,
                max_value: 700.0,
            },
            avar_mappings: vec![
                (-1.0, -1.0),
                (0.0, 0.0),
                (1.0 / 3.0, MED_AVAR_NORM),
                (1.0, 1.0),
            ],
            instances: vec![
                NamedInstanceSpec {
                    subfamily_en: "Light".to_string(),
                    subfamily_ja: Some("ライト".to_string()),
                    ps_suffix: "Light".to_string(),
                    coord: 300.0,
                    is_default: false,
                    stat_elidable: false,
                    stat_linked_value: None,
                },
                NamedInstanceSpec {
                    subfamily_en: "Regular".to_string(),
                    subfamily_ja: Some("レギュラー".to_string()),
                    ps_suffix: "Regular".to_string(),
                    coord: 400.0,
                    is_default: true,
                    stat_elidable: true,
                    stat_linked_value: Some(700.0),
                },
                NamedInstanceSpec {
                    subfamily_en: "Medium".to_string(),
                    subfamily_ja: Some("ミディアム".to_string()),
                    ps_suffix: "Medium".to_string(),
                    coord: 500.0,
                    is_default: false,
                    stat_elidable: false,
                    stat_linked_value: None,
                },
                NamedInstanceSpec {
                    subfamily_en: "SemiBold".to_string(),
                    subfamily_ja: Some("セミボールド".to_string()),
                    ps_suffix: "SemiBold".to_string(),
                    coord: 600.0,
                    is_default: false,
                    stat_elidable: false,
                    stat_linked_value: None,
                },
                NamedInstanceSpec {
                    subfamily_en: "Bold".to_string(),
                    subfamily_ja: Some("ボールド".to_string()),
                    ps_suffix: "Bold".to_string(),
                    coord: 700.0,
                    is_default: false,
                    stat_elidable: false,
                    stat_linked_value: None,
                },
            ],
            master_weights: vec![300, 400, 500, 700],
            default_master_index: 1,
            regions: vec![
                MasterRegion {
                    start: -1.0,
                    peak: -1.0,
                    end: 0.0,
                    master_index: 0,
                },
                MasterRegion {
                    start: 0.0,
                    peak: MED_AVAR_NORM,
                    end: 1.0,
                    master_index: 2,
                },
                MasterRegion {
                    start: MED_AVAR_NORM,
                    peak: 1.0,
                    end: 1.0,
                    master_index: 3,
                },
            ],
            ps_name_prefix: None,
        }
    }

    pub(crate) fn region_tuples(&self) -> Vec<VariationRegion> {
        self.regions
            .iter()
            .map(|r| {
                VariationRegion::new(vec![RegionAxisCoordinates::new(
                    F2Dot14::from_f32(r.start),
                    F2Dot14::from_f32(r.peak),
                    F2Dot14::from_f32(r.end),
                )])
            })
            .collect()
    }
}

/// A multi-master glyph entry paired with synchronized outlines and advance widths across masters.
#[derive(Debug, Clone)]
pub struct VariableGlyphEntry {
    pub default_entry: GlyphEntry,
    pub master_paths: Vec<BezPath>,
    pub master_advances: Vec<u16>,
}

/// `name` table IDs allocated for a variable font's axis and named instances.
#[derive(Debug, Clone)]
pub struct VariableNameIds {
    pub axis_name_id: NameId,
    pub instance_subfamily_ids: Vec<NameId>,
    pub instance_ps_ids: Vec<NameId>,
}

pub(crate) fn sanitize_ps_prefix(raw: &str) -> String {
    let cleaned: String = raw
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-')
        .collect();
    if cleaned.is_empty() {
        "BunsenVF".to_string()
    } else {
        cleaned.chars().take(48).collect()
    }
}

/// Append `nameID 25` (`VARIATIONS_POSTSCRIPT_NAME_PREFIX`) and sequential `>= 256` axis/instance
/// name records for `spec`, returning the allocated IDs for `fvar` and `STAT`.
pub fn append_variable_name_records(
    name: &mut Name,
    ps_prefix: &str,
    spec: &VariableFontSpec,
) -> VariableNameIds {
    let base_prefix = ps_prefix
        .strip_suffix("-Regular")
        .or_else(|| ps_prefix.strip_suffix("Regular"))
        .unwrap_or(ps_prefix);
    let prefix = spec
        .ps_name_prefix
        .as_deref()
        .map(sanitize_ps_prefix)
        .unwrap_or_else(|| sanitize_ps_prefix(base_prefix));

    name.name_record.retain(|rec| {
        !(rec.name_id == NameId::VARIATIONS_POSTSCRIPT_NAME_PREFIX && rec.platform_id == 3)
    });
    name.name_record.push(NameRecord::new(
        3,
        1,
        0x0409,
        NameId::VARIATIONS_POSTSCRIPT_NAME_PREFIX,
        prefix.clone().into(),
    ));

    let mut next_id: u16 = name
        .name_record
        .iter()
        .map(|r| r.name_id.to_u16())
        .max()
        .unwrap_or(255)
        .max(255)
        .saturating_add(1);

    let axis_name_id = NameId::new(next_id);
    next_id = next_id.saturating_add(1);
    name.name_record.push(NameRecord::new(
        3,
        1,
        0x0409,
        axis_name_id,
        spec.axis.name_en.clone().into(),
    ));
    if let Some(ref ja) = spec.axis.name_ja {
        name.name_record.push(NameRecord::new(
            3,
            1,
            0x0411,
            axis_name_id,
            ja.clone().into(),
        ));
    }

    let mut instance_subfamily_ids = Vec::with_capacity(spec.instances.len());
    let mut instance_ps_ids = Vec::with_capacity(spec.instances.len());
    for inst in &spec.instances {
        let sub_id = NameId::new(next_id);
        next_id = next_id.saturating_add(1);
        name.name_record.push(NameRecord::new(
            3,
            1,
            0x0409,
            sub_id,
            inst.subfamily_en.clone().into(),
        ));
        if let Some(ref ja) = inst.subfamily_ja {
            name.name_record
                .push(NameRecord::new(3, 1, 0x0411, sub_id, ja.clone().into()));
        }

        let ps_id = NameId::new(next_id);
        next_id = next_id.saturating_add(1);
        let suffix: String = inst
            .ps_suffix
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || *c == '-')
            .collect();
        let inst_ps: String = if suffix.is_empty() {
            prefix.clone()
        } else {
            format!("{prefix}-{suffix}").chars().take(63).collect()
        };
        name.name_record
            .push(NameRecord::new(3, 1, 0x0409, ps_id, inst_ps.into()));

        instance_subfamily_ids.push(sub_id);
        instance_ps_ids.push(ps_id);
    }

    name.name_record.sort();
    VariableNameIds {
        axis_name_id,
        instance_subfamily_ids,
        instance_ps_ids,
    }
}

/// Build the OpenType `fvar` table for `spec`.
pub fn build_fvar_table(spec: &VariableFontSpec, name_ids: &VariableNameIds) -> Fvar {
    let axis = VariationAxisRecord::new(
        Tag::new(&spec.axis.tag),
        Fixed::from_f64(spec.axis.min_value),
        Fixed::from_f64(spec.axis.default_value),
        Fixed::from_f64(spec.axis.max_value),
        0,
        name_ids.axis_name_id,
    );
    let instances = spec
        .instances
        .iter()
        .enumerate()
        .map(|(i, inst)| InstanceRecord {
            subfamily_name_id: name_ids.instance_subfamily_ids[i],
            flags: 0,
            coordinates: vec![Fixed::from_f64(inst.coord)],
            post_script_name_id: Some(name_ids.instance_ps_ids[i]),
        })
        .collect();
    Fvar::new(AxisInstanceArrays::new(vec![axis], instances))
}

/// Build the OpenType `avar` table mapping raw linear axis coordinates to non-linear design coordinates.
pub fn build_avar_table(spec: &VariableFontSpec) -> Avar {
    let maps = spec
        .avar_mappings
        .iter()
        .map(|&(from, to)| AxisValueMap::new(F2Dot14::from_f32(from), F2Dot14::from_f32(to)))
        .collect();
    Avar::new(vec![SegmentMaps::new(maps)])
}

/// Build the OpenType `STAT` v1.2 Style Attributes table for `spec`.
pub fn build_stat_table(spec: &VariableFontSpec, name_ids: &VariableNameIds) -> Stat {
    let design_axes = vec![AxisRecord::new(
        Tag::new(&spec.axis.tag),
        name_ids.axis_name_id,
        0,
    )];
    let axis_values = spec
        .instances
        .iter()
        .enumerate()
        .map(|(i, inst)| {
            let sub_id = name_ids.instance_subfamily_ids[i];
            let flags = if inst.stat_elidable {
                AxisValueTableFlags::ELIDABLE_AXIS_VALUE_NAME
            } else {
                AxisValueTableFlags::empty()
            };
            if let Some(linked) = inst.stat_linked_value {
                AxisValue::format_3(
                    0,
                    flags,
                    sub_id,
                    Fixed::from_f64(inst.coord),
                    Fixed::from_f64(linked),
                )
            } else {
                AxisValue::format_1(0, flags, sub_id, Fixed::from_f64(inst.coord))
            }
        })
        .collect();
    Stat::new(design_axes, axis_values, NameId::SUBFAMILY_NAME)
}

/// Build the OpenType `HVAR` Horizontal Metrics Variations table.
pub fn build_hvar_table(
    spec: &VariableFontSpec,
    per_gid_advances: &[Vec<u16>],
) -> Hvar {
    let regions = spec.region_tuples();
    let def_idx = spec.default_master_index;

    let any_nonzero = per_gid_advances.iter().any(|advs| {
        let def_aw = i32::from(advs[def_idx]);
        spec.regions
            .iter()
            .any(|r| i32::from(advs[r.master_index]) != def_aw)
    });

    if !any_nonzero {
        let minimal_region = VariationRegion::new(vec![RegionAxisCoordinates::new(
            F2Dot14::from_f32(-1.0),
            F2Dot14::from_f32(-1.0),
            F2Dot14::from_f32(0.0),
        )]);
        let ivs = ItemVariationStore::new(
            VariationRegionList::new(1, vec![minimal_region]),
            vec![Some(ItemVariationData::new(1, 0, vec![0], vec![0]))],
        );
        let map: DeltaSetIndexMap = [VariationIndex::new(0, 0)].into_iter().collect();
        return Hvar::new(ivs, Some(map), None, None);
    }

    let mut builder = VariationStoreBuilder::new(1);
    let mut temp_ids = Vec::with_capacity(per_gid_advances.len());
    for advs in per_gid_advances {
        let def_aw = i32::from(advs[def_idx]);
        let deltas: Vec<(VariationRegion, i32)> = spec
            .regions
            .iter()
            .zip(&regions)
            .map(|(r, reg)| (reg.clone(), i32::from(advs[r.master_index]) - def_aw))
            .collect();
        temp_ids.push(builder.add_deltas(deltas));
    }

    let (ivs, key_map) = builder.build();
    let adv_map: DeltaSetIndexMap = temp_ids
        .into_iter()
        .map(|id| key_map.get(id).unwrap_or_else(|| VariationIndex::new(0, 0)))
        .collect();
    Hvar::new(ivs, Some(adv_map), None, None)
}

/// Build a minimal zero-delta OpenType `VVAR` Vertical Metrics Variations table.
/// Ensures HarfBuzz 8+ retains `vmtx` vertical advances when variations are active on `CFF2`.
pub fn build_vvar_table() -> Vvar {
    let minimal_region = VariationRegion::new(vec![RegionAxisCoordinates::new(
        F2Dot14::from_f32(-1.0),
        F2Dot14::from_f32(-1.0),
        F2Dot14::from_f32(0.0),
    )]);
    let ivs = ItemVariationStore::new(
        VariationRegionList::new(1, vec![minimal_region]),
        vec![Some(ItemVariationData::new(1, 0, vec![0], vec![0]))],
    );
    let map: DeltaSetIndexMap = [VariationIndex::new(0, 0)].into_iter().collect();
    Vvar::new(ivs, Some(map), None, None, None)
}

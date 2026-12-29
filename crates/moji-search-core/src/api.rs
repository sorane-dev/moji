use serde::{Deserialize, Serialize};

use crate::license::Attribution;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SearchVersion {
    pub publication_key: String,
    pub label: String,
    pub active: u8,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CharacterSummary {
    pub identifier_value: String,
    pub namespace: String,
    pub codepoint: Option<u32>,
    pub hex: String,
    pub char_text: Option<String>,
    pub radical_id: Option<u8>,
    pub stroke_count: Option<u8>,
    pub freq_score: f64,
    pub charset_mask: u32,
    pub jis_level: u8,
    pub license_layer: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub matched_reading: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub matched_reading_type: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub matched_meaning: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SearchListResponse<T> {
    pub publication_key: String,
    pub total: u64,
    pub count: usize,
    pub limit: u32,
    pub offset: u32,
    pub results: Vec<T>,
    pub attribution: Vec<Attribution>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ReadingRow {
    pub reading_type: String,
    pub reading_value: String,
    pub normalized_value: String,
    pub language: String,
    pub match_priority: i32,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct MeaningRow {
    pub meaning_text: String,
    pub language: String,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AdminCodeRow {
    pub system: String,
    pub value: String,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DictRefRow {
    pub dict_code: String,
    pub ref_value: String,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct IvsRow {
    pub base_cp: u32,
    pub vs_cp: u32,
    pub collection: String,
    pub figure_code: String,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShrinkmapRow {
    pub scheme: String,
    pub figure_code: String,
    pub jisx0213_kuten: String,
    pub ucs_codepoint: u32,
    pub remark: Option<String>,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct VariantEdgeRow {
    pub from_value: String,
    pub to_value: String,
    pub kind: String,
    pub directed: u8,
    pub source_key: String,
    pub claim_id: i64,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RadicalRow {
    pub radical_id: u8,
    pub radical_char: String,
    pub stroke_count: u8,
    pub name_ja: String,
    pub name_en: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct IvdCollectionRow {
    pub name: String,
    pub version: Option<String>,
    pub source_url: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RelationRow {
    pub claim_id: i64,
    pub kind: String,
    pub subject_namespace: String,
    pub subject_value: String,
    pub object_namespace: Option<String>,
    pub object_value: Option<String>,
    pub source_key: String,
    pub source_version: String,
    pub artifact: String,
    pub uri: Option<String>,
    pub sha256: String,
    pub locator: String,
    pub terms: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct HansHantRow {
    pub other_value: String,
    pub other_char: Option<String>,
    pub direction: String,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ConfusableRow {
    pub other_value: String,
    pub other_char: Option<String>,
    pub license_layer: String,
}

fn is_zero_u64(v: &u64) -> bool {
    *v == 0
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ComponentElementRow {
    pub element_value: String,
    pub scheme: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unicode_value: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub char_text: Option<String>,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CharacterDetailResponse {
    pub publication_key: String,
    pub namespace: String,
    pub value: String,
    pub summary: Option<CharacterSummary>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub block_name: Option<String>,
    pub readings: Vec<ReadingRow>,
    pub meanings: Vec<MeaningRow>,
    pub admin_codes: Vec<AdminCodeRow>,
    pub dict_refs: Vec<DictRefRow>,
    pub ivs_sequences: Vec<IvsRow>,
    pub shrinkmaps: Vec<ShrinkmapRow>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub reverse_shrinkmaps: Vec<ShrinkmapRow>,
    #[serde(default, skip_serializing_if = "is_zero_u64")]
    pub reverse_shrinkmap_total: u64,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub ids_strings: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub components: Vec<ComponentElementRow>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub hans_hant: Vec<HansHantRow>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub confusables: Vec<ConfusableRow>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stroke_sequence: Option<String>,
    pub relations: Vec<RelationRow>,
    pub cluster: Vec<String>,
    pub variant_edges: Vec<VariantEdgeRow>,
    pub attribution: Vec<Attribution>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct StatsResponse {
    pub publication_key: String,
    pub characters: u64,
    pub readings: u64,
    pub meanings: u64,
    pub admin_codes: u64,
    pub dict_refs: u64,
    pub ids_entries: u64,
    pub components: u64,
    pub ivd_sequences: u64,
    pub shrinkmaps: u64,
    pub variant_edges: u64,
    pub clusters: u64,
    pub attribution: Vec<Attribution>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct IdsRow {
    pub identifier_value: String,
    pub hex: String,
    pub char_text: Option<String>,
    pub ids_string: String,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ComponentCharRow {
    pub parent_namespace: String,
    pub parent_value: String,
    pub scheme: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unicode_value: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub char_text: Option<String>,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ClaimProvenanceResponse {
    pub claim_id: i64,
    pub kind: String,
    pub source_predicate: String,
    pub literal_subject: String,
    pub literal_object: Option<String>,
    pub source_key: String,
    pub source_version: String,
    pub artifact: String,
    pub uri: Option<String>,
    pub sha256: String,
    pub terms: String,
    pub locator: String,
    pub raw_text: String,
    pub publication_status: Option<String>,
    pub review_id: Option<i64>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct GraphNode {
    pub id: String,
    pub label: String,
    pub namespace: String,
    pub char_text: Option<String>,
    pub hop: u8,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct GraphEdge {
    pub from: String,
    pub to: String,
    pub kind: String,
    pub directed: u8,
    pub source_key: String,
    pub claim_id: i64,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct GraphSubgraphResponse {
    pub publication_key: String,
    pub center: String,
    pub max_hops: u8,
    pub nodes: Vec<GraphNode>,
    pub edges: Vec<GraphEdge>,
    pub attribution: Vec<Attribution>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct HentaiganaRow {
    pub mj_code: String,
    pub sound_value: String,
    pub source_kanji_value: Option<String>,
    pub source_kanji_char: Option<String>,
    pub unicode_name: Option<String>,
    pub koseki_code: Option<String>,
    pub gakujutsu_code: Option<String>,
    pub ninjal_url: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub glyph_value: Option<String>,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CodemapBlockRow {
    pub block_id: i64,
    pub block_name: String,
    pub plane: u8,
    pub start_cp: u32,
    pub end_cp: u32,
    pub total: u64,
    pub joyo: u64,
    pub jinmei: u64,
    pub jisx0213: u64,
    pub mj: u64,
    pub gj: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PublicTableInfo {
    pub name: String,
    pub row_count: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TextCheckSubstitute {
    pub scheme: String,
    pub figure_code: String,
    pub target_hex: String,
    pub target_char: Option<String>,
    pub jisx0213_kuten: String,
    pub remark: Option<String>,
    pub license_layer: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TextCheckVariantGroup {
    pub representative: String,
    pub variants: Vec<String>,
    pub positions: Vec<usize>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TextCheckItem {
    pub index: usize,
    pub token: String,
    pub identifier_value: String,
    pub namespace: String,
    pub is_ivs: bool,
    pub is_cjk_or_non_ascii: bool,
    pub charset_mask: u32,
    pub jis_level: u8,
    pub in_jisx0213: bool,
    pub in_joyo: bool,
    pub in_jinmei: bool,
    pub stroke_count: Option<u8>,
    pub radical_id: Option<u8>,
    pub substitutes: Vec<TextCheckSubstitute>,
    pub jis_cluster_candidates: Vec<String>,
    pub suggested_replacement: Option<String>,
    #[serde(default)]
    pub cp932_hex: Option<String>,
    #[serde(default)]
    pub cp932_class: String,
    #[serde(default)]
    pub cp932_label: String,
    #[serde(default)]
    pub is_surrogate: bool,
    #[serde(default)]
    pub is_pua: bool,
    #[serde(default)]
    pub norm_change: Option<String>,
    #[serde(default)]
    pub is_jp90_diff: bool,
    #[serde(default)]
    pub jp90_jis_cell: Option<String>,
    #[serde(default)]
    pub ivs_collections: Vec<String>,
    #[serde(default)]
    pub invisible_label: Option<String>,
    #[serde(default)]
    pub warnings: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TextCheckSummary {
    pub total_tokens: usize,
    pub non_ascii_tokens: usize,
    pub joyo_count: usize,
    pub jinmei_count: usize,
    pub jisx0213_count: usize,
    pub outside_jisx0213_count: usize,
    pub ivs_count: usize,
    pub with_substitute_count: usize,
    #[serde(default)]
    pub truncated: bool,
    #[serde(default)]
    pub cp932_unsupported_count: usize,
    #[serde(default)]
    pub cp932_vendor_count: usize,
    #[serde(default)]
    pub cp932_non_roundtrip_count: usize,
    #[serde(default)]
    pub norm_change_count: usize,
    #[serde(default)]
    pub surrogate_count: usize,
    #[serde(default)]
    pub jp90_diff_count: usize,
    #[serde(default)]
    pub invisible_count: usize,
    #[serde(default)]
    pub variant_mix_group_count: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TextCheckResponse {
    pub publication_key: String,
    pub input: String,
    pub converted_text: String,
    pub summary: TextCheckSummary,
    pub items: Vec<TextCheckItem>,
    pub attribution: Vec<Attribution>,
    #[serde(default)]
    pub profile: String,
    #[serde(default)]
    pub variant_mixes: Vec<TextCheckVariantGroup>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SuggestItem {
    pub kind: String,
    pub value: String,
    pub display: String,
    pub subtitle: String,
    pub href: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SuggestResponse {
    pub publication_key: String,
    pub query: String,
    pub items: Vec<SuggestItem>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RadicalSummaryRow {
    pub radical_id: u8,
    pub radical_char: String,
    pub stroke_count: u8,
    pub name_ja: String,
    pub name_en: String,
    pub char_count: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PublicationDiffResponse {
    pub identifier_namespace: String,
    pub identifier_value: String,
    pub from_version: String,
    pub to_version: String,
    pub added_relations: Vec<RelationRow>,
    pub removed_relations: Vec<RelationRow>,
    pub unchanged_relation_count: usize,
    pub added_cluster_members: Vec<String>,
    pub removed_cluster_members: Vec<String>,
    pub unchanged_cluster_count: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShrinkmapLookupResponse {
    pub publication_key: String,
    pub query: String,
    pub forward: Vec<ShrinkmapRow>,
    pub reverse: Vec<ShrinkmapRow>,
    pub reverse_total: u64,
    pub attribution: Vec<Attribution>,
}


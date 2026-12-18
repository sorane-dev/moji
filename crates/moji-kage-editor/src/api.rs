use std::collections::HashMap;

use gloo_net::http::Request;
use moji_glyph_io::ScriptHint;
use moji_kage_ai::QualityReport;
use moji_kage_engine::FontStyle;
use serde::Deserialize;

use crate::state::{CandidateView, ComponentSearchHit, MissingQueueItem};

#[derive(Debug, Deserialize)]
pub struct MissingListResponse {
    pub total: usize,
    pub items: Vec<MissingQueueItem>,
}

#[derive(Debug, Deserialize)]
pub struct GjDetailResponse {
    pub entry: MissingQueueItem,
    pub target_png_data_url: Option<String>,
    pub ink_128_b64: String,
    pub script_hint: ScriptHint,
    pub draft: Option<SavedDraftDto>,
    pub dependencies: HashMap<String, String>,
}

#[derive(Debug, Deserialize)]
#[allow(dead_code)]
pub struct SavedDraftDto {
    pub note: Option<String>,
    pub kage: String,
    pub reviewer_status: String,
    pub quality: QualityReport,
    pub source_reference: Option<String>,
    pub strategy: Option<String>,
    pub candidates: Vec<CandidateView>,
}

#[derive(Debug, Deserialize)]
pub struct GwSearchResponse {
    pub items: Vec<ComponentSearchHit>,
}

#[derive(Debug, Deserialize)]
#[allow(dead_code)]
pub struct GwComponentResponse {
    pub name: String,
    pub kage: String,
    pub dependencies: HashMap<String, String>,
}

#[derive(Debug, Deserialize)]
#[allow(dead_code)]
pub struct DeriveResponse {
    pub result: DeriveResultDto,
    pub dependencies: HashMap<String, String>,
    pub target_png_data_url: Option<String>,
    pub ink_128_b64: String,
}

#[derive(Debug, Deserialize)]
#[allow(dead_code)]
pub struct DeriveResultDto {
    pub target_id: String,
    pub script_hint: ScriptHint,
    pub best: CandidateView,
    pub alternatives: Vec<CandidateView>,
    pub elapsed_ms: u64,
}

pub async fn fetch_missing_gj(
    offset: usize,
    limit: usize,
    filter: &str,
) -> Result<MissingListResponse, String> {
    let url = format!(
        "/api/gj/missing?offset={offset}&limit={limit}&filter={}",
        js_sys::encode_uri_component(filter)
    );
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<MissingListResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn fetch_gj_detail(figure_name: &str) -> Result<GjDetailResponse, String> {
    let url = format!("/api/gj/{}", js_sys::encode_uri_component(figure_name));
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<GjDetailResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn search_components(query: &str) -> Result<GwSearchResponse, String> {
    let url = format!(
        "/api/glyphwiki/search?q={}&limit=24",
        js_sys::encode_uri_component(query)
    );
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<GwSearchResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn fetch_component(name: &str) -> Result<GwComponentResponse, String> {
    let url = format!(
        "/api/glyphwiki/component/{}",
        js_sys::encode_uri_component(name)
    );
    let resp = Request::get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<GwComponentResponse>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn post_derive_gj_or_ink(
    id: &str,
    gj_name: Option<&str>,
    ink_128_b64: Option<&str>,
    script_hint: ScriptHint,
    style: FontStyle,
) -> Result<DeriveResponse, String> {
    let body = serde_json::json!({
        "id": id,
        "gj_name": gj_name,
        "ink_128_b64": ink_128_b64,
        "script_hint": script_hint,
        "style": style,
        "top_k": 5,
    });
    let resp = Request::post("/api/derive")
        .json(&body)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<DeriveResponse>()
        .await
        .map_err(|e| e.to_string())
}

#[allow(clippy::too_many_arguments)]
pub async fn post_save_draft(
    id: &str,
    kage: &str,
    reviewer_status: &str,
    note: &str,
    quality: Option<&QualityReport>,
    figure_name: Option<&str>,
    cp_hex: Option<&str>,
    script_hint: ScriptHint,
) -> Result<(), String> {
    let url = format!("/api/drafts/{}", js_sys::encode_uri_component(id));
    let body = serde_json::json!({
        "kage": kage,
        "reviewer_status": reviewer_status,
        "note": note,
        "quality": quality,
        "figure_name": figure_name,
        "provisional_codepoint_hex": cp_hex,
        "script_hint": script_hint,
    });
    let resp = Request::post(&url)
        .json(&body)
        .map_err(|e| e.to_string())?
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    Ok(())
}

#[derive(Debug, Clone, Deserialize)]
#[allow(dead_code)]
pub struct StaticShowcaseItem {
    pub figure_name: String,
    pub glyphwiki_name: String,
    pub provisional_codepoint_hex: String,
    pub script_hint: ScriptHint,
    pub curve_ratio: f32,
    pub repertoire_pdf_page: u32,
    pub encoding_pdf_page: u32,
    pub reviewer_status: String,
    pub kage: String,
    pub quality: QualityReport,
    pub source_reference: Option<String>,
    pub strategy: Option<String>,
    #[serde(default)]
    pub candidates: Vec<CandidateView>,
    #[serde(default)]
    pub ref_png_data_url: String,
}

#[derive(Debug, Clone, Deserialize)]
#[allow(dead_code)]
pub struct StaticShowcasePack {
    pub generated_phase: String,
    pub total_missing_gj: usize,
    pub items: Vec<StaticShowcaseItem>,
    pub dependencies: HashMap<String, String>,
}

pub async fn fetch_static_showcase() -> Result<StaticShowcasePack, String> {
    let resp = Request::get("./gj-showcase.json")
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<StaticShowcasePack>()
        .await
        .map_err(|e| e.to_string())
}

pub async fn fetch_static_catalog() -> Result<StaticShowcasePack, String> {
    let resp = Request::get("./gj-catalog.json")
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.ok() {
        return Err(format!("HTTP {}", resp.status()));
    }
    resp.json::<StaticShowcasePack>()
        .await
        .map_err(|e| e.to_string())
}

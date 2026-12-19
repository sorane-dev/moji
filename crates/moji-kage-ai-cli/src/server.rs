use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::File;
use std::io::{BufWriter, Write};
use std::path::PathBuf;
use std::sync::{Arc, RwLock};

use axum::extract::{Path as AxumPath, Query, State};
use axum::http::StatusCode;
use axum::response::IntoResponse;
use axum::routing::{get, post};
use axum::{Json, Router};
use base64::{Engine as _, engine::general_purpose::STANDARD as BASE64};
use moji_glyph_io::{
    FontAlignMode, GjAuditEntry, ScriptHint, TargetGlyph, build_target_glyph,
    extract_font_glyph_by_codepoint_opts, load_image_bytes,
};
use moji_kage_ai::neural::{GlyphEncoderNet, KageStrokeNet};
use moji_kage_ai::{
    DerivationResult, DerivedCandidate, GlyphIndex, HybridKageDeriver, QualityReport, TriageStatus,
};
use moji_kage_engine::FontStyle;
use moji_kage_format::doc::{KageEntry, parse_kage_lossy};
use moji_kage_format::{GlyphStore as ComponentStore, MemoryGlyphStore as MemoryComponentStore};
use serde::{Deserialize, Serialize};
use tower_http::cors::CorsLayer;
use tower_http::services::{ServeDir, ServeFile};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SavedDraftRecord {
    pub id: String,
    pub figure_name: Option<String>,
    pub provisional_codepoint_hex: Option<String>,
    pub script_hint: ScriptHint,
    pub kage: String,
    pub reviewer_status: String, // "ai_draft" | "approved" | "needs_review" | "abstain"
    pub note: Option<String>,
    pub quality: QualityReport,
    pub source_reference: Option<String>,
    pub strategy: Option<String>,
    pub candidates: Vec<DerivedCandidate>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExportManifestItem {
    pub id: String,
    pub glyphwiki_name: String,
    pub provisional_codepoint_hex: Option<String>,
    pub script_hint: ScriptHint,
    pub reviewer_status: String,
    pub quality: QualityReport,
    pub source_reference: Option<String>,
    pub strategy: Option<String>,
    pub dependencies: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExportBundle {
    pub exported_count: usize,
    pub dependency_count: usize,
    pub unresolved_dependencies: Vec<String>,
    pub dump_text: String,
    pub manifest: Vec<ExportManifestItem>,
}

pub fn canonical_gj_glyphwiki_name(id: &str) -> String {
    let trimmed = id.trim();
    if trimmed.len() > 2
        && trimmed[..2].eq_ignore_ascii_case("gj")
        && trimmed[2..].bytes().all(|b| b.is_ascii_digit())
    {
        format!("jgj-{}", &trimmed[2..])
    } else {
        trimmed.to_lowercase()
    }
}

pub fn draft_matches_min_status(rec: &SavedDraftRecord, min_status: &str) -> bool {
    match min_status.trim().to_ascii_lowercase().as_str() {
        "approved" | "" => rec.reviewer_status == "approved",
        "high_confidence" => {
            rec.reviewer_status == "approved"
                || rec.reviewer_status == "high_confidence"
                || rec.quality.status == TriageStatus::HighConfidence
        }
        "needs_review" => rec.reviewer_status != "abstain",
        "all" => true,
        _ => rec.reviewer_status == "approved",
    }
}

pub fn collect_export_bundle(
    drafts: &[SavedDraftRecord],
    store: &dyn ComponentStore,
    min_status: &str,
) -> ExportBundle {
    let mut selected_map: BTreeMap<String, SavedDraftRecord> = BTreeMap::new();
    for rec in drafts {
        if draft_matches_min_status(rec, min_status) {
            let gw_name = canonical_gj_glyphwiki_name(&rec.id);
            selected_map.insert(gw_name, rec.clone());
        }
    }

    let top_names: HashSet<String> = selected_map.keys().cloned().collect();
    let mut dep_rows: BTreeMap<String, String> = BTreeMap::new();
    let mut unresolved_set: HashSet<String> = HashSet::new();
    let mut manifest = Vec::with_capacity(selected_map.len());

    for (gw_name, rec) in &selected_map {
        let mut item_deps: HashSet<String> = HashSet::new();
        let mut visited: HashSet<String> = HashSet::new();
        visited.insert(gw_name.clone());
        let mut stack = vec![rec.kage.clone()];

        while let Some(cur_kage) = stack.pop() {
            let (parsed, _) = parse_kage_lossy(&cur_kage);
            for entry in parsed.entries {
                if let KageEntry::Component(c) = entry {
                    item_deps.insert(c.name.clone());
                    if !visited.insert(c.name.clone()) {
                        continue;
                    }
                    if let Some(top_rec) = selected_map.get(&c.name) {
                        stack.push(top_rec.kage.clone());
                    } else if let Some(def) = store.get(&c.name) {
                        if !top_names.contains(&c.name) {
                            dep_rows
                                .entry(c.name.clone())
                                .or_insert_with(|| def.to_string());
                        }
                        stack.push(def.to_string());
                    } else {
                        unresolved_set.insert(c.name.clone());
                    }
                }
            }
        }

        let mut item_deps_sorted: Vec<String> = item_deps.into_iter().collect();
        item_deps_sorted.sort();
        manifest.push(ExportManifestItem {
            id: rec.id.clone(),
            glyphwiki_name: gw_name.clone(),
            provisional_codepoint_hex: rec.provisional_codepoint_hex.clone(),
            script_hint: rec.script_hint,
            reviewer_status: rec.reviewer_status.clone(),
            quality: rec.quality.clone(),
            source_reference: rec.source_reference.clone(),
            strategy: rec.strategy.clone(),
            dependencies: item_deps_sorted,
        });
    }

    let mut unresolved_dependencies: Vec<String> = unresolved_set.into_iter().collect();
    unresolved_dependencies.sort();

    let mut dump_text = String::from("name | related | data\n-----+---------+-----\n");
    for (gw_name, rec) in &selected_map {
        dump_text.push_str(&format!("{gw_name} | u3013 | {}\n", rec.kage.trim()));
    }
    for (dep_name, dep_kage) in &dep_rows {
        dump_text.push_str(&format!("{dep_name} | u3013 | {}\n", dep_kage.trim()));
    }

    ExportBundle {
        exported_count: manifest.len(),
        dependency_count: dep_rows.len(),
        unresolved_dependencies,
        dump_text,
        manifest,
    }
}

pub struct ServerState {
    pub index: GlyphIndex,
    pub store: MemoryComponentStore,
    pub acgjm_ttf: Option<Vec<u8>>,
    pub missing_gj: Vec<GjAuditEntry>,
    pub drafts_path: PathBuf,
    pub drafts: RwLock<HashMap<String, SavedDraftRecord>>,
    pub encoder_net: Option<Arc<GlyphEncoderNet>>,
    pub stroke_net: Option<Arc<KageStrokeNet>>,
}

pub fn load_drafts_jsonl(path: &std::path::Path) -> HashMap<String, SavedDraftRecord> {
    let mut map = HashMap::new();
    let Ok(raw) = std::fs::read_to_string(path) else {
        return map;
    };
    for line in raw.lines() {
        let t = line.trim();
        if t.is_empty() {
            continue;
        }
        if let Ok(rec) = serde_json::from_str::<SavedDraftRecord>(t) {
            map.insert(rec.id.clone(), rec);
        }
    }
    map
}

pub fn persist_drafts_jsonl(
    path: &std::path::Path,
    map: &HashMap<String, SavedDraftRecord>,
) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let mut items: Vec<&SavedDraftRecord> = map.values().collect();
    items.sort_by(|a, b| a.id.cmp(&b.id));
    let mut tmp_os = path.as_os_str().to_os_string();
    tmp_os.push(".tmp");
    let tmp_path = std::path::PathBuf::from(tmp_os);
    {
        let f = File::create(&tmp_path)?;
        let mut w = BufWriter::new(f);
        for rec in items {
            let line = serde_json::to_string(rec)
                .map_err(std::io::Error::other)?;
            writeln!(w, "{line}")?;
        }
        w.flush()?;
    }
    std::fs::rename(&tmp_path, path)
}

async fn log_req(
    req: axum::extract::Request,
    next: axum::middleware::Next,
) -> axum::response::Response {
    let method = req.method().clone();
    let uri = req.uri().clone();
    let res = next.run(req).await;
    eprintln!("[http] {} {} -> {}", method, uri, res.status());
    res
}

pub fn build_router(state: Arc<ServerState>, dist_dir: Option<PathBuf>) -> Router {
    let api = Router::new()
        .route("/api/health", get(handle_health))
        .route("/api/gj/missing", get(handle_gj_missing))
        .route("/api/gj/{figure_name}", get(handle_gj_detail))
        .route("/api/glyphwiki/search", get(handle_gw_search))
        .route("/api/glyphwiki/component/{name}", get(handle_gw_component))
        .route("/api/derive", post(handle_derive))
        .route("/api/drafts/{id}", post(handle_save_draft))
        .route("/api/export", get(handle_export))
        .with_state(state)
        .layer(CorsLayer::permissive())
        .layer(axum::middleware::from_fn(log_req));

    if let Some(dist) = dist_dir {
        let index_html = dist.join("index.html");
        let service = ServeDir::new(&dist).fallback(ServeFile::new(index_html));
        api.fallback_service(service)
    } else {
        api
    }
}

#[derive(Deserialize)]
struct ExportQuery {
    min_status: Option<String>,
}

async fn handle_export(
    State(state): State<Arc<ServerState>>,
    Query(q): Query<ExportQuery>,
) -> impl IntoResponse {
    let min_status = q.min_status.as_deref().unwrap_or("approved");
    let drafts_vec: Vec<SavedDraftRecord> = {
        let map = state.drafts.read().unwrap();
        map.values().cloned().collect()
    };
    let bundle = collect_export_bundle(&drafts_vec, &state.store, min_status);
    Json(bundle)
}

async fn handle_health(State(state): State<Arc<ServerState>>) -> impl IntoResponse {
    let drafts_count = state.drafts.read().map(|d| d.len()).unwrap_or(0);
    Json(serde_json::json!({
        "ok": true,
        "index_entries": state.index.entries.len(),
        "store_entries": state.store.len(),
        "missing_gj_count": state.missing_gj.len(),
        "drafts_count": drafts_count,
        "has_acgjm_ttf": state.acgjm_ttf.is_some(),
        "has_encoder_net": state.encoder_net.is_some(),
        "has_stroke_net": state.stroke_net.is_some(),
    }))
}

#[derive(Deserialize)]
struct MissingQuery {
    offset: Option<usize>,
    limit: Option<usize>,
    filter: Option<String>,
    status: Option<String>,
}

#[derive(Serialize)]
struct MissingQueueItem {
    figure_name: String,
    glyphwiki_name: String,
    provisional_codepoint_hex: String,
    script_hint: ScriptHint,
    curve_ratio: f32,
    repertoire_pdf_page: u32,
    encoding_pdf_page: u32,
    reviewer_status: Option<String>,
    draft_iou: Option<f32>,
    draft_kage: Option<String>,
}

async fn handle_gj_missing(
    State(state): State<Arc<ServerState>>,
    Query(q): Query<MissingQuery>,
) -> impl IntoResponse {
    let offset = q.offset.unwrap_or(0);
    let limit = q.limit.unwrap_or(50).min(200);
    let filter_lc = q.filter.unwrap_or_default().trim().to_lowercase();
    let status_filter = q.status.unwrap_or_default().trim().to_lowercase();
    let drafts = state.drafts.read().unwrap();

    let mut matched = Vec::new();
    for g in &state.missing_gj {
        if !filter_lc.is_empty()
            && !g.figure_name.to_lowercase().contains(&filter_lc)
            && !g
                .provisional_codepoint_hex
                .to_lowercase()
                .contains(&filter_lc)
        {
            continue;
        }
        let draft = drafts.get(&g.figure_name);
        if !status_filter.is_empty() {
            let st = draft
                .map(|d| d.reviewer_status.as_str())
                .unwrap_or("unprocessed");
            if st != status_filter {
                continue;
            }
        }
        matched.push(MissingQueueItem {
            figure_name: g.figure_name.clone(),
            glyphwiki_name: g.glyphwiki_name.clone(),
            provisional_codepoint_hex: g.provisional_codepoint_hex.clone(),
            script_hint: g.script_hint,
            curve_ratio: g.curve_ratio,
            repertoire_pdf_page: g.repertoire_pdf_page,
            encoding_pdf_page: g.encoding_pdf_page,
            reviewer_status: draft.map(|d| d.reviewer_status.clone()),
            draft_iou: draft.map(|d| d.quality.iou),
            draft_kage: draft.map(|d| d.kage.clone()),
        });
    }

    let total = matched.len();
    let items: Vec<MissingQueueItem> = matched.into_iter().skip(offset).take(limit).collect();
    Json(serde_json::json!({
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": items,
    }))
}

fn collect_dependencies_for_kage(
    kage: &str,
    store: &dyn ComponentStore,
    out: &mut HashMap<String, String>,
    visited: &mut HashSet<String>,
    depth: usize,
) {
    if depth >= 12 {
        return;
    }
    let (parsed, _) = parse_kage_lossy(kage);
    for entry in parsed.entries {
        if let KageEntry::Component(c) = entry {
            if !visited.insert(c.name.clone()) {
                continue;
            }
            if let Some(def) = store.get(&c.name) {
                out.insert(c.name.clone(), def.to_string());
                collect_dependencies_for_kage(def, store, out, visited, depth + 1);
            }
        }
    }
}

fn encode_ink128_b64(target: &TargetGlyph) -> String {
    let bytes: Vec<u8> = target
        .features_128
        .ink
        .iter()
        .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
        .collect();
    BASE64.encode(bytes)
}

async fn handle_gj_detail(
    State(state): State<Arc<ServerState>>,
    AxumPath(figure_name): AxumPath<String>,
) -> impl IntoResponse {
    let Some(entry) = state
        .missing_gj
        .iter()
        .find(|g| g.figure_name.eq_ignore_ascii_case(&figure_name))
        .cloned()
    else {
        return (
            StatusCode::NOT_FOUND,
            Json(serde_json::json!({"error": "GJ figure_name not found in missing queue"})),
        );
    };

    let Some(ttf) = state.acgjm_ttf.as_deref() else {
        return (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(serde_json::json!({"error": "acgjm.ttf not loaded on server"})),
        );
    };

    let target = match extract_font_glyph_by_codepoint_opts(
        &entry.figure_name,
        ttf,
        entry.provisional_codepoint,
        FontAlignMode::EmBox,
        Some(entry.script_hint),
        true,
    ) {
        Ok(t) => t,
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(serde_json::json!({"error": e.to_string()})),
            );
        }
    };

    let existing_draft = state
        .drafts
        .read()
        .ok()
        .and_then(|d| d.get(&entry.figure_name).cloned());

    let mut deps = HashMap::new();
    let mut visited = HashSet::new();
    if let Some(ref d) = existing_draft {
        collect_dependencies_for_kage(&d.kage, &state.store, &mut deps, &mut visited, 0);
        for c in &d.candidates {
            collect_dependencies_for_kage(&c.kage, &state.store, &mut deps, &mut visited, 0);
        }
    }

    (
        StatusCode::OK,
        Json(serde_json::json!({
            "entry": entry,
            "target_png_data_url": target.preview_png_data_url,
            "ink_128_b64": encode_ink128_b64(&target),
            "script_hint": target.script_hint,
            "curve_ratio": target.curve_ratio,
            "draft": existing_draft,
            "dependencies": deps,
        })),
    )
}

#[derive(Deserialize)]
struct SearchQuery {
    q: Option<String>,
    limit: Option<usize>,
}

async fn handle_gw_search(
    State(state): State<Arc<ServerState>>,
    Query(q): Query<SearchQuery>,
) -> impl IntoResponse {
    let query = q.q.unwrap_or_default();
    let limit = q.limit.unwrap_or(24).min(80);
    let hits = state.index.search_by_name(&query, limit);
    let items: Vec<_> = hits
        .into_iter()
        .map(|e| {
            serde_json::json!({
                "name": e.name,
                "category": e.category,
                "kage": e.kage,
                "stroke_count": e.stroke_count,
            })
        })
        .collect();
    Json(serde_json::json!({ "items": items }))
}

async fn handle_gw_component(
    State(state): State<Arc<ServerState>>,
    AxumPath(name): AxumPath<String>,
) -> impl IntoResponse {
    let Some(kage) = state.store.get(&name) else {
        return (
            StatusCode::NOT_FOUND,
            Json(serde_json::json!({"error": format!("component `{name}` not found")})),
        );
    };
    let mut deps = HashMap::new();
    let mut visited = HashSet::new();
    visited.insert(name.clone());
    deps.insert(name.clone(), kage.to_string());
    collect_dependencies_for_kage(kage, &state.store, &mut deps, &mut visited, 0);
    (
        StatusCode::OK,
        Json(serde_json::json!({
            "name": name,
            "kage": kage,
            "dependencies": deps,
        })),
    )
}

#[derive(Deserialize)]
struct DeriveRequest {
    id: Option<String>,
    gj_name: Option<String>,
    image_base64: Option<String>,
    ink_128_b64: Option<String>,
    font_base64: Option<String>,
    codepoint: Option<u32>,
    script_hint: Option<ScriptHint>,
    style: Option<FontStyle>,
    top_k: Option<usize>,
}

async fn handle_derive(
    State(state): State<Arc<ServerState>>,
    Json(req): Json<DeriveRequest>,
) -> impl IntoResponse {
    let target_res: Result<TargetGlyph, String> = if let Some(ref gj_name) = req.gj_name {
        let Some(entry) = state
            .missing_gj
            .iter()
            .find(|g| g.figure_name.eq_ignore_ascii_case(gj_name))
        else {
            return (
                StatusCode::NOT_FOUND,
                Json(serde_json::json!({"error": "GJ figure not found"})),
            );
        };
        let Some(ttf) = state.acgjm_ttf.as_deref() else {
            return (
                StatusCode::SERVICE_UNAVAILABLE,
                Json(serde_json::json!({"error": "acgjm.ttf unavailable"})),
            );
        };
        extract_font_glyph_by_codepoint_opts(
            &entry.figure_name,
            ttf,
            entry.provisional_codepoint,
            FontAlignMode::EmBox,
            req.script_hint.or(Some(entry.script_hint)),
            true,
        )
        .map_err(|e| e.to_string())
    } else if let Some(ref ink_b64) = req.ink_128_b64 {
        match BASE64.decode(ink_b64.trim()) {
            Ok(bytes) if bytes.len() == 128 * 128 => {
                let ink: Vec<f32> = bytes.into_iter().map(|b| b as f32 / 255.0).collect();
                Ok(build_target_glyph(
                    req.id.as_deref().unwrap_or("canvas-target"),
                    ink,
                    req.script_hint.unwrap_or(ScriptHint::Unknown),
                    0.4,
                    1,
                    true,
                ))
            }
            _ => Err("invalid ink_128_b64".into()),
        }
    } else if let Some(ref img_b64) = req.image_base64 {
        let stripped = img_b64
            .split_once(',')
            .map(|(_, b)| b)
            .unwrap_or(img_b64.as_str());
        match BASE64.decode(stripped.trim()) {
            Ok(bytes) => load_image_bytes(
                req.id.as_deref().unwrap_or("uploaded-image"),
                &bytes,
                req.script_hint.unwrap_or(ScriptHint::Unknown),
            )
            .map_err(|e| e.to_string()),
            Err(e) => Err(e.to_string()),
        }
    } else if let (Some(font_b64), Some(cp)) = (req.font_base64.as_ref(), req.codepoint) {
        let stripped = font_b64
            .split_once(',')
            .map(|(_, b)| b)
            .unwrap_or(font_b64.as_str());
        match BASE64.decode(stripped.trim()) {
            Ok(bytes) => extract_font_glyph_by_codepoint_opts(
                req.id.as_deref().unwrap_or("uploaded-font"),
                &bytes,
                cp,
                FontAlignMode::EmBox,
                req.script_hint,
                true,
            )
            .map_err(|e| e.to_string()),
            Err(e) => Err(e.to_string()),
        }
    } else {
        Err("specify gj_name, ink_128_b64, image_base64, or font_base64+codepoint".into())
    };

    let target = match target_res {
        Ok(t) => t,
        Err(msg) => {
            return (
                StatusCode::BAD_REQUEST,
                Json(serde_json::json!({"error": msg})),
            );
        }
    };

    let style = req.style.unwrap_or(FontStyle::Mincho);
    let mut deriver = HybridKageDeriver::new(&state.index, &state.store, style);
    if let Some(ref enc) = state.encoder_net {
        deriver.encoder_net = Some(enc.as_ref());
    }
    if let Some(ref snet) = state.stroke_net {
        deriver.stroke_net = Some(snet.as_ref());
    }
    let result: DerivationResult = deriver.derive(&target, req.top_k.unwrap_or(5));

    let mut deps = HashMap::new();
    let mut visited = HashSet::new();
    collect_dependencies_for_kage(&result.best.kage, &state.store, &mut deps, &mut visited, 0);
    for alt in &result.alternatives {
        collect_dependencies_for_kage(&alt.kage, &state.store, &mut deps, &mut visited, 0);
    }

    (
        StatusCode::OK,
        Json(serde_json::json!({
            "result": result,
            "dependencies": deps,
            "target_png_data_url": target.preview_png_data_url,
            "ink_128_b64": encode_ink128_b64(&target),
        })),
    )
}

#[derive(Deserialize)]
struct SaveDraftRequest {
    kage: String,
    reviewer_status: Option<String>,
    note: Option<String>,
    quality: Option<QualityReport>,
    figure_name: Option<String>,
    provisional_codepoint_hex: Option<String>,
    script_hint: Option<ScriptHint>,
}

async fn handle_save_draft(
    State(state): State<Arc<ServerState>>,
    AxumPath(id): AxumPath<String>,
    Json(req): Json<SaveDraftRequest>,
) -> impl IntoResponse {
    let quality = req.quality.unwrap_or_else(|| {
        let (parsed, _) = parse_kage_lossy(&req.kage);
        QualityReport {
            iou: 0.0,
            dice: 0.0,
            chamfer_kage: 0.0,
            max_missing_blob: 0,
            max_extra_blob: 0,
            cc_diff: 0,
            topology: Default::default(),
            landmarks: Default::default(),
            connectivity: Default::default(),
            stroke_count: parsed.stroke_count(),
            component_count: parsed.component_count(),
            tiny_stroke_count: moji_kage_ai::count_tiny_strokes(&parsed, 9.0),
            structural_score: 1.0,
            composite_score: 0.0,
            local_worst_tile_err: 0.0,
            local_worst_extra_px: 0,
            naturalness: Default::default(),
            status: moji_kage_ai::TriageStatus::NeedsReview,
        }
    });

    let mut drafts = state.drafts.write().unwrap();
    let existing = drafts.get(&id).cloned();
    let rec = SavedDraftRecord {
        id: id.clone(),
        figure_name: req
            .figure_name
            .or_else(|| existing.as_ref().and_then(|e| e.figure_name.clone()))
            .or_else(|| Some(id.clone())),
        provisional_codepoint_hex: req.provisional_codepoint_hex.or_else(|| {
            existing
                .as_ref()
                .and_then(|e| e.provisional_codepoint_hex.clone())
        }),
        script_hint: req
            .script_hint
            .or_else(|| existing.as_ref().map(|e| e.script_hint))
            .unwrap_or(ScriptHint::Kanji),
        kage: req.kage,
        reviewer_status: req
            .reviewer_status
            .unwrap_or_else(|| "approved".to_string()),
        note: req.note,
        quality,
        source_reference: existing.as_ref().and_then(|e| e.source_reference.clone()),
        strategy: existing.as_ref().and_then(|e| e.strategy.clone()),
        candidates: existing.map(|e| e.candidates).unwrap_or_default(),
    };
    drafts.insert(id, rec.clone());
    if let Err(e) = persist_drafts_jsonl(&state.drafts_path, &drafts) {
        return (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(serde_json::json!({"error": e.to_string()})),
        );
    }
    (
        StatusCode::OK,
        Json(serde_json::json!({ "ok": true, "draft": rec })),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::body::Body;
    use axum::http::Request;
    use tower::ServiceExt;

    #[tokio::test]
    async fn router_handles_gj_detail_and_save_draft() {
        let state = Arc::new(ServerState {
            index: GlyphIndex::default(),
            store: MemoryComponentStore::new(),
            acgjm_ttf: None,
            missing_gj: vec![GjAuditEntry {
                figure_name: "GJ000557".into(),
                glyphwiki_name: "jgj-000557".into(),
                provisional_codepoint: 0x10030B,
                provisional_codepoint_hex: "U+10030B".into(),
                repertoire_pdf_page: 574,
                encoding_pdf_page: 7,
                status: moji_glyph_io::GjGlyphStatus::MissingInGlyphWiki,
                script_hint: ScriptHint::Kanji,
                curve_ratio: 0.9,
                contour_count: 5,
                ink_ratio: 0.2,
                existing_kage: None,
            }],
            drafts_path: std::env::temp_dir().join("moji_test_drafts.jsonl"),
            drafts: RwLock::new(HashMap::new()),
            encoder_net: None,
            stroke_net: None,
        });
        let app = build_router(state, None);
        let resp = app
            .clone()
            .oneshot(
                Request::builder()
                    .uri("/api/gj/missing")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(resp.status(), StatusCode::OK);

        let resp2 = app
            .clone()
            .oneshot(
                Request::builder()
                    .uri("/api/gj/GJ000557")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        // acgjm_ttf is None in unit test -> expects 503 (never 403!)
        assert_eq!(resp2.status(), StatusCode::SERVICE_UNAVAILABLE);

        let resp3 = app
            .clone()
            .oneshot(
                Request::builder()
                    .method("POST")
                    .uri("/api/drafts/GJ000557")
                    .header("content-type", "application/json")
                    .body(Body::from(r#"{"kage":"1:0:0:20:100:180:100"}"#))
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(resp3.status(), StatusCode::OK);

        let resp4 = app
            .oneshot(
                Request::builder()
                    .uri("/api/export?min_status=approved")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(resp4.status(), StatusCode::OK);
        let bytes = axum::body::to_bytes(resp4.into_body(), usize::MAX)
            .await
            .unwrap();
        let bundle: ExportBundle = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(bundle.exported_count, 1);
        assert_eq!(bundle.manifest[0].glyphwiki_name, "jgj-000557");
    }

    #[test]
    fn export_bundle_resolves_transitive_deps_and_parses_with_moji_kage_format() {
        let mut store = MemoryComponentStore::new();
        store.insert("u4e28", "1:0:0:100:20:100:180");
        store.insert("u6728-01", "99:0:0:0:0:200:200:u4e28$1:0:0:16:66:90:66");

        let draft = SavedDraftRecord {
            id: "GJ006442".into(),
            figure_name: Some("GJ006442".into()),
            provisional_codepoint_hex: Some("U+10BB16".into()),
            script_hint: ScriptHint::Kanji,
            kage: "99:0:0:0:0:120:190:u6728-01$1:0:0:120:90:180:90".into(),
            reviewer_status: "approved".into(),
            note: None,
            quality: QualityReport {
                iou: 0.85,
                dice: 0.91,
                chamfer_kage: 0.18,
                max_missing_blob: 4,
                max_extra_blob: 3,
                cc_diff: 0,
                topology: Default::default(),
                landmarks: Default::default(),
                connectivity: Default::default(),
                stroke_count: 3,
                component_count: 1,
                tiny_stroke_count: 0,
                structural_score: 1.0,
                composite_score: 0.90,
                local_worst_tile_err: 0.0,
                local_worst_extra_px: 0,
                naturalness: Default::default(),
                status: TriageStatus::HighConfidence,
            },
            source_reference: Some("u674f+partsurg".into()),
            strategy: Some("whole_glyph_edit".into()),
            candidates: Vec::new(),
        };

        let bundle = collect_export_bundle(&[draft], &store, "approved");
        assert_eq!(bundle.exported_count, 1);
        assert_eq!(bundle.dependency_count, 2);
        assert!(bundle.unresolved_dependencies.is_empty());

        let loaded = moji_kage_format::load_dump_reader(std::io::BufReader::new(
            bundle.dump_text.as_bytes(),
        ))
        .expect("moji-kage-format dump load");
        let expanded = moji_kage_format::expand_glyph(&loaded, "jgj-006442", 16);
        assert!(!expanded.strokes.is_empty());
        assert!(
            expanded.missing_refs.is_empty(),
            "missing={:?}",
            expanded.missing_refs
        );
    }
}

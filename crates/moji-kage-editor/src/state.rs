use std::collections::HashMap;

use base64::{Engine as _, engine::general_purpose::STANDARD as BASE64};
use leptos::prelude::*;
use moji_glyph_io::{FontGlyphCatalogEntry, ScriptHint, TargetGlyph, build_target_glyph};
use moji_kage_ai::{QualityReport, compute_diff_rgba, evaluate_kage};
use moji_kage_engine::{
    FontStyle, raster::rasterize_doc_glyph as rasterize_glyph, render_doc_glyph as render_glyph,
    rendered_to_svg,
};
use moji_kage_format::doc::{
    KageEntry, KageGlyph, KageStroke, Point, StrokeKind, expand_single_component, parse_kage_lossy,
};
use moji_kage_format::{
    GlyphStore as ComponentStore, MemoryGlyphStore as MemoryComponentStore, PartSubstitutionConfig,
    ProfiledGlyphStore, ResolvedPartProfile,
};
use serde::{Deserialize, Serialize};

use crate::handoff::{
    ImportedGlyphContext, UrlImportPayload, format_metrics_summary, sanitize_return_url,
};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ToolMode {
    Select,
    AddStroke(StrokeKind),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ViewMode {
    Overlay,
    SideBySide,
    DiffHeatmap,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SidebarTab {
    GjQueue,
    ImportRef,
    Components,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub enum ReviewTier {
    P0,
    P1,
    P2,
}

impl ReviewTier {
    pub fn label(self) -> &'static str {
        match self {
            Self::P0 => "P0",
            Self::P1 => "P1",
            Self::P2 => "P2",
        }
    }
}

pub fn classify_review_tier(quality: &QualityReport, strategy: Option<&str>) -> ReviewTier {
    if quality.iou < 0.78
        || quality.topology.errors() > 0
        || quality.naturalness.p0_count > 0
        || quality.local_worst_tile_err > 0.42
    {
        ReviewTier::P0
    } else if strategy == Some("skeleton_trace")
        || quality.chamfer_kage > 0.20
        || quality.max_missing_blob >= 28
        || quality.max_extra_blob >= 32
        || quality.connectivity.breaks > 0
        || quality.naturalness.p1_count >= 2
    {
        ReviewTier::P1
    } else {
        ReviewTier::P2
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MissingQueueItem {
    pub figure_name: String,
    pub glyphwiki_name: String,
    pub provisional_codepoint_hex: String,
    pub script_hint: ScriptHint,
    pub curve_ratio: f32,
    pub repertoire_pdf_page: u32,
    pub encoding_pdf_page: u32,
    pub reviewer_status: Option<String>,
    pub draft_iou: Option<f32>,
    pub draft_kage: Option<String>,
    #[serde(default)]
    pub review_tier: Option<ReviewTier>,
    #[serde(default)]
    pub topo_errors: Option<u32>,
    #[serde(default)]
    pub max_missing_blob: Option<u32>,
    #[serde(default)]
    pub max_extra_blob: Option<u32>,
}

pub fn sort_missing_queue(list: &mut [MissingQueueItem], sort_mode: &str) {
    if sort_mode == "priority" {
        let status_bucket = |st: Option<&str>| -> u8 {
            match st {
                Some("needs_review") => 0,
                Some("abstain") => 1,
                Some("high_confidence") => 2,
                Some("approved") => 3,
                _ => 4,
            }
        };
        list.sort_by(|a, b| {
            let ka = (
                status_bucket(a.reviewer_status.as_deref()),
                a.review_tier.unwrap_or(ReviewTier::P2),
                std::cmp::Reverse(a.topo_errors.unwrap_or(0)),
                (a.draft_iou.unwrap_or(1.0) * 1_000_000.0).round() as i64,
                std::cmp::Reverse(
                    a.max_missing_blob
                        .unwrap_or(0)
                        .max(a.max_extra_blob.unwrap_or(0)),
                ),
                &a.figure_name,
            );
            let kb = (
                status_bucket(b.reviewer_status.as_deref()),
                b.review_tier.unwrap_or(ReviewTier::P2),
                std::cmp::Reverse(b.topo_errors.unwrap_or(0)),
                (b.draft_iou.unwrap_or(1.0) * 1_000_000.0).round() as i64,
                std::cmp::Reverse(
                    b.max_missing_blob
                        .unwrap_or(0)
                        .max(b.max_extra_blob.unwrap_or(0)),
                ),
                &b.figure_name,
            );
            ka.cmp(&kb)
        });
    } else {
        list.sort_by(|a, b| a.figure_name.cmp(&b.figure_name));
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CandidateView {
    pub strategy: String,
    pub kage: String,
    pub source_reference: Option<String>,
    pub quality: QualityReport,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ComponentSearchHit {
    pub name: String,
    pub kage: String,
    pub stroke_count: u16,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LocalReviewOverride {
    pub id: String,
    pub figure_name: Option<String>,
    pub provisional_codepoint_hex: Option<String>,
    pub script_hint: ScriptHint,
    pub kage: String,
    pub reviewer_status: String,
    pub quality: Option<QualityReport>,
    #[serde(default)]
    pub note: String,
    pub base_kage: Option<String>,
    pub catalog_version: Option<String>,
    pub style: Option<String>,
    pub reference: Option<String>,
    pub source_reference: Option<String>,
    #[serde(default)]
    pub dependencies: std::collections::BTreeMap<String, String>,
    pub event_id: Option<String>,
    pub reviewed_at: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub seq: Option<u64>,
}

impl LocalReviewOverride {
    fn matches(&self, item: &crate::api::StaticShowcaseItem, version: &str) -> bool {
        self.catalog_version.as_deref() == Some(version)
            && self.base_kage.as_deref() == Some(&item.kage)
    }
}

#[derive(Debug, Clone)]
pub struct DragHandle {
    pub entry_idx: usize,
    pub kind: DragKind,
}

#[derive(Debug, Clone, Copy)]
pub enum DragKind {
    StrokePoint(usize),
    ComponentCorner(u8), // 0=TL, 1=TR, 2=BR, 3=BL, 4=MoveAll
}

#[derive(Clone, Copy)]
pub struct EditorState {
    pub kage_text: RwSignal<String>,
    pub undo_stack: RwSignal<Vec<String>>,
    pub redo_stack: RwSignal<Vec<String>>,
    pub component_store: RwSignal<MemoryComponentStore>,
    pub parts_config: RwSignal<Option<PartSubstitutionConfig>>,
    pub parts_profile: RwSignal<Option<String>>,
    pub selected_entry: RwSignal<Option<usize>>,
    pub dragging: RwSignal<Option<DragHandle>>,
    pub drawing_start: RwSignal<Option<Point>>,
    pub drawing_cur: RwSignal<Option<Point>>,

    pub tool_mode: RwSignal<ToolMode>,
    pub font_style: RwSignal<FontStyle>,
    pub view_mode: RwSignal<ViewMode>,
    pub sidebar_tab: RwSignal<SidebarTab>,
    pub grid_snap: RwSignal<u32>,
    pub show_guides: RwSignal<bool>,
    pub show_handles: RwSignal<bool>,
    pub ref_opacity: RwSignal<f32>,

    pub reference_target: RwSignal<Option<TargetGlyph>>,
    pub reference_data_url: RwSignal<Option<String>>,
    pub uploaded_font_bytes: RwSignal<Option<Vec<u8>>>,
    pub font_catalog: RwSignal<Vec<FontGlyphCatalogEntry>>,
    pub selected_script_hint: RwSignal<ScriptHint>,

    pub gj_queue: RwSignal<Vec<MissingQueueItem>>,
    pub gj_total: RwSignal<usize>,
    pub gj_filter: RwSignal<String>,
    pub gj_status_filter: RwSignal<String>,
    pub gj_sort_mode: RwSignal<String>,
    pub active_gj: RwSignal<Option<MissingQueueItem>>,
    pub imported_glyph: RwSignal<Option<ImportedGlyphContext>>,
    pub ai_candidates: RwSignal<Vec<CandidateView>>,
    pub static_mode: RwSignal<bool>,
    pub static_showcase: RwSignal<HashMap<String, crate::api::StaticShowcaseItem>>,
    pub static_catalog_loaded: RwSignal<bool>,
    pub static_catalog_loading: RwSignal<bool>,
    pub review_note: RwSignal<String>,
    pub review_base: RwSignal<Option<String>>,
    pub catalog_version: RwSignal<String>,
    pub team_session: RwSignal<crate::team::Session>,
    pub team_refresh: RwSignal<u32>,
    pub saving_review: RwSignal<bool>,
    pub review_db_error: RwSignal<Option<String>>,
    pub local_reviews: RwSignal<HashMap<String, LocalReviewOverride>>,
    pub search_query: RwSignal<String>,
    pub search_results: RwSignal<Vec<ComponentSearchHit>>,
    pub busy: RwSignal<bool>,
    pub status_msg: RwSignal<String>,

    pub tray_items: RwSignal<Vec<crate::tray::TrayGlyph>>,
    pub tray_vertical: RwSignal<bool>,
    pub tray_size_px: RwSignal<u32>,
    pub tray_dual_style: RwSignal<bool>,
    pub tray_show_context: RwSignal<bool>,
}

pub fn infer_script_hint_from_cp(cp: Option<&str>) -> ScriptHint {
    cp.and_then(|s| s.split('_').next())
        .and_then(crate::engine_bridge::parse_codepoint_hex)
        .filter(|&c| {
            let u = c as u32;
            (0x3040..=0x30FF).contains(&u)
                || (0x31F0..=0x31FF).contains(&u)
                || (0x1B000..=0x1B16F).contains(&u)
                || (0xFF65..=0xFF9F).contains(&u)
        })
        .map(|_| ScriptHint::Kana)
        .unwrap_or(ScriptHint::Kanji)
}

pub fn default_demo_store() -> MemoryComponentStore {
    let mut store = MemoryComponentStore::new();
    store.insert(
        "u6c35-07",
        "2:7:8:42:12:99:23:124:35$2:7:8:20:62:75:71:97:85$2:7:8:12:123:90:151:81:188$2:2:7:63:144:109:118:188:51",
    );
    store.insert(
        "u26c29-07",
        "1:0:0:18:29:187:29$1:0:0:73:10:73:48$1:0:0:132:10:132:48$1:12:13:44:59:44:87$1:2:2:44:59:163:59$1:22:23:163:59:163:87$1:2:2:44:87:163:87$1:0:0:32:116:176:116$1:0:0:21:137:190:137$7:32:7:102:59:102:123:102:176:10:190$2:7:0:105:137:126:169:181:182",
    );
    store.insert(
        "u6728-01",
        "1:0:0:16:66:92:66$1:0:0:56:14:56:186$2:0:7:56:66:38:116:15:156$2:7:8:58:86:76:104:90:126",
    );
    store.insert("u4ebb-01", "2:7:7:72:16:48:76:16:124$1:0:0:54:68:54:186");
    store.insert(
        "u53e3-02",
        "1:12:13:102:44:102:156$1:2:2:102:44:182:44$1:22:23:182:44:182:156$1:2:2:102:156:182:156",
    );
    store.insert(
        "u8a00-01",
        "2:7:8:48:18:60:28:68:40$1:0:0:16:52:92:52$1:0:0:26:78:82:78$1:0:0:26:104:82:104$1:12:13:26:130:26:176$1:2:2:26:130:80:130$1:22:23:80:130:80:176$1:2:2:26:176:80:176",
    );
    store
}

pub const DEFAULT_SAMPLE_KAGE: &str =
    "99:150:0:9:12:73:200:u6c35-07$99:0:0:54:10:190:199:u26c29-07";

impl EditorState {
    pub fn new() -> Self {
        let store = default_demo_store();
        let initial_hits: Vec<ComponentSearchHit> = store
            .iter()
            .map(|(name, kage)| ComponentSearchHit {
                name: name.to_string(),
                kage: kage.to_string(),
                stroke_count: parse_kage_lossy(kage).0.stroke_count() as u16,
            })
            .collect();

        Self {
            kage_text: RwSignal::new(DEFAULT_SAMPLE_KAGE.to_string()),
            undo_stack: RwSignal::new(Vec::new()),
            redo_stack: RwSignal::new(Vec::new()),
            component_store: RwSignal::new(store),
            parts_config: RwSignal::new(Some(crate::engine_bridge::default_parts_config())),
            parts_profile: RwSignal::new(Some("bunsen-aesthetic".to_string())),
            selected_entry: RwSignal::new(Some(0)),
            dragging: RwSignal::new(None),
            drawing_start: RwSignal::new(None),
            drawing_cur: RwSignal::new(None),
            tool_mode: RwSignal::new(ToolMode::Select),
            font_style: RwSignal::new(
                crate::handoff::read_initial_style_from_window().unwrap_or(FontStyle::Mincho),
            ),
            view_mode: RwSignal::new(ViewMode::Overlay),
            sidebar_tab: RwSignal::new(SidebarTab::GjQueue),
            grid_snap: RwSignal::new(2),
            show_guides: RwSignal::new(true),
            show_handles: RwSignal::new(true),
            ref_opacity: RwSignal::new(0.42),
            reference_target: RwSignal::new(None),
            reference_data_url: RwSignal::new(None),
            uploaded_font_bytes: RwSignal::new(None),
            font_catalog: RwSignal::new(Vec::new()),
            selected_script_hint: RwSignal::new(ScriptHint::Unknown),
            gj_queue: RwSignal::new(Vec::new()),
            gj_total: RwSignal::new(0),
            gj_filter: RwSignal::new(String::new()),
            gj_status_filter: RwSignal::new("all".to_string()),
            gj_sort_mode: RwSignal::new("priority".to_string()),
            active_gj: RwSignal::new(None),
            imported_glyph: RwSignal::new(None),
            ai_candidates: RwSignal::new(Vec::new()),
            static_mode: RwSignal::new(false),
            static_showcase: RwSignal::new(HashMap::new()),
            static_catalog_loaded: RwSignal::new(false),
            static_catalog_loading: RwSignal::new(false),
            review_note: RwSignal::new(String::new()),
            review_base: RwSignal::new(None),
            catalog_version: RwSignal::new(String::new()),
            team_session: RwSignal::new(crate::team::Session::Loading),
            team_refresh: RwSignal::new(0),
            saving_review: RwSignal::new(false),
            review_db_error: RwSignal::new(None),
            local_reviews: RwSignal::new(HashMap::new()),
            search_query: RwSignal::new(String::new()),
            search_results: RwSignal::new(initial_hits),
            busy: RwSignal::new(false),
            status_msg: RwSignal::new(
                "準備完了 — 文選箱 (Bunsenbako · Pure Rust WASM)".to_string(),
            ),
            tray_items: RwSignal::new(crate::tray::load_tray_from_storage()),
            tray_vertical: RwSignal::new(false),
            tray_size_px: RwSignal::new(40),
            tray_dual_style: RwSignal::new(false),
            tray_show_context: RwSignal::new(true),
        }
    }

    pub fn resolved_parts_profile(&self) -> Option<ResolvedPartProfile> {
        let cfg = self.parts_config.get()?;
        let name = self.parts_profile.get();
        cfg.resolve_profile(name.as_deref()).ok()
    }

    pub fn resolved_parts_profile_untracked(&self) -> Option<ResolvedPartProfile> {
        let cfg = self.parts_config.get_untracked()?;
        let name = self.parts_profile.get_untracked();
        cfg.resolve_profile(name.as_deref()).ok()
    }

    pub fn parsed(&self) -> (KageGlyph, Vec<String>) {
        parse_kage_lossy(&self.kage_text.get())
    }

    pub fn set_kage_with_history(&self, next: String) {
        let cur = self.kage_text.get_untracked();
        if cur == next {
            return;
        }
        self.undo_stack.update(|st| {
            st.push(cur);
            if st.len() > 80 {
                st.remove(0);
            }
        });
        self.redo_stack.update(|st| st.clear());
        self.kage_text.set(next);
    }

    pub fn mutate_glyph_silent(&self, f: impl FnOnce(&mut KageGlyph)) {
        let (mut glyph, _) = parse_kage_lossy(&self.kage_text.get_untracked());
        f(&mut glyph);
        self.kage_text.set(glyph.to_kage_string());
    }

    pub fn push_undo_snapshot(&self, snapshot: String) {
        self.undo_stack.update(|st| {
            if st.last() != Some(&snapshot) {
                st.push(snapshot);
                if st.len() > 80 {
                    st.remove(0);
                }
            }
        });
        self.redo_stack.update(|st| st.clear());
    }

    pub fn undo(&self) {
        let mut popped = None;
        self.undo_stack.update(|st| popped = st.pop());
        if let Some(prev) = popped {
            let cur = self.kage_text.get_untracked();
            self.redo_stack.update(|r| r.push(cur));
            self.kage_text.set(prev);
        }
    }

    pub fn redo(&self) {
        let mut popped = None;
        self.redo_stack.update(|st| popped = st.pop());
        if let Some(next) = popped {
            let cur = self.kage_text.get_untracked();
            self.undo_stack.update(|u| u.push(cur));
            self.kage_text.set(next);
        }
    }

    pub fn merge_dependencies(&self, deps: HashMap<String, String>) {
        if deps.is_empty() {
            return;
        }
        self.component_store.update(|store| {
            for (k, v) in deps {
                store.insert(k, v);
            }
        });
    }

    pub fn merge_dependencies_if_missing(&self, deps: HashMap<String, String>) {
        if deps.is_empty() {
            return;
        }
        self.component_store.update(|store| {
            for (k, v) in deps {
                if store.get(&k).is_none() {
                    store.insert(k, v);
                }
            }
        });
    }

    pub fn apply_url_import(&self, payload: UrlImportPayload, ref_png_data_url: Option<String>) {
        self.active_gj.set(None);
        self.ai_candidates.set(Vec::new());
        let dep_count = payload.deps.len();
        self.merge_dependencies(payload.deps);

        let origin = web_sys::window().and_then(|w| w.location().origin().ok());
        let return_url = payload
            .return_url
            .as_deref()
            .and_then(|raw| sanitize_return_url(raw, origin.as_deref()));
        let metrics_summary = format_metrics_summary(payload.metrics.as_ref());
        let id = payload.id.clone();
        let cp_disp = payload.cp.clone().unwrap_or_default();
        let target_style = payload
            .style
            .as_deref()
            .and_then(crate::handoff::parse_font_style)
            .or_else(|| {
                if payload.font_source.as_deref() == Some("NotoSansCJKjp") {
                    Some(FontStyle::Gothic)
                } else {
                    None
                }
            })
            .unwrap_or(FontStyle::Mincho);
        let script_hint = infer_script_hint_from_cp(payload.cp.as_deref());

        self.imported_glyph.set(Some(ImportedGlyphContext {
            id: payload.id,
            ref_name: payload.ref_name,
            cp: payload.cp,
            font_source: payload.font_source,
            gid: payload.gid,
            return_url,
            metrics_summary: metrics_summary.clone(),
        }));
        self.font_style.set(target_style);
        self.selected_script_hint.set(script_hint);
        self.review_base.set(Some(payload.kage.clone()));
        self.review_note.set(String::new());
        self.set_kage_with_history(payload.kage);
        self.selected_entry.set(Some(0));

        let has_ref = if let Some(ref data_url) = ref_png_data_url {
            self.set_reference_from_png_data_url(&id, data_url, script_hint);
            self.view_mode.set(ViewMode::Overlay);
            true
        } else {
            false
        };

        let mut parts = vec![format!("フィットギャップから `{id}`")];
        if !cp_disp.is_empty() {
            parts.push(format!("({cp_disp})"));
        }
        parts.push("を読込".to_string());
        if dep_count > 0 {
            parts.push(format!("· 依存部品 {dep_count}件"));
        }
        if let Some(m) = metrics_summary {
            parts.push(format!("· {m}"));
        }
        if has_ref {
            parts.push("· 基準字形重ね合わせ表示".to_string());
        }
        self.status_msg.set(parts.join(" "));
    }

    pub fn set_reference_from_ink128(
        &self,
        id: &str,
        ink128_b64: &str,
        script_hint: ScriptHint,
        png_url: Option<String>,
    ) {
        if let Ok(bytes) = BASE64.decode(ink128_b64.trim())
            && bytes.len() == 128 * 128
        {
            let ink: Vec<f32> = bytes.into_iter().map(|b| b as f32 / 255.0).collect();
            let target = build_target_glyph(id, ink, script_hint, 0.4, 1, png_url.is_none());
            let url = png_url.or_else(|| target.preview_png_data_url.clone());
            self.reference_data_url.set(url);
            self.reference_target.set(Some(target));
            return;
        }
        self.reference_data_url.set(png_url);
    }

    pub fn snap_val(&self, v: f32) -> f32 {
        let snap = self.grid_snap.get_untracked().max(1) as f32;
        ((v / snap).round() * snap).clamp(0.0, 200.0)
    }

    pub fn expand_selected_component(&self) {
        let Some(idx) = self.selected_entry.get_untracked() else {
            return;
        };
        let (mut glyph, _) = parse_kage_lossy(&self.kage_text.get_untracked());
        if idx >= glyph.entries.len() {
            return;
        }
        let KageEntry::Component(comp) = &glyph.entries[idx] else {
            return;
        };
        let store = self.component_store.get_untracked();
        let profile = self.resolved_parts_profile_untracked();
        let profiled = ProfiledGlyphStore::new(&store, profile.as_ref());
        if let Some(expanded) = expand_single_component(comp, &profiled) {
            let cur = glyph.to_kage_string();
            self.push_undo_snapshot(cur);
            glyph.entries.splice(idx..=idx, expanded);
            self.kage_text.set(glyph.to_kage_string());
            self.status_msg.set("部品をストロークへ展開しました".into());
        } else {
            self.status_msg
                .set(format!("部品 `{}` の定義が未読込です", comp.name));
        }
    }

    pub fn make_stroke_from_drag(&self, kind: StrokeKind, p0: Point, p1: Point) -> KageStroke {
        let p0 = Point::new(self.snap_val(p0.x), self.snap_val(p0.y));
        let p1 = Point::new(self.snap_val(p1.x), self.snap_val(p1.y));
        let mid = p0.lerp(p1, 0.5);
        match kind {
            StrokeKind::Straight => KageStroke::new(kind, 0, 0, vec![p0, p1]),
            StrokeKind::Curve => KageStroke::new(
                kind,
                7,
                8,
                vec![p0, Point::new(mid.x - 8.0, mid.y + 8.0), p1],
            ),
            StrokeKind::Bend => KageStroke::new(kind, 0, 0, vec![p0, Point::new(p1.x, p0.y), p1]),
            StrokeKind::Otsu => KageStroke::new(kind, 0, 6, vec![p0, Point::new(p0.x, p1.y), p1]),
            StrokeKind::Cubic => KageStroke::new(
                kind,
                7,
                8,
                vec![p0, p0.lerp(p1, 0.33), p0.lerp(p1, 0.67), p1],
            ),
            StrokeKind::VertCurve => KageStroke::new(
                kind,
                0,
                7,
                vec![
                    p0,
                    Point::new(p0.x, p0.y + (p1.y - p0.y) * 0.45),
                    Point::new(p0.x, p1.y),
                    p1,
                ],
            ),
        }
    }

    pub fn compute_live_quality(&self) -> Option<QualityReport> {
        let target = self.reference_target.get()?;
        let (glyph, _) = self.parsed();
        let store = self.component_store.get();
        let profile = self.resolved_parts_profile();
        let profiled = ProfiledGlyphStore::new(&store, profile.as_ref());
        let style = self.font_style.get();
        Some(evaluate_kage(&target, &glyph, &profiled, style))
    }

    pub fn live_naturalness(&self) -> moji_kage_format::NaturalnessReport {
        let (glyph, _) = self.parsed();
        let store = self.component_store.get();
        let profile = self.resolved_parts_profile();
        let profiled = ProfiledGlyphStore::new(&store, profile.as_ref());
        moji_kage_format::analyze_kage_doc(&glyph, &profiled)
    }

    pub fn compute_diff_heatmap_url(&self) -> Option<String> {
        let target = self.reference_target.get()?;
        let (glyph, _) = self.parsed();
        let store = self.component_store.get();
        let profile = self.resolved_parts_profile();
        let profiled = ProfiledGlyphStore::new(&store, profile.as_ref());
        let rendered = rasterize_glyph(
            &glyph,
            &profiled,
            crate::engine_bridge::bunsen_style_params(self.font_style.get()),
            128,
        );
        let rgba = compute_diff_rgba(&target.features_128.ink, &rendered);
        let mut png_bytes = Vec::new();
        let enc = image::codecs::png::PngEncoder::new(&mut png_bytes);
        use image::ImageEncoder;
        let _ = enc.write_image(&rgba, 128, 128, image::ColorType::Rgba8.into());
        Some(format!(
            "data:image/png;base64,{}",
            BASE64.encode(png_bytes)
        ))
    }

    pub fn set_reference_from_png_data_url(
        &self,
        id: &str,
        data_url: &str,
        script_hint: ScriptHint,
    ) {
        let b64 = data_url
            .strip_prefix("data:image/png;base64,")
            .unwrap_or(data_url)
            .trim();
        if let Ok(bytes) = BASE64.decode(b64)
            && let Ok(img) = image::load_from_memory(&bytes)
        {
            let rgba = if img.width() == 128 && img.height() == 128 {
                img.to_rgba8()
            } else {
                image::imageops::resize(
                    &img.to_rgba8(),
                    128,
                    128,
                    image::imageops::FilterType::Triangle,
                )
            };
            let ink: Vec<f32> = rgba.pixels().map(|p| p[3] as f32 / 255.0).collect();
            if ink.len() == 128 * 128 {
                let target = build_target_glyph(id, ink, script_hint, 0.4, 1, false);
                self.reference_data_url.set(Some(data_url.to_string()));
                self.reference_target.set(Some(target));
                return;
            }
        }
        self.reference_data_url.set(Some(data_url.to_string()));
    }

    pub fn save_local_review(&self, rec: LocalReviewOverride) {
        self.local_reviews.update(|map| {
            map.insert(rec.id.clone(), rec.clone());
        });

        self.gj_queue.update(|items| {
            for item in items.iter_mut() {
                if item.figure_name == rec.id {
                    item.reviewer_status = Some(rec.reviewer_status.clone());
                    if let Some(ref q) = rec.quality {
                        item.draft_iou = Some(q.iou);
                        item.review_tier = Some(classify_review_tier(q, None));
                        item.topo_errors = Some(q.topology.errors().min(u32::MAX as usize) as u32);
                        item.max_missing_blob = Some(q.max_missing_blob.min(u32::MAX as usize) as u32);
                        item.max_extra_blob = Some(q.max_extra_blob.min(u32::MAX as usize) as u32);
                    }
                    item.draft_kage = Some(rec.kage.clone());
                }
            }
        });
    }

    pub fn merge_static_pack(
        &self,
        pack: crate::api::StaticShowcasePack,
        overwrite_existing: bool,
    ) {
        self.catalog_version.set(pack.generated_phase);
        if overwrite_existing {
            self.merge_dependencies(pack.dependencies);
        } else {
            self.merge_dependencies_if_missing(pack.dependencies);
        }
        let mut total_count = 0usize;
        self.static_showcase.update(|map| {
            if overwrite_existing {
                map.clear();
                map.reserve(pack.items.len());
            }
            for it in pack.items {
                if overwrite_existing {
                    map.insert(it.figure_name.clone(), it);
                } else {
                    map.entry(it.figure_name.clone()).or_insert(it);
                }
            }
            total_count = map.len();
        });
        self.gj_total.set(total_count);
    }

    pub fn open_static_showcase_item(&self, figure_name: &str) -> bool {
        let showcase = self.static_showcase.get_untracked();
        let item = showcase.get(figure_name).or_else(|| {
            showcase
                .iter()
                .find(|(k, _)| k.eq_ignore_ascii_case(figure_name))
                .map(|(_, v)| v)
        });
        let Some(item) = item else {
            return false;
        };
        let reviews = self.local_reviews.get_untracked();
        let saved = reviews.get(&item.figure_name);
        let ov = saved.filter(|r| r.matches(item, &self.catalog_version.get_untracked()));
        self.review_base.set(Some(item.kage.clone()));
        self.review_note
            .set(ov.map(|r| r.note.clone()).unwrap_or_default());
        if let Some(r) = ov {
            self.merge_dependencies_if_missing(r.dependencies.clone().into_iter().collect());
        }

        let effective_kage = ov
            .map(|r| r.kage.clone())
            .unwrap_or_else(|| item.kage.clone());
        let effective_status = ov
            .map(|r| r.reviewer_status.clone())
            .unwrap_or_else(|| item.reviewer_status.clone());
        let effective_quality = ov
            .and_then(|r| r.quality.as_ref())
            .unwrap_or(&item.quality);
        let effective_iou = effective_quality.iou;

        let queue_item = MissingQueueItem {
            figure_name: item.figure_name.clone(),
            glyphwiki_name: item.glyphwiki_name.clone(),
            provisional_codepoint_hex: item.provisional_codepoint_hex.clone(),
            script_hint: item.script_hint,
            curve_ratio: item.curve_ratio,
            repertoire_pdf_page: item.repertoire_pdf_page,
            encoding_pdf_page: item.encoding_pdf_page,
            reviewer_status: Some(effective_status.clone()),
            draft_iou: Some(effective_iou),
            draft_kage: Some(effective_kage.clone()),
            review_tier: Some(classify_review_tier(
                effective_quality,
                item.strategy.as_deref(),
            )),
            topo_errors: Some(
                effective_quality
                    .topology
                    .errors()
                    .min(u32::MAX as usize) as u32,
            ),
            max_missing_blob: Some(
                effective_quality.max_missing_blob.min(u32::MAX as usize) as u32,
            ),
            max_extra_blob: Some(
                effective_quality.max_extra_blob.min(u32::MAX as usize) as u32,
            ),
        };

        self.imported_glyph.set(None);
        self.active_gj.set(Some(queue_item));
        self.selected_script_hint.set(item.script_hint);
        if item.ref_png_data_url.trim().is_empty() {
            self.reference_target.set(None);
            self.reference_data_url.set(None);
        } else {
            self.set_reference_from_png_data_url(
                &item.figure_name,
                &item.ref_png_data_url,
                item.script_hint,
            );
        }
        self.set_kage_with_history(effective_kage);
        self.ai_candidates.set(item.candidates.clone());
        self.selected_entry.set(Some(0));
        self.status_msg.set(format!(
            "{} ({}) 読込 — 状態: {} · IoU {:.3}{}",
            item.figure_name,
            item.provisional_codepoint_hex,
            effective_status,
            effective_iou,
            if saved.is_some() && ov.is_none() {
                " · 旧版のレビューは履歴に保持しています"
            } else {
                ""
            }
        ));
        true
    }

    pub fn filtered_static_queue(&self) -> Vec<MissingQueueItem> {
        let showcase = self.static_showcase.get();
        let reviews = self.local_reviews.get();
        let version = self.catalog_version.get();
        let query = self.gj_filter.get().trim().to_ascii_lowercase();
        let status_filter = self.gj_status_filter.get();
        let sort_mode = self.gj_sort_mode.get();

        let mut list: Vec<MissingQueueItem> = showcase
            .values()
            .filter_map(|item| {
                let ov = reviews
                    .get(&item.figure_name)
                    .filter(|r| r.matches(item, &version));
                let effective_status = ov
                    .map(|r| r.reviewer_status.clone())
                    .unwrap_or_else(|| item.reviewer_status.clone());
                let effective_quality = ov
                    .and_then(|r| r.quality.as_ref())
                    .unwrap_or(&item.quality);
                let effective_iou = effective_quality.iou;
                let effective_kage = ov
                    .map(|r| r.kage.clone())
                    .unwrap_or_else(|| item.kage.clone());

                if !query.is_empty() {
                    let hay = format!(
                        "{} {} {}",
                        item.figure_name.to_ascii_lowercase(),
                        item.provisional_codepoint_hex.to_ascii_lowercase(),
                        item.glyphwiki_name.to_ascii_lowercase()
                    );
                    if !hay.contains(&query) {
                        return None;
                    }
                }

                let matches_status = match status_filter.as_str() {
                    "needs_review" => effective_status == "needs_review",
                    "high_confidence" => {
                        effective_status == "high_confidence" || effective_status == "approved"
                    }
                    "approved" => effective_status == "approved",
                    "abstain" => effective_status == "abstain",
                    "has_comp" => {
                        item.quality.component_count > 0 || effective_kage.contains("99:")
                    }
                    _ => true,
                };
                if !matches_status {
                    return None;
                }

                Some(MissingQueueItem {
                    figure_name: item.figure_name.clone(),
                    glyphwiki_name: item.glyphwiki_name.clone(),
                    provisional_codepoint_hex: item.provisional_codepoint_hex.clone(),
                    script_hint: item.script_hint,
                    curve_ratio: item.curve_ratio,
                    repertoire_pdf_page: item.repertoire_pdf_page,
                    encoding_pdf_page: item.encoding_pdf_page,
                    reviewer_status: Some(effective_status),
                    draft_iou: Some(effective_iou),
                    draft_kage: Some(effective_kage),
                    review_tier: Some(classify_review_tier(
                        effective_quality,
                        item.strategy.as_deref(),
                    )),
                    topo_errors: Some(
                        effective_quality
                            .topology
                            .errors()
                            .min(u32::MAX as usize) as u32,
                    ),
                    max_missing_blob: Some(
                        effective_quality.max_missing_blob.min(u32::MAX as usize) as u32,
                    ),
                    max_extra_blob: Some(
                        effective_quality.max_extra_blob.min(u32::MAX as usize) as u32,
                    ),
                })
            })
            .collect();

        sort_missing_queue(&mut list, &sort_mode);
        list
    }

    pub fn active_baseline_quality(&self) -> Option<QualityReport> {
        if !self.static_mode.get() {
            return None;
        }
        let active = self.active_gj.get()?;
        let showcase = self.static_showcase.get();
        showcase
            .get(&active.figure_name)
            .map(|it| it.quality.clone())
    }

    pub fn export_visual_patches_json(&self) -> (usize, String) {
        crate::reviews::build_visual_patches_json(
            &self.local_reviews.get_untracked(),
            &self.static_showcase.get_untracked(),
            &self.catalog_version.get_untracked(),
        )
    }

    pub fn export_local_reviews_jsonl(&self) -> (usize, String) {
        let reviews = self.local_reviews.get_untracked();
        let showcase = self.static_showcase.get_untracked();
        let mut keys: Vec<&String> = reviews.keys().collect();
        keys.sort();
        let mut lines = Vec::with_capacity(keys.len());
        for k in keys {
            let ov = &reviews[k];
            let fallback_item = showcase.get(k);
            let quality = ov
                .quality
                .clone()
                .or_else(|| fallback_item.map(|it| it.quality.clone()))
                .unwrap_or(QualityReport {
                    iou: 0.0,
                    dice: 0.0,
                    chamfer_kage: 100.0,
                    max_missing_blob: 0,
                    max_extra_blob: 0,
                    cc_diff: 0,
                    topology: Default::default(),
                    landmarks: Default::default(),
                    connectivity: Default::default(),
                    stroke_count: parse_kage_lossy(&ov.kage).0.stroke_count(),
                    component_count: 0,
                    tiny_stroke_count: 0,
                    structural_score: 1.0,
                    composite_score: 0.0,
                    local_worst_tile_err: 0.0,
                    local_worst_extra_px: 0,
                    naturalness: Default::default(),
                    status: moji_kage_ai::TriageStatus::NeedsReview,
                });
            let line = serde_json::json!({
                "id": ov.id,
                "figure_name": ov.figure_name,
                "provisional_codepoint_hex": ov.provisional_codepoint_hex,
                "script_hint": ov.script_hint,
                "kage": ov.kage,
                "reviewer_status": ov.reviewer_status,
                "note": ov.note,
                "reviewed_at": ov.reviewed_at,
                "event_id": ov.event_id,
                "base_kage": ov.base_kage,
                "catalog_version": ov.catalog_version,
                "dependencies": ov.dependencies,
                "style": ov.style,
                "quality": quality,
                "source_reference": fallback_item.and_then(|it| it.source_reference.clone()),
                "strategy": fallback_item.and_then(|it| it.strategy.clone()),
                "candidates": Vec::<CandidateView>::new(),
            });
            if let Ok(s) = serde_json::to_string(&line) {
                lines.push(s);
            }
        }
        let count = lines.len();
        (count, lines.join("\n"))
    }
    pub fn pin_current_glyph_to_tray(&self) {
        let kage = self.kage_text.get_untracked();
        let store = self.component_store.get_untracked();
        let deps = crate::tray::collect_transitive_deps(&kage, &store);
        let (id, label) = if let Some(gj) = self.active_gj.get_untracked() {
            (gj.figure_name.clone(), gj.figure_name)
        } else if let Some(imp) = self.imported_glyph.get_untracked() {
            let lbl = imp.ref_name.clone().unwrap_or_else(|| imp.id.clone());
            (imp.id, lbl)
        } else if let Some(target) = self.reference_target.get_untracked() {
            (target.id.clone(), target.id)
        } else if kage.trim() == DEFAULT_SAMPLE_KAGE.trim() {
            ("demo-kan".to_string(), "漢".to_string())
        } else {
            let n = self.tray_items.with_untracked(|v| v.len()) + 1;
            (format!("draft-{n}"), format!("作字{n}"))
        };
        let item = crate::tray::TrayGlyph {
            id: id.clone(),
            label: label.clone(),
            kage,
            deps,
        };
        self.tray_items.update(|list| {
            crate::tray::upsert_tray_item(list, item);
            crate::tray::save_tray_to_storage(list);
        });
        self.status_msg
            .set(format!("「{label}」を文選箱トレイに入れました"));
    }

    pub fn load_tray_glyph(&self, item: &crate::tray::TrayGlyph) {
        if !item.deps.is_empty() {
            self.component_store.update(|store| {
                for (k, v) in &item.deps {
                    store.insert(k.clone(), v.clone());
                }
            });
        }
        self.active_gj.set(None);
        self.imported_glyph.set(None);
        self.set_kage_with_history(item.kage.clone());
        self.selected_entry.set(Some(0));
        self.status_msg
            .set(format!("文選箱トレイから「{}」を開きました", item.label));
    }
}

pub fn render_preview_svg(kage: &str, store: &dyn ComponentStore, style: FontStyle) -> String {
    if style != FontStyle::Wireframe
        && let Some(d) = crate::engine_bridge::render_combined_svg_path(kage, store, style)
    {
        return format!(
            r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="48" height="48"><path d="{d}" fill="currentColor"/></svg>"#
        );
    }
    let (glyph, _) = parse_kage_lossy(kage);
    let rendered = render_glyph(
        &glyph,
        store,
        crate::engine_bridge::bunsen_style_params(style),
    );
    rendered_to_svg(&rendered, 48)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_quality() -> QualityReport {
        QualityReport {
            iou: 0.88,
            dice: 0.93,
            chamfer_kage: 0.12,
            max_missing_blob: 10,
            max_extra_blob: 14,
            cc_diff: 0,
            topology: Default::default(),
            landmarks: Default::default(),
            connectivity: Default::default(),
            stroke_count: 12,
            component_count: 0,
            tiny_stroke_count: 0,
            structural_score: 1.0,
            composite_score: 0.90,
            local_worst_tile_err: 0.0,
            local_worst_extra_px: 0,
            naturalness: Default::default(),
            status: moji_kage_ai::TriageStatus::NeedsReview,
        }
    }

    #[test]
    fn classify_review_tier_matches_triage_rules() {
        let p2 = sample_quality();
        assert_eq!(classify_review_tier(&p2, None), ReviewTier::P2);

        let mut p0_nat = sample_quality();
        p0_nat.iou = 0.91;
        p0_nat.naturalness.p0_count = 1;
        p0_nat.naturalness.interior_uroko = 1;
        assert_eq!(classify_review_tier(&p0_nat, None), ReviewTier::P0);

        let mut p0_iou = sample_quality();
        p0_iou.iou = 0.779;
        assert_eq!(classify_review_tier(&p0_iou, None), ReviewTier::P0);

        let mut p0_topo = sample_quality();
        p0_topo.topology.opened_counters = 1;
        assert_eq!(classify_review_tier(&p0_topo, None), ReviewTier::P0);

        let p1_skel = sample_quality();
        assert_eq!(
            classify_review_tier(&p1_skel, Some("skeleton_trace")),
            ReviewTier::P1
        );

        let mut p1_chamfer = sample_quality();
        p1_chamfer.chamfer_kage = 0.21;
        assert_eq!(classify_review_tier(&p1_chamfer, None), ReviewTier::P1);

        let mut p1_miss = sample_quality();
        p1_miss.max_missing_blob = 28;
        assert_eq!(classify_review_tier(&p1_miss, None), ReviewTier::P1);

        let mut p1_extra = sample_quality();
        p1_extra.max_extra_blob = 32;
        assert_eq!(classify_review_tier(&p1_extra, None), ReviewTier::P1);

        let mut p1_breaks = sample_quality();
        p1_breaks.connectivity.breaks = 1;
        assert_eq!(classify_review_tier(&p1_breaks, None), ReviewTier::P1);
    }

    #[test]
    fn infer_script_hint_handles_kana_and_hentaigana() {
        assert_eq!(infer_script_hint_from_cp(Some("U+3042")), ScriptHint::Kana);
        assert_eq!(infer_script_hint_from_cp(Some("U+1B001")), ScriptHint::Kana);
        assert_eq!(infer_script_hint_from_cp(Some("U+FF71")), ScriptHint::Kana);
        assert_eq!(infer_script_hint_from_cp(Some("U+6F22")), ScriptHint::Kanji);
        assert_eq!(infer_script_hint_from_cp(None), ScriptHint::Kanji);
    }
}

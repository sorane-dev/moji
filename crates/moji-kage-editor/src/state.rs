use std::collections::HashMap;

use base64::{engine::general_purpose::STANDARD as BASE64, Engine as _};
use leptos::prelude::*;
use moji_glyph_io::{
    build_target_glyph, FontGlyphCatalogEntry, ScriptHint, TargetGlyph,
};
use moji_kage::{
    expand_single_component, parse_kage_lossy, rasterize_glyph, render_glyph, ComponentStore,
    FontStyle, KageEntry, KageGlyph, KageStroke, MemoryComponentStore, Point, StrokeKind,
    StyleParams,
};
use moji_kage_ai::{compute_diff_rgba, evaluate_kage, QualityReport};
use serde::{Deserialize, Serialize};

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
    pub active_gj: RwSignal<Option<MissingQueueItem>>,
    pub ai_candidates: RwSignal<Vec<CandidateView>>,
    pub search_query: RwSignal<String>,
    pub search_results: RwSignal<Vec<ComponentSearchHit>>,
    pub busy: RwSignal<bool>,
    pub status_msg: RwSignal<String>,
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
    store.insert(
        "u4ebb-01",
        "2:7:7:72:16:48:76:16:124$1:0:0:54:68:54:186",
    );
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
                name: name.clone(),
                kage: kage.clone(),
                stroke_count: parse_kage_lossy(kage).0.stroke_count() as u16,
            })
            .collect();

        Self {
            kage_text: RwSignal::new(DEFAULT_SAMPLE_KAGE.to_string()),
            undo_stack: RwSignal::new(Vec::new()),
            redo_stack: RwSignal::new(Vec::new()),
            component_store: RwSignal::new(store),
            selected_entry: RwSignal::new(Some(0)),
            dragging: RwSignal::new(None),
            drawing_start: RwSignal::new(None),
            drawing_cur: RwSignal::new(None),
            tool_mode: RwSignal::new(ToolMode::Select),
            font_style: RwSignal::new(FontStyle::Mincho),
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
            active_gj: RwSignal::new(None),
            ai_candidates: RwSignal::new(Vec::new()),
            search_query: RwSignal::new(String::new()),
            search_results: RwSignal::new(initial_hits),
            busy: RwSignal::new(false),
            status_msg: RwSignal::new("準備完了 — Pure Rust KAGE Studio".to_string()),
        }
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

    pub fn set_reference_from_ink128(
        &self,
        id: &str,
        ink128_b64: &str,
        script_hint: ScriptHint,
        png_url: Option<String>,
    ) {
        if let Ok(bytes) = BASE64.decode(ink128_b64.trim()) {
            if bytes.len() == 128 * 128 {
                let ink: Vec<f32> = bytes.into_iter().map(|b| b as f32 / 255.0).collect();
                let target = build_target_glyph(id, ink, script_hint, 0.4, 1, png_url.is_none());
                let url = png_url.or_else(|| target.preview_png_data_url.clone());
                self.reference_data_url.set(url);
                self.reference_target.set(Some(target));
                return;
            }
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
        if let Some(expanded) = expand_single_component(comp, &store) {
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
            StrokeKind::Otsu => {
                KageStroke::new(kind, 0, 6, vec![p0, Point::new(p0.x, p1.y), p1])
            }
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
        let style = self.font_style.get();
        Some(evaluate_kage(&target, &glyph, &store, style))
    }

    pub fn compute_diff_heatmap_url(&self) -> Option<String> {
        let target = self.reference_target.get()?;
        let (glyph, _) = self.parsed();
        let store = self.component_store.get();
        let rendered = rasterize_glyph(&glyph, &store, StyleParams::for_style(self.font_style.get()), 128);
        let rgba = compute_diff_rgba(&target.features_128.ink, &rendered);
        let mut png_bytes = Vec::new();
        let enc = image::codecs::png::PngEncoder::new(&mut png_bytes);
        use image::ImageEncoder;
        let _ = enc.write_image(&rgba, 128, 128, image::ColorType::Rgba8.into());
        Some(format!("data:image/png;base64,{}", BASE64.encode(png_bytes)))
    }
}

pub fn render_preview_svg(kage: &str, store: &dyn ComponentStore, style: FontStyle) -> String {
    let (glyph, _) = parse_kage_lossy(kage);
    let rendered = render_glyph(&glyph, store, StyleParams::for_style(style));
    moji_kage::to_svg(&rendered, 48)
}

//! Adapter for the private build-font experiment. It runs the same profile in
//! preview (against only a materialized dependency closure) and font build
//! (against a view over the original dump and overlays). Switch off/on without
//! applying an overlay to the underlying store. Only test fixtures are added.
use super::resolver::{Profile, View};
use super::{GlyphTarget, StyleRenderConfig};
use kurbo::BezPath;
use moji_kage_eval::{metrics::count_enclosed_counters, rasterize_kage_path};
use moji_kage_format::{ExpandResult, MemoryGlyphStore, expand_glyph};
use serde_json::{Value, json};
use std::{collections::BTreeMap, env, fs, path::Path, sync::Mutex};

type Result<T> = std::result::Result<T, String>;

pub(super) fn add_fixtures(source: &mut MemoryGlyphStore) -> Result<()> {
    if let Some(path) = env::var_os("INKLAB_PART_FIXTURES") {
        let data = fs::read(path).map_err(|e| e.to_string())?;
        let map: BTreeMap<String, String> =
            serde_json::from_slice(&data).map_err(|e| e.to_string())?;
        for (k, v) in map {
            if source.contains_exact(&k) || !k.starts_with("inklab-before-") {
                return Err(format!("not a fresh test-only fixture {k}"));
            }
            source.insert(k, v);
        }
    }
    Ok(())
}
pub(super) struct Session {
    pub profile: Profile,
    traces: Mutex<BTreeMap<String, Value>>,
}
fn sample(path: &BezPath, e: &ExpandResult) -> Value {
    let mask = rasterize_kage_path(path, 128);
    let (n, areas) = count_enclosed_counters(&mask, 128);
    json!({"n":e.strokes.len(),"counters":n,"areas":areas,
           "ink":mask.iter().map(|&v|v as u32).sum::<u32>()})
}
impl Session {
    pub fn new(source: &MemoryGlyphStore) -> Result<Self> {
        let raw = match env::var_os("INKLAB_PROFILE") {
            Some(path) => fs::read_to_string(path).map_err(|e| e.to_string())?,
            None => r#"{"name":"off","rules":[]}"#.to_owned(),
        };
        Ok(Self {
            profile: Profile::checked(&raw, source)?,
            traces: Mutex::new(BTreeMap::new()),
        })
    }
    pub fn check(
        &self,
        source: &MemoryGlyphStore,
        target: &GlyphTarget,
        cfg: &StyleRenderConfig,
        view: &View<'_>,
        actual: &ExpandResult,
        path: &BezPath,
    ) -> Result<()> {
        if view.hits.is_empty() && view.skipped_fallbacks.is_empty() {
            return Ok(());
        }
        let name = &target.kage_name;
        let store = view.preview_store()?;
        let preview = expand_glyph(&store, name, 12);
        if preview.strokes != actual.strokes
            || preview.source_entry_indices != actual.source_entry_indices
            || preview.missing_refs != actual.missing_refs
            || preview.truncated_depth != actual.truncated_depth
            || preview.used_box_transform != actual.used_box_transform
            || preview.used_99_stretch != actual.used_99_stretch
            || preview.used_99_opt_stretch != actual.used_99_opt_stretch
            || preview.ref_count != actual.ref_count
        {
            return Err(format!("preview differs for {name}"));
        }
        let preview_ink = match cfg {
            StyleRenderConfig::Mincho(o) => moji_kage_engine::render_strokes(&preview.strokes, o),
            StyleRenderConfig::Gothic(o) => {
                moji_kage_engine::render_gothic_strokes(&preview.strokes, o)
            }
        }
        .map_err(|e| e.to_string())?;
        if path.elements() != preview_ink.elements() {
            return Err(format!("preview outline differs for {name}"));
        }
        let current = cfg.render(source, name)?;
        let old = expand_glyph(source, name, 12);
        let key = target.post_name.clone();
        let report = json!({"name":name,"post":key,"provenance":target.provenance,
            "ivs":target.ivs_pairs,"base":target.base_cps,"matches":view.hits,"fallbacks":view.skipped_fallbacks,
            "stretch":actual.used_99_stretch,"opt":actual.used_99_opt_stretch,
            "strokes":actual.strokes.len(),"before":sample(&current,&old),"selected":sample(path,actual),
            "same":current.elements()==path.elements(),"old_strokes":old.strokes,"new_strokes":actual.strokes});
        let mut rows = self.traces.lock().map_err(|e| e.to_string())?;
        if rows.insert(key, report).is_some() {
            return Err(format!("duplicate post id for {name}"));
        }
        Ok(())
    }

    pub fn write(&self, output: &Path) -> Result<()> {
        let rows = self.traces.lock().map_err(|e| e.to_string())?;
        let payload = json!({"profile":self.profile.name,"parents":*rows});
        let bytes = serde_json::to_vec(&payload).map_err(|e| e.to_string())?;
        fs::write(output.with_extension("parts.json"), bytes).map_err(|e| e.to_string())
    }
}

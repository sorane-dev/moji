//! Joint placement of two adjacent components. Search sees only the current
//! glyph, a possible replacement name and the reference outline.
use super::*;
use moji_glyph_io::{TargetGlyph, edt_2d};
use moji_kage_engine::{
    iou_masks, raster::rasterize_rendered_strokes, rasterize_path_f32, rasterize_rendered,
    render_doc_glyph,
};
use moji_kage_eval::{
    metrics::{compute_ious, count_enclosed_counters},
    rasterize_kage_path,
};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    slot: usize,
    replacement: Option<String>,
    #[serde(default)]
    inspect_only: bool,
}

fn style() -> StyleParams {
    StyleParams::for_style(FontStyle::Mincho)
}

struct Context<'a> {
    store: &'a MemoryGlyphStore,
    target: &'a TargetGlyph,
    high: Vec<f32>,
    small: Vec<u8>,
    distance: Vec<f32>,
}

impl Context<'_> {
    fn score(&self, g: &KageGlyph) -> f32 {
        let ink = rasterize_doc_glyph(g, self.store, style(), 128);
        iou_masks(&self.target.features_128.ink, &ink, 0.4)
    }

    fn inspect(&self, g: &KageGlyph) -> Option<Value> {
        let mut result = oracle::inspect(g, self.store, self.target, &self.high, None)?;
        let view = render_doc_glyph(g, self.store, style());
        let mask: Vec<_> = rasterize_rendered(&view, 24)
            .into_iter()
            .map(|v| (v * 255.).round() as u8)
            .collect();
        result["small"] = json!(compute_ious(&mask, &self.small).0);
        result["counter_error"] = json!(
            count_enclosed_counters(&mask, 24)
                .0
                .abs_diff(count_enclosed_counters(&self.small, 24).0)
        );
        let mut support = [1f32; 2];
        let mut shared = [0f32; 2];
        for slot in [1, 2] {
            let sibling: Vec<_> = view
                .strokes
                .iter()
                .filter(|s| s.source_entry_idx == 3 - slot)
                .cloned()
                .collect();
            let other = rasterize_rendered_strokes(&sibling, 128);
            for stroke in view.strokes.iter().filter(|s| s.source_entry_idx == slot) {
                let ink = rasterize_path_f32(&stroke.outline, 128);
                let (mut total, mut hit, mut overlap) = (0, 0, 0);
                for (i, v) in ink.iter().enumerate() {
                    if *v >= 0.4 {
                        total += 1;
                        hit += usize::from(self.distance[i] <= 1.);
                        overlap += usize::from(other[i] >= 0.4);
                    }
                }
                let n = total.max(1) as f32;
                support[slot - 1] = support[slot - 1].min(hit as f32 / n);
                shared[slot - 1] = shared[slot - 1].max(overlap as f32 / n);
            }
        }
        result["support"] = json!(support);
        result["shared"] = json!(shared);
        Some(result)
    }

    // Independently retain the best placements for each side, plus its exact seed.
    fn shortlist(&self, root: &KageGlyph, slot: usize) -> Option<Vec<KageGlyph>> {
        let (_, center) = missing::rank::fit_one(self.target, self.store, slot, root)?;
        let mut trials = missing::rank::place::around(&center, slot);
        trials.push(root.clone());
        let mut candidates: Vec<_> = trials.into_iter().map(|g| (self.score(&g), g)).collect();
        candidates.sort_by(|a, b| b.0.total_cmp(&a.0));
        let mut best: Vec<_> = candidates.into_iter().take(6).map(|x| x.1).collect();
        if !best
            .iter()
            .any(|x| x.to_kage_string() == root.to_kage_string())
        {
            best.push(root.clone());
        }
        Some(best)
    }

    fn combine(&self, root: &KageGlyph, slot: usize) -> Option<Value> {
        let fixed = self.shortlist(root, slot)?;
        let other = self.shortlist(root, 3 - slot)?;
        let mut joint = Vec::new();
        for a in &fixed {
            for b in &other {
                let mut g = a.clone();
                g.entries[3 - slot] = b.entries[3 - slot].clone();
                // Each entry already came from a serialized, parsed KAGE definition.
                if g.to_kage_string() != a.to_kage_string() {
                    joint.push((self.score(&g), g));
                }
            }
        }
        joint.sort_by(|a, b| b.0.total_cmp(&a.0));
        let finalists = |group: Vec<&KageGlyph>| {
            group
                .into_iter()
                .take(3)
                .map(|g| self.inspect(g))
                .collect::<Option<Vec<_>>>()
        };
        Some(json!({"fixed":finalists(fixed.iter().collect())?,
            "joint":finalists(joint.iter().map(|x|&x.1).collect())?,"combinations":joint.len()}))
    }
}

pub(super) fn measure(
    request: &Request,
    root: &KageGlyph,
    store: &MemoryGlyphStore,
    target: &TargetGlyph,
    path: &kurbo::BezPath,
) -> Option<Value> {
    let slot = request.slot;
    if !(1..=2).contains(&slot) || root.entries.len() != 3 || root.component_count() != 3 {
        return None;
    }
    let mask = target
        .features_128
        .ink
        .iter()
        .map(|v| *v >= 0.4)
        .collect::<Vec<_>>();
    let ctx = Context {
        store,
        target,
        high: rasterize_path_f32(path, 256),
        small: rasterize_kage_path(path, 24),
        distance: edt_2d(&mask, 128, 128, true),
    };
    if request.inspect_only {
        if request.replacement.is_some() {
            return None;
        }
        return ctx.inspect(root);
    }
    let mut seed = root.clone();
    if let Some(name) = &request.replacement {
        if name.is_empty() || name.contains(['$', ':']) {
            return None;
        }
        let neutral = parse_kage_doc(&format!("99:0:0:0:0:200:200:{name}")).ok()?;
        let ex = expand_doc_glyph(&neutral, store, 16);
        if ex.truncated_depth || !ex.missing_refs.is_empty() || ex.strokes.is_empty() {
            return None;
        }
        let view = render_doc_glyph(root, store, style());
        let strokes: Vec<_> = view
            .strokes
            .into_iter()
            .filter(|s| s.source_entry_idx == slot)
            .collect();
        let bounds = transfer::bounds(&rasterize_rendered_strokes(&strokes, 128))?;
        seed.entries[slot] = neutral.entries[0].clone();
        let Some(mapped) = oracle::initialize(&seed, store, [bounds; 2], Some(slot)) else {
            return Some(json!({"fixed":[],"joint":[],"combinations":0}));
        };
        seed = mapped;
    }
    let mut result = ctx.combine(&seed, slot)?;
    if request.replacement.is_none() {
        result["base"] = ctx.inspect(root)?;
    }
    Some(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn search_keeps_the_crown_and_compares_the_same_parts() {
        let mut store = MemoryGlyphStore::new();
        store.ignore_version = false;
        store.insert("cap", "1:0:0:5:40:195:40");
        store.insert("a@2", "1:0:0:39:20:39:175");
        store.insert("b", "1:0:0:15:40:175:40");
        let root =
            parse_kage_doc("99:0:0:0:0:200:80:cap$99:0:0:0:70:105:150:a@2$99:0:0:105:70:180:170:b")
                .unwrap();
        let target = build_target_glyph(
            "sample",
            rasterize_doc_glyph(&root, &store, style(), 128),
            ScriptHint::Kanji,
            0.4,
            1,
            false,
        );
        let path = kurbo::BezPath::new();
        let mut req = Request {
            slot: 1,
            replacement: None,
            inspect_only: false,
        };
        let result = measure(&req, &root, &store, &target, &path).unwrap();
        assert_eq!(result["base"]["shared"], json!([0., 0.]));
        assert_eq!(result["base"]["support"], json!([1., 1.]));
        assert!(result["combinations"].as_u64().unwrap() > 0);
        let original = root.to_kage_string();
        let entries: Vec<_> = original.split('$').collect();
        for key in ["fixed", "joint"] {
            for trial in result[key].as_array().unwrap() {
                let parts: Vec<_> = trial["kage"].as_str().unwrap().split('$').collect();
                assert_eq!(parts[0], entries[0]);
                assert!(parts[1].ends_with(":a@2") && parts[2].ends_with(":b"));
                assert_eq!(parts[2] == entries[2], key == "fixed");
            }
        }
        req.replacement = Some("a@3".into());
        assert!(measure(&req, &root, &store, &target, &path).is_none());
        req.replacement = Some("b$99:0:0:0:0:200:200:a@2".into());
        assert!(measure(&req, &root, &store, &target, &path).is_none());
        assert!(serde_json::from_value::<Request>(json!({"slot":1,"anchors":[] })).is_err());
    }
}

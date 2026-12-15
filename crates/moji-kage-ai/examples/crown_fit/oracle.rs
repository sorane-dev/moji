//! Evaluation only. Measure positions from painted strokes, including nested
//! placement and stretch. No metrics in this module reach candidate retrieval.
use super::*;
use moji_glyph_io::{TargetGlyph, connected_components};
use moji_kage_engine::{
    iou_masks, raster::rasterize_rendered_strokes, rasterize_path_f32, rasterize_rendered,
    render_doc_glyph,
};

type Bounds = [f32; 4];

#[derive(Deserialize)]
pub(super) struct Request {
    // Resolved two-child body before the outer transform (for stroke grouping only).
    body: Option<String>,
    // Bounds measured in the *proposed* glyph, never in the held-out one.
    anchors: Option<[Bounds; 2]>,
    // Rebox only this child and optionally let the untouched sibling move second.
    slot: Option<usize>,
    #[serde(default)]
    move_sibling: bool,
    #[serde(default)]
    refine: bool,
}

fn style() -> StyleParams {
    StyleParams::for_style(FontStyle::Mincho)
}

fn extent(ink: &[f32]) -> Option<Bounds> {
    transfer::bounds(ink)
}

pub(super) fn inspect(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    target: &TargetGlyph,
    high: &[f32],
    body: Option<&str>,
) -> Option<Value> {
    let rendered = render_doc_glyph(g, store, style());
    let ink = rasterize_rendered(&rendered, 128);
    let large = rasterize_rendered(&rendered, 256);
    let q =
        moji_kage_ai::evaluate_rendered_128(target, &ink, g.stroke_count(), g.component_count());
    let labels = |img: &[f32]| {
        connected_components(&img.iter().map(|v| *v >= 0.4).collect::<Vec<_>>(), 256, 256).0
    };
    let links = spacing::conflicts(
        &spacing::labels(&target.features_128.ink),
        &spacing::labels(&ink),
    );
    let pairs = spacing::conflicts_at(&labels(high), &labels(&large), 48);
    let mut result = json!({"iou":q.iou,"high":iou_masks(high,&large,0.4),"links":q.connectivity,"topology":q.topology,
        "pairs":links,"pairs256":pairs,"image":encode_ink_to_png_data_url(&ink,128,[26,35,32]),
        "image256":encode_ink_to_png_data_url(&large,256,[26,35,32]),"kage":g.to_kage_string()});
    let strokes = &rendered.strokes;
    if let Some(start) = strokes.iter().position(|s| s.source_entry_idx != 0) {
        let tail = &strokes[start..];
        let split = if let Some(raw) = body {
            // Group by the original child indices, but take the outlines from
            // the complete glyph to preserve contextual rendering.
            let sub = parse_kage_doc(raw).ok()?;
            let ex = expand_doc_glyph(&sub, store, 16);
            if sub.entries.len() != 2
                || sub.component_count() != 2
                || ex.truncated_depth
                || !ex.missing_refs.is_empty()
                || ex.strokes.len() != tail.len()
            {
                return None;
            }
            ex.source_entry_indices.iter().position(|&i| i == 1)
        } else if g.entries.len() == 3 {
            tail.iter().position(|s| s.source_entry_idx == 2)
        } else {
            None
        };
        if let Some(n) = split
            && n > 0
        {
            let a = extent(&rasterize_rendered_strokes(&tail[..n], 128));
            let b = extent(&rasterize_rendered_strokes(&tail[n..], 128));
            if let (Some(a), Some(b)) = (a, b) {
                result["bounds"] = json!([a, b]);
                result["roles"] = json!(missing::roles(a, b));
                result["counts"] = json!([n, tail.len() - n]);
            }
        }
    }
    Some(result)
}

pub(super) fn initialize(
    root: &KageGlyph,
    store: &MemoryGlyphStore,
    anchors: [Bounds; 2],
    slot: Option<usize>,
) -> Option<KageGlyph> {
    let mut g = root.clone();
    for (idx, (entry, [l, t, r, b])) in g.entries[1..].iter_mut().zip(anchors).enumerate() {
        if slot.is_some_and(|s| s != idx + 1) {
            continue;
        }
        let solo = KageGlyph {
            entries: vec![entry.clone()],
        };
        let [x, y, right, bottom] = extent(&rasterize_doc_glyph(&solo, store, style(), 128))?;
        let KageEntry::Component(c) = entry else {
            return None;
        };
        if [c.x1, c.y1, c.x2, c.y2] != [0., 0., 200., 200.] {
            return None;
        }
        (c.x1, c.x2) = transfer::ink_axis([x, right], [l, r])?;
        (c.y1, c.y2) = transfer::ink_axis([y, bottom], [t, b])?;
    }
    parse_kage_doc(&g.to_kage_string()).ok()
}

// Single sweep with a fixed order and budget. No use of the definition's
// coordinates, 256 px score, or connectivity to select the winning position.
fn sweep(
    target: &TargetGlyph,
    store: &MemoryGlyphStore,
    mut g: KageGlyph,
    slots: &[usize],
) -> Option<KageGlyph> {
    for &slot in slots {
        let (mut best, center) = missing::rank::fit_one(target, store, slot, &g)?;
        g = center.clone();
        for trial in missing::rank::place::around(&center, slot) {
            let ink = rasterize_doc_glyph(&trial, store, style(), 128);
            let score = iou_masks(&target.features_128.ink, &ink, 0.4);
            if score > best {
                best = score;
                g = trial;
            }
        }
    }
    Some(g)
}

pub(super) fn measure(
    request: &Request,
    root: &KageGlyph,
    store: &MemoryGlyphStore,
    target: &TargetGlyph,
    path: &kurbo::BezPath,
) -> Option<Value> {
    let high = rasterize_path_f32(path, 256);
    let slots: &[usize] = match (request.slot, request.move_sibling) {
        (None, false) => &[1, 2],
        (Some(1), false) => &[1],
        (Some(2), false) => &[2],
        (Some(1), true) => &[1, 2],
        (Some(2), true) => &[2, 1],
        _ => return None,
    };
    if request.slot.is_some() && request.anchors.is_none() {
        return None;
    }
    if request.anchors.is_some() || request.refine {
        if request.body.is_some()
            || (request.anchors.is_some() && request.refine)
            || root.entries.len() != 3
            || root.component_count() != 3
        {
            return None;
        }
        let start = match request.anchors {
            Some(a) => initialize(root, store, a, request.slot)?,
            None => root.clone(),
        };
        let best = sweep(target, store, start, slots)?;
        return inspect(&best, store, target, &high, None);
    }
    inspect(root, store, target, &high, request.body.as_deref())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn side_bearings_and_bad_bounds() {
        assert_eq!(
            transfer::ink_axis([20., 180.], [30., 110.]),
            Some((20., 120.))
        );
        assert!(transfer::ink_axis([20., 20.], [30., 100.]).is_none());
        assert!(transfer::ink_axis([20., 180.], [100., 30.]).is_none());
        assert!(transfer::ink_axis([20., 180.], [0., 201.]).is_none());
    }

    #[test]
    fn nested_ink_follows_reversed_painted_order() {
        let mut store = MemoryGlyphStore::new();
        store.ignore_version = false;
        store.insert("cap", "1:0:0:10:20:190:20");
        store.insert("a@3", "1:0:0:30:40:160:40$1:0:0:40:80:160:80");
        store.insert("b", "1:0:0:30:60:160:60");
        let body = "99:0:0:115:0:200:200:a@3$99:0:0:0:0:85:200:b";
        store.insert("body", body);
        let root = parse_kage_doc("99:0:0:0:0:200:100:cap$99:0:0:10:80:190:180:body").unwrap();
        let rendered = render_doc_glyph(&root, &store, style());
        let target = build_target_glyph(
            "nested",
            rasterize_rendered(&rendered, 128),
            ScriptHint::Kanji,
            0.4,
            1,
            false,
        );
        let measured = inspect(
            &root,
            &store,
            &target,
            &rasterize_rendered(&rendered, 256),
            Some(body),
        )
        .unwrap();
        assert_eq!(measured["roles"], json!(["right", "left"]));
        assert_eq!(measured["counts"], json!([2, 1]));
        assert!(measured["bounds"][0][1].as_f64().unwrap() > 80.);
        assert!(
            inspect(
                &root,
                &store,
                &target,
                &rasterize_rendered(&rendered, 256),
                Some("99:0:0:0:0:200:200:b")
            )
            .is_none()
        );
    }

    #[test]
    fn single_fit_preserves_neighbor_and_version() {
        let mut store = MemoryGlyphStore::new();
        store.ignore_version = false;
        store.insert("a@3", "1:0:0:30:40:160:40$1:0:0:40:80:160:80");
        let root =
            parse_kage_doc("99:0:0:0:0:200:60:a@3$99:0:0:1:60:91:199:a@3$99:0:0:0:0:200:200:a@3")
                .unwrap();
        let start = initialize(&root, &store, [[0.; 4], [105., 73., 180., 102.]], Some(2)).unwrap();
        let ink = rasterize_doc_glyph(&root, &store, style(), 128);
        let target = build_target_glyph("fixed", ink, ScriptHint::Kanji, 0.4, 1, false);
        let result = sweep(&target, &store, start, &[2])
            .unwrap()
            .to_kage_string();
        assert_eq!(
            root.to_kage_string().rsplit_once('$').unwrap().0,
            result.rsplit_once('$').unwrap().0
        );
        assert!(result.ends_with(":a@3"));
    }
}

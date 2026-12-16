//! Offline WebAssembly adapter for the very same engine and weights
//! compiled in build-font. Inputs stay in the current page's memory.
#[allow(dead_code)]
mod optical;
#[allow(dead_code)]
mod preserve;
use kurbo::BezPath;
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams,
    finish::{
        Mode, Pen,
        cut::{AXES, Cut, role},
    },
    render_gothic_strokes_per_stroke, to_svg_path,
};
use moji_kage_format::{GlyphStore, MemoryGlyphStore, Stroke, expand_glyph, parse_kage};
use serde_json::{Value, json};
use std::{cell::RefCell, collections::HashSet};

// Shared bounded reader for plain KAGE and the editor's KAGE+dependencies
// text, extracted from the existing local import tool by wasm.py.
include!("reader.rs");

struct Models {
    mincho: MinchoParams,
    gothic: GothicParams,
    widths: optical::Pen,
    book: Pen,
    wide: Pen,
}
impl Models {
    fn new() -> Check<Self> {
        Ok(Self {
            mincho: serde_json::from_slice(include_bytes!("mincho-v6.json"))
                .map_err(|e| e.to_string())?,
            gothic: serde_json::from_slice(include_bytes!("gothic-v4.json"))
                .map_err(|e| e.to_string())?,
            widths: optical::Pen::parse(include_bytes!("ink-weights.json"))?,
            book: Pen::parse(include_bytes!("book.json"))?,
            wide: Pen::parse(include_bytes!("wide.json"))?,
        })
    }
}
thread_local! {
    static TOOLS:Check<Models>=Models::new();
}

fn paths(layers: &[BezPath]) -> Check<Vec<String>> {
    if layers
        .iter()
        .any(|v| !v.is_finite() || v.elements().len() > 2048)
    {
        return Err("描画できない輪郭があります。".into());
    }
    Ok(layers.iter().map(to_svg_path).collect())
}

fn run(bytes: &[u8]) -> Check<Value> {
    let Some((&first, raw)) = bytes.split_first() else {
        return Err("KAGE 原稿を入力してください。".into());
    };
    let w = match first {
        b'L' => -1,
        b'R' => 0,
        b'M' => 1,
        _ => return Err("太さの指定を確認してください。".into()),
    };
    let (name, store) = load_source(raw)?;
    let glyph = expand_glyph(&store, &name, 12);
    TOOLS.with(|res| {
        let models = res.as_ref().map_err(Clone::clone)?;
        let strokes = &glyph.strokes;
        let params = &models.mincho;
        let a = optical::analyze(strokes, params);
        let regular = || {
            a.iter()
                .map(|s| optical::draw(s, params, [0.; 5]))
                .collect::<Vec<_>>()
        };
        let layers = if w == 0 {
            regular()
        } else {
            let factors = models.widths.predict(&a, optical::Response::Stroke);
            preserve::balanced(&a, params, &factors, usize::from(w > 0)).0
        };
        if layers.iter().all(|v| v.elements().is_empty()) {
            return Err("描画できる画がありません。".into());
        }
        let mut faces = serde_json::Map::new();
        faces.insert("source".into(), json!({"paths":paths(&layers)?}));
        for pen in [&models.book, &models.wide] {
            if w != 0 && pen.style() == "wide" {
                continue;
            }
            for mode in [Mode::Context, Mode::Fixed] {
                let mut shape = layers.clone();
                let log = pen.apply_for_print(&a, &mut shape, w, mode)?;
                let key = pen.style().to_owned() + if mode == Mode::Fixed { "Fixed" } else { "" };
                faces.insert(key, json!({"paths":paths(&shape)?,"marks":log}));
            }
        }
        if w == 0 {
            let opts = GothicRenderOptions {
                params: models.gothic,
                ..Default::default()
            };
            let sans =
                render_gothic_strokes_per_stroke(strokes, &opts).map_err(|e| e.to_string())?;
            faces.insert("gothic".into(), json!({"paths":paths(&sans)?}));
        }
        let mut guides = vec![];
        for (i, s) in strokes.iter().enumerate() {
            let pos = s.end_point();
            let k = role(s);
            let focus = k
                .and_then(|j| Cut::new(j, &layers[i]))
                .map(|cut| {
                    let (dx, dy) = AXES[cut.kind];
                    let back = if cut.kind == 3 { 47. } else { 51. };
                    let left = if cut.kind == 3 { 75. } else { 0. };
                    [
                        (cut.origin.x + (cut.depth - back) * dx - left * dy) / 5.,
                        (cut.origin.y + (cut.depth - back) * dy + left * dx) / 5.,
                    ]
                })
                .unwrap_or([pos.x, pos.y]);
            let points: Vec<_> = s.all_points().iter().map(|v| [v.x, v.y]).collect();
            let item = glyph.source_entry_indices[i];
            guides.push(json!({"entry":item,"kind":format!("{:?}",s.kind()),
                "head":s.head().raw,"tail":s.tail().raw,"role":k,"focus":focus,"points":points}));
        }
        Ok(json!({"name":name,"sources":store.len(),"weight":w,"guides":guides,"faces":faces}))
    })
}

//! A private, in-browser renderer for a user's KAGE definition.
//! The production website and its stores never see the input.
use kurbo::{BezPath, PathEl, Point};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, remove_overlaps_checked,
    render_gothic_strokes_per_stroke, render_strokes_per_stroke,
};
use moji_kage_format::{
    ExpandedStroke, GlyphStore, MemoryGlyphStore, Stroke, StrokeKind, expand_glyph, parse_kage,
};
use serde_json::{Value, json};
use std::{cell::RefCell, collections::HashSet};

type Check<T> = Result<T, String>;
const MAX_INPUT: usize = 131072;
const MAX_MARKS: usize = 96;
const MAX_NODES: usize = 512;

fn check_name(s: &str) -> Check<()> {
    if s.is_empty()
        || s.len() > 160
        || s.chars()
            .any(|c| c.is_whitespace() || c.is_control() || "|:$".contains(c))
    {
        return Err("字名または部品名を確認してください。".into());
    }
    Ok(())
}

fn validate(data: &str) -> Check<()> {
    let mut seen = 0;
    for seg in data.split('$').map(str::trim).filter(|s| !s.is_empty()) {
        seen += 1;
        if seen > MAX_NODES || seg.len() > 320 {
            return Err("一つの字の記述が長すぎます。".into());
        }
        let fields = seg.split(':').map(str::trim).collect::<Vec<_>>();
        let kind = fields[0]
            .parse::<i32>()
            .map_err(|_| "画種が数値ではありません。")?;
        if kind == 0 && matches!(fields.get(1), Some(&"-1" | &"0")) {
            continue;
        }
        if fields.len() > 18 || kind < 0 || kind > 999999 {
            return Err("未対応の画種です。".into());
        }
        for (n, s) in fields.iter().enumerate().skip(1) {
            if kind == 99 && n == 7 {
                check_name(s)?;
                continue;
            }
            if s.is_empty() && n > 6 {
                continue;
            }
            let limit = if n < 3 { 999999. } else { 1024. };
            if !matches!(s.parse::<f64>(),Ok(n) if n.is_finite()&&n.abs()<=limit) {
                return Err(format!("第{seen}項の数値を確認してください。"));
            }
        }
        if parse_kage(seg).len() != 1 {
            return Err(format!("第{seen}項の画を読み取れません。"));
        }
    }
    if seen == 0 {
        return Err("空の画を読み込めません。".into());
    }
    Ok(())
}

fn bundle(body: &str) -> Check<(String, MemoryGlyphStore)> {
    let mut store = MemoryGlyphStore::new();
    let body = body.trim_start_matches('\u{feff}').trim();
    if body.is_empty() || body.len() > MAX_INPUT {
        return Err("空のファイルまたは大きすぎるファイルです。".into());
    }
    if !body.contains('|') {
        let data = body
            .lines()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .collect::<Vec<_>>()
            .join("$");
        validate(&data)?;
        store.insert("custom-glyph", data);
        return Ok(("custom-glyph".into(), store));
    }
    let mut first = None;
    for line in body.lines().map(str::trim).filter(|s| !s.is_empty()) {
        if line.chars().all(|c| "-+ ".contains(c)) {
            continue;
        }
        let parts = line.split('|').map(str::trim).collect::<Vec<_>>();
        let [name, other, data] = parts.as_slice() else {
            return Err("各行を「字名 | 関連字 | KAGE」の形式にしてください。".into());
        };
        if *name == "name" && *other == "related" && *data == "data" {
            continue;
        }
        check_name(name)?;
        if store.contains_exact(name) {
            return Err(format!("部品 {name} が重複しています。"));
        }
        if store.len() >= MAX_NODES {
            return Err("部品数が多すぎます。".into());
        }
        validate(data).map_err(|e| format!("{name}　{e}"))?;
        let id = (*name).to_owned();
        first.get_or_insert_with(|| id.clone());
        store.insert(id, *data);
    }
    Ok((first.ok_or("字が見つかりません。")?, store))
}

fn visit(
    store: &MemoryGlyphStore,
    id: &str,
    chain: &mut HashSet<String>,
    budget: &mut usize,
) -> Check<()> {
    let (key, data) = store
        .get_resolved(id)
        .ok_or_else(|| format!("部品 {id} がありません。「KAGE+依存出力」で保存してください。"))?;
    if chain.len() > 12 || !chain.insert(key.to_owned()) {
        return Err(format!("部品 {id} が循環しているか、深すぎます。"));
    }
    let strokes = parse_kage(data);
    *budget = budget
        .checked_sub(strokes.len())
        .ok_or("展開後の項目が多すぎます。")?;
    for stroke in strokes {
        if let Stroke::ComponentRef { name, .. } = stroke {
            visit(store, &name, chain, budget)?
        }
    }
    chain.remove(key);
    Ok(())
}

fn guide(s: &ExpandedStroke) -> Option<[f64; 4]> {
    // Match the reference experiment's two-decimal centreline, including
    // strokes on the exact classification thresholds.
    let rounded = |v: f64| (v * 100.).round() / 100. * 5.;
    let first = s.start_point();
    let last = s.end_point();
    let dx = rounded(last.x) - rounded(first.x);
    let dy = rounded(last.y) - rounded(first.y);
    let role = match s.tail().raw.unsigned_abs() % 100 {
        4 => 3,
        0 if s.kind() == StrokeKind::Straight && dx > 120. && dy.abs() < 0.16 * dx => 0,
        7 if dx < -55. && dy > 50. => 1,
        0 if s.kind() != StrokeKind::Straight && dx > 70. && dy > 42. => 2,
        _ => return None,
    };
    let length = s
        .all_points()
        .windows(2)
        .map(|p| (p[1].x - p[0].x).hypot(p[1].y - p[0].y))
        .sum::<f64>()
        * 5.;
    if length < 83. {
        return None;
    }
    Some([role as f64, rounded(last.x), rounded(last.y), length])
}

// Produce compact line/cubic programs in the same y-down frame as the editor.
// Quadratic segments are raised in degree, never sampled into straight lines.
fn outlines(path: &BezPath) -> Check<Vec<Vec<f64>>> {
    let moves = path
        .elements()
        .iter()
        .filter(|e| matches!(e, PathEl::MoveTo(_)))
        .count();
    let clean;
    let source = if moves > 1 {
        let (p, ok) = remove_overlaps_checked(path);
        if !ok {
            return Err("一画の重なりを解消できませんでした。".into());
        }
        clean = p;
        &clean
    } else {
        path
    };
    let mut shapes = Vec::new();
    let mut ring = Vec::new();
    let mut start = Point::ORIGIN;
    let mut here = start;
    fn add(row: &mut Vec<f64>, v: Point) -> Check<()> {
        if !(v.x.is_finite() && v.y.is_finite() && v.x.abs() < 700. && v.y.abs() < 700.) {
            return Err("字面の範囲を大きく超えた輪郭です。".into());
        }
        // Use identical units at each stage of the atlas pipeline. A
        // different order changes which side of a seam a vertex is on.
        let design = |x: f64| (x * 100.).round() / 100. * 0.64 * (1000. / 128.);
        row.extend([design(v.x), design(v.y)]);
        Ok(())
    }
    for el in source.elements().iter().copied() {
        match el {
            PathEl::MoveTo(p) => {
                if !ring.is_empty() {
                    return Err("閉じていない輪郭です。".into());
                }
                start = p;
                here = p;
                add(&mut ring, p)?
            }
            PathEl::LineTo(p) => {
                ring.push(1.);
                add(&mut ring, p)?;
                here = p
            }
            PathEl::QuadTo(a, b) => {
                ring.push(3.);
                add(&mut ring, here.lerp(a, 2. / 3.))?;
                add(&mut ring, b.lerp(a, 2. / 3.))?;
                add(&mut ring, b)?;
                here = b;
            }
            PathEl::CurveTo(a, b, c) => {
                ring.push(3.);
                add(&mut ring, a)?;
                add(&mut ring, b)?;
                add(&mut ring, c)?;
                here = c;
            }
            PathEl::ClosePath => {
                if here != start {
                    ring.push(1.);
                    add(&mut ring, start)?
                }
                if ring.len() >= 8 {
                    shapes.push(std::mem::take(&mut ring))
                }
                ring.clear();
                here = start
            }
        }
    }
    if !ring.is_empty() {
        if here != start {
            ring.push(1.);
            add(&mut ring, start)?
        }
        if ring.len() >= 8 {
            shapes.push(ring)
        }
    }
    if shapes.len() > 12 || shapes.iter().any(|p| p.len() > 8192) {
        return Err("一画の輪郭が複雑すぎます。".into());
    }
    Ok(shapes)
}

fn run(input: &[u8]) -> Check<Value> {
    let raw = std::str::from_utf8(input).map_err(|_| "UTF-8 のファイルを指定してください。")?;
    let (id, store) = bundle(raw)?;
    let mut budget = MAX_NODES;
    visit(&store, &id, &mut HashSet::new(), &mut budget)?;
    let glyph = expand_glyph(&store, &id, 12);
    if !glyph.missing_refs.is_empty()
        || glyph.truncated_depth
        || glyph.strokes.is_empty()
        || glyph.strokes.len() > MAX_MARKS
    {
        return Err(format!(
            "依存部品を含めて1〜{MAX_MARKS}画の字を指定してください。"
        ));
    }
    for point in glyph.strokes.iter().flat_map(|s| s.all_points()) {
        if !(point.x.is_finite()
            && point.y.is_finite()
            && point.x.abs() <= 430.
            && point.y.abs() <= 430.)
        {
            return Err("展開後の座標を確認してください。".into());
        }
    }
    let mp: MinchoParams = serde_json::from_str(include_str!("mincho-v6.json"))
        .map_err(|_| "明朝の設定が読めません。")?;
    let gp: GothicParams = serde_json::from_str(include_str!("gothic-v4.json"))
        .map_err(|_| "ゴシックの設定が読めません。")?;
    let mincho = render_strokes_per_stroke(
        &glyph.strokes,
        &RenderOptions {
            params: mp,
            ..Default::default()
        },
    )
    .map_err(|e| e.to_string())?;
    let gothic = render_gothic_strokes_per_stroke(
        &glyph.strokes,
        &GothicRenderOptions {
            params: gp,
            ..Default::default()
        },
    )
    .map_err(|e| e.to_string())?;
    let mut result = Vec::new();
    for (i, s) in glyph.strokes.iter().enumerate() {
        let serif = outlines(&mincho[i])?;
        let sans = outlines(&gothic[i])?;
        if serif.is_empty() || sans.is_empty() {
            return Err(format!("{}画目から輪郭を作れません。", i + 1));
        }
        result.push(json!([guide(s), serif, sans]));
    }
    Ok(json!({"id":id,"strokes":result,"sources":store.len()}))
}

thread_local! {
    static BUFFER:RefCell<Vec<u8>>=const{RefCell::new(Vec::new())};
}
#[unsafe(no_mangle)]
pub extern "C" fn reserve(len: usize) -> *mut u8 {
    assert!(len <= MAX_INPUT);
    BUFFER.with_borrow_mut(|b| {
        b.resize(len, 0);
        b.as_mut_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn render() -> *const u8 {
    BUFFER.with_borrow_mut(|b| {
        let value = run(b).unwrap_or_else(|msg| json!({"error":msg}));
        *b = serde_json::to_vec(&value).unwrap();
        b.as_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn count() -> usize {
    BUFFER.with_borrow(|b| b.len())
}

use leptos::prelude::*;
use moji_kage_format::doc::{KageEntry, Point, StrokeKind, parse_kage_lossy};

use crate::state::EditorState;

const HEAD_OPTIONS: &[(u32, &str)] = &[
    (0, "0: 開放"),
    (2, "2: 横接"),
    (7, "7: 細入"),
    (12, "12: 左上"),
    (22, "22: 右上"),
    (32, "32: 縦接"),
];

const TAIL_OPTIONS: &[(u32, &str)] = &[
    (0, "0: 開放"),
    (2, "2: 横接"),
    (4, "4: 右払"),
    (5, "5: 左跳"),
    (6, "6: 上跳"),
    (7, "7: 左払"),
    (8, "8: 止め"),
    (13, "13: 左下"),
    (23, "23: 右下"),
    (32, "32: 縦接"),
];

fn convert_stroke_kind(pts: &[Point], new_kind: StrokeKind) -> Vec<Point> {
    let p0 = pts.first().copied().unwrap_or(Point::new(40.0, 100.0));
    let p_last = pts.last().copied().unwrap_or(Point::new(160.0, 100.0));
    match new_kind.point_count() {
        2 => vec![p0, p_last],
        3 => {
            if pts.len() == 3 {
                pts.to_vec()
            } else {
                vec![p0, p0.lerp(p_last, 0.5), p_last]
            }
        }
        4 => {
            if pts.len() == 4 {
                pts.to_vec()
            } else {
                vec![p0, p0.lerp(p_last, 0.33), p0.lerp(p_last, 0.67), p_last]
            }
        }
        _ => pts.to_vec(),
    }
}

#[component]
pub fn StrokeInspector(state: EditorState) -> impl IntoView {
    let parsed_memo = Memo::new(move |_| state.parsed());

    view! {
        <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center">
                <span class="card-title">"画・部品リスト"</span>
                <div style="display:flex;gap:4px">
                    <button
                        title="複製"
                        on:click=move |_| {
                            if let Some(idx) = state.selected_entry.get_untracked() {
                                let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                if idx < g.entries.len() {
                                    let dup = g.entries[idx].clone();
                                    g.entries.insert(idx + 1, dup);
                                    state.set_kage_with_history(g.to_kage_string());
                                    state.selected_entry.set(Some(idx + 1));
                                }
                            }
                        }
                    >"複製"</button>
                    <button
                        class="danger"
                        title="削除"
                        on:click=move |_| {
                            if let Some(idx) = state.selected_entry.get_untracked() {
                                let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                if idx < g.entries.len() {
                                    g.entries.remove(idx);
                                    state.set_kage_with_history(g.to_kage_string());
                                    state.selected_entry.set(if g.entries.is_empty() { None } else { Some(idx.min(g.entries.len() - 1)) });
                                }
                            }
                        }
                    >"削除"</button>
                </div>
            </div>

            <div class="stroke-list">
                {move || {
                    let (glyph, _) = parsed_memo.get();
                    let sel = state.selected_entry.get();
                    glyph.entries.into_iter().enumerate().map(|(i, e)| {
                        let label = match &e {
                            KageEntry::Stroke(s) => format!("#{} {} ({}→{})", i + 1, s.kind.label_ja(), s.head, s.tail),
                            KageEntry::Component(c) => format!("#{} 部品: {}", i + 1, c.name),
                            KageEntry::Transform(t) => format!("#{} 変形 0:{}", i + 1, t.a1),
                        };
                        view! {
                            <div
                                class="stroke-row"
                                class:selected=move || sel == Some(i)
                                on:click=move |_| state.selected_entry.set(Some(i))
                            >
                                <span>{label}</span>
                            </div>
                        }
                    }).collect_view()
                }}
            </div>
        </div>

        // Selected entry detail inspector
        <div class="card">
            <span class="card-title">"選択中の属性"</span>
            {move || {
                let (glyph, _) = parsed_memo.get();
                let Some(idx) = state.selected_entry.get() else {
                    return view! { <span style="color:var(--muted)">"画または部品をクリックしてください"</span> }.into_any();
                };
                let Some(entry) = glyph.entries.get(idx).cloned() else {
                    return view! { <span style="color:var(--muted)">"選択範囲外"</span> }.into_any();
                };

                match entry {
                    KageEntry::Stroke(s) => {
                        let kinds = [
                            StrokeKind::Straight,
                            StrokeKind::Curve,
                            StrokeKind::Bend,
                            StrokeKind::Otsu,
                            StrokeKind::Cubic,
                            StrokeKind::VertCurve,
                        ];
                        let cur_kind = s.kind;
                        let cur_head = s.head_shape();
                        let cur_tail = s.tail_shape();
                        let pts = s.points.clone();
                        view! {
                            <div style="display:flex;flex-direction:column;gap:8px">
                                <div class="grid-3">
                                    {kinds.into_iter().map(|k| {
                                        view! {
                                            <button
                                                class:active=move || cur_kind == k
                                                on:click=move |_| {
                                                    let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                                    if let Some(KageEntry::Stroke(st)) = g.entries.get_mut(idx) {
                                                        st.kind = k;
                                                        st.points = convert_stroke_kind(&st.points, k);
                                                        state.set_kage_with_history(g.to_kage_string());
                                                    }
                                                }
                                            >{k.label_ja()}</button>
                                        }
                                    }).collect_view()}
                                </div>

                                <div class="grid-2">
                                    <label style="display:flex;flex-direction:column;gap:2px;font-size:11px">
                                        "始点 (a1)"
                                        <select
                                            on:change=move |ev| {
                                                if let Ok(h) = event_target_value(&ev).parse::<u32>() {
                                                    let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                                    if let Some(KageEntry::Stroke(st)) = g.entries.get_mut(idx) {
                                                        st.head = h;
                                                        state.set_kage_with_history(g.to_kage_string());
                                                    }
                                                }
                                            }
                                        >
                                            {HEAD_OPTIONS.iter().map(|&(val, lbl)| {
                                                view! { <option value=val.to_string() selected=move || cur_head == val>{lbl}</option> }
                                            }).collect_view()}
                                        </select>
                                    </label>
                                    <label style="display:flex;flex-direction:column;gap:2px;font-size:11px">
                                        "終点 (a2)"
                                        <select
                                            on:change=move |ev| {
                                                if let Ok(t) = event_target_value(&ev).parse::<u32>() {
                                                    let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                                    if let Some(KageEntry::Stroke(st)) = g.entries.get_mut(idx) {
                                                        st.tail = t;
                                                        state.set_kage_with_history(g.to_kage_string());
                                                    }
                                                }
                                            }
                                        >
                                            {TAIL_OPTIONS.iter().map(|&(val, lbl)| {
                                                view! { <option value=val.to_string() selected=move || cur_tail == val>{lbl}</option> }
                                            }).collect_view()}
                                        </select>
                                    </label>
                                </div>

                                <div style="display:flex;flex-direction:column;gap:4px">
                                    {pts.into_iter().enumerate().map(|(pi, pt)| {
                                        view! {
                                            <div class="grid-2">
                                                <label style="display:flex;align-items:center;gap:4px;font-size:11px">
                                                    {format!("x{}", pi + 1)}
                                                    <input
                                                        type="number"
                                                        step="1"
                                                        style="width:100%"
                                                        prop:value=format!("{:.0}", pt.x)
                                                        on:change=move |ev| {
                                                            if let Ok(v) = event_target_value(&ev).parse::<f32>() {
                                                                let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                                                if let Some(KageEntry::Stroke(st)) = g.entries.get_mut(idx) {
                                                                    if pi < st.points.len() { st.points[pi].x = v; }
                                                                    state.set_kage_with_history(g.to_kage_string());
                                                                }
                                                            }
                                                        }
                                                    />
                                                </label>
                                                <label style="display:flex;align-items:center;gap:4px;font-size:11px">
                                                    {format!("y{}", pi + 1)}
                                                    <input
                                                        type="number"
                                                        step="1"
                                                        style="width:100%"
                                                        prop:value=format!("{:.0}", pt.y)
                                                        on:change=move |ev| {
                                                            if let Ok(v) = event_target_value(&ev).parse::<f32>() {
                                                                let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                                                if let Some(KageEntry::Stroke(st)) = g.entries.get_mut(idx) {
                                                                    if pi < st.points.len() { st.points[pi].y = v; }
                                                                    state.set_kage_with_history(g.to_kage_string());
                                                                }
                                                            }
                                                        }
                                                    />
                                                </label>
                                            </div>
                                        }
                                    }).collect_view()}
                                </div>
                            </div>
                        }.into_any()
                    }
                    KageEntry::Component(c) => {
                        view! {
                            <div style="display:flex;flex-direction:column;gap:8px">
                                <label style="display:flex;flex-direction:column;gap:2px;font-size:11px">
                                    "部品名"
                                    <input
                                        type="text"
                                        prop:value=c.name
                                        on:change=move |ev| {
                                            let name = event_target_value(&ev);
                                            let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                            if let Some(KageEntry::Component(comp)) = g.entries.get_mut(idx) {
                                                comp.name = name;
                                                state.set_kage_with_history(g.to_kage_string());
                                            }
                                        }
                                    />
                                </label>
                                <div class="grid-2">
                                    <label style="font-size:11px">"x1"<input type="number" prop:value=format!("{:.0}", c.x1) on:change=move |ev| {
                                        if let Ok(v) = event_target_value(&ev).parse::<f32>() {
                                            let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                            if let Some(KageEntry::Component(comp)) = g.entries.get_mut(idx) { comp.x1 = v; }
                                            state.set_kage_with_history(g.to_kage_string());
                                        }
                                    }/></label>
                                    <label style="font-size:11px">"y1"<input type="number" prop:value=format!("{:.0}", c.y1) on:change=move |ev| {
                                        if let Ok(v) = event_target_value(&ev).parse::<f32>() {
                                            let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                            if let Some(KageEntry::Component(comp)) = g.entries.get_mut(idx) { comp.y1 = v; }
                                            state.set_kage_with_history(g.to_kage_string());
                                        }
                                    }/></label>
                                    <label style="font-size:11px">"x2"<input type="number" prop:value=format!("{:.0}", c.x2) on:change=move |ev| {
                                        if let Ok(v) = event_target_value(&ev).parse::<f32>() {
                                            let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                            if let Some(KageEntry::Component(comp)) = g.entries.get_mut(idx) { comp.x2 = v; }
                                            state.set_kage_with_history(g.to_kage_string());
                                        }
                                    }/></label>
                                    <label style="font-size:11px">"y2"<input type="number" prop:value=format!("{:.0}", c.y2) on:change=move |ev| {
                                        if let Ok(v) = event_target_value(&ev).parse::<f32>() {
                                            let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                            if let Some(KageEntry::Component(comp)) = g.entries.get_mut(idx) { comp.y2 = v; }
                                            state.set_kage_with_history(g.to_kage_string());
                                        }
                                    }/></label>
                                </div>
                                <button class="primary" on:click=move |_| state.expand_selected_component()>
                                    "部品を展開 (Expand to Strokes)"
                                </button>
                            </div>
                        }.into_any()
                    }
                    KageEntry::Transform(_) => view! { <span>"変形指令 (0:...)"</span> }.into_any(),
                }
            }}
        </div>

        // Bidirectional raw KAGE editor
        <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center">
                <span class="card-title">"KAGE 定義テキスト"</span>
                <button
                    on:click=move |_| {
                        let (g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                        state.set_kage_with_history(g.to_kage_string());
                    }
                >"整形"</button>
            </div>
            <textarea
                class="kage-textarea"
                prop:value=move || state.kage_text.get()
                on:input=move |ev| {
                    state.kage_text.set(event_target_value(&ev));
                }
            />
            {move || {
                let (_, diags) = parsed_memo.get();
                if diags.is_empty() {
                    ().into_any()
                } else {
                    view! {
                        <div style="color:var(--bad);font-size:11px">
                            {diags.join(" / ")}
                        </div>
                    }.into_any()
                }
            }}
        </div>
    }
}

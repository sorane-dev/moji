use leptos::prelude::*;
use moji_kage::{
    centerline_to_svg_path, parse_kage_lossy, render_glyph, stroke_to_svg_path, KageEntry, Point,
    StyleParams,
};
use wasm_bindgen::JsCast;

use crate::state::{DragHandle, DragKind, EditorState, ToolMode, ViewMode};

fn client_to_kage_point(el: &web_sys::Element, client_x: i32, client_y: i32) -> Point {
    let rect = el.get_bounding_client_rect();
    let w = rect.width().max(1.0);
    let h = rect.height().max(1.0);
    let x = ((client_x as f64 - rect.left()) / w * 200.0) as f32;
    let y = ((client_y as f64 - rect.top()) / h * 200.0) as f32;
    Point::new(x.clamp(0.0, 200.0), y.clamp(0.0, 200.0))
}

#[component]
pub fn GlyphCanvas(state: EditorState) -> impl IntoView {
    let svg_ref = NodeRef::<leptos::svg::Svg>::new();

    let rendered = Memo::new(move |_| {
        let (glyph, _) = state.parsed();
        let store = state.component_store.get();
        let style = state.font_style.get();
        render_glyph(&glyph, &store, StyleParams::for_style(style))
    });

    let mincho_v2_d = Memo::new(move |_| {
        if state.font_style.get() == moji_kage::FontStyle::Mincho && state.use_mincho_v2.get() {
            let store = state.component_store.get();
            crate::engine_bridge::render_mincho_v2_svg_d(&state.kage_text.get(), &store, false).ok()
        } else {
            None
        }
    });

    let live_quality = Memo::new(move |_| state.compute_live_quality());
    let diff_url = Memo::new(move |_| {
        if state.view_mode.get() == ViewMode::DiffHeatmap {
            state.compute_diff_heatmap_url()
        } else {
            None
        }
    });

    let on_stage_pointer_down = move |ev: web_sys::PointerEvent| {
        if let ToolMode::AddStroke(_kind) = state.tool_mode.get_untracked() {
            if let Some(el) = svg_ref.get() {
                let elem: &web_sys::Element = el.unchecked_ref();
                let pt = client_to_kage_point(elem, ev.client_x(), ev.client_y());
                state.drawing_start.set(Some(pt));
                state.drawing_cur.set(Some(pt));
                let _ = elem.set_pointer_capture(ev.pointer_id());
            }
        }
    };

    let on_stage_pointer_move = move |ev: web_sys::PointerEvent| {
        let Some(el) = svg_ref.get() else { return };
        let elem: &web_sys::Element = el.unchecked_ref();
        let pt = client_to_kage_point(elem, ev.client_x(), ev.client_y());

        if state.drawing_start.get_untracked().is_some() {
            state.drawing_cur.set(Some(pt));
            return;
        }

        if let Some(drag) = state.dragging.get_untracked() {
            let sx = state.snap_val(pt.x);
            let sy = state.snap_val(pt.y);
            state.mutate_glyph_silent(|glyph| {
                if drag.entry_idx >= glyph.entries.len() {
                    return;
                }
                match (&mut glyph.entries[drag.entry_idx], drag.kind) {
                    (KageEntry::Stroke(s), DragKind::StrokePoint(pi)) => {
                        if pi < s.points.len() {
                            s.points[pi] = Point::new(sx, sy);
                        }
                    }
                    (KageEntry::Component(c), DragKind::ComponentCorner(corner)) => match corner {
                        0 => {
                            c.x1 = sx.min(c.x2 - 8.0);
                            c.y1 = sy.min(c.y2 - 8.0);
                        }
                        1 => {
                            c.x2 = sx.max(c.x1 + 8.0);
                            c.y1 = sy.min(c.y2 - 8.0);
                        }
                        2 => {
                            c.x2 = sx.max(c.x1 + 8.0);
                            c.y2 = sy.max(c.y1 + 8.0);
                        }
                        3 => {
                            c.x1 = sx.min(c.x2 - 8.0);
                            c.y2 = sy.max(c.y1 + 8.0);
                        }
                        4 => {
                            let w = c.x2 - c.x1;
                            let h = c.y2 - c.y1;
                            c.x1 = (sx - w * 0.5).clamp(-20.0, 200.0 - w);
                            c.y1 = (sy - h * 0.5).clamp(-20.0, 200.0 - h);
                            c.x2 = c.x1 + w;
                            c.y2 = c.y1 + h;
                        }
                        _ => {}
                    },
                    _ => {}
                }
            });
        }
    };

    let on_stage_pointer_up = move |ev: web_sys::PointerEvent| {
        if let Some(start) = state.drawing_start.get_untracked() {
            let end = state.drawing_cur.get_untracked().unwrap_or(start);
            state.drawing_start.set(None);
            state.drawing_cur.set(None);
            if let ToolMode::AddStroke(kind) = state.tool_mode.get_untracked() {
                if start.dist(end) > 4.0 {
                    let stroke = state.make_stroke_from_drag(kind, start, end);
                    let (mut glyph, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                    glyph.entries.push(KageEntry::Stroke(stroke));
                    let new_idx = glyph.entries.len() - 1;
                    state.set_kage_with_history(glyph.to_kage_string());
                    state.selected_entry.set(Some(new_idx));
                    state.tool_mode.set(ToolMode::Select);
                }
            }
        }
        if state.dragging.get_untracked().is_some() {
            state.dragging.set(None);
        }
        if let Some(el) = svg_ref.get() {
            let elem: &web_sys::Element = el.unchecked_ref();
            let _ = elem.release_pointer_capture(ev.pointer_id());
        }
    };

    view! {
        <div class="canvas-stage">
            <div class="stage-toolbar">
                <button
                    class:active=move || state.tool_mode.get() == ToolMode::Select
                    on:click=move |_| state.tool_mode.set(ToolMode::Select)
                >"選択/移動"</button>
                <button
                    class:active=move || state.tool_mode.get() == ToolMode::AddStroke(moji_kage::StrokeKind::Straight)
                    on:click=move |_| state.tool_mode.set(ToolMode::AddStroke(moji_kage::StrokeKind::Straight))
                >"+直線(1)"</button>
                <button
                    class:active=move || state.tool_mode.get() == ToolMode::AddStroke(moji_kage::StrokeKind::Curve)
                    on:click=move |_| state.tool_mode.set(ToolMode::AddStroke(moji_kage::StrokeKind::Curve))
                >"+曲線(2)"</button>
                <button
                    class:active=move || state.tool_mode.get() == ToolMode::AddStroke(moji_kage::StrokeKind::Bend)
                    on:click=move |_| state.tool_mode.set(ToolMode::AddStroke(moji_kage::StrokeKind::Bend))
                >"+折れ(3)"</button>
                <button
                    class:active=move || state.tool_mode.get() == ToolMode::AddStroke(moji_kage::StrokeKind::Cubic)
                    on:click=move |_| state.tool_mode.set(ToolMode::AddStroke(moji_kage::StrokeKind::Cubic))
                >"+複曲線(6)"</button>
                <button
                    class:active=move || state.tool_mode.get() == ToolMode::AddStroke(moji_kage::StrokeKind::VertCurve)
                    on:click=move |_| state.tool_mode.set(ToolMode::AddStroke(moji_kage::StrokeKind::VertCurve))
                >"+縦払(7)"</button>
                <select
                    on:change=move |ev| {
                        let v = event_target_value(&ev);
                        match v.as_str() {
                            "overlay" => state.view_mode.set(ViewMode::Overlay),
                            "side" => state.view_mode.set(ViewMode::SideBySide),
                            _ => state.view_mode.set(ViewMode::DiffHeatmap),
                        }
                    }
                >
                    <option value="overlay" selected=move || state.view_mode.get() == ViewMode::Overlay>"重ね合わせ (Overlay)"</option>
                    <option value="side" selected=move || state.view_mode.get() == ViewMode::SideBySide>"左右比較 (Side-by-Side)"</option>
                    <option value="diff" selected=move || state.view_mode.get() == ViewMode::DiffHeatmap>"差分ヒートマップ (Diff)"</option>
                </select>
                <label style="display:flex;align-items:center;gap:4px;font-size:11px;color:var(--muted)">
                    "グリッド:"
                    <select
                        on:change=move |ev| {
                            if let Ok(n) = event_target_value(&ev).parse::<u32>() {
                                state.grid_snap.set(n);
                            }
                        }
                    >
                        <option value="1" selected=move || state.grid_snap.get() == 1>"1"</option>
                        <option value="2" selected=move || state.grid_snap.get() == 2>"2"</option>
                        <option value="5" selected=move || state.grid_snap.get() == 5>"5"</option>
                        <option value="10" selected=move || state.grid_snap.get() == 10>"10"</option>
                    </select>
                </label>
            </div>

            <div class="canvas-pair">
                <div class="paper-frame">
                    <svg
                        node_ref=svg_ref
                        class="svg-canvas"
                        viewBox="0 0 200 200"
                        on:pointerdown=on_stage_pointer_down
                        on:pointermove=on_stage_pointer_move
                        on:pointerup=on_stage_pointer_up
                    >
                        <Show when=move || state.show_guides.get()>
                            <g stroke="#e2e8f0" stroke-width="0.4" fill="none">
                                <line x1="0" y1="50" x2="200" y2="50" stroke-dasharray="2,2" />
                                <line x1="0" y1="150" x2="200" y2="150" stroke-dasharray="2,2" />
                                <line x1="50" y1="0" x2="50" y2="200" stroke-dasharray="2,2" />
                                <line x1="150" y1="0" x2="150" y2="200" stroke-dasharray="2,2" />
                                <line x1="0" y1="100" x2="200" y2="100" stroke="#cbd5e1" stroke-width="0.7" />
                                <line x1="100" y1="0" x2="100" y2="200" stroke="#cbd5e1" stroke-width="0.7" />
                                <rect x="12" y="12" width="176" height="176" stroke="#bae6fd" stroke-width="0.7" stroke-dasharray="3,2" />
                            </g>
                        </Show>

                        {move || {
                            if state.view_mode.get() == ViewMode::Overlay {
                                state.reference_data_url.get().map(|url| {
                                    let op = state.ref_opacity.get().to_string();
                                    view! {
                                        <image href=url x="0" y="0" width="200" height="200" opacity=op />
                                    }.into_any()
                                })
                            } else if state.view_mode.get() == ViewMode::DiffHeatmap {
                                diff_url.get().map(|url| {
                                    view! {
                                        <image href=url x="0" y="0" width="200" height="200" opacity="0.92" />
                                    }.into_any()
                                })
                            } else {
                                None
                            }
                        }}

                        <g>
                            {move || {
                                let v2_d = mincho_v2_d.get();
                                let mode = state.view_mode.get();
                                let is_wire = state.font_style.get() == moji_kage::FontStyle::Wireframe;
                                if let (Some(d), false) = (v2_d, is_wire) {
                                    let base_fill = if mode == ViewMode::DiffHeatmap {
                                        "rgba(15,23,42,0.18)"
                                    } else {
                                        "#0f172a"
                                    };
                                    let hit_strokes = rendered.get().strokes;
                                    let sel = state.selected_entry.get();
                                    let hits = hit_strokes.into_iter().enumerate().map(|(i, s)| {
                                        let entry_idx = s.source_entry_idx;
                                        let is_sel = sel == Some(entry_idx);
                                        let d_stroke = stroke_to_svg_path(&s);
                                        let fill = if is_sel {
                                            "rgba(29,78,216,0.42)"
                                        } else {
                                            "transparent"
                                        };
                                        view! {
                                            <path
                                                key=i
                                                d=d_stroke
                                                fill=fill
                                                style="cursor:pointer"
                                                on:pointerdown=move |ev: web_sys::PointerEvent| {
                                                    if state.tool_mode.get_untracked() == ToolMode::Select {
                                                        ev.stop_propagation();
                                                        state.selected_entry.set(Some(entry_idx));
                                                    }
                                                }
                                            />
                                        }
                                    }).collect_view();
                                    view! {
                                        <>
                                            <path d=d fill=base_fill fill-rule="nonzero" style="pointer-events:none" />
                                            {hits}
                                        </>
                                    }.into_any()
                                } else {
                                    let sel = state.selected_entry.get();
                                    rendered.get().strokes.into_iter().enumerate().map(|(i, s)| {
                                        let entry_idx = s.source_entry_idx;
                                        let is_sel = sel == Some(entry_idx);
                                        let d = if is_wire {
                                            centerline_to_svg_path(&s)
                                        } else {
                                            stroke_to_svg_path(&s)
                                        };
                                        let fill = if is_wire {
                                            "none".to_string()
                                        } else if mode == ViewMode::DiffHeatmap {
                                            "rgba(15,23,42,0.18)".to_string()
                                        } else if is_sel {
                                            "#1d4ed8".to_string()
                                        } else {
                                            "#0f172a".to_string()
                                        };
                                        let stroke_c = if is_wire {
                                            if is_sel { "#1d4ed8" } else { "#0f172a" }
                                        } else {
                                            "none"
                                        };
                                        let stroke_w = if is_wire { "2.4" } else { "0" };
                                        view! {
                                            <path
                                                key=i
                                                d=d
                                                fill=fill
                                                stroke=stroke_c
                                                stroke-width=stroke_w
                                                stroke-linecap="round"
                                                stroke-linejoin="round"
                                                style="cursor:pointer"
                                                on:pointerdown=move |ev: web_sys::PointerEvent| {
                                                    if state.tool_mode.get_untracked() == ToolMode::Select {
                                                        ev.stop_propagation();
                                                        state.selected_entry.set(Some(entry_idx));
                                                    }
                                                }
                                            />
                                        }
                                    }).collect_view().into_any()
                                }
                            }}
                        </g>

                        // Drawing rubber-band preview
                        {move || {
                            if let (Some(a), Some(b)) = (state.drawing_start.get(), state.drawing_cur.get()) {
                                view! {
                                    <line
                                        x1=a.x y1=a.y x2=b.x y2=b.y
                                        stroke="#0ea5e9" stroke-width="2" stroke-dasharray="3,2"
                                    />
                                }.into_any()
                            } else {
                                ().into_any()
                            }
                        }}

                        // Interactive control handles
                        <Show when=move || state.show_handles.get()>
                            <g>
                                {move || {
                                    let (glyph, _) = state.parsed();
                                    let sel = state.selected_entry.get();
                                    glyph.entries.into_iter().enumerate().map(|(e_idx, entry)| {
                                        let is_sel = sel == Some(e_idx);
                                        match entry {
                                            KageEntry::Stroke(s) => {
                                                let line_color = if is_sel { "#0284c7" } else { "rgba(100,116,139,0.45)" };
                                                let pts = s.points.clone();
                                                let polyline_pts: String = pts
                                                    .iter()
                                                    .map(|p| format!("{:.1},{:.1}", p.x, p.y))
                                                    .collect::<Vec<_>>()
                                                    .join(" ");
                                                let handles = pts.into_iter().enumerate().map(|(pi, pt)| {
                                                    let r = if is_sel { 4.2 } else { 2.6 };
                                                    let fill = if pi == 0 {
                                                        "#16a34a"
                                                    } else if is_sel {
                                                        "#f59e0b"
                                                    } else {
                                                        "#64748b"
                                                    };
                                                    view! {
                                                        <circle
                                                            cx=pt.x cy=pt.y r=r
                                                            fill=fill
                                                            stroke="#ffffff"
                                                            stroke-width="1"
                                                            style="cursor:grab"
                                                            on:pointerdown=move |ev: web_sys::PointerEvent| {
                                                                ev.stop_propagation();
                                                                state.push_undo_snapshot(state.kage_text.get_untracked());
                                                                state.selected_entry.set(Some(e_idx));
                                                                state.dragging.set(Some(DragHandle {
                                                                    entry_idx: e_idx,
                                                                    kind: DragKind::StrokePoint(pi),
                                                                }));
                                                                if let Some(el) = svg_ref.get() {
                                                                    let elem: &web_sys::Element = el.unchecked_ref();
                                                                    let _ = elem.set_pointer_capture(ev.pointer_id());
                                                                }
                                                            }
                                                        />
                                                    }
                                                }).collect_view();
                                                view! {
                                                    <g>
                                                        <polyline
                                                            points=polyline_pts
                                                            fill="none"
                                                            stroke=line_color
                                                            stroke-width="0.9"
                                                            stroke-dasharray="2,2"
                                                        />
                                                        {handles}
                                                    </g>
                                                }.into_any()
                                            }
                                            KageEntry::Component(c) => {
                                                if !is_sel {
                                                    return view! {
                                                        <rect
                                                            x=c.x1 y=c.y1 width=(c.x2 - c.x1).max(2.0) height=(c.y2 - c.y1).max(2.0)
                                                            fill="none" stroke="rgba(14,165,233,0.28)" stroke-width="0.8" stroke-dasharray="2,2"
                                                        />
                                                    }.into_any();
                                                }
                                                let corners = [
                                                    (0u8, c.x1, c.y1),
                                                    (1u8, c.x2, c.y1),
                                                    (2u8, c.x2, c.y2),
                                                    (3u8, c.x1, c.y2),
                                                ];
                                                let cx = (c.x1 + c.x2) * 0.5;
                                                let cy = (c.y1 + c.y2) * 0.5;
                                                view! {
                                                    <g>
                                                        <rect
                                                            x=c.x1 y=c.y1 width=(c.x2 - c.x1).max(2.0) height=(c.y2 - c.y1).max(2.0)
                                                            fill="none" stroke="#0284c7" stroke-width="1.2" stroke-dasharray="3,2"
                                                        />
                                                        <circle
                                                            cx=cx cy=cy r="5" fill="#0284c7" stroke="#fff" stroke-width="1.2"
                                                            style="cursor:move"
                                                            on:pointerdown=move |ev: web_sys::PointerEvent| {
                                                                ev.stop_propagation();
                                                                state.push_undo_snapshot(state.kage_text.get_untracked());
                                                                state.dragging.set(Some(DragHandle {
                                                                    entry_idx: e_idx,
                                                                    kind: DragKind::ComponentCorner(4),
                                                                }));
                                                                if let Some(el) = svg_ref.get() {
                                                                    let elem: &web_sys::Element = el.unchecked_ref();
                                                                    let _ = elem.set_pointer_capture(ev.pointer_id());
                                                                }
                                                            }
                                                        />
                                                        {corners.into_iter().map(|(cid, hx, hy)| {
                                                            view! {
                                                                <rect
                                                                    x=hx - 4.0 y=hy - 4.0 width="8" height="8"
                                                                    fill="#f59e0b" stroke="#fff" stroke-width="1"
                                                                    style="cursor:nwse-resize"
                                                                    on:pointerdown=move |ev: web_sys::PointerEvent| {
                                                                        ev.stop_propagation();
                                                                        state.push_undo_snapshot(state.kage_text.get_untracked());
                                                                        state.dragging.set(Some(DragHandle {
                                                                            entry_idx: e_idx,
                                                                            kind: DragKind::ComponentCorner(cid),
                                                                        }));
                                                                        if let Some(el) = svg_ref.get() {
                                                                            let elem: &web_sys::Element = el.unchecked_ref();
                                                                            let _ = elem.set_pointer_capture(ev.pointer_id());
                                                                        }
                                                                    }
                                                                />
                                                            }
                                                        }).collect_view()}
                                                    </g>
                                                }.into_any()
                                            }
                                            KageEntry::Transform(_) => ().into_any(),
                                        }
                                    }).collect_view()
                                }}
                            </g>
                        </Show>
                    </svg>
                </div>

                <Show when=move || state.view_mode.get() == ViewMode::SideBySide && state.reference_data_url.get().is_some()>
                    <div class="paper-frame secondary" title="参照グリフ">
                        <img
                            src=move || state.reference_data_url.get().unwrap_or_default()
                            style="width:100%;height:100%;object-fit:contain;filter:brightness(0)"
                        />
                    </div>
                </Show>
            </div>

            // Live Evaluation HUD
            <div class="hud-bar">
                {move || match live_quality.get() {
                    Some(q) => {
                        let cls = match q.status {
                            moji_kage_ai::TriageStatus::HighConfidence => "metric-pill high",
                            moji_kage_ai::TriageStatus::NeedsReview => "metric-pill review",
                            moji_kage_ai::TriageStatus::Abstain => "metric-pill abstain",
                        };
                        view! {
                            <>
                                <span class=cls>{q.status.label_ja()}</span>
                                <span>{format!("IoU: {:.3}", q.iou)}</span>
                                <span>{format!("Dice: {:.3}", q.dice)}</span>
                                <span>{format!("Chamfer: {:.2}", q.chamfer_kage)}</span>
                                <span>{format!("欠損塊: {}px", q.max_missing_blob)}</span>
                                <span>{format!("余剰塊: {}px", q.max_extra_blob)}</span>
                            </>
                        }.into_any()
                    }
                    None => {
                        let (g, _) = state.parsed();
                        view! {
                            <span style="color:var(--muted)">
                                {format!("参照未設定 (GJ / 画像 / TTF を左パネルから選択するとリアルタイムIoUを表示) · 画/部品数: {}", g.entries.len())}
                            </span>
                        }.into_any()
                    }
                }}
            </div>
        </div>
    }
}

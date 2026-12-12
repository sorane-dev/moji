use leptos::prelude::*;
use leptos::task::spawn_local;
use moji_glyph_io::{
    extract_font_glyph_by_codepoint, list_font_codepoints, load_image_bytes, FontAlignMode,
    ScriptHint,
};
use moji_kage_format::doc::{ComponentRef, KageEntry, parse_kage_lossy};
use wasm_bindgen::JsCast;
use wasm_bindgen_futures::JsFuture;

use std::collections::HashMap;

use crate::api::{
    fetch_component, fetch_gj_detail, fetch_missing_gj, fetch_static_showcase,
    post_derive_gj_or_ink, search_components,
};
use crate::state::{render_preview_svg, EditorState, MissingQueueItem, SidebarTab};

fn parse_gj_query_param() -> Option<String> {
    let win = web_sys::window()?;
    let search = win.location().search().ok()?;
    let q = search.strip_prefix('?').unwrap_or(&search);
    for pair in q.split('&') {
        if let Some((k, v)) = pair.split_once('=') {
            if k == "gj" && !v.is_empty() {
                let decoded = js_sys::decode_uri_component(v)
                    .ok()
                    .and_then(|s| s.as_string())
                    .unwrap_or_else(|| v.to_string());
                if !decoded.is_empty() {
                    return Some(decoded);
                }
            }
        }
    }
    None
}

#[component]
pub fn LeftSidebar(state: EditorState) -> impl IntoView {
    let load_gj_item = move |item: MissingQueueItem| {
        if state.static_mode.get_untracked() {
            let _ = state.open_static_showcase_item(&item.figure_name);
            return;
        }
        state.imported_glyph.set(None);
        state.active_gj.set(Some(item.clone()));
        state.busy.set(true);
        state.status_msg.set(format!("{} を読込中...", item.figure_name));
        spawn_local(async move {
            match fetch_gj_detail(&item.figure_name).await {
                Ok(detail) => {
                    state.merge_dependencies(detail.dependencies);
                    state.set_reference_from_ink128(
                        &detail.entry.figure_name,
                        &detail.ink_128_b64,
                        detail.script_hint,
                        detail.target_png_data_url.clone(),
                    );
                    state.selected_script_hint.set(detail.script_hint);

                    if let Some(draft) = detail.draft {
                        state.set_kage_with_history(draft.kage);
                        state.ai_candidates.set(draft.candidates);
                        state.status_msg.set(format!(
                            "{} ({}) を読込 — IoU {:.3}",
                            detail.entry.figure_name,
                            detail.entry.provisional_codepoint_hex,
                            draft.quality.iou
                        ));
                    } else {
                        match post_derive_gj_or_ink(
                            &detail.entry.figure_name,
                            Some(&detail.entry.figure_name),
                            None,
                            detail.script_hint,
                            state.font_style.get_untracked(),
                        )
                        .await
                        {
                            Ok(dresp) => {
                                state.merge_dependencies(dresp.dependencies);
                                state.set_kage_with_history(dresp.result.best.kage.clone());
                                let mut cands = vec![dresp.result.best];
                                cands.extend(dresp.result.alternatives);
                                let top_iou = cands.first().map(|c| c.quality.iou).unwrap_or(0.0);
                                state.ai_candidates.set(cands);
                                state.status_msg.set(format!(
                                    "{} をAI自動導出しました (IoU {:.3}, {}ms)",
                                    detail.entry.figure_name, top_iou, dresp.result.elapsed_ms
                                ));
                            }
                            Err(e) => {
                                state.status_msg.set(format!("導出エラー: {e}"));
                            }
                        }
                    }
                }
                Err(e) => {
                    state.status_msg.set(format!("読込エラー: {e}"));
                }
            }
            state.busy.set(false);
        });
    };

    // Apply Fit-Gap URL handoff if present, then load Missing GJ queue / static showcase in background
    Effect::new(move |_| {
        let has_url_import = if let Some(payload) = crate::handoff::read_url_import_from_window() {
            let ref_png = crate::handoff::load_matching_local_ref_png(&payload.id);
            state.apply_url_import(payload, ref_png);
            true
        } else {
            false
        };
        let requested_gj = if has_url_import {
            None
        } else {
            parse_gj_query_param()
        };
        spawn_local(async move {
            match fetch_missing_gj(0, 40, "").await {
                Ok(resp) => {
                    state.gj_total.set(resp.total);
                    if let Some(ref gj_id) = requested_gj {
                        let target_item = resp
                            .items
                            .iter()
                            .find(|it| it.figure_name.eq_ignore_ascii_case(gj_id))
                            .cloned();
                        state.gj_queue.set(resp.items);
                        if let Some(it) = target_item {
                            load_gj_item(it);
                        }
                    } else {
                        state.gj_queue.set(resp.items);
                    }
                }
                Err(_) => {
                    state.static_mode.set(true);
                    match fetch_static_showcase().await {
                        Ok(pack) => {
                            let count = pack.items.len();
                            if has_url_import {
                                state.merge_dependencies_if_missing(pack.dependencies);
                            } else {
                                state.merge_dependencies(pack.dependencies);
                            }
                            let mut map = HashMap::with_capacity(count);
                            for it in pack.items {
                                map.insert(it.figure_name.clone(), it);
                            }
                            state.static_showcase.set(map);
                            state.gj_total.set(count);
                            state.gj_queue.set(state.filtered_static_queue());
                            if !has_url_import {
                                let opened = requested_gj
                                    .as_deref()
                                    .map(|id| state.open_static_showcase_item(id))
                                    .unwrap_or(false);
                                if !opened {
                                    state.status_msg.set(format!(
                                        "静的レビューモード ({count}件の未定義GJ導出パック読込済) — 文選明朝v2・WASMスナップ・TTF出力対応"
                                    ));
                                }
                            }
                        }
                        Err(_) => {
                            if !has_url_import {
                                state.sidebar_tab.set(SidebarTab::ImportRef);
                                state.status_msg.set(
                                    "スタンドアロン WASM モード — ローカル画像・TTF読込、自由作字、WASM スナップがブラウザ完結で利用できます".to_string(),
                                );
                            }
                        }
                    }
                }
            }
        });
    });

    let on_image_upload = move |ev: web_sys::Event| {
        let input: web_sys::HtmlInputElement = ev.target().unwrap().unchecked_into();
        let Some(files) = input.files() else { return };
        let Some(file) = files.get(0) else { return };
        let fname = file.name();
        spawn_local(async move {
            let Ok(ab) = JsFuture::from(file.array_buffer()).await else { return };
            let bytes = js_sys::Uint8Array::new(&ab).to_vec();
            let hint = state.selected_script_hint.get_untracked();
            match load_image_bytes(&fname, &bytes, hint) {
                Ok(target) => {
                    state.reference_data_url.set(target.preview_png_data_url.clone());
                    state.reference_target.set(Some(target));
                    state.active_gj.set(None);
                    state.status_msg.set(format!("画像 `{fname}` を読み込みました (Pure Rust WASM)"));
                }
                Err(e) => state.status_msg.set(format!("画像読込エラー: {e}")),
            }
        });
    };

    let on_font_upload = move |ev: web_sys::Event| {
        let input: web_sys::HtmlInputElement = ev.target().unwrap().unchecked_into();
        let Some(files) = input.files() else { return };
        let Some(file) = files.get(0) else { return };
        let fname = file.name();
        spawn_local(async move {
            let Ok(ab) = JsFuture::from(file.array_buffer()).await else { return };
            let bytes = js_sys::Uint8Array::new(&ab).to_vec();
            match list_font_codepoints(&bytes, 600) {
                Ok(catalog) => {
                    let count = catalog.len();
                    state.uploaded_font_bytes.set(Some(bytes));
                    state.font_catalog.set(catalog);
                    state.status_msg.set(format!("フォント `{fname}` から {count} グリフを抽出 (Pure Rust WASM)"));
                }
                Err(e) => state.status_msg.set(format!("フォント解析エラー: {e}")),
            }
        });
    };

    let run_component_search = move |q: String| {
        state.search_query.set(q.clone());
        spawn_local(async move {
            match search_components(&q).await {
                Ok(resp) => {
                    state.search_results.set(resp.items);
                }
                Err(_) => {
                    let store = state.component_store.get_untracked();
                    let ql = q.to_lowercase();
                    let local: Vec<_> = store
                        .iter()
                        .filter(|(k, _)| ql.is_empty() || k.to_lowercase().contains(&ql))
                        .take(24)
                        .map(|(k, v)| crate::state::ComponentSearchHit {
                            name: k.to_string(),
                            kage: v.to_string(),
                            stroke_count: parse_kage_lossy(v).0.stroke_count() as u16,
                        })
                        .collect();
                    state.search_results.set(local);
                }
            }
        });
    };

    view! {
        <div class="sidebar-left">
            <div class="tabs">
                <button
                    class:active=move || state.sidebar_tab.get() == SidebarTab::GjQueue
                    on:click=move |_| state.sidebar_tab.set(SidebarTab::GjQueue)
                >"未定義GJ"</button>
                <button
                    class:active=move || state.sidebar_tab.get() == SidebarTab::ImportRef
                    on:click=move |_| state.sidebar_tab.set(SidebarTab::ImportRef)
                >"画像/TTF"</button>
                <button
                    class:active=move || state.sidebar_tab.get() == SidebarTab::Components
                    on:click=move |_| state.sidebar_tab.set(SidebarTab::Components)
                >"部品検索"</button>
            </div>

            {move || match state.sidebar_tab.get() {
                SidebarTab::GjQueue => view! {
                    <div class="card">
                        <div style="display:flex;justify-content:space-between;align-items:center">
                            <span class="card-title">"行政事務標準文字 未KAGE一覧"</span>
                            <span style="font-size:11px;color:var(--accent)">{move || format!("{} 件", state.gj_total.get())}</span>
                        </div>
                        <div style="display:flex;gap:4px">
                            <input
                                type="text"
                                placeholder="GJ000557 / U+100..."
                                style="flex:1"
                                prop:value=move || state.gj_filter.get()
                                on:input=move |ev| state.gj_filter.set(event_target_value(&ev))
                            />
                            <button on:click=move |_| {
                                let q = state.gj_filter.get_untracked();
                                if state.static_mode.get_untracked() {
                                    state.gj_queue.set(state.filtered_static_queue());
                                } else {
                                    spawn_local(async move {
                                        if let Ok(resp) = fetch_missing_gj(0, 40, &q).await {
                                            state.gj_total.set(resp.total);
                                            state.gj_queue.set(resp.items);
                                        }
                                    });
                                }
                            }>"検索"</button>
                        </div>
                        <div class="chip-row">
                            <button
                                class="chip"
                                class:active=move || state.gj_status_filter.get() == "all"
                                on:click=move |_| state.gj_status_filter.set("all".to_string())
                            >"すべて"</button>
                            <button
                                class="chip"
                                class:active=move || state.gj_status_filter.get() == "needs_review"
                                on:click=move |_| state.gj_status_filter.set("needs_review".to_string())
                            >"要確認"</button>
                            <button
                                class="chip"
                                class:active=move || state.gj_status_filter.get() == "high_confidence"
                                on:click=move |_| state.gj_status_filter.set("high_confidence".to_string())
                            >"高信頼"</button>
                            <button
                                class="chip"
                                class:active=move || state.gj_status_filter.get() == "approved"
                                on:click=move |_| state.gj_status_filter.set("approved".to_string())
                            >"承認済"</button>
                            <button
                                class="chip"
                                class:active=move || state.gj_status_filter.get() == "has_comp"
                                on:click=move |_| state.gj_status_filter.set("has_comp".to_string())
                            >"99:部品"</button>
                        </div>
                        <div class="queue-list">
                            {move || {
                                let active_name = state.active_gj.get().map(|g| g.figure_name);
                                let items = if state.static_mode.get() {
                                    state.filtered_static_queue()
                                } else {
                                    state.gj_queue.get()
                                };
                                if items.is_empty() {
                                    return view! { <span style="color:var(--muted);font-size:11px">"該当する未定義GJが見つかりません"</span> }.into_any();
                                }
                                items.into_iter().map(|item| {
                                    let is_sel = active_name.as_deref() == Some(item.figure_name.as_str());
                                    let item_click = item.clone();
                                    let badge = item.draft_iou.map(|v| format!("IoU {:.2}", v)).unwrap_or_else(|| "未導出".to_string());
                                    let (st_label, st_cls) = match item.reviewer_status.as_deref() {
                                        Some("approved") => ("承認", "status-pill approved"),
                                        Some("needs_review") => ("要確認", "status-pill review"),
                                        Some("high_confidence") => ("高信頼", "status-pill approved"),
                                        Some("abstain") => ("保留", "status-pill"),
                                        _ => ("下書", "status-pill"),
                                    };
                                    view! {
                                        <div
                                            class="queue-item"
                                            class:selected=is_sel
                                            on:click=move |_| load_gj_item(item_click.clone())
                                        >
                                            <div>
                                                <div style="font-weight:600">{item.figure_name}</div>
                                                <div style="font-size:10px;color:var(--muted)">{item.provisional_codepoint_hex}</div>
                                            </div>
                                            <div style="display:flex;align-items:center;gap:5px">
                                                <span class=st_cls>{st_label}</span>
                                                <span style="font-size:11px;color:var(--accent)">{badge}</span>
                                            </div>
                                        </div>
                                    }
                                }).collect_view().into_any()
                            }}
                        </div>
                    </div>
                }.into_any(),

                SidebarTab::ImportRef => view! {
                    <div class="card">
                        <span class="card-title">"画像から取り込み (漢字・かな・崩し字)"</span>
                        <label style="font-size:11px">
                            "文字種ヒント:"
                            <select
                                style="width:100%;margin-top:4px"
                                on:change=move |ev| {
                                    let h = match event_target_value(&ev).as_str() {
                                        "kanji" => ScriptHint::Kanji,
                                        "kana" => ScriptHint::Kana,
                                        "kuzushiji" => ScriptHint::Kuzushiji,
                                        _ => ScriptHint::Unknown,
                                    };
                                    state.selected_script_hint.set(h);
                                }
                            >
                                <option value="unknown">"自動判定"</option>
                                <option value="kanji">"漢字"</option>
                                <option value="kana">"かな / 変体仮名"</option>
                                <option value="kuzushiji">"崩し字 (画像スキャン)"</option>
                            </select>
                        </label>
                        <input type="file" accept="image/png,image/jpeg,image/webp,image/bmp" on:change=on_image_upload />
                    </div>

                    <div class="card">
                        <span class="card-title">"TTF / OTF フォントから取り込み"</span>
                        <input type="file" accept=".ttf,.otf" on:change=on_font_upload />
                        <div class="queue-list" style="max-height:250px">
                            {move || {
                                state.font_catalog.get().into_iter().take(120).map(|entry| {
                                    let cp = entry.codepoint;
                                    let hex = entry.codepoint_hex.clone();
                                    let label = entry.preview_char.clone().unwrap_or_default();
                                    view! {
                                        <div class="queue-item" on:click=move |_| {
                                            if let Some(bytes) = state.uploaded_font_bytes.get_untracked() {
                                                let hint_opt = match state.selected_script_hint.get_untracked() {
                                                    ScriptHint::Unknown => None,
                                                    h => Some(h),
                                                };
                                                if let Ok(target) = extract_font_glyph_by_codepoint(&hex, &bytes, cp, FontAlignMode::EmBox, hint_opt) {
                                                    state.reference_data_url.set(target.preview_png_data_url.clone());
                                                    state.reference_target.set(Some(target));
                                                    state.active_gj.set(None);
                                                    state.status_msg.set(format!("{hex} をフォントから抽出しました"));
                                                }
                                            }
                                        }>
                                            <span>{format!("{label} {hex}")}</span>
                                            <span style="font-size:10px;color:var(--muted)">{format!("gid {}", entry.glyph_id)}</span>
                                        </div>
                                    }
                                }).collect_view()
                            }}
                        </div>
                    </div>
                }.into_any(),

                SidebarTab::Components => view! {
                    <div class="card">
                        <span class="card-title">"GlyphWiki 部品検索 (99:...)"</span>
                        <input
                            type="text"
                            placeholder="例: u6c35-07, u6728-01, u3042"
                            prop:value=move || state.search_query.get()
                            on:input=move |ev| run_component_search(event_target_value(&ev))
                        />
                        <div class="queue-list">
                            {move || {
                                let store = state.component_store.get();
                                let style = state.font_style.get();
                                state.search_results.get().into_iter().map(|hit| {
                                    let mut local_store = store.clone();
                                    local_store.insert(hit.name.clone(), hit.kage.clone());
                                    let preview_svg = render_preview_svg(&hit.kage, &local_store, style);
                                    let cname = hit.name.clone();
                                    let ckage = hit.kage.clone();
                                    view! {
                                        <div class="queue-item">
                                            <div style="display:flex;align-items:center;gap:8px">
                                                <div style="width:36px;height:36px;background:#fff;color:#0f172a;border-radius:4px;display:flex;align-items:center;justify-content:center" inner_html=preview_svg></div>
                                                <div>
                                                    <div style="font-weight:600;font-size:12px">{hit.name.clone()}</div>
                                                    <div style="font-size:10px;color:var(--muted)">{format!("{} entries", hit.stroke_count)}</div>
                                                </div>
                                            </div>
                                            <button on:click=move |_| {
                                                let cname_fetch = cname.clone();
                                                let ckage_local = ckage.clone();
                                                spawn_local(async move {
                                                    if let Ok(resp) = fetch_component(&cname_fetch).await {
                                                        state.merge_dependencies(resp.dependencies);
                                                    } else {
                                                        state.component_store.update(|s| s.insert(cname_fetch.clone(), ckage_local));
                                                    }
                                                    let (mut g, _) = parse_kage_lossy(&state.kage_text.get_untracked());
                                                    g.entries.push(KageEntry::Component(ComponentRef {
                                                        a1: 0,
                                                        a2: 0,
                                                        x1: 12.0,
                                                        y1: 12.0,
                                                        x2: 188.0,
                                                        y2: 188.0,
                                                        name: cname_fetch.clone(),
                                                        stretch: None,
                                                    }));
                                                    let new_idx = g.entries.len() - 1;
                                                    state.set_kage_with_history(g.to_kage_string());
                                                    state.selected_entry.set(Some(new_idx));
                                                    state.status_msg.set(format!("部品 `{cname_fetch}` を挿入しました"));
                                                });
                                            }>"挿入"</button>
                                        </div>
                                    }
                                }).collect_view()
                            }}
                        </div>
                    </div>
                }.into_any(),
            }}
        </div>
    }
}

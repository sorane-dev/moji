use leptos::prelude::*;
use leptos::task::spawn_local;
use moji_glyph_io::{
    FontAlignMode, ScriptHint, extract_font_glyph_by_codepoint, list_font_codepoints,
    load_image_bytes,
};
use moji_kage_format::doc::{ComponentRef, KageEntry, parse_kage_lossy};
use wasm_bindgen::JsCast;
use wasm_bindgen_futures::JsFuture;

use crate::api::{
    fetch_component, fetch_gj_detail, fetch_missing_gj, fetch_static_catalog,
    fetch_static_showcase, post_derive_gj_or_ink, search_components,
};
use crate::state::{
    EditorState, MissingQueueItem, ReviewTier, SidebarTab, render_preview_svg, sort_missing_queue,
};

fn query_param(key: &str) -> Option<String> {
    let win = web_sys::window()?;
    let search = win.location().search().ok()?;
    let q = search.strip_prefix('?').unwrap_or(&search);
    for pair in q.split('&') {
        if let Some((k, v)) = pair.split_once('=')
            && k == key
            && !v.is_empty()
        {
            let decoded = js_sys::decode_uri_component(v)
                .ok()
                .and_then(|s| s.as_string())
                .unwrap_or_else(|| v.to_string());
            if !decoded.is_empty() {
                return Some(decoded);
            }
        }
    }
    None
}

fn ensure_full_catalog_loaded(state: EditorState) {
    if !state.static_mode.get_untracked()
        || state.static_catalog_loaded.get_untracked()
        || state.static_catalog_loading.get_untracked()
    {
        return;
    }
    state.static_catalog_loading.set(true);
    spawn_local(async move {
        match fetch_static_catalog().await {
            Ok(cat) => {
                let n = cat.items.len();
                state.merge_static_pack(cat, false);
                state.static_catalog_loaded.set(true);
                state.gj_queue.set(state.filtered_static_queue());
                state.status_msg.set(format!(
                    "全{n}件の未定義GJカタログを読込完了しました（検索・フィルタ対応）"
                ));
            }
            Err(e) => {
                state.status_msg.set(format!("全件カタログ読込エラー: {e}"));
            }
        }
        state.static_catalog_loading.set(false);
    });
}

#[component]
pub fn LeftSidebar(state: EditorState) -> impl IntoView {
    let load_gj_item = move |item: MissingQueueItem| {
        if state.static_mode.get_untracked() {
            let _ = state.open_static_showcase_item(&item.figure_name);
            return;
        }
        state.imported_glyph.set(None);
        state.review_note.set(String::new());
        state.review_base.set(None);
        state.active_gj.set(Some(item.clone()));
        state.busy.set(true);
        state
            .status_msg
            .set(format!("{} を読込中...", item.figure_name));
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
                        state.review_base.set(Some(draft.kage.clone()));
                        state.review_note.set(draft.note.unwrap_or_default());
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
                                state.review_base.set(Some(dresp.result.best.kage.clone()));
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
        let imported_id = state
            .imported_glyph
            .get_untracked()
            .map(|item| crate::reviews::canonical_id(&item.id));
        let requested_gj = if has_url_import {
            None
        } else {
            match query_param("style").as_deref() {
                Some("Gothic") => state.font_style.set(moji_kage_engine::FontStyle::Gothic),
                Some("Wireframe") => state.font_style.set(moji_kage_engine::FontStyle::Wireframe),
                _ => {}
            }
            query_param("gj")
        };
        spawn_local(async move {
            let session = crate::team::session().await;
            if !matches!(session, crate::team::Session::Online(_)) {
                match crate::reviews::latest().await {
                    Ok(rows) => state.local_reviews.set(rows),
                    Err(e) => state.review_db_error.set(Some(e)),
                }
            }
            state.team_session.set(session);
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
                            let showcase_count = pack.items.len();
                            state.merge_static_pack(pack, !has_url_import);
                            if let Some(id) = imported_id.filter(|id| id.starts_with("GJ")) {
                                if !state
                                    .static_showcase
                                    .with_untracked(|items| items.contains_key(&id))
                                    && let Ok(pack) = fetch_static_catalog().await
                                {
                                    state.merge_static_pack(pack, false);
                                    state.static_catalog_loaded.set(true);
                                }
                                if let Some(saved) =
                                    state.local_reviews.with_untracked(|m| m.get(&id).cloned())
                                    && saved.base_kage == state.review_base.get_untracked()
                                    && saved.catalog_version.as_deref()
                                        == Some(&state.catalog_version.get_untracked())
                                    && state.review_note.get_untracked().is_empty()
                                {
                                    state.review_note.set(saved.note);
                                }
                            }
                            if !has_url_import {
                                if let Some(ref id) = requested_gj {
                                    if !state.open_static_showcase_item(id) {
                                        state.static_catalog_loading.set(true);
                                        if let Ok(cat) = fetch_static_catalog().await {
                                            state.merge_static_pack(cat, false);
                                            state.static_catalog_loaded.set(true);
                                            let _ = state.open_static_showcase_item(id);
                                        }
                                        state.static_catalog_loading.set(false);
                                    }
                                } else {
                                    state.status_msg.set(format!(
                                        "静的レビューモード ({showcase_count}件の代表GJ導出パック読込済) — 文選KAGE明朝 v10 / ゴシック v7・bunsen-aesthetic・WASMスナップ・TTF出力対応"
                                    ));
                                }
                            }
                            state.gj_queue.set(state.filtered_static_queue());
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
            let Ok(ab) = JsFuture::from(file.array_buffer()).await else {
                return;
            };
            let bytes = js_sys::Uint8Array::new(&ab).to_vec();
            let hint = state.selected_script_hint.get_untracked();
            match load_image_bytes(&fname, &bytes, hint) {
                Ok(target) => {
                    state
                        .reference_data_url
                        .set(target.preview_png_data_url.clone());
                    state.reference_target.set(Some(target));
                    state.active_gj.set(None);
                    state.imported_glyph.set(None);
                    state.review_note.set(String::new());
                    state.review_base.set(None);
                    state
                        .status_msg
                        .set(format!("画像 `{fname}` を読み込みました (Pure Rust WASM)"));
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
            let Ok(ab) = JsFuture::from(file.array_buffer()).await else {
                return;
            };
            let bytes = js_sys::Uint8Array::new(&ab).to_vec();
            match list_font_codepoints(&bytes, 600) {
                Ok(catalog) => {
                    let count = catalog.len();
                    state.uploaded_font_bytes.set(Some(bytes));
                    state.font_catalog.set(catalog);
                    state.status_msg.set(format!(
                        "フォント `{fname}` から {count} グリフを抽出 (Pure Rust WASM)"
                    ));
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
                                on:click=move |_| {
                                    state.gj_status_filter.set("needs_review".to_string());
                                    ensure_full_catalog_loaded(state);
                                }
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
                                class:active=move || state.gj_status_filter.get() == "abstain"
                                on:click=move |_| state.gj_status_filter.set("abstain".to_string())
                            >"保留"</button>
                            <button
                                class="chip"
                                class:active=move || state.gj_status_filter.get() == "has_comp"
                                on:click=move |_| {
                                    state.gj_status_filter.set("has_comp".to_string());
                                    ensure_full_catalog_loaded(state);
                                }
                            >"99:部品"</button>
                        </div>
                        <div class="queue-controls">
                            <div style="display:flex;gap:4px">
                                <button
                                    class="chip"
                                    class:active=move || state.gj_sort_mode.get() == "priority"
                                    on:click=move |_| {
                                        state.gj_sort_mode.set("priority".to_string());
                                        if state.static_mode.get_untracked() {
                                            state.gj_queue.set(state.filtered_static_queue());
                                        } else {
                                            state.gj_queue.update(|q| sort_missing_queue(q, "priority"));
                                        }
                                    }
                                >"優先度順"</button>
                                <button
                                    class="chip"
                                    class:active=move || state.gj_sort_mode.get() == "id"
                                    on:click=move |_| {
                                        state.gj_sort_mode.set("id".to_string());
                                        if state.static_mode.get_untracked() {
                                            state.gj_queue.set(state.filtered_static_queue());
                                        } else {
                                            state.gj_queue.update(|q| sort_missing_queue(q, "id"));
                                        }
                                    }
                                >"番号順"</button>
                            </div>
                            {move || {
                                let queue = if state.static_mode.get() {
                                    state.filtered_static_queue()
                                } else {
                                    state.gj_queue.get()
                                };
                                let total = queue.len();
                                let active_name = state.active_gj.get().map(|g| g.figure_name);
                                let cur_idx = active_name
                                    .as_deref()
                                    .and_then(|name| queue.iter().position(|it| it.figure_name == name));
                                let pos = cur_idx.map(|i| i + 1).unwrap_or(0);
                                let prev_item = cur_idx.and_then(|i| (i > 0).then(|| queue[i - 1].clone()));
                                let next_item = match cur_idx {
                                    Some(i) if i + 1 < queue.len() => Some(queue[i + 1].clone()),
                                    None if !queue.is_empty() => Some(queue[0].clone()),
                                    _ => None,
                                };
                                view! {
                                    <div class="queue-stepper">
                                        <span class="queue-pos">{format!("{pos} / {total}")}</span>
                                        <button
                                            class="chip"
                                            disabled=prev_item.is_none()
                                            on:click=move |_| {
                                                if let Some(it) = prev_item.clone() {
                                                    load_gj_item(it);
                                                }
                                            }
                                        >"← 前へ"</button>
                                        <button
                                            class="chip"
                                            disabled=next_item.is_none()
                                            on:click=move |_| {
                                                if let Some(it) = next_item.clone() {
                                                    load_gj_item(it);
                                                }
                                            }
                                        >"次へ →"</button>
                                    </div>
                                }
                            }}
                        </div>
                        {move || (state.static_mode.get() && !state.static_catalog_loaded.get()).then(|| view! {
                            <button
                                style="width:100%;margin-top:4px;font-size:11px"
                                disabled=move || state.static_catalog_loading.get()
                                on:click=move |_| ensure_full_catalog_loaded(state)
                            >
                                {move || if state.static_catalog_loading.get() { "全2,709件カタログ読込中..." } else { "全2,709件カタログ読込" }}
                            </button>
                        })}
                        <div class="queue-list">
                            {move || {
                                let active_name = state.active_gj.get().map(|g| g.figure_name);
                                let is_static = state.static_mode.get();
                                let items = if is_static {
                                    state.filtered_static_queue()
                                } else {
                                    state.gj_queue.get()
                                };
                                let matched_total = items.len();
                                if items.is_empty() {
                                    return view! { <span style="color:var(--muted);font-size:11px">"該当する未定義GJが見つかりません"</span> }.into_any();
                                }
                                let cap = if is_static { 120 } else { usize::MAX };
                                let visible: Vec<_> = items.into_iter().take(cap).collect();
                                let overflow = is_static && matched_total > 120;
                                view! {
                                    <>
                                        {visible.into_iter().map(|item| {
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
                                            let show_tier = item.reviewer_status.as_deref() == Some("needs_review")
                                                || item.topo_errors.unwrap_or(0) > 0;
                                            let tier_pill = show_tier.then(|| {
                                                let tier = item.review_tier.unwrap_or(ReviewTier::P2);
                                                let tier_cls = match tier {
                                                    ReviewTier::P0 => "tier-pill p0",
                                                    ReviewTier::P1 => "tier-pill p1",
                                                    ReviewTier::P2 => "tier-pill p2",
                                                };
                                                view! { <span class=tier_cls>{tier.label()}</span> }
                                            });
                                            let m = item.max_missing_blob.unwrap_or(0);
                                            let e = item.max_extra_blob.unwrap_or(0);
                                            let blob_info = (m > 18 || e > 22).then(|| format!("欠{m} 余{e}"));
                                            view! {
                                                <div
                                                    class="queue-item"
                                                    class:selected=is_sel
                                                    on:click=move |_| load_gj_item(item_click.clone())
                                                >
                                                    <div>
                                                        <div style="font-weight:600">{item.figure_name}</div>
                                                        <div style="font-size:10px;color:var(--muted)">
                                                            {item.provisional_codepoint_hex}
                                                            {blob_info.map(|b| view! {
                                                                <span style="margin-left:6px;color:var(--warn)">{b}</span>
                                                            })}
                                                        </div>
                                                    </div>
                                                    <div style="display:flex;align-items:center;gap:5px">
                                                        {tier_pill}
                                                        <span class=st_cls>{st_label}</span>
                                                        <span style="font-size:11px;color:var(--accent)">{badge}</span>
                                                    </div>
                                                </div>
                                            }
                                        }).collect_view()}
                                        {overflow.then(|| view! {
                                            <div style="font-size:10px;color:var(--muted);padding:6px 4px;text-align:center">
                                                {format!("表示中 120 / {matched_total} 件（検索・フィルタで絞込可）")}
                                            </div>
                                        })}
                                    </>
                                }.into_any()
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
                                                    state.imported_glyph.set(None);
                                                    state.review_note.set(String::new());
                                                    state.review_base.set(None);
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
                                let profile = state.resolved_parts_profile();
                                let style = state.font_style.get();
                                state.search_results.get().into_iter().map(|hit| {
                                    let mut local_store = store.clone();
                                    local_store.insert(hit.name.clone(), hit.kage.clone());
                                    let profiled = moji_kage_format::ProfiledGlyphStore::new(&local_store, profile.as_ref());
                                    let preview_svg = render_preview_svg(&hit.kage, &profiled, style);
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

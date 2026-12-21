use std::collections::HashSet;

use base64::{Engine as _, engine::general_purpose::STANDARD as BASE64};
use leptos::prelude::*;
use leptos::task::spawn_local;
use moji_kage_ai::{
    OptimizeConfig, derive_skeleton_candidates, optimize_kage, polish_final_mincho_v2,
};
use moji_kage_engine::{
    FontStyle, render_doc_glyph as render_glyph, rendered_to_svg as to_svg,
};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{KageEntry, parse_kage_lossy};
use wasm_bindgen::JsCast;

use crate::api::{post_derive_gj_or_ink, post_save_draft};
use crate::state::{CandidateView, EditorState, LocalReviewOverride};

pub(crate) fn trigger_file_download(filename: &str, mime: &str, content: &str) {
    if let Some(doc) = web_sys::window().and_then(|w| w.document()) {
        let arr = js_sys::Array::new();
        arr.push(&wasm_bindgen::JsValue::from_str(content));
        let bag = web_sys::BlobPropertyBag::new();
        bag.set_type(mime);
        if let Ok(blob) = web_sys::Blob::new_with_str_sequence_and_options(&arr, &bag)
            && let Ok(url) = web_sys::Url::create_object_url_with_blob(&blob)
            && let Ok(a) = doc.create_element("a")
        {
            let anchor: web_sys::HtmlElement = a.unchecked_into();
            let _ = anchor.set_attribute("href", &url);
            let _ = anchor.set_attribute("download", filename);
            anchor.click();
            let _ = web_sys::Url::revoke_object_url(&url);
        }
    }
}

fn trigger_binary_download(filename: &str, mime: &str, bytes: &[u8]) {
    if let Some(doc) = web_sys::window().and_then(|w| w.document()) {
        let u8arr = js_sys::Uint8Array::from(bytes);
        let arr = js_sys::Array::new();
        arr.push(&u8arr);
        let bag = web_sys::BlobPropertyBag::new();
        bag.set_type(mime);
        if let Ok(blob) = web_sys::Blob::new_with_u8_array_sequence_and_options(&arr, &bag)
            && let Ok(url) = web_sys::Url::create_object_url_with_blob(&blob)
            && let Ok(a) = doc.create_element("a")
        {
            let anchor: web_sys::HtmlElement = a.unchecked_into();
            let _ = anchor.set_attribute("href", &url);
            let _ = anchor.set_attribute("download", filename);
            anchor.click();
            let _ = web_sys::Url::revoke_object_url(&url);
        }
    }
}

fn collect_transitive_deps_wasm(
    kage: &str,
    store: &dyn GlyphStore,
    visited: &mut HashSet<String>,
    out: &mut Vec<(String, String)>,
    depth: usize,
) {
    if depth >= 16 {
        return;
    }
    let (parsed, _) = parse_kage_lossy(kage);
    for entry in parsed.entries {
        if let KageEntry::Component(c) = entry {
            if !visited.insert(c.name.clone()) {
                continue;
            }
            if let Some(def) = store.get(&c.name) {
                collect_transitive_deps_wasm(def, store, visited, out, depth + 1);
                out.push((c.name, def.to_string()));
            }
        }
    }
}

#[component]
pub fn AiPanel(state: EditorState) -> impl IntoView {
    let run_ai_derive = move |_| {
        let active_gj = state.active_gj.get_untracked();
        let target_opt = state.reference_target.get_untracked();
        let style = state.font_style.get_untracked();
        let hint = state.selected_script_hint.get_untracked();

        if active_gj.is_none() && target_opt.is_none() {
            state
                .status_msg
                .set("先に未定義GJ・画像・フォントから参照文字を読み込んでください".into());
            return;
        }

        state.busy.set(true);
        state.status_msg.set("AI KAGE導出を実行中...".into());

        spawn_local(async move {
            let ink_b64 = target_opt.as_ref().map(|t| {
                let bytes: Vec<u8> = t
                    .features_128
                    .ink
                    .iter()
                    .map(|&v| (v.clamp(0.0, 1.0) * 255.0).round() as u8)
                    .collect();
                BASE64.encode(bytes)
            });

            let id = active_gj
                .as_ref()
                .map(|g| g.figure_name.clone())
                .or_else(|| target_opt.as_ref().map(|t| t.id.clone()))
                .unwrap_or_else(|| "custom".to_string());

            let server_res = post_derive_gj_or_ink(
                &id,
                active_gj.as_ref().map(|g| g.figure_name.as_str()),
                ink_b64.as_deref(),
                hint,
                style,
            )
            .await;

            match server_res {
                Ok(resp) => {
                    state.merge_dependencies(resp.dependencies);
                    state.set_kage_with_history(resp.result.best.kage.clone());
                    let mut cands = vec![resp.result.best];
                    cands.extend(resp.result.alternatives);
                    let iou = cands.first().map(|c| c.quality.iou).unwrap_or(0.0);
                    state.ai_candidates.set(cands);
                    state.status_msg.set(format!(
                        "AI導出完了 (IoU {:.3}, {}ms)",
                        iou, resp.result.elapsed_ms
                    ));
                }
                Err(_) => {
                    // Pure Rust in-WASM fallback when running standalone without backend
                    if let Some(target) = target_opt {
                        let store = state.component_store.get_untracked();
                        let mut cands = derive_skeleton_candidates(&target, &store, style);
                        if let Some((source, raw, quality)) = cands.first_mut()
                            && quality.topology.errors() > 0
                        {
                            let glyph = parse_kage_lossy(raw).0;
                            let (fixed, report) =
                                polish_final_mincho_v2(&target, &glyph, &store, style);
                            if report.composite_score > quality.composite_score {
                                *raw = fixed.to_kage_string();
                                *quality = report;
                                source.push_str("+polish");
                            }
                        }
                        if let Some((_, top_kage, top_rep)) = cands.first().cloned() {
                            state.set_kage_with_history(top_kage);
                            let views: Vec<CandidateView> = cands
                                .into_iter()
                                .map(|(src, kage, quality)| CandidateView {
                                    strategy: "wasm_skeleton_trace".into(),
                                    kage,
                                    source_reference: Some(src),
                                    quality,
                                })
                                .collect();
                            state.ai_candidates.set(views);
                            state.status_msg.set(format!(
                                "オフラインWASM導出完了 (IoU {:.3}, {}画)",
                                top_rep.iou, top_rep.stroke_count
                            ));
                        } else {
                            state
                                .status_msg
                                .set("オフラインWASM導出: 候補を生成できませんでした".into());
                        }
                    }
                }
            }
            state.busy.set(false);
        });
    };

    let run_wasm_snap_optimize = move |_| {
        let Some(target) = state.reference_target.get_untracked() else {
            state
                .status_msg
                .set("参照グリフを読み込むと座標最適化が使えます".into());
            return;
        };
        let (glyph, _) = parse_kage_lossy(&state.kage_text.get_untracked());
        let store = state.component_store.get_untracked();
        let cfg = OptimizeConfig {
            style: state.font_style.get_untracked(),
            max_rounds: 2,
            ..Default::default()
        };
        let (opt, rep) = optimize_kage(&target, &glyph, &store, &cfg);
        let (opt, rep) = if rep.topology.errors() > 0 {
            polish_final_mincho_v2(&target, &opt, &store, cfg.style)
        } else {
            (opt, rep)
        };
        state.set_kage_with_history(opt.to_kage_string());
        state.status_msg.set(format!(
            "WASMスナップ最適化完了: IoU {:.3}, Chamfer {:.2}",
            rep.iou, rep.chamfer_kage
        ));
    };

    let retry = RwSignal::new(None::<(String, LocalReviewOverride)>);
    let feedback = RwSignal::new(String::new());
    let send = move |actor: String, mut row: LocalReviewOverride| {
        state.saving_review.set(true);
        feedback.set("サーバーに保存中…".into());
        row.event_id.get_or_insert_with(crate::reviews::event_id);
        spawn_local(async move {
            match crate::team::save(&actor, &row).await {
                Ok(()) => {
                    retry.set(None);
                    feedback.set(format!("{} の判定をサーバーに保存しました", row.id));
                    state.team_refresh.update(|n| *n += 1);
                }
                Err(e) => {
                    feedback.set(format!("{} の保存を確認できません。{e}", row.id));
                    retry.set(Some((actor, row)));
                }
            }
            state.saving_review.set(false);
        });
    };
    let cannot_save = move || {
        state.saving_review.get()
            || state.busy.get()
            || retry.with(|r| r.is_some())
            || matches!(state.team_session.get(), crate::team::Session::Loading)
    };
    let save_review_status = move |status: &'static str| {
        if state.saving_review.get_untracked() || state.busy.get_untracked() {
            return;
        }
        let kage = state.kage_text.get_untracked();
        if kage.trim().is_empty() || moji_kage_format::doc::parse_kage_doc(&kage).is_err() {
            state
                .status_msg
                .set("保存前に KAGE 定義を確認してください".into());
            return;
        }
        let active_gj = state.active_gj.get_untracked();
        let imported = state.imported_glyph.get_untracked();
        let id = active_gj
            .as_ref()
            .map(|g| g.figure_name.clone())
            .or_else(|| {
                imported
                    .as_ref()
                    .map(|i| crate::reviews::canonical_id(&i.id))
            })
            .or_else(|| state.reference_target.get_untracked().map(|t| t.id))
            .unwrap_or_else(|| "custom-draft".to_string());
        let hint = active_gj
            .as_ref()
            .map(|g| g.script_hint)
            .unwrap_or_else(|| state.selected_script_hint.get_untracked());
        let mut dependencies = Vec::new();
        let base = state.review_base.get_untracked();
        let store = state.component_store.get_untracked();
        let mut seen = HashSet::new();
        for definition in std::iter::once(&kage).chain(base.iter()) {
            collect_transitive_deps_wasm(definition, &store, &mut seen, &mut dependencies, 0);
        }
        let item = state
            .static_showcase
            .with_untracked(|items| items.get(&id).cloned());
        let version = state.catalog_version.get_untracked();
        let from_catalog = item
            .as_ref()
            .is_some_and(|i| Some(&i.kage) == base.as_ref());
        let local_rec = LocalReviewOverride {
            id: id.clone(),
            figure_name: active_gj
                .as_ref()
                .map(|g| g.figure_name.clone())
                .or_else(|| item.as_ref().map(|g| g.figure_name.clone())),
            provisional_codepoint_hex: active_gj
                .as_ref()
                .map(|g| g.provisional_codepoint_hex.clone())
                .or_else(|| imported.as_ref().and_then(|i| i.cp.clone())),
            script_hint: hint,
            kage,
            reviewer_status: status.to_string(),
            quality: state.compute_live_quality(),
            note: state.review_note.get_untracked().trim().to_owned(),
            base_kage: base,
            catalog_version: from_catalog.then_some(version),
            style: Some(format!("{:?}", state.font_style.get_untracked())),
            reference: imported.as_ref().map(|i| {
                format!(
                    "{} / {} / {:?}",
                    i.font_source.as_deref().unwrap_or(""),
                    i.id,
                    i.gid
                )
            }),
            source_reference: item.and_then(|i| i.source_reference),
            dependencies: dependencies.into_iter().collect(),
            event_id: None,
            reviewed_at: None,
            seq: None,
        };
        match state.team_session.get_untracked() {
            crate::team::Session::Online(user) => {
                send(user.id, local_rec);
                return;
            }
            crate::team::Session::Loading => return,
            _ => {}
        }
        let live = !state.static_mode.get_untracked();
        state.saving_review.set(true);
        spawn_local(async move {
            let result = crate::reviews::append(&local_rec).await;
            let remote = if live {
                Some(
                    post_save_draft(
                        &id,
                        &local_rec.kage,
                        status,
                        &local_rec.note,
                        local_rec.quality.as_ref(),
                        local_rec.figure_name.as_deref(),
                        local_rec.provisional_codepoint_hex.as_deref(),
                        hint,
                    )
                    .await,
                )
            } else {
                None
            };
            let msg = match result {
                Ok(row) => {
                    state.review_db_error.set(None);
                    state.save_local_review(row);
                    "端末のレビューDBに保存しました"
                }
                Err(e) => {
                    state.review_db_error.set(Some(e));
                    "端末のレビューDBには保存できませんでした"
                }
            };
            let sync = match remote {
                Some(Ok(())) => "。サーバー保存済み",
                Some(Err(_)) => "。サーバー保存失敗",
                None => "",
            };
            state
                .status_msg
                .set(format!("{id} ({status}) を{msg}{sync}"));
            state.saving_review.set(false);
        });
    };

    let download_reviews = move |agent: bool| {
        spawn_local(async move {
            let rows = match crate::reviews::history().await {
                Ok(rows) if rows.is_empty() => {
                    state
                        .status_msg
                        .set("判定を保存してから書き出してください".into());
                    return;
                }
                Ok(rows) => rows,
                Err(e) => {
                    state.review_db_error.set(Some(e));
                    state
                        .status_msg
                        .set("レビューDBを読み出せませんでした".into());
                    return;
                }
            };
            let count = if agent {
                let latest: std::collections::BTreeMap<_, _> =
                    rows.into_iter().map(|row| (row.id.clone(), row)).collect();
                let rows: Vec<_> = latest.into_values().collect();
                trigger_file_download(
                    "kage-agent.md",
                    "text/markdown;charset=utf-8",
                    &crate::reviews::handoff(&rows),
                );
                rows.len()
            } else {
                let lines: Vec<_> = rows
                    .iter()
                    .map(|r| serde_json::to_string(r).unwrap())
                    .collect();
                trigger_file_download(
                    "kage-history.jsonl",
                    "application/x-ndjson;charset=utf-8",
                    &lines.join("\n"),
                );
                rows.len()
            };
            state
                .status_msg
                .set(format!("レビュー {count} 件を書き出しました"));
        });
    };

    let copy_kage = move |_| {
        let kage = state.kage_text.get_untracked();
        if let Some(win) = web_sys::window() {
            let nav = win.navigator();
            let cb = nav.clipboard();
            let _ = cb.write_text(&kage);
            state
                .status_msg
                .set("KAGE定義をクリップボードへコピーしました".into());
        }
    };

    let download_svg = move |_| {
        let kage_str = state.kage_text.get_untracked();
        let store = state.component_store.get_untracked();
        let profile = state.resolved_parts_profile_untracked();
        let profiled = moji_kage_format::ProfiledGlyphStore::new(&store, profile.as_ref());
        let style = state.font_style.get_untracked();
        let svg = match style {
            FontStyle::Mincho => {
                crate::engine_bridge::render_mincho_svg_doc(&kage_str, &profiled, true, 400.0)
                    .or_else(|_| {
                        crate::engine_bridge::render_mincho_svg_doc(
                            &kage_str, &profiled, false, 400.0,
                        )
                    })
                    .unwrap_or_else(|_| {
                        let (glyph, _) = parse_kage_lossy(&kage_str);
                        let rendered = render_glyph(
                            &glyph,
                            &profiled,
                            crate::engine_bridge::bunsen_style_params(style),
                        );
                        to_svg(&rendered, 400)
                    })
            }
            FontStyle::Gothic => {
                crate::engine_bridge::render_gothic_svg_doc(&kage_str, &profiled, true, 400.0)
                    .or_else(|_| {
                        crate::engine_bridge::render_gothic_svg_doc(
                            &kage_str, &profiled, false, 400.0,
                        )
                    })
                    .unwrap_or_else(|_| {
                        let (glyph, _) = parse_kage_lossy(&kage_str);
                        let rendered = render_glyph(
                            &glyph,
                            &profiled,
                            crate::engine_bridge::bunsen_style_params(style),
                        );
                        to_svg(&rendered, 400)
                    })
            }
            FontStyle::Wireframe => {
                let (glyph, _) = parse_kage_lossy(&kage_str);
                let rendered = render_glyph(
                    &glyph,
                    &profiled,
                    crate::engine_bridge::bunsen_style_params(style),
                );
                to_svg(&rendered, 400)
            }
        };
        let active_gj = state.active_gj.get_untracked();
        let imported = state.imported_glyph.get_untracked();
        let fname = active_gj
            .as_ref()
            .map(|g| format!("{}.svg", g.figure_name))
            .or_else(|| imported.as_ref().map(|g| format!("{}.svg", g.id)))
            .unwrap_or_else(|| "kage-glyph.svg".to_string());
        trigger_file_download(&fname, "image/svg+xml;charset=utf-8", &svg);
    };

    let download_ttf = move |_| {
        let kage = state.kage_text.get_untracked();
        let store = state.component_store.get_untracked();
        let profile = state.resolved_parts_profile_untracked();
        let profiled = moji_kage_format::ProfiledGlyphStore::new(&store, profile.as_ref());
        let style = state.font_style.get_untracked();
        let active_gj = state.active_gj.get_untracked();
        let imported = state.imported_glyph.get_untracked();
        let name = active_gj
            .as_ref()
            .map(|g| g.figure_name.clone())
            .or_else(|| imported.as_ref().map(|g| g.id.clone()))
            .or_else(|| state.reference_target.get_untracked().map(|t| t.id))
            .unwrap_or_else(|| "kage-glyph".to_string());
        let cp_str = active_gj
            .as_ref()
            .map(|g| g.provisional_codepoint_hex.as_str())
            .or_else(|| imported.as_ref().and_then(|g| g.cp.as_deref()))
            .and_then(|s| s.split('_').next());
        let cp = cp_str.and_then(crate::engine_bridge::parse_codepoint_hex);
        let cp_val = cp.unwrap_or('\u{E000}');
        let style_tag = if style == FontStyle::Gothic {
            "gothic-v7-bunsen"
        } else {
            "mincho-v10-bunsen"
        };
        match crate::engine_bridge::build_single_glyph_ttf(&name, &kage, &profiled, cp, style) {
            Ok(bytes) => {
                let fname = format!("{name}.ttf");
                trigger_binary_download(&fname, "font/ttf", &bytes);
                state.status_msg.set(format!(
                    "`{fname}` を生成しました ({} bytes, U+{:04X}, {style_tag}, SIL OFL 1.1)",
                    bytes.len(),
                    cp_val as u32
                ));
            }
            Err(e) => {
                state.status_msg.set(format!("TTF 生成エラー: {e}"));
            }
        }
    };

    let download_kage_bundle = move |_| {
        let kage = state.kage_text.get_untracked();
        let store = state.component_store.get_untracked();
        let active_gj = state.active_gj.get_untracked();
        let imported = state.imported_glyph.get_untracked();
        let id = active_gj
            .map(|g| {
                let raw = g.figure_name;
                if raw.to_ascii_lowercase().starts_with("gj") {
                    format!("jgj-{}", &raw[2..])
                } else {
                    raw
                }
            })
            .or_else(|| imported.map(|g| g.id))
            .or_else(|| state.reference_target.get_untracked().map(|t| t.id))
            .unwrap_or_else(|| "custom-glyph".to_string());

        let mut visited = HashSet::new();
        visited.insert(id.clone());
        let mut deps = Vec::new();
        collect_transitive_deps_wasm(&kage, &store, &mut visited, &mut deps, 0);
        deps.sort_by(|a, b| a.0.cmp(&b.0));

        let mut dump = String::from("name | related | data\n-----+---------+-----\n");
        dump.push_str(&format!("{id} | u3013 | {}\n", kage.trim()));
        for (dep_name, dep_kage) in &deps {
            dump.push_str(&format!("{dep_name} | u3013 | {}\n", dep_kage.trim()));
        }
        let fname = format!("{id}-kage.txt");
        trigger_file_download(&fname, "text/plain;charset=utf-8", &dump);
        state.status_msg.set(format!(
            "`{fname}` を保存しました (依存部品 {}件)",
            deps.len()
        ));
    };

    let download_local_reviews_jsonl = move |_| {
        let (count, jsonl) = state.export_local_reviews_jsonl();
        if count == 0 {
            state.status_msg.set(
                "保存済みのローカルレビューはまだありません（「承認保存 / 要確認 / 保留」で追加されます）".into(),
            );
            return;
        }
        trigger_file_download(
            "gj-local-reviews.jsonl",
            "application/x-ndjson;charset=utf-8",
            &jsonl,
        );
        state.status_msg.set(format!(
            "`gj-local-reviews.jsonl` を出力しました ({count}件)"
        ));
    };

    let download_visual_patches_json = move |_| {
        let (count, text) = state.export_visual_patches_json();
        if count == 0 {
            state.status_msg.set(
                "KAGEを変更して保存したレビューはまだありません（編集後に保存すると出力できます）".into(),
            );
            return;
        }
        trigger_file_download(
            "gj-visual-patches-export.json",
            "application/json;charset=utf-8",
            &text,
        );
        state.status_msg.set(format!(
            "`gj-visual-patches-export.json` を出力しました ({count}件 · scripts/gj_visual_repair.py eval 互換)"
        ));
    };

    view! {
        <div class="card">
            <span class="card-title">"Pure Rust AI 導出 & 最適化"</span>
            <div class="grid-2">
                <button
                    class="primary"
                    disabled=move || state.busy.get()
                    on:click=run_ai_derive
                >"AI 自動導出"</button>
                <button
                    disabled=move || state.busy.get()
                    on:click=run_wasm_snap_optimize
                >"WASM スナップ"</button>
            </div>

            {move || {
                let cands = state.ai_candidates.get();
                if cands.is_empty() {
                    return ().into_any();
                }
                view! {
                    <div style="display:flex;flex-direction:column;gap:5px;max-height:175px;overflow-y:auto">
                        {cands.into_iter().map(|c| {
                            let ck = c.kage.clone();
                            let label = if c.quality.component_count > 0 {
                                format!(
                                    "{} · IoU {:.3} · {}画 · 部品{}",
                                    c.strategy, c.quality.iou, c.quality.stroke_count, c.quality.component_count
                                )
                            } else {
                                format!(
                                    "{} · IoU {:.3} · {}画 · 欠{}px",
                                    c.strategy, c.quality.iou, c.quality.stroke_count, c.quality.max_missing_blob
                                )
                            };
                            let sub = c.source_reference.clone().unwrap_or_default();
                            view! {
                                <div class="queue-item">
                                    <div style="min-width:0">
                                        <div style="font-size:11px;font-weight:600">{label}</div>
                                        <div style="font-size:10px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{sub}</div>
                                    </div>
                                    <button on:click=move |_| {
                                        state.set_kage_with_history(ck.clone());
                                        state.selected_entry.set(Some(0));
                                    }>"適用"</button>
                                </div>
                            }
                        }).collect_view()}
                    </div>
                }.into_any()
            }}
        </div>

        <div class="card">
            <span class="card-title">"レビュー判定・書き出し"</span>
            <crate::team::SharedReviews state=state />
            <label for="review-note">"理由・直してほしい箇所"</label>
            <textarea id="review-note" rows="3" maxlength="4000"
                placeholder="例　右下の点が1つ欠けている"
                prop:value=move || state.review_note.get()
                on:input=move |e| state.review_note.set(event_target_value(&e))
            ></textarea>
            <div class="grid-3">
                <button class="good" disabled=cannot_save on:click=move |_| save_review_status("approved")>"承認保存"</button>
                <button disabled=cannot_save on:click=move |_| save_review_status("needs_review")>"要確認"</button>
                <button class="danger" disabled=cannot_save on:click=move |_| save_review_status("abstain")>"保留"</button>
            </div>
            <div role="status">{move || feedback.get()}</div>
            <Show when=move || retry.with(|r| r.is_some())>
                <button disabled=move || state.saving_review.get() on:click=move |_| {
                    if let Some((actor, row)) = retry.get_untracked() { send(actor, row); }
                }>"未確認の判定を再送"</button>
                <button disabled=move || state.saving_review.get() on:click=move |_| {
                    retry.set(None);
                    feedback.set(String::new());
                }>"再送を取り消す"</button>
            </Show>
            <Show when=move || matches!(state.team_session.get(), crate::team::Session::Local | crate::team::Session::Offline)>
            <small style="color:var(--muted)">{move || {
                if state.review_db_error.get().is_some() {
                    "端末のDBを利用できません。ブラウザの保存設定を確認してください。".to_string()
                } else {
                    format!("端末のDBに保存済み {} 字。メモと定義を含むファイルを出力します。", state.local_reviews.with(|m| m.len()))
                }
            }}</small>
            <div class="grid-2">
                <button disabled=move || state.saving_review.get() on:click=move |_| download_reviews(true)>"Agent に渡す (.md)"</button>
                <button disabled=move || state.saving_review.get() on:click=move |_| download_reviews(false)>"全履歴 JSONL"</button>
            </div>
            </Show>
            <div class="grid-3">
                <button on:click=copy_kage>"KAGE コピー"</button>
                <button on:click=download_svg>"SVG 出力"</button>
                <button on:click=download_ttf>"TTF 出力"</button>
            </div>
            <div class="grid-3">
                <button on:click=download_kage_bundle>"KAGE+依存出力"</button>
                <button disabled=move || matches!(state.team_session.get(), crate::team::Session::Online(_)) on:click=download_local_reviews_jsonl>
                    {move || {
                        let n = state.local_reviews.get().len();
                        if n > 0 {
                            format!("レビューJSONL ({n})")
                        } else {
                            "レビューJSONL出力".to_string()
                        }
                    }}
                </button>
                <button disabled=move || matches!(state.team_session.get(), crate::team::Session::Online(_)) on:click=download_visual_patches_json>
                    {move || {
                        let _ = state.local_reviews.with(|m| m.len());
                        let _ = state.static_showcase.with(|m| m.len());
                        let (n, _) = state.export_visual_patches_json();
                        if n > 0 {
                            format!("パッチJSON ({n})")
                        } else {
                            "パッチJSON出力".to_string()
                        }
                    }}
                </button>
            </div>
        </div>
    }
}

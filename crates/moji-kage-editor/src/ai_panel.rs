use base64::{engine::general_purpose::STANDARD as BASE64, Engine as _};
use leptos::prelude::*;
use leptos::task::spawn_local;
use moji_glyph_io::ScriptHint;
use moji_kage::{parse_kage_lossy, render_glyph, to_svg, StyleParams};
use moji_kage_ai::{optimize_kage, trace_target_to_kage, OptimizeConfig};
use wasm_bindgen::JsCast;

use crate::api::{post_derive_gj_or_ink, post_save_draft};
use crate::state::{CandidateView, EditorState};

#[component]
pub fn AiPanel(state: EditorState) -> impl IntoView {
    let run_ai_derive = move |_| {
        let active_gj = state.active_gj.get_untracked();
        let target_opt = state.reference_target.get_untracked();
        let style = state.font_style.get_untracked();
        let hint = state.selected_script_hint.get_untracked();

        if active_gj.is_none() && target_opt.is_none() {
            state.status_msg.set("先に未定義GJ・画像・フォントから参照文字を読み込んでください".into());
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
                        let traced = trace_target_to_kage(&target);
                        let store = state.component_store.get_untracked();
                        let cfg = OptimizeConfig {
                            style,
                            max_rounds: 2,
                            ..Default::default()
                        };
                        let (opt, rep) = optimize_kage(&target, &traced, &store, &cfg);
                        let kage_str = opt.to_kage_string();
                        state.set_kage_with_history(kage_str.clone());
                        state.ai_candidates.set(vec![CandidateView {
                            strategy: "wasm_skeleton_trace".into(),
                            kage: kage_str,
                            source_reference: Some("Pure Rust WASM".into()),
                            quality: rep.clone(),
                        }]);
                        state.status_msg.set(format!(
                            "オフラインWASM導出完了 (IoU {:.3})",
                            rep.iou
                        ));
                    }
                }
            }
            state.busy.set(false);
        });
    };

    let run_wasm_snap_optimize = move |_| {
        let Some(target) = state.reference_target.get_untracked() else {
            state.status_msg.set("参照グリフを読み込むと座標最適化が使えます".into());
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
        state.set_kage_with_history(opt.to_kage_string());
        state.status_msg.set(format!(
            "WASMスナップ最適化完了: IoU {:.3}, Chamfer {:.2}",
            rep.iou, rep.chamfer_kage
        ));
    };

    let save_review_status = move |status: &'static str| {
        let kage = state.kage_text.get_untracked();
        let active_gj = state.active_gj.get_untracked();
        let quality = state.compute_live_quality();
        let id = active_gj
            .as_ref()
            .map(|g| g.figure_name.clone())
            .or_else(|| state.reference_target.get_untracked().map(|t| t.id))
            .unwrap_or_else(|| "custom-draft".to_string());
        let cp_hex = active_gj.as_ref().map(|g| g.provisional_codepoint_hex.clone());
        let hint = active_gj
            .as_ref()
            .map(|g| g.script_hint)
            .unwrap_or(ScriptHint::Kanji);

        spawn_local(async move {
            match post_save_draft(
                &id,
                &kage,
                status,
                quality.as_ref(),
                Some(&id),
                cp_hex.as_deref(),
                hint,
            )
            .await
            {
                Ok(()) => {
                    state.status_msg.set(format!("`{id}` を `{status}` として台帳へ保存しました"));
                }
                Err(e) => {
                    state.status_msg.set(format!("保存失敗 ({e}) — KAGEコピーをご利用ください"));
                }
            }
        });
    };

    let copy_kage = move |_| {
        let kage = state.kage_text.get_untracked();
        if let Some(win) = web_sys::window() {
            let nav = win.navigator();
            let cb = nav.clipboard();
            let _ = cb.write_text(&kage);
            state.status_msg.set("KAGE定義をクリップボードへコピーしました".into());
        }
    };

    let download_svg = move |_| {
        let (glyph, _) = parse_kage_lossy(&state.kage_text.get_untracked());
        let store = state.component_store.get_untracked();
        let rendered = render_glyph(&glyph, &store, StyleParams::for_style(state.font_style.get_untracked()));
        let svg = to_svg(&rendered, 400);
        if let Some(doc) = web_sys::window().and_then(|w| w.document()) {
            let arr = js_sys::Array::new();
            arr.push(&wasm_bindgen::JsValue::from_str(&svg));
            let bag = web_sys::BlobPropertyBag::new();
            bag.set_type("image/svg+xml;charset=utf-8");
            if let Ok(blob) = web_sys::Blob::new_with_str_sequence_and_options(&arr, &bag) {
                if let Ok(url) = web_sys::Url::create_object_url_with_blob(&blob) {
                    if let Ok(a) = doc.create_element("a") {
                        let anchor: web_sys::HtmlElement = a.unchecked_into();
                        let _ = anchor.set_attribute("href", &url);
                        let fname = state
                            .active_gj
                            .get_untracked()
                            .map(|g| format!("{}.svg", g.figure_name))
                            .unwrap_or_else(|| "kage-glyph.svg".to_string());
                        let _ = anchor.set_attribute("download", &fname);
                        anchor.click();
                        let _ = web_sys::Url::revoke_object_url(&url);
                    }
                }
            }
        }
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
                            let label = format!(
                                "{} · IoU {:.3} · 欠{}px",
                                c.strategy, c.quality.iou, c.quality.max_missing_blob
                            );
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
            <div class="grid-3">
                <button class="good" on:click=move |_| save_review_status("approved")>"承認保存"</button>
                <button on:click=move |_| save_review_status("needs_review")>"要確認"</button>
                <button class="danger" on:click=move |_| save_review_status("abstain")>"保留"</button>
            </div>
            <div class="grid-2">
                <button on:click=copy_kage>"KAGE コピー"</button>
                <button on:click=download_svg>"SVG 出力"</button>
            </div>
        </div>
    }
}

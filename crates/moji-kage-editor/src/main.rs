mod ai_panel;
mod api;
mod canvas;
mod engine_bridge;
mod handoff;
#[cfg(feature = "ink-proof")]
mod ink_proof;
mod inspector;
mod reviews;
mod sidebar;
mod state;
mod team;

use leptos::prelude::*;
use moji_kage_engine::FontStyle;

use crate::ai_panel::AiPanel;
use crate::canvas::GlyphCanvas;
use crate::inspector::StrokeInspector;
use crate::sidebar::LeftSidebar;
use crate::state::EditorState;

#[component]
fn App() -> impl IntoView {
    let state = EditorState::new();
    #[cfg(feature = "ink-proof")]
    let ink_proof = view! { <ink_proof::InkProof state=state /> };
    #[cfg(not(feature = "ink-proof"))]
    let ink_proof = ();

    view! {
        <div class="studio-shell">
            <header class="topbar">
                <div class="brand">
                    <span class="brand-badge">"PURE RUST WASM"</span>
                    <span>"moji KAGE Studio"</span>
                    <span style="font-size:11px;color:var(--muted);font-weight:400">
                        {move || {
                            if let Some(g) = state.active_gj.get() {
                                format!("編集中: {} ({})", g.figure_name, g.provisional_codepoint_hex)
                            } else if let Some(imp) = state.imported_glyph.get() {
                                let mut meta = Vec::new();
                                if let Some(ref cp) = imp.cp {
                                    meta.push(cp.clone());
                                }
                                if let Some(ref ref_n) = imp.ref_name && ref_n != &imp.id {
                                    meta.push(ref_n.clone());
                                }
                                if let Some(ref m) = imp.metrics_summary {
                                    meta.push(m.clone());
                                }
                                if meta.is_empty() {
                                    format!("フィットギャップ: {}", imp.id)
                                } else {
                                    format!("フィットギャップ: {} ({})", imp.id, meta.join(" · "))
                                }
                            } else {
                                "自由作字 / 漢 (デモ)".to_string()
                            }
                        }}
                    </span>
                </div>

                <div class="toolbar-group">
                    <button
                        class:active=move || state.font_style.get() == FontStyle::Mincho
                        on:click=move |_| state.font_style.set(FontStyle::Mincho)
                    >"文選明朝 (v6)"</button>
                    <button
                        class:active=move || state.font_style.get() == FontStyle::Gothic
                        on:click=move |_| state.font_style.set(FontStyle::Gothic)
                    >"文選ゴシック (v4)"</button>
                    <button
                        class:active=move || state.font_style.get() == FontStyle::Wireframe
                        on:click=move |_| state.font_style.set(FontStyle::Wireframe)
                    >"骨格"</button>
                    {ink_proof}

                    <button
                        disabled=move || state.undo_stack.get().is_empty()
                        on:click=move |_| state.undo()
                    >"↩ 元に戻す"</button>
                    <button
                        disabled=move || state.redo_stack.get().is_empty()
                        on:click=move |_| state.redo()
                    >"↪ やり直す"</button>

                    <button
                        class:active=move || state.show_guides.get()
                        on:click=move |_| state.show_guides.update(|v| *v = !*v)
                    >"補助線"</button>
                    <button
                        class:active=move || state.show_handles.get()
                        on:click=move |_| state.show_handles.update(|v| *v = !*v)
                    >"制御点"</button>
                    {move || {
                        if let Some(url) = state
                            .imported_glyph
                            .get()
                            .and_then(|g| g.return_url)
                        {
                            view! { <a class="btn-link" href=url>"← フィットギャップ"</a> }.into_any()
                        } else {
                            let href = if state.font_style.get() == FontStyle::Gothic {
                                "../fit-gap/?style=gothic"
                            } else {
                                "../fit-gap/"
                            };
                            view! { <a class="btn-link" href=href>"フィットギャップ"</a> }.into_any()
                        }
                    }}
                    <a class="btn-link" href="./report.html" target="_blank" rel="noopener">"精度レポート ↗"</a>
                </div>
            </header>

            <main class="workspace-grid">
                <LeftSidebar state=state />
                <GlyphCanvas state=state />
                <aside class="inspector-right">
                    <AiPanel state=state />
                    <StrokeInspector state=state />
                </aside>
            </main>

            <footer class="status-bar">
                <span>{move || state.status_msg.get()}</span>
                <span>"MIT OR Apache-2.0 · moji-kage-engine (mincho-v6 / gothic-v4) + moji-kage-font + moji-kage-ai (WASM)"</span>
            </footer>
        </div>
    }
}

pub fn main() {
    console_error_panic_hook::set_once();
    mount_to_body(|| view! { <App/> });
}

mod ai_panel;
mod api;
mod canvas;
mod engine_bridge;
mod inspector;
mod sidebar;
mod state;

use leptos::prelude::*;
use moji_kage::FontStyle;

use crate::ai_panel::AiPanel;
use crate::canvas::GlyphCanvas;
use crate::inspector::StrokeInspector;
use crate::sidebar::LeftSidebar;
use crate::state::EditorState;

#[component]
fn App() -> impl IntoView {
    let state = EditorState::new();

    view! {
        <div class="studio-shell">
            <header class="topbar">
                <div class="brand">
                    <span class="brand-badge">"PURE RUST WASM"</span>
                    <span>"moji KAGE Studio"</span>
                    <span style="font-size:11px;color:var(--muted);font-weight:400">
                        {move || state.active_gj.get().map(|g| format!("編集中: {} ({})", g.figure_name, g.provisional_codepoint_hex)).unwrap_or_else(|| "自由作字 / 漢 (デモ)".to_string())}
                    </span>
                </div>

                <div class="toolbar-group">
                    <button
                        class:active=move || state.font_style.get() == FontStyle::Mincho && state.use_mincho_v2.get()
                        on:click=move |_| {
                            state.font_style.set(FontStyle::Mincho);
                            state.use_mincho_v2.set(true);
                        }
                    >"文選明朝 (v2)"</button>
                    <button
                        class:active=move || state.font_style.get() == FontStyle::Mincho && !state.use_mincho_v2.get()
                        on:click=move |_| {
                            state.font_style.set(FontStyle::Mincho);
                            state.use_mincho_v2.set(false);
                        }
                    >"明朝 (簡易)"</button>
                    <button
                        class:active=move || state.font_style.get() == FontStyle::Gothic
                        on:click=move |_| state.font_style.set(FontStyle::Gothic)
                    >"ゴシック"</button>
                    <button
                        class:active=move || state.font_style.get() == FontStyle::Wireframe
                        on:click=move |_| state.font_style.set(FontStyle::Wireframe)
                    >"骨格"</button>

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
                <span>"MIT License · moji-kage-engine (mincho-v2) + moji-kage-font + moji-kage-ai (WASM)"</span>
            </footer>
        </div>
    }
}

pub fn main() {
    console_error_panic_hook::set_once();
    mount_to_body(|| view! { <App/> });
}

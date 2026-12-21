use std::collections::{BTreeMap, HashSet};

use leptos::prelude::*;
use moji_kage_engine::{FontStyle, render_doc_glyph, rendered_to_svg};
use moji_kage_format::doc::{KageEntry, parse_kage_lossy};
use moji_kage_format::{GlyphStore, MemoryGlyphStore, ProfiledGlyphStore};
use serde::{Deserialize, Serialize};

use crate::engine_bridge::{bunsen_style_params, render_combined_svg_path};
use crate::state::{DEFAULT_SAMPLE_KAGE, EditorState, default_demo_store};

#[cfg_attr(not(target_arch = "wasm32"), allow(dead_code))]
pub const TRAY_STORAGE_KEY: &str = "moji.bunsenbako.tray.v1";
pub const MAX_TRAY_ITEMS: usize = 24;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TrayGlyph {
    pub id: String,
    pub label: String,
    pub kage: String,
    #[serde(default)]
    pub deps: BTreeMap<String, String>,
}

fn collect_deps_rec(
    kage: &str,
    store: &dyn GlyphStore,
    visited: &mut HashSet<String>,
    out: &mut BTreeMap<String, String>,
    depth: u32,
) {
    if depth >= 12 {
        return;
    }
    let (glyph, _) = parse_kage_lossy(kage);
    for entry in glyph.entries {
        if let KageEntry::Component(c) = entry {
            let name = c.name;
            if !visited.insert(name.clone()) {
                continue;
            }
            if let Some(def) = store.get(&name) {
                let def_str = def.to_string();
                out.insert(name, def_str.clone());
                collect_deps_rec(&def_str, store, visited, out, depth + 1);
            }
        }
    }
}

pub fn collect_transitive_deps(kage: &str, store: &dyn GlyphStore) -> BTreeMap<String, String> {
    let mut visited = HashSet::new();
    let mut out = BTreeMap::new();
    collect_deps_rec(kage, store, &mut visited, &mut out, 0);
    out
}

pub fn upsert_tray_item(items: &mut Vec<TrayGlyph>, item: TrayGlyph) {
    if let Some(existing) = items.iter_mut().find(|it| it.id == item.id) {
        *existing = item;
        return;
    }
    items.push(item);
    if items.len() > MAX_TRAY_ITEMS {
        let excess = items.len() - MAX_TRAY_ITEMS;
        items.drain(0..excess);
    }
}

pub fn remove_tray_item(items: &mut Vec<TrayGlyph>, id: &str) {
    items.retain(|it| it.id != id);
}

#[cfg(target_arch = "wasm32")]
pub fn load_tray_from_storage() -> Vec<TrayGlyph> {
    let Some(storage) = web_sys::window().and_then(|w| w.local_storage().ok().flatten()) else {
        return Vec::new();
    };
    let Ok(Some(raw)) = storage.get_item(TRAY_STORAGE_KEY) else {
        return Vec::new();
    };
    serde_json::from_str(&raw).unwrap_or_default()
}

#[cfg(not(target_arch = "wasm32"))]
pub fn load_tray_from_storage() -> Vec<TrayGlyph> {
    Vec::new()
}

#[cfg(target_arch = "wasm32")]
pub fn save_tray_to_storage(items: &[TrayGlyph]) {
    let Some(storage) = web_sys::window().and_then(|w| w.local_storage().ok().flatten()) else {
        return;
    };
    if let Ok(raw) = serde_json::to_string(items) {
        let _ = storage.set_item(TRAY_STORAGE_KEY, &raw);
    }
}

#[cfg(not(target_arch = "wasm32"))]
pub fn save_tray_to_storage(_items: &[TrayGlyph]) {}

fn render_tray_svg(
    kage: &str,
    store: &dyn GlyphStore,
    style: FontStyle,
    size_px: u32,
) -> String {
    let effective_style = if style == FontStyle::Wireframe {
        FontStyle::Mincho
    } else {
        style
    };
    if let Some(d) = render_combined_svg_path(kage, store, effective_style) {
        format!(
            r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="{size_px}" height="{size_px}"><path d="{d}" fill="currentColor"/></svg>"#
        )
    } else {
        let (glyph, _) = parse_kage_lossy(kage);
        let rendered = render_doc_glyph(&glyph, store, bunsen_style_params(effective_style));
        rendered_to_svg(&rendered, size_px)
    }
}

#[component]
pub fn BunsenbakoTray(state: EditorState) -> impl IntoView {
    let render_row = move |row_style: FontStyle, row_label: Option<&'static str>| {
        let items = state.tray_items.get();
        let size_px = state.tray_size_px.get();
        let show_context = state.tray_show_context.get();
        let store = state.component_store.get();
        let profile = state.resolved_parts_profile();

        let context_svg = if show_context {
            let demo_store = default_demo_store();
            let profiled = ProfiledGlyphStore::new(&demo_store, profile.as_ref());
            Some(render_tray_svg(
                DEFAULT_SAMPLE_KAGE,
                &profiled,
                row_style,
                size_px,
            ))
        } else {
            None
        };

        let show_caption = size_px >= 40;

        view! {
            <div class="tray-row">
                {row_label.map(|lbl| view! {
                    <span class="tray-row-label">{lbl}</span>
                })}
                {context_svg.clone().map(|svg| view! {
                    <span class="tray-glyph context" title="見本「漢」" inner_html=svg></span>
                })}
                {items.into_iter().map(|item| {
                    let mut local_store: MemoryGlyphStore = store.clone();
                    for (k, v) in &item.deps {
                        local_store.insert(k.clone(), v.clone());
                    }
                    let profiled = ProfiledGlyphStore::new(&local_store, profile.as_ref());
                    let svg = render_tray_svg(&item.kage, &profiled, row_style, size_px);
                    let id_for_remove = item.id.clone();
                    let item_for_load = item.clone();
                    let title = format!("{} — クリックして編集", item.label);
                    let caption = item.label.clone();
                    view! {
                        <span class="tray-glyph-wrap">
                            <button
                                type="button"
                                class="tray-glyph"
                                title=title
                                on:click=move |_| state.load_tray_glyph(&item_for_load)
                            >
                                <span inner_html=svg></span>
                                {show_caption.then(|| view! {
                                    <span class="tray-caption">{caption.clone()}</span>
                                })}
                            </button>
                            <button
                                type="button"
                                class="tray-remove"
                                title="トレイから外す"
                                aria-label="トレイから外す"
                                on:click=move |ev: web_sys::MouseEvent| {
                                    ev.stop_propagation();
                                    let target = id_for_remove.clone();
                                    state.tray_items.update(|list| {
                                        remove_tray_item(list, &target);
                                        save_tray_to_storage(list);
                                    });
                                }
                            >"×"</button>
                        </span>
                    }
                }).collect_view()}
                {context_svg.map(|svg| view! {
                    <span class="tray-glyph context" title="見本「漢」" inner_html=svg></span>
                })}
            </div>
        }
    };

    view! {
        <section class="bunsenbako-tray" aria-label="文選箱トレイ">
            <div class="tray-header">
                <div class="tray-controls">
                    <span class="card-title">"文選箱トレイ (組版見本)"</span>
                    <button
                        type="button"
                        class="primary"
                        on:click=move |_| state.pin_current_glyph_to_tray()
                    >"+ 現在の字を入れる"</button>
                </div>
                <div class="tray-controls">
                    {[16u32, 24, 40, 64].into_iter().map(|sz| view! {
                        <button
                            type="button"
                            class:active=move || state.tray_size_px.get() == sz
                            on:click=move |_| state.tray_size_px.set(sz)
                        >{format!("{sz}px")}</button>
                    }).collect_view()}
                    <button
                        type="button"
                        class:active=move || !state.tray_vertical.get()
                        on:click=move |_| state.tray_vertical.set(false)
                    >"横組"</button>
                    <button
                        type="button"
                        class:active=move || state.tray_vertical.get()
                        on:click=move |_| state.tray_vertical.set(true)
                    >"縦組"</button>
                    <button
                        type="button"
                        class:active=move || state.tray_dual_style.get()
                        on:click=move |_| state.tray_dual_style.update(|v| *v = !*v)
                    >"両書体"</button>
                    <button
                        type="button"
                        class:active=move || state.tray_show_context.get()
                        on:click=move |_| state.tray_show_context.update(|v| *v = !*v)
                    >"見本「漢」"</button>
                    <Show when=move || !state.tray_items.with(|l| l.is_empty())>
                        <button
                            type="button"
                            on:click=move |_| {
                                state.tray_items.set(Vec::new());
                                save_tray_to_storage(&[]);
                                state.status_msg.set("文選箱トレイを空にしました".into());
                            }
                        >"空にする"</button>
                    </Show>
                </div>
            </div>

            {move || {
                let empty = state.tray_items.with(|l| l.is_empty());
                if empty {
                    view! {
                        <div class="tray-empty">
                            "「+ 現在の字を入れる」で編集中の字を並べて組版比較できます"
                        </div>
                    }.into_any()
                } else {
                    let vertical = state.tray_vertical.get();
                    let dual = state.tray_dual_style.get();
                    let cur_style = state.font_style.get();
                    view! {
                        <div class="tray-paper" class:vertical=vertical>
                            {if dual {
                                view! {
                                    <>
                                        {render_row(FontStyle::Mincho, Some("明朝"))}
                                        {render_row(FontStyle::Gothic, Some("ゴシ"))}
                                    </>
                                }.into_any()
                            } else {
                                render_row(cur_style, None).into_any()
                            }}
                        </div>
                    }.into_any()
                }
            }}
        </section>
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tray_upsert_remove_and_cap() {
        let mut items = Vec::new();
        for i in 0..(MAX_TRAY_ITEMS + 3) {
            upsert_tray_item(
                &mut items,
                TrayGlyph {
                    id: format!("g{i}"),
                    label: format!("字{i}"),
                    kage: format!("1:0:0:10:10:100:{i}"),
                    deps: BTreeMap::new(),
                },
            );
        }
        assert_eq!(items.len(), MAX_TRAY_ITEMS);
        assert_eq!(items[0].id, "g3");
        assert_eq!(items.last().unwrap().id, format!("g{}", MAX_TRAY_ITEMS + 2));

        // Update existing item in place without growing the tray or changing position
        upsert_tray_item(
            &mut items,
            TrayGlyph {
                id: "g5".into(),
                label: "更新".into(),
                kage: "1:0:0:20:20:180:20".into(),
                deps: BTreeMap::new(),
            },
        );
        assert_eq!(items.len(), MAX_TRAY_ITEMS);
        assert_eq!(items[2].id, "g5");
        assert_eq!(items[2].label, "更新");

        remove_tray_item(&mut items, "g5");
        assert_eq!(items.len(), MAX_TRAY_ITEMS - 1);
        assert!(!items.iter().any(|x| x.id == "g5"));

        // Transitive dependency collection follows nested 99: refs and terminates on cycles
        let mut store = MemoryGlyphStore::new();
        store.insert("a", "99:0:0:0:0:200:200:b");
        store.insert("b", "99:0:0:0:0:200:200:a$1:0:0:20:20:180:20");
        let deps = collect_transitive_deps("99:0:0:0:0:200:200:a", &store);
        assert!(deps.contains_key("a"));
        assert!(deps.contains_key("b"));
        assert_eq!(deps.len(), 2);
    }
}

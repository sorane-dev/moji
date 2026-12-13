use crate::state::{EditorState, LocalReviewOverride};
use gloo_net::http::Request;
use leptos::prelude::*;
use leptos::task::spawn_local;
use serde::Deserialize;

#[derive(Clone, Debug, Deserialize)]
pub struct Member {
    pub id: String,
    pub name: String,
}

#[derive(Clone, Debug, Default)]
pub enum Session {
    #[default]
    Loading,
    Local,
    Offline,
    Online(Member),
}

pub async fn session() -> Session {
    match Request::get("/api/reviews/me").send().await {
        Ok(r) if r.status() == 200 => r
            .json()
            .await
            .map(Session::Online)
            .unwrap_or(Session::Offline),
        Ok(r) if matches!(r.status(), 401 | 404) => Session::Local,
        _ => Session::Offline,
    }
}

pub async fn save(actor: &str, row: &LocalReviewOverride) -> Result<(), &'static str> {
    let req = Request::post("/api/reviews/save")
        .json(&serde_json::json!({"actor": actor, "review": row}))
        .map_err(|_| "判定データを確認してください")?;
    match req.send().await {
        Ok(r) if matches!(r.status(), 200 | 201) => Ok(()),
        Ok(r) if matches!(r.status(), 401 | 409) => {
            Err("別タブで再ログインし、同じアカウントで再送してください")
        }
        Ok(r) if matches!(r.status(), 400 | 413) => {
            Err("字のID・定義・メモの長さを確認してください")
        }
        _ => Err("通信を確認して再送してください"),
    }
}

#[derive(Clone, Deserialize)]
struct Decision {
    reviewer: String,
    reviewer_status: String,
    reviewed_at: String,
    style: String,
    kage: String,
    base_kage: Option<String>,
    catalog_version: Option<String>,
    note: String,
    dependencies: std::collections::HashMap<String, String>,
}

#[derive(Deserialize)]
struct Page {
    rows: Vec<Decision>,
}

pub fn glyph_id(state: EditorState) -> String {
    state
        .active_gj
        .get()
        .map(|g| g.figure_name)
        .or_else(|| {
            state
                .imported_glyph
                .get()
                .map(|i| crate::reviews::canonical_id(&i.id))
        })
        .or_else(|| state.reference_target.get().map(|t| t.id))
        .unwrap_or_else(|| "custom-draft".into())
}

fn decision(state: EditorState, row: Decision) -> impl IntoView {
    let label = match row.reviewer_status.as_str() {
        "approved" => "承認",
        "needs_review" => "要確認",
        _ => "保留",
    };
    let compatible = row.base_kage.is_some()
        && row.base_kage == state.review_base.get()
        && row.catalog_version == Some(state.catalog_version.get())
        && row.style == format!("{:?}", state.font_style.get());
    let caption = format!(
        "{} · {label} · {} · {}",
        row.reviewer, row.style, row.reviewed_at
    );
    let text = row.kage.clone();
    view! {
        <details>
            <summary>{caption}</summary>
            <div style="white-space:pre-wrap;overflow-wrap:anywhere">{row.note.clone()}</div>
            <code style="overflow-wrap:anywhere">{text}</code>
            <button disabled=!compatible on:click=move |_| {
                if moji_kage_format::doc::parse_kage_doc(&row.kage).is_ok() {
                    state.merge_dependencies_if_missing(row.dependencies.clone());
                    state.set_kage_with_history(row.kage.clone());
                    state.status_msg.set("共有された案を編集中です。判定はまだ保存していません".into());
                }
            }>{if compatible { "この案を編集" } else { "版・元定義・書体の一致が必要です" }}</button>
        </details>
    }
}

#[component]
pub fn SharedReviews(state: EditorState) -> impl IntoView {
    let rows = RwSignal::new(Vec::<Decision>::new());
    let message = RwSignal::new(String::new());
    let serial = RwSignal::new(0u32);
    Effect::new(move |_| {
        state.team_refresh.track();
        let id = glyph_id(state);
        let ticket = serial.get_untracked().wrapping_add(1);
        serial.set(ticket);
        rows.set(vec![]);
        if !matches!(state.team_session.get(), Session::Online(_)) {
            return;
        }
        message.set("読み込み中…".into());
        spawn_local(async move {
            let request =
                Request::get("/api/reviews/list").query([("id", id.as_str()), ("mode", "history")]);
            let page = match request.send().await {
                Ok(r) if r.ok() => r.json::<Page>().await.ok(),
                _ => None,
            };
            if serial.get_untracked() != ticket {
                return;
            }
            if let Some(page) = page {
                message.set(format!("{id} の共有履歴（直近 {} 件）", page.rows.len()));
                rows.set(page.rows);
            } else {
                message.set("共有履歴を取得できません。ログイン状態を確認してください".into());
            }
        });
    });
    view! {
        <div class="team-reviews">
            <a class="btn-link" href="/reviews/" target="_blank" rel="noopener">"共同検査・ログイン・MCP ↗"</a>
            <p>{move || match state.team_session.get() {
                Session::Loading => "ログイン状態を確認中…".to_owned(),
                Session::Local => "未ログイン。保存先はこの端末のみです。ログイン後にこの画面を再読み込みしてください。".to_owned(),
                Session::Offline => "接続を確認できません。保存先はこの端末のみです。".to_owned(),
                Session::Online(user) => format!("{} としてサーバーに保存。定義・部品・メモをチームとMCPに共有します。", user.name),
            }}</p>
            <Show when=move || matches!(state.team_session.get(), Session::Online(_))>
                <button on:click=move |_| state.team_refresh.update(|n| *n += 1)>"履歴を更新"</button>
                <small>{move || message.get()}</small>
                {move || rows.get().into_iter().map(|r| decision(state, r)).collect_view()}
            </Show>
        </div>
    }
}

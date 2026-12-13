use std::fmt::Write;

use worker::{D1Database, Response, Result};

use super::Actor;
use super::store::{
    Claim, Draft, Evidence, claim, clusters, earlier_revisions, evidence, scalar, unicode,
};
use crate::{CLUSTER, Member, page as search_page, rows};

pub(super) fn html(title: &str, body: &str) -> Result<Response> {
    Response::from_html(format!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>{title} | moji</title><link rel=\"stylesheet\" href=\"/search/style.css\"></head><body><header class=\"masthead\"><a href=\"/search\">moji</a><a href=\"/editorial/proposals\">訂正提案</a><a href=\"/editorial/account\">アカウント</a></header><main><h1>{title}</h1>{body}</main></body></html>"
    ))
}

pub(super) fn account(actor: &Actor) -> Result<Response> {
    let mut roles = vec!["提案"];
    if actor.reviewer {
        roles.push("審査");
    }
    if actor.publisher {
        roles.push("公開");
    }
    html(
        "アカウント",
        &format!(
            "<section class=\"panel\"><p>利用者 ID <code>{}</code></p><p>権限 {}</p></section>",
            actor.id,
            roles.join("、")
        ),
    )
}

fn citation(source: &str, version: &str, locator: &str, uri: Option<&str>) -> String {
    let label = format!("{} {} · {}", search_page::source(source), version, locator);
    let Some(mut url) = uri
        .and_then(|value| url::Url::parse(value).ok())
        .filter(|url| url.scheme() == "https")
    else {
        return search_page::escape(&label);
    };
    if url.path().ends_with(".pdf")
        && let Some(page) = locator
            .strip_prefix("page:")
            .and_then(|rest| rest.split(':').next())
        && page.parse::<u32>().is_ok()
    {
        url.set_fragment(Some(&format!("page={page}")));
    }
    format!(
        "<a href=\"{}\">{}</a>",
        search_page::escape(url.as_str()),
        search_page::escape(&label)
    )
}

pub(super) fn target(claim: &Claim, base: &str) -> String {
    format!(
        "<section class=\"panel\"><h2>対象の記載</h2><p>{} → {} <small>{}</small></p><p>{}</p><pre>{}</pre><p class=\"secondary\">対象版 {}</p></section>",
        search_page::identifier_link(&claim.subject_namespace, &claim.subject_value, Some(base)),
        search_page::identifier_link(&claim.object_namespace, &claim.object_value, Some(base)),
        search_page::escape(search_page::kind(&claim.kind)),
        citation(
            &claim.source_key,
            &claim.source_version,
            &claim.locator,
            claim.uri.as_deref()
        ),
        search_page::escape(&claim.raw_text),
        search_page::escape(base)
    )
}

pub(super) fn proposal_form(
    options: &[Evidence],
    current: Option<&Draft>,
    base: &str,
    claim: &str,
) -> String {
    if options.is_empty() {
        return "<p class=\"panel\">この版に選択できる根拠資料がありません。</p>".into();
    }
    let (action, hidden, label) = match current {
        Some(draft) => (
            format!("/editorial/proposals/{}/revise", draft.proposal_id),
            format!(
                "<input type=\"hidden\" name=\"revision\" value=\"{}\">",
                draft.revision_id
            ),
            "修正版を提出",
        ),
        None => (
            "/editorial/propose".into(),
            format!(
                "<input type=\"hidden\" name=\"version\" value=\"{}\"><input type=\"hidden\" name=\"claim\" value=\"{}\">",
                search_page::escape(base),
                search_page::escape(claim)
            ),
            "除外を提案",
        ),
    };
    let mut form = format!(
        "<section class=\"panel\"><form class=\"editorial-form\" method=\"post\" action=\"{action}\">{hidden}<div><label for=\"evidence\">根拠資料</label><select id=\"evidence\" name=\"evidence\" required><option value=\"\">資料を選ぶ</option>"
    );
    for item in options {
        let selected = if current.is_some_and(|draft| draft.evidence_record_id == item.id) {
            " selected"
        } else {
            ""
        };
        let _ = write!(
            form,
            "<option value=\"{}\"{selected}>{} {} · {}</option>",
            item.id,
            search_page::escape(search_page::source(&item.source_key)),
            search_page::escape(&item.version),
            search_page::escape(&item.locator)
        );
    }
    let _ = write!(
        form,
        "</select></div><div><label for=\"reason\">訂正理由</label><textarea id=\"reason\" name=\"reason\" rows=\"4\" maxlength=\"500\" required>{}</textarea></div><button type=\"submit\">{label}</button></form></section>",
        current
            .map(|draft| search_page::escape(&draft.reason))
            .unwrap_or_default()
    );
    form
}

pub(super) async fn review_page(
    db: &D1Database,
    draft: &Draft,
    actor: &Actor,
    solo_enabled: bool,
) -> Result<Response> {
    let id = draft.claim_id.to_string();
    let Some(claim) = claim(db, &draft.base, &id).await? else {
        return Response::error("対象の記載が見つかりません。", 404);
    };
    let options = evidence(db, &draft.base, &id).await?;
    let Some(proof) = options
        .iter()
        .find(|record| record.id == draft.evidence_record_id)
    else {
        return Response::error("根拠資料が見つかりません。", 404);
    };
    let mut body = target(&claim, &draft.base);
    let _ = write!(
        body,
        "<section class=\"panel\"><h2>訂正提案</h2><p>{} · 第{}稿</p><p>{}</p><h3>根拠資料</h3><p>{}</p><pre>{}</pre>",
        draft.status(),
        draft.revision,
        search_page::escape(&draft.reason),
        citation(
            &proof.source_key,
            &proof.version,
            &proof.locator,
            proof.uri.as_deref()
        ),
        search_page::escape(&proof.raw_text)
    );
    if let Some(reason) = &draft.review_reason {
        let heading = if draft.solo_confirmed() {
            "単独確認の理由"
        } else {
            "審査理由"
        };
        let _ = write!(
            body,
            "<h3>{heading}</h3><p>{}</p>",
            search_page::escape(reason)
        );
        if draft.solo_confirmed()
            && let (Some(assessor), Some(date)) = (draft.assessor_id, &draft.assessed_at_jst)
        {
            let _ = write!(
                body,
                "<p class=\"secondary\">確認者 <code>{assessor}</code> · 確認日時 {} 日本時間</p>",
                search_page::escape(date)
            );
        }
    }
    if let Some(release) = &draft.release {
        let compare = url::form_urlencoded::Serializer::new(String::new())
            .append_pair("version", release)
            .append_pair("compare", &draft.base)
            .finish();
        let _ = write!(
            body,
            "<p><a href=\"{}?{}\">公開版と訂正前の差分を確認</a></p>",
            search_page::escape(&crate::detail_path(&claim.subject_value)),
            search_page::escape(&compare)
        );
    }
    if let Some(publisher) = draft.publisher_id {
        let _ = write!(
            body,
            "<p class=\"secondary\">公開者 <code>{}</code></p>",
            publisher
        );
    }
    let history = earlier_revisions(db, draft).await?;
    if !history.is_empty() {
        body.push_str("<details><summary>提出履歴</summary><ol>");
        for entry in history {
            let _ = write!(
                body,
                "<li><h3>第{}稿の差し戻し</h3><p>訂正理由 · {}</p><p>審査理由 · {}</p></li>",
                entry.revision,
                search_page::escape(&entry.reason),
                search_page::escape(&entry.review_reason)
            );
        }
        body.push_str("</ol></details>");
    }
    body.push_str("</section>");
    let computed = clusters(db, &draft.base, draft.claim_id).await?;
    body.push_str("<section class=\"panel\"><h2>採用した場合の差分</h2><p>対象の記載一件を検索結果から除外します。</p><ul>");
    for (namespace, value) in [
        (&claim.subject_namespace, &claim.subject_value),
        (&claim.object_namespace, &claim.object_value),
    ] {
        if namespace == "unicode"
            && let Ok(ch) = scalar(value)
        {
            let before = rows::<Member>(db, CLUSTER, &[&draft.base, namespace, value])
                .await?
                .into_iter()
                .map(|member| member.member_value)
                .collect::<Vec<_>>();
            let after = computed
                .iter()
                .find(|members| members.contains(&ch))
                .map(|members| {
                    members
                        .iter()
                        .map(|&value| unicode(value))
                        .collect::<Vec<_>>()
                })
                .unwrap_or_default();
            let display = |members: &[String]| {
                if members.is_empty() {
                    "所属なし".into()
                } else {
                    members.join("、")
                }
            };
            let _ = write!(
                body,
                "<li>{} のクラスタ · {} → {}</li>",
                search_page::identifier_link(namespace, value, Some(&draft.base)),
                search_page::escape(&display(&before)),
                search_page::escape(&display(&after))
            );
        }
    }
    body.push_str("</ul></section>");
    if draft.current == 0 && draft.release.is_none() {
        body.push_str(
            "<p class=\"panel\">公開版が更新されました。現在の版から提案し直してください。</p>",
        );
    } else if draft.current != 0 {
        let route = format!("/editorial/proposals/{}", draft.proposal_id);
        let revision = draft.revision_id;
        match draft.verdict.as_deref() {
            None if solo_enabled && actor.publisher && actor.owns(draft) => {
                let _ = write!(
                    body,
                    "<section class=\"panel\"><h2>単独確認</h2><p>試行版に「第三者未審査」として反映します。</p><form class=\"editorial-form\" method=\"post\" action=\"{route}/publish-solo\"><input type=\"hidden\" name=\"revision\" value=\"{revision}\"><div><label for=\"solo-reason\">確認理由</label><textarea id=\"solo-reason\" name=\"reason\" rows=\"3\" maxlength=\"500\" required></textarea></div><button type=\"submit\">単独確認で公開</button></form></section>"
                );
            }
            None if actor.can_review(draft) => {
                let _ = write!(
                    body,
                    "<section class=\"panel\"><h2>審査する</h2><form class=\"editorial-form\" method=\"post\" action=\"{route}/review\"><input type=\"hidden\" name=\"revision\" value=\"{revision}\"><div><label for=\"review-reason\">審査理由</label><textarea id=\"review-reason\" name=\"reason\" rows=\"3\" maxlength=\"500\" required></textarea></div><div class=\"editorial-actions\"><button name=\"verdict\" value=\"approved\">承認</button><button name=\"verdict\" value=\"returned\">差し戻し</button><button name=\"verdict\" value=\"rejected\">却下</button></div></form></section>"
                );
            }
            Some("returned") if actor.owns(draft) => {
                body.push_str(&proposal_form(&options, Some(draft), &draft.base, &id))
            }
            Some("approved")
                if actor.publisher && !draft.solo_confirmed() && draft.release.is_none() =>
            {
                let _ = write!(
                    body,
                    "<section class=\"panel\"><form class=\"editorial-form\" method=\"post\" action=\"{route}/publish\"><input type=\"hidden\" name=\"revision\" value=\"{revision}\"><button type=\"submit\">新しい版として公開</button></form></section>"
                );
            }
            _ => {}
        }
    }
    html("訂正提案の詳細", &body)
}

pub(super) fn proposals(drafts: Vec<Draft>) -> Result<Response> {
    let mut body = String::from("<section class=\"panel\">");
    if drafts.is_empty() {
        body.push_str("<p>訂正提案はまだありません。文字詳細の出典から提案を始められます。</p>");
    } else {
        body.push_str("<ul>");
        for draft in drafts {
            let _ = write!(
                body,
                "<li><a href=\"/editorial/proposals/{}\">提案 {} · {}</a> <small>{}</small></li>",
                draft.proposal_id,
                draft.proposal_id,
                draft.status(),
                search_page::escape(&draft.reason)
            );
        }
        body.push_str("</ul>");
    }
    body.push_str("</section>");
    html("訂正提案", &body)
}

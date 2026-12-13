mod auth;
mod page;
mod store;

pub(super) use auth::Actor;

use futures_util::StreamExt;
use worker::{D1Database, Method, Request, Response, Result};

fn submission_conflict() -> Result<Response> {
    Response::error(
        "版または提案が更新されました。ページを開き直してください。",
        409,
    )
}

fn proposal_redirect(id: u32) -> Result<Response> {
    let mut response = Response::empty()?.with_status(303);
    response
        .headers_mut()
        .set("Location", &format!("/editorial/proposals/{id}"))?;
    Ok(response)
}

async fn form(
    request: &mut Request,
    url: &url::Url,
) -> Result<Option<std::collections::HashMap<String, String>>> {
    let origin = url.origin().ascii_serialization();
    if request.headers().get("Origin")?.as_deref() != Some(origin.as_str())
        || !request
            .headers()
            .get("Content-Type")?
            .is_some_and(|content_type| {
                content_type.split(';').next() == Some("application/x-www-form-urlencoded")
            })
    {
        return Ok(None);
    }
    let mut stream = request.stream()?;
    let mut body = Vec::new();
    while let Some(part) = stream.next().await {
        let part = part?;
        if body.len() + part.len() > 8192 {
            return Ok(None);
        }
        body.extend(part);
    }
    let mut fields = std::collections::HashMap::new();
    for (key, value) in url::form_urlencoded::parse(&body) {
        if fields
            .insert(key.into_owned(), value.into_owned())
            .is_some()
        {
            return Ok(None);
        }
    }
    Ok(Some(fields))
}

pub(super) async fn route(
    mut request: Request,
    db: D1Database,
    url: &url::Url,
    actor: &Actor,
    solo_enabled: bool,
) -> Result<Response> {
    let parts = url.path().split('/').collect::<Vec<_>>();
    if request.method() == Method::Get {
        match parts.as_slice() {
            ["", "editorial", "propose"] => {
                let mut fields = url.query_pairs();
                let version = fields
                    .find(|(key, _)| key == "version")
                    .map(|(_, value)| value);
                let claim_id = url
                    .query_pairs()
                    .find(|(key, _)| key == "claim")
                    .map(|(_, value)| value);
                let (Some(base), Some(id)) = (version, claim_id) else {
                    return Response::error("対象の記載を指定してください。", 400);
                };
                if !store::is_active(&db, &base).await? {
                    return submission_conflict();
                }
                let Some(target_claim) = store::claim(&db, &base, &id).await? else {
                    return Response::error("対象の記載が見つかりません。", 404);
                };
                let mut body = page::target(&target_claim, &base);
                body.push_str(&page::proposal_form(
                    &store::evidence(&db, &base, &id).await?,
                    None,
                    &base,
                    &id,
                ));
                page::html("この記載の訂正を提案", &body)
            }
            ["", "editorial", "account"] => page::account(actor),
            ["", "editorial", "proposals"] => page::proposals(store::proposals(&db, actor).await?),
            ["", "editorial", "proposals", id] => match store::draft(&db, id).await? {
                Some(draft) if actor.can_read(&draft) => {
                    page::review_page(&db, &draft, actor, solo_enabled).await
                }
                _ => Response::error("提案が見つかりません。", 404),
            },
            _ => Response::error("ページが見つかりません。", 404),
        }
    } else if request.method() == Method::Post {
        let Some(fields) = form(&mut request, url).await? else {
            return Response::error("フォームから送信してください。", 400);
        };
        let field = |key: &str| fields.get(key).map(|value| value.trim()).unwrap_or("");
        let reason = field("reason");
        let reason_valid = !reason.is_empty() && reason.chars().count() <= 500;
        let proof = field("evidence").parse::<u32>().ok();
        match parts.as_slice() {
            ["", "editorial", "propose"] => {
                let base = field("version");
                let id = field("claim");
                let Some(proof) = proof.filter(|_| reason_valid) else {
                    return Response::error("根拠資料と訂正理由を入力してください。", 400);
                };
                if !store::is_active(&db, base).await? {
                    return submission_conflict();
                }
                if store::claim(&db, base, id).await?.is_none()
                    || !store::evidence(&db, base, id)
                        .await?
                        .iter()
                        .any(|row| row.id == proof)
                {
                    return Response::error("対象の記載と根拠資料を確認してください。", 400);
                }
                match store::submit(&db, actor, base, id, proof, reason).await? {
                    Some(id) => proposal_redirect(id),
                    None => submission_conflict(),
                }
            }
            ["", "editorial", "proposals", id, action] => {
                let Some(draft) = store::draft(&db, id)
                    .await?
                    .filter(|draft| actor.can_read(draft))
                else {
                    return Response::error("提案が見つかりません。", 404);
                };
                let permitted = match *action {
                    "review" => actor.can_review(&draft),
                    "revise" => actor.owns(&draft),
                    "publish" => actor.publisher,
                    "publish-solo" if solo_enabled => actor.publisher && actor.owns(&draft),
                    _ => return Response::error("ページが見つかりません。", 404),
                };
                if !permitted {
                    return Response::error("この操作の権限がありません。", 403);
                }
                if field("revision").parse::<u32>().ok() != Some(draft.revision_id) {
                    return submission_conflict();
                }
                if draft.release.is_some()
                    && matches!(
                        (*action, draft.solo_confirmed()),
                        ("publish", false) | ("publish-solo", true)
                    )
                {
                    return proposal_redirect(draft.proposal_id);
                }
                if draft.current == 0 {
                    return submission_conflict();
                }
                let changed = match (*action, draft.verdict.as_deref()) {
                    ("review", None)
                        if reason_valid
                            && matches!(field("verdict"), "approved" | "returned" | "rejected") =>
                    {
                        store::review(&db, actor, &draft, field("verdict"), reason).await?
                    }
                    ("revise", Some("returned")) if reason_valid => {
                        let Some(proof) = proof else {
                            return Response::error("根拠資料を入力してください。", 400);
                        };
                        if !store::evidence(&db, &draft.base, &draft.claim_id.to_string())
                            .await?
                            .iter()
                            .any(|row| row.id == proof)
                        {
                            return Response::error("根拠資料を確認してください。", 400);
                        }
                        store::revise(&db, actor, &draft, proof, reason).await?
                    }
                    ("publish", Some("approved")) if !draft.solo_confirmed() => {
                        store::publish(&db, actor, &draft, None).await?
                    }
                    ("publish-solo", None) if reason_valid => {
                        store::publish(&db, actor, &draft, Some(reason)).await?
                    }
                    _ => {
                        return Response::error(
                            "提案の状態とフォームの入力を確認してください。",
                            400,
                        );
                    }
                };
                if changed {
                    proposal_redirect(draft.proposal_id)
                } else {
                    submission_conflict()
                }
            }
            _ => Response::error("ページが見つかりません。", 404),
        }
    } else {
        let mut response = Response::error("GET or POST only", 405)?;
        response.headers_mut().set("Allow", "GET, POST")?;
        Ok(response)
    }
}

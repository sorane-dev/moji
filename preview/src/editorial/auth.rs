use serde::Deserialize;
use worker::js_sys::{Function, Promise, Reflect};
use worker::wasm_bindgen::{JsCast, JsValue};
use worker::wasm_bindgen_futures::JsFuture;
use worker::{Context, D1Database, Result};

use crate::rows;

use super::store::{Draft, statement};

pub(crate) struct Actor {
    pub id: u32,
    pub reviewer: bool,
    pub publisher: bool,
}

impl Actor {
    pub(super) fn can_read(&self, draft: &Draft) -> bool {
        self.reviewer || self.publisher || self.owns(draft)
    }

    pub(super) fn owns(&self, draft: &Draft) -> bool {
        self.id == draft.proposer_id
    }

    pub(super) fn can_review(&self, draft: &Draft) -> bool {
        self.reviewer && !self.owns(draft)
    }

    pub async fn from_access(
        ctx: &Context,
        db: &D1Database,
        audience: &str,
    ) -> Result<Option<Self>> {
        // This is the runtime-provided context, never a request header or form field.
        let access = Reflect::get(ctx.as_ref().as_ref(), &JsValue::from_str("access"))?;
        if access.is_null() || access.is_undefined() {
            return Ok(None);
        }
        let aud = Reflect::get(&access, &JsValue::from_str("aud"))?;
        if aud.as_string().as_deref() != Some(audience) {
            return Ok(None);
        }
        let method = Reflect::get(&access, &JsValue::from_str("getIdentity"))?;
        let Some(method) = method.dyn_ref::<Function>() else {
            return Ok(None);
        };
        let Some(promise) = method.call0(&access)?.dyn_into::<Promise>().ok() else {
            return Ok(None);
        };
        let Ok(identity) = JsFuture::from(promise).await else {
            return Ok(None);
        };
        if identity.is_null() || identity.is_undefined() {
            return Ok(None);
        }
        if Reflect::get(&identity, &JsValue::from_str("service_token_status"))?
            .as_bool()
            .unwrap_or(false)
            || Reflect::get(&identity, &JsValue::from_str("service_token_id"))?
                .as_string()
                .is_some_and(|id| !id.is_empty())
        {
            return Ok(None);
        }
        let Some(uuid) = Reflect::get(&identity, &JsValue::from_str("user_uuid"))?
            .as_string()
            .filter(|id| is_uuid(id))
        else {
            return Ok(None);
        };
        let Some(account_id) = Reflect::get(&identity, &JsValue::from_str("account_id"))?
            .as_string()
            .filter(|id| id.len() == 32 && id.bytes().all(|byte| byte.is_ascii_hexdigit()))
        else {
            return Ok(None);
        };
        let issuer = format!("urn:cloudflare:access:{}", account_id.to_ascii_lowercase());
        let subject = uuid.to_ascii_lowercase();
        let id = resolve_user(db, &issuer, &subject).await?;
        #[derive(Deserialize)]
        struct Role {
            role: String,
        }
        let roles = rows::<Role>(
            db,
            "SELECT role FROM editorial_roles WHERE user_id = ?1",
            &[&id.to_string()],
        )
        .await?;
        Ok(Some(Self {
            id,
            reviewer: roles.iter().any(|role| role.role == "reviewer"),
            publisher: roles.iter().any(|role| role.role == "publisher"),
        }))
    }
}

async fn resolve_user(db: &D1Database, issuer: &str, subject: &str) -> Result<u32> {
    const FIND: &str =
        "SELECT user_id FROM editorial_identities WHERE issuer = ?1 AND subject = ?2";
    let identity = [issuer, subject];
    if let Some(id) = statement(db, FIND, &identity)?
        .first(Some("user_id"))
        .await?
    {
        return Ok(id);
    }

    // The write batch checks again so concurrent first visits share one user.
    db.batch(vec![
        statement(
            db,
            &format!("INSERT INTO editorial_users (id) SELECT NULL WHERE NOT EXISTS ({FIND})"),
            &identity,
        )?,
        statement(
            db,
            "INSERT INTO editorial_identities (issuer, subject, user_id)
            SELECT ?1, ?2, last_insert_rowid() WHERE changes() = 1",
            &identity,
        )?,
    ])
    .await?;

    statement(db, FIND, &identity)?
        .first(Some("user_id"))
        .await?
        .ok_or_else(|| {
            worker::Error::RustError("Missing editorial identity after registration".into())
        })
}

fn is_uuid(value: &str) -> bool {
    value.len() == 36
        && value.bytes().enumerate().all(|(position, byte)| {
            if matches!(position, 8 | 13 | 18 | 23) {
                byte == b'-'
            } else {
                byte.is_ascii_hexdigit()
            }
        })
}

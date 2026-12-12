use serde::Deserialize;
use worker::js_sys::{Function, Promise, Reflect};
use worker::wasm_bindgen::{JsCast, JsValue};
use worker::wasm_bindgen_futures::JsFuture;
use worker::{Context, D1Database, Result};

use super::store::Draft;

pub(crate) struct Actor {
    pub key: String,
    pub reviewer: bool,
    pub publisher: bool,
}

impl Actor {
    pub(super) fn can_read(&self, draft: &Draft) -> bool {
        self.reviewer || self.publisher || self.owns(draft)
    }

    pub(super) fn owns(&self, draft: &Draft) -> bool {
        self.key == draft.proposer_key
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
        let key = format!("access:{}", uuid.to_ascii_lowercase());
        #[derive(Deserialize)]
        struct Role {
            role: String,
        }
        let roles = crate::rows::<Role>(
            db,
            "SELECT role FROM editorial_roles WHERE actor_key = ?1",
            &[&key],
        )
        .await?;
        Ok(Some(Self {
            key,
            reviewer: roles.iter().any(|role| role.role == "reviewer"),
            publisher: roles.iter().any(|role| role.role == "publisher"),
        }))
    }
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

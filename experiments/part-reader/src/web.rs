//! Single-worker byte interface. Never dereference a guest-provided address.
//! Copy inputs into prepare(), issue one command, then read output() for len().
use super::*;
use std::cell::RefCell;

const LIMIT: usize = 48 * 1024 * 1024;
#[derive(Default)]
struct Sandbox {
    reader: Option<Reader>,
    image: Vec<u8>,
    omit: Option<u32>,
    axis: usize,
    regions: [image::Rect; 2],
    source: Vec<u8>,
    result: Vec<u8>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Print {
    parts: Vec<Placement>,
    weight: i8,
}

impl Sandbox {
    fn run(&mut self, op: u32, layout: u32, exclude: u32) -> Check<Value> {
        if op == 0 {
            self.image.clear();
            self.reader = None;
            let reader = Reader::load(&self.source)?;
            let count = reader.count();
            let extras = reader.extra_count();
            self.reader = Some(reader);
            return Ok(json!({"components":count,"extras":extras}));
        }
        let r = self.reader.as_ref().ok_or("辞書を読み込んでください。")?;
        match op {
            1 | 6 | 12 => {
                self.omit = None;
                self.image.clear();
                let axis = match layout {
                    0 => None,
                    1 => Some(0),
                    2 => Some(1),
                    _ => return Err("unknown axis".into()),
                };
                let omit = match exclude {
                    0 => None,
                    n if char::from_u32(n).is_some() => Some(n),
                    _ => return Err("unknown exclusion".into()),
                };
                let result = if op == 12 {
                    r.reread(&self.source, axis, omit)?
                } else if op == 6 {
                    r.control(&self.source, axis, omit)?
                } else {
                    r.read(&self.source, axis, omit)?
                };
                self.regions = result.regions;
                self.axis = result.axis;
                self.image.extend_from_slice(&self.source);
                self.omit = omit;
                serde_json::to_value(result).map_err(|_| "推定結果を変換できません。".into())
            }
            13 => {
                if !self.source.is_empty() || self.image.len() != image::N {
                    return Err("no print to compare".into());
                }
                let old = r.read(&self.image, Some(self.axis), self.omit)?;
                serde_json::to_value(&old.trials[0]).map_err(|_| "試し刷りできません。".into())
            }
            10 => {
                if !self.source.is_empty() || self.image.len() != image::N {
                    return Err("先に印影を読み込んでください。".into());
                }
                serde_json::to_value(r.recover(&self.image, self.omit)?)
                    .map_err(|_| "候補の変換に失敗しました。".into())
            }
            11 => {
                let omit = match exclude {
                    0 => None,
                    n if char::from_u32(n).is_some() => Some(n),
                    _ => return Err("unknown exclusion".into()),
                };
                serde_json::to_value(r.recover(&self.source, omit)?)
                    .map_err(|_| "候補の変換に失敗しました。".into())
            }
            2 | 3 | 7 | 8 | 9 => {
                if self.image.len() != image::N || self.source.len() > 4096 {
                    return Err("no print to adjust".into());
                }
                let p: Print = serde_json::from_slice(&self.source)
                    .map_err(|_| "枠の指定を読み取れません。")?;
                if op == 2 {
                    return r.proof(p.parts, p.weight, self.omit);
                }
                if op == 9 {
                    let t = r.place_ink(&self.image, p.parts, self.axis, self.omit)?;
                    let (v, score) = r.adapt(&self.image, t, self.axis, self.omit)?;
                    let mut out =
                        serde_json::to_value(v).map_err(|_| "配置案の保存に失敗しました。")?;
                    out["contact"] = json!(score);
                    out["strength"] = json!(arrange::contact_pressure(score));
                    return Ok(out);
                }
                let q = match op {
                    7 => r.place_ink(&self.image, p.parts, self.axis, self.omit)?,
                    8 => r.refit(&self.image, p.parts, self.omit)?,
                    _ => r.place(&self.image, p.parts, self.axis, self.omit)?,
                };
                serde_json::to_value(q).map_err(|_| "部品を配置できません。".into())
            }
            4 => {
                if self.image.len() != image::N || layout > 1 || self.source.len() != 4 {
                    return Err("invalid slot".into());
                }
                let scalar =
                    u32::from_le_bytes(self.source[..].try_into().map_err(|_| "expected scalar")?);
                let values = r.variants(
                    scalar,
                    2 * self.axis + layout as usize,
                    self.regions[layout as usize],
                    self.omit,
                )?;
                serde_json::to_value(values).map_err(|_| "cannot list variants".into())
            }
            5 => {
                let data = r.revise(&self.image, &self.source, self.axis, self.omit)?;
                self.regions = data.regions;
                serde_json::to_value(data).map_err(|_| "cannot update split".into())
            }
            _ => Err("unsupported operation".into()),
        }
    }
}

thread_local! {static APP:RefCell<Sandbox>=RefCell::new(Sandbox::default());}

#[unsafe(no_mangle)]
pub extern "C" fn prepare(bytes: usize) -> *mut u8 {
    APP.with(|a| {
        let mut state = a.borrow_mut();
        state.source.clear();
        if bytes > LIMIT {
            return std::ptr::null_mut();
        }
        state.source.resize(bytes, 0);
        state.source.as_mut_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn run(op: u32, layout: u32, exclude: u32) -> usize {
    APP.with(|a| {
        let mut state = a.borrow_mut();
        let v = state
            .run(op, layout, exclude)
            .unwrap_or_else(|error| json!({"error":error}));
        if op == 0 {
            state.source = Vec::new();
        }
        state.result = serde_json::to_vec(&v).unwrap_or_default();
        state.result.len()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn output() -> *const u8 {
    APP.with(|a| a.borrow().result.as_ptr())
}

//! Draw an editable KAGE instance without networking. Exact, bounded
//! dependency closure before the normal expander sees the instance. Each
//! output layer has an address in the *input* definitions for inspection.
use moji_kage_engine::{
    MinchoParams,
    finish::{
        Decision, Mode,
        crossbar::{Stop, rooms},
    },
    optical::{self, Pressure, Treatment},
    raster::rasterize_path_u8,
};
use moji_kage_format::{MemoryGlyphStore, Stroke, expand_kage, parse_kage};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{collections::BTreeMap, sync::OnceLock};

const MAX_BYTES: usize = 131072;
const MAX_STROKES: usize = 96;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    weight: i8,
    kage: String,
    #[serde(default)]
    deps: BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct Profile {
    params: MinchoParams,
}

#[derive(Clone, Serialize)]
struct Address {
    part: String,
    field: usize,
}

#[derive(Default)]
struct Trace {
    active: Vec<Address>,
    paths: Vec<Vec<Address>>,
    visits: usize,
}

fn safe_key(k: &str) -> bool {
    !k.is_empty()
        && k.len() <= 128
        && k.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_@.+".contains(&b))
}

impl Trace {
    fn walk(
        &mut self,
        part: &str,
        text: &str,
        deps: &BTreeMap<String, String>,
    ) -> Result<(), &'static str> {
        if self.active.len() > 12 || self.active.iter().any(|q| q.part == part) {
            return Err("参照が循環しているか、13段以上あります。");
        }
        for (field, line) in text.split('$').enumerate() {
            let s = line.trim();
            if s.is_empty() {
                continue;
            }
            self.visits += 1;
            if self.visits > 384 || s.len() > 512 {
                return Err("原稿が大きすぎます。");
            }
            let cols = s.split(':').collect::<Vec<_>>();
            let id = cols[0]
                .trim()
                .parse::<i32>()
                .map_err(|_| "画種を確認してください。")?;
            let bounded = cols.iter().enumerate().all(|(i, t)| {
                if id == 99 && i == 7 {
                    return safe_key(t.trim());
                }
                if id == 99 && i >= 8 && t.trim().is_empty() {
                    return true;
                }
                let bound = if i <= 2 { 1_000_000. } else { 1024. };
                t.trim().parse::<f64>().is_ok_and(|x| x.abs() <= bound)
            });
            if !bounded || cols.len() > 11 {
                return Err("KAGE の値か部品名が範囲外です。");
            }
            self.active.push(Address {
                part: part.to_owned(),
                field,
            });
            let lines = parse_kage(s);
            match lines.as_slice() {
                [Stroke::ComponentRef { name, .. }] => {
                    let link = deps.get(name).ok_or(
                        "原稿に参照先の定義がありません。版指定も含めて確認してください。",
                    )?;
                    self.walk(name, link, deps)?;
                }
                [Stroke::Transform { .. }] => {}
                [_] => {
                    if self.paths.len() >= MAX_STROKES {
                        return Err("展開後の画数は96画までです。");
                    }
                    self.paths.push(self.active.clone());
                }
                [] if id == 0 && cols.get(1).is_some_and(|x| matches!(x.trim(), "-1" | "0")) => {}
                _ => return Err("読み取れない画があります。KAGE の欄を確認してください。"),
            }
            self.active.pop();
        }
        Ok(())
    }
}

fn run(input: Request) -> Result<Value, &'static str> {
    static OPTICAL: OnceLock<optical::Pen> = OnceLock::new();
    static MINCHO: OnceLock<Profile> = OnceLock::new();
    let pen =
        OPTICAL.get_or_init(|| optical::Pen::parse(optical::WEIGHTS).expect("bundled weights"));
    let cut = match input.weight {
        -1 => Pressure::Light(pen),
        0 => Pressure::Regular,
        1 => Pressure::Medium(pen),
        _ => return Err("太さは細字、標準、中太から選びます。"),
    };
    let p = &MINCHO
        .get_or_init(|| {
            serde_json::from_slice(include_bytes!("../../../presets/mincho-v6.json"))
                .expect("bundled preset")
        })
        .params;
    if input.deps.len() > 192 || input.deps.keys().any(|n| !safe_key(n)) {
        return Err("参照先の数か名前を確認してください。");
    }
    let mut trace = Trace::default();
    trace.walk("", &input.kage, &input.deps)?;
    let mut memory = MemoryGlyphStore::new();
    memory.ignore_version = false;
    for (key, text) in input.deps {
        memory.insert(key, text)
    }
    let expanded = expand_kage(&memory, &input.kage, 12);
    let strokes = &expanded.strokes;
    if strokes.is_empty()
        || expanded.truncated_depth
        || !expanded.cycle_refs.is_empty()
        || !expanded.missing_refs.is_empty()
        || strokes.len() != trace.paths.len()
        || strokes
            .iter()
            .flat_map(|s| s.all_points())
            .any(|p| !(-200.0..=400.0).contains(&p.x) || !(-200.0..=400.0).contains(&p.y))
    {
        return Err("全画を正常に展開できません。座標と部品の指定を確認してください。");
    }
    let a = optical::analyze(strokes, p);
    let raw = cut.layers(&a, p, Treatment::Balanced);
    if raw.len() != a.len() || raw.iter().any(|q| !q.is_finite()) {
        return Err("この原稿には試し刷りできない画があります。");
    }
    let pen = Stop::bundled();
    let sites = rooms(&a, &raw, input.weight);
    let mut designs = Vec::new();
    let mut images = vec![rasterize_path_u8(&optical::assembled(&raw), 24)];
    for mode in [Mode::Fixed, Mode::Context] {
        let mut ink = raw.clone();
        let mut tested = Vec::new();
        for room in &sites {
            let attempt = pen.propose(*room, &ink, mode).map(|(trial, path)| {
                if trial.decision == Decision::Changed {
                    ink[room.index] = path.clone();
                }
                json!({"report":trial,"path":path.to_svg()})
            });
            tested.push(attempt);
        }
        images.push(rasterize_path_u8(&optical::assembled(&ink), 24));
        designs.push(tested);
    }
    let layers=strokes.iter().zip(raw.iter()).zip(trace.paths).map(|((s,z),route)|
        json!({"head":s.head().raw,"tail":s.tail().raw,"points":s.all_points().iter().map(|p|[p.x,p.y]).collect::<Vec<_>>(),"path":z.to_svg(),"route":route})
    ).collect::<Vec<_>>();
    Ok(json!({"layers":layers,"rooms":sites,"trials":designs,"pixels":images}))
}

pub fn probe(bytes: &[u8]) -> String {
    if bytes.len() > MAX_BYTES {
        return json!({"error":"原稿は128 KiB までです。"}).to_string();
    }
    match serde_json::from_slice(bytes)
        .map_err(|_| "原稿を読み取れません。")
        .and_then(run)
    {
        Ok(v) => v.to_string(),
        Err(e) => json!({"error":e}).to_string(),
    }
}

include!("bridge.rs");

#[cfg(test)]
mod tests;

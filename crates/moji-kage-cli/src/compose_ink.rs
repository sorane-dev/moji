//! Fit a two-reference root from a single printed impression. The optional
//! exclusion applies even inside aliases. Gothic and assembled outlines are
//! readouts, never search features. No connection to any review queue.

use moji_kage_ai::structure::{Draft, Reference, Trial};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams,
    optical::{self, Pressure, Treatment},
    raster::rasterize_layers,
    render_gothic_strokes, to_svg_path,
};
use moji_kage_eval::rasterize_kage_path;
use moji_kage_format::{GlyphStore, expand_kage, load_dump_with_history};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    cell::RefCell,
    collections::{BTreeMap, BTreeSet},
    fs::{self, File},
    io::{BufRead, BufReader, BufWriter, Read, Write},
    path::PathBuf,
};
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const EM: usize = 128;
const AREA: usize = EM * EM;

#[derive(Debug, clap::Args)]
pub struct Request {
    #[arg(long)]
    dump: PathBuf,
    #[arg(long)]
    mincho_params: PathBuf,
    #[arg(long)]
    gothic_params: PathBuf,
    /// JSONL with the SHA-256 of each mask, optional excluded scalar and proposals.
    #[arg(long)]
    queries: PathBuf,
    /// 128 x 128 row-major ink masks. One byte per pixel, 0 for white.
    #[arg(long)]
    masks: PathBuf,
    /// New private directory for drafts.jsonl and paired, assembled 128px prints.
    #[arg(long)]
    out: PathBuf,
    /// Refine this many leading programs.
    #[arg(long,default_value_t=8,value_parser=clap::value_parser!(u16).range(1..=64))]
    fit_count: u16,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Example {
    ink: String,
    omit: Option<u32>,
    drafts: Vec<Draft>,
}

fn hash(b: &[u8]) -> String {
    format!("{:x}", Sha256::digest(b))
}

struct Filter<'a, S> {
    store: &'a S,
    omit: Option<u32>,
    log: RefCell<Option<BTreeMap<String, String>>>,
}
impl<S: GlyphStore> Filter<'_, S> {
    fn allowed(&self, key: &str) -> bool {
        self.omit.is_none_or(|code| {
            key.split(['@', '-'])
                .next()
                .and_then(|k| k.strip_prefix('u'))
                .and_then(|k| u32::from_str_radix(k, 16).ok())
                != Some(code)
        })
    }
}
impl<S: GlyphStore> GlyphStore for Filter<'_, S> {
    fn get(&self, key: &str) -> Option<&str> {
        if self.allowed(key) {
            self.store.get(key)
        } else {
            None
        }
    }
    fn get_exact(&self, key: &str) -> Option<&str> {
        if self.allowed(key) {
            self.store.get_exact(key)
        } else {
            None
        }
    }
    fn get_resolved<'a>(&self, key: &'a str) -> Option<(&'a str, &str)> {
        if !self.allowed(key) {
            return None;
        }
        let (resolved, text) = self.store.get_resolved(key)?;
        if !self.allowed(resolved) {
            return None;
        }
        if let Some(log) = self.log.borrow_mut().as_mut() {
            log.entry(resolved.to_owned())
                .or_insert_with(|| text.to_owned());
        }
        Some((resolved, text))
    }
}
struct Output {
    record: Value,
    pictures: Vec<u8>,
}

fn fit<S: GlyphStore>(
    example: &Example,
    ink: &[u8],
    store: &S,
    mp: MinchoParams,
    gp: GothicParams,
    limit: usize,
) -> std::result::Result<Output, &'static str> {
    if hash(ink) != example.ink || example.omit.is_some_and(|n| char::from_u32(n).is_none()) {
        return Err("mask digest or exclusion mismatch");
    }
    let target = Reference::new(ink.to_vec(), EM).ok_or("empty print")?;
    let store = Filter {
        store,
        omit: example.omit,
        log: Default::default(),
    };
    let expand = |text: &str| {
        let e = expand_kage(&store, text, 12);
        (!e.strokes.is_empty()
            && e.cycle_refs.is_empty()
            && e.missing_refs.is_empty()
            && !e.truncated_depth)
            .then_some(e.strokes)
    };
    let draw = |text: &str| {
        let strokes = expand(text)?;
        let u = optical::analyze(&strokes, &mp);
        let layers = Pressure::Regular.layers(&u, &mp, Treatment::Balanced);
        Some(rasterize_layers(layers.iter(), EM as u32))
    };
    let mut search = Vec::new();
    let mut ids = BTreeSet::new();
    if example.drafts.len() > 512 {
        return Err("oversize beam");
    }
    for d in &example.drafts {
        if d.parts.len() != 2
            || !ids.insert(&d.id)
            || d.kage().is_none()
            || d.parts.iter().any(|p| !p.name.starts_with('u'))
        {
            return Err("expected unique two-part proposals");
        }
        if let Some(t) = target.refine(d.clone(), &[], draw) {
            search.push(t)
        }
    }
    let feasible = search.len();
    let sort = |a: &Trial, b: &Trial| b.rank().total_cmp(&a.rank());
    search.sort_by(sort);
    let mut finalists = Vec::new();
    for trial in search.into_iter().take(limit) {
        if let Some(t) = target.refine(trial.draft, &[6, 3, 2, 1, 1], draw) {
            finalists.push(t)
        }
    }
    finalists.sort_by(sort);
    let mut record = json!({"review_only":true,"ink":example.ink,"proposed":example.drafts.len(),"feasible":feasible,
        "refined":finalists.len(),"root":null,"choice":null});
    let Some(winner) = finalists.first() else {
        return Ok(Output {
            record,
            pictures: vec![0; 2 * AREA],
        });
    };
    store.log.replace(Some(BTreeMap::new()));
    let strokes = expand(&winner.kage).ok_or("missing selected program")?;
    let dependencies = store.log.take().ok_or("missing resolved dependencies")?;
    if dependencies.is_empty() {
        return Err("no component in selected program");
    }
    record["dependencies"] = json!(dependencies);
    let u = optical::analyze(&strokes, &mp);
    let path = optical::assembled(&Pressure::Regular.layers(&u, &mp, Treatment::Balanced));
    let sans = render_gothic_strokes(
        &strokes,
        &GothicRenderOptions {
            params: gp,
            max_depth: 12,
            remove_overlaps: false,
        },
    )
    .map_err(|_| "Gothic export")?;
    let mut pictures = Vec::with_capacity(2 * AREA);
    for p in [&path, &sans] {
        pictures.extend(rasterize_kage_path(p, EM as u32));
    }
    record["root"] = json!(winner.kage);
    record["choice"] = json!(winner);
    record["stroke_count"] = json!(strokes.len());
    record["runner_up"] = json!(finalists.get(1));
    record["outlines"] = json!([to_svg_path(&path), to_svg_path(&sans)]);
    Ok(Output { record, pictures })
}

pub fn run(args: Request) -> Result<()> {
    if args.out.exists() {
        return Err("use a fresh output directory".into());
    }
    let mp = crate::load_params(Some(&args.mincho_params))?;
    let gp = crate::load_gothic_params(Some(&args.gothic_params))?;
    let store = load_dump_with_history(&args.dump)?;
    let mut masks = BufReader::new(File::open(&args.masks)?);
    let mut it = BufReader::new(File::open(&args.queries)?).lines();
    fs::create_dir_all(&args.out)?;
    let mut out = BufWriter::new(File::create_new(args.out.join("drafts.jsonl"))?);
    let mut bin = BufWriter::new(File::create_new(args.out.join("prints.bin"))?);
    let mut count = 0;
    loop {
        let mut jobs = Vec::new();
        for line in it.by_ref().take(32) {
            let example: Example = serde_json::from_str(&line?)?;
            let mut ink = vec![0; AREA];
            masks.read_exact(&mut ink)?;
            jobs.push((example, ink));
        }
        if jobs.is_empty() {
            break;
        }
        let results = jobs
            .par_iter()
            .map(|(req, img)| fit(req, img, &store, mp, gp, usize::from(args.fit_count)))
            .collect::<Vec<_>>();
        for result in results {
            let result = result.map_err(|why| format!("sample {}: {why}", count + 1))?;
            serde_json::to_writer(&mut out, &result.record)?;
            writeln!(out)?;
            bin.write_all(&result.pictures)?;
            count += 1;
        }
        out.flush()?;
        bin.flush()?;
        eprintln!("Composed {count} impressions");
    }
    if count == 0 || masks.read(&mut [0; 1])? != 0 {
        return Err("incomplete mask correspondence".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::MemoryGlyphStore;

    #[test]
    fn blocked_even_through_aliases_and_versions() {
        let mut s = MemoryGlyphStore::new();
        s.insert("u4e00", "1:0:0:10:50:190:50");
        s.insert("u4e00-01@7", "1:0:0:10:50:90:50");
        s.insert("u4e01", "99:0:0:0:0:200:200:u4e00-01@7");
        let f = Filter {
            store: &s,
            omit: Some(0x4e00),
            log: Default::default(),
        };
        assert!(f.get("u4e00").is_none());
        assert!(f.get_exact("u4e00-01@7").is_none());
        let alias = "99:0:0:0:0:200:200:u4e01";
        assert!(!expand_kage(&f, alias, 12).missing_refs.is_empty());
        assert_eq!(expand_kage(&s, alias, 12).strokes.len(), 1);
    }
}

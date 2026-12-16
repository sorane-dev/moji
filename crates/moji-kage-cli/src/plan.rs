//! The proofing pass selects glyphs, never new geometry. Bind each
//! selected glyph to its expanded input and the actual unrounded pen
//! output. Reusing an old name after a part change is not sufficient.
use crate::{command::Finish, option::OpticalArgs};
use kurbo::{BezPath, PathEl, Point};
use moji_kage_engine::MinchoParams;
use moji_kage_format::ExpandedStroke;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, path::Path, sync::Mutex};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PlanFile {
    format: u8,
    optical: serde_json::Value,
    allow: BTreeMap<String, String>,
    // Format 1 has no subset map. In format 2, unlisted allowed roots use
    // the requested finish, while roots outside allow retain the base pen.
    #[serde(default)]
    subset: Option<BTreeMap<String, Finish>>,
}

#[derive(Debug, Default, Clone, Serialize)]
pub struct Summary {
    pub sha256: String,
    pub applied: usize,
    pub held: usize,
    pub stale: usize,
}

pub struct Plan {
    allow: BTreeMap<String, String>,
    subset: BTreeMap<String, Finish>,
    counts: Mutex<Summary>,
}

impl Plan {
    pub fn read(path: &Path, args: OpticalArgs) -> Result<Self, String> {
        let data = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
        Self::parse(&data, args)
    }
    fn parse(data: &[u8], args: OpticalArgs) -> Result<Self, String> {
        let file: PlanFile =
            serde_json::from_slice(data).map_err(|e| format!("finish plan: {e}"))?;
        if args.finish == Finish::Original
            || !matches!((file.format, &file.subset), (1, None) | (2, Some(_)))
            || file.optical != serde_json::json!(args)
        {
            return Err("finish plan does not match --finish, --weight and --response".into());
        }
        if file.allow.iter().any(|(n, v)| {
            n.is_empty()
                || v.len() != 64
                || !v
                    .bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
        }) {
            return Err("invalid key or SHA-256 in finish plan".into());
        }
        let subset = file.subset.unwrap_or_default();
        if subset.iter().any(|(name, &finish)| {
            !file.allow.contains_key(name) || !args.finish.permits_subset(finish)
        }) {
            return Err(
                "finish plan selects an unverified component or incompatible design".into(),
            );
        }
        Ok(Self {
            allow: file.allow,
            subset,
            counts: Mutex::new(Summary {
                sha256: format!("{:x}", Sha256::digest(data)),
                ..Default::default()
            }),
        })
    }

    pub fn selected(&self, name: &str, default: Finish) -> Finish {
        self.subset.get(name).copied().unwrap_or(default)
    }

    pub fn summary(&self) -> Summary {
        self.counts.lock().unwrap().clone()
    }

    pub fn check(&self, name: &str, stamp: &Stamp) -> Status {
        let mut count = self.counts.lock().unwrap();
        match self.allow.get(name) {
            None => {
                count.held += 1;
                Status::Held
            }
            Some(expected) if expected == &stamp.proposal => {
                count.applied += 1;
                Status::Applied
            }
            _ => {
                count.stale += 1;
                Status::Stale
            }
        }
    }
}

#[derive(Debug, Clone, Copy, Default, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    #[default]
    Unfiltered,
    Applied,
    Held,
    Stale,
}

#[derive(Serialize, PartialEq, Eq)]
pub struct Stamp {
    pub input: String,
    pub proposal: String,
    pub changed: bool,
    pub status: Status,
}

/// Include layer boundaries because the catalog preview fills strokes
/// independently. Strings rounded for SVG are unsuitable as a cache key.
fn digest(paths: &[BezPath]) -> [u8; 32] {
    let mut h = Sha256::new();
    for path in paths {
        h.update((path.elements().len() as u64).to_le_bytes());
        for el in path.iter() {
            let write = |h: &mut Sha256, k: u8, points: &[Point]| {
                h.update([k]);
                for p in points {
                    h.update(p.x.to_le_bytes());
                    h.update(p.y.to_le_bytes());
                }
            };
            match el {
                PathEl::MoveTo(a) => write(&mut h, 0, &[a]),
                PathEl::LineTo(a) => write(&mut h, 1, &[a]),
                PathEl::QuadTo(a, b) => write(&mut h, 2, &[a, b]),
                PathEl::CurveTo(a, b, c) => write(&mut h, 3, &[a, b, c]),
                PathEl::ClosePath => write(&mut h, 4, &[]),
            }
        }
    }
    h.finalize().into()
}

pub struct Input {
    hash: Sha256,
    layers: [u8; 32],
}
impl Input {
    pub fn before(
        name: &str,
        strokes: &[ExpandedStroke],
        p: &MinchoParams,
        args: OpticalArgs,
        layers: &[BezPath],
    ) -> Self {
        let mut h = Sha256::new();
        h.update(b"moji-pen-v1\0");
        h.update(
            serde_json::to_vec(&(name, strokes, p, args.weight, args.response))
                .expect("serializable KAGE primitives"),
        );
        let layers = digest(layers);
        h.update(layers);
        Self { hash: h, layers }
    }
    pub fn after(self, finish: Finish, layers: &[BezPath]) -> Stamp {
        let mut h = self.hash;
        let input = format!("{:x}", h.clone().finalize());
        let next = digest(layers);
        h.update(serde_json::to_vec(&finish).unwrap());
        h.update(next);
        Stamp {
            input,
            proposal: format!("{:x}", h.finalize()),
            changed: next != self.layers,
            status: Status::Unfiltered,
        }
    }
}

#[derive(Default)]
pub struct Ledger(Mutex<BTreeMap<String, Option<Stamp>>>);
impl Ledger {
    pub fn remember(&self, name: &str, stamp: Stamp) {
        use std::collections::btree_map::Entry;
        match self.0.lock().unwrap().entry(name.to_owned()) {
            Entry::Vacant(e) => {
                e.insert(Some(stamp));
            }
            Entry::Occupied(mut e) => {
                // A root used with two expansions cannot be approved by name.
                if e.get().as_ref() != Some(&stamp) {
                    e.insert(None);
                }
            }
        }
    }
    pub fn save(&self, directory: &Path) -> std::io::Result<()> {
        let mut wr = std::io::BufWriter::new(std::fs::File::create(
            directory.join("quality_stamps.json"),
        )?);
        serde_json::to_writer(&mut wr, &*self.0.lock().unwrap())?;
        std::io::Write::flush(&mut wr)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::option::{Config, Weight};
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    use serde_json::json;

    fn raw(args: OpticalArgs, value: &str) -> Vec<u8> {
        serde_json::to_vec(&json!({"format":1,"optical":args,"allow":{"root":value}})).unwrap()
    }
    fn request(weight: Weight) -> OpticalArgs {
        OpticalArgs {
            finish: Finish::Book,
            weight,
            ..Default::default()
        }
    }

    #[test]
    fn reject_missing_and_wrong_style() {
        let a = request(Weight::Regular);
        assert!(Plan::parse(b"{}", a).is_err());
        for invalid in ["garbage", "", &"g".repeat(64)] {
            assert!(Plan::parse(&raw(a, invalid), a).is_err());
        }
        let data = raw(a, &"a".repeat(64));
        assert!(Plan::parse(&data, request(Weight::Medium)).is_err());
        assert!(
            Plan::parse(
                &data,
                OpticalArgs {
                    finish: Finish::Wide,
                    ..a
                }
            )
            .is_err()
        );
        assert!(Plan::parse(&data, OpticalArgs::default()).is_err());
    }

    #[test]
    fn group_boundaries_and_unrounded_coordinates_matter() {
        let mut first = BezPath::new();
        first.move_to((2., 3.));
        first.line_to((3., 3.));
        let mut second = first.clone();
        second.line_to((3., 4.));
        let separate = vec![first.clone(), second.clone()];
        first.extend(second.iter());
        assert_ne!(digest(&separate), digest(&[first]));
        let before = digest(std::slice::from_ref(&second));
        second.elements_mut()[0] = PathEl::MoveTo(Point::new(2. + 1e-12, 3.));
        assert_ne!(before, digest(&[second]));
    }

    #[test]
    fn reuse_exact_drawing_only_and_keep_the_requested_weight() {
        let mut store = MemoryGlyphStore::new();
        store.insert("part", "1:0:0:12:100:188:100");
        let expand = |s: &MemoryGlyphStore| expand_kage(s, "99:0:0:0:0:200:200:part", 12).strokes;
        let strokes = expand(&store);
        let p = MinchoParams::default();
        assert_eq!(strokes.len(), 1);
        for weight in [Weight::Regular, Weight::Light, Weight::Medium] {
            let args = request(weight);
            let mut config = Config::new(args, false).unwrap();
            let book_log = Ledger::default();
            let trial = config
                .named_proof("root", &strokes, &p, Some(&book_log))
                .unwrap();
            let base = Config::new(
                OpticalArgs {
                    weight,
                    ..Default::default()
                },
                false,
            )
            .unwrap();
            let old_log = Ledger::default();
            base.named_proof("root", &strokes, &p, Some(&old_log));
            let proposal = {
                let records = book_log.0.lock().unwrap();
                let stamp = records["root"].as_ref().unwrap();
                assert!(stamp.changed);
                assert_eq!(
                    old_log.0.lock().unwrap()["root"].as_ref().unwrap().input,
                    stamp.input
                );
                stamp.proposal.clone()
            };
            #[cfg(feature = "terminal-trace")]
            {
                let request = OpticalArgs {
                    finish: Finish::BookCombined,
                    ..args
                };
                let mut mixture = Config::new(request, false).unwrap();
                let plan = |kind: Finish, key: &str, format: u8| {
                    let obj = json!({"format":format,"optical":request,"allow":{"root":proposal},"subset":{(key):kind}});
                    Plan::parse(&serde_json::to_vec(&obj).unwrap(), request)
                };
                for finish in [
                    Finish::Wide,
                    Finish::WideFrame,
                    Finish::Original,
                    Finish::BookFixed,
                    Finish::BookCombined,
                ] {
                    assert!(plan(finish, "root", 2).is_err());
                }
                assert!(plan(Finish::Book, "other", 2).is_err());
                assert!(plan(Finish::Book, "root", 1).is_err());
                mixture.plan = Some(plan(Finish::Book, "root", 2).unwrap());
                assert_eq!(
                    mixture
                        .named_proof("root", &strokes, &p, None)
                        .unwrap()
                        .outline(),
                    trial.outline()
                );
                assert_eq!(mixture.summary().unwrap().applied, 1);
                // Even a valid choice of subset must have a matching pen stamp.
                mixture.plan = Some(plan(Finish::BookFrame, "root", 2).unwrap());
                assert_eq!(
                    mixture
                        .named_proof("root", &strokes, &p, None)
                        .map(|x| x.outline()),
                    base.named_proof("root", &strokes, &p, None)
                        .map(|x| x.outline())
                );
                assert_eq!(mixture.summary().unwrap().stale, 1);
            }
            config.plan = Some(Plan::parse(&raw(args, &proposal), args).unwrap());
            assert_eq!(
                config
                    .named_proof("root", &strokes, &p, None)
                    .unwrap()
                    .outline(),
                trial.outline()
            );

            let baseline = |name, s, q| base.named_proof(name, s, q, None).map(|x| x.outline());
            let checked = |name, s, q| config.named_proof(name, s, q, None).map(|x| x.outline());
            assert_eq!(
                checked("another", &strokes, &p),
                baseline("another", &strokes, &p)
            );
            let mut custom = p;
            custom.vert_half_w += 0.2;
            assert_eq!(
                checked("root", &strokes, &custom),
                baseline("root", &strokes, &custom)
            );
            let mut revised = MemoryGlyphStore::new();
            revised.insert("part", "1:0:0:12:100:186:100");
            let other = expand(&revised);
            assert_eq!(checked("root", &other, &p), baseline("root", &other, &p));
            let counts = config.summary().unwrap();
            assert_eq!((counts.applied, counts.held, counts.stale), (1, 1, 2));
        }
    }
}

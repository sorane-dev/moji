//! Shared settings and drawing for render, build-font and quality-audit. No
//! dependency on training samples, the display glyph, Python or the GPU.
use crate::optical::{self, Pen, Response};
use crate::plan::{Input, Ledger, Plan, Status};
use kurbo::BezPath;
use moji_kage_engine::MinchoParams;
use moji_kage_format::ExpandedStroke;

#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum, serde::Serialize)]
pub enum Weight {
    Light,
    Regular,
    Medium,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum, serde::Serialize)]
pub enum Method {
    Global,
    Stroke,
    Guarded,
    Balanced,
}
#[derive(Debug, Clone, Copy, clap::Args, serde::Serialize)]
pub struct OpticalArgs {
    /// Optional Mincho terminal pen. Wide is Regular only.
    #[arg(long,value_enum,default_value_t=crate::command::Finish::Original)]
    pub finish: crate::command::Finish,
    /// Mincho only. With Original, Regular follows the stock renderer.
    #[arg(long,value_enum,default_value_t=Weight::Regular)]
    pub weight: Weight,
    /// Use one calibrated setting, or infer separate changes for each stroke.
    #[arg(long,value_enum,default_value_t=Method::Balanced)]
    pub response: Method,
}
impl Default for OpticalArgs {
    fn default() -> Self {
        Self {
            finish: crate::command::Finish::Original,
            weight: Weight::Regular,
            response: Method::Balanced,
        }
    }
}
pub struct Proof {
    pub layers: Vec<BezPath>,
    pub marks: Vec<moji_kage_engine::finish::Mark>,
}
impl Proof {
    pub fn outline(&self) -> BezPath {
        optical::assembled(&self.layers)
    }
}

pub struct Config {
    pub plan: Option<Plan>,
    pub args: OpticalArgs,
    model: Option<Pen>,
    pub(super) terminal: Option<moji_kage_engine::finish::Pen>,
}
impl Config {
    pub fn new(args: OpticalArgs, gothic: bool) -> Result<Self, String> {
        if gothic && args.weight != Weight::Regular {
            return Err("weight trial is Mincho only".into());
        }
        let model = if args.weight == Weight::Regular {
            None
        } else {
            Some(Pen::parse(include_bytes!("ink-weights.json"))?)
        };
        let terminal = args.finish.load(args.weight, gothic)?;
        Ok(Self {
            plan: None,
            args,
            model,
            terminal,
        })
    }
    pub fn name(&self) -> (&'static str, u16) {
        match self.args.weight {
            Weight::Light => ("Light", 300),
            Weight::Regular => ("Regular", 400),
            Weight::Medium => ("Medium", 500),
        }
    }
    pub fn with_plan(mut self, path: Option<&std::path::Path>) -> Result<Self, String> {
        self.plan = path.map(|p| Plan::read(p, self.args)).transpose()?;
        Ok(self)
    }
    pub fn summary(&self) -> Option<crate::plan::Summary> {
        self.plan.as_ref().map(Plan::summary)
    }
    #[cfg(test)]
    pub fn render(&self, strokes: &[ExpandedStroke], p: &MinchoParams) -> Option<BezPath> {
        Some(self.named_proof("", strokes, p, None)?.outline())
    }
    /// Preserve the stock path (including individual AI stroke fills)
    /// unless a new drawing option was explicitly requested.
    pub fn named_proof(
        &self,
        name: &str,
        strokes: &[ExpandedStroke],
        p: &MinchoParams,
        ledger: Option<&Ledger>,
    ) -> Option<Proof> {
        let record = ledger.is_some() || self.plan.is_some();
        let stock = self.model.is_none() && self.terminal.is_none();
        if stock && !record {
            return None;
        }
        let a = optical::analyze(strokes, p);
        let mut layers = if let Some(net) = &self.model {
            let which = usize::from(self.args.weight == Weight::Medium);
            let mode = match self.args.response {
                Method::Global => Response::Global,
                _ => Response::Stroke,
            };
            let shifts = net.predict(&a, mode);
            match self.args.response {
                Method::Balanced => crate::preserve::balanced(&a, p, &shifts, which).0,
                Method::Guarded => {
                    let paths = optical::apply(&shifts, &a, p, which);
                    crate::preserve::enforce(&a, p, paths, which).0
                }
                Method::Global | Method::Stroke => optical::apply(&shifts, &a, p, which),
            }
        } else {
            a.iter()
                .map(|s| optical::draw(s, p, [0.; optical::CHANNELS]))
                .collect()
        };
        let before = record.then(|| Input::before(name, strokes, p, self.args, &layers));
        let fallback = (self.plan.is_some() && self.model.is_some()).then(|| layers.clone());
        let marks = self.finish_strokes(&a, &mut layers);
        if let Some(input) = before {
            let mut stamp = input.after(self.args.finish, &layers);
            if let Some(plan) = &self.plan {
                stamp.status = plan.check(name, &stamp);
            }
            let held = matches!(stamp.status, Status::Held | Status::Stale);
            if let Some(log) = ledger {
                log.remember(name, stamp);
            }
            if held {
                // A rejection removes only the terminal pen, never the optical weight.
                return fallback.map(|layers| Proof {
                    layers,
                    marks: Vec::new(),
                });
            }
        }
        (!stock).then_some(Proof { layers, marks })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_engine::raster::rasterize_path_u8;
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    use serde_json::{Value, json};

    fn args(weight: Weight) -> OpticalArgs {
        OpticalArgs {
            weight,
            response: Method::Balanced,
            finish: crate::command::Finish::Original,
        }
    }

    #[test]
    fn regular_keeps_the_normal_renderer() {
        for gothic in [true, false] {
            let config = Config::new(args(Weight::Regular), gothic).unwrap();
            assert_eq!(config.name(), ("Regular", 400));
            assert!(config.model.is_none());
            assert!(config.render(&[], &MinchoParams::default()).is_none());
        }
        assert!(Config::new(args(Weight::Light), true).is_err());
        assert!(Config::new(args(Weight::Medium), true).is_err());
    }

    #[test]
    fn reject_incomplete_or_unbounded_models() {
        let bytes = include_bytes!("ink-weights.json");
        assert!(Pen::parse(bytes).is_ok());
        assert!(Pen::parse(&bytes[..12]).is_err());
        for (path, value) in [
            ("/format", json!(2)),
            ("/scale/0", json!(0)),
            ("/mean", json!([])),
            ("/global/layers", json!([{}])),
            ("/stroke/layers/1/bias", json!([])),
            ("/stroke/layers/0/weight/9", json!([0.])),
            ("/stroke/span/1/3", json!(1.5)),
            ("/stroke/low/0/1", json!(-1.)),
            ("/global/bias/0/2", json!(800.)),
        ] {
            let mut input: Value = serde_json::from_slice(bytes).unwrap();
            *input.pointer_mut(path).unwrap() = value;
            assert!(
                Pen::parse(&serde_json::to_vec(&input).unwrap()).is_err(),
                "{path}"
            );
        }
    }

    #[test]
    fn apply_in_isolation_and_preserve_the_ink_order() {
        let light = Config::new(args(Weight::Light), false).unwrap();
        let medium = Config::new(args(Weight::Medium), false).unwrap();
        assert_eq!(
            (light.name(), medium.name()),
            (("Light", 300), ("Medium", 500))
        );
        let p = MinchoParams::default();
        for text in [
            "1:0:0:15:25:185:25$1:0:0:25:95:175:95$1:0:0:9:175:191:175",
            "1:0:0:32:16:32:188$1:0:0:100:21:100:177$1:0:0:166:10:166:188",
        ] {
            let s = expand_kage(&MemoryGlyphStore::new(), text, 12).strokes;
            let a = optical::analyze(&s, &p);
            assert_eq!(a.len(), 3);
            assert!(
                optical::features(&a)
                    .iter()
                    .all(|v| v.len() == 54 && v.iter().all(|q| q.is_finite()))
            );
            let base = optical::assembled(&optical::apply(&[[[0.; 5]; 2]; 3], &a, &p, 0));
            let small = light.render(&s, &p).unwrap();
            let large = medium.render(&s, &p).unwrap();
            let area = |path: &BezPath| {
                rasterize_path_u8(path, 192)
                    .iter()
                    .map(|x| *x as u32)
                    .sum::<u32>()
            };
            assert!(area(&small) < area(&base) && area(&base) < area(&large));
            assert_eq!(small, light.render(&s, &p).unwrap());
            assert!(light.render(&[], &p).unwrap().is_empty());
        }
    }
}

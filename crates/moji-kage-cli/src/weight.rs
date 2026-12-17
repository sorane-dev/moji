//! A static Mincho face. Regular takes the original rendering path.
use kurbo::BezPath;
use moji_kage_engine::{
    EngineError, MinchoParams, RenderOptions,
    optical::{self, Pen, Pressure, Treatment},
    remove_overlaps, render_strokes,
};
use moji_kage_format::ExpandedStroke;

#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum, serde::Serialize)]
pub enum Weight {
    Light,
    Regular,
    Medium,
    Bold,
}

impl Weight {
    pub fn metadata(self) -> (&'static str, u16) {
        match self {
            Self::Light => ("Light", 300),
            Self::Regular => ("Regular", 400),
            Self::Medium => ("Medium", 500),
            Self::Bold => ("Bold", 700),
        }
    }
    pub fn suffix(self) -> &'static str {
        match self {
            Self::Light => "-Light",
            Self::Medium => "-Medium",
            Self::Bold => "-Bold",
            Self::Regular => "",
        }
    }
}

/// Parse once per volume, then share immutable coefficients across workers.
pub struct Config {
    weight: Weight,
    model: Option<Box<Pen>>,
}

impl Config {
    pub fn new(weight: Weight, gothic: bool) -> Result<Self, String> {
        let model = match weight {
            Weight::Regular => None,
            _ if gothic => {
                return Err("--weight light, medium, and bold require --style mincho".into());
            }
            _ => Some(Box::new(Pen::parse(optical::WEIGHTS)?)),
        };
        Ok(Self { weight, model })
    }
    pub fn name(&self) -> (&'static str, u16) {
        self.weight.metadata()
    }
    fn render(&self, strokes: &[ExpandedStroke], p: &MinchoParams) -> Option<BezPath> {
        let pen = self.model.as_deref()?;
        if self.weight == Weight::Bold {
            return Some(moji_kage_engine::variable::render_mincho_bold_static(
                strokes, p, pen,
            ));
        }
        let pressure = match self.weight {
            Weight::Light => Pressure::Light(pen),
            Weight::Medium => Pressure::Medium(pen),
            Weight::Regular | Weight::Bold => return None,
        };
        let items = optical::analyze(strokes, p);
        Some(optical::assembled(&pressure.layers(
            &items,
            p,
            Treatment::Balanced,
        )))
    }
    pub fn outline(
        &self,
        strokes: &[ExpandedStroke],
        opts: &RenderOptions,
    ) -> Result<BezPath, EngineError> {
        let Some(path) = self.render(strokes, &opts.params) else {
            return render_strokes(strokes, opts);
        };
        if opts.remove_overlaps && !path.is_empty() {
            remove_overlaps(&path)
        } else {
            Ok(path)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_engine::raster::rasterize_path_u8;
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    use serde_json::{Value, json};

    #[test]
    fn regular_keeps_the_normal_renderer() {
        for gothic in [true, false] {
            let config = Config::new(Weight::Regular, gothic).unwrap();
            assert_eq!(config.name(), ("Regular", 400));
            assert!(config.model.is_none());
            assert!(config.render(&[], &MinchoParams::default()).is_none());
        }
        assert!(Config::new(Weight::Light, true).is_err());
        assert!(Config::new(Weight::Medium, true).is_err());
        assert!(Config::new(Weight::Bold, true).is_err());
    }

    #[test]
    fn reject_incomplete_or_unbounded_models() {
        let bytes = optical::WEIGHTS;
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
        let light = Config::new(Weight::Light, false).unwrap();
        let medium = Config::new(Weight::Medium, false).unwrap();
        let bold = Config::new(Weight::Bold, false).unwrap();
        assert_eq!(
            (light.name(), medium.name(), bold.name()),
            (("Light", 300), ("Medium", 500), ("Bold", 700))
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
            let heavy = bold.render(&s, &p).unwrap();
            let area = |path: &BezPath| {
                rasterize_path_u8(path, 192)
                    .iter()
                    .map(|x| *x as u32)
                    .sum::<u32>()
            };
            assert!(area(&small) < area(&base) && area(&base) < area(&large) && area(&large) < area(&heavy));
            assert_eq!(small, light.render(&s, &p).unwrap());
            assert!(light.render(&[], &p).unwrap().is_empty());
            assert!(bold.render(&[], &p).unwrap().is_empty());
        }
    }
}

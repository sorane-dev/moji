//! Interface layered on top of the optical-weight build proposal.
use crate::optical;
use crate::option::{Config, Weight};
use kurbo::BezPath;
use moji_kage_engine::{
    AnalyzedStroke, MinchoParams,
    finish::{Mode, Pen},
};

#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum, serde::Serialize)]
pub enum Finish {
    Original,
    Book,
    Wide,
}

impl Finish {
    pub fn label(self) -> Option<&'static str> {
        match self {
            Self::Original => None,
            Self::Book => Some("Book"),
            Self::Wide => Some("Wide"),
        }
    }
    pub fn load(self, weight: Weight, gothic: bool) -> Result<Option<Pen>, String> {
        if self == Self::Original {
            return Ok(None);
        }
        if gothic {
            return Err("--finish book and --finish wide require Mincho".into());
        }
        let (data, name): (&[u8], &str) = match self {
            Self::Original => unreachable!(),
            Self::Book => (include_bytes!("book.json"), "book"),
            Self::Wide if weight == Weight::Regular => (include_bytes!("wide.json"), "wide"),
            Self::Wide => return Err("--finish wide requires Regular".into()),
        };
        let pen = Pen::parse(data)?;
        if pen.style() != name {
            return Err("incorrect terminal design".into());
        }
        Ok(Some(pen))
    }
}

impl Config {
    pub(super) fn finish_strokes(&self, a: &[AnalyzedStroke], layers: &mut [BezPath]) {
        if let Some(pen) = &self.terminal {
            let w = match self.args.weight {
                Weight::Light => -1,
                Weight::Regular => 0,
                Weight::Medium => 1,
            };
            pen.apply_for_print(a, layers, w, Mode::Context)
                .expect("validated weight, one layer per analysed stroke");
        }
    }
    pub(super) fn regular_finish(
        &self,
        strokes: &[moji_kage_format::ExpandedStroke],
        p: &MinchoParams,
    ) -> Option<BezPath> {
        self.terminal.as_ref()?;
        let a = optical::analyze(strokes, p);
        let mut parts: Vec<_> = a
            .iter()
            .map(|s| optical::draw(s, p, [0.; optical::CHANNELS]))
            .collect();
        self.finish_strokes(&a, &mut parts);
        Some(optical::assembled(&parts))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::option::{Method, OpticalArgs};
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    use serde_json::{Value, json};

    fn settings(finish: Finish, weight: Weight) -> OpticalArgs {
        OpticalArgs {
            weight,
            response: Method::Balanced,
            otf: false,
            finish,
        }
    }

    #[test]
    fn require_supported_weights() {
        for w in [Weight::Light, Weight::Regular, Weight::Medium] {
            assert!(Config::new(settings(Finish::Book, w), false).is_ok());
            assert_eq!(
                Config::new(settings(Finish::Wide, w), false).is_ok(),
                w == Weight::Regular
            );
            for design in [Finish::Book, Finish::Wide] {
                assert!(Config::new(settings(design, w), true).is_err())
            }
        }
        assert!(Config::new(settings(Finish::Original, Weight::Regular), true).is_ok())
    }

    #[test]
    fn terminal_model_rejects_bad_dimensions_and_ranges() {
        let bytes = include_bytes!("book.json");
        assert!(Pen::parse(bytes).is_ok());
        assert!(Pen::parse(&bytes[..26]).is_err());
        for (pointer, value) in [
            ("/version", json!(0)),
            ("/heads/0/scale/0", json!(0)),
            ("/heads/1/knots", json!(55)),
            ("/heads/2/layers/0/weight/0", json!([])),
            ("/heads/3/fixed/0", json!([0.])),
            ("/heads/4/lo/1", json!(999999.)),
        ] {
            let mut v: Value = serde_json::from_slice(bytes).unwrap();
            *v.pointer_mut(pointer).unwrap() = value;
            assert!(
                Pen::parse(&serde_json::to_vec(&v).unwrap()).is_err(),
                "{pointer}"
            );
        }
    }

    #[test]
    fn preserve_an_unrelated_stroke() {
        let p = MinchoParams::default();
        let config = Config::new(settings(Finish::Book, Weight::Regular), false).unwrap();
        let def = "1:0:0:15:30:180:30$1:0:0:94:66:94:185";
        let strokes = expand_kage(&MemoryGlyphStore::new(), def, 12).strokes;
        let items = optical::analyze(&strokes, &p);
        let mut paths: Vec<_> = items
            .iter()
            .map(|s| optical::draw(s, &p, [0.; 5]))
            .collect();
        let old = paths.clone();
        config.finish_strokes(&items, &mut paths);
        assert_ne!(paths[0], old[0]);
        assert_eq!(paths[1], old[1]);
        assert_eq!(
            config.render(&strokes, &p).unwrap(),
            optical::assembled(&paths)
        );
        let model = config.terminal.as_ref().unwrap();
        assert!(
            model
                .apply(&items, &mut paths[..1], 0, Mode::Context)
                .is_err()
        );
        assert_eq!(old[1], paths[1]);
    }
}

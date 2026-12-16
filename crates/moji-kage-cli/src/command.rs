//! Interface layered on top of the optical-weight build proposal.
use crate::option::{Config, Weight};
use kurbo::BezPath;
#[cfg(test)]
use moji_kage_engine::optical;
use moji_kage_engine::{
    AnalyzedStroke,
    finish::{Mode, Pen},
};

#[derive(
    Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum, serde::Serialize, serde::Deserialize,
)]
pub enum Finish {
    Original,
    Book,
    Wide,
    /// Matched Book ablation with fixed median knots at each weight.
    #[cfg(feature = "terminal-trace")]
    BookFixed,
    /// Matched Wide ablation, Regular only.
    #[cfg(feature = "terminal-trace")]
    WideFixed,
    /// Experimental paired feet only. Changes to white are possible. Audit both volumes.
    #[cfg(feature = "terminal-trace")]
    BookFrame,
    /// Flat-footed enclosure experiment. Regular only.
    #[cfg(feature = "terminal-trace")]
    WideFrame,
    /// Paired feet with a training-set median profile as control.
    #[cfg(feature = "terminal-trace")]
    BookFrameFixed,
    /// Book terminals and paired enclosure ends. Audit together before use.
    #[cfg(feature = "terminal-trace")]
    BookCombined,
    /// Book, with jointly predicted taper and swing at left sweeps.
    #[cfg(feature = "terminal-trace")]
    BookRelease,
    /// Learn a free end from the available white within a closed frame.
    #[cfg(feature = "terminal-trace")]
    BookBar,
    /// Same sites and geometry limits, using only a per-weight median.
    #[cfg(feature = "terminal-trace")]
    BookBarFixed,
    /// Wide terminals and flat enclosure ends. Regular only.
    #[cfg(feature = "terminal-trace")]
    WideCombined,
}

impl Finish {
    /// A proof may remove part of a combined finish. It must never
    /// switch the pen family or enable a treatment that wasn't requested.
    pub fn permits_subset(self, selected: Self) -> bool {
        match (self, selected) {
            #[cfg(feature = "terminal-trace")]
            (Self::BookCombined, Self::BookFrame | Self::Book)
            | (Self::WideCombined, Self::WideFrame | Self::Wide) => true,
            _ => false,
        }
    }

    pub fn label(self) -> Option<&'static str> {
        match self {
            Self::Original => None,
            Self::Book => Some("Book"),
            Self::Wide => Some("Wide"),
            #[cfg(feature = "terminal-trace")]
            Self::BookFixed => Some("BookFixed"),
            #[cfg(feature = "terminal-trace")]
            Self::WideFixed => Some("WideFixed"),
            #[cfg(feature = "terminal-trace")]
            Self::BookFrame => Some("BookFrame"),
            #[cfg(feature = "terminal-trace")]
            Self::WideFrame => Some("WideFrame"),
            #[cfg(feature = "terminal-trace")]
            Self::BookFrameFixed => Some("BookFrameFixed"),
            #[cfg(feature = "terminal-trace")]
            Self::BookCombined => Some("BookCombined"),
            #[cfg(feature = "terminal-trace")]
            Self::BookRelease => Some("BookRelease"),
            #[cfg(feature = "terminal-trace")]
            Self::BookBar => Some("BookBar"),
            #[cfg(feature = "terminal-trace")]
            Self::BookBarFixed => Some("BookBarFixed"),
            #[cfg(feature = "terminal-trace")]
            Self::WideCombined => Some("WideCombined"),
        }
    }
    fn mode(self) -> Mode {
        #[cfg(feature = "terminal-trace")]
        if matches!(
            self,
            Self::BookFixed | Self::WideFixed | Self::BookFrameFixed | Self::BookBarFixed
        ) {
            return Mode::Fixed;
        }
        Mode::Context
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
            #[cfg(feature = "terminal-trace")]
            Self::BookRelease => {
                let pen = Self::Book
                    .load(weight, gothic)?
                    .ok_or("Book pen required")?;
                return pen
                    .with_release(include_bytes!("left-release.json"))
                    .map(Some);
            }
            #[cfg(feature = "terminal-trace")]
            Self::BookFixed
            | Self::BookFrame
            | Self::BookFrameFixed
            | Self::BookCombined
            | Self::BookBar
            | Self::BookBarFixed => {
                return Self::Book.load(weight, gothic);
            }
            #[cfg(feature = "terminal-trace")]
            Self::WideFixed | Self::WideFrame | Self::WideCombined => {
                return Self::Wide.load(weight, gothic);
            }
            Self::Book => (moji_kage_engine::finish::BOOK, "book"),
            Self::Wide if weight == Weight::Regular => (moji_kage_engine::finish::WIDE, "wide"),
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
    pub(super) fn finish_strokes(
        &self,
        finish: Finish,
        a: &[AnalyzedStroke],
        layers: &mut [BezPath],
    ) -> Vec<moji_kage_engine::finish::Mark> {
        if let Some(pen) = &self.terminal {
            let w = self.pressure().coordinate();
            #[cfg(feature = "terminal-trace")]
            if matches!(finish, Finish::BookBar | Finish::BookBarFixed) {
                return moji_kage_engine::finish::crossbar::Stop::bundled().apply(
                    a,
                    layers,
                    w,
                    finish.mode(),
                );
            }
            #[cfg(feature = "terminal-trace")]
            if matches!(finish, Finish::BookCombined | Finish::WideCombined) {
                return pen
                    .apply_with_feet(a, layers, w, finish.mode())
                    .expect("validated combined proof");
            }
            #[cfg(feature = "terminal-trace")]
            if matches!(
                finish,
                Finish::BookFrame | Finish::WideFrame | Finish::BookFrameFixed
            ) {
                use moji_kage_engine::finish::feet::{Feet, Hand};
                let hand = if finish != Finish::WideFrame {
                    Hand::Book
                } else {
                    Hand::Wide
                };
                return Feet::bundled()
                    .apply(a, layers, hand, w, finish.mode())
                    .expect("validated enclosure options");
            }
            pen.apply_for_print(a, layers, w, finish.mode())
                .expect("validated weight, one layer per analysed stroke")
        } else {
            Vec::new()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::option::{Method, OpticalArgs};
    use moji_kage_engine::MinchoParams;
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    use serde_json::{Value, json};

    fn settings(finish: Finish, weight: Weight) -> OpticalArgs {
        OpticalArgs {
            weight,
            response: Method::Balanced,
            finish,
        }
    }

    #[cfg(feature = "terminal-trace")]
    #[test]
    fn fixed_control_matches_only_the_same_model_and_weights() {
        use Finish::{BookFixed, WideFixed};
        assert_eq!(BookFixed.mode(), Mode::Fixed);
        assert_eq!(Finish::Book.mode(), Mode::Context);
        assert_eq!(
            BookFixed
                .load(Weight::Light, false)
                .unwrap()
                .unwrap()
                .style(),
            "book"
        );
        assert_eq!(
            WideFixed
                .load(Weight::Regular, false)
                .unwrap()
                .unwrap()
                .style(),
            "wide"
        );
        assert!(WideFixed.load(Weight::Medium, false).is_err());
        assert!(BookFixed.load(Weight::Regular, true).is_err());
        assert_ne!(BookFixed.label(), Finish::Book.label());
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
        let bytes = moji_kage_engine::finish::BOOK;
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

    #[cfg(feature = "terminal-trace")]
    #[test]
    fn release_targets_left_sweeps_only() {
        let raw = include_bytes!("left-release.json");
        assert!(
            Pen::parse(moji_kage_engine::finish::WIDE)
                .unwrap()
                .with_release(raw)
                .is_err()
        );
        let mut model: Value = serde_json::from_slice(raw).unwrap();
        model["scale"][0] = json!(0.0);
        assert!(
            Pen::parse(moji_kage_engine::finish::BOOK)
                .unwrap()
                .with_release(&serde_json::to_vec(&model).unwrap())
                .is_err()
        );
        assert!(Finish::BookRelease.load(Weight::Regular, true).is_err());
        assert!(!Finish::BookCombined.permits_subset(Finish::BookRelease));
        let params = MinchoParams::default();
        let def = "1:0:0:12:18:183:18$2:0:7:137:45:127:145:28:180";
        let strokes = expand_kage(&MemoryGlyphStore::new(), def, 12).strokes;
        let mut updated = false;
        for w in [Weight::Light, Weight::Regular, Weight::Medium] {
            let proof = |id| {
                let config = Config::new(settings(id, w), false).unwrap();
                let a = optical::analyze(&strokes, &params);
                let mut layers =
                    config
                        .pressure()
                        .layers(&a, &params, optical::Treatment::Balanced);
                config.finish_strokes(id, &a, &mut layers);
                layers
            };
            let before = proof(Finish::Book);
            let after = proof(Finish::BookRelease);
            assert_eq!(before[0], after[0]);
            updated |= before[1] != after[1];
        }
        assert!(updated);
    }

    #[cfg(feature = "terminal-trace")]
    #[test]
    fn crossbar_changes_only_the_unjoined_layer_and_leaves_source_alone() {
        use Finish::{BookBar, BookBarFixed, Original};
        for f in [BookBar, BookBarFixed] {
            assert!(!Finish::BookCombined.permits_subset(f));
            assert!(Config::new(settings(f, Weight::Regular), true).is_err());
        }
        let mut store = MemoryGlyphStore::new();
        let line = |tail: &str| {
            format!(
                "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:{tail}:98$1:2:2:46:168:154:168"
            )
        };
        store.insert("open", line("0:46:98:150"));
        store.insert("join", line("2:46:98:154"));
        let p = MinchoParams::default();
        for weight in [Weight::Light, Weight::Regular, Weight::Medium] {
            for tag in ["join", "open"] {
                let raw = format!("99:0:0:0:0:200:200:{tag}");
                let trace = expand_kage(&store, &raw, 12).strokes;
                let before = serde_json::to_vec(&trace).unwrap();
                let run = |f| {
                    let config = Config::new(settings(f, weight), false).unwrap();
                    let input = optical::analyze(&trace, &p);
                    let mut layers =
                        config
                            .pressure()
                            .layers(&input, &p, optical::Treatment::Balanced);
                    config.finish_strokes(f, &input, &mut layers);
                    layers
                };
                let current = run(Original);
                let fixed = run(BookBarFixed);
                let joint = run(BookBar);
                assert_eq!(current.len(), 5);
                for i in 0..current.len() {
                    let modified = i == 3 && tag == "open";
                    assert_eq!(fixed[i] != current[i], modified);
                    assert_eq!(joint[i] != current[i], modified);
                    assert_eq!(joint[i] != fixed[i], modified);
                }
                assert_eq!(before, serde_json::to_vec(&trace).unwrap());
            }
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
        config.finish_strokes(config.args.finish, &items, &mut paths);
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

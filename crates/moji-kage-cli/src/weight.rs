//! A static Mincho face. Regular takes the original rendering path unless
//! contextual finish options are active.
use kurbo::BezPath;
use moji_kage_engine::{
    EngineError, MinchoParams, RenderOptions,
    finish::{self, Mode, Pen as FinishPen},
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

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, clap::ValueEnum, serde::Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FinishMode {
    #[default]
    None,
    Book,
    Wide,
}

impl FinishMode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::None => "none",
            Self::Book => "book",
            Self::Wide => "wide",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct FinishOptions {
    pub mode: FinishMode,
    pub feet: bool,
    pub crossbar: bool,
}

impl FinishOptions {
    pub fn is_active(self) -> bool {
        self.mode != FinishMode::None || self.feet || self.crossbar
    }
}

#[derive(Debug, Clone, Copy, Default, serde::Serialize)]
pub struct FinishTelemetry {
    pub terminals_changed: usize,
    pub feet_changed: usize,
    pub crossbar_changed: usize,
}

/// Parse once per volume, then share immutable coefficients across workers.
pub struct Config {
    weight: Weight,
    model: Option<Box<Pen>>,
    finish_opts: FinishOptions,
    finish_pen: Option<&'static FinishPen>,
}

impl Config {
    #[cfg(test)]
    pub fn new(weight: Weight, gothic: bool) -> Result<Self, String> {
        Self::new_with_finish(weight, gothic, FinishOptions::default())
    }

    pub fn new_with_finish(
        weight: Weight,
        gothic: bool,
        finish: FinishOptions,
    ) -> Result<Self, String> {
        if gothic && finish.is_active() {
            return Err("--finish/--finish-feet/--finish-crossbar require --style mincho".into());
        }
        let model = match weight {
            Weight::Regular => None,
            _ if gothic => {
                return Err("--weight light, medium, and bold require --style mincho".into());
            }
            _ => Some(Box::new(Pen::parse(optical::WEIGHTS)?)),
        };
        if finish.feet && finish.mode == FinishMode::None {
            return Err("--finish-feet requires --finish book or wide".into());
        }
        if finish.mode == FinishMode::Wide && weight != Weight::Regular {
            return Err("--finish wide requires --weight regular".into());
        }
        let finish_pen = match finish.mode {
            FinishMode::None => None,
            FinishMode::Book => Some(FinishPen::bundled_book()),
            FinishMode::Wide => Some(FinishPen::bundled_wide()),
        };
        Ok(Self {
            weight,
            model,
            finish_opts: finish,
            finish_pen,
        })
    }

    pub fn name(&self) -> (&'static str, u16) {
        self.weight.metadata()
    }

    pub fn finish_options(&self) -> FinishOptions {
        self.finish_opts
    }

    fn render(&self, strokes: &[ExpandedStroke], p: &MinchoParams) -> Option<BezPath> {
        if strokes.iter().any(|s| s.is_cutout()) {
            return None;
        }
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

    pub fn outline_with_telemetry(
        &self,
        strokes: &[ExpandedStroke],
        opts: &RenderOptions,
    ) -> Result<(BezPath, FinishTelemetry), EngineError> {
        if strokes.iter().any(|s| s.is_cutout()) {
            return Ok((render_strokes(strokes, opts)?, FinishTelemetry::default()));
        }
        let path = if !self.finish_opts.is_active() {
            match self.render(strokes, &opts.params) {
                Some(p) => p,
                None => return Ok((render_strokes(strokes, opts)?, FinishTelemetry::default())),
            }
        } else {
            if strokes.is_empty() {
                return Ok((BezPath::new(), FinishTelemetry::default()));
            }
            let items = optical::analyze(strokes, &opts.params);
            let (mut layers, coord) = match self.weight {
                Weight::Light => {
                    let pressure = Pressure::Light(self.model.as_deref().expect("light model"));
                    (
                        pressure.layers(&items, &opts.params, Treatment::Balanced),
                        pressure.coordinate(),
                    )
                }
                Weight::Medium => {
                    let pressure = Pressure::Medium(self.model.as_deref().expect("medium model"));
                    (
                        pressure.layers(&items, &opts.params, Treatment::Balanced),
                        pressure.coordinate(),
                    )
                }
                Weight::Regular => (
                    Pressure::Regular.layers(&items, &opts.params, Treatment::Balanced),
                    Pressure::Regular.coordinate(),
                ),
                Weight::Bold => {
                    let pen = self.model.as_deref().expect("bold model");
                    (
                        moji_kage_engine::variable::render_mincho_bold_layers(
                            &items,
                            &opts.params,
                            pen,
                        ),
                        2,
                    )
                }
            };
            let report = finish::apply_suite_with_summary(
                self.finish_pen,
                self.finish_opts.feet,
                self.finish_opts.crossbar,
                &items,
                &mut layers,
                coord,
                Mode::Context,
            )
            .map_err(EngineError::BooleanOp)?;
            let assembled = optical::assembled(&layers);
            let final_path = if opts.remove_overlaps && !assembled.is_empty() {
                remove_overlaps(&assembled)?
            } else {
                assembled
            };
            return Ok((
                final_path,
                FinishTelemetry {
                    terminals_changed: report.terminals_changed,
                    feet_changed: report.feet_changed,
                    crossbar_changed: report.crossbar_changed,
                },
            ));
        };

        let out = if opts.remove_overlaps && !path.is_empty() {
            remove_overlaps(&path)?
        } else {
            path
        };
        Ok((out, FinishTelemetry::default()))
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
    fn reject_invalid_finish_combinations() {
        let book = FinishOptions {
            mode: FinishMode::Book,
            feet: false,
            crossbar: true,
        };
        let wide = FinishOptions {
            mode: FinishMode::Wide,
            feet: false,
            crossbar: false,
        };
        let feet_only = FinishOptions {
            mode: FinishMode::None,
            feet: true,
            crossbar: false,
        };
        assert!(Config::new_with_finish(Weight::Regular, true, book).is_err());
        assert!(Config::new_with_finish(Weight::Bold, false, book).is_ok());
        assert!(Config::new_with_finish(Weight::Bold, false, wide).is_err());
        assert!(Config::new_with_finish(Weight::Light, false, wide).is_err());
        assert!(Config::new_with_finish(Weight::Medium, false, wide).is_err());
        assert!(Config::new_with_finish(Weight::Regular, false, feet_only).is_err());
        assert!(Config::new_with_finish(Weight::Regular, false, book).is_ok());
        assert!(Config::new_with_finish(Weight::Light, false, book).is_ok());
        assert!(Config::new_with_finish(Weight::Medium, false, book).is_ok());
        assert!(Config::new_with_finish(Weight::Regular, false, wide).is_ok());
    }

    #[test]
    fn contextual_finish_pipeline_applies_and_reports_telemetry() {
        let opts = RenderOptions::default();
        let kage =
            "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168";
        let s = expand_kage(&MemoryGlyphStore::new(), kage, 12).strokes;
        for weight in [Weight::Light, Weight::Regular, Weight::Medium, Weight::Bold] {
            let cfg = Config::new_with_finish(
                weight,
                false,
                FinishOptions {
                    mode: FinishMode::Book,
                    feet: true,
                    crossbar: true,
                },
            )
            .unwrap();
            let (path, tel) = cfg.outline_with_telemetry(&s, &opts).unwrap();
            assert!(!path.is_empty());
            assert_eq!(tel.crossbar_changed, 1, "weight={weight:?}");
        }

        let ei =
            "1:12:8:95:16:112:38$1:22:0:72:56:155:56$1:0:5:96:42:96:182$2:22:7:36:85:78:85:32:150$2:7:0:158:64:132:96:110:112$2:7:0:110:104:146:142:182:168";
        let ei_s = expand_kage(&MemoryGlyphStore::new(), ei, 12).strokes;
        let area = |w: Weight| -> u32 {
            let cfg = Config::new_with_finish(
                w,
                false,
                FinishOptions {
                    mode: FinishMode::Book,
                    feet: true,
                    crossbar: true,
                },
            )
            .unwrap();
            let (path, _) = cfg.outline_with_telemetry(&ei_s, &opts).unwrap();
            rasterize_path_u8(&path, 192)
                .iter()
                .map(|x| *x as u32)
                .sum()
        };
        let areas = [
            area(Weight::Light),
            area(Weight::Regular),
            area(Weight::Medium),
            area(Weight::Bold),
        ];
        assert!(
            areas.windows(2).all(|w| w[0] < w[1]),
            "non-monotonic ink with Book finish: {areas:?}"
        );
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

    #[test]
    fn cutout_glyphs_bypass_optical_layers_across_weights_and_finish() {
        let kage_cutout = "1:0:0:95:40:95:160$0:94:1:12:12:188:188";
        let strokes = expand_kage(&MemoryGlyphStore::new(), kage_cutout, 12).strokes;
        let opts = RenderOptions {
            params: MinchoParams::default(),
            max_depth: 12,
            remove_overlaps: false,
        };
        let baseline = render_strokes(&strokes, &opts).unwrap();
        let size = 128u32;
        let ink_of = |path: &BezPath| {
            rasterize_path_u8(path, size)
                .iter()
                .filter(|&&v| v >= 128)
                .count() as f64
                / (size * size) as f64
        };
        let base_ink = ink_of(&baseline);
        assert!(base_ink > 0.40, "expected cutout baseline ink > 0.40, got {base_ink:.4}");

        let book = FinishOptions {
            mode: FinishMode::Book,
            feet: true,
            crossbar: true,
        };
        for weight in [Weight::Regular, Weight::Light, Weight::Medium, Weight::Bold] {
            for finish in [FinishOptions::default(), book] {
                let cfg = Config::new_with_finish(weight, false, finish).unwrap();
                assert!(cfg.render(&strokes, &opts.params).is_none());
                let (path, tel) = cfg.outline_with_telemetry(&strokes, &opts).unwrap();
                assert_eq!(
                    (tel.terminals_changed, tel.feet_changed, tel.crossbar_changed),
                    (0, 0, 0)
                );
                let ink = ink_of(&path);
                assert!(
                    (ink - base_ink).abs() < 1e-6 && ink > 0.40,
                    "weight={weight:?} finish={:?} ink={ink:.4} != base={base_ink:.4}",
                    finish.mode
                );
            }
        }
    }
}

//! End-to-end checks that use the small, versioned dictionary only.
use kurbo::Shape;
use moji_kage_engine::{
    DensityConfig, StyleParams, analyze_strokes_with_density, gothic, mincho, rasterize_path_u8,
};
use moji_kage_format::{GlyphStore, MemoryGlyphStore};
use moji_type_lab::{
    Dictionary,
    draft::{Controls, Mode, Proposal, combine},
    expand,
    features::Structure,
    layout::{Layout, Pair},
    measure::{Metrics, topology},
    model::Designer,
    profile::{PROBES, Profile, standard},
    proof::{entry, proof, resolve, typeface},
    store,
};
use std::collections::BTreeMap;

const MODEL: &[u8] = include_bytes!("../../../presets/type-lab/optics.safetensors");
const LAYOUT: &[u8] = include_bytes!("../../../presets/type-lab/layout.safetensors");
const DATA: &str = include_str!("../../../presets/type-lab/sample.json");
const PRESETS: &str = include_str!("../../../presets/type-lab/profiles.json");

fn setup() -> (MemoryGlyphStore, Designer, Profile) {
    let db = store(&serde_json::from_str::<Dictionary>(DATA).unwrap());
    let profiles: BTreeMap<String, Profile> = serde_json::from_str(PRESETS).unwrap();
    for p in profiles.values() {
        p.check().unwrap();
    }
    (
        db,
        Designer::load(MODEL).unwrap(),
        profiles["NotoSerifCJK-Regular"],
    )
}

#[test]
fn the_renderer_keeps_its_normal_outlines_with_a_neutral_pen() {
    let (db, _, _) = setup();
    for c in "永口川鬱".chars() {
        let g = expand(&db, &resolve(&db, c).unwrap().1).unwrap();
        for serif in [true, false] {
            let (p, cfg) = if serif {
                let p = StyleParams::mincho();
                (p, DensityConfig::from_mincho(&p.mincho))
            } else {
                let p = StyleParams::gothic();
                (p, DensityConfig::from_gothic(&p.gothic))
            };
            let strokes = analyze_strokes_with_density(&g.strokes, &cfg);
            let paths = strokes
                .iter()
                .map(|s| {
                    let (normal, neutral) = if serif {
                        (
                            mincho::render_analyzed_stroke(s, &p.mincho),
                            mincho::render_analyzed_stroke_with_pressure(s, &p.mincho, [1.; 3]),
                        )
                    } else {
                        (
                            gothic::render_analyzed_stroke(s, &p.gothic),
                            gothic::render_analyzed_stroke_with_pressure(s, &p.gothic, [1.; 3]),
                        )
                    };
                    assert_eq!(normal.elements(), neutral.elements());
                    normal
                })
                .collect::<Vec<_>>();
            assert_eq!(combine(&paths).elements(), standard(&g, p).elements());
        }
    }
}

#[test]
fn sampling_requires_exactly_the_probe_repertoire() {
    let (db, _, _) = setup();
    assert_eq!(PROBES.chars().count(), 16);
    let strokes = |c| expand(&db, &resolve(&db, c).unwrap().1).unwrap();
    let entries = PROBES
        .chars()
        .map(|ch| entry(ch, standard(&strokes(ch), StyleParams::mincho())))
        .collect::<Vec<_>>();
    let (_, _, profile) = setup();
    for len in [15, 16] {
        let bytes = typeface(&entries[..len], profile, &Controls::default()).unwrap();
        let font = ttf_parser::Face::parse(&bytes, 0).unwrap();
        assert!(font.glyph_index('永').is_none());
        let sampled = Profile::sample(&db, &font, true);
        assert_eq!(sampled.is_ok(), len == 16);
    }
}

#[test]
fn partial_or_out_of_range_inputs_fail_closed() {
    let (db, model, mut profile) = setup();
    for bad in [
        "",
        "xyz",
        "0:0:0:0",
        "1:0:0:0:80:10:80$2:hello",
        "1:0:0:70:70:99:98$0:garbage",
        "99:0:0:0:0:200:200:absent",
        "99:0:0:0:0:200:200:u6728:NaN",
        "1:0:0:50:80:301:80",
        "1:0:0:15:15:15:15",
        "1:0:0:13:15:98:22:extra",
    ] {
        assert!(
            proof(
                &db,
                ("manual".into(), bad.into()),
                &model,
                profile,
                Controls::default()
            )
            .is_err(),
            "{bad}"
        );
    }
    for json in [
        r#"{"overrides":[0.2]}"#,
        r#"{"vertical":-1}"#,
        r#"{"pressure":[[1,9,1]]}"#,
        r#"{"horizontal":2}"#,
    ] {
        let bad: Controls = serde_json::from_str(json).unwrap();
        assert!(bad.check(1).is_err());
    }
    assert!(
        Controls {
            overrides: vec![1.],
            ..Controls::default()
        }
        .check(2)
        .is_err()
    );
    profile.frame[0] = 0.;
    assert!(profile.check().is_err());
    assert!(Designer::load(&MODEL[..MODEL.len() / 2]).is_err());
    assert!(Designer::load(LAYOUT).is_err());
    assert!(Layout::load(MODEL).is_err());
}

#[test]
fn the_graph_has_no_character_id_or_stroke_position_embedding() {
    let (db, model, p) = setup();
    let mut g = expand(&db, &resolve(&db, '明').unwrap().1).unwrap();
    let a = Structure::new(&g);
    let base = Metrics::of(&standard(&g, p.params()));
    let pred = model.predict(&a, &a.condition(p, base), 0);
    let links = model.connected(&g, &a, p);
    g.strokes.reverse();
    g.source_entry_indices.reverse();
    let b = Structure::new(&g);
    let permuted = model.predict(&b, &b.condition(p, base), 0);
    let links2 = model.connected(&g, &b, p);
    for (x, y) in pred
        .flow
        .iter()
        .zip(&permuted.flow)
        .chain(pred.mean.iter().zip(&permuted.mean))
        .chain(
            pred.local
                .iter()
                .flatten()
                .zip(permuted.local.iter().rev().flatten()),
        )
        .chain(links.iter().zip(links2.iter().rev()))
    {
        assert!((x - y).abs() < 0.0002, "{x} != {y}");
    }
}

#[test]
fn edits_preserve_structure_and_flow_is_repeatable() {
    let (db, model, p) = setup();
    let input = resolve(&db, '永').unwrap();
    let g = expand(&db, &input.1).unwrap();
    let draw = |ctl| proof(&db, input.clone(), &model, p, ctl).unwrap().0;
    let original = draw(Controls::default());
    let seed = Controls {
        seed: 2468,
        ..Default::default()
    };
    let other = draw(seed.clone());
    assert_eq!(other.paths, draw(seed).paths);
    assert_ne!(original.paths, other.paths);
    let bold = draw(Controls {
        horizontal: 1.18,
        vertical: 1.18,
        ..Default::default()
    });
    assert!(bold.measured.ink > original.measured.ink);
    let n = original.paths.len();
    let mut ctl = Controls {
        pressure: vec![[1.; 3]; n],
        ..Default::default()
    };
    ctl.pressure[0][1] = 0.73;
    let edited = draw(ctl);
    assert_ne!(edited.paths[0], original.paths[0]);
    assert_eq!(edited.skeleton, original.skeleton);
    for x in [&bold, &other, &edited] {
        assert_eq!(x.kage, input.1);
        assert_eq!(x.strokes.len(), g.strokes.len());
        assert_eq!(x.groups, g.source_entry_indices);
        assert_eq!(x.paths.len(), x.skeleton.len());
    }
}

#[test]
fn no_composite_lookup_and_only_private_code_for_an_ids() {
    let (mut db, model, p) = setup();
    let layout = Layout::load(LAYOUT).unwrap();
    let ctl = Controls::default();
    for bad in ["明", "木月", "⿰木", "⿰木月田", "⿴口木", "⿰★月"] {
        assert!(Pair::new(&db, bad).is_err());
    }
    for ids in ["⿰日月", "⿰木永", "⿱雨田"] {
        let raw = layout.compose(&db, ids, 0., &model, p, &ctl).unwrap();
        assert_eq!(raw.matches("99:0:0:").count(), 2);
        let (item, outline) =
            proof(&db, (ids.into(), raw.clone()), &model, p, ctl.clone()).unwrap();
        assert!(item.clearance.unwrap() >= 3, "{ids}");
        assert!(outline.is_finite());
        let bounds = outline.bounding_box();
        assert!(bounds.x0 >= 0. && bounds.y0 >= 0. && bounds.x1 <= 200. && bounds.y1 <= 200.);
        assert_eq!(
            expand(&db, &item.flat_kage).unwrap().strokes.len(),
            item.strokes.len()
        );
        let bytes = typeface(&[entry('\u{e000}', outline)], p, &ctl).unwrap();
        let font = ttf_parser::Face::parse(&bytes, 0).unwrap();
        assert!(font.glyph_index('\u{e000}').is_some());
        assert!(font.glyph_index('明').is_none());
        if ids == "⿰日月" {
            for key in ["u660e", "u660e-j"] {
                if db.get(key).is_some() {
                    db.insert(key, "broken");
                }
            }
            assert_eq!(layout.compose(&db, ids, 0., &model, p, &ctl).unwrap(), raw);
        }
    }
}

#[test]
fn counters_and_extreme_controls() {
    let (db, model, p) = setup();
    for (c, expected) in [('口', 1), ('日', 2), ('田', 4)] {
        let g = expand(&db, &resolve(&db, c).unwrap().1).unwrap();
        let design = Proposal::new(&g, p, &model, 0);
        let draft = design.draft(Mode::Flow, &Controls::default()).unwrap();
        assert_eq!(
            topology(&rasterize_path_u8(&combine(&draft.paths), 200)),
            [1, expected]
        );
        let ctl = Controls {
            aperture: 1.,
            vertical: 1.55,
            horizontal: 1.55,
            size: 1.12,
            terminals: 1.6,
            ..Default::default()
        };
        let wide = design.draft(Mode::Flow, &ctl).unwrap();
        assert!(wide.paths.iter().all(|s| s.is_finite() && !s.is_empty()));
        let b = combine(&wide.paths).bounding_box();
        assert!(b.width() < 200. && b.height() < 200.);
    }
}

#[test]
fn feedback_is_explicit_transfers_by_role_and_stays_with_the_profile() {
    let (db, model, p) = setup();
    let a = expand(&db, &resolve(&db, '永').unwrap().1).unwrap();
    let b = expand(&db, &resolve(&db, '海').unwrap().1).unwrap();
    let first = Proposal::new(&a, p, &model, 0);
    let second = Proposal::new(&b, p, &model, 0);
    assert_eq!(moji_type_lab::nib::role(&a.strokes[0]), Some(0));
    let mut controls = Controls {
        overrides: vec![1.; a.strokes.len()],
        ..Default::default()
    };
    controls.overrides[0] = 0.8;
    let mut taught = first.teach(&controls, 0).unwrap();
    assert_eq!(taught.examples.len(), 1);
    assert_eq!(first.adaptations(&taught).unwrap()[0][0], 0.8);
    assert_eq!(taught.overrides[0], 1.);
    taught.overrides.clear();
    let stored = serde_json::to_string(&taught).unwrap();
    let restored = serde_json::from_str(&stored).unwrap();
    let effects = second.adaptations(&restored).unwrap();
    let mut changed = vec![];
    for (s, effect) in b.strokes.iter().zip(&effects) {
        if moji_type_lab::nib::role(s) == Some(0) {
            changed.push(effect[0]);
        } else {
            assert_eq!(*effect, [1.; 4]);
        }
    }
    println!("永→海 dot corrections: {changed:?}");
    assert!(changed.iter().any(|v| *v < 0.98));
    let mut other = p;
    other.vertical += 1.;
    let alternate = Proposal::new(&b, other, &model, 0);
    assert!(
        alternate
            .adaptations(&taught)
            .unwrap()
            .iter()
            .all(|x| *x == [1.; 4])
    );
    taught.examples.clear();
    assert!(
        second
            .adaptations(&taught)
            .unwrap()
            .iter()
            .all(|x| *x == [1.; 4])
    );
}

#[test]
fn nested_ids_are_portable_and_each_seam_is_checked() {
    let (db, model, p) = setup();
    let layout = Layout::load(LAYOUT).unwrap();
    let clef = Controls::default();
    for ids in ["⿰氵⿱日月", "⿱⿰木木心", "⿱⿰木火⿰月日", "⿰言⿱山田"] {
        let raw = layout.compose(&db, ids, 0., &model, p, &clef).unwrap();
        let n = ids.chars().filter(|&c| c != '⿰' && c != '⿱').count();
        assert_eq!(raw.matches("99:0:0:").count(), n);
        let (item, path) = proof(&db, (ids.into(), raw.clone()), &model, p, clef.clone()).unwrap();
        assert_eq!(item.component_gaps.len(), n - 1);
        assert!(item.component_gaps.iter().all(|&v| v >= 4));
        let fast = moji_type_lab::proof::outline(&db, &raw, &model, p, &clef).unwrap();
        assert_eq!(path.elements(), fast.elements());
        let again = proof(&db, ("custom".into(), raw), &model, p, clef.clone())
            .unwrap()
            .0;
        assert_eq!(item.paths, again.paths);
    }
    for ids in [
        "⿰月",
        "⿱田永日",
        "⿱⿱⿱⿱山木日月心",
        "⿴口木",
        "⿰山⿳山木日",
    ] {
        assert!(layout.compose(&db, ids, 0., &model, p, &clef).is_err());
    }
}

#[test]
fn final_edits_only_move_the_selected_ink_and_centerline() {
    let (db, model, p) = setup();
    let g = expand(&db, &resolve(&db, '永').unwrap().1).unwrap();
    let proposal = Proposal::new(&g, p, &model, 0);
    let mut ctl = Controls::default();
    let original = proposal.draft(Mode::Flow, &ctl).unwrap();
    ctl.offsets = vec![[0.; 2]; g.strokes.len()];
    ctl.offsets[0] = [3., -16.];
    let changed = proposal.draft(Mode::Flow, &ctl).unwrap();
    assert_eq!(original.paths[1..], changed.paths[1..]);
    assert_eq!(original.skeleton[1..], changed.skeleton[1..]);
    assert_eq!(changed.plan.applied_offsets[0][0], 3.);
    assert!(changed.paths[0].bounding_box().y0 >= 0.499);
    for y in [17., f32::NAN] {
        ctl.offsets[0][1] = y;
        assert!(proposal.draft(Mode::Flow, &ctl).is_err());
    }
}

#[test]
fn terminal_signatures_come_from_the_probe_subset() {
    let (db, model, p) = setup();
    let entries = PROBES
        .chars()
        .map(|ch| {
            let g = expand(&db, &resolve(&db, ch).unwrap().1).unwrap();
            entry(ch, standard(&g, StyleParams::mincho()))
        })
        .collect::<Vec<_>>();
    let bytes = typeface(&entries, p, &Controls::default()).unwrap();
    let face = ttf_parser::Face::parse(&bytes, 0).unwrap();
    let calibrated = Profile::for_drafting(&db, &face, true, &model).unwrap();
    assert!(calibrated.calibration.unwrap().valid());
    let mut invalid = calibrated;
    invalid.calibration.as_mut().unwrap().correction[3] = 1.1;
    assert!(invalid.check().is_err());
    let known: BTreeMap<String, Profile> = serde_json::from_str(PRESETS).unwrap();
    let cut = |f: &str| known[f].calibration.unwrap().sweep_cut;
    assert!(cut("NotoSerifCJK-Regular") < cut("BIZUDMincho-Regular"));
    assert!(cut("BIZUDMincho-Regular") < cut("NotoSansCJK-Regular"));
    // Open cuts should not detach the right-hand stroke of 永.
    for id in ["NotoSansCJK-Regular", "NotoSansCJK-Bold"] {
        let a = proof(
            &db,
            resolve(&db, '永').unwrap(),
            &model,
            known[id],
            Controls::default(),
        )
        .unwrap()
        .0;
        assert_eq!(a.topology, [3, 0]);
    }
}

#[test]
fn a_small_screen_choice_is_an_editable_and_bounded_alternative() {
    let (db, model, p) = setup();
    let input = resolve(&db, '晴').unwrap();
    let g = expand(&db, &input.1).unwrap();
    let proposal = Proposal::new(&g, p, &model, 0);
    let c = Controls::default();
    let check = moji_type_lab::screen::trial(&proposal, &c, 16).unwrap();
    assert!((check.ink[0] - check.ink[1]).abs() <= 1.8);
    let later = check.after.unwrap();
    assert!(later.contrast.rates()[0] < check.before.contrast.rates()[0]);
    assert!(later.contrast.rates()[1] < check.before.contrast.rates()[1]);
    let (before, _) = proof(&db, input.clone(), &model, p, c).unwrap();
    let (after, path) = proof(&db, input, &model, p, check.chosen.unwrap()).unwrap();
    assert_eq!(before.kage, after.kage);
    assert_eq!(before.topology, after.topology);
    assert!(
        after
            .contact_risks
            .iter()
            .all(|pair| before.contact_risks.contains(pair))
    );
    let pixels = rasterize_path_u8(&path, 200);
    assert_eq!(
        moji_type_lab::screen::inspect(&pixels, 16).unwrap().grids,
        later.grids
    );
}

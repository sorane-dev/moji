use moji_handwriting::{Error, Index, IndexBuilder, Point, SearchOptions};

const HORIZONTAL: [Point; 2] = [[10.0, 36.0], [90.0, 36.0]];
const VERTICAL: [Point; 2] = [[50.0, 12.0], [50.0, 84.0]];

#[test]
fn stroke_permutation_direction_and_sampling_leave_identical_ink() {
    let mut builder = IndexBuilder::default();
    builder.add_strokes("十", &[HORIZONTAL, VERTICAL]).unwrap();
    builder.add_strokes("一", &[HORIZONTAL]).unwrap();
    builder.add_strokes("丨", &[VERTICAL]).unwrap();
    builder
        .add_strokes("丁", &[HORIZONTAL, [[65.0, 36.0], [65.0, 84.0]]])
        .unwrap();
    let index = builder.build();
    let options = SearchOptions::default();
    let expected = index.search(&[HORIZONTAL, VERTICAL], options).unwrap();
    assert_eq!(expected[0].id, "十");
    assert_eq!(expected[0].distance, 0.0);
    let convert = |[x, y]: Point| [3.0 * x + 12.0, 3.0 * y - 100.0];
    let changed = [
        vec![
            convert(VERTICAL[1]),
            convert([50.0, 60.0]),
            convert(VERTICAL[0]),
        ],
        vec![convert(HORIZONTAL[1]), convert([62.0, 36.0])],
        vec![convert([62.0, 36.0]), convert(HORIZONTAL[0])],
    ];
    assert_eq!(index.search(&changed, options).unwrap(), expected);
}

#[test]
fn duplicate_templates_share_a_rank_while_distinct_ids_survive() {
    let mut builder = IndexBuilder::default();
    builder
        .add_strokes("GJ000001", &[HORIZONTAL, VERTICAL])
        .unwrap();
    builder.add_strokes("MJ000001", &[HORIZONTAL]).unwrap();
    builder
        .add_strokes("MJ000001", &[HORIZONTAL, VERTICAL])
        .unwrap();
    builder
        .add_strokes("MJ000001", &[VERTICAL, HORIZONTAL])
        .unwrap();
    builder
        .add_strokes("葛\u{e0100}", &[HORIZONTAL, VERTICAL])
        .unwrap();
    let index = builder.build();
    assert_eq!((index.len(), index.template_count()), (3, 4));
    let hits = index
        .search(
            &[HORIZONTAL, VERTICAL],
            SearchOptions {
                max_distance: Some(0.0),
                ..Default::default()
            },
        )
        .unwrap();
    assert!(hits.iter().all(|hit| hit.distance == 0.0));
    assert_eq!(
        hits.iter().map(|hit| hit.id).collect::<Vec<_>>(),
        ["GJ000001", "MJ000001", "葛\u{e0100}"]
    );
}

#[test]
fn blank_dots_and_invalid_input_have_distinct_outcomes() {
    let mut builder = IndexBuilder::default();
    builder.add_strokes("点", &[[[12.0, 12.0]]]).unwrap();
    let index = builder.build();
    let options = SearchOptions::default();
    let blank: Vec<Vec<Point>> = vec![vec![]];
    assert!(index.search(&blank, options).unwrap().is_empty());
    assert_eq!(
        index.search(&[[[0.0, 1000.0]]], options).unwrap()[0].id,
        "点"
    );
    assert_eq!(
        index.search(&[[[0.0, f32::NAN]]], options),
        Err(Error::InvalidPoint),
    );
    assert_eq!(
        index.search(&[vec![[0.0, 0.0]; 8193]], options),
        Err(Error::TooManyPoints),
    );
    assert!(
        index
            .search(
                &[VERTICAL],
                SearchOptions {
                    max_distance: Some(0.0),
                    ..options
                }
            )
            .unwrap()
            .is_empty()
    );
}

#[test]
fn binary_index_is_reproducible_and_validates_its_input() {
    let build = |reverse: bool| {
        let mut builder = IndexBuilder::default();
        let mut entries = [("一", HORIZONTAL), ("丨", VERTICAL), ("一", VERTICAL)];
        if reverse {
            entries.reverse();
        }
        for (id, stroke) in entries {
            builder.add_strokes(id, &[stroke]).unwrap();
        }
        let mut bytes = Vec::new();
        builder.build().write(&mut bytes).unwrap();
        bytes
    };
    let bytes = build(false);
    assert_eq!(bytes, build(true));
    let restored = Index::read(bytes.as_slice()).unwrap();
    assert!(restored.contains("丨"));
    let mut reencoded = Vec::new();
    restored.write(&mut reencoded).unwrap();
    assert_eq!(bytes, reencoded);
    assert!(Index::read(&bytes[..bytes.len() - 1]).is_err());
    let mut invalid_version = bytes.clone();
    invalid_version[6] = 0;
    assert!(Index::read(invalid_version.as_slice()).is_err());
    let mut trailing = bytes;
    trailing.push(0);
    assert!(Index::read(trailing.as_slice()).is_err());
}

#[cfg(feature = "handwriting-cli")]
#[test]
fn kanjivg_paths_import_relative_curves_and_keep_pen_lifts() {
    use moji_handwriting::sources::add_kanjivg;
    let xml = r#"<kanjivg>
        <kanji id="kvg:kanji_04e8c">
            <g><path d="M25 25 h50 m-60 50 c20 0 50 0 70 0"/></g>
        </kanji>
        <kanji id="kvg:kanji_04e00"><path d="M15 50 l70 0"/></kanji>
    </kanjivg>"#;
    let mut builder = IndexBuilder::default();
    assert_eq!(add_kanjivg(&mut builder, xml).unwrap(), 2);
    let index = builder.build();
    let hits = index
        .search(
            &[[[15.0, 75.0], [85.0, 75.0]], [[25.0, 25.0], [75.0, 25.0]]],
            SearchOptions::default(),
        )
        .unwrap();
    assert_eq!(hits[0].id, "二");
    assert_eq!(hits[0].distance, 0.0);
}

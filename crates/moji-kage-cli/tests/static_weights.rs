//! End-to-end CLI test. Generate a tiny MJ-style source font with a real
//! non-default UVS mapping, without requiring a download or a system font.
use moji_kage_engine::{RenderOptions, raster::rasterize_path_u8, render_glyph};
use moji_kage_eval::RefFont;
use moji_kage_font::{FontBuildOptions, GlyphEntry, IvsMapping, build_ttf};
use moji_kage_format::MemoryGlyphStore;
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
    time::{SystemTime, UNIX_EPOCH},
};

struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn fixture() -> Scratch {
    let tick = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let folder = std::env::temp_dir().join(format!("moji-weights-{}-{tick}", std::process::id()));
    fs::create_dir(&folder).unwrap();
    let dir = Scratch(folder);
    let mut text = "name | related | data\n-----+---------+-----\n".to_string();
    let mut store = MemoryGlyphStore::new();
    let mut entries = Vec::new();
    for (i, (data, codes)) in [
        ("1:0:0:14:101:186:101", vec!['一']),
        (
            "1:0:0:15:25:185:25$1:0:0:25:95:175:95$1:0:0:9:175:191:175",
            vec!['三'],
        ),
        (
            "1:0:0:13:12:180:12$1:0:0:25:87:166:87$1:0:0:12:175:191:175",
            vec![],
        ),
        ("1:2:2:0:98:100:98$1:2:2:0:102:100:102", vec!['\u{0336}']),
        ("2:32:0:15:20:100:20:185:20", vec!['￣']),
        ("1:2:2:0:100:200:100", vec!['―']),
        ("2:32:0:0:100:50:100:100:100", vec!['─']),
    ]
    .into_iter()
    .enumerate()
    {
        let name = format!("jmj-{:06}", i + 1);
        text.push_str(&format!("{name} | u3013 | {data}\n"));
        store.insert(&name, data);
        entries.push(GlyphEntry {
            name: format!("mj{:06}", i + 1),
            path: render_glyph(&store, &name, &RenderOptions::default()).unwrap(),
            codepoints: codes,
            advance_width: None,
            advance_height: None,
            has_overlaps: None,
        });
    }
    let ivs = [IvsMapping {
        base: '三',
        selector: '\u{E0101}',
        glyph_name: "mj000003".into(),
    }];
    fs::write(
        dir.0.join("fixture.ttf"),
        build_ttf(&entries, &ivs, &FontBuildOptions::default()).unwrap(),
    )
    .unwrap();
    fs::write(dir.0.join("dump.txt"), text).unwrap();
    dir
}

fn command(root: &Path, ext: &str) -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_moji-kage"));
    cmd.current_dir(root).args([
        "build-font",
        "--dump",
        "dump.txt",
        "--set",
        "mj",
        "--ipamj",
        "fixture.ttf",
        "--format",
        ext,
        "--out",
        &format!("sample.{ext}"),
        "--manifest",
        "summary.json",
        "--verify",
        "true",
    ]);
    cmd
}

#[test]
fn same_variants_and_ordered_ink_for_both_formats() {
    let dir = fixture();
    for ext in ["ttf", "otf"] {
        let mut default = Vec::new();
        let path = dir.0.join(format!("sample.{ext}"));
        let mut amounts = Vec::new();
        for (name, number) in [("", 400), ("light", 300), ("regular", 400), ("medium", 500)] {
            let mut cmd = command(&dir.0, ext);
            if !name.is_empty() {
                cmd.args(["--weight", name]);
            }
            let ok = cmd.output().unwrap();
            assert!(
                ok.status.success(),
                "{} {}",
                String::from_utf8_lossy(&ok.stdout),
                String::from_utf8_lossy(&ok.stderr)
            );
            let summary: serde_json::Value =
                serde_json::from_slice(&fs::read(dir.0.join("summary.json")).unwrap()).unwrap();
            assert_eq!(summary["weight_class"], number);
            assert_eq!(summary["volumes"][0]["ivs_count"], 1);
            assert_eq!(summary["volumes"][0]["missing_ref_glyphs"], 0);
            if name.is_empty() {
                default = fs::read(&path).unwrap();
                continue;
            }
            if number == 400 {
                assert!(fs::read(&path).unwrap() == default);
            }
            let face = RefFont::load(&path, name).unwrap();
            let a = face.glyph_id_by_char('一').unwrap();
            let b = face.glyph_id_by_char('三').unwrap();
            let [(selector, c)] = face.ivs_entries()[&'三'][..] else {
                panic!("missing UVS")
            };
            assert_eq!(selector, '\u{E0101}');
            assert_eq!([a, b, c].map(|g| g.to_u32()), [1, 2, 3]);
            let [d, e, f, g] =
                ['\u{0336}', '￣', '―', '─'].map(|ch| face.glyph_id_by_char(ch).unwrap());
            let prints = [a, b, c, d, e, f, g]
                .map(|g| rasterize_path_u8(&face.extract_kage_outline(g).unwrap(), 192));
            assert!(prints[1] != prints[2]);
            amounts.push(prints.map(|m| m.iter().map(|&v| u64::from(v)).sum::<u64>()));
        }
        for i in 0..amounts[0].len() {
            assert!(
                amounts[0][i] < amounts[1][i] && amounts[1][i] < amounts[2][i],
                "{ext} {amounts:?}"
            );
        }
        let mut med_cmd = command(&dir.0, ext);
        med_cmd.args(["--weight", "medium"]);
        assert!(med_cmd.output().unwrap().status.success());
        let med_face = RefFont::load(&path, "med").unwrap();
        let med_ink: u64 = rasterize_path_u8(
            &med_face.extract_kage_outline(med_face.glyph_id_by_char('三').unwrap()).unwrap(),
            192,
        )
        .iter()
        .map(|&v| u64::from(v))
        .sum();

        let mut bold_cmd = command(&dir.0, ext);
        bold_cmd.args(["--weight", "bold"]);
        let bold_ok = bold_cmd.output().unwrap();
        assert!(
            bold_ok.status.success(),
            "{} {}",
            String::from_utf8_lossy(&bold_ok.stdout),
            String::from_utf8_lossy(&bold_ok.stderr)
        );
        let bold_summary: serde_json::Value =
            serde_json::from_slice(&fs::read(dir.0.join("summary.json")).unwrap()).unwrap();
        assert_eq!(bold_summary["weight_class"], 700);
        let bold_face = RefFont::load(&path, "bold").unwrap();
        let bold_ink: u64 = rasterize_path_u8(
            &bold_face.extract_kage_outline(bold_face.glyph_id_by_char('三').unwrap()).unwrap(),
            192,
        )
        .iter()
        .map(|&v| u64::from(v))
        .sum();
        assert!(med_ink < bold_ink, "{ext} mincho bold ink {bold_ink} <= medium {med_ink}");
    }

    let mut gothic_inks = Vec::new();
    for (name, number) in [("light", 300), ("regular", 400), ("medium", 500), ("bold", 700)] {
        let ok = command(&dir.0, "ttf")
            .args(["--style", "gothic", "--weight", name])
            .output()
            .unwrap();
        assert!(
            ok.status.success(),
            "{} {}",
            String::from_utf8_lossy(&ok.stdout),
            String::from_utf8_lossy(&ok.stderr)
        );
        let summary: serde_json::Value =
            serde_json::from_slice(&fs::read(dir.0.join("summary.json")).unwrap()).unwrap();
        assert_eq!(summary["weight_class"], number);
        let face = RefFont::load(&dir.0.join("sample.ttf"), name).unwrap();
        let ink: u64 = rasterize_path_u8(
            &face.extract_kage_outline(face.glyph_id_by_char('三').unwrap()).unwrap(),
            192,
        )
        .iter()
        .map(|&v| u64::from(v))
        .sum();
        gothic_inks.push(ink);
    }
    assert!(
        gothic_inks.windows(2).all(|w| w[0] < w[1]),
        "gothic static ink not strictly monotonic: {gothic_inks:?}"
    );

    let fail_weight = command(&dir.0, "ttf")
        .args(["--variable", "--weight", "medium"])
        .output()
        .unwrap();
    assert!(!fail_weight.status.success());

    let fail_overlap = command(&dir.0, "ttf")
        .args(["--variable", "--remove-overlaps"])
        .output()
        .unwrap();
    assert!(!fail_overlap.status.success());
}

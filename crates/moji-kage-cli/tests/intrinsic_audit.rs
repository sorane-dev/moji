use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

fn scratch_dir(tag: &str) -> PathBuf {
    let tick = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let p = std::env::temp_dir().join(format!("moji-{tag}-{}-{tick}", std::process::id()));
    fs::create_dir_all(&p).unwrap();
    p
}

#[test]
fn standalone_ai_catalog_intrinsic_audit_writes_json_svg_and_passes_self_gate() {
    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .to_path_buf();
    let catalog = repo_root.join("crates/moji-kage-editor/public/gj-catalog.json");
    assert!(catalog.is_file(), "missing {}", catalog.display());

    let tmp = scratch_dir("intrinsic-ai");
    let out_json = tmp.join("report.json");
    let out_svg = tmp.join("specimen.svg");

    let run1 = Command::new(env!("CARGO_BIN_EXE_moji-kage"))
        .args([
            "intrinsic-audit",
            "--ai-catalog",
            catalog.to_str().unwrap(),
            "--max-glyphs",
            "24",
            "--aperture-limit",
            "12",
            "--check-weights",
            "--out-json",
            out_json.to_str().unwrap(),
            "--out-svg",
            out_svg.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(
        run1.status.success(),
        "run1 failed: {}\n{}",
        String::from_utf8_lossy(&run1.stdout),
        String::from_utf8_lossy(&run1.stderr)
    );
    assert!(out_json.is_file());
    assert!(out_svg.is_file());

    let report: serde_json::Value =
        serde_json::from_str(&fs::read_to_string(&out_json).unwrap()).unwrap();
    assert_eq!(report["mode"], "kage");
    assert_eq!(report["target_count"], 24);
    let axes = report["axes"].as_array().unwrap();
    assert_eq!(axes.len(), 7);
    for ax in axes {
        assert!(ax["score"].as_f64().is_some(), "missing score on {ax}");
    }

    let svg = fs::read_to_string(&out_svg).unwrap();
    assert!(svg.starts_with("<svg ") && svg.ends_with("</svg>"));
    assert!(svg.contains("Structure Integrity"));
    assert!(svg.contains("KAGE Craftsmanship"));

    let run2 = Command::new(env!("CARGO_BIN_EXE_moji-kage"))
        .args([
            "intrinsic-audit",
            "--ai-catalog",
            catalog.to_str().unwrap(),
            "--max-glyphs",
            "24",
            "--aperture-limit",
            "12",
            "--check-weights",
            "--compare-baseline",
            out_json.to_str().unwrap(),
            "--fail-on-regression",
        ])
        .output()
        .unwrap();
    assert!(
        run2.status.success(),
        "self regression check failed: {}\n{}",
        String::from_utf8_lossy(&run2.stdout),
        String::from_utf8_lossy(&run2.stderr)
    );

    let _ = fs::remove_dir_all(&tmp);
}

#[test]
fn font_mode_intrinsic_audit_reads_version_0_2_0_and_reports_kage_craft_na() {
    let tmp = scratch_dir("intrinsic-font");
    let dump_path = tmp.join("dump.txt");
    let list_path = tmp.join("glyphs.txt");
    let otf_path = tmp.join("sample.otf");
    let out_json = tmp.join("font-report.json");

    fs::write(
        &dump_path,
        "name | related | data\n-----+---------+-----\nu4e00 | u3013 | 1:0:0:20:100:180:100\nu53e3 | u3013 | 1:0:0:40:40:40:160$1:0:0:40:40:160:40$1:0:0:160:40:160:160$1:0:0:40:160:160:160\n",
    )
    .unwrap();
    fs::write(&list_path, "U+4E00\tu4e00\nU+53E3\tu53e3\n").unwrap();

    let build = Command::new(env!("CARGO_BIN_EXE_moji-kage"))
        .args([
            "build-font",
            "--dump",
            dump_path.to_str().unwrap(),
            "--glyphs",
            list_path.to_str().unwrap(),
            "--format",
            "otf",
            "--version-str",
            "Version 0.2.0",
            "--out",
            otf_path.to_str().unwrap(),
            "--verify",
            "true",
        ])
        .output()
        .unwrap();
    assert!(
        build.status.success(),
        "build-font failed: {}\n{}",
        String::from_utf8_lossy(&build.stdout),
        String::from_utf8_lossy(&build.stderr)
    );
    assert!(otf_path.is_file());

    let audit = Command::new(env!("CARGO_BIN_EXE_moji-kage"))
        .args([
            "intrinsic-audit",
            "--font",
            otf_path.to_str().unwrap(),
            "--max-glyphs",
            "16",
            "--aperture-limit",
            "8",
            "--out-json",
            out_json.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(
        audit.status.success(),
        "intrinsic-audit --font failed: {}\n{}",
        String::from_utf8_lossy(&audit.stdout),
        String::from_utf8_lossy(&audit.stderr)
    );

    let report: serde_json::Value =
        serde_json::from_str(&fs::read_to_string(&out_json).unwrap()).unwrap();
    assert_eq!(report["mode"], "font");
    assert_eq!(report["font_tables"]["version_str"], "Version 0.2.0");
    let rev = report["font_tables"]["font_revision"].as_f64().unwrap();
    assert!((rev - 0.2).abs() < 0.001, "unexpected font_revision={rev}");

    let kage_craft = report["axes"]
        .as_array()
        .unwrap()
        .iter()
        .find(|a| a["id"] == "kage_craft")
        .unwrap();
    assert!(kage_craft["score"].is_null());

    let _ = fs::remove_dir_all(&tmp);
}

//! Compile bundled contextual finish JSON models into compact lossless
//! little-endian binaries in `OUT_DIR` when `ink-models` feature is active.

use serde::Deserialize;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

#[allow(dead_code)]
#[path = "src/finish/codec.rs"]
mod codec;

use codec::{MAGIC_CROSSBAR, MAGIC_FEET, MAGIC_PEN, Writer};

fn main() {
    println!("cargo:rerun-if-env-changed=CARGO_FEATURE_INK_MODELS");
    if env::var_os("CARGO_FEATURE_INK_MODELS").is_none() {
        return;
    }

    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").expect("CARGO_MANIFEST_DIR"));
    let out_dir = PathBuf::from(env::var("OUT_DIR").expect("OUT_DIR"));
    let finish_dir = manifest_dir.join("src").join("finish");

    for name in ["book.json", "wide.json", "feet.json", "crossbar.json"] {
        println!(
            "cargo:rerun-if-changed={}",
            finish_dir.join(name).display()
        );
    }

    compile_pen(&finish_dir.join("book.json"), &out_dir.join("book.bin"), 0);
    compile_pen(&finish_dir.join("wide.json"), &out_dir.join("wide.bin"), 1);
    compile_feet(&finish_dir.join("feet.json"), &out_dir.join("feet.bin"));
    compile_crossbar(
        &finish_dir.join("crossbar.json"),
        &out_dir.join("crossbar.bin"),
    );
}

#[derive(Deserialize)]
struct JsonLayerF32 {
    weight: Vec<Vec<f32>>,
    bias: Vec<f32>,
}

#[derive(Deserialize)]
struct JsonHead {
    knots: usize,
    runs: [bool; 2],
    offset: Vec<f32>,
    scale: Vec<f32>,
    center: Vec<f32>,
    std: Vec<f32>,
    lo: Vec<f32>,
    hi: Vec<f32>,
    fixed: [Vec<f32>; 3],
    layers: [JsonLayerF32; 3],
}

#[derive(Deserialize)]
struct JsonPen {
    version: u32,
    style: String,
    heads: [JsonHead; 5],
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonFeetDense {
    weight: Vec<Vec<f64>>,
    bias: Vec<f64>,
    activate: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonFeet {
    version: u8,
    prior: [[[f64; 5]; 2]; 4],
    center: [f64; 32],
    scale: [f64; 32],
    layers: [JsonFeetDense; 3],
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonStopDense {
    weight: Vec<Vec<f64>>,
    bias: Vec<f64>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct JsonStop {
    version: u8,
    center: [f64; 8],
    scale: [f64; 8],
    mean: [f64; 14],
    dev: [f64; 14],
    layers: [JsonStopDense; 3],
    prior: [[f64; 14]; 3],
}

fn compile_pen(src: &Path, dst: &Path, expected_style_code: u8) {
    let raw = fs::read(src).unwrap_or_else(|e| panic!("read {}: {e}", src.display()));
    let pen: JsonPen =
        serde_json::from_slice(&raw).unwrap_or_else(|e| panic!("parse {}: {e}", src.display()));
    assert_eq!(pen.version, 3, "{}: expected version 3", src.display());
    let style_code = match pen.style.as_str() {
        "book" => 0_u8,
        "wide" => 1_u8,
        other => panic!("{}: unknown pen style {other}", src.display()),
    };
    assert_eq!(style_code, expected_style_code);

    let mut w = Writer::with_header(MAGIC_PEN, 220 * 1024);
    w.write_u32(pen.version);
    w.write_u8(style_code);
    w.write_u8(pen.heads.len() as u8);

    for (hi, h) in pen.heads.iter().enumerate() {
        assert!((2..=4).contains(&h.knots), "heads[{hi}] invalid knots");
        let len = 18 * (h.knots + 1);
        let runs_mask = u8::from(h.runs[0]) | (u8::from(h.runs[1]) << 1);

        w.write_u8(h.knots as u8);
        w.write_u8(runs_mask);

        for (label, vals, expected_len) in [
            ("offset", &h.offset, 53usize),
            ("scale", &h.scale, 53usize),
            ("center", &h.center, len),
            ("std", &h.std, len),
            ("lo", &h.lo, len),
            ("hi", &h.hi, len),
        ] {
            assert_eq!(vals.len(), expected_len, "heads[{hi}].{label} len");
            w.write_f32_slice(vals);
        }

        for (fi, row) in h.fixed.iter().enumerate() {
            assert_eq!(row.len(), len, "heads[{hi}].fixed[{fi}] len");
            w.write_f32_slice(row);
        }

        let dims = [(53, 64), (64, 48), (48, len)];
        for (li, (layer, (in_dim, out_dim))) in h.layers.iter().zip(dims).enumerate() {
            assert_eq!(layer.weight.len(), out_dim, "heads[{hi}].layers[{li}].weight rows");
            for (ri, r) in layer.weight.iter().enumerate() {
                assert_eq!(r.len(), in_dim, "heads[{hi}].layers[{li}].weight[{ri}] cols");
                w.write_f32_slice(r);
            }
            assert_eq!(layer.bias.len(), out_dim, "heads[{hi}].layers[{li}].bias len");
            w.write_f32_slice(&layer.bias);
        }
    }

    fs::write(dst, w.finish()).unwrap_or_else(|e| panic!("write {}: {e}", dst.display()));
}

fn compile_feet(src: &Path, dst: &Path) {
    let raw = fs::read(src).unwrap_or_else(|e| panic!("read {}: {e}", src.display()));
    let m: JsonFeet =
        serde_json::from_slice(&raw).unwrap_or_else(|e| panic!("parse {}: {e}", src.display()));
    assert_eq!(m.version, 1);

    let mut w = Writer::with_header(MAGIC_FEET, 18 * 1024);
    w.write_u8(m.version);
    for style in &m.prior {
        for side in style {
            w.write_f64_slice(side);
        }
    }
    w.write_f64_slice(&m.center);
    w.write_f64_slice(&m.scale);

    let dims = [(32, 32, true), (32, 24, true), (24, 4, false)];
    for (li, (layer, (in_dim, out_dim, exp_act))) in m.layers.iter().zip(dims).enumerate() {
        assert_eq!(layer.activate, exp_act, "feet.layers[{li}].activate");
        w.write_u8(u8::from(layer.activate));
        assert_eq!(layer.weight.len(), out_dim, "feet.layers[{li}].weight rows");
        for (ri, r) in layer.weight.iter().enumerate() {
            assert_eq!(r.len(), in_dim, "feet.layers[{li}].weight[{ri}] cols");
            w.write_f64_slice(r);
        }
        assert_eq!(layer.bias.len(), out_dim, "feet.layers[{li}].bias len");
        w.write_f64_slice(&layer.bias);
    }

    fs::write(dst, w.finish()).unwrap_or_else(|e| panic!("write {}: {e}", dst.display()));
}

fn compile_crossbar(src: &Path, dst: &Path) {
    let raw = fs::read(src).unwrap_or_else(|e| panic!("read {}: {e}", src.display()));
    let s: JsonStop =
        serde_json::from_slice(&raw).unwrap_or_else(|e| panic!("parse {}: {e}", src.display()));
    assert_eq!(s.version, 1);

    let mut w = Writer::with_header(MAGIC_CROSSBAR, 16 * 1024);
    w.write_u8(s.version);
    w.write_f64_slice(&s.center);
    w.write_f64_slice(&s.scale);
    w.write_f64_slice(&s.mean);
    w.write_f64_slice(&s.dev);
    for row in &s.prior {
        w.write_f64_slice(row);
    }

    let dims = [(8, 32), (32, 32), (32, 14)];
    for (li, (layer, (in_dim, out_dim))) in s.layers.iter().zip(dims).enumerate() {
        assert_eq!(layer.weight.len(), out_dim, "crossbar.layers[{li}].weight rows");
        for (ri, r) in layer.weight.iter().enumerate() {
            assert_eq!(r.len(), in_dim, "crossbar.layers[{li}].weight[{ri}] cols");
            w.write_f64_slice(r);
        }
        assert_eq!(layer.bias.len(), out_dim, "crossbar.layers[{li}].bias len");
        w.write_f64_slice(&layer.bias);
    }

    fs::write(dst, w.finish()).unwrap_or_else(|e| panic!("write {}: {e}", dst.display()));
}

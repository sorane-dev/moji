//! Inspect real unhinted SFNT output using the same units, rasterizer and
//! topology test as quality-audit. Glyph resolution is by cmap, never by GID.
use moji_kage_eval::{
    RefFont,
    metrics::{compute_ious, count_enclosed_counters},
    quality::compute_topology_summary,
    rasterize_kage_path,
};
use serde_json::{Value, json};
use std::{
    env,
    error::Error,
    fs::{File, read_to_string},
    io::{BufWriter, Write},
    path::PathBuf,
};

fn main() -> Result<(), Box<dyn Error>> {
    let a: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [input, acgjm, ttf, output]: &[_; 4] = a
        .as_slice()
        .try_into()
        .map_err(|_| "printed AUDIT REF_ZIP FONT PREFIX")?;
    let font = RefFont::load(ttf, "generated")?;
    let reference = RefFont::load(acgjm, "reference")?;
    let mut log = BufWriter::new(File::create(output.with_extension("jsonl"))?);
    let mut data = BufWriter::new(File::create(output.with_extension("u8"))?);
    let mut seen = 0;
    for line in read_to_string(input)?.lines() {
        let rec: Value = serde_json::from_str(line)?;
        let cp = char::from_u32(rec["cp"].as_u64().unwrap() as u32).unwrap();
        let Some(gid) = font.glyph_id_by_char(cp) else {
            return Err(format!("unmapped {}", rec["gj"]).into());
        };
        let r = reference.glyph_id_by_char(cp).ok_or("unknown reference")?;
        assert_eq!(
            Some(r),
            reference.glyph_id_by_post_name(rec["gj"].as_str().unwrap())
        );
        let p = font.extract_kage_outline(gid)?;
        if p.is_empty() {
            return Err(format!("empty {}", rec["gj"]).into());
        }
        let ground = rasterize_kage_path(&reference.extract_kage_outline(r)?, 128);
        let mask = rasterize_kage_path(&p, 128);
        let (counters, area) = count_enclosed_counters(&mask, 128);
        let (binary, soft) = compute_ious(&mask, &ground);
        let topo = compute_topology_summary(&ground, &mask);
        let ink = mask.iter().map(|v| *v as u32).sum::<u32>() as f64 / (128. * 128. * 255.);
        let result = json!({"name":rec["name"],"gid":gid.to_u32(),"counters":counters,
         "paper":area,"topology":topo,"iou":binary,"soft":soft,"ink":ink});
        writeln!(log, "{result}")?;
        data.write_all(&mask)?;
        seen += 1;
    }
    log.flush()?;
    data.flush()?;
    println!("{} {} {:?}", seen, font.units_per_em, ttf);
    Ok(())
}

//! Rasterizer bridge for an isolated reference-fit experiment. No inference path
//! uses this binary. The reference and candidate masks use the fit-cursive grid.
use kurbo::BezPath;
use moji_kage_eval::{RefFont, rasterize_kage_path};
use std::{
    env,
    error::Error,
    fs,
    io::{BufWriter, Write, stdout},
    path::Path,
};

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = env::args().collect();
    if args.len() != 4 {
        return Err("expected ref|paths, filename, 128|256".into());
    }
    let size = match args[3].as_str() {
        "128" => 128,
        "256" => 256,
        _ => return Err("unexpected mask dimensions".into()),
    };
    let mut output = BufWriter::new(stdout().lock());
    match args[1].as_str() {
        "ref" => {
            let font = RefFont::load(Path::new(&args[2]), "IPAmj")?;
            for code in 0x1b001..=0x1b11e {
                let glyph = font
                    .glyph_id_by_char(char::from_u32(code).ok_or("invalid code")?)
                    .ok_or("missing glyph")?;
                let path = font.extract_kage_outline(glyph)?;
                output.write_all(&rasterize_kage_path(&path, size))?;
            }
        }
        "paths" => {
            let inputs: Vec<String> = serde_json::from_slice(&fs::read(&args[2])?)?;
            for item in inputs {
                let path = BezPath::from_svg(&item)?;
                output.write_all(&rasterize_kage_path(&path, size))?;
            }
        }
        _ => return Err("expected ref or paths".into()),
    }
    output.flush()?;
    Ok(())
}

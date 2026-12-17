use std::io::{ErrorKind, Read, Write};
use std::process::{Command, Stdio};

use moji_kage_font::{FontBuildError, pack_woff2_with_compressor, unpack_woff2_with_decompressor};

const NODE_COMPRESS_SCRIPT: &str = r#"
const fs = require("fs");
const zlib = require("zlib");
const q = Math.min(11, Math.max(1, Number(process.argv[1]) || 9));
const buf = fs.readFileSync(0);
const out = zlib.brotliCompressSync(buf, {
  params: {
    [zlib.constants.BROTLI_PARAM_QUALITY]: q,
    [zlib.constants.BROTLI_PARAM_MODE]: zlib.constants.BROTLI_MODE_FONT,
    [zlib.constants.BROTLI_PARAM_SIZE_HINT]: buf.length,
  },
});
process.stdout.write(out);
"#;

const NODE_DECOMPRESS_SCRIPT: &str = r#"
const fs = require("fs");
const zlib = require("zlib");
const buf = fs.readFileSync(0);
process.stdout.write(zlib.brotliDecompressSync(buf));
"#;

fn run_stdio_filter(
    program: &str,
    args: &[&str],
    input: &[u8],
) -> Result<Vec<u8>, std::io::Error> {
    let mut child = Command::new(program)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;

    let mut stdin = child.stdin.take().expect("piped stdin");
    let mut stdout = child.stdout.take().expect("piped stdout");
    let mut stderr = child.stderr.take().expect("piped stderr");

    std::thread::scope(|scope| {
        let writer = scope.spawn(move || {
            let res = stdin.write_all(input);
            drop(stdin);
            res
        });
        let err_reader = scope.spawn(move || {
            let mut err = Vec::new();
            stderr.read_to_end(&mut err).map(|_| err)
        });

        let mut out = Vec::with_capacity(input.len() / 2);
        let read_res = stdout.read_to_end(&mut out);
        let write_res = writer
            .join()
            .unwrap_or_else(|_| Err(std::io::Error::other("stdin writer thread panicked")));
        let err_bytes = err_reader
            .join()
            .unwrap_or_else(|_| Ok(Vec::new()))
            .unwrap_or_default();
        let status = child.wait()?;

        read_res?;
        if !status.success() {
            let msg = String::from_utf8_lossy(&err_bytes);
            return Err(std::io::Error::other(format!(
                "`{program}` exited with {status}: {}",
                msg.trim()
            )));
        }
        write_res?;
        Ok(out)
    })
}

fn brotli_compress_font(raw: &[u8], quality: u8) -> Result<Vec<u8>, FontBuildError> {
    let q_str = quality.clamp(1, 11).to_string();
    match run_stdio_filter("node", &["-e", NODE_COMPRESS_SCRIPT, &q_str], raw) {
        Ok(out) => Ok(out),
        Err(e) if e.kind() == ErrorKind::NotFound => {
            let q_arg = format!("-{q_str}");
            run_stdio_filter("brotli", &[&q_arg, "-c"], raw).map_err(|be| {
                if be.kind() == ErrorKind::NotFound {
                    FontBuildError::Build(
                        "WOFF2 compression requires `node` or `brotli` on PATH".into(),
                    )
                } else {
                    FontBuildError::Build(format!("brotli compression failed: {be}"))
                }
            })
        }
        Err(e) => Err(FontBuildError::Build(format!(
            "node brotli compression failed: {e}"
        ))),
    }
}

fn brotli_decompress_font(compressed: &[u8], _expected_len: usize) -> Result<Vec<u8>, FontBuildError> {
    match run_stdio_filter("node", &["-e", NODE_DECOMPRESS_SCRIPT], compressed) {
        Ok(out) => Ok(out),
        Err(e) if e.kind() == ErrorKind::NotFound => {
            run_stdio_filter("brotli", &["-d", "-c"], compressed).map_err(|be| {
                if be.kind() == ErrorKind::NotFound {
                    FontBuildError::Build(
                        "WOFF2 decompression requires `node` or `brotli` on PATH".into(),
                    )
                } else {
                    FontBuildError::Build(format!("brotli decompression failed: {be}"))
                }
            })
        }
        Err(e) => Err(FontBuildError::Build(format!(
            "node brotli decompression failed: {e}"
        ))),
    }
}

pub fn encode_sfnt_to_woff2(
    sfnt_bytes: &[u8],
    quality: u8,
) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
    Ok(pack_woff2_with_compressor(sfnt_bytes, |raw| {
        brotli_compress_font(raw, quality)
    })?)
}

pub fn decode_woff2_to_sfnt(woff2_bytes: &[u8]) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
    Ok(unpack_woff2_with_decompressor(woff2_bytes, brotli_decompress_font)?)
}

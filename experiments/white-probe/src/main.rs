//! Consume one probe per line. Send errors as records so the caller can
//! associate them with a test, and also return a nonzero exit status.
use std::io::{self, BufRead, Write};
fn main() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut failed = false;
    for line in io::stdin().lock().lines() {
        let response = moji_white_probe::probe(line?.as_bytes());
        failed |= response.contains("\"error\"");
        writeln!(out, "{response}")?;
    }
    out.flush()?;
    if failed {
        return Err(io::Error::other("invalid probe input"));
    }
    Ok(())
}

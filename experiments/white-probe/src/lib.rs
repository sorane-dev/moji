//! Small bridge to the engine's white-passage measurement. Positions and
//! tolerances use a top-down 1000/em design space, regardless of source.
use kurbo::{Affine, BezPath, Point};
use moji_kage_engine::aperture::{Passage, measure};
use serde::Deserialize;
use serde_json::json;

const MAX_BYTES: usize = 1_048_576;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Test {
    paths: Vec<String>,
    units: f64,
    /// For y-up font coordinates, the ascent in the font's own units.
    /// Omit for a y-down KAGE/SVG outline.
    ascent: Option<f64>,
    start: [f64; 2],
    end: Option<[f64; 2]>,
    tolerance: f64,
    maximum: f64,
}

fn position([x, y]: [f64; 2]) -> Point {
    Point::new(x, y)
}

fn evaluate(test: Test) -> Result<Passage, &'static str> {
    if !(1. ..=65536.).contains(&test.units)
        || test.paths.is_empty()
        || test.paths.len() > 512
        || !(0.00005..=1.).contains(&test.tolerance)
        || !(0.001..=4096.).contains(&test.maximum)
        || test.ascent.is_some_and(|a| a.abs() > 2. * test.units)
        || test
            .start
            .into_iter()
            .chain(test.end.into_iter().flatten())
            .any(|v| v.abs() > 5000.)
    {
        return Err("invalid test");
    }
    let scale = 1000. / test.units;
    let map = if let Some(y) = test.ascent {
        Affine::new([scale, 0., 0., -scale, 0., y * scale])
    } else {
        Affine::scale(scale)
    };
    let paths = test
        .paths
        .iter()
        .map(|d| {
            // Only use the closed outlines emitted by the proof pipelines.
            if d.bytes()
                .any(|b| !b"0123456789, .-+eEMmZzLlHhVvQqTtCcSs\n\r\t".contains(&b))
            {
                return Err("unsupported path command");
            }
            let outline = BezPath::from_svg(d).map_err(|_| "invalid path data")?;
            if outline.is_empty() || !outline.is_finite() {
                return Err("invalid outline");
            }
            Ok(map * outline)
        })
        .collect::<Result<Vec<_>, _>>()?;
    measure(
        &paths,
        position(test.start),
        test.end.map(position),
        test.tolerance,
        test.maximum,
    )
}

pub fn probe(bytes: &[u8]) -> String {
    let result = if bytes.len() > MAX_BYTES {
        Err("oversize input")
    } else {
        serde_json::from_slice(bytes)
            .map_err(|_| "invalid probe data")
            .and_then(evaluate)
    };
    match result {
        Ok(v) => json!(v).to_string(),
        Err(e) => json!({"error":e}).to_string(),
    }
}

#[cfg(target_arch = "wasm32")]
mod web {
    use super::{MAX_BYTES, probe};
    use std::cell::RefCell;

    thread_local! {
        static BYTES:RefCell<Vec<u8>>=const{RefCell::new(Vec::new())};
    }

    /// Allocate and return our own buffer. Never read a caller's pointer.
    #[unsafe(no_mangle)]
    pub extern "C" fn prepare(n: usize) -> *mut u8 {
        BYTES.with(|p| {
            let mut b = p.borrow_mut();
            b.clear();
            if !(1..=MAX_BYTES).contains(&n) {
                return std::ptr::null_mut();
            }
            b.resize(n, 0);
            b.as_mut_ptr()
        })
    }

    #[unsafe(no_mangle)]
    pub extern "C" fn run() -> usize {
        BYTES.with(|p| {
            let mut b = p.borrow_mut();
            *b = probe(&b).into_bytes();
            b.len()
        })
    }

    #[unsafe(no_mangle)]
    pub extern "C" fn output() -> *const u8 {
        BYTES.with(|p| p.borrow().as_ptr())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;

    #[test]
    fn native_and_font_units() {
        for (s, h) in [(1., None), (2.048, Some(1820.)), (0.2, None)] {
            let y = |v: f64| h.map_or(v * s, |y| y - v * s);
            let path = format!(
                "M0 {} H{} V{} H{} V{} H{} V{} H{} V{} H{} V{} H0 Z",
                y(0.),
                s * 1000.,
                y(468.),
                s * 900.,
                y(100.),
                s * 100.,
                y(900.),
                s * 900.,
                y(532.),
                s * 1000.,
                y(1000.)
            );
            let options = json!({"paths":[path],"units":s*1000.,"ascent":h,"start":[500.,500.],"tolerance":0.01,"maximum":100.});
            let result: Value =
                serde_json::from_str(&probe(options.to_string().as_bytes())).unwrap();
            assert_eq!(result["limit"], "neck");
            assert!((result["diameter"].as_f64().unwrap() - 64.).abs() < 1e-6);
        }
    }
    #[test]
    fn reject_invalid_inputs() {
        for bytes in [
            b"{}" as &[u8],
            b"null",
            br#"{"units":0,"paths":["Q"],"start":[0,0],"tolerance":1,"maximum":1}"#,
        ] {
            assert!(probe(bytes).contains("error"));
        }
    }
}

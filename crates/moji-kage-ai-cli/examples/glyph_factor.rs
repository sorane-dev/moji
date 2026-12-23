//! Prove that replacing a repeated set of strokes by a 99 reference is lossless.
//! Both definitions are expanded by the same parser the editor uses. Ordered
//! endpoints, controls, narrow modifiers, and terminal types must match exactly.
use moji_kage_format::{
    ExpandedStroke, MemoryGlyphStore,
    doc::{expand_doc_glyph, parse_kage_doc},
};
use serde::Deserialize;
use std::{collections::BTreeMap, io};

#[derive(Deserialize)]
struct Input {
    dependencies: BTreeMap<String, String>,
    additions: BTreeMap<String, String>,
    pairs: Vec<[String; 2]>,
}

fn expand(program: &str, store: &MemoryGlyphStore) -> Result<Vec<ExpandedStroke>, String> {
    let glyph = parse_kage_doc(program).map_err(|e| format!("invalid input: {e:?}"))?;
    let exp = expand_doc_glyph(&glyph, store, 12);
    if exp.strokes.is_empty()
        || exp.truncated_depth
        || !exp.missing_refs.is_empty()
        || !exp.cycle_refs.is_empty()
    {
        return Err("incomplete expansion".into());
    }
    Ok(exp.strokes)
}

fn verify(src: Input) -> Result<Vec<bool>, String> {
    let mut before = MemoryGlyphStore::new();
    let mut after = MemoryGlyphStore::new();
    if src.pairs.is_empty()
        || src
            .additions
            .keys()
            .any(|k| src.dependencies.contains_key(k))
    {
        return Err("empty proof or shadowed component".into());
    }
    for (name, line) in src.dependencies {
        before.insert(name.clone(), line.clone());
        after.insert(name, line);
    }
    for (name, line) in src.additions {
        after.insert(name, line);
    }
    src.pairs
        .into_iter()
        .map(|[a, b]| Ok(expand(&a, &before)? == expand(&b, &after)?))
        .collect()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let data: Input = serde_json::from_reader(io::stdin().lock())?;
    serde_json::to_writer(io::stdout().lock(), &verify(data)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn trial(line: &str) -> Input {
        Input {
            dependencies: BTreeMap::new(),
            additions: BTreeMap::from([(
                "bars".into(),
                "1:2:2:0:0:200:0$1:2:2:0:200:200:200".into(),
            )]),
            pairs: vec![[line.into(), "99:0:0:30.3:50:169.5:130:bars".into()]],
        }
    }
    #[test]
    fn every_coordinate_and_tip_must_match() {
        let good = "1:2:2:30.3:50:169.5:50$1:2:2:30.3:130:169.5:130";
        assert_eq!(verify(trial(good)).unwrap(), [true]);
        for problem in [
            good.replace("30.3", "30.4"),
            good.replace("1:2:2", "1:0:2"),
            good.replace("1:2:2", "101:2:2"),
        ] {
            assert_eq!(verify(trial(&problem)).unwrap(), [false]);
        }
    }
    #[test]
    fn incomplete_or_shadowed_are_errors() {
        let mut src = trial("99:0:0:30:50:169:130:bars");
        assert!(verify(trial("99:0:0:30:50:169:130:bars")).is_err());
        src.dependencies = src.additions.clone();
        assert!(verify(src).is_err());
    }
}

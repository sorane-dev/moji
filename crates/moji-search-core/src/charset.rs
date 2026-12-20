use serde::{Deserialize, Serialize};

pub const BIT_JOYO: u32 = 1;
pub const BIT_JINMEI: u32 = 2;
pub const BIT_JISX0213: u32 = 4;
pub const BIT_MJ: u32 = 8;
pub const BIT_GJ: u32 = 16;

/// Character set filter IDs supported by `/api/v1/*` and `/search`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum CharsetId {
    Joyo,
    Jinmei,
    JisX0213,
    Mj,
    Gj,
}

impl CharsetId {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Joyo => "joyo",
            Self::Jinmei => "jinmei",
            Self::JisX0213 => "jisx0213",
            Self::Mj => "mj",
            Self::Gj => "gj",
        }
    }

    pub const fn bit(self) -> u32 {
        match self {
            Self::Joyo => BIT_JOYO,
            Self::Jinmei => BIT_JINMEI,
            Self::JisX0213 => BIT_JISX0213,
            Self::Mj => BIT_MJ,
            Self::Gj => BIT_GJ,
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value.trim().to_ascii_lowercase().as_str() {
            "joyo" => Some(Self::Joyo),
            "jinmei" => Some(Self::Jinmei),
            "jisx0213" | "x0213" => Some(Self::JisX0213),
            "mj" => Some(Self::Mj),
            "gj" => Some(Self::Gj),
            _ => None,
        }
    }
}

/// Parses comma-separated or repeated `charset` query values into deduplicated IDs.
pub fn parse_charset_values<'a, I>(values: I) -> Result<Vec<CharsetId>, String>
where
    I: IntoIterator<Item = &'a str>,
{
    let mut out = Vec::new();
    for raw in values {
        for part in raw.split(',') {
            let trimmed = part.trim();
            if trimmed.is_empty() {
                continue;
            }
            let id = CharsetId::parse(trimmed).ok_or_else(|| {
                format!(
                    "Unknown charset '{trimmed}'. Valid values: joyo, jinmei, jisx0213, mj, gj"
                )
            })?;
            if !out.contains(&id) {
                out.push(id);
            }
        }
    }
    Ok(out)
}

/// Builds the union bitmask matching `search_characters.charset_mask`.
pub fn charset_mask(ids: &[CharsetId]) -> u32 {
    ids.iter().fold(0u32, |acc, id| acc | id.bit())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_and_deduplicates_charsets() {
        let ids = parse_charset_values(["joyo,jinmei", "joyo", "jisx0213,gj"]).unwrap();
        assert_eq!(
            ids,
            vec![
                CharsetId::Joyo,
                CharsetId::Jinmei,
                CharsetId::JisX0213,
                CharsetId::Gj
            ]
        );
        assert_eq!(
            charset_mask(&ids),
            BIT_JOYO | BIT_JINMEI | BIT_JISX0213 | BIT_GJ
        );
    }

    #[test]
    fn rejects_unknown_charset() {
        let err = parse_charset_values(["joyo,bogus"]).unwrap_err();
        assert!(err.contains("bogus"));
    }
}

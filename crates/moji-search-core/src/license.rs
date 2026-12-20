use serde::{Deserialize, Serialize};

/// Data license separation layer matching `0007_search_index.sql`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum LicenseLayer {
    /// SA-free base data layer (Unicode License V3, CC0 1.0, CC BY 4.0, public notices/OSS).
    #[serde(rename = "base")]
    Base,
    /// MJ-derived CC BY-SA 2.1 JP layer (MJ list, MJ hentaigana, MJSU, TKSU, etc.).
    #[serde(rename = "mj-cc-by-sa")]
    MjCcBySa,
}

impl LicenseLayer {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Base => "base",
            Self::MjCcBySa => "mj-cc-by-sa",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value.trim() {
            "base" => Some(Self::Base),
            "mj-cc-by-sa" => Some(Self::MjCcBySa),
            _ => None,
        }
    }
}

/// Source attribution metadata returned with API responses.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Attribution {
    pub source_key: String,
    pub source_version: String,
    pub terms: String,
    pub attribution_text: String,
    pub landing_url: Option<String>,
    pub license_layer: String,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trips_layer_names() {
        assert_eq!(LicenseLayer::Base.as_str(), "base");
        assert_eq!(LicenseLayer::MjCcBySa.as_str(), "mj-cc-by-sa");
        assert_eq!(LicenseLayer::parse("base"), Some(LicenseLayer::Base));
        assert_eq!(
            LicenseLayer::parse("mj-cc-by-sa"),
            Some(LicenseLayer::MjCcBySa)
        );
        assert_eq!(LicenseLayer::parse("invalid"), None);
    }
}

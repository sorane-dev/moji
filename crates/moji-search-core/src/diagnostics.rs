//! Pure Rust character diagnostics for developer and DTP/proofing workflows:
//! - CP932 (Shift_JIS) encodability, vendor-extension classification, and round-trip checks
//! - JIS X 0213:2004 vs JIS X 0208:1990 (`jp90`) glyph differences
//! - Unicode NFC / radical-block NFKC normalization change checks
//! - Pitfall badge synthesis for character detail and comparison views
//! - Developer-oriented escape formatters (JS/UTF-16, Rust/ES6, CSS, URL)

use std::fmt::Write;

use serde::{Deserialize, Serialize};

use crate::detect::{is_pua_codepoint, is_variation_selector};
use crate::diagnostics_tables::{
    CP932_DECODE, CP932_ENCODE, CP932_NON_ROUNDTRIP, JP90_ENTRIES, NFC_DECOMP, NFKC_RADICAL_COMPAT,
};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Cp932Class {
    Ascii,
    HalfwidthKana,
    JisX0208,
    NecSpecial,
    NecSelectedIbm,
    IbmExtended,
    NonRoundtrip { roundtrip_cp: u32 },
    Unsupported,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Cp932Info {
    pub bytes: Option<Vec<u8>>,
    pub class: Cp932Class,
}

impl Cp932Info {
    pub fn hex_string(&self) -> Option<String> {
        let bytes = self.bytes.as_deref()?;
        Some(
            bytes
                .iter()
                .map(|b| format!("{b:02X}"))
                .collect::<Vec<_>>()
                .join(" "),
        )
    }

    pub const fn label_ja(&self) -> &'static str {
        match self.class {
            Cp932Class::Ascii => "ASCII",
            Cp932Class::HalfwidthKana => "半角カナ",
            Cp932Class::JisX0208 => "JIS X 0208",
            Cp932Class::NecSpecial => "NEC特殊文字（機種依存）",
            Cp932Class::NecSelectedIbm => "NEC選定IBM拡張（機種依存）",
            Cp932Class::IbmExtended => "IBM拡張文字（機種依存）",
            Cp932Class::NonRoundtrip { .. } => "往復不可",
            Cp932Class::Unsupported => "表現不可（文字化け）",
        }
    }
}

fn sjis_word_to_bytes(word: u16) -> Vec<u8> {
    if word <= 0x00FF {
        vec![word as u8]
    } else {
        vec![(word >> 8) as u8, (word & 0x00FF) as u8]
    }
}

pub fn cp932_lookup(cp: u32) -> Cp932Info {
    if cp < 0x80 {
        return Cp932Info {
            bytes: Some(vec![cp as u8]),
            class: Cp932Class::Ascii,
        };
    }
    if (0xFF61..=0xFF9F).contains(&cp) {
        return Cp932Info {
            bytes: Some(vec![(cp - 0xFF61 + 0xA1) as u8]),
            class: Cp932Class::HalfwidthKana,
        };
    }
    if let Ok(cp16) = u16::try_from(cp) {
        if let Ok(idx) = CP932_NON_ROUNDTRIP.binary_search_by_key(&cp16, |&(k, _, _)| k) {
            let (_, sjis, rt) = CP932_NON_ROUNDTRIP[idx];
            return Cp932Info {
                bytes: Some(sjis_word_to_bytes(sjis)),
                class: Cp932Class::NonRoundtrip {
                    roundtrip_cp: u32::from(rt),
                },
            };
        }
        if let Ok(idx) = CP932_ENCODE.binary_search_by_key(&cp16, |&(k, _)| k) {
            let (_, sjis) = CP932_ENCODE[idx];
            let class = match sjis {
                0x8740..=0x879C => Cp932Class::NecSpecial,
                0xED40..=0xEEFC => Cp932Class::NecSelectedIbm,
                0xFA40..=0xFC4B => Cp932Class::IbmExtended,
                _ => Cp932Class::JisX0208,
            };
            return Cp932Info {
                bytes: Some(sjis_word_to_bytes(sjis)),
                class,
            };
        }
    }
    Cp932Info {
        bytes: None,
        class: Cp932Class::Unsupported,
    }
}

/// Decodes a 1-byte or 2-byte CP932 (Shift_JIS) code word into a Unicode scalar value.
pub fn cp932_decode_word(sjis: u16) -> Option<u32> {
    if sjis < 0x80 {
        return Some(u32::from(sjis));
    }
    if (0xA1..=0xDF).contains(&sjis) {
        return Some(0xFF61 + u32::from(sjis - 0xA1));
    }
    let idx = CP932_DECODE.binary_search_by_key(&sjis, |&(k, _)| k).ok()?;
    Some(u32::from(CP932_DECODE[idx].1))
}

/// Detects invisible, control, bidi, or NFD combining kana marks on a tokenized character.
pub fn invisible_or_nfd_label(
    base: u32,
    modifier: Option<u32>,
) -> Option<(&'static str, &'static str)> {
    match modifier {
        Some(0x3099) => return Some(("nfd_combining_kana", "NFD 結合濁点 (U+3099)")),
        Some(0x309A) => return Some(("nfd_combining_kana", "NFD 結合半濁点 (U+309A)")),
        _ => {}
    }
    match base {
        0x200B => Some(("invisible_char", "ゼロ幅スペース (ZWSP)")),
        0x200C => Some(("invisible_char", "ゼロ幅非接合子 (ZWNJ)")),
        0x200D => Some(("invisible_char", "ゼロ幅接合子 (ZWJ)")),
        0xFEFF => Some(("invisible_char", "BOM / ZWNBSP")),
        0x2060 => Some(("invisible_char", "単語結合子 (WJ)")),
        0x00AD => Some(("invisible_char", "ソフトハイフン (SHY)")),
        0x00A0 => Some(("invisible_char", "ノーブレークスペース (NBSP)")),
        0x200E | 0x200F | 0x202A..=0x202E | 0x2066..=0x2069 => {
            Some(("invisible_char", "双方向制御文字 (BiDi)"))
        }
        0x3099 | 0x309A => Some(("nfd_combining_kana", "孤立した結合濁点/半濁点")),
        cp if is_variation_selector(cp) => Some(("invisible_char", "孤立した異体字セレクタ")),
        cp if (cp < 0x20 && !matches!(cp, 0x09 | 0x0A | 0x0D)) || (0x7F..=0x9F).contains(&cp) => {
            Some(("invisible_char", "制御文字"))
        }
        _ => None,
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Jp90Info {
    pub jis_cell: &'static str,
    pub jp04_ivs: &'static str,
    pub jp90_ivs: &'static str,
}

pub fn jp90_lookup(cp: u32) -> Option<Jp90Info> {
    let idx = JP90_ENTRIES.binary_search_by_key(&cp, |&(k, _, _, _)| k).ok()?;
    let (_, jis_cell, jp04_ivs, jp90_ivs) = JP90_ENTRIES[idx];
    Some(Jp90Info {
        jis_cell,
        jp04_ivs,
        jp90_ivs,
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct NormChange {
    pub kind: &'static str,
    pub target_cp: u32,
}

pub fn normalization_lookup(cp: u32) -> Option<NormChange> {
    if let Ok(idx) = NFC_DECOMP.binary_search_by_key(&cp, |&(k, _)| k) {
        return Some(NormChange {
            kind: "NFC",
            target_cp: NFC_DECOMP[idx].1,
        });
    }
    if let Ok(idx) = NFKC_RADICAL_COMPAT.binary_search_by_key(&cp, |&(k, _)| k) {
        return Some(NormChange {
            kind: "NFKC",
            target_cp: NFKC_RADICAL_COMPAT[idx].1,
        });
    }
    None
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PitfallSeverity {
    Warn,
    Info,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PitfallBadge {
    pub code: &'static str,
    pub label: String,
    pub detail: String,
    pub severity: PitfallSeverity,
    pub link_cp: Option<u32>,
}

/// Analyzes developer and DTP/proofing pitfalls for a single character or base+VS sequence.
pub fn analyze_char_pitfalls(
    text: &str,
    ivs_collections: &[&str],
    active_ivs_collection: Option<&str>,
) -> Vec<PitfallBadge> {
    let mut chars = text.chars();
    let Some(base_char) = chars.next() else {
        return Vec::new();
    };
    let base_cp = base_char as u32;
    let vs_char = chars.next().filter(|c| is_variation_selector(*c as u32));
    let mut badges = Vec::new();

    // 1. Active IVS sequence notice
    if vs_char.is_some() {
        let mut detail = String::from(
            "異体字セレクタ付きシーケンスです。CP932（Shift_JIS）では表現できません。",
        );
        if active_ivs_collection == Some("Moji_Joho") {
            detail.push_str(
                " Moji_Joho コレクションのため、Adobe-Japan1 のみのフォントでは字形切替されない場合があります。",
            );
        }
        badges.push(PitfallBadge {
            code: "ivs_sequence",
            label: match active_ivs_collection {
                Some(col) if !col.is_empty() => format!("IVS シーケンス（{col}）"),
                _ => "IVS シーケンス".to_owned(),
            },
            detail,
            severity: PitfallSeverity::Info,
            link_cp: Some(base_cp),
        });
    }

    // 2. CP932 encodability / vendor extension / non-roundtrip
    let cp932 = cp932_lookup(base_cp);
    if vs_char.is_some() {
        badges.push(PitfallBadge {
            code: "cp932_unsupported",
            label: "CP932 不可".to_owned(),
            detail: "異体字セレクタを含むため CP932（Shift_JIS）では表現できません。".to_owned(),
            severity: PitfallSeverity::Warn,
            link_cp: None,
        });
    } else {
        match cp932.class {
            Cp932Class::Unsupported => badges.push(PitfallBadge {
                code: "cp932_unsupported",
                label: "CP932 不可".to_owned(),
                detail: "CP932（Shift_JIS）に変換できず文字化け・欠落します。".to_owned(),
                severity: PitfallSeverity::Warn,
                link_cp: None,
            }),
            Cp932Class::NonRoundtrip { roundtrip_cp } => {
                let rt_ch = char::from_u32(roundtrip_cp)
                    .map(|c| c.to_string())
                    .unwrap_or_else(|| format!("U+{roundtrip_cp:04X}"));
                badges.push(PitfallBadge {
                    code: "cp932_non_roundtrip",
                    label: format!("CP932 往復不可 → {rt_ch}"),
                    detail: format!(
                        "CP932 へ変換後に戻すと U+{roundtrip_cp:04X}（{rt_ch}）に変化します。"
                    ),
                    severity: PitfallSeverity::Warn,
                    link_cp: Some(roundtrip_cp),
                });
            }
            Cp932Class::NecSpecial | Cp932Class::NecSelectedIbm | Cp932Class::IbmExtended => {
                badges.push(PitfallBadge {
                    code: "cp932_vendor_ext",
                    label: "CP932 機種依存".to_owned(),
                    detail: format!("{} に分類され、非 CP932 環境で文字化けする場合があります。", cp932.label_ja()),
                    severity: PitfallSeverity::Warn,
                    link_cp: None,
                });
            }
            Cp932Class::Ascii | Cp932Class::HalfwidthKana | Cp932Class::JisX0208 => {}
        }
    }

    // 3. Normalization change (NFC / Kangxi radical NFKC)
    if let Some(norm) = normalization_lookup(base_cp) {
        let target_ch = char::from_u32(norm.target_cp)
            .map(|c| c.to_string())
            .unwrap_or_else(|| format!("U+{:04X}", norm.target_cp));
        if norm.kind == "NFC" {
            badges.push(PitfallBadge {
                code: "nfc_change",
                label: format!("NFC で変化 → {target_ch}"),
                detail: format!(
                    "Unicode NFC 正規化で U+{:04X}（{target_ch}）へ変化します。DB・macOS ファイル名・Web フォーム等で別符号に統合される恐れがあります。",
                    norm.target_cp
                ),
                severity: PitfallSeverity::Warn,
                link_cp: Some(norm.target_cp),
            });
        } else {
            badges.push(PitfallBadge {
                code: "nfkc_radical",
                label: format!("部首ブロック文字 → {target_ch}"),
                detail: format!(
                    "康熙部首 / CJK 部首補助ブロックの文字です。NFKC 正規化で通常の漢字 U+{:04X}（{target_ch}）へ変化します。",
                    norm.target_cp
                ),
                severity: PitfallSeverity::Warn,
                link_cp: Some(norm.target_cp),
            });
        }
    }

    // 4. UTF-16 surrogate pair
    if base_cp > 0xFFFF || vs_char.is_some_and(|v| (v as u32) > 0xFFFF) {
        badges.push(PitfallBadge {
            code: "surrogate_pair",
            label: "UTF-16 サロゲートペア".to_owned(),
            detail: "UTF-16 で 2 符号単位以上（JS の .length や旧 DB の VARCHAR 計算で注意が必要）です。"
                .to_owned(),
            severity: PitfallSeverity::Warn,
            link_cp: None,
        });
    }

    // 5. Private Use Area
    if is_pua_codepoint(base_cp) {
        badges.push(PitfallBadge {
            code: "pua",
            label: "私用領域 (PUA)".to_owned(),
            detail: "Unicode 私用領域の符号です。対応フォント以外では表示・意味解釈が一致しません。"
                .to_owned(),
            severity: PitfallSeverity::Warn,
            link_cp: None,
        });
    }

    // 6. JIS90 / JIS2004 glyph difference
    if let Some(jp90) = jp90_lookup(base_cp) {
        badges.push(PitfallBadge {
            code: "jp90_diff",
            label: "JIS90/2004 字形差".to_owned(),
            detail: format!(
                "JIS X 0213:2004 と JIS X 0208:1990（jp90）で例示字形が異なる文字です（区点 {}）。",
                jp90.jis_cell
            ),
            severity: PitfallSeverity::Info,
            link_cp: None,
        });
    }

    // 7. IVS collection coverage badge (AJ1 vs Moji_Joho)
    if !ivs_collections.is_empty() {
        let has_aj1 = ivs_collections.iter().any(|c| c.contains("Adobe-Japan1"));
        let has_mj = ivs_collections.iter().any(|c| c.contains("Moji_Joho"));
        let (label, detail) = match (has_aj1, has_mj) {
            (true, true) => (
                "IVS: AJ1 + Moji_Joho",
                "Adobe-Japan1 と Moji_Joho の双方に IVS 登録があります。",
            ),
            (false, true) => (
                "IVS: Moji_Joho のみ",
                "Moji_Joho のみ登録があります。Adobe-Japan1 のみの環境では字形差が出ないことがあります。",
            ),
            (true, false) => (
                "IVS: AJ1 のみ",
                "Adobe-Japan1 に IVS 登録があります。",
            ),
            (false, false) => (
                "IVS あり",
                "登録 IVS が存在します。",
            ),
        };
        badges.push(PitfallBadge {
            code: "ivs_coverage",
            label: label.to_owned(),
            detail: detail.to_owned(),
            severity: PitfallSeverity::Info,
            link_cp: None,
        });
    }

    badges
}

/// Formats text as JavaScript / UTF-16 `\uXXXX` escape units (e.g. `𠮷` -> `\uD842\uDFB7`).
pub fn format_js_utf16_escape(text: &str) -> String {
    let mut out = String::new();
    for unit in text.encode_utf16() {
        let _ = write!(out, "\\u{unit:04X}");
    }
    out
}

/// Formats text as Rust / ES6 / Unicode `\u{...}` scalar escapes (e.g. `𠮷` -> `\u{20BB7}`).
pub fn format_unicode_brace_escape(text: &str) -> String {
    let mut out = String::new();
    for ch in text.chars() {
        let _ = write!(out, "\\u{{{:X}}}", ch as u32);
    }
    out
}

/// Formats text as CSS escape sequence (e.g. `壹` -> `\58F9`).
pub fn format_css_escape(text: &str) -> String {
    let mut out = String::new();
    for ch in text.chars() {
        let _ = write!(out, "\\{:X}", ch as u32);
    }
    out
}

/// Formats text as uppercase UTF-8 percent-encoding (e.g. `壹` -> `%E5%A3%B9`).
pub fn format_url_percent_utf8(text: &str) -> String {
    let mut out = String::new();
    for &b in text.as_bytes() {
        let _ = write!(out, "%{b:02X}");
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classifies_cp932_characters_accurately() {
        let ichi = cp932_lookup('一' as u32);
        assert_eq!(ichi.class, Cp932Class::JisX0208);
        assert_eq!(ichi.hex_string().as_deref(), Some("88 EA"));

        let circled = cp932_lookup('①' as u32);
        assert_eq!(circled.class, Cp932Class::NecSpecial);
        assert_eq!(circled.hex_string().as_deref(), Some("87 40"));

        let takai = cp932_lookup('髙' as u32);
        assert_eq!(takai.class, Cp932Class::NecSelectedIbm);
        assert_eq!(takai.hex_string().as_deref(), Some("EE E0"));

        let saki = cp932_lookup('﨑' as u32);
        assert_eq!(saki.class, Cp932Class::NecSelectedIbm);
        assert_eq!(saki.hex_string().as_deref(), Some("ED 95"));

        let yoshi = cp932_lookup('𠮷' as u32);
        assert_eq!(yoshi.class, Cp932Class::Unsupported);
        assert_eq!(yoshi.hex_string(), None);

        let wave = cp932_lookup('〜' as u32);
        assert_eq!(
            wave.class,
            Cp932Class::NonRoundtrip {
                roundtrip_cp: '～' as u32
            }
        );
        assert_eq!(wave.hex_string().as_deref(), Some("81 60"));

        assert_eq!(cp932_lookup('A' as u32).class, Cp932Class::Ascii);
        assert_eq!(cp932_lookup('ｱ' as u32).class, Cp932Class::HalfwidthKana);
    }

    #[test]
    fn detects_nfc_and_nfkc_radical_changes() {
        let fuku = normalization_lookup('福' as u32).unwrap();
        assert_eq!(fuku.kind, "NFC");
        assert_eq!(fuku.target_cp, '福' as u32);

        let kami = normalization_lookup('神' as u32).unwrap();
        assert_eq!(kami.kind, "NFC");
        assert_eq!(kami.target_cp, '神' as u32);

        // Unified CJK compatibility ideographs (12 chars including 﨑) do not change under NFC.
        assert_eq!(normalization_lookup('﨑' as u32), None);

        let rad_ichi = normalization_lookup('⼀' as u32).unwrap();
        assert_eq!(rad_ichi.kind, "NFKC");
        assert_eq!(rad_ichi.target_cp, '一' as u32);

        assert_eq!(normalization_lookup('一' as u32), None);
    }

    #[test]
    fn detects_jp90_differences() {
        let katsu = jp90_lookup('葛' as u32).unwrap();
        assert_eq!(katsu.jis_cell, "1-19-75");
        assert_eq!(katsu.jp04_ivs, "U+845B U+E0103");
        assert_eq!(katsu.jp90_ivs, "U+845B U+E0102");

        let tsuji = jp90_lookup('辻' as u32).unwrap();
        assert_eq!(tsuji.jis_cell, "1-36-52");

        assert_eq!(jp90_lookup('一' as u32), None);
    }

    #[test]
    fn builds_pitfall_badges_for_key_cases() {
        let fuku_codes: Vec<_> = analyze_char_pitfalls("福", &[], None)
            .into_iter()
            .map(|b| b.code)
            .collect();
        assert!(fuku_codes.contains(&"cp932_vendor_ext"));
        assert!(fuku_codes.contains(&"nfc_change"));

        let yoshi_codes: Vec<_> = analyze_char_pitfalls("𠮷", &[], None)
            .into_iter()
            .map(|b| b.code)
            .collect();
        assert!(yoshi_codes.contains(&"cp932_unsupported"));
        assert!(yoshi_codes.contains(&"surrogate_pair"));

        let wave_badges = analyze_char_pitfalls("〜", &[], None);
        let nr = wave_badges
            .iter()
            .find(|b| b.code == "cp932_non_roundtrip")
            .unwrap();
        assert_eq!(nr.link_cp, Some('～' as u32));

        let katsu_ivs =
            analyze_char_pitfalls("葛\u{E0100}", &["Adobe-Japan1", "Moji_Joho"], Some("Moji_Joho"));
        let codes: Vec<_> = katsu_ivs.iter().map(|b| b.code).collect();
        assert!(codes.contains(&"ivs_sequence"));
        assert!(codes.contains(&"cp932_unsupported"));
        assert!(codes.contains(&"surrogate_pair"));
        assert!(codes.contains(&"jp90_diff"));
        assert!(codes.contains(&"ivs_coverage"));
        assert!(
            katsu_ivs
                .iter()
                .find(|b| b.code == "ivs_sequence")
                .unwrap()
                .detail
                .contains("Adobe-Japan1")
        );

        let pua_codes: Vec<_> = analyze_char_pitfalls("\u{100000}", &[], None)
            .into_iter()
            .map(|b| b.code)
            .collect();
        assert!(pua_codes.contains(&"pua"));
        assert!(pua_codes.contains(&"surrogate_pair"));
        assert!(pua_codes.contains(&"cp932_unsupported"));

        let rad_codes: Vec<_> = analyze_char_pitfalls("⼀", &[], None)
            .into_iter()
            .map(|b| b.code)
            .collect();
        assert!(rad_codes.contains(&"nfkc_radical"));

        let saki_codes: Vec<_> = analyze_char_pitfalls("﨑", &[], None)
            .into_iter()
            .map(|b| b.code)
            .collect();
        assert!(saki_codes.contains(&"cp932_vendor_ext"));
        assert!(!saki_codes.contains(&"nfc_change"));
    }

    #[test]
    fn formats_developer_escapes() {
        assert_eq!(format_js_utf16_escape("壹"), "\\u58F9");
        assert_eq!(format_js_utf16_escape("𠮷"), "\\uD842\\uDFB7");
        assert_eq!(format_unicode_brace_escape("壹"), "\\u{58F9}");
        assert_eq!(format_unicode_brace_escape("𠮷"), "\\u{20BB7}");
        assert_eq!(format_css_escape("壹"), "\\58F9");
        assert_eq!(format_css_escape("𠮷"), "\\20BB7");
        assert_eq!(format_url_percent_utf8("壹"), "%E5%A3%B9");
        assert_eq!(format_url_percent_utf8("𠮷"), "%F0%A0%AE%B7");
    }

    #[test]
    fn decodes_cp932_words_to_unicode() {
        assert_eq!(cp932_decode_word(0x41), Some('A' as u32));
        assert_eq!(cp932_decode_word(0xA1), Some('｡' as u32));
        assert_eq!(cp932_decode_word(0x88EA), Some('一' as u32));
        assert_eq!(cp932_decode_word(0xEEE0), Some('髙' as u32));
        assert_eq!(cp932_decode_word(0xED95), Some('﨑' as u32));
        assert_eq!(cp932_decode_word(0x8160), Some('～' as u32));
        assert_eq!(cp932_decode_word(0x8100), None);
    }

    #[test]
    fn identifies_invisible_and_nfd_marks() {
        assert_eq!(
            invisible_or_nfd_label('か' as u32, Some(0x3099)),
            Some(("nfd_combining_kana", "NFD 結合濁点 (U+3099)"))
        );
        assert_eq!(
            invisible_or_nfd_label('は' as u32, Some(0x309A)),
            Some(("nfd_combining_kana", "NFD 結合半濁点 (U+309A)"))
        );
        assert_eq!(
            invisible_or_nfd_label(0x200B, None),
            Some(("invisible_char", "ゼロ幅スペース (ZWSP)"))
        );
        assert_eq!(
            invisible_or_nfd_label(0xFEFF, None),
            Some(("invisible_char", "BOM / ZWNBSP"))
        );
        assert_eq!(
            invisible_or_nfd_label(0x00A0, None),
            Some(("invisible_char", "ノーブレークスペース (NBSP)"))
        );
        assert_eq!(
            invisible_or_nfd_label(0x202E, None),
            Some(("invisible_char", "双方向制御文字 (BiDi)"))
        );
        assert_eq!(
            invisible_or_nfd_label(0x0007, None),
            Some(("invisible_char", "制御文字"))
        );
        assert_eq!(
            invisible_or_nfd_label(0x3099, None),
            Some(("nfd_combining_kana", "孤立した結合濁点/半濁点"))
        );
        assert_eq!(
            invisible_or_nfd_label(0xE0100, None),
            Some(("invisible_char", "孤立した異体字セレクタ"))
        );
        // Normal whitespace & ordinary characters should not trigger.
        assert_eq!(invisible_or_nfd_label(0x09, None), None);
        assert_eq!(invisible_or_nfd_label(0x0A, None), None);
        assert_eq!(invisible_or_nfd_label(0x0D, None), None);
        assert_eq!(invisible_or_nfd_label('漢' as u32, None), None);
    }
}

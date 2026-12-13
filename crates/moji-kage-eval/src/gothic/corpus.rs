use std::collections::BTreeSet;

use moji_kage_format::{GlyphStore, expand_glyph};
use skrifa::GlyphId;

use crate::EvalError;
use crate::audit::has_oob;
use crate::corpus::stroke_features;
use crate::raster::rasterize_kage_path;
use crate::ref_font::RefFont;

use super::{GothicCorpus, GothicCorpusEntry, GothicIvsPair};

const GOTHIC_SPECIMENS: &str = "あ い の ら 口 永 国 漢 東 鬱 ｜ ＋ 心 乙 力 \
一 三 十 人 大 木 水 火 日 月 金 土 田 山 川 上 下 左 右 中 辻 葛 骨 直 海 羽 今 \
書 飛 鷹 龍 鳳 風 九 乃 及 久 也 \
カ キ コ サ シ セ ソ タ チ ツ ナ ニ ネ ハ ヒ フ ヘ ホ マ ミ ム メ モ ヤ ユ ヨ ラ リ ル レ ロ ワ ヲ ン \
か き さ た ち つ な は ひ ふ へ ほ ま み む め も や ゆ よ り る れ わ を ん";

/// Resolve a Unicode scalar into the canonical Japanese GlyphWiki glyph name (`-j` preferred).
pub fn resolve_jp_kage_name<S: GlyphStore + ?Sized>(store: &S, ch: char) -> Option<String> {
    let cp = ch as u32;
    let j_name = format!("u{cp:04x}-j");
    if store.get(&j_name).is_some() {
        return Some(j_name);
    }
    let base_name = format!("u{cp:04x}");
    if store.get(&base_name).is_some() {
        return Some(base_name);
    }
    None
}

pub(super) fn is_kana_char(ch: char) -> bool {
    let cp = ch as u32;
    (0x3041..=0x3096).contains(&cp)
        || (0x309B..=0x309F).contains(&cp)
        || (0x30A1..=0x30FA).contains(&cp)
        || (0x30FC..=0x30FF).contains(&cp)
        || (0x31F0..=0x31FF).contains(&cp)
}

fn is_fullwidth_cjk_or_kana(ch: char) -> bool {
    let cp = ch as u32;
    is_kana_char(ch)
        || (0x3400..=0x4DBF).contains(&cp)
        || (0x4E00..=0x9FFF).contains(&cp)
        || (0xF900..=0xFAFF).contains(&cp)
        || (0xFF01..=0xFF60).contains(&cp)
        || (0x20000..=0x323AF).contains(&cp)
}

fn mix64(mut x: u64) -> u64 {
    x = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
    x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    x ^ (x >> 31)
}

struct CorpusEntrySpec<'a> {
    gid: GlyphId,
    kage_name: String,
    ref_name: String,
    stratum: &'a str,
    split: &'a str,
    label: String,
    is_kana: bool,
}

fn build_corpus_entry<S: GlyphStore>(
    store: &S,
    ref_font: &RefFont,
    spec: CorpusEntrySpec<'_>,
) -> Result<Option<GothicCorpusEntry>, EvalError> {
    let exp = expand_glyph(store, &spec.kage_name, 12);
    if exp.strokes.is_empty() || !exp.missing_refs.is_empty() {
        return Ok(None);
    }
    let ref_path = ref_font.extract_kage_outline(spec.gid)?;
    if ref_path.elements().is_empty() {
        return Ok(None);
    }
    let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
    let ref_128 = rasterize_kage_path(&ref_path, 128);
    let ref_24 = rasterize_kage_path(&ref_path, 24);
    let stroke_count = exp.strokes.len();

    Ok(Some(GothicCorpusEntry {
        id: spec.kage_name,
        ref_name: spec.ref_name,
        stratum: spec.stratum.to_string(),
        split: spec.split.to_string(),
        label: spec.label,
        strokes: exp.strokes,
        stroke_count,
        is_kana: spec.is_kana,
        has_quad,
        has_bend_otsu,
        has_cubic,
        has_vert_sweep,
        ref_128,
        ref_24,
    }))
}

/// Build a stratified Gothic evaluation corpus (`specimens` + disjoint `tuning` and `holdout` sets).
pub fn build_gothic_corpus<S: GlyphStore + Sync>(
    store: &S,
    ref_font: &RefFont,
    tuning_n: usize,
    holdout_n: usize,
) -> Result<GothicCorpus, EvalError> {
    let rev_post = ref_font.reverse_post_names();
    let mut entries = Vec::new();
    let mut seen_ids = BTreeSet::new();

    // 1. Fixed diagnostic and visual inspection specimens
    for token in GOTHIC_SPECIMENS.split_whitespace() {
        let Some(ch) = token.chars().next() else {
            continue;
        };
        let Some(kage_name) = resolve_jp_kage_name(store, ch) else {
            continue;
        };
        if !seen_ids.insert(kage_name.clone()) {
            continue;
        }
        let Some(gid) = ref_font.glyph_id_by_char(ch) else {
            continue;
        };
        let ref_name = rev_post
            .get(&gid)
            .cloned()
            .unwrap_or_else(|| format!("U+{:04X}", ch as u32));
        if let Some(entry) = build_corpus_entry(
            store,
            ref_font,
            CorpusEntrySpec {
                gid,
                kage_name,
                ref_name,
                stratum: "specimen",
                split: "specimen",
                label: ch.to_string(),
                is_kana: is_kana_char(ch),
            },
        )? {
            entries.push(entry);
        }
    }

    // 2. Stratified sampling from NotoSansCJKjp codepoints (preferring fullwidth Kana/Kanji/Symbols)
    let mut mappings: Vec<(char, GlyphId)> = ref_font.codepoint_mappings().collect();
    mappings.sort_by_key(|(ch, _)| *ch as u32);

    let fullwidth_candidates: Vec<(char, GlyphId)> = mappings
        .iter()
        .copied()
        .filter(|(ch, _)| is_fullwidth_cjk_or_kana(*ch))
        .collect();
    let pool = if fullwidth_candidates.len() >= 50 {
        fullwidth_candidates
    } else {
        mappings
    };

    #[derive(Clone)]
    struct Candidate {
        hash: u64,
        ch: char,
        gid: GlyphId,
        kage_name: String,
        ref_name: String,
        stratum: &'static str,
        is_kana: bool,
    }

    let mut buckets: [Vec<Candidate>; 6] = Default::default();
    let mut seen_cand_ids = seen_ids.clone();

    for (ch, gid) in pool {
        if ch.is_control() || ch.is_whitespace() {
            continue;
        }
        let Some(kage_name) = resolve_jp_kage_name(store, ch) else {
            continue;
        };
        if !seen_cand_ids.insert(kage_name.clone()) {
            continue;
        }
        let exp = expand_glyph(store, &kage_name, 12);
        if exp.strokes.is_empty() || !exp.missing_refs.is_empty() || has_oob(&exp.strokes) {
            continue;
        }
        let (has_quad, has_bend_otsu, has_cubic, has_vert_sweep) = stroke_features(&exp.strokes);
        let is_kana = is_kana_char(ch);
        let bucket_idx = if is_kana {
            0
        } else if has_cubic || has_bend_otsu {
            1
        } else if has_quad || has_vert_sweep {
            2
        } else if exp.strokes.len() <= 5 {
            3
        } else if exp.strokes.len() <= 12 {
            4
        } else {
            5
        };
        let stratum = match bucket_idx {
            0 => "kana",
            1 => "cubic_bend",
            2 => "quad_sweep",
            3 => "low",
            4 => "mid",
            _ => "high",
        };
        let ref_name = rev_post
            .get(&gid)
            .cloned()
            .unwrap_or_else(|| format!("U+{:04X}", ch as u32));
        buckets[bucket_idx].push(Candidate {
            hash: mix64(ch as u64 ^ 0xA5A5_5A5A_1234_5678),
            ch,
            gid,
            kage_name,
            ref_name,
            stratum,
            is_kana,
        });
    }

    for bucket in &mut buckets {
        bucket.sort_by_key(|c| (c.hash, c.ch as u32));
    }

    let total_needed = tuning_n + holdout_n;
    let weights = [18usize, 18, 18, 15, 16, 15];
    let mut bucket_quotas = [0usize; 6];
    let mut assigned = 0usize;
    for i in 0..6 {
        let q = (total_needed * weights[i]) / 100;
        bucket_quotas[i] = q;
        assigned += q;
    }
    let mut wi = 0usize;
    while assigned < total_needed {
        bucket_quotas[wi % 6] += 1;
        assigned += 1;
        wi += 1;
    }

    let mut chosen: [Vec<Candidate>; 6] = Default::default();
    let mut leftovers = Vec::new();
    let mut selected_total = 0usize;

    for i in 0..6 {
        let take = bucket_quotas[i].min(buckets[i].len());
        chosen[i].extend(buckets[i].iter().take(take).cloned());
        selected_total += take;
        if buckets[i].len() > take {
            leftovers.extend(buckets[i].iter().skip(take).cloned());
        }
    }
    leftovers.sort_by_key(|c| (c.hash, c.ch as u32));

    let mut tuning_cands = Vec::with_capacity(tuning_n);
    let mut holdout_cands = Vec::with_capacity(holdout_n);
    let mut toggle = true;
    for group in chosen {
        for cand in group {
            if toggle && tuning_cands.len() < tuning_n {
                tuning_cands.push(cand);
            } else if holdout_cands.len() < holdout_n {
                holdout_cands.push(cand);
            } else if tuning_cands.len() < tuning_n {
                tuning_cands.push(cand);
            }
            toggle = !toggle;
        }
    }

    for cand in leftovers {
        if selected_total >= total_needed
            && tuning_cands.len() >= tuning_n
            && holdout_cands.len() >= holdout_n
        {
            break;
        }
        if tuning_cands.len() < tuning_n
            && (holdout_cands.len() >= holdout_n || tuning_cands.len() <= holdout_cands.len())
        {
            tuning_cands.push(cand);
        } else if holdout_cands.len() < holdout_n {
            holdout_cands.push(cand);
        }
        selected_total += 1;
    }

    for (split_name, cands) in [("tuning", tuning_cands), ("holdout", holdout_cands)] {
        for cand in cands {
            if let Some(entry) = build_corpus_entry(
                store,
                ref_font,
                CorpusEntrySpec {
                    gid: cand.gid,
                    kage_name: cand.kage_name,
                    ref_name: cand.ref_name,
                    stratum: cand.stratum,
                    split: split_name,
                    label: cand.ch.to_string(),
                    is_kana: cand.is_kana,
                },
            )? {
                entries.push(entry);
            }
        }
    }

    // 3. IVS discrimination pairs present in both the reference font and GlyphWiki
    let mut ivs_pairs = Vec::new();
    let mut ivs_bases: Vec<(char, Vec<(char, GlyphId)>)> = ref_font
        .ivs_entries()
        .iter()
        .map(|(&ch, v)| (ch, v.clone()))
        .collect();
    ivs_bases.sort_by_key(|(ch, _)| *ch as u32);

    for (base, variants) in ivs_bases {
        if ivs_pairs.len() >= 40 {
            break;
        }
        if variants.len() < 2 {
            continue;
        }
        let mut resolved_variants = Vec::new();
        for (vs, gid) in variants {
            let kname = format!("u{:04x}-u{:04x}", base as u32, vs as u32);
            if store.get(&kname).is_none() {
                continue;
            }
            let exp = expand_glyph(store, &kname, 12);
            if exp.strokes.is_empty() || !exp.missing_refs.is_empty() {
                continue;
            }
            let ref_path = ref_font.extract_kage_outline(gid)?;
            if ref_path.elements().is_empty() {
                continue;
            }
            resolved_variants.push((kname, exp.strokes, rasterize_kage_path(&ref_path, 128)));
            if resolved_variants.len() == 2 {
                break;
            }
        }
        if resolved_variants.len() == 2 {
            let (glyph_b, strokes_b, ref_b_128) = resolved_variants.pop().unwrap();
            let (glyph_a, strokes_a, ref_a_128) = resolved_variants.pop().unwrap();
            if glyph_a != glyph_b {
                ivs_pairs.push(GothicIvsPair {
                    base_char: base.to_string(),
                    glyph_a,
                    glyph_b,
                    strokes_a,
                    strokes_b,
                    ref_a_128,
                    ref_b_128,
                });
            }
        }
    }

    Ok(GothicCorpus { entries, ivs_pairs })
}

use std::collections::{HashMap, HashSet};

use crate::FontBuildError;

struct ParsedTable {
    tag: [u8; 4],
    checksum: u32,
    blob_id: usize,
    length: u32,
}

struct ParsedFace {
    sfnt_version: [u8; 4],
    tables: Vec<ParsedTable>,
}

#[inline]
fn sfnt_table_checksum(data: &[u8]) -> u32 {
    let mut sum = 0u32;
    let (chunks, rem) = data.as_chunks::<4>();
    for &c in chunks {
        sum = sum.wrapping_add(u32::from_be_bytes(c));
    }
    if !rem.is_empty() {
        let mut tail = [0u8; 4];
        tail[..rem.len()].copy_from_slice(rem);
        sum = sum.wrapping_add(u32::from_be_bytes(tail));
    }
    sum
}

#[inline]
fn padded_len_4(len: usize) -> usize {
    (len + 3) & !3
}

#[inline]
fn dir_search_params(num_tables: u16) -> (u16, u16, u16) {
    let entry_pow2 = 1u16 << (15 - num_tables.leading_zeros());
    let search_range = entry_pow2 * 16;
    let entry_selector = entry_pow2.trailing_zeros() as u16;
    let range_shift = num_tables * 16 - search_range;
    (search_range, entry_selector, range_shift)
}

/// Pack one or more compiled SFNT fonts (`.otf` or `.ttf`) into an OpenType Font Collection
/// (`.otc` / `.ttc`, `TTCHeader` v1.0), deduplicating bit-identical tables across faces.
pub fn build_sfnt_collection(fonts: &[&[u8]]) -> Result<Vec<u8>, FontBuildError> {
    if fonts.is_empty() {
        return Err(FontBuildError::Build(
            "SFNT collection requires at least one input font".into(),
        ));
    }
    let num_fonts_u32 = u32::try_from(fonts.len())
        .map_err(|_| FontBuildError::Build("too many fonts for SFNT collection".into()))?;

    let mut table_pool: HashMap<([u8; 4], Vec<u8>), usize> = HashMap::new();
    let mut unique_tables: Vec<(Vec<u8>, u32)> = Vec::new();
    let mut faces: Vec<ParsedFace> = Vec::with_capacity(fonts.len());

    for (face_idx, &font) in fonts.iter().enumerate() {
        if font.len() < 12 {
            return Err(FontBuildError::Build(format!(
                "face {face_idx}: truncated SFNT header ({} bytes)",
                font.len()
            )));
        }
        let sfnt_version: [u8; 4] = font[0..4].try_into().unwrap();
        if &sfnt_version == b"ttcf" {
            return Err(FontBuildError::Build(format!(
                "face {face_idx}: nested TTC/OTC collections are not supported"
            )));
        }
        if sfnt_version != [0x00, 0x01, 0x00, 0x00]
            && &sfnt_version != b"true"
            && &sfnt_version != b"OTTO"
        {
            return Err(FontBuildError::Build(format!(
                "face {face_idx}: unsupported SFNT version tag {:?}",
                sfnt_version
            )));
        }

        let num_tables = u16::from_be_bytes([font[4], font[5]]) as usize;
        if num_tables == 0 {
            return Err(FontBuildError::Build(format!(
                "face {face_idx}: SFNT font has zero tables"
            )));
        }
        let dir_end = 12 + num_tables * 16;
        if font.len() < dir_end {
            return Err(FontBuildError::Build(format!(
                "face {face_idx}: truncated SFNT table directory"
            )));
        }

        let mut seen_tags: HashSet<[u8; 4]> = HashSet::with_capacity(num_tables);
        let mut raw_records = Vec::with_capacity(num_tables);
        for rec_idx in 0..num_tables {
            let base = 12 + rec_idx * 16;
            let tag: [u8; 4] = font[base..base + 4].try_into().unwrap();
            if !seen_tags.insert(tag) {
                return Err(FontBuildError::Build(format!(
                    "face {face_idx}: duplicate SFNT table tag {:?}",
                    String::from_utf8_lossy(&tag)
                )));
            }
            let offset = u32::from_be_bytes(font[base + 8..base + 12].try_into().unwrap()) as usize;
            let length = u32::from_be_bytes(font[base + 12..base + 16].try_into().unwrap()) as usize;
            let end = offset.checked_add(length).ok_or_else(|| {
                FontBuildError::Build(format!("face {face_idx}: table offset overflow"))
            })?;
            if end > font.len() {
                return Err(FontBuildError::Build(format!(
                    "face {face_idx}: table {:?} exceeds font bounds ({end} > {})",
                    String::from_utf8_lossy(&tag),
                    font.len()
                )));
            }

            let mut data = font[offset..end].to_vec();
            if &tag == b"head" && data.len() >= 12 {
                // Clear standalone checkSumAdjustment when sharing/repacking into a collection.
                data[8..12].fill(0);
            }
            let checksum = sfnt_table_checksum(&data);
            let length_u32 = u32::try_from(data.len()).map_err(|_| {
                FontBuildError::Build(format!("face {face_idx}: table length overflow"))
            })?;

            let blob_id = if let Some(&id) = table_pool.get(&(tag, data.clone())) {
                id
            } else {
                let id = unique_tables.len();
                table_pool.insert((tag, data.clone()), id);
                unique_tables.push((data, checksum));
                id
            };

            raw_records.push(ParsedTable {
                tag,
                checksum,
                blob_id,
                length: length_u32,
            });
        }

        raw_records.sort_by_key(|t| t.tag);
        faces.push(ParsedFace {
            sfnt_version,
            tables: raw_records,
        });
    }

    let ttc_header_len = 12usize + faces.len() * 4;
    let mut face_dir_offsets = Vec::with_capacity(faces.len());
    let mut cursor = ttc_header_len;
    for face in &faces {
        let dir_off = u32::try_from(cursor).map_err(|_| {
            FontBuildError::Build("SFNT collection exceeds 4 GiB offset limit".into())
        })?;
        face_dir_offsets.push(dir_off);
        cursor += 12 + face.tables.len() * 16;
    }

    let mut blob_offsets = Vec::with_capacity(unique_tables.len());
    for (data, _) in &unique_tables {
        let off = u32::try_from(cursor).map_err(|_| {
            FontBuildError::Build("SFNT collection exceeds 4 GiB offset limit".into())
        })?;
        blob_offsets.push(off);
        cursor = cursor
            .checked_add(padded_len_4(data.len()))
            .ok_or_else(|| FontBuildError::Build("SFNT collection size overflow".into()))?;
    }

    let mut out = Vec::with_capacity(cursor);
    out.extend_from_slice(b"ttcf");
    out.extend_from_slice(&1u16.to_be_bytes()); // majorVersion = 1
    out.extend_from_slice(&0u16.to_be_bytes()); // minorVersion = 0
    out.extend_from_slice(&num_fonts_u32.to_be_bytes());
    for dir_off in face_dir_offsets {
        out.extend_from_slice(&dir_off.to_be_bytes());
    }

    for face in &faces {
        let num_tables = face.tables.len() as u16;
        let (search_range, entry_selector, range_shift) = dir_search_params(num_tables);
        out.extend_from_slice(&face.sfnt_version);
        out.extend_from_slice(&num_tables.to_be_bytes());
        out.extend_from_slice(&search_range.to_be_bytes());
        out.extend_from_slice(&entry_selector.to_be_bytes());
        out.extend_from_slice(&range_shift.to_be_bytes());
        for rec in &face.tables {
            out.extend_from_slice(&rec.tag);
            out.extend_from_slice(&rec.checksum.to_be_bytes());
            out.extend_from_slice(&blob_offsets[rec.blob_id].to_be_bytes());
            out.extend_from_slice(&rec.length.to_be_bytes());
        }
    }

    for (data, _) in &unique_tables {
        out.extend_from_slice(data);
        let pad = padded_len_4(data.len()) - data.len();
        out.resize(out.len() + pad, 0);
    }

    debug_assert_eq!(out.len(), cursor);
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{FontBuildOptions, FontMetrics, GlyphEntry, build_otf};
    use kurbo::{Rect, Shape};

    fn sample_entries(ch: char, name: &str, upem: u16) -> Vec<GlyphEntry> {
        let rect = Rect::new(100.0, 100.0, 700.0, 700.0).into_path(0.1);
        vec![GlyphEntry {
            name: name.to_string(),
            path: rect,
            codepoints: vec![ch],
            advance_width: Some(upem),
            advance_height: Some(upem),
            has_overlaps: None,
        }]
    }

    #[test]
    fn rejects_empty_invalid_and_nested_collections() {
        assert!(build_sfnt_collection(&[]).is_err());
        assert!(build_sfnt_collection(&[b"bad!"]).is_err());

        let f1 = build_otf(
            &sample_entries('一', "u4e00", 1000),
            &[],
            &FontBuildOptions {
                metrics: FontMetrics::cff_default(),
                ..Default::default()
            },
        )
        .unwrap();
        let otc = build_sfnt_collection(&[f1.as_slice()]).unwrap();
        assert!(build_sfnt_collection(&[otc.as_slice()]).is_err());
    }

    #[cfg(feature = "verify")]
    #[test]
    fn packs_otc_and_ttc_with_shared_table_dedup_and_read_fonts_roundtrip() {
        use crate::build_ttf;
        let mut otf_opts = FontBuildOptions {
            metrics: FontMetrics::cff_default(),
            family_name: "BunsenMincho".into(),
            ..Default::default()
        };
        let otf0 = build_otf(&sample_entries('一', "u4e00", 1000), &[], &otf_opts).unwrap();
        otf_opts.family_name = "BunsenMinchoGJ".into();
        let otf1 = build_otf(&sample_entries('丁', "u4e01", 1000), &[], &otf_opts).unwrap();

        let otc = build_sfnt_collection(&[otf0.as_slice(), otf1.as_slice()]).unwrap();
        assert!(otc.starts_with(b"ttcf"));
        // Deduplicating shared tables (e.g. post, vhea, identical tables) shrinks vs sum
        assert!(otc.len() < otf0.len() + otf1.len());

        let col = read_fonts::CollectionRef::new(&otc).unwrap();
        assert_eq!(col.len(), 2);
        let rf0 = col.get(0).unwrap();
        let rf1 = col.get(1).unwrap();
        assert!(read_fonts::TableProvider::cff(&rf0).is_ok());
        assert!(read_fonts::TableProvider::cff(&rf1).is_ok());

        let ttf_opts = FontBuildOptions::default();
        let ttf0 = build_ttf(&sample_entries('一', "u4e00", 2048), &[], &ttf_opts).unwrap();
        let ttf1 = build_ttf(&sample_entries('丁', "u4e01", 2048), &[], &ttf_opts).unwrap();
        let ttc = build_sfnt_collection(&[ttf0.as_slice(), ttf1.as_slice()]).unwrap();
        assert!(ttc.len() < ttf0.len() + ttf1.len());
        let tcol = read_fonts::CollectionRef::new(&ttc).unwrap();
        assert_eq!(tcol.len(), 2);
        assert!(read_fonts::TableProvider::glyf(&tcol.get(0).unwrap()).is_ok());
        assert!(read_fonts::TableProvider::glyf(&tcol.get(1).unwrap()).is_ok());
    }
}

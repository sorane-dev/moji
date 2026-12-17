//! Zero-dependency W3C WOFF 2.0 SFNT container encoder & decoder.
//!
//! Produces spec-compliant WOFF2 archives (`wOF2` header, Table 1 known-tag directory with
//! `UIntBase128` lengths, `totalSfntSize`, `glyf`/`loca` null-transform version `3`, and `0`
//! transform for all other tables including `CFF ` and `CFF2`) parameterized over a caller
//! Brotli compressor / decompressor closure so `moji-kage-font` stays dependency-free and
//! WASM-compatible.

use crate::FontBuildError;

/// W3C WOFF 2.0 Table 1 known SFNT table tags (indices `0..=62`; `63` escapes to 4 literal bytes).
pub const KNOWN_TABLE_TAGS: [[u8; 4]; 63] = [
    *b"cmap", *b"head", *b"hhea", *b"hmtx", *b"maxp", *b"name", *b"OS/2", *b"post", *b"cvt ",
    *b"fpgm", *b"glyf", *b"loca", *b"prep", *b"CFF ", *b"VORG", *b"EBDT", *b"EBLC", *b"gasp",
    *b"hdmx", *b"kern", *b"LTSH", *b"PCLT", *b"VDMX", *b"vhea", *b"vmtx", *b"BASE", *b"GDEF",
    *b"GPOS", *b"GSUB", *b"EBSC", *b"JSTF", *b"MATH", *b"CBDT", *b"CBLC", *b"COLR", *b"CPAL",
    *b"SVG ", *b"sbix", *b"acnt", *b"avar", *b"bdat", *b"bloc", *b"bsln", *b"cvar", *b"fdsc",
    *b"feat", *b"fmtx", *b"fvar", *b"gvar", *b"hsty", *b"just", *b"lcar", *b"mort", *b"morx",
    *b"opbd", *b"prop", *b"trak", *b"Zapf", *b"Silf", *b"Glat", *b"Gloc", *b"Feat", *b"Sill",
];

/// Encode a `u32` using WOFF 2.0 `UIntBase128` variable-length encoding (1..=5 bytes, big-endian).
pub fn encode_uint_base128(mut v: u32, out: &mut Vec<u8>) {
    let mut buf = [0u8; 5];
    let mut len = 0usize;
    loop {
        buf[len] = (v & 0x7F) as u8;
        len += 1;
        v >>= 7;
        if v == 0 {
            break;
        }
    }
    for i in (0..len).rev() {
        let byte = if i > 0 { buf[i] | 0x80 } else { buf[i] };
        out.push(byte);
    }
}

/// Decode a WOFF 2.0 `UIntBase128` integer, rejecting leading-zero `0x80` bytes and `u32` overflow.
pub fn decode_uint_base128(data: &[u8], pos: &mut usize) -> Result<u32, FontBuildError> {
    let mut accum = 0u32;
    for i in 0..5 {
        let byte = *data
            .get(*pos)
            .ok_or_else(|| FontBuildError::Build("truncated WOFF2 UIntBase128".into()))?;
        *pos += 1;
        if i == 0 && byte == 0x80 {
            return Err(FontBuildError::Build(
                "invalid WOFF2 UIntBase128 leading zero".into(),
            ));
        }
        if accum & 0xFE00_0000 != 0 {
            return Err(FontBuildError::Build(
                "WOFF2 UIntBase128 overflow exceeds u32".into(),
            ));
        }
        accum = (accum << 7) | u32::from(byte & 0x7F);
        if (byte & 0x80) == 0 {
            return Ok(accum);
        }
    }
    Err(FontBuildError::Build(
        "WOFF2 UIntBase128 exceeded 5 bytes".into(),
    ))
}

#[inline]
fn sfnt_checksum(bytes: &[u8]) -> u32 {
    let mut sum = 0u32;
    let (chunks, rem) = bytes.as_chunks::<4>();
    for &c in chunks {
        sum = sum.wrapping_add(u32::from_be_bytes(c));
    }
    if !rem.is_empty() {
        let mut last = [0u8; 4];
        last[..rem.len()].copy_from_slice(rem);
        sum = sum.wrapping_add(u32::from_be_bytes(last));
    }
    sum
}

#[inline]
fn align4(len: usize) -> Result<usize, FontBuildError> {
    len.checked_add(3)
        .map(|v| v & !3)
        .ok_or_else(|| FontBuildError::Build("SFNT table length overflow".into()))
}

/// Package a single-face OpenType/TrueType SFNT binary (`OTTO`, `0x00010000`, `true`) into a W3C
/// WOFF 2.0 archive using caller-supplied Brotli compression (`BROTLI_MODE_FONT`).
pub fn pack_woff2_with_compressor<F>(
    sfnt_bytes: &[u8],
    compress: F,
) -> Result<Vec<u8>, FontBuildError>
where
    F: FnOnce(&[u8]) -> Result<Vec<u8>, FontBuildError>,
{
    if sfnt_bytes.len() < 12 {
        return Err(FontBuildError::Build("SFNT input shorter than 12-byte header".into()));
    }
    let flavor: [u8; 4] = sfnt_bytes[0..4].try_into().unwrap();
    if &flavor == b"ttcf" {
        return Err(FontBuildError::Build(
            "WOFF2 does not support OpenType/TrueType collections (.otc/.ttc); pack individual .otf/.ttf volumes instead"
                .into(),
        ));
    }
    if flavor != [0x00, 0x01, 0x00, 0x00] && &flavor != b"OTTO" && &flavor != b"true" {
        return Err(FontBuildError::Build(format!(
            "unsupported SFNT flavor {:?} for WOFF2",
            flavor
        )));
    }

    let num_tables = usize::from(u16::from_be_bytes([sfnt_bytes[4], sfnt_bytes[5]]));
    if num_tables == 0 {
        return Err(FontBuildError::Build("SFNT contains zero tables".into()));
    }
    let dir_end = 12usize
        .checked_add(num_tables * 16)
        .ok_or_else(|| FontBuildError::Build("SFNT table count overflow".into()))?;
    if dir_end > sfnt_bytes.len() {
        return Err(FontBuildError::Build(
            "SFNT truncated before end of table directory".into(),
        ));
    }

    let mut tables: Vec<([u8; 4], &[u8])> = Vec::with_capacity(num_tables);
    for i in 0..num_tables {
        let rec = &sfnt_bytes[12 + i * 16..12 + (i + 1) * 16];
        let tag: [u8; 4] = rec[0..4].try_into().unwrap();
        let offset = u32::from_be_bytes([rec[8], rec[9], rec[10], rec[11]]) as usize;
        let length = u32::from_be_bytes([rec[12], rec[13], rec[14], rec[15]]) as usize;
        let end = offset
            .checked_add(length)
            .ok_or_else(|| FontBuildError::Build("SFNT table offset overflow".into()))?;
        if end > sfnt_bytes.len() {
            return Err(FontBuildError::Build(format!(
                "SFNT table {:?} out of bounds ({end} > {})",
                std::str::from_utf8(&tag).unwrap_or("????"),
                sfnt_bytes.len()
            )));
        }
        tables.push((tag, &sfnt_bytes[offset..end]));
    }
    tables.sort_unstable_by_key(|a| a.0);
    for w in tables.windows(2) {
        if w[0].0 == w[1].0 {
            return Err(FontBuildError::Build(format!(
                "duplicate SFNT table tag {:?}",
                std::str::from_utf8(&w[0].0).unwrap_or("????")
            )));
        }
    }

    let (major_version, minor_version) = tables
        .iter()
        .find(|(tag, _)| tag == b"head")
        .and_then(|(_, data)| {
            (data.len() >= 8).then(|| {
                (
                    u16::from_be_bytes([data[4], data[5]]),
                    u16::from_be_bytes([data[6], data[7]]),
                )
            })
        })
        .unwrap_or((0, 0));

    let mut table_dir = Vec::with_capacity(num_tables * 8);
    let mut raw_len_sum = 0usize;
    let mut total_sfnt_size = dir_end;

    for &(tag, data) in &tables {
        // WOFF2 null transform: version 3 (0b11 << 6) for `glyf`/`loca`, version 0 (0b00) for others.
        let transform_version: u8 = if &tag == b"glyf" || &tag == b"loca" {
            3
        } else {
            0
        };
        let known_idx = KNOWN_TABLE_TAGS
            .iter()
            .position(|k| *k == tag)
            .unwrap_or(63) as u8;
        table_dir.push((transform_version << 6) | known_idx);
        if known_idx == 63 {
            table_dir.extend_from_slice(&tag);
        }
        let len_u32 = u32::try_from(data.len())
            .map_err(|_| FontBuildError::Build("SFNT table exceeds u32 length".into()))?;
        encode_uint_base128(len_u32, &mut table_dir);

        raw_len_sum = raw_len_sum
            .checked_add(data.len())
            .ok_or_else(|| FontBuildError::Build("WOFF2 uncompressed stream overflow".into()))?;
        total_sfnt_size = total_sfnt_size
            .checked_add(align4(data.len())?)
            .ok_or_else(|| FontBuildError::Build("WOFF2 totalSfntSize overflow".into()))?;
    }

    let total_sfnt_u32 = u32::try_from(total_sfnt_size)
        .map_err(|_| FontBuildError::Build("totalSfntSize exceeds u32".into()))?;

    let mut raw_stream = Vec::with_capacity(raw_len_sum);
    for (_, data) in &tables {
        raw_stream.extend_from_slice(data);
    }

    let compressed = compress(&raw_stream)?;
    drop(raw_stream);

    let comp_len_u32 = u32::try_from(compressed.len())
        .map_err(|_| FontBuildError::Build("WOFF2 compressed stream exceeds u32".into()))?;
    let unpadded_len = 48usize
        .checked_add(table_dir.len())
        .and_then(|v| v.checked_add(compressed.len()))
        .ok_or_else(|| FontBuildError::Build("WOFF2 output size overflow".into()))?;
    let padded_len = align4(unpadded_len)?;
    let pad_len = padded_len - unpadded_len;
    let total_len_u32 = u32::try_from(padded_len)
        .map_err(|_| FontBuildError::Build("WOFF2 file length exceeds u32".into()))?;

    let mut out = Vec::with_capacity(padded_len);
    out.extend_from_slice(b"wOF2");
    out.extend_from_slice(&flavor);
    out.extend_from_slice(&total_len_u32.to_be_bytes());
    out.extend_from_slice(&(num_tables as u16).to_be_bytes());
    out.extend_from_slice(&0u16.to_be_bytes()); // reserved
    out.extend_from_slice(&total_sfnt_u32.to_be_bytes());
    out.extend_from_slice(&comp_len_u32.to_be_bytes());
    out.extend_from_slice(&major_version.to_be_bytes());
    out.extend_from_slice(&minor_version.to_be_bytes());
    out.extend_from_slice(&[0u8; 20]); // metaOffset, metaLength, metaOrigLength, privOffset, privLength
    out.extend_from_slice(&table_dir);
    out.extend_from_slice(&compressed);
    out.resize(out.len() + pad_len, 0);
    Ok(out)
}

/// Unpack a W3C WOFF 2.0 archive using null-transformed table payloads back into a canonical
/// OpenType/TrueType SFNT binary with recalculated table checksums and `head.checkSumAdjustment`.
pub fn unpack_woff2_with_decompressor<F>(
    woff2_bytes: &[u8],
    decompress: F,
) -> Result<Vec<u8>, FontBuildError>
where
    F: FnOnce(&[u8], usize) -> Result<Vec<u8>, FontBuildError>,
{
    if woff2_bytes.len() < 48 {
        return Err(FontBuildError::Build("WOFF2 input shorter than 48-byte header".into()));
    }
    if &woff2_bytes[0..4] != b"wOF2" {
        return Err(FontBuildError::Build("invalid WOFF2 signature (expected 'wOF2')".into()));
    }
    let flavor: [u8; 4] = woff2_bytes[4..8].try_into().unwrap();
    let declared_len = u32::from_be_bytes(woff2_bytes[8..12].try_into().unwrap()) as usize;
    if declared_len != woff2_bytes.len() {
        return Err(FontBuildError::Build(format!(
            "WOFF2 header length {declared_len} does not match input bytes {}",
            woff2_bytes.len()
        )));
    }
    let num_tables = usize::from(u16::from_be_bytes([woff2_bytes[12], woff2_bytes[13]]));
    if num_tables == 0 {
        return Err(FontBuildError::Build("WOFF2 contains zero tables".into()));
    }
    let reserved = u16::from_be_bytes([woff2_bytes[14], woff2_bytes[15]]);
    if reserved != 0 {
        return Err(FontBuildError::Build("WOFF2 reserved header field must be 0".into()));
    }
    let total_sfnt_size = u32::from_be_bytes(woff2_bytes[16..20].try_into().unwrap()) as usize;
    let total_compressed_size =
        u32::from_be_bytes(woff2_bytes[20..24].try_into().unwrap()) as usize;

    let mut pos = 48usize;
    let mut entries: Vec<([u8; 4], usize)> = Vec::with_capacity(num_tables);
    let mut expected_raw_len = 0usize;
    let mut computed_sfnt_size = 12usize + num_tables * 16;

    for _ in 0..num_tables {
        let flags = *woff2_bytes
            .get(pos)
            .ok_or_else(|| FontBuildError::Build("truncated WOFF2 table directory".into()))?;
        pos += 1;
        let known_idx = usize::from(flags & 0x3F);
        let ver = flags >> 6;
        let tag = if known_idx == 63 {
            let slice = woff2_bytes
                .get(pos..pos + 4)
                .ok_or_else(|| FontBuildError::Build("truncated WOFF2 custom table tag".into()))?;
            pos += 4;
            slice.try_into().unwrap()
        } else {
            KNOWN_TABLE_TAGS[known_idx]
        };

        let is_glyf_or_loca = &tag == b"glyf" || &tag == b"loca";
        if (is_glyf_or_loca && ver != 3) || (!is_glyf_or_loca && ver != 0) {
            return Err(FontBuildError::Build(format!(
                "unsupported WOFF2 transform version {ver} on table {:?}",
                std::str::from_utf8(&tag).unwrap_or("????")
            )));
        }

        let orig_len = decode_uint_base128(woff2_bytes, &mut pos)? as usize;
        expected_raw_len = expected_raw_len
            .checked_add(orig_len)
            .ok_or_else(|| FontBuildError::Build("WOFF2 raw stream length overflow".into()))?;
        computed_sfnt_size = computed_sfnt_size
            .checked_add(align4(orig_len)?)
            .ok_or_else(|| FontBuildError::Build("WOFF2 SFNT length overflow".into()))?;
        entries.push((tag, orig_len));
    }

    if computed_sfnt_size != total_sfnt_size {
        return Err(FontBuildError::Build(format!(
            "WOFF2 totalSfntSize mismatch (header={total_sfnt_size}, computed={computed_sfnt_size})"
        )));
    }

    let comp_end = pos
        .checked_add(total_compressed_size)
        .ok_or_else(|| FontBuildError::Build("WOFF2 compressed stream overflow".into()))?;
    if comp_end > woff2_bytes.len() {
        return Err(FontBuildError::Build(
            "WOFF2 compressed stream extends past EOF".into(),
        ));
    }
    if woff2_bytes.len() - comp_end >= 4 || woff2_bytes[comp_end..].iter().any(|&b| b != 0) {
        return Err(FontBuildError::Build(
            "unexpected trailing metadata or non-zero padding after WOFF2 stream".into(),
        ));
    }

    let raw_stream = decompress(&woff2_bytes[pos..comp_end], expected_raw_len)?;
    if raw_stream.len() != expected_raw_len {
        return Err(FontBuildError::Build(format!(
            "WOFF2 decompressed length {} != expected {expected_raw_len}",
            raw_stream.len()
        )));
    }

    let mut slices: Vec<([u8; 4], &[u8])> = Vec::with_capacity(num_tables);
    let mut rpos = 0usize;
    for (tag, len) in entries {
        slices.push((tag, &raw_stream[rpos..rpos + len]));
        rpos += len;
    }
    slices.sort_unstable_by_key(|a| a.0);

    let max_pow2 = num_tables.next_power_of_two()
        >> usize::from(!num_tables.is_power_of_two() && num_tables > 0);
    let search_range = (max_pow2 * 16) as u16;
    let entry_selector = max_pow2.trailing_zeros() as u16;
    let range_shift = ((num_tables * 16) as u16).saturating_sub(search_range);

    let mut sfnt = Vec::with_capacity(total_sfnt_size);
    sfnt.extend_from_slice(&flavor);
    sfnt.extend_from_slice(&(num_tables as u16).to_be_bytes());
    sfnt.extend_from_slice(&search_range.to_be_bytes());
    sfnt.extend_from_slice(&entry_selector.to_be_bytes());
    sfnt.extend_from_slice(&range_shift.to_be_bytes());

    let dir_start = 12usize;
    sfnt.resize(dir_start + num_tables * 16, 0);

    let mut head_file_off: Option<usize> = None;
    for (i, (tag, data)) in slices.iter().enumerate() {
        let tbl_off = sfnt.len();
        sfnt.extend_from_slice(data);
        let padded_end = align4(sfnt.len())?;
        sfnt.resize(padded_end, 0);

        if tag == b"head" && data.len() >= 12 {
            sfnt[tbl_off + 8..tbl_off + 12].fill(0);
            head_file_off = Some(tbl_off);
        }

        let checksum = sfnt_checksum(&sfnt[tbl_off..padded_end]);
        let rec_off = dir_start + i * 16;
        sfnt[rec_off..rec_off + 4].copy_from_slice(tag);
        sfnt[rec_off + 4..rec_off + 8].copy_from_slice(&checksum.to_be_bytes());
        sfnt[rec_off + 8..rec_off + 12].copy_from_slice(&(tbl_off as u32).to_be_bytes());
        sfnt[rec_off + 12..rec_off + 16].copy_from_slice(&(data.len() as u32).to_be_bytes());
    }

    if let Some(hoff) = head_file_off {
        let adj = 0xB1B0_AFBAu32.wrapping_sub(sfnt_checksum(&sfnt));
        sfnt[hoff + 8..hoff + 12].copy_from_slice(&adj.to_be_bytes());
    }

    Ok(sfnt)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::builder::{FontBuildOptions, FontFormat, GlyphEntry, build_otf, build_ttf, build_variable_font};
    use crate::metrics::FontMetrics;
    use crate::variable::{VariableFontSpec, VariableGlyphEntry};
    use kurbo::BezPath;

    /// Pure-Rust RFC 7932 uncompressed Brotli stream encoder for zero-dep container roundtrip tests.
    fn brotli_uncompressed(data: &[u8]) -> Vec<u8> {
        // Emit WBITS=16 (3-bit window header 0b001 = LSB first bit stream `0`? Actually 1 bit `0` -> WBITS=16!)
        // In RFC 7932 Section 9.1: WBITS single bit `0` = WBITS 16.
        // Meta-block header: ISLAST (1 bit), ISLASTEMPTY (if ISLAST=1), MNIBBLES (2 bits = 0 => 4 nibbles),
        // MLEN-1 (16 bits), ISUNCOMPRESSED (if not last: 1 bit = 1). Then pad to byte boundary, raw bytes!
        struct BitWriter {
            bytes: Vec<u8>,
            cur: u64,
            bits: u8,
        }
        impl BitWriter {
            fn push(&mut self, val: u32, count: u8) {
                self.cur |= u64::from(val) << self.bits;
                self.bits += count;
                while self.bits >= 8 {
                    self.bytes.push(self.cur as u8);
                    self.cur >>= 8;
                    self.bits -= 8;
                }
            }
            fn align_byte(&mut self) {
                if self.bits > 0 {
                    self.bytes.push(self.cur as u8);
                    self.cur = 0;
                    self.bits = 0;
                }
            }
        }

        let mut bw = BitWriter {
            bytes: Vec::with_capacity(data.len() + 32),
            cur: 0,
            bits: 0,
        };
        bw.push(0, 1); // WBITS = 16
        for chunk in data.chunks(65_536) {
            bw.push(0, 1); // ISLAST = 0
            bw.push(0, 2); // MNIBBLES = 4 nibbles (16 bits)
            bw.push((chunk.len() - 1) as u32, 16); // MLEN - 1
            bw.push(1, 1); // ISUNCOMPRESSED = 1
            bw.align_byte();
            bw.bytes.extend_from_slice(chunk);
        }
        // Final empty last block (ISLAST=1, ISLASTEMPTY=1)
        bw.push(1, 1);
        bw.push(1, 1);
        bw.align_byte();
        bw.bytes
    }

    #[test]
    fn uint_base128_roundtrips_edge_values_and_rejects_malformed() {
        for &v in &[0u32, 1, 127, 128, 16_383, 16_384, (1 << 28) - 1, u32::MAX] {
            let mut buf = Vec::new();
            encode_uint_base128(v, &mut buf);
            let mut pos = 0;
            assert_eq!(decode_uint_base128(&buf, &mut pos).unwrap(), v);
            assert_eq!(pos, buf.len());
        }
        // Reject leading 0x80
        let mut p = 0;
        assert!(decode_uint_base128(&[0x80, 0x01], &mut p).is_err());
        // Reject > 5 bytes
        let mut p = 0;
        assert!(decode_uint_base128(&[0x81, 0x80, 0x80, 0x80, 0x80, 0x00], &mut p).is_err());
    }

    #[test]
    fn woff2_roundtrips_cff2_vf_cff1_and_ttf_cleanly() {
        let rect = |half_w: f64| {
            let mut p = BezPath::new();
            p.move_to((100.0 - half_w, 40.0));
            p.line_to((100.0 + half_w, 40.0));
            p.line_to((100.0 + half_w, 160.0));
            p.line_to((100.0 - half_w, 160.0));
            p.close_path();
            p
        };

        // 1. CFF1 OTF
        let otf_entry = GlyphEntry {
            name: "u4e00".into(),
            path: rect(40.0),
            codepoints: vec!['一'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: Some(false),
        };
        let otf = build_otf(
            std::slice::from_ref(&otf_entry),
            &[],
            &FontBuildOptions {
                metrics: FontMetrics::cff_default(),
                ..Default::default()
            },
        )
        .unwrap();

        // 2. TTF (tests null-transform version 3 on `glyf` + `loca`)
        let ttf_entry = GlyphEntry {
            name: "u4e00".into(),
            path: rect(40.0),
            codepoints: vec!['一'],
            advance_width: Some(2048),
            advance_height: Some(2048),
            has_overlaps: Some(false),
        };
        let ttf = build_ttf(&[ttf_entry], &[], &FontBuildOptions::default()).unwrap();

        // 3. CFF2 Variable Font OTF
        let vf_entry = VariableGlyphEntry {
            default_entry: otf_entry,
            master_paths: vec![rect(20.0), rect(30.0), rect(40.0), rect(60.0)],
            master_advances: vec![1000; 4],
        };
        let cff2_vf = build_variable_font(
            &[vf_entry],
            &[],
            &FontBuildOptions {
                metrics: FontMetrics::cff_default(),
                ..Default::default()
            },
            &VariableFontSpec::default_wght_300_700(),
            FontFormat::Otf,
        )
        .unwrap();

        for (label, sfnt, expected_flags_check) in [
            ("cff1", otf, false),
            ("ttf", ttf, true),
            ("cff2_vf", cff2_vf, false),
        ] {
            let mut captured_raw = Vec::new();
            let woff2 = pack_woff2_with_compressor(&sfnt, |raw| {
                captured_raw = raw.to_vec();
                Ok(brotli_uncompressed(raw))
            })
            .unwrap();
            assert_eq!(&woff2[0..4], b"wOF2", "{label}");
            assert_eq!(woff2.len() % 4, 0, "{label} padded to 4 bytes");
            if expected_flags_check {
                // Verify `glyf` (tag idx 10) and `loca` (tag idx 11) got transform version 3 (0b11 << 6)
                assert!(woff2[48..].contains(&((3 << 6) | 10)));
                assert!(woff2[48..].contains(&((3 << 6) | 11)));
            }
            let unpacked = unpack_woff2_with_decompressor(&woff2, |_, _| Ok(captured_raw.clone()))
                .unwrap();
            assert_eq!(
                &unpacked[0..4],
                &sfnt[0..4],
                "{label} SFNT flavor mismatch"
            );
            #[cfg(feature = "verify")]
            {
                let rep = crate::verify_font_with_gids(&unpacked, &[('一', 1)], &[]).unwrap();
                assert_eq!(rep.outline_draw_errors, 0, "{label} draw_err");
                assert_eq!(rep.checked_cmap_failed, 0, "{label} cmap_failed");
            }
        }
    }

    #[test]
    fn woff2_rejects_otc_collection_and_corrupt_headers() {
        let fake_otc = b"ttcf\x00\x01\x00\x00\x00\x00\x00\x01\x00\x00\x00\x10";
        assert!(pack_woff2_with_compressor(fake_otc, |r| Ok(r.to_vec())).is_err());
        assert!(unpack_woff2_with_decompressor(b"wOFF", |r, _| Ok(r.to_vec())).is_err());
        assert!(unpack_woff2_with_decompressor(&[0u8; 24], |r, _| Ok(r.to_vec())).is_err());
    }
}

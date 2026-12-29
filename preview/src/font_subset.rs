//! On-the-fly WOFF2 dynamic font subsetting endpoint (`GET /api/v1/font/subset?text=...`).
//!
//! Fetches only the `MJGS` outline shards covering requested codepoints from the `FONTS` R2
//! bucket (preferring `bunsen-v0.24.0` Duo with per-glyph fallback to `bunsen-v0.14.0` /
//! `bunsen-v0.9.0` / `bunsen-v0.7.0`), builds a minimal CFF/OTF WOFF2 subset via
//! `moji_kage_font::glyph_shard::build_subset_woff2`, and caches the result immutably in R2
//! under `subset/{version}/{sha256}.woff2`.

use std::collections::{BTreeMap, BTreeSet};

use moji_kage_font::glyph_shard::{
    build_subset_woff2, lookup_shard, parse_shard_header, shard_id,
};
use url::Url;
use worker::{Env, HttpMetadata, Response, Result};

const DEFAULT_SHARD_VERSIONS: &[&str] = &[
    "bunsen-v0.24.0",
    "bunsen-v0.14.0",
    "bunsen-v0.9.0",
    "bunsen-v0.7.0",
];
const MAX_SUBSET_GLYPHS: usize = 128;

fn license_header_for(version: &str) -> &'static str {
    // Duo editions (v0.20+ / v1.x) combine MJ (IPA Font License v1.0) and GJ (SIL OFL 1.1).
    // KAGE Pan-CJK editions (v0.14.0, v0.9.0, v0.7.0) are SIL OFL 1.1 only.
    if version.starts_with("bunsen-v0.2")
        || version.starts_with("bunsen-v0.3")
        || version.starts_with("bunsen-v1.")
    {
        "SIL-OFL-1.1; IPAfont-1.0"
    } else {
        "SIL-OFL-1.1"
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum FontStyle {
    Mincho,
    Gothic,
}

impl FontStyle {
    fn parse(raw: Option<&str>) -> std::result::Result<Self, &'static str> {
        match raw.map(str::trim).filter(|s| !s.is_empty()) {
            None | Some("mincho") => Ok(Self::Mincho),
            Some("gothic") => Ok(Self::Gothic),
            Some(_) => Err("Query parameter \"style\" must be \"mincho\" or \"gothic\""),
        }
    }

    const fn font_id(self) -> &'static str {
        match self {
            Self::Mincho => "bunsen-mincho",
            Self::Gothic => "bunsen-gothic",
        }
    }

    fn shard_prefix(self, version: &str) -> String {
        match self {
            Self::Mincho => format!("shards/{version}"),
            Self::Gothic => format!("shards/{version}-gothic"),
        }
    }

    fn cache_prefix(self, version: &str) -> String {
        match self {
            Self::Mincho => format!("subset/{version}"),
            Self::Gothic => format!("subset/{version}-gothic"),
        }
    }
}

fn is_variation_selector(ch: char) -> bool {
    matches!(ch as u32, 0xFE00..=0xFE0F | 0xE0100..=0xE01EF)
}

fn parse_glyph_requests(text: &str) -> Vec<(char, Option<char>)> {
    let mut chars = text.chars().peekable();
    let mut requests = Vec::new();
    while let Some(ch) = chars.next() {
        if is_variation_selector(ch) {
            continue;
        }
        let vs = chars.next_if(|next| is_variation_selector(*next));
        requests.push((ch, vs));
    }
    requests
}

/// Compact pure-Rust FIPS 180-4 SHA-256 (zero extra dependencies for Worker WASM).
fn sha256_hex(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
        0x5be0cd19,
    ];
    let bit_len = (data.len() as u64) * 8;
    let mut msg = data.to_vec();
    msg.push(0x80);
    while (msg.len() % 64) != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());
    for chunk in msg.as_chunks::<64>().0 {
        let mut w = [0u32; 64];
        for (i, word) in chunk.as_chunks::<4>().0.iter().enumerate() {
            w[i] = u32::from_be_bytes(*word);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        for (slot, delta) in h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
            *slot = slot.wrapping_add(delta);
        }
    }
    let mut hex = String::with_capacity(64);
    for word in h {
        use std::fmt::Write;
        let _ = write!(hex, "{word:08x}");
    }
    hex
}

fn woff2_response(
    bytes: Vec<u8>,
    cache_status: &str,
    style: FontStyle,
    version: &str,
) -> Result<Response> {
    let mut response = Response::from_bytes(bytes)?;
    let headers = response.headers_mut();
    headers.set("Content-Type", "font/woff2")?;
    headers.set("Cache-Control", "public, max-age=31536000, immutable")?;
    headers.set("X-Cache", cache_status)?;
    headers.set("X-Font-Id", style.font_id())?;
    headers.set("X-Font-Version", version)?;
    headers.set("X-Font-License", license_header_for(version))?;
    headers.set("X-Robots-Tag", "noindex")?;
    Ok(response)
}

async fn load_shard_cached(
    bucket: &worker::Bucket,
    style: FontStyle,
    version: &str,
    id: u32,
    cache: &mut BTreeMap<(String, u32), Option<Vec<u8>>>,
) -> Option<Vec<u8>> {
    let key = (version.to_owned(), id);
    if let Some(existing) = cache.get(&key) {
        return existing.clone();
    }
    let shard_key = format!("{}/{id:04x}.bin", style.shard_prefix(version));
    let loaded = match bucket.get(&shard_key).execute().await {
        Ok(Some(obj)) => match obj.body() {
            Some(body) => body.bytes().await.ok(),
            None => None,
        },
        _ => None,
    };
    cache.insert(key, loaded.clone());
    loaded
}

fn shard_contains_glyph(data: &[u8], base_cp: u32, vs_cp: u32) -> bool {
    lookup_shard(data, base_cp, vs_cp)
        .ok()
        .flatten()
        .is_some()
}

fn candidate_versions(env: &Env) -> Vec<String> {
    let mut out = Vec::new();
    if let Ok(val) = env.var("FONT_SHARD_VERSION") {
        let trimmed = val.to_string();
        let trimmed = trimmed.trim();
        if !trimmed.is_empty() {
            out.push(trimmed.to_owned());
        }
    }
    for &ver in DEFAULT_SHARD_VERSIONS {
        if !out.iter().any(|v| v == ver) {
            out.push(ver.to_owned());
        }
    }
    out
}

pub(super) async fn handle_subset(env: &Env, url: &Url) -> Result<Response> {
    let Some(text) = url
        .query_pairs()
        .find(|(k, _)| k == "text")
        .map(|(_, v)| v.into_owned())
    else {
        return Response::error("Query parameter \"text\" is required", 400);
    };
    let style_raw = url
        .query_pairs()
        .find(|(k, _)| k == "style")
        .map(|(_, v)| v.into_owned());
    let style = match FontStyle::parse(style_raw.as_deref()) {
        Ok(s) => s,
        Err(msg) => return Response::error(msg, 400),
    };
    let requests = parse_glyph_requests(&text);
    if requests.is_empty() {
        return Response::error("Query parameter \"text\" must contain at least one glyph", 400);
    }
    if requests.len() > MAX_SUBSET_GLYPHS {
        return Response::error(
            format!("Too many glyphs requested (max {MAX_SUBSET_GLYPHS})"),
            400,
        );
    }

    let Ok(bucket) = env.bucket("FONTS") else {
        return Response::error("Font storage is not configured", 503);
    };

    // Canonicalize cache key over sorted unique (base, vs) pairs.
    let mut key_pairs: Vec<(u32, u32)> = requests
        .iter()
        .map(|&(b, v)| (b as u32, v.map_or(0, |c| c as u32)))
        .collect();
    key_pairs.sort_unstable();
    key_pairs.dedup();
    let canonical = key_pairs
        .iter()
        .map(|(b, v)| {
            if *v == 0 {
                format!("{b:X}")
            } else {
                format!("{b:X}_{v:X}")
            }
        })
        .collect::<Vec<_>>()
        .join(",");
    let hash = sha256_hex(canonical.as_bytes());
    let versions = candidate_versions(env);
    let shard_ids: BTreeSet<u32> = key_pairs.iter().map(|&(b, _)| shard_id(b)).collect();
    let mut shard_cache: BTreeMap<(String, u32), Option<Vec<u8>>> = BTreeMap::new();

    for (ver_idx, ver) in versions.iter().enumerate() {
        let cache_key = format!("{}/{hash}.woff2", style.cache_prefix(ver));
        if let Ok(Some(obj)) = bucket.get(&cache_key).execute().await
            && let Some(body) = obj.body()
        {
            let bytes = body.bytes().await?;
            if !bytes.is_empty() {
                return woff2_response(bytes, "HIT", style, ver);
            }
        }

        let mut loaded_primary: BTreeMap<u32, Vec<u8>> = BTreeMap::new();
        for &id in &shard_ids {
            if let Some(bytes) =
                load_shard_cached(&bucket, style, ver, id, &mut shard_cache).await
            {
                loaded_primary.insert(id, bytes);
            }
        }
        if loaded_primary.is_empty() {
            continue;
        }

        // Track which requested (base, vs) pairs are still unresolved after the primary version
        // so that extended glyphs (e.g. EX face in Pan-CJK KAGE editions) fall back per glyph.
        let mut needed: Vec<(u32, u32)> = key_pairs.clone();
        let mut primary_has_any = false;
        needed.retain(|&(b, v)| {
            let sid = shard_id(b);
            let hit_base = loaded_primary
                .get(&sid)
                .is_some_and(|d| shard_contains_glyph(d, b, 0));
            let hit_req = if v == 0 {
                hit_base
            } else {
                hit_base
                    && loaded_primary
                        .get(&sid)
                        .is_some_and(|d| shard_contains_glyph(d, b, v))
            };
            if hit_base {
                primary_has_any = true;
            }
            !hit_req
        });

        let mut fallback_layers: Vec<BTreeMap<u32, Vec<u8>>> = Vec::new();
        if !needed.is_empty() {
            for fb_ver in &versions[ver_idx + 1..] {
                if needed.is_empty() {
                    break;
                }
                let fb_ids: BTreeSet<u32> = needed.iter().map(|&(b, _)| shard_id(b)).collect();
                let mut fb_layer: BTreeMap<u32, Vec<u8>> = BTreeMap::new();
                for id in fb_ids {
                    if let Some(bytes) =
                        load_shard_cached(&bucket, style, fb_ver, id, &mut shard_cache).await
                    {
                        fb_layer.insert(id, bytes);
                    }
                }
                if fb_layer.is_empty() {
                    continue;
                }
                needed.retain(|&(b, v)| {
                    let sid = shard_id(b);
                    let hit = fb_layer
                        .get(&sid)
                        .is_some_and(|d| shard_contains_glyph(d, b, v));
                    !hit
                });
                fallback_layers.push(fb_layer);
            }
        }

        if !primary_has_any && fallback_layers.is_empty() {
            continue;
        }

        let subset = build_subset_woff2(&requests, |base_cp, vs_cp| {
            let sid = shard_id(base_cp);
            if let Some(data) = loaded_primary.get(&sid) {
                let (upem, ascender, _, _) = parse_shard_header(data)?;
                if let Some(g) = lookup_shard(data, base_cp, vs_cp)? {
                    return Ok(Some((upem, ascender, g)));
                }
            }
            for layer in &fallback_layers {
                if let Some(data) = layer.get(&sid) {
                    let (upem, ascender, _, _) = parse_shard_header(data)?;
                    if let Some(g) = lookup_shard(data, base_cp, vs_cp)? {
                        return Ok(Some((upem, ascender, g)));
                    }
                }
            }
            Ok(None)
        })
        .map_err(|e| worker::Error::RustError(format!("WOFF2 subset failed: {e}")))?;

        let Some(woff2) = subset else {
            continue;
        };

        let _ = bucket
            .put(&cache_key, woff2.clone())
            .http_metadata(HttpMetadata {
                content_type: Some("font/woff2".to_owned()),
                cache_control: Some("public, max-age=31536000, immutable".to_owned()),
                ..Default::default()
            })
            .execute()
            .await;

        return woff2_response(woff2, "MISS", style, ver);
    }

    Ok(Response::empty()?.with_status(204))
}

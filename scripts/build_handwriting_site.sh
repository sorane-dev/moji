#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
originals=${1:?Pass a directory for pinned source files}
rolling=${2:-}
if [[ -n "$rolling" && "$rolling" != "--allow-rolling-glyphwiki" ]]; then
  echo "Unexpected argument: $rolling" >&2
  exit 1
fi
output="site/public/handwriting"
target_dir=${CARGO_TARGET_DIR:-target}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

python3 scripts/fetch_sources.py --out "$originals" \
  kanjivg gjs-variant-full ipamj-reference-font gj-reference-font unicode-ucd
archive="$originals/glyphwiki/dump.tar.gz"
if [[ ! -f "$archive" ]]; then
  if ! python3 scripts/fetch_sources.py --out "$originals" glyphwiki; then
    if [[ "$rolling" != "--allow-rolling-glyphwiki" ]]; then
      exit 1
    fi
    mkdir -p "$(dirname "$archive")"
    curl --fail --location --retry 3 --max-time 180 \
      --user-agent "moji (+https://github.com/sorane-dev/moji)" \
      https://glyphwiki.org/dump.tar.gz -o "$archive.tmp"
    mv "$archive.tmp" "$archive"
  fi
fi
gzip -dc "$originals/kanjivg/kanjivg-20260714.xml.gz" > "$tmp/kanjivg.xml"

cargo build --locked --release --target-dir "$target_dir" \
  -p moji-handwriting --features handwriting-kage --bin handwriting
"$target_dir/release/handwriting" build "$tmp/index.bin" --kanjivg "$tmp/kanjivg.xml"
mkdir -p "$tmp/cjk"
"$target_dir/release/handwriting" build-cjk "$tmp/cjk/index.bin" \
  "$archive" "$originals/unicode-ucd/UnicodeData.txt" "$tmp/kanjivg.xml" > "$tmp/coverage.json"
gzip -n -6 "$tmp/cjk/index.bin"
tar -xOzf "$archive" LICENSE.txt > "$tmp/cjk/LICENSE-GlyphWiki.txt"
jq --arg digest "$(sha256sum "$archive" | cut -d' ' -f1)" \
  '. + {glyphwiki_sha256: $digest, unicode_data: "18.0.0", cjk_total: (.indexed + .existing + (.missing | length) + (.incomplete | length))}' \
  "$tmp/coverage.json" > "$tmp/cjk/coverage.json"
cp site/handwriting-cjk-NOTICE.txt "$tmp/cjk/NOTICE.txt"
mkdir -p "$output/cjk"
mv "$tmp/cjk/"* "$output/cjk/"

cargo build --locked --release --target-dir "$target_dir" --target wasm32-unknown-unknown \
  -p moji-handwriting --features handwriting-web --lib
wasm-bindgen --target web --no-typescript --out-dir "$tmp" --out-name engine \
  "$target_dir/wasm32-unknown-unknown/release/moji_handwriting.wasm"

mv "$tmp/engine.js" "$output/engine.mjs"
mv "$tmp/index.bin" "$tmp/engine_bg.wasm" "$output/"

cargo build --locked --release --target-dir "$target_dir" --target wasm32-unknown-unknown \
  -p moji-handwriting --features handwriting-web,handwriting-fonts --lib
wasm-bindgen --target web --no-typescript --out-dir "$tmp" --out-name figures_engine \
  "$target_dir/wasm32-unknown-unknown/release/moji_handwriting.wasm"
mv "$tmp/figures_engine.js" "$output/figures_engine.mjs"
mv "$tmp/figures_engine_bg.wasm" "$output/"
python3 scripts/package_handwriting_fonts.py "$originals" "$output/fonts"

mkdir -p "$output/variants"
cp "$originals/gjs-variant-full/"{clusters.csv,NOTICE.md,LICENSE-Mozc.txt,LICENSE-NIJL.txt,LICENSE-OpenCC.txt,LICENSE-Unicode.txt} "$output/variants/"

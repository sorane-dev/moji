#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
originals=${1:?Pass a directory for pinned source files}
output="site/public/handwriting"
target_dir=${CARGO_TARGET_DIR:-target}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

python3 scripts/fetch_sources.py --out "$originals" kanjivg
gzip -dc "$originals/kanjivg/kanjivg-20260714.xml.gz" > "$tmp/kanjivg.xml"

cargo build --locked --release --target-dir "$target_dir" \
  -p moji-handwriting --features handwriting-cli --bin handwriting
"$target_dir/release/handwriting" build "$tmp/index.bin" --kanjivg "$tmp/kanjivg.xml"

cargo build --locked --release --target-dir "$target_dir" --target wasm32-unknown-unknown \
  -p moji-handwriting --features handwriting-web --lib
wasm-bindgen --target web --no-typescript --out-dir "$tmp" --out-name engine \
  "$target_dir/wasm32-unknown-unknown/release/moji_handwriting.wasm"

mv "$tmp/engine.js" "$output/engine.mjs"
mv "$tmp/index.bin" "$tmp/engine_bg.wasm" "$output/"

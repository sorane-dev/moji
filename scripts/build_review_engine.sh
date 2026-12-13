#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --locked --release -p moji-kage-editor --lib --target wasm32-unknown-unknown
wasm-bindgen --target web --out-dir site/generated --out-name engine \
  "${CARGO_TARGET_DIR:-target}/wasm32-unknown-unknown/release/moji_review_engine.wasm"

#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

if ! command -v rustup >/dev/null 2>&1; then
  echo "Installing rustup..."
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable
  export PATH="$HOME/.cargo/bin:$PATH"
fi

rustup target add wasm32-unknown-unknown

TRUNK_VERSION="0.22.2"
WASM_BINDGEN_VERSION="0.2.130"
mkdir -p "$HOME/.local/bin"

if ! command -v trunk >/dev/null 2>&1; then
  echo "Installing trunk v${TRUNK_VERSION}..."
  if curl -fsSL "https://github.com/trunk-rs/trunk/releases/download/v${TRUNK_VERSION}/trunk-x86_64-unknown-linux-gnu.tar.gz" | tar -xz -C "$HOME/.local/bin" trunk 2>/dev/null; then
    chmod +x "$HOME/.local/bin/trunk"
  else
    cargo install --locked trunk --version "$TRUNK_VERSION"
  fi
fi

if ! command -v wasm-bindgen >/dev/null 2>&1 || ! wasm-bindgen --version | grep -q "$WASM_BINDGEN_VERSION"; then
  echo "Installing wasm-bindgen-cli v${WASM_BINDGEN_VERSION}..."
  if curl -fsSL "https://github.com/wasm-bindgen/wasm-bindgen/releases/download/${WASM_BINDGEN_VERSION}/wasm-bindgen-${WASM_BINDGEN_VERSION}-x86_64-unknown-linux-musl.tar.gz" \
    | tar -xz -C /tmp && [ -f "/tmp/wasm-bindgen-${WASM_BINDGEN_VERSION}-x86_64-unknown-linux-musl/wasm-bindgen" ]; then
    mv "/tmp/wasm-bindgen-${WASM_BINDGEN_VERSION}-x86_64-unknown-linux-musl/wasm-bindgen" "$HOME/.local/bin/wasm-bindgen"
    chmod +x "$HOME/.local/bin/wasm-bindgen"
    rm -rf "/tmp/wasm-bindgen-${WASM_BINDGEN_VERSION}-x86_64-unknown-linux-musl"
  else
    cargo install --locked wasm-bindgen-cli --version "$WASM_BINDGEN_VERSION"
  fi
fi

echo "Building moji-kage-editor for Cloudflare Pages..."
(cd "$ROOT_DIR/crates/moji-kage-editor" && trunk build --release --public-url ./)

for f in index.html report.html _headers; do
  if [ ! -f "$ROOT_DIR/crates/moji-kage-editor/dist/$f" ]; then
    echo "ERROR: Missing expected dist/$f" >&2
    exit 1
  fi
done

echo "Done: crates/moji-kage-editor/dist ready for Cloudflare Pages."

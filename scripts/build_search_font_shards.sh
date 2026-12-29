#!/usr/bin/env bash
# Build compact MJGS glyph outline shards from Bunsen OTC/OTF releases for
# /api/v1/font/subset, and optionally upload them to the R2 bucket `moji-fonts`.
#
# Usage:
#   scripts/build_search_font_shards.sh \
#     --version bunsen-v0.24.0 \
#     --style mincho \
#     --input /path/to/BunsenMincho-VF.otc \
#     --out /tmp/moji-shards/bunsen-v0.24.0/mincho \
#     [--upload] [--bucket moji-fonts]
#
# Example for Pan-CJK KAGE fallback shards:
#   scripts/build_search_font_shards.sh \
#     --version bunsen-v0.14.0 \
#     --style mincho \
#     --input /path/to/BunsenKAGEMincho-VF.otc \
#     --out /tmp/moji-shards/bunsen-v0.14.0/mincho \
#     --upload

set -euo pipefail

VERSION=""
STYLE=""
INPUT=""
OUT=""
UPLOAD=0
BUCKET="moji-fonts"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --style) STYLE="$2"; shift 2 ;;
    --input) INPUT="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --bucket) BUCKET="$2"; shift 2 ;;
    --upload) UPLOAD=1; shift ;;
    -h|--help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$VERSION" || -z "$STYLE" || -z "$INPUT" || -z "$OUT" ]]; then
  echo "Error: --version, --style (mincho|gothic), --input, and --out are required." >&2
  exit 2
fi

if [[ "$STYLE" == "mincho" ]]; then
  PREFIX="shards/${VERSION}"
elif [[ "$STYLE" == "gothic" ]]; then
  PREFIX="shards/${VERSION}-gothic"
else
  echo "Error: --style must be 'mincho' or 'gothic'." >&2
  exit 2
fi

if [[ ! -f "$INPUT" ]]; then
  echo "Error: input font not found: $INPUT" >&2
  exit 1
fi

echo "==> Building MJGS shards for ${VERSION} (${STYLE}) from ${INPUT}"
cargo run --release -p moji-kage-cli -- build-glyph-shards \
  --otc "$INPUT" \
  --out "$OUT"

if [[ "$UPLOAD" -eq 1 ]]; then
  echo "==> Uploading shards to R2 bucket ${BUCKET} under ${PREFIX}/"
  for file in "$OUT"/*.bin "$OUT"/manifest.json; do
    [[ -f "$file" ]] || continue
    name=$(basename "$file")
    ct="application/octet-stream"
    if [[ "$name" == "manifest.json" ]]; then
      ct="application/json"
    fi
    npx --yes wrangler r2 object put "${BUCKET}/${PREFIX}/${name}" \
      --file "$file" \
      --content-type "$ct" \
      --cache-control "public, max-age=31536000, immutable" \
      --remote
  done
  echo "==> Upload complete: ${BUCKET}/${PREFIX}/"
else
  echo "==> Shards generated locally in ${OUT} (pass --upload to push to R2 ${BUCKET}/${PREFIX}/)."
fi

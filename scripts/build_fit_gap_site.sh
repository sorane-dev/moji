#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

OUT_DIR="$REPO_ROOT/site/public/fit-gap"
ORIGINALS="/tmp/moji-originals"
AUDIT_DIR="/tmp/moji-eval/full-scan-r2"
PARAMS="$REPO_ROOT/presets/mincho-v4.json"
AI_CATALOG="$REPO_ROOT/crates/moji-kage-editor/public/gj-catalog.json"
TILE_SIZE=128
ALLOW_ROLLING_GLYPHWIKI=false
DATA_ONLY=false
SKIP_BUILD=false

usage() {
  cat <<'EOF'
Usage: scripts/build_fit_gap_site.sh [OPTIONS]

Build and export the static Bunsen Mincho fit/gap viewer dataset for Cloudflare / local preview.

Options:
  --out <DIR>                  Output directory (default: site/public/fit-gap)
  --originals <DIR>            Directory for source archives (default: /tmp/moji-originals)
  --audit-dir <DIR>            Audit output directory containing/storing results.tsv (default: /tmp/moji-eval/full-scan-r2)
  --params <PATH>              MinchoParams JSON preset (default: presets/mincho-v4.json)
  --ai-catalog <PATH>          Overlay AI-derived GJ catalog JSON (default: crates/moji-kage-editor/public/gj-catalog.json)
  --no-ai-catalog              Disable AI-derived GJ catalog overlay
  --tile-size <N>              Tile pixel size 24..256 (default: 128)
  --allow-rolling-glyphwiki    Fetch latest https://glyphwiki.org/dump.tar.gz if pinned SHA-256 differs
  --data-only                  Export only data/ subdirectory without overwriting index.html
  --skip-build                 Reuse existing target/release/moji-kage binary if present
  -h, --help                   Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --out)
      OUT_DIR="$2"; shift 2 ;;
    --originals)
      ORIGINALS="$2"; shift 2 ;;
    --audit-dir)
      AUDIT_DIR="$2"; shift 2 ;;
    --params)
      PARAMS="$2"; shift 2 ;;
    --ai-catalog)
      AI_CATALOG="$2"; shift 2 ;;
    --no-ai-catalog)
      AI_CATALOG=""; shift ;;
    --tile-size)
      TILE_SIZE="$2"; shift 2 ;;
    --allow-rolling-glyphwiki)
      ALLOW_ROLLING_GLYPHWIKI=true; shift ;;
    --data-only)
      DATA_ONLY=true; shift ;;
    --skip-build)
      SKIP_BUILD=true; shift ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2 ;;
  esac
done

echo "==> Acquiring/verifying fixed reference fonts into $ORIGINALS"
python3 "$REPO_ROOT/scripts/fetch_sources.py" --out "$ORIGINALS" ipamj-reference-font gj-reference-font

GW_DIR="$ORIGINALS/glyphwiki"
DUMP_TXT="$GW_DIR/dump_newest_only.txt"
DUMP_HISTORY="$GW_DIR/dump_all_versions.txt"
DUMP_TAR="$GW_DIR/dump.tar.gz"
DUMP_NOTE=""

mkdir -p "$GW_DIR"
if [[ -f "$DUMP_TXT" ]]; then
  echo "==> Using existing GlyphWiki dump: $DUMP_TXT"
  if [[ -f "$DUMP_TAR" ]]; then
    if [[ ! -f "$DUMP_HISTORY" ]]; then
      echo "==> Extracting $DUMP_HISTORY from existing $DUMP_TAR"
      tar --no-same-owner -xzf "$DUMP_TAR" -C "$GW_DIR" dump_all_versions.txt
    fi
    TAR_SHA="$(sha256sum "$DUMP_TAR" | cut -c1-12)"
    DUMP_NOTE="glyphwiki-sha256:$TAR_SHA"
  else
    TXT_SHA="$(sha256sum "$DUMP_TXT" | cut -c1-12)"
    DUMP_NOTE="glyphwiki-txt:$TXT_SHA"
  fi
elif [[ -f "$DUMP_TAR" ]]; then
  echo "==> Extracting $DUMP_TXT and $DUMP_HISTORY from existing $DUMP_TAR"
  tar --no-same-owner -xzf "$DUMP_TAR" -C "$GW_DIR" dump_newest_only.txt dump_all_versions.txt
  TAR_SHA="$(sha256sum "$DUMP_TAR" | cut -c1-12)"
  DUMP_NOTE="glyphwiki-sha256:$TAR_SHA"
else
  echo "==> Fetching GlyphWiki dump into $GW_DIR"
  if [[ "$ALLOW_ROLLING_GLYPHWIKI" == "true" ]]; then
    python3 "$REPO_ROOT/scripts/fetch_sources.py" --out "$ORIGINALS" --allow-rolling glyphwiki
    tar --no-same-owner -xzf "$DUMP_TAR" -C "$GW_DIR" dump_newest_only.txt dump_all_versions.txt
    TAR_SHA="$(sha256sum "$DUMP_TAR" | cut -c1-12)"
    DUMP_NOTE="glyphwiki-rolling:$TAR_SHA"
  elif python3 "$REPO_ROOT/scripts/fetch_sources.py" --out "$ORIGINALS" glyphwiki; then
    tar --no-same-owner -xzf "$DUMP_TAR" -C "$GW_DIR" dump_newest_only.txt dump_all_versions.txt
    TAR_SHA="$(sha256sum "$DUMP_TAR" | cut -c1-12)"
    DUMP_NOTE="glyphwiki-pinned:$TAR_SHA"
  else
    echo "Failed to acquire pinned GlyphWiki dump and --allow-rolling-glyphwiki is not set." >&2
    exit 1
  fi
fi

BIN="$REPO_ROOT/target/release/moji-kage"
if [[ "$SKIP_BUILD" != "true" || ! -x "$BIN" ]]; then
  echo "==> Building release binary moji-kage"
  cargo build --release --manifest-path "$REPO_ROOT/Cargo.toml" -p moji-kage-cli
fi

IPAMJ_ZIP="$ORIGINALS/ipamj-reference-font/ipamjm00601.zip"
ACGJM_ZIP="$ORIGINALS/gj-reference-font/acgjm-20260818.zip"

AI_CATALOG_ARGS=()
if [[ -n "$AI_CATALOG" && -f "$AI_CATALOG" ]]; then
  AI_CATALOG_ARGS=(--ai-catalog "$AI_CATALOG")
fi

if [[ ! -f "$AUDIT_DIR/results.tsv" || ! -f "$AUDIT_DIR/summary.json" ]]; then
  echo "==> Running full glyph audit into $AUDIT_DIR"
  mkdir -p "$AUDIT_DIR"
  "$BIN" audit-all \
    --dump "$DUMP_TXT" \
    --ipamj "$IPAMJ_ZIP" \
    --acgjm "$ACGJM_ZIP" \
    "${AI_CATALOG_ARGS[@]}" \
    --params "$PARAMS" \
    --out-dir "$AUDIT_DIR"
else
  echo "==> Reusing existing audit outputs in $AUDIT_DIR"
fi

CMD=(
  "$BIN" export-site
  --audit-dir "$AUDIT_DIR"
  --dump "$DUMP_TXT"
  --ipamj "$IPAMJ_ZIP"
  --acgjm "$ACGJM_ZIP"
  "${AI_CATALOG_ARGS[@]}"
  --params "$PARAMS"
  --out "$OUT_DIR"
  --tile-size "$TILE_SIZE"
)
if [[ "$DATA_ONLY" == "true" ]]; then
  CMD+=(--data-only)
fi
if [[ -n "$DUMP_NOTE" ]]; then
  CMD+=(--dump-note "$DUMP_NOTE")
fi

echo "==> Exporting static fit-gap site to $OUT_DIR"
"${CMD[@]}"

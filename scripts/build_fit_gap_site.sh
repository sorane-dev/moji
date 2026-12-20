#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

STYLE="mincho"
OUT_DIR="$REPO_ROOT/site/public/fit-gap"
ORIGINALS="/tmp/moji-originals"
AUDIT_DIR="/tmp/moji-eval/full-scan-v10"
GOTHIC_AUDIT_DIR="/tmp/moji-eval/full-scan-gothic-v6"
PARAMS="$REPO_ROOT/presets/mincho-v10-bunsen.json"
GOTHIC_PARAMS="$REPO_ROOT/presets/gothic-v6-bunsen.json"
PARTS_CONFIG="$REPO_ROOT/data/part-substitution-profiles.json"
PARTS_PROFILE="bunsen-aesthetic"
REF_FONT=""
AI_CATALOG="$REPO_ROOT/crates/moji-kage-editor/public/gj-catalog.json"
OVERLAY_KAGE="$REPO_ROOT/data/public-kage-patches.json"
TILE_SIZE=128
ALLOW_ROLLING_GLYPHWIKI=false
DATA_ONLY=false
SKIP_BUILD=false

usage() {
  cat <<'EOF'
Usage: scripts/build_fit_gap_site.sh [OPTIONS]

Build and export the static fit/gap viewer datasets (Bunsen Mincho and/or Bunsen Gothic) for Cloudflare / local preview.

Options:
  --style <mincho|gothic|both> Style(s) to build (default: mincho)
  --out <DIR>                  Output directory (default: site/public/fit-gap)
  --originals <DIR>            Directory for source archives (default: /tmp/moji-originals)
  --audit-dir <DIR>            Mincho audit directory (default: /tmp/moji-eval/full-scan-v10)
  --gothic-audit-dir <DIR>     Gothic audit directory (default: /tmp/moji-eval/full-scan-gothic-v6)
  --params <PATH>              MinchoParams JSON preset (default: presets/mincho-v10-bunsen.json)
  --gothic-params <PATH>       GothicParams JSON preset (default: presets/gothic-v6-bunsen.json)
  --parts-config <PATH>        Part substitution config JSON (default: data/part-substitution-profiles.json)
  --parts-profile <NAME>       Part substitution profile name (default: bunsen-aesthetic)
  --no-parts-profile           Disable part substitution profile override
  --ref-font <PATH>            Gothic reference font override (default: <originals>/noto-sans-cjk-jp/NotoSansCJKjp-Regular.otf)
  --ai-catalog <PATH>          Overlay AI-derived GJ catalog JSON (default: crates/moji-kage-editor/public/gj-catalog.json)
  --no-ai-catalog              Disable AI-derived GJ catalog overlay
  --overlay-kage <PATH>        Overlay public KAGE patch JSON/TSV (default: data/public-kage-patches.json)
  --no-overlay-kage            Disable public KAGE patch overlay
  --tile-size <N>              Tile pixel size 24..256 (default: 128)
  --allow-rolling-glyphwiki    Fetch latest https://glyphwiki.org/dump.tar.gz if pinned SHA-256 differs
  --data-only                  Export only data/ subdirectory without overwriting index.html
  --skip-build                 Reuse existing target/release/moji-kage binary if present
  -h, --help                   Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --style)
      STYLE="$2"; shift 2 ;;
    --out)
      OUT_DIR="$2"; shift 2 ;;
    --originals)
      ORIGINALS="$2"; shift 2 ;;
    --audit-dir)
      AUDIT_DIR="$2"; shift 2 ;;
    --gothic-audit-dir)
      GOTHIC_AUDIT_DIR="$2"; shift 2 ;;
    --params)
      PARAMS="$2"; shift 2 ;;
    --gothic-params)
      GOTHIC_PARAMS="$2"; shift 2 ;;
    --parts-config)
      PARTS_CONFIG="$2"; shift 2 ;;
    --parts-profile)
      PARTS_PROFILE="$2"; shift 2 ;;
    --no-parts-profile)
      PARTS_PROFILE=""; shift ;;
    --ref-font)
      REF_FONT="$2"; shift 2 ;;
    --ai-catalog)
      AI_CATALOG="$2"; shift 2 ;;
    --no-ai-catalog)
      AI_CATALOG=""; shift ;;
    --overlay-kage)
      OVERLAY_KAGE="$2"; shift 2 ;;
    --no-overlay-kage)
      OVERLAY_KAGE=""; shift ;;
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

case "$STYLE" in
  mincho|gothic|both) ;;
  *)
    echo "Unsupported --style: $STYLE (expected mincho, gothic, or both)" >&2
    exit 2 ;;
esac

FETCH_IDS=()
if [[ "$STYLE" == "mincho" || "$STYLE" == "both" ]]; then
  FETCH_IDS+=(ipamj-reference-font gj-reference-font)
fi
if [[ "$STYLE" == "gothic" || "$STYLE" == "both" ]] && [[ -z "$REF_FONT" ]]; then
  FETCH_IDS+=(noto-sans-cjk-jp)
fi

if [[ ${#FETCH_IDS[@]} -gt 0 ]]; then
  echo "==> Acquiring/verifying fixed reference fonts into $ORIGINALS (${FETCH_IDS[*]})"
  python3 "$REPO_ROOT/scripts/fetch_sources.py" --out "$ORIGINALS" "${FETCH_IDS[@]}"
fi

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

OVERLAY_KAGE_ARGS=()
if [[ -n "$OVERLAY_KAGE" && -f "$OVERLAY_KAGE" ]]; then
  OVERLAY_KAGE_ARGS=(--overlay-kage "$OVERLAY_KAGE")
fi

PARTS_ARGS=()
if [[ -n "$PARTS_PROFILE" && -n "$PARTS_CONFIG" && -f "$PARTS_CONFIG" ]]; then
  PARTS_ARGS=(--parts-config "$PARTS_CONFIG" --parts-profile "$PARTS_PROFILE")
fi

if [[ "$STYLE" == "mincho" || "$STYLE" == "both" ]]; then
  IPAMJ_ZIP="$ORIGINALS/ipamj-reference-font/ipamjm00601.zip"
  ACGJM_ZIP="$ORIGINALS/gj-reference-font/acgjm-20260818.zip"

  AI_CATALOG_ARGS=()
  if [[ -n "$AI_CATALOG" && -f "$AI_CATALOG" ]]; then
    AI_CATALOG_ARGS=(--ai-catalog "$AI_CATALOG")
  fi

  if [[ ! -f "$AUDIT_DIR/results.tsv" || ! -f "$AUDIT_DIR/summary.json" ]]; then
    echo "==> Running full Mincho glyph audit into $AUDIT_DIR"
    mkdir -p "$AUDIT_DIR"
    "$BIN" audit-all \
      --dump "$DUMP_TXT" \
      --ipamj "$IPAMJ_ZIP" \
      --acgjm "$ACGJM_ZIP" \
      "${AI_CATALOG_ARGS[@]}" \
      "${OVERLAY_KAGE_ARGS[@]}" \
      "${PARTS_ARGS[@]}" \
      --params "$PARAMS" \
      --out-dir "$AUDIT_DIR"
  else
    echo "==> Reusing existing Mincho audit outputs in $AUDIT_DIR"
  fi

  MINCHO_CMD=(
    "$BIN" export-site
    --style mincho
    --audit-dir "$AUDIT_DIR"
    --dump "$DUMP_TXT"
    --ipamj "$IPAMJ_ZIP"
    --acgjm "$ACGJM_ZIP"
    "${AI_CATALOG_ARGS[@]}"
    "${OVERLAY_KAGE_ARGS[@]}"
    "${PARTS_ARGS[@]}"
    --params "$PARAMS"
    --out "$OUT_DIR"
    --tile-size "$TILE_SIZE"
  )
  if [[ "$DATA_ONLY" == "true" ]]; then
    MINCHO_CMD+=(--data-only)
  fi
  if [[ -n "$DUMP_NOTE" ]]; then
    MINCHO_CMD+=(--dump-note "$DUMP_NOTE")
  fi

  echo "==> Exporting static Mincho fit-gap site to $OUT_DIR/data"
  "${MINCHO_CMD[@]}"
fi

if [[ "$STYLE" == "gothic" || "$STYLE" == "both" ]]; then
  if [[ -z "$REF_FONT" ]]; then
    REF_FONT="$ORIGINALS/noto-sans-cjk-jp/NotoSansCJKjp-Regular.otf"
  fi

  if [[ ! -f "$GOTHIC_AUDIT_DIR/results.tsv" || ! -f "$GOTHIC_AUDIT_DIR/summary.json" || ! -f "$GOTHIC_AUDIT_DIR/coverage.json" ]]; then
    echo "==> Running full Gothic glyph audit into $GOTHIC_AUDIT_DIR"
    mkdir -p "$GOTHIC_AUDIT_DIR"
    "$BIN" audit-gothic \
      --dump "$DUMP_TXT" \
      --ref-font "$REF_FONT" \
      "${OVERLAY_KAGE_ARGS[@]}" \
      "${PARTS_ARGS[@]}" \
      --params "$GOTHIC_PARAMS" \
      --out-dir "$GOTHIC_AUDIT_DIR"
  else
    echo "==> Reusing existing Gothic audit outputs in $GOTHIC_AUDIT_DIR"
  fi

  GOTHIC_CMD=(
    "$BIN" export-site
    --style gothic
    --audit-dir "$GOTHIC_AUDIT_DIR"
    --dump "$DUMP_TXT"
    --ref-font "$REF_FONT"
    "${OVERLAY_KAGE_ARGS[@]}"
    "${PARTS_ARGS[@]}"
    --params "$GOTHIC_PARAMS"
    --out "$OUT_DIR"
    --data-subdir data-gothic
    --tile-size "$TILE_SIZE"
  )
  if [[ "$DATA_ONLY" == "true" || "$STYLE" == "both" ]]; then
    GOTHIC_CMD+=(--data-only)
  fi
  if [[ -n "$DUMP_NOTE" ]]; then
    GOTHIC_CMD+=(--dump-note "$DUMP_NOTE")
  fi

  echo "==> Exporting static Gothic fit-gap dataset to $OUT_DIR/data-gothic"
  "${GOTHIC_CMD[@]}"
fi

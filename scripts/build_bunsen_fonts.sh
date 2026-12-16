#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

STYLE="both"
FORMAT="ttf"
TT_HINTING="none"
CFF_HINTING="auto"
OUT_DIR="/tmp/moji-eval/bunsen-release"
ORIGINALS="/tmp/moji-originals"
PARAMS="$REPO_ROOT/presets/mincho-v6.json"
GOTHIC_PARAMS="$REPO_ROOT/presets/gothic-v4.json"
AI_CATALOG="$REPO_ROOT/crates/moji-kage-editor/public/gj-catalog.json"
OVERLAY_KAGE="$REPO_ROOT/data/public-kage-patches.json"
REMOVE_OVERLAPS=false
BOTH_VARIANTS=false
SKIP_BUILD=false

usage() {
  cat <<'EOF'
Usage: scripts/build_bunsen_fonts.sh [OPTIONS]

Compile and verify full (~70,207-glyph MJ + GJ) Bunsen Mincho / Gothic TTF or OTF fonts.

Options:
  --style <mincho|gothic|both> Font style(s) to build (default: both)
  --format <ttf|otf>           Output font format (default: ttf)
  --tt-hinting <none|stem-grid> TrueType hinting mode (default: none)
  --cff-hinting <auto|none>    OpenType/CFF hinting mode (default: auto)
  --out <DIR>                  Output root directory (default: /tmp/moji-eval/bunsen-release)
  --originals <DIR>            Directory for source archives (default: /tmp/moji-originals)
  --params <PATH>              MinchoParams JSON preset (default: presets/mincho-v6.json)
  --gothic-params <PATH>       GothicParams JSON preset (default: presets/gothic-v4.json)
  --ai-catalog <PATH>          AI-derived GJ catalog JSON (default: crates/moji-kage-editor/public/gj-catalog.json)
  --no-ai-catalog              Disable AI-derived GJ catalog overlay
  --overlay-kage <PATH>        Public KAGE patch JSON/TSV (default: data/public-kage-patches.json)
  --no-overlay-kage            Disable public KAGE patch overlay
  --remove-overlaps            Build overlap-removed clean font variant (<out>/<style>-clean)
  --both-variants              Build both standard and --remove-overlaps clean variants
  --skip-build                 Reuse existing target/release/moji-kage binary if present
  -h, --help                   Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --style)
      STYLE="$2"; shift 2 ;;
    --format)
      FORMAT="$2"; shift 2 ;;
    --tt-hinting)
      TT_HINTING="$2"; shift 2 ;;
    --cff-hinting)
      CFF_HINTING="$2"; shift 2 ;;
    --out)
      OUT_DIR="$2"; shift 2 ;;
    --originals)
      ORIGINALS="$2"; shift 2 ;;
    --params)
      PARAMS="$2"; shift 2 ;;
    --gothic-params)
      GOTHIC_PARAMS="$2"; shift 2 ;;
    --ai-catalog)
      AI_CATALOG="$2"; shift 2 ;;
    --no-ai-catalog)
      AI_CATALOG=""; shift ;;
    --overlay-kage)
      OVERLAY_KAGE="$2"; shift 2 ;;
    --no-overlay-kage)
      OVERLAY_KAGE=""; shift ;;
    --remove-overlaps)
      REMOVE_OVERLAPS=true; shift ;;
    --both-variants)
      BOTH_VARIANTS=true; shift ;;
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

case "$FORMAT" in
  ttf|otf) ;;
  *)
    echo "Unsupported --format: $FORMAT (expected ttf or otf)" >&2
    exit 2 ;;
esac

case "$TT_HINTING" in
  none|stem-grid) ;;
  *)
    echo "Unsupported --tt-hinting: $TT_HINTING (expected none or stem-grid)" >&2
    exit 2 ;;
esac

case "$CFF_HINTING" in
  auto|none) ;;
  *)
    echo "Unsupported --cff-hinting: $CFF_HINTING (expected auto or none)" >&2
    exit 2 ;;
esac

echo "==> Verifying fixed reference fonts in $ORIGINALS"
python3 "$REPO_ROOT/scripts/fetch_sources.py" --out "$ORIGINALS" ipamj-reference-font gj-reference-font

GW_DIR="$ORIGINALS/glyphwiki"
DUMP_TXT="$GW_DIR/dump_newest_only.txt"
DUMP_HISTORY="$GW_DIR/dump_all_versions.txt"
DUMP_TAR="$GW_DIR/dump.tar.gz"

if [[ ! -f "$DUMP_TXT" ]]; then
  if [[ -f "$DUMP_TAR" ]]; then
    echo "==> Extracting GlyphWiki dump from $DUMP_TAR"
    tar --no-same-owner -xzf "$DUMP_TAR" -C "$GW_DIR" dump_newest_only.txt dump_all_versions.txt
  else
    echo "Missing GlyphWiki dump ($DUMP_TXT or $DUMP_TAR). Run scripts/fetch_sources.py first." >&2
    exit 1
  fi
elif [[ -f "$DUMP_TAR" && ! -f "$DUMP_HISTORY" ]]; then
  echo "==> Extracting $DUMP_HISTORY from existing $DUMP_TAR"
  tar --no-same-owner -xzf "$DUMP_TAR" -C "$GW_DIR" dump_all_versions.txt
fi

BIN="$REPO_ROOT/target/release/moji-kage"
if [[ "$SKIP_BUILD" != "true" || ! -x "$BIN" ]]; then
  echo "==> Building release binary moji-kage"
  cargo build --release --manifest-path "$REPO_ROOT/Cargo.toml" -p moji-kage-cli --bin moji-kage
fi

IPAMJ_ZIP="$ORIGINALS/ipamj-reference-font/ipamjm00601.zip"
ACGJM_ZIP="$ORIGINALS/gj-reference-font/acgjm-20260818.zip"

EXTRA_OVERLAYS=()
if [[ -n "$AI_CATALOG" && -f "$AI_CATALOG" ]]; then
  EXTRA_OVERLAYS+=(--ai-catalog "$AI_CATALOG")
fi
if [[ -n "$OVERLAY_KAGE" && -f "$OVERLAY_KAGE" ]]; then
  EXTRA_OVERLAYS+=(--overlay-kage "$OVERLAY_KAGE")
fi

STYLES=()
if [[ "$STYLE" == "both" ]]; then
  STYLES=(mincho gothic)
else
  STYLES=("$STYLE")
fi

VARIANTS=()
if [[ "$BOTH_VARIANTS" == "true" ]]; then
  VARIANTS=(false true)
else
  VARIANTS=("$REMOVE_OVERLAPS")
fi

for st in "${STYLES[@]}"; do
  preset="$PARAMS"
  if [[ "$st" == "gothic" ]]; then
    preset="$GOTHIC_PARAMS"
  fi
  for clean in "${VARIANTS[@]}"; do
    suffix=""
    clean_args=()
    if [[ "$clean" == "true" ]]; then
      suffix="-clean"
      clean_args=(--remove-overlaps)
    fi
    sub_out="$OUT_DIR/${st}${suffix}"
    mkdir -p "$sub_out"
    echo "==> Building Bunsen ${st}${suffix} (--format $FORMAT, --tt-hinting $TT_HINTING, --cff-hinting $CFF_HINTING, --set all) -> $sub_out"
    "$BIN" build-font \
      --dump "$DUMP_TXT" \
      --ipamj "$IPAMJ_ZIP" \
      --acgjm "$ACGJM_ZIP" \
      --params "$preset" \
      --style "$st" \
      --format "$FORMAT" \
      --tt-hinting "$TT_HINTING" \
      --cff-hinting "$CFF_HINTING" \
      --set all \
      --verify true \
      "${EXTRA_OVERLAYS[@]}" \
      "${clean_args[@]}" \
      --out "$sub_out"
  done
done

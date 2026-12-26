#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

STYLE="both"
SET="all"
FACE="all"
FORMAT="ttf"
TT_HINTING="none"
CFF_HINTING="auto"
CFF_KEYING="cid"
CFF_SIMPLIFY="true"
CFF_SUBROUTINIZE="true"
VERTICAL="auto"
GPOS="auto"
LATIN_METRICS="proportional"
WEIGHT="regular"
FINISH="none"
FINISH_FEET=false
FINISH_CROSSBAR=false
VARIABLE=false
PACK_OTC=""
WOFF2=false
WOFF2_QUALITY="9"
OUT_DIR="/tmp/moji-eval/bunsen-release"
ORIGINALS="/tmp/moji-originals"
PARAMS="$REPO_ROOT/presets/mincho-v10-bunsen.json"
GOTHIC_PARAMS="$REPO_ROOT/presets/gothic-v7-bunsen.json"
AI_CATALOG="$REPO_ROOT/crates/moji-kage-editor/public/gj-catalog.json"
OVERLAY_KAGE="$REPO_ROOT/data/public-kage-patches.json"
JISX0213_OVERRIDES="$REPO_ROOT/data/jisx0213-default-overrides.json"
BACKWARD_COMPAT_PUP="$REPO_ROOT/data/backward-compat-pup.json"
PARTS_CONFIG="$REPO_ROOT/data/part-substitution-profiles.json"
PARTS_PROFILE="bunsen-aesthetic"
VERSION_STR=""
REMOVE_OVERLAPS=false
BOTH_VARIANTS=false
SKIP_BUILD=false

usage() {
  cat <<'EOF'
Usage: scripts/build_bunsen_fonts.sh [OPTIONS]

Compile and verify full (all: ~70,387-glyph MJ + GJ, or pancjk: Pan-CJK MJ + GJ + EX) Bunsen Mincho / Gothic TTF, OTF, OTC, or Variable fonts.

Options:
  --style <mincho|gothic|both> Font style(s) to build (default: both)
  --set <all|pancjk>           Font set to build: all (MJ+GJ) or pancjk (MJ+GJ+EX Unicode CJK/IVD/SVS) (default: all)
  --face <all|mj|gj|ex>        Pan-CJK face(s) to compile when --set pancjk (default: all)
  --format <ttf|otf|otc>       Output font format (default: ttf)
  --weight <light|regular|medium|bold> Static weight (default: regular; incompatible with --variable)
  --finish <none|book|wide>    Contextual Mincho terminal finish profile (default: none)
  --finish-feet                Enable paired enclosure feet adjustment (requires --finish book|wide)
  --finish-crossbar            Enable enclosed crossbar terminal adjustment (mincho only)
  --variable                   Build OpenType Variable Font (`wght` 300..400..700 across CFF2 or gvar)
  --tt-hinting <none|stem-grid> TrueType hinting mode (default: none)
  --cff-hinting <auto|none>    OpenType/CFF hinting mode (default: auto)
  --cff-keying <cid|name>      CFF keyspace mode (default: cid)
  --cff-simplify <true|false>  Pre-hinting EM contour simplification (default: true)
  --cff-subroutinize <true|false> CFF Global/LocalSubrs subroutinization (default: true)
  --vertical <auto|none>       Emit OpenType GSUB vert & VORG (OTF) (default: auto)
  --gpos <auto|none>           Emit OpenType GPOS (chws/vchw/halt/vhal/palt/vpal/kern) (default: auto)
  --latin-metrics <proportional|halfwidth> ASCII/Latin advance metrics mode (default: proportional)
  --pack-otc                   Also pack .otc/.ttc beside per-volume fonts (default: on for otf)
  --no-pack-otc                Do not pack .otc/.ttc when --format otf
  --woff2                      Also emit W3C WOFF 2.0 (.woff2) beside each per-volume .otf/.ttf
  --woff2-quality <1..11>      Brotli quality for --woff2 (default: 9)
  --out <DIR>                  Output root directory (default: /tmp/moji-eval/bunsen-release)
  --originals <DIR>            Directory for source archives (default: /tmp/moji-originals)
  --params <PATH>              MinchoParams JSON preset (default: presets/mincho-v10-bunsen.json)
  --gothic-params <PATH>       GothicParams JSON preset (default: presets/gothic-v7-bunsen.json)
  --ai-catalog <PATH>          AI-derived GJ catalog JSON (default: crates/moji-kage-editor/public/gj-catalog.json)
  --no-ai-catalog              Disable AI-derived GJ catalog overlay
  --overlay-kage <PATH>        Public KAGE patch JSON/TSV (default: data/public-kage-patches.json)
  --no-overlay-kage            Disable public KAGE patch overlay
  --jisx0213-overrides <PATH>  JIS X 0213:2004 default override & jp90 JSON (default: data/jisx0213-default-overrides.json)
  --no-jisx0213-overrides      Disable JIS X 0213:2004 default overrides and jp90
  --backward-compat-pup <PATH> Backward-compatible Plane-16 PUP JSON (default: data/backward-compat-pup.json)
  --no-backward-compat-pup     Disable backward-compatible Plane-16 PUP mappings
  --parts-config <PATH>        Part substitution config JSON (default: data/part-substitution-profiles.json)
  --parts-profile <NAME>       Part substitution profile name (default: bunsen-aesthetic)
  --no-parts-profile           Disable part substitution profile override
  --version-str <STR>          OpenType name ID 5 / head.fontRevision version string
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
    --set)
      SET="$2"; shift 2 ;;
    --face)
      FACE="$2"; shift 2 ;;
    --format)
      FORMAT="$2"; shift 2 ;;
    --weight)
      WEIGHT="$2"; shift 2 ;;
    --finish)
      FINISH="$2"; shift 2 ;;
    --finish-feet)
      FINISH_FEET=true; shift ;;
    --finish-crossbar)
      FINISH_CROSSBAR=true; shift ;;
    --variable)
      VARIABLE=true; shift ;;
    --tt-hinting)
      TT_HINTING="$2"; shift 2 ;;
    --cff-hinting)
      CFF_HINTING="$2"; shift 2 ;;
    --cff-keying)
      CFF_KEYING="$2"; shift 2 ;;
    --cff-simplify)
      CFF_SIMPLIFY="$2"; shift 2 ;;
    --cff-subroutinize)
      CFF_SUBROUTINIZE="$2"; shift 2 ;;
    --vertical)
      VERTICAL="$2"; shift 2 ;;
    --gpos)
      GPOS="$2"; shift 2 ;;
    --latin-metrics)
      LATIN_METRICS="$2"; shift 2 ;;
    --pack-otc)
      PACK_OTC="1"; shift ;;
    --no-pack-otc)
      PACK_OTC="0"; shift ;;
    --woff2)
      WOFF2=true; shift ;;
    --woff2-quality)
      WOFF2_QUALITY="$2"; shift 2 ;;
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
    --jisx0213-overrides)
      JISX0213_OVERRIDES="$2"; shift 2 ;;
    --no-jisx0213-overrides)
      JISX0213_OVERRIDES=""; shift ;;
    --backward-compat-pup)
      BACKWARD_COMPAT_PUP="$2"; shift 2 ;;
    --no-backward-compat-pup)
      BACKWARD_COMPAT_PUP=""; shift ;;
    --parts-config)
      PARTS_CONFIG="$2"; shift 2 ;;
    --parts-profile)
      PARTS_PROFILE="$2"; shift 2 ;;
    --no-parts-profile)
      PARTS_PROFILE=""; shift ;;
    --version-str)
      VERSION_STR="$2"; shift 2 ;;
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

case "$SET" in
  all|pancjk) ;;
  *)
    echo "Unsupported --set: $SET (expected all or pancjk)" >&2
    exit 2 ;;
esac

case "$FACE" in
  all|mj|gj|ex) ;;
  *)
    echo "Unsupported --face: $FACE (expected all, mj, gj, or ex)" >&2
    exit 2 ;;
esac

if [[ "$FACE" != "all" && "$SET" != "pancjk" ]]; then
  echo "--face $FACE requires --set pancjk" >&2
  exit 2
fi

case "$FORMAT" in
  ttf|otf|otc) ;;
  *)
    echo "Unsupported --format: $FORMAT (expected ttf, otf, or otc)" >&2
    exit 2 ;;
esac

case "$WEIGHT" in
  light|regular|medium|bold) ;;
  *)
    echo "Unsupported --weight: $WEIGHT (expected light, regular, medium, or bold)" >&2
    exit 2 ;;
esac

case "$FINISH" in
  none|book|wide) ;;
  *)
    echo "Unsupported --finish: $FINISH (expected none, book, or wide)" >&2
    exit 2 ;;
esac

if [[ "$FINISH" != "none" || "$FINISH_FEET" == "true" || "$FINISH_CROSSBAR" == "true" ]]; then
  if [[ "$STYLE" == "gothic" ]]; then
    echo "--finish/--finish-feet/--finish-crossbar require --style mincho" >&2
    exit 2
  fi
  if [[ "$FINISH_FEET" == "true" && "$FINISH" == "none" ]]; then
    echo "--finish-feet requires --finish book or wide" >&2
    exit 2
  fi
  if [[ "$VARIABLE" != "true" && "$FINISH" == "wide" && "$WEIGHT" != "regular" ]]; then
    echo "--finish wide requires --weight regular for static builds" >&2
    exit 2
  fi
fi

if [[ "$VARIABLE" == "true" ]]; then
  if [[ "$REMOVE_OVERLAPS" == "true" || "$BOTH_VARIANTS" == "true" ]]; then
    echo "--variable cannot be combined with --remove-overlaps or --both-variants" >&2
    exit 2
  fi
  if [[ "$WEIGHT" != "regular" ]]; then
    echo "--variable cannot be combined with non-regular --weight ($WEIGHT)" >&2
    exit 2
  fi
fi

if [[ -z "$PACK_OTC" ]]; then
  if [[ "$FORMAT" == "otf" ]]; then
    PACK_OTC="1"
  else
    PACK_OTC="0"
  fi
fi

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

case "$CFF_KEYING" in
  cid|name) ;;
  *)
    echo "Unsupported --cff-keying: $CFF_KEYING (expected cid or name)" >&2
    exit 2 ;;
esac

case "$VERTICAL" in
  auto|none) ;;
  *)
    echo "Unsupported --vertical: $VERTICAL (expected auto or none)" >&2
    exit 2 ;;
esac

case "$GPOS" in
  auto|none) ;;
  *)
    echo "Unsupported --gpos: $GPOS (expected auto or none)" >&2
    exit 2 ;;
esac

case "$LATIN_METRICS" in
  proportional|halfwidth) ;;
  *)
    echo "Unsupported --latin-metrics: $LATIN_METRICS (expected proportional or halfwidth)" >&2
    exit 2 ;;
esac

if ! [[ "$WOFF2_QUALITY" =~ ^[0-9]+$ ]] || (( WOFF2_QUALITY < 1 || WOFF2_QUALITY > 11 )); then
  echo "Unsupported --woff2-quality: $WOFF2_QUALITY (expected 1..11)" >&2
  exit 2
fi
if [[ "$WOFF2" == "true" && "$FORMAT" == "otc" ]]; then
  echo "--woff2 cannot be combined with --format otc (use --format otf --pack-otc --woff2)" >&2
  exit 2
fi

if [[ "$FACE" != "all" && "$FORMAT" == "otc" ]]; then
  echo "--face $FACE cannot be combined with --format otc (use --format otf --no-pack-otc then pack-otc)" >&2
  exit 2
fi

echo "==> Verifying fixed reference fonts in $ORIGINALS"
FETCH_SOURCES=(ipamj-reference-font gj-reference-font)
if [[ "$SET" == "pancjk" ]]; then
  FETCH_SOURCES+=(unicode-ucd unicode-ivd)
fi
python3 "$REPO_ROOT/scripts/fetch_sources.py" --out "$ORIGINALS" "${FETCH_SOURCES[@]}"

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
  cargo build --release --offline --manifest-path "$REPO_ROOT/Cargo.toml" -p moji-kage-cli --bin moji-kage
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
if [[ -n "$JISX0213_OVERRIDES" && -f "$JISX0213_OVERRIDES" ]]; then
  EXTRA_OVERLAYS+=(--jisx0213-overrides "$JISX0213_OVERRIDES")
fi
if [[ -n "$BACKWARD_COMPAT_PUP" && -f "$BACKWARD_COMPAT_PUP" ]]; then
  EXTRA_OVERLAYS+=(--backward-compat-pup "$BACKWARD_COMPAT_PUP")
fi
if [[ -n "$PARTS_PROFILE" ]]; then
  if [[ -z "$PARTS_CONFIG" || ! -f "$PARTS_CONFIG" ]]; then
    echo "--parts-profile requires existing --parts-config ($PARTS_CONFIG)" >&2
    exit 2
  fi
  EXTRA_OVERLAYS+=(--parts-config "$PARTS_CONFIG" --parts-profile "$PARTS_PROFILE")
fi
if [[ -n "$VERSION_STR" ]]; then
  EXTRA_OVERLAYS+=(--version-str "$VERSION_STR")
fi

PACK_ARGS=()
if [[ "$PACK_OTC" == "1" && "$FORMAT" != "otc" && "$FACE" == "all" ]]; then
  PACK_ARGS+=(--pack-otc)
fi
if [[ "$WOFF2" == "true" ]]; then
  PACK_ARGS+=(--woff2 --woff2-quality "$WOFF2_QUALITY")
fi

SET_ARGS=(--set "$SET")
SET_TAG=""
if [[ "$SET" == "pancjk" ]]; then
  SET_TAG="-pancjk"
  SET_ARGS+=(
    --face "$FACE"
    --unicode-data "$ORIGINALS/unicode-ucd/UnicodeData.txt"
    --ivd "$ORIGINALS/unicode-ivd/IVD_Sequences.txt"
    --svs "$ORIGINALS/unicode-ucd/StandardizedVariants.txt"
  )
fi

VAR_ARGS=()
if [[ "$VARIABLE" == "true" ]]; then
  VAR_ARGS+=(--variable)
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

FINISH_ARGS=(--finish "$FINISH")
if [[ "$FINISH_FEET" == "true" ]]; then
  FINISH_ARGS+=(--finish-feet)
fi
if [[ "$FINISH_CROSSBAR" == "true" ]]; then
  FINISH_ARGS+=(--finish-crossbar)
fi

for st in "${STYLES[@]}"; do
  preset="$PARAMS"
  st_finish_args=("${FINISH_ARGS[@]}")
  st_finish_desc="$FINISH"
  if [[ "$st" == "gothic" ]]; then
    preset="$GOTHIC_PARAMS"
    st_finish_args=()
    st_finish_desc="none"
  fi
  for clean in "${VARIANTS[@]}"; do
    suffix=""
    if [[ "$VARIABLE" == "true" ]]; then
      suffix="-vf"
    elif [[ "$WEIGHT" != "regular" ]]; then
      suffix="-${WEIGHT}"
    fi
    clean_args=()
    if [[ "$clean" == "true" ]]; then
      suffix="${suffix}-clean"
      clean_args=(--remove-overlaps)
    fi
    sub_out="$OUT_DIR/${st}${SET_TAG}${suffix}"
    mkdir -p "$sub_out"
    echo "==> Building Bunsen ${st}${SET_TAG}${suffix} (--format $FORMAT, --weight $WEIGHT, --finish $st_finish_desc, --finish-feet $FINISH_FEET, --finish-crossbar $FINISH_CROSSBAR, --variable $VARIABLE, --woff2 $WOFF2, --woff2-quality $WOFF2_QUALITY, --tt-hinting $TT_HINTING, --cff-hinting $CFF_HINTING, --cff-keying $CFF_KEYING, --vertical $VERTICAL, --gpos $GPOS, --latin-metrics $LATIN_METRICS, --set $SET, --face $FACE, --parts-profile ${PARTS_PROFILE:-none}, --version-str ${VERSION_STR:-default}) -> $sub_out"
    "$BIN" build-font \
      --dump "$DUMP_TXT" \
      --ipamj "$IPAMJ_ZIP" \
      --acgjm "$ACGJM_ZIP" \
      --params "$preset" \
      --style "$st" \
      --weight "$WEIGHT" \
      --format "$FORMAT" \
      --tt-hinting "$TT_HINTING" \
      --cff-hinting "$CFF_HINTING" \
      --cff-keying "$CFF_KEYING" \
      --cff-simplify "$CFF_SIMPLIFY" \
      --cff-subroutinize "$CFF_SUBROUTINIZE" \
      --vertical "$VERTICAL" \
      --gpos "$GPOS" \
      --latin-metrics "$LATIN_METRICS" \
      "${SET_ARGS[@]}" \
      --verify true \
      "${st_finish_args[@]}" \
      "${VAR_ARGS[@]}" \
      "${PACK_ARGS[@]}" \
      "${EXTRA_OVERLAYS[@]}" \
      "${clean_args[@]}" \
      --out "$sub_out"
  done
done

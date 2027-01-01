#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
# Reproducible end-to-end pipeline:
#   source ZIP (.otc + sources.tsv) -> Plain OFF5 -> export-off5-hybrid ->
#   Hybrid OFF5 (VARC + cubic GLYF) -> QA suite -> packaged release ZIP + SHA256SUMS.txt
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

STYLE="both"
SOURCE_ZIP_MINCHO=""
SOURCE_ZIP_GOTHIC=""
RELEASE_TAG=""
VERSION_TAG="v0.14.0"
ORIGINALS_DIR="work/originals"
OUT_DIR="work/off5-hybrid"
PYTHON_BIN="python3"
IUP_TOL="6.0"
MIN_PART_USES="2"
CORNER_MIN_USES="15"
SKIP_BUILD=0
ALLOW_ROLLING=0

usage() {
  cat <<'EOF'
Usage: scripts/build_off5_hybrid.sh [OPTIONS]

Options:
  --style mincho|gothic|both      Target style(s) (default: both)
  --source-zip-mincho PATH        Upstream Bunsen KAGE Mincho ZIP
  --source-zip-gothic PATH        Upstream Bunsen KAGE Gothic ZIP
  --release-tag TAG               Download missing source ZIPs from GitHub Release TAG
  --version-tag VER               Base version label (default: v0.14.0)
  --originals DIR                 Originals dir for glyphwiki/unicode-ivd (default: work/originals)
  --out DIR                       Output workspace dir (default: work/off5-hybrid)
  --python PATH                   Python 3.12 executable with fontTools 4.69+ / uharfbuzz (default: python3)
  --iup-tol FLOAT                 GVAR IUP tolerance (default: 6.0)
  --min-part-uses INT             Minimum VARC component uses (default: 2)
  --corner-min-uses INT           Minimum uses for bilinear corner masters (default: 15)
  --skip-build                    Skip building target/release/moji-kage
  --allow-rolling-glyphwiki       Pass --allow-rolling to fetch_sources.py for glyphwiki
  -h, --help                      Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --style) STYLE="$2"; shift 2 ;;
    --source-zip-mincho) SOURCE_ZIP_MINCHO="$2"; shift 2 ;;
    --source-zip-gothic) SOURCE_ZIP_GOTHIC="$2"; shift 2 ;;
    --release-tag) RELEASE_TAG="$2"; shift 2 ;;
    --version-tag) VERSION_TAG="$2"; shift 2 ;;
    --originals) ORIGINALS_DIR="$2"; shift 2 ;;
    --out) OUT_DIR="$2"; shift 2 ;;
    --python) PYTHON_BIN="$2"; shift 2 ;;
    --iup-tol) IUP_TOL="$2"; shift 2 ;;
    --min-part-uses) MIN_PART_USES="$2"; shift 2 ;;
    --corner-min-uses) CORNER_MIN_USES="$2"; shift 2 ;;
    --skip-build) SKIP_BUILD=1; shift ;;
    --allow-rolling-glyphwiki) ALLOW_ROLLING=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

case "$STYLE" in
  mincho|gothic|both) ;;
  *) echo "Invalid --style: $STYLE (expected mincho, gothic, or both)" >&2; exit 2 ;;
esac

mkdir -p "$OUT_DIR/dist" "$OUT_DIR/input" "$ORIGINALS_DIR"

if [[ "$SKIP_BUILD" -eq 0 ]]; then
  echo "==> Building release binary moji-kage"
  cargo build --release --locked -p moji-kage-cli --bin moji-kage
fi
MOJI_BIN="$REPO_ROOT/target/release/moji-kage"
if [[ ! -x "$MOJI_BIN" ]]; then
  echo "Missing binary: $MOJI_BIN (run without --skip-build)" >&2
  exit 1
fi

# Ensure GlyphWiki dump and Unicode IVD are available.
GW_TAR="$ORIGINALS_DIR/glyphwiki/dump.tar.gz"
GW_DUMP="$ORIGINALS_DIR/glyphwiki/dump_newest_only.txt"
IVD_FILE="$ORIGINALS_DIR/unicode-ivd/IVD_Sequences.txt"

if [[ ! -f "$IVD_FILE" ]]; then
  echo "==> Fetching unicode-ivd"
  "$PYTHON_BIN" scripts/fetch_sources.py --out "$ORIGINALS_DIR" unicode-ivd
fi
if [[ ! -f "$GW_DUMP" ]]; then
  if [[ ! -f "$GW_TAR" ]]; then
    echo "==> Fetching glyphwiki"
    rolling_args=()
    if [[ "$ALLOW_ROLLING" -eq 1 ]]; then
      rolling_args+=(--allow-rolling)
    fi
    "$PYTHON_BIN" scripts/fetch_sources.py --out "$ORIGINALS_DIR" "${rolling_args[@]}" glyphwiki
  fi
  echo "==> Extracting dump_newest_only.txt from $GW_TAR"
  tar -xzf "$GW_TAR" -C "$ORIGINALS_DIR/glyphwiki" dump_newest_only.txt
fi

download_source_zip() {
  local kind="$1" # Mincho | Gothic
  local dest="$OUT_DIR/input/BunsenKAGE${kind}-${VERSION_TAG}.zip"
  if [[ -f "$dest" ]]; then
    echo "$dest"
    return 0
  fi
  if [[ -z "$RELEASE_TAG" ]]; then
    echo "Missing source ZIP for ${kind}; pass --source-zip-$(echo "$kind" | tr '[:upper:]' '[:lower:]') or --release-tag" >&2
    exit 1
  fi
  echo "==> Downloading BunsenKAGE${kind}-${VERSION_TAG}.zip from release ${RELEASE_TAG}" >&2
  if command -v gh >/dev/null 2>&1; then
    gh release download "$RELEASE_TAG" \
      --pattern "BunsenKAGE${kind}-${VERSION_TAG}.zip" \
      --dir "$OUT_DIR/input" \
      --clobber >&2
  else
    curl -fsSL --retry 3 -o "$dest" \
      "https://github.com/sorane-dev/moji/releases/download/${RELEASE_TAG}/BunsenKAGE${kind}-${VERSION_TAG}.zip"
  fi
  echo "$dest"
}

run_style() {
  local st="$1" # mincho | gothic
  local cap
  local preset
  local finish_args=()
  local src_zip

  if [[ "$st" == "mincho" ]]; then
    cap="Mincho"
    preset="presets/mincho-v10-bunsen.json"
    finish_args=(--finish-book --finish-feet --finish-crossbar)
    src_zip="${SOURCE_ZIP_MINCHO:-}"
  else
    cap="Gothic"
    preset="presets/gothic-v7-bunsen.json"
    src_zip="${SOURCE_ZIP_GOTHIC:-}"
  fi

  if [[ -z "$src_zip" ]]; then
    src_zip="$(download_source_zip "$cap")"
  fi

  local ex_dir="$OUT_DIR/extract/$st"
  local base_dir="$OUT_DIR/base/$st"
  local exp_dir="$OUT_DIR/export/$st"
  local hyb_dir="$OUT_DIR/hybrid/$st"
  local qa_dir="$OUT_DIR/qa/$st"
  mkdir -p "$ex_dir" "$base_dir" "$exp_dir" "$hyb_dir" "$qa_dir"

  echo "==> [$st] 1/6 Extracting OTC and sources.tsv from $src_zip"
  "$PYTHON_BIN" - "$src_zip" "$ex_dir" <<'PY'
import sys
from pathlib import Path
from zipfile import ZipFile

src_zip = Path(sys.argv[1])
ex_dir = Path(sys.argv[2])
found_otc = False
found_tsv = False
with ZipFile(src_zip, "r") as z:
    for info in z.infolist():
        if info.is_dir():
            continue
        name = Path(info.filename).name
        if name.endswith("-VF.otc") and not found_otc:
            (ex_dir / name).write_bytes(z.read(info.filename))
            found_otc = True
        elif name == "sources.tsv" and not found_tsv:
            (ex_dir / "sources.tsv").write_bytes(z.read(info.filename))
            found_tsv = True
if not found_otc or not found_tsv:
    raise SystemExit(f"Expected *-VF.otc and sources.tsv in {src_zip}")
PY
  local otc_path
  otc_path="$(find "$ex_dir" -maxdepth 1 -name '*-VF.otc' | head -n 1)"
  local sources_tsv="$ex_dir/sources.tsv"

  local base_ttf="$base_dir/BunsenKAGE${cap}-OFF5-VF.ttf"
  local gid_map="$base_dir/${st}-gid-map.json"
  local base_json="$base_dir/${st}-build.json"

  echo "==> [$st] 2/6 Merging 3-face OTC -> baseline Plain OFF5"
  "$PYTHON_BIN" scripts/glyph_lab/bunsen_off5_merge.py \
    "$otc_path" "$base_ttf" \
    --dedup-cross-face \
    --gid-map-out "$gid_map" \
    --json-out "$base_json" \
    --force

  echo "==> [$st] 3/6 Exporting KAGE VARC + cubic GLYF JSONL"
  "$MOJI_BIN" export-off5-hybrid \
    --style "$st" \
    --sources "$sources_tsv" \
    --gid-map "$gid_map" \
    --gw-dump "$GW_DUMP" \
    --params "$preset" \
    --mode hybrid \
    --flatten-leaves \
    --min-part-uses "$MIN_PART_USES" \
    --skip-fallback-parts \
    --corner-min-uses "$CORNER_MIN_USES" \
    --keep-flat-verbatim \
    --ivd "$IVD_FILE" \
    --patches data/public-kage-patches.json \
    --parts-config data/part-substitution-profiles.json \
    --parts-profile bunsen-aesthetic \
    "${finish_args[@]}" \
    --out-dir "$exp_dir"

  local hyb_ttf="$hyb_dir/BunsenKAGE${cap}-OFF5-Hybrid-VF.ttf"
  local build_json="$hyb_dir/hybrid-build.json"
  echo "==> [$st] 4/6 Assembling Hybrid OFF5 VF ($hyb_ttf)"
  "$PYTHON_BIN" scripts/glyph_lab/bunsen_off5_hybrid.py \
    --template "$base_ttf" \
    --export-dir "$exp_dir" \
    --out "$hyb_ttf" \
    --two-weight \
    --iup-tol "$IUP_TOL" \
    --report-json "$build_json"

  local qa_json="$qa_dir/hybrid-qa.json"
  local verify_json="$qa_dir/verify-font.json"
  echo "==> [$st] 5/6 Running Hybrid OFF5 QA suite"
  "$PYTHON_BIN" scripts/glyph_lab/check_off5_hybrid.py \
    "$base_ttf" "$hyb_ttf" \
    --report-json "$qa_json" \
    --verify-json "$verify_json" \
    --verify-bin "$MOJI_BIN"

  local out_zip="$OUT_DIR/dist/BunsenKAGE${cap}-OFF5-Hybrid-${VERSION_TAG}.zip"
  echo "==> [$st] 6/6 Packaging $out_zip"
  "$PYTHON_BIN" scripts/glyph_lab/package_off5.py \
    "$src_zip" "$hyb_ttf" \
    --hybrid \
    --gid-map "$gid_map" \
    --qa-json "$qa_json" \
    --verify-json "$verify_json" \
    --build-report-json "$build_json" \
    --version-tag "$VERSION_TAG" \
    --out-zip "$out_zip"
}

if [[ "$STYLE" == "mincho" || "$STYLE" == "both" ]]; then
  run_style mincho
fi
if [[ "$STYLE" == "gothic" || "$STYLE" == "both" ]]; then
  run_style gothic
fi

echo "==> Writing and verifying SHA256SUMS.txt"
(
  cd "$OUT_DIR/dist"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum ./*.zip | sed 's| \./| |' > SHA256SUMS.txt
    sha256sum -c SHA256SUMS.txt
  else
    shasum -a 256 ./*.zip | sed 's| \./| |' > SHA256SUMS.txt
    shasum -a 256 -c SHA256SUMS.txt
  fi
)
echo "Done: $OUT_DIR/dist/"

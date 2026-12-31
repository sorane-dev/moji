#!/usr/bin/env bash
# Reproduce the two static studies and typeset the comparison. No font binaries
# or reference-font changes are deployed. Run with Python 3.12 and a C++20 compiler.
set -euo pipefail
cd "$(dirname "$0")/.."
originals=${1:?Pass the source directory shared with build_handwriting_site.sh}
dest=${2:-site/public/bunsen/study/data}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export OPENBLAS_NUM_THREADS=1
python3 scripts/fetch_sources.py --out "$originals" ipamj-reference-font gj-reference-font
extra="$tmp/extra"
mkdir -p "$extra/GJ"
unzip -p "$originals/gj-reference-font/acgjm-20260818.zip" '*acgjm.ttf' > "$extra/acgjm.ttf"
unzip -p "$originals/ipamj-reference-font/ipamjm00601.zip" '*ipamjm.ttf' > "$tmp/ipamjm.ttf"

# All final inputs are pinned by SHA-256 in noto_parts, repertoire and supplements.
fetch() {
  curl -fsSL --retry 4 --retry-all-errors --connect-timeout 15 --max-time 240 "$1" -o "$2"
}
verify() {
  printf '%s  %s\n' "$1" "$2" | sha256sum -c -
}
releases=https://github.com/sorane-dev/moji/releases/download
cjk=https://raw.githubusercontent.com/notofonts/noto-cjk/f8d157532fbfaeda587e826d4cd5b21a49186f7c
for style in Sans Serif; do
  file=Noto${style}CJK-Regular.ttc
  fetch "$cjk/$style/OTC/$file" "$tmp/$file"
done
for family in Gothic Mincho; do
  file=BunsenKAGE$family-v0.14.0.zip
  fetch "$releases/bunsen-v0.14.0/$file" "$tmp/$file"
done
fetch https://www.unicode.org/ivd/data/2026-08-03/IVD_Sequences.txt "$tmp/IVD_Sequences.txt"
preview="$releases/bunsen-gothic-v0.25.0-preview.2"
file=BunsenGothic-GJ-Regular.woff2
fetch "$preview/$file" "$extra/$file"
fetch "$preview/BunsenGothic-v0.25.0-preview.2.zip" "$tmp/preview.zip"
verify c601f4d58722ac7440b4e573cafbb717e78a3d22784e9efe82a42578006ea240 "$tmp/preview.zip"
for notice in NOTICE.txt OFL.txt; do
  unzip -p "$tmp/preview.zip" "*/GJ/$notice" > "$extra/GJ/$notice"
done

google=https://raw.githubusercontent.com/google/fonts/d50d12f162efc7bde4ce60f64b03949c56c9f317
fetch "$google/ofl/notoserifhentaigana/NotoSerifHentaigana%5Bwght%5D.ttf" "$extra/NotoSerifHentaigana[wght].ttf"
revision=3aa4d30ee04254d3d0a69c500de7fda494e3b302
fetch "https://codeload.github.com/notofonts/hentaigana/zip/$revision" "$tmp/glyphs.zip"
verify 649438edf7253a56ccd10218d95103aea3fa9e154729f27fb5cdd084ae270a2c "$tmp/glyphs.zip"
package=sources/NotoSansHentaigana.glyphspackage
unzip -q "$tmp/glyphs.zip" "hentaigana-$revision/$package/*" "hentaigana-$revision/OFL.txt" -d "$tmp"
cp "$tmp/hentaigana-$revision/OFL.txt" "$extra/OFL.txt"

python3 -m venv "$tmp/venv"
bin="$tmp/venv/bin"
"$bin/python" -m pip install --disable-pip-version-check -q \
  -r scripts/glyph_lab/requirements-replay.txt
# Keep optional build dependencies (notably HarfBuzz repacking) out of fontmake.
python3 -m venv "$tmp/fontmake"
"$tmp/fontmake/bin/python" -m pip install --disable-pip-version-check -q \
  -r scripts/glyph_lab/noto_bunsen/requirements-sans.txt
SOURCE_DATE_EPOCH=1749152520 "$tmp/fontmake/bin/fontmake" \
  -g "$tmp/hentaigana-$revision/$package" -o ttf -M --output-dir "$tmp/masters" --no-check-compatibility
cp "$tmp/masters/NotoSansHentaigana-Regular.ttf" "$extra/"
(
  cd scripts/glyph_lab
  "$bin/python" -m noto_bunsen "$tmp" "$tmp" "$tmp/IVD_Sequences.txt" "$tmp/build" --supplements "$extra" --jobs 2
  "$bin/python" -m noto_bunsen.plates "$tmp/build/BunsenStudy-v0.004" \
    "$tmp/ipamjm.ttf" "$extra/acgjm.ttf" "$tmp/sheets"
  "$bin/python" -m noto_bunsen.harai "$tmp/build/BunsenStudy-v0.004" \
    "$tmp" "$tmp" "$tmp/build" --jobs 2 --sheets "$tmp/sheets"
  "$bin/python" -m noto_bunsen.joins "$tmp/build/BunsenStudySans-v0.005" \
    "$extra/acgjm.ttf" "$tmp/build" --sheets "$tmp/sheets"
  "$bin/python" -m noto_bunsen.contacts "$tmp/build/BunsenStudySans-v0.006" \
    "$extra/acgjm.ttf" "$tmp/build" --sheets "$tmp/sheets"
  "$bin/python" -m noto_bunsen.spacing "$tmp/build/BunsenStudySans-v0.007" \
    "$extra/acgjm.ttf" "$tmp/build" --sheets "$tmp/sheets"
  "$bin/python" -m noto_bunsen.strokes "$tmp/build/BunsenStudySans-v0.008" \
    "$extra/acgjm.ttf" "$tmp/build" --sheets "$tmp/sheets"
  "$bin/python" -m noto_bunsen.contours "$tmp/build/BunsenStudySans-v0.009" \
    "$extra/acgjm.ttf" "$tmp/build" --sheets "$tmp/sheets"
)
mkdir -p "$dest"
cp "$tmp/sheets/"* "$dest/"
cp -R "$tmp/build/BunsenStudy-v0.004/"{NOTICE.txt,OFL.txt,UPSTREAM} "$dest/"
cp "$tmp/build/BunsenStudySans-v0.005/NOTICE.txt" "$dest/NOTICE-0.005.txt"
cp "$tmp/build/BunsenStudySans-v0.006/NOTICE.txt" "$dest/NOTICE-0.006.txt"
cp "$tmp/build/BunsenStudySans-v0.007/NOTICE.txt" "$dest/NOTICE-0.007.txt"
cp "$tmp/build/BunsenStudySans-v0.008/NOTICE.txt" "$dest/NOTICE-0.008.txt"
cp "$tmp/build/BunsenStudySans-v0.009/NOTICE.txt" "$dest/NOTICE-0.009.txt"
cp "$tmp/build/BunsenStudySans-v0.010/NOTICE.txt" "$dest/NOTICE-0.010.txt"

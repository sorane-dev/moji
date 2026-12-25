#!/usr/bin/env bash
# Usage: build_fit_raster.sh FREETYPE_2_13_2_SRC BUILD_DIR OUTPUT_WASM [RENDERER_C]
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
src=$(realpath "$1")
renderer=$(realpath "${4:-$lab/fit_raster.c}")
build=$(realpath -m "$2")
output=$(realpath -m "$3")
mkdir -p "$build" "$(dirname "$output")"
cd "$build"
cc=${CC:-clang}
flags=(--target=wasm32-wasi -fwasm-exceptions -mllvm -wasm-enable-sjlj -O3 -DNDEBUG -DFT2_BUILD_LIBRARY -fvisibility=hidden
       -ffunction-sections -fdata-sections
       -I"$build" -I"$src/include" -I"$src/src")
# WASI SDK can be used directly. For a split LLVM toolchain, set
# WASI_SYSROOT, WASI_RUNTIME and WASI_LD to the extracted packages.
if [[ -n "${WASI_SYSROOT:-}" ]]; then flags+=("--sysroot=$WASI_SYSROOT"); fi
grep -E '^FT_USE_MODULE\(.* (tt_driver_class|cff_driver_class|psaux_module_class|psnames_module_class|pshinter_module_class|sfnt_module_class|ft_smooth_renderer_class) ' \
    "$src/include/freetype/config/ftmodule.h" > modules.h
flags+=('-DFT_CONFIG_MODULES_H="modules.h"')
sources=(base/ftbase base/ftinit base/ftsystem base/ftdebug base/ftmm
         base/ftglyph base/ftbitmap base/ftbbox base/ftbdf sfnt/sfnt
         truetype/truetype cff/cff psaux/psaux pshinter/pshinter psnames/psnames
         smooth/smooth gzip/ftgzip)
if [[ ${FIT_AUTOFIT:-0} == 1 ]]; then
  grep -E '^FT_USE_MODULE\(.* autofit_module_class ' "$src/include/freetype/config/ftmodule.h" >> modules.h
  sources+=(autofit/autofit)
  flags+=(-DFIT_AUTOFIT=1)
fi
objects=()
for source in "${sources[@]}"; do
  target="${source##*/}.o"
  local_flags=()
  # Keep custom streams in ftobjs. Omit ftsystem's path-based file I/O.
  if [[ "$source" == base/ftsystem ]]; then local_flags+=(-DFT_CONFIG_OPTION_DISABLE_STREAM_SUPPORT); fi
  unit="$src/src/$source.c"
  if [[ "$source" == smooth/smooth ]]; then
    # FreeType 2.13.2 normally chooses recursive quadratic subdivision on
    # wasm32. Use its scalar 64-bit DDA as on aarch64, matching native x86.
    cp "$unit" "$build/smooth.c"
    sed '/^#if FT_SSE2 .*||/,/^#endif/ s/^#  define BEZIER_USE_DDA  0$/#  define BEZIER_USE_DDA  1/' \
        "$src/src/smooth/ftgrays.c" > "$build/ftgrays.c"
    local_flags+=(-I"$src/src/smooth")
    unit="$build/smooth.c"
  fi
  "$cc" "${flags[@]}" "${local_flags[@]}" -c "$unit" -o "$target"
  objects+=("$target")
done
"$cc" "${flags[@]}" -I"$lab" -c "$renderer" -o fit_raster.o
if [[ -n "${WASI_RUNTIME:-}" ]]; then
  "${WASI_LD:-wasm-ld}" --no-entry --strip-all --gc-sections -z stack-size=1048576 \
    --max-memory=134217728 "$WASI_SYSROOT/lib/wasm32-wasi/crt1-reactor.o" \
    "${objects[@]}" fit_raster.o -L"$WASI_SYSROOT/lib/wasm32-wasi" -lsetjmp -lc -lm \
    "$WASI_RUNTIME/libclang_rt.builtins-wasm32.a" --export=_initialize -o "$output"
else
  "$cc" "${flags[@]}" -mexec-model=reactor -Wl,--strip-all,--gc-sections,-z,stack-size=1048576,--max-memory=134217728 \
    "${objects[@]}" fit_raster.o -lsetjmp -o "$output"
fi
sha256sum "$output"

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
  if [[ -n "${CLOUDFLARE_ACCOUNT_ID:-}" && -n "${CLOUDFLARE_API_TOKEN:-}" ]]; then
    python3 - "$BUCKET" "$PREFIX" "$OUT" <<'PY'
import concurrent.futures
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

bucket, prefix, out_dir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
token = os.environ["CLOUDFLARE_API_TOKEN"]

files = sorted(out_dir.glob("*.bin"))
manifest = out_dir / "manifest.json"
if manifest.is_file():
    files.append(manifest)

if not files:
    raise SystemExit(f"No shard files found in {out_dir}")


def upload_one(path: Path) -> tuple[str, int]:
    key = f"{prefix}/{path.name}"
    encoded_key = urllib.parse.quote(key, safe="/")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/r2/buckets/{bucket}/objects/{encoded_key}"
    data = path.read_bytes()
    ct = "application/json" if path.name == "manifest.json" else "application/octet-stream"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": ct,
        "Cache-Control": "public, max-age=31536000, immutable",
    }
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="PUT")
            with urllib.request.urlopen(req, timeout=60) as resp:
                if 200 <= resp.status < 300:
                    return key, len(data)
                raise RuntimeError(f"HTTP {resp.status}")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            last_err = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403):
                raise
            time.sleep(0.5 * attempt)
    raise RuntimeError(f"Failed to upload {key}: {last_err}")


done = 0
total_bytes = 0
with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
    futs = [pool.submit(upload_one, p) for p in files]
    for fut in concurrent.futures.as_completed(futs):
        _, size = fut.result()
        done += 1
        total_bytes += size
        if done % 100 == 0 or done == len(files):
            print(f"    uploaded {done}/{len(files)} ({total_bytes} bytes)")
PY
  else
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
  fi
  echo "==> Upload complete: ${BUCKET}/${PREFIX}/"
else
  echo "==> Shards generated locally in ${OUT} (pass --upload to push to R2 ${BUCKET}/${PREFIX}/)."
fi

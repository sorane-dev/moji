"""Build one self-contained HTML file for file:// use, or refresh the small dictionary."""

import argparse
import gzip
import json
import shutil
import subprocess
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

from prepare import LAB, PROBES, ROOT, SPECIMENS

WEB = ROOT / "crates/moji-type-lab/web"
PRESET = ROOT / "presets/type-lab"
DEMO = (
    PROBES
    + SPECIMENS
    + "魚空言月目竹晴艹氵夏秋冬都銀河花火光雷鳴庭圃心時高崎神社幹豊響鳥梅桜雪道聞刊"
    + "出細太正小鉛紙體龜𠮷𩸽𠮟﨑吉髙辺邊邉辻戸瀬信愛令和安家密華赤緑黄天地左右上下人名力"
    + "点古技術形建築二四五六七八九十萬百千室験研究駅会港毎芸市未音楽草鉄路雑誌理科学桐村遠泳歩樹岩位彼勝楷平処枠顔鈴"
)
WASM = "wasm32-unknown-unknown"


def sample(source, dest):
    raw = json.loads(source.read_text())
    queue = [
        f"u{ord(c):04x}" + suffix
        for c in dict.fromkeys(DEMO)
        for suffix in ("", "-j", "-01", "-02", "-03", "-04")
    ]
    small = {}
    while queue:
        key = queue.pop()
        if key in small or key not in raw:
            continue
        small[key] = raw[key]
        for record in raw[key].split("$"):
            fields = record.strip().split(":")
            if fields[0] == "99" and len(fields) >= 8:
                queue.append(fields[7].strip())
    dest.write_text(
        json.dumps(small, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    )
    print(f"Wrote {len(small)} definitions to {dest}")


def compile_wasm(path):
    subprocess.run(
        [
            "cargo",
            "build",
            "--locked",
            "--release",
            "--lib",
            "-p",
            "moji-type-lab",
            "--target",
            WASM,
        ],
        cwd=ROOT,
        check=True,
    )
    local = LAB / "tools/bin/wasm-bindgen"
    tool = local if local.exists() else shutil.which("wasm-bindgen")
    if not tool:
        raise SystemExit("Install wasm-bindgen-cli matching Cargo.lock (0.2.130).")
    subprocess.run(
        [
            tool,
            "--target",
            "no-modules",
            "--out-name",
            "lab",
            "--out-dir",
            path,
            ROOT / "target" / WASM / "release/moji_type_lab.wasm",
        ],
        check=True,
    )


def build(args):
    dst = args.out
    if args.refresh_sample:
        sample(args.dict, PRESET / "sample.json")
    if not args.no_compile:
        compile_wasm(args.wasm)
    dictionary = json.loads(args.dict.read_text())
    data = json.dumps(dictionary, ensure_ascii=False, separators=(",", ":")).encode()
    count = sum(
        f"u{ord(c):04x}" in dictionary or f"u{ord(c):04x}-j" in dictionary
        for c in dict.fromkeys(DEMO)
    )
    if count == 0:
        raise SystemExit("No dictionary entries.")
    payload = {
        "dictionary": data,
        "optics": (PRESET / "optics.safetensors").read_bytes(),
        "layout": (PRESET / "layout.safetensors").read_bytes(),
        "rhythm": (PRESET / "rhythm.safetensors").read_bytes(),
        "wasm": (args.wasm / "lab_bg.wasm").read_bytes(),
    }
    ids = {k: sha256(v).hexdigest() for k, v in payload.items()}
    assets = {
        k: b64encode(gzip.compress(v, compresslevel=9, mtime=0)).decode()
        for k, v in payload.items()
    }
    template = (WEB / "index.html").read_text()
    worker = (args.wasm / "lab.js").read_text() + "\n" + (WEB / "worker.js").read_text()
    values = {
        "css": (WEB / "style.css").read_text(),
        "js": (WEB / "lab.js").read_text(),
        "profiles": (PRESET / "profiles.json").read_text(),
        "ids": json.dumps(ids),
        "worker": worker,
        "assets": json.dumps(assets, separators=(",", ":")),
        "count": f"{len(dictionary):,}",
        "notice": escape((PRESET / "GLYPHWIKI.txt").read_text(encoding="utf-8-sig")),
    }
    for name, text in values.items():
        slot = "{{" + name + "}}"
        if slot not in template:
            raise ValueError(f"unused template value {name}")
        template = template.replace(slot, text)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(template, encoding="utf-8")
    print(
        f"{len(dictionary)} definitions, {dst.stat().st_size / 1048576:.2f} MiB, {dst}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    full = LAB / "dictionary.json"
    parser.add_argument(
        "--dict", type=Path, default=full if full.exists() else PRESET / "sample.json"
    )
    parser.add_argument("--refresh-sample", action="store_true")
    parser.add_argument("--no-compile", action="store_true")
    parser.add_argument("--wasm", type=Path, default=LAB / "wasm")
    parser.add_argument("--out", type=Path, default=LAB / "index.html")
    build(parser.parse_args())

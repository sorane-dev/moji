"""Serve the local CPU drawing studio and optional archival facsimiles.

The only static exports are bundled demo pages, proof fonts and notices.
No file path input, directory serving, subprocesses or remote connections.
"""

import argparse
from base64 import b64encode
from functools import lru_cache
import hashlib
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import re
from threading import Lock
import traceback
from urllib.parse import parse_qs, urlsplit

from PIL import Image
import cv2
import torch
import studio
from sources import ROOT
from viewer import stylesheet

PAGES = "index report read workshop proofs finish kage nibs studio specimen motions native forms compose family syllables ribbons comparison weight intervals recheck spelling linked brush folio books jibo cast tree foundry mixed bench outline pieces frames roles check marks press sketch archive rare few pair proof sorts recurring sizes columns rules kana notices".split()
CAST_DIRS = ["cast-test-test/fonts", "cast-test-gallery/fonts"]
DIRECTORIES = [
    "jibo-demo",
    *CAST_DIRS,
    "tree-test/fonts",
    "tree-gallery/fonts",
    "check-test/gothic/fonts",
    "check-test/mincho/fonts",
    "check-gallery/gothic/fonts",
    "check-gallery/mincho/fonts",
    "spacing-axis-test/fonts",
    "cubic-test/fonts",
    "cubic-gallery/fonts",
    "cubic-examples/fonts",
    "frame-test/fonts",
    "frame-gallery/fonts",
    "elastic-test",
    "elastic-final",
    "elastic-extra",
    "atlas-test",
    "atlas-extra",
    "atlas-final",
    "roles-gallery/fonts",
    "roles-test/fonts",
    "roles-examples/fonts",
    "kana-press-test/fonts",
    "kana-press-final/fonts",
    "kana-press-extra/fonts",
    "marks-test/fonts",
    "press-proof-test/fonts",
    "press-mixed-test/fonts",
    "fused-test/fonts",
    "lineal-test/fonts",
    "lot-proof",
]
MIME = {
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".txt": "text/plain; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}
MAX_BODY = 12_000_000
LOCK = Lock()


def proof_assets(root):
    for sub in DIRECTORIES:
        base = root / sub
        for file in sorted(base.rglob("*")):
            if (
                file.is_file()
                and file.resolve().is_relative_to(base.resolve())
                and (
                    file.name == "SOURCE.txt"
                    or file.name.endswith("-OFL.txt")
                    or (
                        sub in CAST_DIRS
                        and file.name
                        in (
                            "pressure.otf",
                            "placed.otf",
                            "light.otf",
                            "open.otf",
                            "transfer.otf",
                            "traced.otf",
                        )
                    )
                    or (file.name.startswith("InkLab") and file.suffix in (".ttf", ".otf"))
                )
            ):
                yield file.relative_to(root).as_posix()


@lru_cache(maxsize=1)
def book_index(root):
    out = {}
    for j, file in enumerate(sorted((root / "sources/codh/data").glob("train-*.parquet"))):
        for i, row in enumerate(json.loads((root / f"crops/pages-{j}.json").read_text())):
            out[row["id"]] = (file, i, row)
    return out


@lru_cache(maxsize=2)
def scan(root, name):
    import pyarrow.parquet as pq

    if name not in book_index(root):
        raise ValueError("この版面はローカルにありません")
    file, offset, info = book_index(root)[name]
    pf = pq.ParquetFile(file)
    group = 0
    while offset >= pf.metadata.row_group(group).num_rows:
        offset -= pf.metadata.row_group(group).num_rows
        group += 1
    for batch in pf.iter_batches(8, row_groups=[group], use_threads=False):
        if offset >= len(batch):
            offset -= len(batch)
            continue
        row = batch.slice(offset, 1).to_pylist()[0]
        raw = row["image"]["bytes"]
        if row["image_id"] != name or hashlib.sha256(raw).hexdigest() != info["sha"]:
            raise ValueError("資料の版が一致しません")
        with Image.open(BytesIO(raw)) as img:
            buf = BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=94)
        return (
            b64encode(buf.getvalue()).decode("ascii"),
            row["objects"],
            int(row["width"]),
            int(row["height"]),
        )
    raise ValueError("画像を開けませんでした")


def facsimile(root, query):
    q = parse_qs(query, max_num_fields=13)
    name = q.get("name", [""])[0]
    data, obj, w, h = scan(root, name)
    boxes = []
    captions = []
    for pos, txt in enumerate(q.get("index", [])[:12]):
        index = int(txt)
        if not 0 <= index < len(obj["bbox"]):
            raise ValueError("注釈の番号を確認してください")
        x, y, width, height = map(round, obj["bbox"][index])
        color = ["#d83614", "#007e8b"][pos % 2]
        boxes.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" stroke="{color}" stroke-width="4" fill="{color}" fill-opacity=".08"/>'
        )
        code = obj["category"][index]
        label = escape(code)
        if re.fullmatch(r"U\+[0-9A-Fa-f]{4,6}", code) and int(code[2:], 16) <= 0x10FFFF:
            ch = chr(int(code[2:], 16))
            if ch.isprintable():
                label = escape(ch) + "　" + label
        captions.append(f'<b style="color:{color}">注釈 {index + 1}　{label}</b>')
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>版面を照合</title>
<style>{stylesheet()} input:not(:checked)~svg rect{{display:none}} svg{{width:100%}}</style>
<header><b>版面を照合</b><code>{escape(name)}</code>{"　".join(captions)}</header>
<p>『日本古典籍くずし字データセット』（国文研ほか所蔵／CODH加工）<a href="https://doi.org/10.20676/00000340">原資料</a>を再圧縮し注釈枠を追加。<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>。</p>
<input id="boxes" type="checkbox" checked><label for="boxes">注釈を表示</label>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"><image href="data:image/jpeg;base64,{data}" width="{w}" height="{h}"/>{"".join(boxes)}</svg></html>"""


@lru_cache(maxsize=2)
def formula_catalog(root):
    from pieces_data import read_ids

    rows = json.loads((root / "pieces/ids.json").read_text())["splits"]
    used = {q for c, q, j in rows["train"]}
    known = {c for c, q, j in rows["train"]}
    return read_ids(root / "sources/IDS.TXT"), used, known


def decompose(root, query):
    value = parse_qs(query, max_num_fields=2).get("text", [""])[0].strip()
    if not 1 <= len(value) <= 12 or len(set(value)) != len(value) or not value.isprintable():
        raise ValueError("異なる漢字を1〜12字、空白を入れずに指定してください")
    entries, used, known = formula_catalog(root)
    letters = []
    for c in value:
        hit = entries.get(c)
        if not hit:
            raise ValueError(c + " は二部品の左右・上下の式が見つかりません")
        formula, j = hit
        letters.append(dict(c=c, id=formula, hasJ=j, training=c in known or formula in used))
    return letters


class Local(BaseHTTPRequestHandler):
    server_version = "InkLab"
    sys_version = ""
    timeout = 45

    def log_message(self, fmt, *args):
        pass

    def send(self, status, data, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        standalone = urlsplit(self.path).path in (
            "/brush.html",
            "/report.html",
            "/nibs.html",
            "/kage.html",
            "/finish.html",
            "/read.html",
            "/workshop.html",
            "/proofs.html",
            "/compose.html",
            "/family.html",
            "/syllables.html",
            "/ribbons.html",
            "/comparison.html",
            "/weight.html",
            "/intervals.html",
        )
        policy = (
            "default-src 'none'; style-src 'unsafe-inline'; font-src data:; img-src data: blob:; script-src 'unsafe-inline' 'wasm-unsafe-eval'; worker-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            if standalone
            else "default-src 'none'; img-src data: blob: 'self'; style-src 'unsafe-inline'; font-src 'self' data: blob:; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        self.wfile.write(data)

    def body(self, data, status=200):
        return self.send(
            status,
            json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode(),
            "application/json; charset=utf-8",
        )

    def endpoint(self, root, uri):
        key = uri.path
        if self.command == "POST":
            if key not in ("/api", "/trace"):
                return self.body({"error": "不明な操作です"}, 404)
            if self.headers.get_content_type() != "application/json":
                return self.body({"error": "JSON を指定してください"}, 415)
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY or "Transfer-Encoding" in self.headers:
                return self.body({"error": "入力が大きすぎます"}, 413)
            obj = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("オブジェクトが必要です")
            with LOCK:
                result = studio.trace(root, obj) if key == "/trace" else studio.create(root, obj)
            return self.body(result)
        if key == "/options":
            with LOCK:
                state = {k: (root / k / "model.safetensors").is_file() for k in ("cast", "tree")}
                return self.body(studio.options(root) | dict(ready=state))
        if key == "/ids":
            with LOCK:
                return self.body(decompose(root, uri.query))
        if key == "/page":
            with LOCK:
                page = facsimile(root, uri.query)
            return self.send(200, page.encode("utf-8"), MIME[".html"])
        if key == "/favicon.ico":
            return self.send(204, b"", "image/x-icon")
        if key == "/":
            key = "/studio.html"
        name = key[1:]
        if re.fullmatch(r"plates/(columns|roles|kana|cast|tree|jibo)/[a-f0-9]{32}\.png", name):
            file = (root / name).resolve()
            if file.is_relative_to(root) and file.is_file():
                art = file.read_bytes()
                if file.stem == hashlib.sha256(art).hexdigest()[:32]:
                    return self.send(200, art, "image/png")
            return self.body({"error": "試し刷りがありません"}, 404)
        if name not in self.server.assets and any(
            name.startswith(sub + "/") for sub in DIRECTORIES
        ):
            # Newly completed experiments may have written proofs after
            # startup. Admit only the same explicit proof inventory.
            self.server.assets = set(proof_assets(root)) | {p + ".html" for p in PAGES}
        if name.endswith("/") and any(name.startswith(sub + "/") for sub in DIRECTORIES):
            notices = [
                asset
                for asset in sorted(self.server.assets)
                if asset.startswith(name) and asset.endswith(".txt")
            ]
            if notices:
                body = "\n\n".join((root / item).read_text() for item in sorted(notices))
                return self.send(200, body.encode(), MIME[".txt"])
        if name in self.server.assets:
            file = (root / name).resolve()
            if file.is_relative_to(root) and file.is_file():
                return self.send(200, file.read_bytes(), MIME[file.suffix])
        return self.body({"error": "この資料はまだ生成されていません"}, 404)

    def handle_local(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        if (
            host not in (f"127.0.0.1:{port}", f"localhost:{port}")
            or self.headers.get("Origin", "http://" + host) != "http://" + host
        ):
            return self.body({"error": "同一オリジンから接続してください"}, 403)
        if (
            self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none")
            and self.command == "POST"
        ):
            return self.body({"error": "同一オリジンから接続してください"}, 403)
        try:
            self.endpoint(self.server.root, urlsplit(self.path))
        except (BrokenPipeError, ConnectionResetError):
            return
        except (
            ValueError,
            KeyError,
            OverflowError,
            RecursionError,
            TypeError,
            IndexError,
            Image.DecompressionBombError,
        ) as err:
            msg = (
                str(err)
                .replace(str(self.server.root), "…")[:200]
                .encode("utf8", "replace")
                .decode()
            )
            self.body({"error": msg or "入力形式を確認してください"}, 400)
        except OSError:
            self.body(
                {
                    "error": "文字資料または画像を読み込めませんでした。手本と準備手順を確認してください。"
                },
                400,
            )
        except Exception:
            traceback.print_exc()
            self.body({"error": "候補を作れませんでした。入力を変えてみてください。"}, 500)

    do_GET = handle_local
    do_POST = handle_local


def serve(root, port=8765, threads=3):
    from viewer import write_page

    root = root.resolve()
    torch.set_num_threads(threads)
    cv2.setNumThreads(1)
    write_page(root, "studio", {})
    write_page(root, "foundry", {})
    write_page(root, "native", {})
    if (root / "folio-flow/model.safetensors").exists() and (root / "folio/test.npz").exists():
        from folio_draft import inventory

        write_page(root, "folio", inventory(root))
    if (root / "linked-ink/model.safetensors").exists():
        from linked_draft import inventory as linked_inventory

        write_page(root, "linked", linked_inventory(root))
    from mixed_viewer import render

    render(root)
    from desk import build

    build(root)
    with ThreadingHTTPServer(("127.0.0.1", port), Local) as srv:
        srv.root = root
        srv.assets = set(proof_assets(root)) | {p + ".html" for p in PAGES}
        print(f"作字実験室  http://127.0.0.1:{srv.server_port}/   Ctrl+C で終了", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--threads", type=int, default=3, choices=range(1, 13))
    a = p.parse_args()
    serve(a.root, a.port, a.threads)

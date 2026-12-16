"""Package the reader for file://. Use tip_site.py to split out host assets."""

import json
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

from sources import ROOT, fonts, hash_of

from . import HOME
from .compositor import printed
from .transfer import check, names

WEB = Path(__file__).parent / "web"
LETTERS = "嵐指學借排鮮待草給演領葛桜恫嘉鉛"
NOTES = {
    "嵐": "「風」のはねと、上の「山」の幅を見比べてください。",
    "排": "「配置を比べる」で、手偏を離す案と、元の定義にもある接触を残す案を比べられます。",
    "鮮": "元の定義では魚と羊が離れます。「配置を比べる」では、推定が近づけすぎる例を確認できます。",
    "借": "「昔」の参照に版指定のある見本です。下で元の名称を照合できます。",
    "草": "「早」の下の横画と「日」の左右の足に注目してください。",
    "恫": "偏の点が読み取りにくい例です。左の部品を「忄」から探し、自動で配置できます。",
    "桜": "右の上部に注目してください。近い形をもつ別の部品を選びやすい例です。",
    "嘉": "上の部品の下側をどちらに分けるか、原図を見てください。",
    "鉛": "偏と旁の境目を間違えやすい例です。部品の分け方を塗り直せます。",
}
POLICY = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline' 'wasm-unsafe-eval'; worker-src blob:; connect-src 'none'; img-src data:; base-uri 'none'; form-action 'none'; object-src 'none'"


def compact(x):
    return (
        json.dumps(x, ensure_ascii=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )


def notices(meta, repo, dump):
    font = fonts()["ShipporiMincho-Regular"]
    texts = [
        (
            "GlyphWiki — https://glyphwiki.org/",
            (dump.parent / "LICENSE.txt").read_text(encoding="utf-8-sig"),
        ),
        (
            "Shippori Mincho (sample impressions) — https://github.com/fontdasu/ShipporiMincho",
            (font.parent / "OFL.txt").read_text(),
        ),
        (
            "moji — https://github.com/sorane-dev/moji",
            (repo / "LICENSE-MIT").read_text(),
        ),
    ]
    # Include every license file, including those for build dependencies.
    for pkg in sorted(meta["packages"], key=lambda p: (p["name"], p["version"])):
        if not pkg.get("source"):
            continue
        folder = Path(pkg["manifest_path"]).parent
        paths = [
            v
            for v in sorted(folder.iterdir())
            if v.is_file()
            and v.name.upper().startswith(("LICENSE", "COPYING", "LICENCE", "NOTICE"))
        ]
        if not paths:
            raise ValueError(pkg["name"])
        for v in paths:
            texts.append(
                (
                    pkg["name"] + " " + pkg["version"] + " / " + v.name,
                    v.read_text(encoding="utf-8-sig"),
                )
            )
    return "\n\n".join(t + "\n" + v.strip() for t, v in texts) + "\n"


def samples():
    codes, truth = names("test")
    known = {chr(c): q for c, q in zip(codes, truth, strict=True)}
    items = []
    for char, pic in zip(
        LETTERS, printed(list(map(ord, LETTERS)), "shippori"), strict=True
    ):
        axis, *parts = known[char]
        items.append(
            {
                "char": char,
                "parts": parts,
                "axis": int(axis == "tb"),
                "note": NOTES.get(char),
                "ink": b64encode(pic.tobytes()).decode(),
            }
        )
    return items


def findings(report):
    comp = report["comparison"]
    n = report["total"]
    old, new = [comp["both"][v] for v in ("previous", "proposed")]
    exact = comp["exactVariants"]["proposed"]
    shape, role = [comp["shippori.iou128"][v] for v in ("previous", "proposed")]
    return f'<p class="study">学習に使わなかった二部品の漢字{n}字で、元の定義と部品の種類・並びが合ったのは、印字の形を優先すると{old}字、部品の使い方を優先すると<strong>{new}字</strong>でした。後者で部品名と参照の版まで合うのは{exact}字です。墨の重なりの平均は{shape:.3f}から{role:.3f}に下がりました。見た目の好みは測っていません。</p>'


def build(repo, dump, out):
    reader = HOME.parent / "reader"
    forms = HOME.parent / "forms"
    meta = json.loads((forms / "parts.json").read_bytes())
    report = json.loads((forms / "test/report.json").read_bytes())
    raw = repo / "experiments/part-reader/src/order.json"
    check(
        report["library"] == meta and hash_of(raw) == report["models"],
        "different models",
    )
    check(hash_of(dump) == meta["atlas"], "unexpected dump")
    check(hash_of(forms / "parts.gz") == meta["compressedSha256"], "wrong dictionary")
    worker = (WEB / "worker.js").read_text()
    props = {
        "samples": samples(),
        "bytes": meta["bytes"],
        "count": meta["parts"],
        "licenses": notices(
            json.loads((reader / "meta.json").read_bytes()), repo, dump
        ),
        "studio": "https://moji.sorane.dev/kage-editor/",
        "worker": "worker.js",
    }
    local = {"worker": worker}
    for key, path in [("wasm", reader / "read.wasm"), ("pack", forms / "parts.gz")]:
        data = path.read_bytes()
        check(b"/home/" not in data and b"/tmp/" not in data, "remap build directories")
        props[key] = {
            "file": key + ".bin",
            "size": len(data),
            "hash": sha256(data).hexdigest(),
        }
        local[key] = b64encode(data).decode()
    html = (WEB / "index.html").read_text()
    program = (
        (WEB / "reader.js")
        .read_text()
        .replace("/*SPEC*/", compact(props))
        .replace("/*INLINE*/", compact(local))
    )
    check(
        "</script" not in program.lower() and "/home/" not in program,
        "inline injection",
    )
    for old, new in [
        ("/*POLICY*/", POLICY),
        ("<!--SHEET-->", "<style>" + (WEB / "reader.css").read_text() + "</style>"),
        ("<!--RESULTS-->", findings(report)),
        ("<!--PROGRAM-->", "<script>" + program + "</script>"),
    ]:
        check(html.count(old) == 1, "unexpected markup")
        html = html.replace(old, new)
    check(len(html.encode()) < 24 * 1024**2, "too large")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    print(out.name, hash_of(out), out.stat().st_size)


if __name__ == "__main__":
    q = ArgumentParser(description=__doc__)
    q.add_argument("repo", type=Path)
    q.add_argument("dump", type=Path)
    q.add_argument("--out", type=Path, default=ROOT / "read.html")
    a = q.parse_args()
    build(a.repo, a.dump, a.out)

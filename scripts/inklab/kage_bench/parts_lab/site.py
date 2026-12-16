"""Package the reader for file://. Use tip_site.py to split out host assets."""

import json
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

from sources import ROOT, fonts, hash_of

from ..wasm_sources import notices
from . import HOME
from .compositor import printed
from .transfer import check, names

WEB = Path(__file__).parent / "web"
LETTERS = "嵐搗指學借排鮮待草給演領葛桜恫嘉鉛澗"
EXTRA = "沛藕藪牣訒"
NOTES = {
    "沛": "「氵」の一番右の点と、旁の縦画の始まりに注目してください。",
    "藕": "冠と脚を分け直すと、艹と耦が候補に入ります。",
    "藪": "二つの部品を分ける位置を変えると、草冠を読み取れます。",
    "牣": "刀か刃か。旁の中の点を見比べてください。",
    "訒": "旁の一点で部品が変わります。複数の分け方を試すと第一案を取り違える例です。",
    "嵐": "「風」のはねと、上の「山」の幅を見比べてください。",
    "搗": "右下に四つの点があるか、縦の線があるか。部品を組んで比べてください。",
    "澗": "門構えの中にある横画の本数と、下の画の長さに注目してください。",
    "排": "「配置を比べる」で、手偏を離す案と、元の定義にもある接触を残す案を比べられます。",
    "鮮": "元の定義では魚と羊が離れます。「配置を比べる」では、推定が近づけすぎる例を確認できます。",
    "借": "「昔」の参照に版指定のある見本です。下で元の名称を照合できます。",
    "草": "「早」の下の横画と「日」の左右の足に注目してください。",
    "恫": "偏の点が読み取りにくい例です。複数の分け方を試すと、偏と旁の両方が変わります。",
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


def samples():
    known = {}
    for group in ("test", "extra"):
        codes, truth = names(group)
        known.update({chr(c): q for c, q in zip(codes, truth, strict=True)})
    items = []
    letters = LETTERS + EXTRA
    for char, pic in zip(
        letters, printed(list(map(ord, letters)), "shippori"), strict=True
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


def findings(report, recovery):
    comp = report["comparison"]
    n = report["total"]
    old, new = [comp["both"][v] for v in ("previous", "proposed")]
    exact = comp["exactVariants"]["proposed"]
    shape, role = [comp["shippori.iou128"][v] for v in ("previous", "proposed")]
    best = recovery["all"]["both"]["proposed"]
    full = recovery["all"]["exact"]["proposed"]
    hit = recovery["all"]["menu3"]["proposed"]
    return f'<p class="study">学習に使わなかった二部品の漢字{n}字で、第一案の部品の種類と並びが元の定義と合ったのは、印字の形を優先すると{old}字、部品の使い方を優先すると{new}字、複数の分け方を試すと<strong>{best}字</strong>。複数の分け方では第三案までに{hit}字が入りました。部品名と参照の版まで第一案が合ったのは、部品の使い方で{exact}字、複数の分け方で{full}字です。最初の二方式では墨の重なりの平均が{shape:.3f}から{role:.3f}に下がりました。見た目の好みや人が実際に選ぶ正答率は測っていません。</p>'


def build(repo, dump, out, wasm=None, variants=False):
    reader = HOME.parent / "reader"
    forms = HOME.parent / "forms"
    meta = json.loads((forms / "parts.json").read_bytes())
    report = json.loads((forms / "test/report.json").read_bytes())
    raw = repo / "experiments/part-reader/src/order.json"
    recovery = json.loads((forms / "test/recover.json").read_bytes())
    check(
        recovery["ranking"]["model"] == hash_of(raw.with_name("coherence.json"))
        and recovery["total"] == report["total"],
        "wrong ranking report",
    )
    check(
        report["library"] == meta and hash_of(raw) == report["models"],
        "different models",
    )
    check(hash_of(dump) == meta["atlas"], "unexpected dump")
    check(hash_of(forms / "parts.gz") == meta["compressedSha256"], "wrong dictionary")
    library = forms
    if variants:
        library = HOME.parent / "regional"
        table = json.loads((library / "parts.json").read_bytes())
        check(
            table["base"] == meta["sha256"]
            and table["atlas"] == meta["atlas"]
            and table["parts"] == meta["parts"]
            and table["networks"] == meta["networks"]
            and table["compressedSha256"] == hash_of(library / "parts.gz")
            and table["strict"],
            "wrong supplemental dictionary",
        )
        meta = table
    worker = (WEB / "worker.js").read_text()
    props = {
        "samples": samples(),
        "bytes": meta["bytes"],
        "count": meta["parts"],
        "extras": meta.get("extras", 0),
        "revisions": meta.get("revisions", 0),
        "licenses": notices(
            json.loads((reader / "meta.json").read_bytes()),
            repo,
            dump,
            fonts()["ShipporiMincho-Regular"],
        ),
        "studio": "https://moji.sorane.dev/kage-editor/",
        "worker": "worker.js",
    }
    local = {"worker": worker}
    for key, path in [
        ("wasm", wasm or reader / "read.wasm"),
        ("pack", library / "parts.gz"),
    ]:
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
        ("<!--RESULTS-->", findings(report, recovery)),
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
    q.add_argument("--wasm", type=Path)
    q.add_argument(
        "--variants",
        action="store_true",
        help="Include regional drawings for manual inspection",
    )
    a = q.parse_args()
    build(a.repo, a.dump, a.out, a.wasm, a.variants)

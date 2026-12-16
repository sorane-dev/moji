"""Pack one local, network-free proof. No web service or model API needed."""

import gzip
import json
from base64 import b64encode
from hashlib import sha256

from sources import ROOT, hash_of

from ..probe import CATALOG, DEFAULT, DUMP, PIN
from .port import HOME, PORT, SRC, ZIP
from .port import ROOT as PRESET
from .recheck import RESULT as ROUTING
from .reference import FACE, fonts
from .report import KIND
from .report import OUT as RESULTS
from .wasm import FILE, WEB

HERE = SRC / "web"
PAGE = PORT / "finish.html"


def read(path):
    return json.loads(path.read_bytes())


def packed(data):
    return b64encode(gzip.compress(data, compresslevel=9, mtime=0)).decode()


def citations():
    note = (
        """文選明朝　筆端の試し刷り
moji / Ink Lab
https://github.com/sorane-dev/moji
基準版 """
        + PIN
        + """

骨格
GlyphWiki Project https://glyphwiki.org/
KAGE 定義と部品は配布ダンプから抽出。
GJ は moji の試作カタログの生成案（未承認）。一般の骨格と参照先を分けています。
正しい字形、品質、識別性を保証するものではありません。

筆端の学習に使った手本
Noto Serif JP（300、400、500）および BIZ UD 明朝（標準）
どちらの書体ファイルもこのページには含めていません。

画の種類を付けるための補助資料
KanjiVG © Ulrich Apel and contributors, CC BY-SA 3.0
https://kanjivg.tagaini.net/
https://creativecommons.org/licenses/by-sa/3.0/
字の照合に使い、座標データは配布していません。
"""
    )
    for title, path in [
        ("GlyphWiki Project", DUMP.parent / "LICENSE.txt"),
        ("Noto Serif JP", FACE.parent / "OFL.txt"),
        ("BIZ UD Mincho", fonts(ROOT)["BIZUDMincho-Regular"].parent / "OFL.txt"),
        ("Software", WEB / "notices.txt"),
    ]:
        note += "\n\n" + title + "\n" + path.read_text(encoding="utf-8-sig").strip()
    return note + "\n"


def edits(bank):
    raw = read(PRESET / "kage-review.json")
    reviews = read(PRESET / "kage-routing.json")
    assert raw["engine"] == PIN == reviews["pin"] and raw["catalog"] == hash_of(
        DEFAULT / CATALOG
    )
    assert hash_of(PRESET / "kage-review.json") == reviews["reviewSha"]
    review = read(ROUTING)
    assert review["reviewSha"] == reviews["reviewSha"] and review["archive"] == hash_of(
        ZIP
    )
    assert review["originalRouting"] == hash_of(PRESET / "kage-routing.json")
    moves = {v["gj"]: v for v in review["drafts"]}
    patches = {}
    for item in raw["items"]:
        key = item["gj"]
        change = item["edit"]
        source = bank["frozen"][item["name"]][0]
        assert sha256(source.encode()).hexdigest() == change["sha256"]
        parts = source.split("$")
        assert parts[change["entry"]] == change["from"]
        parts[change["entry"]] = change["to"]
        assert sha256("$".join(parts).encode()).hexdigest() == change["resultSha256"]
        patches[key] = dict(
            **change,
            action=moves[key]["action"],
            strict=moves[key]["review"],
            profile=moves[key]["profile"],
            prior=moves[key]["prior"],
            reference=item["evidence"][0],
        )
    assert len(patches) == 67
    return patches


def pool():
    # Own stroke only. Select by the unchanged input, paired sites and
    # applicability of both pens, never by which one beats the teacher.
    groups = [[] for _ in range(4)]
    with (HOME / "test-scores.jsonl").open() as f:
        for ch, w, s, k, style, left, right, _ in map(json.loads, f):
            if w == style == 0 and left == right == "Changed":
                groups[k].append([ch, s])
    return groups


def stats():
    summary = read(RESULTS)
    assert summary["archive"] == hash_of(ZIP)
    r = summary["observations"]["test"]["scores"]["book"]
    table = []
    for key, name in zip(KIND, ["鱗", "左払い", "右払い", "はね"], strict=True):
        row = r["roles"][key]
        pairs = row["paired"]["stock"]
        table.append(
            [
                name,
                row["sites"],
                *[
                    f"{row['mean']['distance'][s]:.2f}"
                    for s in ("stock", "fixed", "context")
                ],
                pairs["better"],
                pairs["equal"],
                pairs["worse"],
            ]
        )
    assert sum(row[1] for row in table) == 2383
    return {
        "rows": table,
        "intro": "学習・調整に使わなかった633字から、手本と対応した612字・2,383か所を比較しました。標準の学習案 A の成績で、元に戻した画も含めます。",
        "note": "全角を1,000とし、切り口を合わせて輪郭をたどる97点の距離を平均しました。小さいほど手本に近い値です。改善・同じ・悪化は現行と比べた件数です。正しい字形や美しさの判定には使えません。",
    }


def build():
    provenance = read(WEB / "provenance.json")
    assert provenance["wasm"] == hash_of(FILE)
    bank = (HOME / "bank.json").read_bytes()
    if (WEB / "reader.json").exists():
        checked = read(WEB / "reader.json")
        assert (
            checked["hash"] == provenance["wasm"]
            and checked["bank"] == sha256(bank).hexdigest()
        )
        assert all(not q["errors"] for q in checked["reports"].values())
    data = {
        "pin": PIN,
        "integrity": provenance["wasm"],
        "source": packed(bank),
        "module": packed(FILE.read_bytes()),
        "edits": edits(json.loads(bank)),
        "licence": packed(citations().encode()),
        "stats": stats(),
        "pool": pool(),
    }
    program = "\n".join(
        (HERE / p).read_text() for p in ("pen.js", "blind.js", "app.js")
    )
    assert "</script" not in program.lower()
    source = (
        (HERE / "finish.html")
        .read_text()
        .replace("@@style@@", (HERE / "finish.css").read_text())
    )
    source = source.replace(
        "@@review@@",
        "https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-kage.md",
    )
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    page = source.replace("@@data@@", payload).replace("@@program@@", program)
    assert "@@" not in page
    tmp = PAGE.with_suffix(".tmp")
    tmp.write_text(page)
    tmp.replace(PAGE)
    print(PAGE, PAGE.stat().st_size, hash_of(PAGE))


if __name__ == "__main__":
    build()

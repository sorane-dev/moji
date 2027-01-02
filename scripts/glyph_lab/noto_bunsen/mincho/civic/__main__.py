"""Build and check a static OFF fifth-edition face and its two-face control."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import fontTools
from noto_parts import sha

from ...__main__ import archive
from ...components import records
from .. import VERSION, coverage
from . import OFF, PACKAGE, REGISTRY, TTC, base, merge, subset, verify


def build(args):
    with records.destination(args.dest, "civic") as (tmp, meta):
        out = tmp / PACKAGE
        out.mkdir()
        qa = base.verify(args.base, args.upstream)
        entries, selected, votes = base.input_rows(args)
        identity = base.revision(qa["sha256"], selected)
        print("Verified inputs", identity, "GJ replacements", len(selected), flush=True)
        base.notices(out, args.upstream, len(selected))
        data = base.inventory(args, out, entries, selected)
        merge.collection(args, out, entries, selected, identity)
        merge.single(out, identity)
        print("Checking outlines, mappings, horizontal and vertical shapes", flush=True)
        result = verify.audit(args, out, selected, data)
        result.update(
            version=VERSION,
            revision=identity,
            weight=400,
            fonttools=fontTools.__version__,
            base=qa["sha256"],
            input_sha256=qa["input_sha256"],
            plans=qa["plans"],
            publications=coverage.PUBLIC,
            gj_recomposed=len(selected),
            gj_retained=len(entries) - len(selected),
            gj_reserved=dict(
                Counter(e["sample"] for e in entries.values() if e["sample"] != "other")
            ),
            methods=dict(Counter(r["method"] for r in data)),
            decisions=dict(Counter(r["decision"] for r in votes.values())),
            proof=sha(args.proof / "summary.json") if args.proof else None,
            decision_sheet=sha(args.decisions) if args.decisions else None,
            registry=sha(out / "DATA" / REGISTRY),
        )
        if args.raster:
            result["render"] = verify.raster(out)
        records.dump(out / "QA.json", result)
        (out / "README.txt").write_text(guide(result), encoding="utf8")
        archive(out)
        meta.update(revision=identity, package=PACKAGE, verified=True)
    print(args.dest / (PACKAGE + ".zip"))


def guide(qa):
    return f"""文選明朝 OFL 自治体試作　Regular 400　{VERSION}
識別子 {qa["revision"]}

この試作は、自治体の帳票照合、システム間の表示試験、字形校正のために作成しました。
公的な認定や全字形の目視校了を示すものではありません。

【ファイルの選び方】
{OFF}
  MJ・GJ を一つのフェイスに統合した OFF 第5版の試作。{qa["glyphs"]:,} グリフ。
  65,535 を超える GID と拡張テーブルを扱える実装で評価してください。
  ファイル名の末尾が .ttf でも、従来の環境で使えるとは限りません。
{TTC}
  同じ字形の比較用コレクション。従来形式の MJ（面 0）と GJ（面 1）を収録。
  GJ の私用符号は GJ 面を指定するか、アプリケーションでフォールバックを設定します。
  どちらのファイルも静的な標準ウェイトのみです。

【何を数えたか】
行政事務標準文字の文字図形名 68,549 件（MJ 58,843、MJ 変体仮名 286、GJ 9,420）。
GJ のうち {qa["gj_recomposed"]:,} 件は Noto Serif CJK の部品で組み直しました。
残る {qa["gj_retained"]:,} 件は追加明朝に基づく従来の字形です。崩し字等を含む
161 件は組み替えの対象外としました。字形の同定には文字図形名を使います。
{qa["scalar"]:,} の単独符号と {qa["variation"]:,} の異体字シーケンスを収録。
同じ図形に複数の入力があり、縦組み用などの符号を持たないグリフもあります。

【照合方法】
DATA/{REGISTRY}　図形名、入力、2面版の面内 GID、OFF5 GID、由来
DATA/gid-map.json　2面版の全 GID と統合後の GID の対応
DATA/gj-parts.jsonl　採用した GJ の部品と検査記録。gid は追加明朝の参照 GID、
  proof_gid は校正見本の GID です。製品内の GID には上記の対応表を使います。
QA.json　原資料のハッシュ、組版・輪郭の比較件数、判定の集計と検査環境
SHA256SUMS.txt　収録ファイルの SHA-256

【符号の運用】
試験対象の業務、受領者、対応表の版を記録し、検証に必要な範囲で扱ってください。
GJの私用符号は暫定的です。文字を特定するにはGJ文字図形名を保存してください。
符号の解釈を共有していない相手には、私用符号だけの文字列を渡さず、図形名を併記し、
必要に応じて字形を確認できる画像やフォントを埋め込んだPDFを用いてください。
行政事務標準文字テクニカルレポート（デジタル庁）第2～4章も参照してください。
https://www.digital.go.jp/policies/local_governments/character-specification
これは暫定符号の運用上の案内です。フォントのライセンスに追加の条件を設けていません。

フォントのライセンスは SIL Open Font License 1.1 です。
OFL.txt、NOTICE.txt、LICENSES もあわせてお読みください。
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("build", help="Verify, recompose, merge and check Regular")
    p.add_argument("base", type=Path, help="unpacked BunsenMinchoOFL-v" + VERSION)
    p.add_argument("upstream", type=Path, help="pinned OFL fonts, notices and IVD")
    p.add_argument("lists", type=Path, help="publication folder for mincho.coverage")
    p.add_argument("dest", type=Path)
    p.add_argument("--proof", type=Path, help="full gj-refine report")
    p.add_argument("--decisions", type=Path, help="matching GJ review TSV")
    p.add_argument(
        "--raster",
        action="store_true",
        help="also compare every slot with FreeType >= 2.15",
    )
    p.set_defaults(run=build)
    test = sub.add_parser("raster", help="compare masks of both serialized fonts")
    test.add_argument("package", type=Path)
    test.set_defaults(run=lambda args: print(verify.raster(args.package)))
    subset.configure(sub)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()

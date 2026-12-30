# 原字と文選試作の比較

[比較ページ](https://moji.sorane.dev/bunsen/study/)では、文選試作明朝と文選試作ゴシック 0.004 の標準 400 を原字と比較できる。[原字を横に並べる](https://moji.sorane.dev/bunsen/study/#pair)と、任意の 2 字を独立に見比べられる。

- [行政原字から引き直したゴシック 9 字](https://moji.sorane.dev/bunsen/study/#changes)
- [変体仮名など 286 字](https://moji.sorane.dev/bunsen/study/#kana)と[濁点・半濁点 177 字](https://moji.sorane.dev/bunsen/study/#marks)
- [崩し字候補 161 字](https://moji.sorane.dev/bunsen/study/#cursive)と[要確認の GJ 93 字](https://moji.sorane.dev/bunsen/study/#group=check&overlay=1)
- [Noto の部品を組み直したゴシック 489 字](https://moji.sorane.dev/bunsen/study/#sans)と[明朝 549 字](https://moji.sorane.dev/bunsen/study/#serif)

## 収録と表示

[明朝 RC・ゴシック校正版](candidates.md)と同じ 74,412 符号位置と 11,482 異体字列を検索できる。MJ 面と GJ 面をまたいだ入力もできる。原字は MJ に [IPAmj 明朝 006.01](https://moji.or.jp/mojikiban/font/)、GJ に [追加文字行政事務標準明朝 20260818](https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font)を使う。GJ 番号はフォント内の図形名で解決する。共通する 2 つの空白は MJ 面にまとめた。

IPAmj 明朝を参照するのはこの見本の組版時だけ。試作の生成には文選 KAGE、Noto CJK、Noto Hentaigana、GJ 原字と文選ゴシックの独立した GJ 面を使う。[試作の説明と出典](../../scripts/glyph_lab/noto_bunsen/README.txt)を参照。

- 既定の図形が 122 字で異なる。「乂」を入力すると IPAmj の MJ006372 を表示する。文選が選んだ MJ006373 も切り替えて見られる。図形番号で検索するときはその図形に対応する異体字列を優先する。
- IPAmj に直接割当のない互換用私用符号 10,411 件は `data/backward-compat-pup.json` の図形名を使う。8 件の異体字列も対応図形を表示する。この 8 件と既定形の違いは [references.tsv](../../scripts/glyph_lab/noto_bunsen/references.tsv) に記録した。明朝 RC 1 の cmap と format 14 を GID で同梱の `MJ/sources.tsv` の `original_name` に結び、IPAmj の同じ入力の図形名と比較した表である。
- GJ の崩し字候補は資料に記載のある 7 字と、形を見て選んだ 154 字。機械判定の 93 字は 256 px で黒い部分や囲みの欠落・合流を疑った箇所で、誤字を確定した結果ではない。

見本は字送りの中心をそろえた SVG で、48 組ごとにまとめて読む。拡大や重ね表示ができる。縦組み、行の詰め、ヒントの効き方は対象外。比較条件は URL のフラグメントに保存する。文字や番号を入力すると、端末内の索引から該当する見本を選び、必要な SVG だけを取得する。

## 再生成と検証

Python 3.12、C++20、curl、unzip、Node.js 24 を用意する。次のスクリプトは一時ディレクトリに専用の仮想環境を作り、固定したリリースと原稿を取得する。最初の引数は手書き検索と共用できる原本の置き場。生成先は既定で `site/public/bunsen/study/data/`。原本、OTC、生成物はリポジトリに追加しない。

```sh
bash scripts/build_bunsen_study_site.sh work/moji-originals
TEST_STUDY_DATA=1 node --test site/bunsen-study.test.mjs
python3 -m http.server --bind 127.0.0.1 --directory site/public 8080
```

[ローカルの比較ページ](http://127.0.0.1:8080/bunsen/study/)を開く。原本のライセンスへのリンクは配信環境の手書き検索と共用している。

既に試作と原本がある場合は、以下で配布済みの書体との対応検査と見本の再生成だけを実行できる。各変数は絶対パスを指定する。Python には `scripts/glyph_lab/requirements-replay.txt` の依存が必要。

```sh
cd scripts/glyph_lab
python -m noto_bunsen.compare "$MINCHO_RC_OTC" "$GOTHIC_PREVIEW_OTC" "$STUDY_DIR"
python -m noto_bunsen.plates "$STUDY_DIR" "$IPAMJM_TTF" "$ACGJM_TTF" "$WEB_DATA"
```

入力原本と保存済み OTC の SHA-256、文字の対応、GJ の件数を検査してから見本を作る。配信時のテストは全件の検索に加え、全 SVG の行数・原字と試作の有無・空白の識別・別の既定形の有無を検証する。

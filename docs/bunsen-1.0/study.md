# 原字と文選試作の比較

[比較ページ](https://moji.sorane.dev/bunsen/study/)では、文選試作明朝と文選試作ゴシック 0.004 の標準 400 を原字と比較できる。[原字を横に並べる](https://moji.sorane.dev/bunsen/study/#pair)と、任意の 2 字を独立に見比べられる。

- [左払いの修正案 0.005](https://moji.sorane.dev/bunsen/study/#harai)と[左払いに印を付けて新旧を重ねる表示](https://moji.sorane.dev/bunsen/study/#group=harai&mark=1&overlay=1)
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

## ゴシックの払いを比べる

「ゴシックの新旧」を選ぶと、原字、試作ゴシック 0.004、修正案 0.005 の順に並ぶ。「重ねる」で右欄の朱が 0.004 のみ、緑が 0.005 のみの部分になる。青い丸は左払いの先端付近を示す。試作ゴシックが同じ字形を使う場合は一覧に一度だけ載せ、検索時は対応する全ての原字から引ける。変更は MJ 面 19,930 字形、GJ 面 598 字形。変更のない字も同じ条件で見られる。

- [GJ000089 と MJ021790](https://moji.sorane.dev/bunsen/study/#q=GJ000089+MJ021790&harai=1&mark=1&size=large)では左下の線幅を見比べられる。GJ000089 は上の横画も調整した。
- [にんべんと右側を組み直した 3 字](https://moji.sorane.dev/bunsen/study/#q=GJ000012+GJ000018+GJ001038&harai=1)を含む GJ の 173 字に、Noto Sans CJK JP Regular のにんべんを使った。部品名は取り出し元の字を表す。

補正は 0.004 のうち文選 KAGE 由来の漢字と GJ 校正版由来の字形に限る。変体仮名・崩し字候補や複合字形が参照する部品は除外した。原字比較用の IPAmj 明朝は補正に使わない。払いの先端だけが細い斜めの切り口と、奥まで細る形を区別する。後者に対し、近くの画と距離を取り、元の曲線に接線を合わせて先を引き直す。16・24・32・48・64・128・256 px の固定位置で黒領域と囲みの数を調べ、64 px 以上で数が変わる場合と、それ未満で数が減る場合は採用しない。小さいサイズでの分離や、異なる描画位置・環境での見え方は別に確認する必要がある。

自動補正した 34,872 か所について、保存した新旧のフォントを 512 px で描画し直した。各先端から推定線幅の 0.75 倍と 1.4 倍だけ内側で、画に直交する黒の幅を測った。新しい切り口と黒の区間を一意に追えた 34,207 か所で、前者を後者で割った比の中央値は 0.69 から 0.99 に変化した。線幅の維持を測る指標であり、字形全体の良否や原字との一致を判定するものではない。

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
python -m noto_bunsen.harai "$STUDY_DIR" "$KAGE_DIST" "$NOTO_DIR" "$OUT" --jobs 2 --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.005/NOTICE.txt" "$WEB_DATA/NOTICE-0.005.txt"
python -m noto_bunsen.harai.widths "$STUDY_DIR" "$OUT/BunsenStudySans-v0.005"
```

`STUDY_DIR` は展開済みの `BunsenStudy-v0.004`、`KAGE_DIST` は `BunsenKAGEGothic-v0.14.0.zip` のあるディレクトリ、`NOTO_DIR` は `NotoSansCJK-Regular.ttc` のあるディレクトリを指定する。空の出力先で `--sheets "$WEB_DATA"` を省略すると、[試作の説明](../../scripts/glyph_lab/noto_bunsen/harai/README.txt)と変更台帳を含む確認用の ZIP を作る。0.004 と 0.005 のフォント名は同じ。

入力原本と保存済み OTC の SHA-256、文字の対応、GJ の件数を検査してから見本を作る。配信時のテストは全件の検索に加え、全 SVG の行数・原字と試作の有無・空白の識別・別の既定形の有無を検証する。

# 原字と文選試作の比較

[比較ページ](https://moji.sorane.dev/bunsen/study/)では、文選試作明朝 0.004 と文選試作ゴシック 0.007 の標準 400 を原字と比較できる。[原字を横に並べる](https://moji.sorane.dev/bunsen/study/#pair)と、任意の 2 字を独立に見比べられる。

- [画の接触を直した 61 字](https://moji.sorane.dev/bunsen/study/#contacts&mark=1)と[優先して調べた 39 字](https://moji.sorane.dev/bunsen/study/#priority&mark=1)
- [GJ000255 と GJ000407 の修正箇所](https://moji.sorane.dev/bunsen/study/#q=GJ000255+GJ000407&joins=1&mark=1&size=large)と[横画と接点を直した 170 字](https://moji.sorane.dev/bunsen/study/#joins)
- [左払いの修正案 0.005](https://moji.sorane.dev/bunsen/study/#harai)と[左払いに印を付けて新旧を重ねる表示](https://moji.sorane.dev/bunsen/study/#group=harai&mark=1&overlay=1)
- [行政原字から引き直した崩し字候補 9 字](https://moji.sorane.dev/bunsen/study/#changes)
- [変体仮名など 286 字](https://moji.sorane.dev/bunsen/study/#kana)と[濁点・半濁点 177 字](https://moji.sorane.dev/bunsen/study/#marks)
- [崩し字候補 161 字](https://moji.sorane.dev/bunsen/study/#cursive)と[要確認の GJ 92 字](https://moji.sorane.dev/bunsen/study/#group=check&overlay=1)
- [Noto の部品を組み直したゴシック 489 字](https://moji.sorane.dev/bunsen/study/#sans)と[明朝 549 字](https://moji.sorane.dev/bunsen/study/#serif)

## 収録と表示

[明朝 RC・ゴシック校正版](candidates.md)と同じ 74,412 符号位置と 11,482 異体字列を検索できる。MJ 面と GJ 面をまたいだ入力もできる。原字は MJ に [IPAmj 明朝 006.01](https://moji.or.jp/mojikiban/font/)、GJ に [追加文字行政事務標準明朝 20260818](https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font)を使う。GJ 番号はフォント内の図形名で解決する。共通する 2 つの空白は MJ 面にまとめた。

IPAmj 明朝を参照するのはこの見本の組版時だけ。試作の生成には文選 KAGE、Noto CJK、Noto Hentaigana、GJ 原字と文選ゴシックの独立した GJ 面を使う。[試作の説明と出典](../../scripts/glyph_lab/noto_bunsen/README.txt)を参照。

- 既定の図形が 122 字で異なる。「乂」を入力すると IPAmj の MJ006372 を表示する。文選が選んだ MJ006373 も切り替えて見られる。図形番号で検索するときはその図形に対応する異体字列を優先する。
- IPAmj に直接割当のない互換用私用符号 10,411 件は `data/backward-compat-pup.json` の図形名を使う。8 件の異体字列も対応図形を表示する。この 8 件と既定形の違いは [references.tsv](../../scripts/glyph_lab/noto_bunsen/references.tsv) に記録した。明朝 RC 1 の cmap と format 14 を GID で同梱の `MJ/sources.tsv` の `original_name` に結び、IPAmj の同じ入力の図形名と比較した表である。
- GJ の崩し字候補は資料に記載のある 7 字と、形を見て選んだ 154 字。試作ゴシック 0.007 の機械判定で残った 92 字は 256 px で黒い部分や囲みの欠落・合流を疑った箇所で、誤字を確定した結果ではない。

見本は字送りの中心をそろえた SVG で、48 組ごとにまとめて読む。拡大や重ね表示ができる。縦組み、行の詰め、ヒントの効き方は対象外。比較条件は URL のフラグメントに保存する。文字や番号を入力すると、端末内の索引から該当する見本を選び、必要な SVG だけを取得する。

## 画の接触を比べる

「画の接触」で GJ 追加明朝、ゴシック 0.006、0.007 を並べる。青い丸は見比べる位置の目安。「重ねる」で右欄の朱が 0.006 だけに残る部分、緑が 0.007 だけにある部分になる。文字検索と「全分類から選ぶ」のどちらからでも版を切り替えられる。

- [GJ006625 と GJ006623](https://moji.sorane.dev/bunsen/study/#q=GJ006625+GJ006623&contacts=1&mark=1&size=large)の右上では、枠の中の「米」と「夕」をそれぞれ枠から離した。「耳」と右下の「心」は同じ形にそろえた。
- [GJ000355 と GJ000495](https://moji.sorane.dev/bunsen/study/#q=GJ000355+GJ000495&contacts=1&mark=1&size=large)の右上の交差の下に、前者では独立した点があり、後者では斜画につながる。右下の交差で左上に伸びる短い斜画は両方に必要。
- [GJ003201・GJ003202・GJ003206・GJ003207](https://moji.sorane.dev/bunsen/study/#q=GJ003201+GJ003202+GJ003206+GJ003207&contacts=1&mark=1)では、上部の横画のうちどれを縦画で止め、どれを外まで伸ばすかが異なる。

[台帳](../../scripts/glyph_lab/noto_bunsen/contacts/contacts.tsv)の 61 字を、Noto Sans CJK JP Regular の部品と個別の作図で引き直した。点や払いを移すときは原字を見て、接続する位置と離す位置を区別した。確定した[輪郭](../../scripts/glyph_lab/noto_bunsen/contacts/drawings.json)を 4,096 分の 1 em 単位で保存した。ビルド時は 0.006 に適用し、保存した OTC の 2 面を開き直して、変更箇所がこの 61 字に限られることを検査する。文字の対応、字送り、合成字の参照先、MJ 面の字形は 0.006 と同じ。

### 抽出と再検査

1. [抽出手順](../../scripts/glyph_lab/noto_bunsen/contacts/audit.py)では GJ 9,420 字のうち崩し字候補 161 字を除く 9,259 字を対象とする。256 px で面積 10 画素以上の領域を数え、原字より黒い部分が 5 個以上少ないか、囲みが 4 個以上多い字を拾う。0.006 で 60 字、0.007 で 0 字。修正対象には、この条件外で目視で接触を見つけた GJ005190 も含めた。
2. 60 字のうち、従来の警告が付かず、256・384・512 px の各 4 位置で、微小領域を含めても除いても上の条件を満たし、各サイズの原点で接触を検出した 39 字を優先した。
3. 原字の面積 20 画素以上の黒い部分について、面積の 19% 以上と重なる試作側の黒い部分のうち重なりが最大のものを調べる。原字の二つの部分が、位置合わせの前後とも同じ部分に対応する場合に 1 組と数える。256 px の原点で優先 39 字は 475 組から 0 組に、61 字全体では 689 組から 0 組になった。複数の画が一つにつながると多くの組を数えるため、件数は誤った画の本数とは異なる。0.007 の 61 字では上の 12 条件とも 0 組で、黒い部分の消失の警告もなかった。
4. [画の検査](../../scripts/glyph_lab/noto_bunsen/contacts/checks.py)では各字を縦・横に横切る計 183 本の検査線を置いた。128・256・512 px の各 16 位置で原字と黒い区間の数を照合し、試作については 32・36・40・48・64・96 px でも同じ本数を確認した。0.006 で全 48 条件とも区間数が足りなかった線は 46 字の 77 本。0.007 は全て一致した。さらに短い検査線 10 本で斜画の先端、「母」の二点、草冠の内側、「重」の七本の横画、「人」の足を調べた。
5. 保存した試作を FreeType のヒンティングなしで描画し、濃度 128 以上を黒とした。黒は斜めを含む 8 方向、白は上下左右の 4 方向でつなぎ、微小領域も含めて数えた。設計した黒い部分と囲みの個数がそろったのは、27〜64 px の各整数サイズで 1/8 px 刻みの全 64 位置、計 148,352 通り。24 px では 3,904 通りのうち 3,816 通りで一致し、[5 字](https://moji.sorane.dev/bunsen/study/#q=GJ000224+GJ000495+GJ003537+GJ006455+GJ007180&contacts=1&mark=1)で差があった。特に GJ006455 は「母」の二点がつぶれやすい。この検査では、線を通さなかった箇所の画の欠けや実際の組版での読みやすさまでは保証できない。

### 256 px で要確認の字

GJ 全体で黒い部分の警告が 22 字から 19 字、囲みの警告が 70 字から 73 字になり、合計は 92 字のまま。[5 字が対象から外れ](https://moji.sorane.dev/bunsen/study/#q=GJ006625+GJ005190+GJ002507+GJ006386+GJ003537&contacts=1&mark=1)、[別の 5 字に囲みの警告](https://moji.sorane.dev/bunsen/study/#q=GJ008604+GJ006455+GJ003082+GJ003803+GJ007422&contacts=1&mark=1)が付いた。原字の小さな隙間が閉じると、表示サイズによって囲みの数が変わる。GJ007422 では右のウロコが下の横画と接してできた囲みを開け、横画七本を維持した。これらの警告は比較ページにも残している。

| GJ 番号 | 原字 256 px | 原字 512 px | 0.007 の両サイズ | 確認箇所 |
| --- | ---: | ---: | ---: | --- |
| GJ003082 | 6 | 5 | 5 | 左の囲みと横画 |
| GJ003803 | 5 | 4 | 4 | 「口」の上の空き |
| GJ006455 | 4 | 3 | 3 | 「母」の下の点 |
| GJ007422 | 5 | 5 | 4 | 「重」の右下 |
| GJ008604 | 5 | 2 | 2 | 左上の四つの「人」 |

## 横画と接点を比べる

「横画と接点」を選ぶと、GJ 追加明朝、ゴシック 0.005、0.006 が並ぶ。「修正箇所に印」で修正前後の同じ位置に青い丸を付ける。「重ねる」を選ぶと、右の欄で 0.005 だけの部分が朱、0.006 だけの部分が緑になる。文字を検索してから比較する版を切り替えることもできる。

| GJ 番号 | 0.005 までの形 | 0.006 での変更 |
| --- | --- | --- |
| GJ000255 | 左上の「月」の上と右上の折れに横画が 1 本ずつ足りない | 2 本を戻し、下の「皮」の二つの払いも離した |
| GJ000407 | 下の「車」の縦画が最初の横画から上に出る | 横画の上端で止め、横画の間隔を調整し、左上の払いの小さな角も取った |
| GJ002668 | 「酉」の内側の横画 2 本と底が太い帯になる | 3 本を分けて白い間隔を取った |
| GJ007161 | 左の縦画 3 本をつなぐ横画が見えない | 横画を入れ、上の点も隣の画から離した |

最初の 2 字は 0.004 と 0.005 で同じ輪郭だった。[校正版 2 の記録](gothic-openings.tsv)では GJ000255 の右上の開きを「離した」と記載しており、横画の欠落を見落としていた。GJ000407 の上の囲みは右側が開いたままで、下の「車」を直した後も要確認に残す。

[変更台帳](../../scripts/glyph_lab/noto_bunsen/joins/joins.tsv)の先頭 9 字を個別に描き直した。別の 161 字では、直線の途中に出た短い段差 284 か所を元の点番号で指定して平らにした。字形の違いを示す縦画や曲線の端を一律に切る処理は行わない。0.005 と 0.006 の両方で変更した 92 字は、それぞれの版の図形を取り出して比較する。MJ 面の字形、崩し字候補、変体仮名、文字対応、字送り、合成用の参照先は維持した。

### 画の検査

- 9 字には[縦の検査線 17 本](../../scripts/glyph_lab/noto_bunsen/joins/checks.py)を設定した。128・256・512 px で描画位置を縦横それぞれ 1/4 px ずつずらした 16 位置で、黒い区間の数を原字と照合する。例えば GJ000255 は左から 321/1000 em の位置で 4 区間から 5 区間に、784/1000 em では上の曲がりも含めて 2 区間から 3 区間に戻る。GJ000407 は「車」の縦画と両脇の 3 か所で最初の黒の高さも比較する。この 2 字は同じ条件で修正前の 0.005 に対しても検査し、横画の欠落と縦画の突き出しを検出できることを確認する。
- さらに 32・36・40・48・64・96 px の各 16 位置で、ゴシックの同じ検査線を調べる。明朝は小さいサイズで細い画が二値化のしきい値を下回ることがあるため、拡大した原字で確認した本数と照合する。
- 161 字では 16・20・24・28・32・40・48・64・96・128 px の各 16 位置で、0.005 と黒い部分と囲みの数が同じことを確かめた。個数が同じまま画が抜ける例もあるので、この検査だけで採否を決めない。
- 256 px の GJ 全体の警告は黒い部分が 22 字、囲みの消失・合流が 70 字。GJ000255 が後者から外れた。検査線の外の欠落や異体字の同定、本文サイズでの読みやすさは別に調べる必要がある。

## ゴシックの払いを比べる

「払いの修正案」を選ぶと、原字、試作ゴシック 0.004、修正案 0.005 の順に並ぶ。「重ねる」で右欄の朱が 0.004 のみ、緑が 0.005 のみの部分になる。青い丸は左払いの先端付近を示す。試作ゴシックが同じ字形を使う場合は一覧に一度だけ載せ、検索時は対応する全ての原字から引ける。変更は MJ 面 19,930 字形、GJ 面 598 字形。変更のない字も同じ条件で見られる。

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
python -m noto_bunsen.joins "$OUT/BunsenStudySans-v0.005" "$ACGJM_TTF" "$OUT" --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.006/NOTICE.txt" "$WEB_DATA/NOTICE-0.006.txt"
python -m noto_bunsen.contacts "$OUT/BunsenStudySans-v0.006" "$ACGJM_TTF" "$OUT" --sheets "$WEB_DATA"
cp "$OUT/BunsenStudySans-v0.007/NOTICE.txt" "$WEB_DATA/NOTICE-0.007.txt"
python -m noto_bunsen.harai.widths "$STUDY_DIR" "$OUT/BunsenStudySans-v0.005"

# 任意。2 版それぞれの全 GJ の検査表と抽出結果を新しいディレクトリに書く
python -m noto_bunsen.contacts.audit "$ACGJM_TTF" "$OUT/BunsenStudySans-v0.006" "$OUT/BunsenStudySans-v0.007" "$OUT/gj-screening"
```

`STUDY_DIR` は展開済みの `BunsenStudy-v0.004`、`KAGE_DIST` は `BunsenKAGEGothic-v0.14.0.zip` のあるディレクトリ、`NOTO_DIR` は `NotoSansCJK-Regular.ttc` のあるディレクトリを指定する。出力先に同じ版がまだない状態で `--sheets "$WEB_DATA"` を省くと、[払いの試作](../../scripts/glyph_lab/noto_bunsen/harai/README.txt)、[横画と接点の試作](../../scripts/glyph_lab/noto_bunsen/joins/README.txt)、[画の接触の試作](../../scripts/glyph_lab/noto_bunsen/contacts/README.txt)の説明と変更台帳を含む確認用 ZIP を作る。0.004〜0.007 は同じ書体名なので入れ替えて使う。

0.007 の OTC は 30,144,236 バイト。SHA-256 は `a476bd0f7265a8431eed9769a27419e96df1ceceb1d28188c36d78c906274249`。この試作を配布中の文選ゴシック校正版 2 に適用していない。

入力原本と保存済み OTC の SHA-256、文字の対応、GJ の件数を検査してから見本を作る。配信時のテストは全件の検索に加え、全 SVG の行数・原字と試作の有無・空白の識別・別の既定形の有無を検証する。

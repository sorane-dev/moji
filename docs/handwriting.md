# 手書き文字検索

1文字分の筆跡を受け取り、形の近い文字や図形名を返す Rust ライブラリと CLI です。上下左右の座標を正規化して筆跡を32×32のマスクにします。インクの分布と線の向きで候補を絞り、筆跡と参照字形のインクの距離を双方向に測って順位を付けます。線の位置と形が同じなら、画の順番、運筆方向、途中でペンを離した回数が変わっても結果は同じです。検索ライブラリは Rust の標準ライブラリだけで動きます。

## 索引を作って検索する

KanjiVG の集合 XML を取得し、検索用の索引を生成します。索引生成にも Rust を使い、KanjiVG の SVG パスを読み込みます。KanjiVG は Ulrich Apel とコントリビューターによる CC BY-SA 3.0 のデータです。 [KanjiVG r20260714](https://github.com/KanjiVG/kanjivg/releases/tag/r20260714) · [ソース台帳](../data/sources.json)

```sh
python3 scripts/fetch_sources.py --out target/handwriting-data kanjivg
gzip -dc target/handwriting-data/kanjivg/kanjivg-20260714.xml.gz > target/handwriting-data/kanjivg.xml
cargo build --locked --release -p moji-handwriting --features handwriting-cli --bin handwriting
target/release/handwriting build target/handwriting-data/kanji.bin \
  --kanjivg target/handwriting-data/kanjivg.xml
printf '%s\n' '[[[90,45],[10,45]],[[50,95],[50,8]]]' |
  target/release/handwriting search target/handwriting-data/kanji.bin - 5
```

この入力では `十` が首位です。JSON は1文字分の画の配列で、各画を右向きが x 正、下向きが y 正の座標列で渡します。1点だけの画も使えます。1入力は最大128画・8,192点です。空の筆跡は空の結果を返します。検索は既定で20件、最大100件を返します。結果の `distance` は小さいほど形が近い尺度です。検索時に距離の上限を指定できます。

## 文字検索ページで使う

`/search` の「手書きで探す」を開き、枠に1文字を書いて「候補を探す」を押します。筆跡の照合はブラウザー内で行います。候補を選ぶと、指定中の検索版で文字詳細を開きます。台帳に記録がない Unicode 文字は、字形と符号位置を表示します。Web 版の参照筆跡は KanjiVG r20260714 の6,703件です。 [KanjiVG の出典と利用条件](https://kanjivg.tagaini.net/#licence)

候補の下の「異体字を見る」から、GJS 完全版 `dict20261129d/full` に基づく関連字形を開けます。たとえば `吉` の候補から `𠮷`（U+20BB7）を選べます。対応表は「異体字を見る」を開いた時点で読み込み、同じクラスタにある候補は一組にまとめます。関連字形にも画面で選んだ検索版が引き継がれます。 [GJS 完全版の出典と利用条件](https://moji.sorane.dev/datasets/variant-clusters/dict20261129d/full/NOTICE.md)

検索範囲で「全字形から探す（MJ・GJ）」を選ぶと、IPAmj明朝と追加文字行政事務標準明朝に収録された68,581件を図形名で検索できます。候補には照合に用いた細線化字形と図形名が並びます。初回の検索で原本フォントを約35 MB 読み込み、ブラウザーの Web Worker 内で索引を作ります。保存できるブラウザーでは次回から端末内の索引を再利用します。圧縮を戻すと元の TTF と同じバイト列になり、フォントの利用条件も同梱します。 [IPAmj明朝](https://moji.or.jp/mojikiban/font/) · [追加文字行政事務標準明朝](https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font)

「Unicodeの漢字から探す」は、Unicode 18.0 のデータにあるCJK統合漢字と互換漢字102,999字を対象とします。KanjiVG にある参照筆跡を優先し、残りは GlyphWiki の KAGE 定義を Rust で描画した輪郭から照合用の字形を作ります。部品の旧版が必要な字はダンプ内の版履歴から補います。候補には端末のフォントに依存しない細線化字形を表示します。索引はこの検索範囲で最初に検索するときに読み込みます。実際の収録件数、照合用の字形を生成できなかった符号位置とダンプのハッシュは画面の「収録範囲」から確認できます。 [GlyphWiki](https://glyphwiki.org/) · [Unicode 18.0](https://www.unicode.org/versions/Unicode18.0.0/)

サイトの静的ファイルを生成してから、[検索プレビュー](search-preview.md#ブラウザで確認する)を起動します。サイトのビルドと同じ `wasm-bindgen-cli` 0.2.130 と Rust の `wasm32-unknown-unknown` ターゲットを使います。

```sh
bash scripts/build_handwriting_site.sh target/handwriting-data
node --test site/handwriting.test.mjs
```

ビルドはソース台帳に記録したダンプを使います。最新版で生成する場合は `--allow-rolling-glyphwiki` を追加します。既に保存してあるダンプを使う場合は、原本ディレクトリの `glyphwiki/dump.tar.gz` に置きます。

本番では検索 Worker が入力欄を、サイト Worker が Wasm と索引を配信します。検索 Worker の更新は [公開手順](search-preview.md#初回の公開版を用意する) に従います。

## 字種を増やす

- `--font ipamjm.ttf` を `build` に追加するとフォントの cmap にある Unicode 文字も索引化します。同じ文字の複数の参照形は、最も近いものを使って1候補にまとめます。
- `--figures ipamjm.ttf --figures acgjm.ttf` で MJ・GJ の図形名をキーにした索引を作れます。フォント輪郭を細線化し、文字コード未割り当ての図形もフォントに収録された図形名で返します。字形が同じでも、異なる図形名には個別の候補を返します。 [IPAmj明朝 Ver.006.01 と IPA フォントライセンス](https://moji.or.jp/mojikiban/font/) · [追加文字行政事務標準明朝と利用条件](https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font)
- `--strokes samples.ndjson` で手書き見本を追加できます。各行は `{"id":"葛󠄀","strokes":[...]}` のように、UTF-8 の ID と座標列を持ちます。IVS（例では U+845B U+E0100）や台帳上の識別子をそのまま ID に使えます。基底字一文字の場合は `"codepoint": 33883` も使えます。

Rust からは `moji_handwriting::Index::read` で索引を読み込み、再利用する `Index` の `search` に筆跡と `SearchOptions` を渡します。参照筆跡から索引を作る場合は `IndexBuilder::add_strokes` を使います。索引ファイルは同一の参照形・ID から同じバイト列に再生成できる版付き形式です。配布時は元データの出典と利用条件を索引に添えてください。

## 評価

`gjs` のローカルにある、座標列に正解のコードポイントが付いた実筆跡58件・58字を使いました。新方式の索引は KanjiVG とフォントから作りました。順位付けの重みの検討にも同じ58件を使っており、精度の確認には独立した筆跡での再評価が必要です。

| 索引 | ID数 | 正解が首位 | 上位5件に正解 | 上位20件に正解 |
| --- | ---: | ---: | ---: | ---: |
| gjs の保存済み KAGE 索引、ローカル総当たり | 54,472 | 2/58 | 8/58 | 13/58 |
| KanjiVG | 6,703 | 9/58 | 26/58 | 36/58 |
| KanjiVG + IPAmj明朝の cmap | 54,596 | 9/58 | 23/58 | 30/58 |
| KanjiVG + GlyphWiki（Unicodeの漢字モード） | 103,271 | 9/58 | 20/58 | 25/58 |

旧方式の比較には `gjs` の `src/app/search/handwriting-feature.ts` が出す特徴量と、`public/handwriting-index.ndjson` の215,971テンプレートを使用しました。ローカル検索と同じく L2 距離に画数差×0.04を加え、上位60テンプレートを符号位置でまとめて上位20件を評価しました。新方式では全58件の画の並びと各画の座標列をともに反転しても、距離を含む結果がすべて一致しました。旧方式で同じ反転をすると全58件で上位20件が変わり、正解が上位20件に入った例は0件でした。

KanjiVG 単体には正解の57字、IPAmj明朝との組み合わせには58字すべてが収録されています。広い索引では候補間の競合が増えました。組み合わせた索引は約7.8 MiBで、Apple M3 の release ビルドではロード後の検索が中央値約1.1 ms、95パーセンタイル約1.4 msでした。距離の上限を0.14にすると、首位正解1件・首位誤り12件・候補なし45件でした。距離だけで自動同定するには追加の評価が必要です。図形名索引は IPAmj明朝の59,161件と公式の追加文字行政事務標準明朝の9,420件を取り込めました。上の精度表は Unicode の実筆跡を対象とし、MJ・GJ 図形単位の精度は未測定です。

```sh
target/release/handwriting build target/handwriting-data/combined.bin \
  --kanjivg target/handwriting-data/kanjivg.xml \
  --font ~/repo/gjs/data/sources/fonts/ipamjm.ttf
target/release/handwriting eval target/handwriting-data/combined.bin \
  ~/repo/gjs/data/output/handwriting-real-samples.ndjson
```

照合に使ったファイルの SHA-256 を以下に記録します。実筆跡の座標列はローカルのみで参照しました。

| ファイル | SHA-256 |
| --- | --- |
| `handwriting-real-samples.ndjson` | `af7d9d7ffc73000b7f784a57754854fa0e3fdae261daffbf4e16c040523308d8` |
| `handwriting-index.ndjson` | `6dde4c399188068ed4ef73c375ea84ac8893e8dc347f2bbc5112858cb3e8cd4a` |
| `ipamjm.ttf` | `a3e84f495f3c388db7a1473bf1985c1c076d0c814100f10a027ca6853eb1e8cb` |
| `acgjm.ttf` | `8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85` |

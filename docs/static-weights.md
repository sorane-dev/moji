# 同じKAGE原稿から文選KAGE明朝の固定3ウェイトを作る

このページは初期の固定ウェイトの実験を扱う。可変OTCで標準400から300〜700を作る過程は[可変ウェイトの技術記事](../site/public/bunsen/weights/index.html)と[再現手順](../scripts/glyph_lab/FAMILIES.md)を参照。

[Issue #62](https://github.com/sorane-dev/moji/issues/62) の検討用。`render` と `build-font` で `--weight light|regular|medium` を選べる。いずれも同じ原稿と `mincho-v6` を使う。ゴシックの Light・Medium は未対応。標準は従来の描画経路を通り、選択を省略できる。

![TTFで組んだ十、丁、永、鬱。右の二列は「一」の鱗と「丁」のはねの拡大](static-weights/weights.svg)

[同じ画像を拡大](static-weights/weights.svg) ・ [全巻の検査と入力のハッシュ](static-weights/audit.json) ・ [TTF の局所測定](static-weights/details.ttf.json) ・ [CFF の局所測定](static-weights/details.otf.json)

## 試す

`DUMP` に GlyphWiki のダンプを指定する。1字を並べるだけなら参照フォントは不要。

```sh
cargo build --locked --release -p moji-kage-cli --bin moji-kage
cli="${CARGO_TARGET_DIR:-target}/release/moji-kage"
mkdir -p work/mincho
for weight in light regular medium
do
  "$cli" render --dump "$DUMP" --glyph u6c38 --params presets/mincho-v6.json \
    --weight "$weight" --out "work/mincho/永-$weight.svg"
done
```

全巻を出力する場合は [参照データの準備](sources.md) を済ませ、`IPAMJ` と `ACGJM` にそれぞれ参照書体の ZIP を指定する。検査には `fonttools`、`numpy`、`freetype-py` と `opencv-python-headless` が必要。検査先は新規のディレクトリを使う。

```bash
set -e
out="$(mktemp -d work/mincho/test.XXXXXX)"
for ext in ttf otf
do
  for w in light regular medium
  do
    "$cli" build-font --set all --style mincho --format "$ext" --weight "$w" \
      --params presets/mincho-v6.json --dump "$DUMP" \
      --ipamj "$IPAMJ" --acgjm "$ACGJM" --verify true \
      --ai-catalog crates/moji-kage-editor/public/gj-catalog.json \
      --overlay-kage data/public-kage-patches.json \
      --out "$out" --manifest "$out/$w-$ext.json"
  done
  for volume in MJ GJ
  do
    python scripts/check_weight_order.py \
      "$out"/BunsenMincho-{Light-,,Medium-}"$volume.$ext" \
      "$out/$volume.$ext.json" --verify --sizes 24 192 512
  done
  python scripts/check_weight_details.py \
    "$out"/BunsenMincho-{Light-,,Medium-}"MJ.$ext" "$out/details.$ext.json"
done
```

### 名前と互換性

| 指定 | OS/2.usWeightClass | ファイル名の例 | 英語の name ID 1 と 2 | ID 16 と 17 |
| --- | ---: | --- | --- | --- |
| light | 300 | BunsenMincho-Light-MJ.ttf | Bunsen Mincho MJ Light / Regular | Bunsen Mincho MJ / Light |
| 省略、regular | 400 | BunsenMincho-MJ.ttf | Bunsen Mincho MJ / Regular | 従来の1と2を使う |
| medium | 500 | BunsenMincho-Medium-MJ.ttf | Bunsen Mincho MJ Medium / Regular | Bunsen Mincho MJ / Medium |

古いアプリでは3つの独立した書体名として選択できる。新しい書体メニューでは同じファミリーにまとまるよう、細字と中太に組版用のファミリー名とサブファミリー名を付けた。日本語の名前、PostScript 名、各文字の送りも検査する。[OpenType name](https://learn.microsoft.com/en-us/typography/opentype/spec/name) ・ [OS/2](https://learn.microsoft.com/en-us/typography/opentype/spec/os2)

## 学習するもの、維持するもの

* 展開した画ごとに、画種、端の指定、長さ、向き、周囲の空きなど54個の入力から、300と500での5組の変化量を予測する。縦線系、横線、鱗、はね、払いを別々に変え、同じ画を元の Rust レンダラで描く。外字の原稿、部品の版、文字対応は共通。
* [学習実験](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-kage.md#太さをどう学習したか)の手本は Noto Serif JP の同じ字の300、400、500。字全体と区画ごとの墨量の**差**を学習した。描画時に参照フォントや親字の文字コードを使わない。係数は3,444個で、[モデル](../crates/moji-kage-engine/src/ink-weights.json)は[学習成果](https://github.com/sorane-dev/moji/blob/8111f664d50619c98508747979f93e69c5d8a230/presets/ink-lab/kage-weights/model.json)と同じ SHA-256。
* 画を重ねて内白の開閉と接続を調べ、危険な箇所で変化量を抑える。減った墨量は、制約の少ない箇所へ配分する。単純な水平罫では丸めで細字と標準が同じになる場合があり、1,000と2,048双方で幅を再確認する。装飾のある始筆はこの追加補正から外す。
* CFF では丸め直後、短い線分の直後の曲線がちょうど折り返す場合がある。細字と中太で、折り返しの制御多角形全体が元の線分から半単位以内にあるときに限り、曲線を分割して重複部分を切り取る。通常の角や見えるループは保持する。標準は変更しない。

## 実ファイルの検査

基準は [8cd0e48](https://github.com/sorane-dev/moji/commit/8cd0e485c04ac9b1ed8a8d2efd77d79ee2ce38da)。Cargo 1.98.1 が作業領域の既定機能の指定を受け付けなかったため、基準側にも [依存宣言だけの修正](https://github.com/sorane-dev/moji/commit/3fb1436)を適用した。標準の4ファイルは、基準版、試作の無指定、試作の明示指定でバイト単位で一致した。

MJ 60,786字、GJ 9,421字。文字対応、異体字セレクタ、グリフ順、送り、名称を照合後、FreeType 2.14.2 でヒントを切って墨の総量を比較した。空白4字を除く **70,203字すべてで、24・192・512px の各サイズとも Light < Regular < Medium**。TTF、CFF の標準設定、CFF のヒントなし出力で確認した。ヒントを有効にして表示した場合や、他のサイズにおける順序は保証しない。

### 太さが増えると何が変わるか

下表は TTF を800pxで描いた測定。長さは全角200、面積はその二乗。横線の上に出る鱗と、縦画の左に出るはねを、画の幹と分けて測った。細部は指定した窓での標本であり、全字の推定ではない。

| 指標 | Light | Regular | Medium |
| --- | ---: | ---: | ---: |
| 「十」の縦画幅 | 9.67 | 12.11 | 15.05 |
| 「十」の横画幅 | 6.06 | 6.06 | 6.45 |
| 縦横比 | 1.60 | 2.00 | 2.33 |
| 鱗の高さの中央値（8字） | 9.88 | 10.75 | 12.00 |
| 鱗の墨量の中央値 | 106.55 | 126.64 | 160.90 |
| はねの張り出しの中央値（12字） | 31.38 | 30.25 | 28.25 |
| はねの墨量の中央値 | 157.02 | 174.16 | 186.68 |
| 議・鬱・驚・鑑・譲・薔・警・齋・顔の囲まれた内白の面積率 | 6.40% | 6.05% | 5.44% |

### 残る警告

[研究版の quality-audit](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/terminal-review.md) で実際のファイルを読み直した。標準ウェイトの参照書体との差を数えるため、太さを変えたこと自体で出る差も含む。接続、内白、異体字は個別に見て判断する。

| 検査項目 | TTF 300 / 400 / 500 | CFF 300 / 400 / 500 |
| --- | --- | --- |
| 1〜6画の1,554字で連結・内白の警告 | 41 / 38 / 34 | 39 / 34 / 31 |
| 25画以上の6,429字で同じ警告 | 3,654 / 3,673 / 3,781 | 3,644 / 3,678 / 3,791 |
| 25画以上で T 字のすき間の警告 | 356 / 313 / 278 | 356 / 308 / 275 |
| AI 試作外字2,706字で連結・内白の警告 | 123 / 75 / 157 | 120 / 89 / 164 |
| 異体字8,261組で参照に比べ区別が小さい警告 | 47 / 59 / 60 | 44 / 58 / 56 |

細字は接続の抜け、中太は多画の内白に注意する。例えば「鬱」は TTF の192pxで囲まれた白が4・2・5個になった。白が増える理由には、隣り合う画がつながったこともある。

独立の検査で各ファイルの cmap から異体字の組を再構成し、同じペン原点で描いた。128pxで画素が完全に一致する組は各8組あり、どちらのウェイトにも新たな一致はなかった。24pxでは「麟」の基底字と U+E0105 の TTF が要確認。濃度差の総和が118・129・163で、細字は半画素分の128を下回った。見分けられるかどうかは実際の表示で確認する必要がある。

[FreeType のステム強調](https://freetype.org/freetype2/docs/reference/ft2-properties.html) を切った場合と強制した場合の両方で、CFF の9〜18pxの全字を描画前に読み、極端な制御点の飛び出しがないことも確認した。[検査コード](https://github.com/sorane-dev/moji/blob/feat/ink-lab/scripts/inklab/kage_bench/frame/cff_bounds.py)

## テスト

```sh
cargo test --locked -p moji-kage-engine -p moji-kage-font -p moji-kage-cli --all-features
python scripts/test_weight_details.py
```

[小さな CLI 統合試験](../crates/moji-kage-cli/tests/static_weights.rs) は、その場で異体字を含む試験用の参照フォントを作る。ネットワークや外部のフォントデータは不要。全巻の比較には上記の入力が必要。

# 鱗をどこに置くか

[試し刷りを保存する](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/serif.html) ・ [一字の入力例と Rust の挙動](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/open-bar) ・ [白の通り道](ink-lab-white.md) ・ [3ウェイトの全巻検査](https://github.com/sorane-dev/moji/blob/feat/mincho-static-weights/docs/static-weights.md)

## 「𧔫」の右に、なぜ白が残らないのか

右上の「曰」の中を見ると、短い横画の鱗が縦画に触れそうです。原稿をたどると `u2752b-j → dkw-00305 → u66f0-04` と部品が重なります。「曰」で縦画の10手前に止めた横画は、組み上げると約6.77手前に来ます。そこに縦画の太さと鱗が加わります。

[前の試作](ink-lab-white.md)で鱗を丸めても、右端の位置を固定すると、隙間は全角を1,000として **0.49** のままでした。TTFの輪郭座標で、わずか1単位です。そこで、左右の壁、上下の空き、横画の太さを見て **鱗の終わる位置も学習** させました。

![文選明朝の標準ウェイト。𧔫では右の隙間が開き、日では開きすぎる。端をよけて通れる円の直径をそれぞれの下に表示](../presets/ink-lab/serif/place.png)

上は「𧔫」U+2752B。学習案では鱗を右壁から引き、上下の白の間を通れる円の直径が **18.07** になります。赤い印が右から上へ動いています。次に余白を広げるには、鱗の高さを変える必要があります。

下は「日」の一つの異体字 `U+65E5 U+E0102`。元から空きがあります。学習案では **13.18 → 46.39** と大きく開き、今回は元の形を残しました。一方、通常の「日」`MJ013151` は中の横画を縦画につなぐ指定です。初めから開ける案を作りません。

**この3つを区別するため、KAGE からは画の役割を、活字からは周囲に合わせた筆端の置き方を受け取ります。** この実験は描画の調整です。部品の選択、異体字の区別、接続指定そのものが違う原稿は、[作字台](ink-lab-read.md)や[一画の校正](ink-lab-frame.md)で直します。

## 手元で見比べる

[HTML を保存](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/serif.html)してブラウザーで開きます。作例と計測器を同梱しました。ネットワークや書体のインストールは不要です。

1. **同じ定義で太さを変える。** `#MJ047991` を開き、TTF と CFF を切り替えます。固定寸法の案でも空く点に注目してください。中太でできる余地は細字より少なくなります。
2. **変えなかった字を調べる。** `#MJ013152` を開き、横画をつなぐ「日」と見比べます。`#bench` では囲みの幅と横画の高さを自分で動かせます。全33字と対照の「日」を用意しました。
3. **手元の原稿を試す。** `#entry` に KAGE や部品を含む原稿を入れます。ブラウザー内で同じ Rust を動かします。入力は外部に送りません。手元の原稿で見られるのはエンジンの描画までです。完成フォントと小サイズの比較は、実際に書き出した作例に限ります。

## 学習が効いたのはどこか

学習の手本は Noto Serif CJK JP 2.003 です。各ウェイトで29,876字形の元の3次曲線を読み、横画の終わりと向かい合う縦画を探しました。囲みの内側にある678例と、他の位置にある2,963例を使いました。抽出できた形に限るので、全ての鱗を代表する資料ではありません。ここには KAGE の生成画像も MJ・GJ の正解画像も使っていません。

入力は太さの段階、横幅、上下の空き、横画の厚み、右の縦画の上下の長さ、鱗と壁が同じ輪郭に属すかの8個。字の名前や部品番号を渡しません。隠れ層は各32ユニットの2層で、活性化関数は SiLU です。壁までの距離と鱗の寸法6個、2本の3次曲線の制御点4個の座標、合わせて14値を推定します。

囲みがある224字形を、同一字の全ウェイトや同一条件の重複をまとめて216群に分け、5分割で評価しました。右の壁と横画の下面を基準に、先端、頂点、横画から立ち上がる位置の3点が手本からどれだけ離れたかを平均しました。表は全角1,000あたりの絶対誤差で、小さいほど手本に近くなります。

| 推定方法 | 3点の距離 | 右壁との間隔 |
| --- | ---: | ---: |
| ウェイトごとの中央値 | 17.90 | 12.83 |
| 囲みの例で線形回帰 | 12.11 | 10.38 |
| 囲みの外の例だけで学習 | 11.65 | 9.24 |
| 内外を区別せず学習 | 9.70 | 8.35 |
| 囲みの例だけで学習 | 9.15 | 7.47 |
| 内外の区別を渡し、両方で学習 | **9.08** | **7.41** |

内外の区別を渡したときの3点の誤差は、区別しない場合と比べて平均で 0.62 小さくなりました。群単位の復元抽出4,000回で差の95%区間は −1.16〜−0.09。囲みだけで学習した場合との差は −0.67〜+0.50 で、他の位置の例を加える利点は判然としません。手本の再現性を測る試験で、美しさの評価には人による比較が必要です。[集計とモデルのハッシュ](../presets/ink-lab/serif/summary.json)

## 文選明朝に当ててみる

[エンジン](https://github.com/sorane-dev/moji/blob/feat/kage-proof/crates/moji-kage-engine/src/finish/crossbar.rs)では、太さを反映した後の上下左右の画と中央の横画を調べます。終端が開いた直線で、囲みの境界が特定でき、他の画が割り込まないものに限りました。MJ 60,783字形と GJ 9,420字形のうち、対象は **33字形の34か所** でした。左端の接合は残し、右端を置き直してから、白が通れるかを測ります。

| 試し刷りに残した原稿 | 細字 TTF | 標準 TTF | 中太 TTF | 標準 CFF |
| --- | ---: | ---: | ---: | ---: |
| 𧔫　MJ047991 | 0.49 → 21.00 | 0.49 → 18.07 | 0 → 14.16 | 1 → 18 |
| 𢅒　MJ035172 | 0.98 → 26.37 | 0.98 → 21.97 | 0 → 15.62 | 1 → 22 |
| GJ001224 | 0 → 33.20 | 0 → 28.32 | 0 → 25.88 | 0 → 28 |

値は書き出した一字の輪郭で測った、上下を通れる円の直径です。エンジン内で5画だけを測った結果とは、丸めや他の画の影響で少し変わります。ゼロは測定上の通路なしを示します。

- 3ウェイトと両形式のどれでも、元が 7.8125 未満で、変更後が 7.8125 以上になる案を残します。全角128pxで1画素という試験上の目安です。
- 128、256、384、512pxの検査で、新たに現れる内白などの警告が増えず、同一ウェイト・同一サイズの両形式で余分な内白の警告が少なくとも一度解消することも求めました。位置を追った白、接続、異体字の差なども検査しました。[判定コード](../scripts/inklab/kage_bench/bar/route.py)
- 原稿と候補のハッシュを含む計画を作り、3字だけを変更して再生成。TTF のヒントなしと `stem-grid`、CFF のヒントなしと `auto` を比較しました。全巻の割り当て、送り、グリフ順、対象外のグリフの描画命令が変わらないことを検査しました。

### 白が一つ減るのは失敗か

「𧔫」の24pxの描画では、白い領域が4個から3個に減ります。元の画素を一つずつ追うと、横画の上の6画素と下の7画素がすべて残ってつながり、15画素になりました。別の2領域も6画素、5画素のままです。

そこで、個数の警告は記録に残し、**元の白が全部残って当該画の上下だけがつながった場合**に限り、この警告を保留の理由から除きました。別の隙間の消失、異なる場所での合流や、意図した接続が切れる場合まで許すと、異体字を損ないます。

### 異体字と実寸の検査

33字を選別する前に、影響し得る異体字9組を3ウェイト、両形式、9〜18pxの540条件で比べました。濃度差の総和が半画素未満の条件は、元の15から、中央値で24、学習案で9。一方、最も濃度差の大きな画素でも差が32/255に届かない条件は、元の9から、中央値で51、学習案でも21に増えました。片方の指標だけでは見逃しがあります。新たに閾値を下回る組は見送ります。

選んだ3字は FreeType、Chrome、Firefox、WebKit でも印字しました。3字×3ウェイト×10サイズ×17通りで1,530条件です。元の印字と比べ、参照画像で分かれている墨や白の領域を、個別に識別できるようになった条件は366、失った条件は90。両方が起こった11条件はどちらにも含みます。各判定は濃度の閾値を64、102、140と変えて調べ、一つでも生じた条件を1件として数えました。[描画環境別の集計](../presets/ink-lab/serif/browser.json)

### 学習と固定寸法のどちらを入れるか

固定案でも白い通路は開きます。小サイズの結果を比べるため、選んだ原稿、書き換える場所、ウェイト、ヒントの条件をそのままに、鱗の決め方だけを変えたフォントを全巻作りました。学習案で通路が開くことを先に調べて選んだ3字なので、別の字に対する優劣の推定には使えません。

| 1,530条件での比較 | 区別が増えた | 区別が減った | 両方 | 印字が変わった |
| --- | ---: | ---: | ---: | ---: |
| 元の印字 → 固定案 | 168 | 72 | 5 | 1,530 |
| 元の印字 → 学習案 | 366 | 90 | 11 | 1,530 |
| 固定案 → 学習案 | 227 | 33 | 2 | 1,528 |

「両方」は前の2列に含まれます。固定案から学習案に替えたときの増減を字別に分けると、𧔫は132と9、𢅒は19と8、GJ001224は76と16です。同じ親字の太さや大きさが違う印字を繰り返し測っています。[3字の輪郭、字別、描画器別、ウェイト別の内訳](../presets/ink-lab/serif/comparison.json)

![9pxのGJ001224をヒントなしで比較。TTFは囲み内の一画素が67から63、CFFでは62から77](../presets/ink-lab/serif/threshold.png)

GJ001224を9pxで印字すると、同じChromeでも [TTF](https://github.com/sorane-dev/moji/issues/65) と [CFF](https://github.com/sorane-dev/moji/issues/64) で白の判定が逆になります。決め手は濃さ64の境をまたぐ**わずか一画素**。区別できるというのは、参照字形の白をこの濃さで分けて追えるという意味です。肉眼での好みや読みやすさは別途確かめる必要があります。

画面の「本文サイズの検査」で「固定案 → 学習案」を選ぶと、同じ条件を再生できます。拡大図の点を押すか、矢印キーで移動して両方の濃さを読みます。「消えた例へ」で悪化した箇所へ進みます。画面の下には上図の2条件へ直接移動するリンクがあります。

大きな輪郭で通路が開いても、小さい文字では別の線が弱まることがあります。この3字も校正候補です。既定の文選明朝には入れていません。

## 追試の手順

### 一字だけ試す

[Rust の使い方](https://github.com/sorane-dev/moji/blob/feat/kage-proof/experiments/open-bar/README.md)にある5画の入力で、右が開いた場合と閉じた場合を試せます。フォントの取得や再学習は不要です。

### 二つのブランチを用意する

この記録と [Python コード](../scripts/inklab/kage_bench/bar/) は `feat/ink-lab` にあります。Rust と全巻検査には `feat/kage-proof` の [66c98f1](https://github.com/sorane-dev/moji/commit/66c98f1c4434cb761b41befa0af0dd3ac90a62a2) を使います。

```sh
# feat/ink-lab のリポジトリ直下で実行
git fetch origin feat/kage-proof
git worktree add --detach ../moji-bar 66c98f1c4434cb761b41befa0af0dd3ac90a62a2
engine="$(cd ../moji-bar && pwd)"
export PYTHONPATH="$engine/scripts:$PWD/scripts/inklab"
export FRHOME="$PWD/work/verify-serif/frame"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
```

試験環境は Rust 1.98.1、Python 3.12、[依存パッケージ](../scripts/inklab/requirements-tested.txt)、PyTorch、FreeType 2.14.2 です。出力は `FRHOME` の親ディレクトリ以下に作ります。既存の原稿や検査出力と混ぜずに実行してください。

### 活字から学び直す場合

手本は [Noto Serif CJK](https://github.com/notofonts/noto-cjk/tree/9b0f1436e455d902de067a2501422e5dc71ad16b/Serif) の日本語面です。SIL Open Font License 1.1。[取得元とファイル検証](../scripts/inklab/sources.py)と[各ファイルのハッシュ](../scripts/inklab/faces.json)を参照してください。元の観察記録とフォントは配布物に含めていません。

```sh
python scripts/inklab/sources.py --ofl-only
for weight in Light Regular Medium
do
  python -m kage_bench.bar.terminal "$weight"
done
python -m kage_bench.bar.learn --device cpu
python -m kage_bench.bar.survey export
```

ROCm を含む対応環境では `--device cuda` も指定できます。`bar/fit/summary.json` に分割別の件数と集計、`bar/fit/crossbar.json` に推論用の定数ができます。実行機器によって学習結果に差が生じます。比較の再現には Rust に同梱した定数を使います。SHA-256 は `7df10b825b1cab3e41cb3b99f1b9d3db08d20127e20a506cbb0028698d9599c1` です。

### 全巻を書き出す場合

再学習を省略できます。[原資料の入手先](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/sources.md)と[入力の SHA-256](https://github.com/sorane-dev/moji/blob/feat/kage-proof/docs/terminal-review.md#検証環境と参照データ)を確認し、次の4ファイルと `wasm32-unknown-unknown` ターゲットを用意します。

- `work/type-lab/sources/glyphwiki/dump_newest_only.txt`
- `work/type-lab/sources/glyphwiki/LICENSE.txt`
- `work/inklab/sources/ipamj-reference-font/ipamjm00601.zip`
- `work/inklab/sources/gj-reference-font/acgjm-20260818.zip`

ブラウザーの検査には Playwright の Firefox・WebKit と、`CHROME` で指定する Chrome（既定 `/usr/bin/google-chrome`）を使います。比較図の見出しには Noto Sans CJK JP と Noto Serif CJK JP を使います。

```sh
dump=work/type-lab/sources/glyphwiki/dump_newest_only.txt
python -m kage_bench.bar.pipeline "$engine" "$dump" --dry-run
python -m kage_bench.bar.pipeline "$engine" "$dump"
```

`--end inventory` で候補を確認して止め、`--start trial` から再開できます。`select` までで候補の比較と選別、`proof` までで再生成した両形式の照合、`exhibit` までで `bar/export/serif.html` の生成と画面の検査を行います。その先で選別を通った同じ原稿にウェイト別の中央値を適用し、`bar/constant/comparison.json` に差を記録します。最後の `constant-exhibit` で `bar/threshold.png` と3方式を比べられるページを作り、Chrome・Firefox・WebKit のそれぞれで4,590組の図版を元データと照合します。

学習と比較の参照書体、GlyphWiki の定義、文選明朝の生成物にはそれぞれ利用条件があります。試し刷りの末尾に出典・同梱コードの表示があります。

# 一字の印字から、直せる KAGE 原稿を作る

「嵐」の画像を渡すと「山」と「風」を見つけ、二つの部品の名前と位置を KAGE で返します。画の形は部品に、筆端の仕上げは描画エンジンに任せます。すでに書かれた漢字を手掛かりに新しく原稿を起こす実験です。左右か上下に分かれる漢字を対象にしています。

[作字台を保存して試す](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/read.html) ・ [Rust で「嵐」を追試](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/part-reader) ・ [既存の外字の一画を校正する](ink-lab-frame.md) ・ [研究の背景](ink-lab-research.md)

![二つの部品を選び、同じ原稿を明朝とゴシックで比較する作字台](../presets/ink-lab/parts/reader.png)

## 最初に試す五つの操作

1. **「嵐」を読む。** HTML を保存してブラウザで開きます。見本の印字に近いか、明朝で筆端を描き足すとどうなるか、ゴシックでも読めるかを見ます。「部品の使い方」を「印字の形」に替えると、同じ「山」にも違う部品名と枠を選ぶ様子が分かります。
2. **「恫」を直す。** 最初の案は「忄」を「亻」と誤ります。左の部品に「忄」を指定し、偏の形 `u5fc4-01` を選び、配置の基準を「明朝とゴシックの画間」に替えて「自動で配置」を押します。標準の明朝にすき間ができても、ゴシックで隣り合う箇所が残ります。「隣接を拡大」で同じ場所を比べ、枠や部品の選択を見直します。「一つ戻す」で直前の案に戻れます。
3. **「排」を比べる。** 「配置を比べる」で、印字から推定した手偏と「非」の配置、二部品のつながりを推定した配置、すき間を優先した配置を並べます。「境目を拡大」で同じ位置を見比べられます。
4. **「搗」の右側を選び直す。** 画面に出た注意から「鳥」「島」「烏」を同じ大きさで比べます。[部品の照合例](#確認する部品を先に示す)で誤りの見つけ方を紹介します。
5. **自分の字を試す。** 「手元の一字を使う」で、正方形の明るい地に黒い一字、端末のフォントで印字した漢字、手書きのどれかを選びます。分割方向や色分けを修正したり、部品をドラッグしたりできます。正しい部品がない時は、無理に合わせず候補を保留してください。

![恫の偏を人が選び、機械が配置を再検討したところ](../presets/ink-lab/parts/correction.png)

ブラウザ内で動きます。**画像の送信や審査の登録はありません。** KAGE 定義はコピー、部品と依存先は JSON、筆端を含む輪郭は SVG で保存できます。Studio のリンクを開くと原稿と参照部品を URL の末尾で編集画面に渡します。画像は含みません。漢字を入力した場合と見本では、その文字自身とそれを参照する候補を除きます。画像だけの入力には除外する文字コードがありません。

### 「嵐」の実行結果

```text
99:0:0:1:-5:201:152:u5c71-03$99:0:0:3:46:203:202:u98a8-j
```

`99` は部品参照。最初の矩形に「山」、次の矩形に「風」を置きます。部品の余白も枠に含むため、座標が0〜200をわずかに超えても、そのまま墨がはみ出すとは限りません。作字台は実際の曲線の端を検査します。

## 何を学習したか

* **分ける。** 82,470件の二部品構成で、左右か上下かと墨の各画素がどちらの部品に属するかを学習しました。斜めに入り組む偏と旁を一本の切断線で分ける必要がありません。
* **見つける。** KAGE で位置や太さが変化した印影、Noto Serif JP、Noto Sans JP、BIZ UD明朝の印字を使い、同じ部品の特徴を近づけました。大きな辞書から部品を絞り、作字台には32,722候補、9,456文字分と依存先を含む39,561定義を収録しました。
* **使い方を覚える。** 学習用の親字3,395字を使い、どの部品か、その位置ではどの変種かを二段に分けて選びました。訓練例自身の使用分は頻度から引きます。親字の文字コードから正解名を引く特徴は使いません。
* **試し刷りする。** 各側8候補の組み合わせを Rust で描き、最大8案の枠を調整します。「部品の使い方」は学んだ部品の第1組を保ちます。「印字の形」は再描画を重視します。表示している重なり率は正解確率を意味しません。

[分割モデル](../presets/ink-lab/parts/split/) ・ [部品の識別モデル](../presets/ink-lab/parts/model/) ・ [順序の学習](../scripts/inklab/kage_bench/parts_lab/form_train.py) ・ [Rust と WebAssembly](https://github.com/sorane-dev/moji/tree/36f4c74ca1f2d2f0216eb1f75355be89d47dfade/experiments/part-reader)

## 何がどれだけ当たるか

### 印字から部品名を読む

左右・上下の区別と、両側の部品の文字コードをすべて第1候補で当てた数です。1書体あたり431字。ここでは変種の記号や座標までの一致は求めていません。先に画像から部品を探す段階だけを測りました。

| 書体 | 幾何で分割・照合 | 分割だけ学習 | 分割と識別を学習 | 学習と印影を併用 |
| --- | ---: | ---: | ---: | ---: |
| Noto Serif JP | 248 | 283 | **364** | 358 |
| BIZ UD明朝 | 270 | 303 | **378** | 372 |
| Noto Sans JP | 242 | 273 | 322 | **346** |
| しっぽり明朝 | 235 | 274 | **359** | 354 |

同じ組み合わせと同じ方向を学習で見た字を除くと418字です。4書体合計で幾何だけの965件から、分割と識別を学習した場合の1,387件へ増えました。差は25.24ポイント。親字単位で取り直した95%区間は21.59〜28.95ポイントです。追加2,762字では6,038件から9,114件でした。個々の子部品は既知の場合があります。[分割、照合、対象文字の内訳](../presets/ink-lab/parts/reading.json)

### 描き直しても、正しい部品を選べるか

ここからは、学習に使わなかった**しっぽり明朝**の画像だけを入力しました。元の定義は採点時に使い、対象の親字を子部品や孫部品に使う案も除いています。入力書体と、生成したゴシックに対応する Noto Sans JP の2通りで印字の重なり（128px の IoU）を計りました。

| 418字の第1案 | 方向と二部品が一致 | 変種と版も一致 | 明朝の重なり | ゴシックの重なり |
| --- | ---: | ---: | ---: | ---: |
| 大きな辞書、幾何で候補を選ぶ | 246 | 38 | 0.710 | 0.615 |
| 大きな辞書、学習と印影を併用 | 317 | 41 | **0.732** | **0.629** |
| 作字台、印字の形を優先 | 320 | 41 | 0.725 | 0.626 |
| 作字台、部品の使い方を優先 | **367** | **245** | 0.714 | 0.621 |

比較するなら前半2行、後半2行のそれぞれです。辞書を絞った作字台では、使い方を学ぶと変種と版の一致が **41字から245字**に増えました。位置は別に評価しています。参照の名前に近づくほど、画素の重なりは少し落ちました。同じ輪郭に複数の名前がある場合も、異なる名前は不一致です。

追加2,762字では作字台の二部品の一致が2,129字から2,478字へ、変種と版の一致が228字から1,671字へ増えました。候補なしは本試験2字、追加18字で、いずれも分母に含めています。辞書の部品から組める二部品字に対象を制限した値です。任意の漢字全体や、実在しない外字、かな、崩し字への成功率には読み替えられません。

[大きな辞書の418字](../presets/ink-lab/parts/compose-test.json) ・ [追加2,762字](../presets/ink-lab/parts/compose-extra.json) ・ [作字台の418字](../presets/ink-lab/parts/test-report.json) ・ [追加2,762字](../presets/ink-lab/parts/extra-report.json)


## 確認する部品を先に示す

「搗」の見本を選び、**右の候補を比べる**を押してください。灰色の手偏は同じ部品です。下に点が並ぶ「鳥」「烏」に対して、見本には「山」の縦画があります。「島」を採れば、筆端を塗り直すことなく、右の参照先を `u9ce5-02` から `u5cf6-j` に替えた原稿を Studio に渡せます。最初の案には「一つ戻す」で戻れます。

![「搗」の見本と、手偏に鳥、島、烏を組んだ三つの実際の印字](../presets/ink-lab/parts/comparison.png)

この見本は418字の試験の一例です。明朝の重なりは最初の「鳥」で65.8%、配置を合わせ直した「島」で67.4%です。違いは右下に集中します。第一案の重なりが高いだけで確認を省くと、別の字の原稿を通す恐れがあります。

### 一割だけ校正するなら

左右または上下のどちらで読み違えたかを学ぶため、両側を別々に採点します。候補間の得点差、部品として使われた場所、実際に組み直したときの印字の差など16項目を使うロジスティック回帰です。原稿を作れた訓練用3,392字で学習し、開発用417字で上位42字に注意を出す境界を選びました。字ごとに高い方の点で並べます。点は校正する順番を決めるための値です。

| 検査対象 | 原稿あり | 分割方向か部品を誤った字 | 先に見る数 | 印字の重なり順で発見 | 部品の検索得点順 | 学習した順 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 試験418字 | 416 | 49 | 42 | 27 | **31** | 30 |
| 拡張2,762字 | 2,744 | 266 | 274 | 147 | 154 | **169** |

同じ時間を使う比較として、ここでは各集合の一割を四捨五入して選びます。正解は元の KAGE の分割方向と二部品の種類。部品の枝番、配置や美しさは別に評価します。原稿の出なかった2字と18字は順位に入らず、別に確認が必要です。拡張集合で印字の重なり順から学習した順に替えると、新たに33字を発見する一方で11字を逃します。通常の試験では検索得点順とほぼ同じです。

作字台は手元の一字にも使えるよう、開発時に決めた境界を固定しています。拡張集合では339字に注意が出て、178字で実際に方向か部品が違いました。強く注意を出した側が誤りに該当したのは163字。未検出は88字です。両側に注意が出た111字のうち94字に誤りがあり、分割方向から確認する価値があります。

誤りのある178字のうち53字は明朝の重なりが60%以上ありました。注意の強い側を機械的に別の種類の最上位候補に替える試算では、正しい組に戻るのは36字、正しかったのに崩れるのは161字です。そこで作字台は第一案を維持したまま、確認する側に最大二つの別案を並べます。どの案を採るかは手本を見ながら決められます。

[検査の全件集計](../presets/ink-lab/parts/triage-report.json) ・ [ネイティブ版の照合](../presets/ink-lab/parts/triage-confirmed.json) ・ [「搗」の再現手順](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/part-reader#搗の右側を確認する)

## 部品は合っていても、すき間は合わない

![恫の境目を拡大。ゴシックだけで一画が隣り合う](../presets/ink-lab/parts/contact.png)

部品名を固定し、どこに配置するかだけを変えました。128px で案を作り、別の192px の格子で元の KAGE と候補の双方を描いて検査します。明朝・筆端を生成した明朝・ゴシックのどれかで、二部品の墨が濃度128以上で同じ画素に乗るか、縦横斜めに隣り合ったら「接する」と数えました。枠外の判定はベジェ曲線の極値を使います。

| 同じ416字での検査 | 接する | 元になかった接触 | 元にあった接触が消える | 枠外に墨 |
| --- | ---: | ---: | ---: | ---: |
| 元の KAGE | 165 | — | — | 1 |
| 部品の使い方を優先した第1案 | 255 | 152 | 33 | 137 |
| 明朝を再配置 | 240 | 137 | 43 | 141 |
| さらにゴシック・枠外を考慮 | 100 | **37** | 114 | 1 |
| つながる字か推定してから配置 | 140 | 68 | 78 | 1 |

「元になかった」「消える」は同じ書体同士で比較し、一つでも該当する字の数です。両方に該当する字があります。元の部品名と版まで一致した245字に限定しても、新しい接触は84→21字、消えた接触は22→63字です。すべて離せばよいわけではありません。

明朝を再配置すると、しっぽり明朝への重なりは 0.714 → 0.720。ゴシックと枠外も気にすると 0.695 に下がりました。**印字の近さ、部品の正しさ、別書体での接触はそれぞれ違う判断です。** 自動配置は手で呼び出す別案とし、最初の案を残して比較できるようにしました。

### つながったままにしたい字もある

![排の同じ二部品を、接触の予測を変えて配置](../presets/ink-lab/parts/layouts.png)

「排」では、元の KAGE にあった接触を再現できた案のほうが、偏の鱗と「非」の横画がぶつかって見えます。「鮮」でも、接触を許すと元にないつながりができます。**原稿に忠実なことと、字として美しいことは別々に確認します。**

分割した印字で画間を測り、配置案を明朝とゴシックで描いて同じように測ります。原稿を3通りで刷ったときに接触する割合を、3,392字で学習しました。特徴は107＋230項目。親字コードと部品名は予測に使いません。開発用の417字で、接触の有無を並べ分ける AUC は印字だけなら **0.717 / 0.716 / 0.679**、配置案も使うと **0.807 / 0.817 / 0.776** でした。順に標準明朝、筆端を変えた明朝、ゴシックです。訓練用には Noto と BIZ を使い、しっぽり明朝は開発、検査用の印字に使いました。

推定値が0.5以上なら、接触を避けるために配置を動かす力を1/8にします。「排」では0.807で、三書体すべてに接触が残りました。すき間優先ではどれも離れます。手偏を変えずに両方の案を比較できます。

416字で、すき間優先と比べると、接触の消失は114→78字、元にない接触は37→68字。元の原稿と接触の有無が食い違う字は151→146字で、変化は −1.2ポイント（字単位の95%区間 −4.3〜+1.9）。部品名も一致した245字では84→85字です。しっぽり明朝への重なりは 0.695 → 0.705。**配置を比較する手掛かりにはなりますが、自動採用を裏付ける結果ではありません。**

[学習・開発の内訳](../presets/ink-lab/parts/contact-training.json) ・ [Rust の予測と再照合](../presets/ink-lab/parts/contact-check.json) ・ [つながりを推定した配置](../presets/ink-lab/parts/test-adaptive.json) ・ [配置を学習したコード](../scripts/inklab/kage_bench/parts_lab/air_learn.py)

[印字を優先した再配置](../presets/ink-lab/parts/test-spacing.json) ・ [ゴシックも検査する再配置](../presets/ink-lab/parts/test-guarded.json) ・ [元の定義との比較と95%区間](../presets/ink-lab/parts/test-air.json) ・ [再検査のコード](../scripts/inklab/kage_bench/parts_lab/air_report.py)

追加の2,762字のうち、全方式で案がある2,744字についても比べました。次の「食い違い」は、いずれかの書体で元の KAGE と接触の有無が違う字の数です。

| 配置 | 新しい接触 | 接触が消えた | 食い違い | 枠外に墨 |
| --- | ---: | ---: | ---: | ---: |
| 初案 | 1,134 | 209 | 1,334 | 876 |
| すき間を優先 | 311 | 776 | 1,079 | 11 |
| つながりを推定 | 524 | 489 | **1,006** | 11 |

すき間を優先した配置から推定を使った配置に替えると、223字の食い違いが消え、150字に別の食い違いが出ました。差は −2.66ポイント（95%区間 −4.08〜−1.28）。部品名も合った1,671字だけでは613→564字でした。文字の組を固定したときの配置上の効果で、部品を誤る問題は別に残ります。

[追加字でつながりを推定](../presets/ink-lab/parts/extra-adaptive.json) ・ [追加字の再配置](../presets/ink-lab/parts/extra-spacing.json) ・ [ゴシックを考慮した結果](../presets/ink-lab/parts/extra-guarded.json) ・ [元の原稿と比較](../presets/ink-lab/parts/extra-air.json)

## 追試する

小さな試験は [Rust 版の手順](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/part-reader#readme) から始められます。保存版に含まれる辞書と印字1字を、HTML を実行せずに抽出できます。ブラウザは追加の通信が要らない WebAssembly 版です。32,722候補の圧縮辞書は11,499,378バイト、SHA-256 は `11c22976645644a64b729e4f169d4a988d6fe32dabf82a47bf81cb638c45131d` です。

学習はこのブランチの Python、描画は [36f4c74 の Rust](https://github.com/sorane-dev/moji/tree/36f4c74ca1f2d2f0216eb1f75355be89d47dfade) を使います。`ENGINE` に別チェックアウトの場所、`DUMP` に GlyphWiki のダンプ、`GJZIP` に GJ 参照書体の ZIP を設定します。[手本の準備](ink-lab-finish.md#追試する)を済ませ、リポジトリのルートから実行します。学習には ROCm 版の PyTorch を使いました。配布したチェックポイントを使う場合は `model` と `split` を `$PARTSLAB` にコピーし、`encoder` と `partition` の学習を省略できます。

```sh
export PYTHONPATH="$PWD/scripts/inklab"
export PARTSLAB="$PWD/work/inklab/composition"
m=kage_bench.parts_lab
cargo build --manifest-path "$ENGINE/Cargo.toml" --locked --release \
  -p moji-kage-cli --bin moji-kage --features definition-review
cli="${CARGO_TARGET_DIR:-$ENGINE/target}/release/moji-kage"
python -m "$m.library" "$DUMP"
"$cli" component-atlas --dump "$DUMP" --params "$ENGINE/presets/mincho-v6.json" \
  --names "$PARTSLAB/names.txt" --out "$PARTSLAB/source"
python -m "$m.pairs"
python -m "$m.sourceset" "$ENGINE/crates/moji-kage-editor/public/gj-catalog.json" "$GJZIP"
python -m "$m.encoder"
python -m "$m.lookup" --device cpu
python -m "$m.partition"
for group in val test extra
do
  python -m "$m.bench" --set "$group"
done
python -m "$m.seam"
python -m "$m.report" "$PARTSLAB/reading.json"
```

作字台の辞書は [compact.py](../scripts/inklab/kage_bench/parts_lab/compact.py)、学習と照合は [form_train.py](../scripts/inklab/kage_bench/parts_lab/form_train.py)、[reader_check.py](../scripts/inklab/kage_bench/parts_lab/reader_check.py)、[reader_audit.py](../scripts/inklab/kage_bench/parts_lab/reader_audit.py) です。正確な版を再現するには元のダンプ、手本の版、学習・推論の環境を合わせてください。検査記録にはハッシュを残しています。

### 画間の学習と再検査

上の作業後、`R` を Rust 版の実行ファイル、`F` を `$PARTSLAB/../forms` とします。辞書と順序の学習を済ませた `F` に `parts.gz`、`parts.json`、`order.json` があることを確認します。次の手順では入力、特徴、検査結果を出力するので、新しい実験ディレクトリで実行します。`learn` は訓練用、`val` は比較方法を選ぶ開発用。`test` と `extra` は最終検査だけに使います。

```sh
F="$PARTSLAB/../forms"
python -c 'import sys,pathlib; from kage_bench.parts_lab import reader_check, form_train; d=pathlib.Path(sys.argv[1]); reader_check.prepare(d.parent / "reader"); form_train.prepare(d / "learn")' "$F"
for group in learn val test extra
do
  dst="$F/$group"
  src="$F/../reader/$group"
  if test "$group" = learn
  then src="$dst"
  fi
  mkdir -p "$dst"
  "$R" "$F/parts.gz" --paper "$src/ink.bin" "$src/omit" > "$dst/ink.paper"
  "$R" "$F/parts.gz" --spaced "$src/ink.bin" "$src/omit" "$dst/spaced.bin" > "$dst/spaced.jsonl"
  "$R" "$F/parts.gz" --proposal "$dst/spaced.jsonl" > "$dst/proposals.jsonl"
  "$R" "$F/parts.gz" --reference "$DUMP" "$src/omit" > "$dst/source.inspection"
done
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m "$m.air_learn" "$F"
```

線形モデルは `$ENGINE/experiments/part-reader/src/contact.json` に固定しています。再学習した `both-linear.json` を使う場合は、そのファイルを使った別のビルドを用意します。`--verify` は学習結果、ビルド時のモデルのハッシュ、評価対象全件の推定値と判定を照合します。異なるモデルに同じ結果を流用できません。

```sh
for group in test extra
do
  dst="$F/$group"
  src="$F/../reader/$group"
  for method in batch control guarded adaptive
  do
    key="$method"
    if test "$method" = guarded
    then key=final
    fi
    "$R" "$F/parts.gz" "--$method" "$src/ink.bin" "$src/omit" "$dst/$key.bin" > "$dst/$key.jsonl"
  done
  for key in batch control spaced final adaptive
  do
    "$R" "$F/parts.gz" --inspect "$dst/$key.jsonl" > "$dst/$key.inspection"
  done
  python -m "$m.reader_audit" "$F" "$group" --adaptive
  python -m "$m.air_report" "$F" "$group" --adaptive
done
python -m "$m.air_learn" "$F" --verify "$ENGINE/experiments/part-reader/src/contact.json"
```

### 確認する部品の学習とブラウザ実行の照合

[使った推定器](../scripts/inklab/kage_bench/parts_lab/triage.py) は原稿生成の後段に置いています。新しいモデルを組み込んだときに第一案が変わっていないことも検査します。学習時の推定と、ブラウザ用の丸めを揃えた後の推定を分けて再現できます。凍結した環境の再現には `R0`、`R1`、`R2` として、次の三つのコミットで `experiments/part-reader` の `read` を別々にビルドして指定してください。

| 実行ファイル | 版 | 記録する結果 |
| --- | --- | --- |
| `R0` | [5cb64ef](https://github.com/sorane-dev/moji/commit/5cb64ef573b49a4043561c564f42cf555e7fe5fa) | 学習入力と画間調整 |
| `R1` | [3d69457](https://github.com/sorane-dev/moji/commit/3d694575f5fb6a99acf054284fd41e8cf896deca) | 校正順位を付与 |
| `R2` | [4961b7d](https://github.com/sorane-dev/moji/commit/4961b7d87f3605cddc3708580ac29c43757b92c6) | 認識器の指数関数の丸めを揃えた版 |

各版の作業ツリーで `cargo build --manifest-path experiments/part-reader/Cargo.toml --release --locked --bin read` を実行します。前節とは別の出力先に `parts.gz` と各組の `ink.bin`、`omit` を用意すれば、画間の再学習は不要です。`HTML` にはダウンロードした `read.html` を指定します。検査時のフル版は約19 MBです。

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for group in learn val test extra
do
  dst="$F/$group"
  src="$F/../reader/$group"
  if test "$group" = learn
  then src="$dst"
  fi
  mkdir -p "$dst"
  "$R0" "$F/parts.gz" --batch "$src/ink.bin" "$src/omit" > "$dst/batch.jsonl"
  "$R1" "$F/parts.gz" --batch "$src/ink.bin" "$src/omit" > "$dst/inspection.jsonl"
  "$R2" "$F/parts.gz" --batch "$src/ink.bin" "$src/omit" > "$dst/stable.jsonl"
done
python -m "$m.triage" "$F" "$F/triage-report.json" "$F/triage.json"
python -m "$m.triage_check" "$F" "$ENGINE/experiments/part-reader/src/triage.json" "$F/triage-confirmed.json" --stable
for group in test extra
do
  dst="$F/$group"
  src="$F/../reader/$group"
  "$R0" "$F/parts.gz" --adaptive "$src/ink.bin" "$src/omit" > "$dst/margin.jsonl"
  python -m "$m.air_browser" "$group" "$dst/browser.json" --before stable --expected margin --html "$HTML"
done
```

四つの集合で原稿を作れた6,969字について、丸めの変更による第一案・注意の有無・校正順位の変化はありませんでした。[試験418字](../presets/ink-lab/parts/test-browser.json)と[拡張2,762字](../presets/ink-lab/parts/extra-browser.json)については Chrome のワーカーに同じ印字を与え、第一案、画間調整後の案、注意を出す側を照合しました。原稿なしの20字も含め、食い違いはありませんでした。校正優先度の最大絶対差は3.56×10⁻¹⁵未満です。人が実際にどれだけ早く直せたかは未測定です。

印字見本は [しっぽり明朝](https://github.com/fontdasu/ShipporiMincho)、部品の元データは [GlyphWiki](https://glyphwiki.org/) です。保存版に出典と利用条件を含めました。推定した字形は、戸籍や行政手続での字体の認定には使えません。

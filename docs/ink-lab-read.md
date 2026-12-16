# 一字の印字から、直せる KAGE 原稿を作る

「嵐」の画像を渡すと「山」と「風」を見つけ、二つの部品の名前と位置を KAGE で返します。画の形は部品に、筆端の仕上げは描画エンジンに任せます。すでに書かれた漢字を手掛かりに新しく原稿を起こす実験です。左右か上下に分かれる漢字を対象にしています。

[作字台を保存して試す](https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/read.html) ・ [Rust で「嵐」を追試](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/part-reader) ・ [既存の外字の一画を校正する](ink-lab-frame.md) ・ [研究の背景](ink-lab-research.md)

![二つの部品を選び、同じ原稿を明朝とゴシックで比較する作字台](../presets/ink-lab/parts/reader.png)

**新しい実験**　[「恫」と「搗」を分け直す](#一度で読めない字を分け直す) ・ [「訒」の点と部品の版を確かめる](#部品の形と版を選ぶ)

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
* **見つける。** KAGE で位置や太さが変化した印影、Noto Serif JP、Noto Sans JP、BIZ UD明朝の印字を使い、同じ部品の特徴を近づけました。大きな辞書から部品を絞り、認識には9,456文字分の32,722候補を使います。初版は依存先を含む39,561定義。現在は照合用の別形も含めて103,206定義を収録しています。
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


## 一度で読めない字を分け直す

「恫」を開いて **分け直して比べる** を押してください。一度だけ分割した案は「亻＋同」で、偏の点を拾いそこねます。複数の分け方から選んだ第一案は「忄＋同」。両方を見比べて、別の原稿を選んでから一つ戻せます。保存した HTML の URL 末尾に `#u606b/pool` を付けても開けます。

![左から見本、複数の分割から得た3案、以前の一度の分割。恫の偏の点を比較する](../presets/ink-lab/parts/readings.png)

「搗」`#u6417/pool` の第一案は依然として「扌＋鳥」です。「差が大きい場所へ」を押すと、右下にある「山」と点の違いを拡大できます。朱は第一案にだけ、青は比較する案にだけある墨です。位置や太さの差も色が付くので、左の印字を確かめてから第二案を選びます。

![搗の下部を拡大。見本にある山の縦画と第二案の島に残る画を比較](../presets/ink-lab/parts/readings-detail.png)

### 独立した試験でどこまで読めたか

一字を分けるときに、学習した画素の割り当てに加え、墨の少ない直線と、墨を避けて曲がる境界を試します。候補の確からしさは、境界の作り方、墨の配分、形の一致、競合する部品との点差、配置の頻度など30個の特徴から学習しました。訓練時はどの境界が正しかったかを指定せず、正しい部品を読める分け方の確率を足して評価します。一字を再構成するときに、左と右が同じ境界を使った案を優先しつつ、別々の境界も認めます。字の番号や部品名を特徴量に含めていません。

前節と同じしっぽり明朝の画像、同じ32,722件の認識辞書で、一度だけ分ける「部品の使い方」と比較しました。方向と二部品の種類・順番が全て一致した場合に1字と数えます。入力した親字とその別名を原稿として返す近道を防ぐため、除外した文字への直接・間接の参照を拒みます。

| 比較する項目 | 試験418字 | 追加2,762字 |
| --- | ---: | ---: |
| 一度の分割で原稿を作れた字 | 416 | 2,744 |
| 複数の分割で原稿を作れた字 | 418 | 2,762 |
| 第一案で種類・順番が一致 | 367 → **392** | 2,478 → **2,588** |
| 正しくなった字 ／ 誤るようになった字 | 25 ／ 0 | 116 ／ 6 |
| 第一案で枝番・版まで一致 | 245 → 256 | 1,671 → 1,735 |
| 上位3案に正しい種類・順番を含む | 377 → **411** | 2,528 → **2,701** |
| 上位3案に正しい枝番・版まで含む | 259 → 267 | 1,760 → 1,813 |

**第一案が正しくなった割合の差**は、試験で +5.98 ポイント（95%区間 +3.83〜+8.37）、追加で +3.98 ポイント（+3.22〜+4.78）。同じ親字どうしを対応付けた取り直しです。座標・伸縮、字体としての妥当性、読み手の好みはこの正答数には入りません。

従来の第一案が誤った49字と、案を作れなかった2字のうち44字で、今回の上位3案に正しい種類の組がありました。従来の注意が出た側で、部品を一つだけ差し替える案だと5字でした。対象範囲も人が見る案の数も違います。これは正しい答えが候補に入った字数です。人が実際に正しい案を選べるかは別途測る必要があります。

作字台では第一案と同じ軸の候補だけを同時に編集できます。試験の全1,254案と、追加の8,286案のうち8,282案が対象です。配布版の WebAssembly と辞書を Chromium で全件動かし、[試験](../presets/ink-lab/parts/test-recovery-browser.json)・[追加](../presets/ink-lab/parts/extra-recovery-browser.json)ともに表示候補の参照名、座標、順位がネイティブ版と一致しました。CLI は異なる軸の案も返します。今回の両集合では第一案の軸が全字で参照と一致したので、異なる軸を除いても上位3案の正答数は変わりません。

**何が効いたか。** 3,395字で学習し、別の418字で方式を選びました。選択用では、同じ境界を必須とすると393字、別々の境界も認める方式で397字が一致しました。ところが試験では393対392字、追加では2,589対2,588字で、後者がどちらも1字少なくなりました。複数の境界を試す利点は大きく、左右別の境界を許す利点はまだ確認できません。

[試験](../presets/ink-lab/parts/test-recover.json) ・ [追加](../presets/ink-lab/parts/extra-recover.json) ・ [選択用](../presets/ink-lab/parts/val-pool.json) ・ [一部品の差し替え](../presets/ink-lab/parts/test-choices.json) ・ [順位の学習](../scripts/inklab/kage_bench/parts_lab/pool.py) ・ [Rustでの再構成](https://github.com/sorane-dev/moji/blob/ee541f3dabbd40e7d2c8ee57022a7f6ff1b79cfa/experiments/part-reader/src/pool.rs)

## 部品の形と版を選ぶ

試験の「恫」は種類が合っても、元の定義の「同」は `u540c-08`、第一案は `u540c-02` です。「訒」`#u8a12/pool` は分け直すと「刀」を選ぶ失敗例です。第二案の「刃」でも、点と斜めの画の関係は手本と異なります。

1. 「訒」の「原稿の手直し」で、右の辞書に `u5203-g02` と入力し、「辞書から選ぶ」を押します。斜めの画の左に離れた点を確認します。
2. 左は `u8a01-01@3` と入力します。見本の定義と照合すると、部品名まで一致します。枠と伸縮はまだ確認が必要です。
3. 原稿を保存すると、依存する部品の定義も一緒に入ります。存在しない版は最新版に読み替えず、画面に案内を出して元の原稿を残します。

地域形や異体字、枝番の違う60,413件と、依存先に実体のある版付きの3,251件を照合用に加えました。認識対象の9,456文字の範囲を保ち、同じ部品の別名が多いほど分類で有利になることを避けるため、これらを認識の票に加えていません。

| 元の名前を人が与えたとき | 試験418字 | 追加2,762字 |
| --- | ---: | ---: |
| 両部品を枝番・版まで指定して組版できた字 | 324 → **397** | 2,109 → **2,563** |
| 版指定のある部品を引けた数 | 0 → 45 / 64 | 0 → 245 / 423 |

この検査では正しい部品名を与え、入力字の再利用を禁止したまま、左右・上下を等分する仮の枠で描画しました。両部品の依存先、3種類の輪郭、明朝・ゴシックの印字を確かめています。自動認識の試験と区別してください。

「亹」と「兗」では上に置く「亠」の墨が薄く、上半分いっぱいに広げると定義の枠の下端が許容範囲を超えていました。手動検索では外側の端を保ったまま収めるよう直し、辞書にはあるのに選択できなかった2字も出力できました。既存の定義や認識順位を変更する処理はありません。

[追加した辞書の記録](../presets/ink-lab/parts/regional.json) ・ [枠の調整前](../presets/ink-lab/parts/coverage-original.json) ・ [調整後](../presets/ink-lab/parts/coverage.json) ・ [版指定の実装](https://github.com/sorane-dev/moji/blob/ee541f3dabbd40e7d2c8ee57022a7f6ff1b79cfa/experiments/part-reader/src/lookup.rs)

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

小さな試験は [Rust 版の手順](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/part-reader#readme) から始められます。保存版に含まれる辞書と印字1字を、HTML を実行せずに抽出できます。ブラウザは追加の通信が要らない WebAssembly 版です。旧版の32,722候補の圧縮辞書は11,499,378バイト、SHA-256 は `11c22976645644a64b729e4f169d4a988d6fe32dabf82a47bf81cb638c45131d` です。現在の保存版は照合用の別形を加えた12,856,306バイトの辞書です。SHA-256 は `857658a522775f4d529dc698c38569355f5bcf6d3b1da6cb6cca13a8a05ed327`。抽出プログラムはどちらも扱えます。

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

### 分割を変えた再推定と辞書の照合

上の準備に続けて、[ee541f3](https://github.com/sorane-dev/moji/commit/ee541f3dabbd40e7d2c8ee57022a7f6ff1b79cfa) の `experiments/part-reader` を使います。`F/parts.gz` は手動照合の別形を加える**前**の辞書です。認識の照合に使う親字ごとの `omit` と `ink.bin`、直前の `stable.jsonl` を残して実行します。`--all-choices` は左右それぞれを単独で差し替える対照なので、再推定だけを試す場合はその行と `choices` を省略できます。

```sh
P="$ENGINE/experiments/part-reader"
T="$PARTSLAB/../reader-build"
cargo build --manifest-path "$P/Cargo.toml" --locked --release --target-dir "$T" \
  --bin read --bin collect --example pair_check
R="$T/release/read"
for group in learn val test extra
do
  dst="$F/$group"
  src="$F/../reader/$group"
  if test "$group" = learn
  then src="$dst"
  fi
  "$R" "$F/parts.gz" --divisions "$src/ink.bin" "$src/omit" > "$dst/divisions.jsonl"
  "$R" "$F/parts.gz" --all-choices "$src/ink.bin" "$src/omit" "$dst/all.bin" > "$dst/all.jsonl"
  python -m "$m.choices" "$F" "$group"
  if test "$group" != learn
  then
    "$R" "$F/parts.gz" --batch "$src/ink.bin" "$src/omit" "$dst/batch.bin" > "$dst/repeat.jsonl"
    "$R" "$F/parts.gz" --recover "$src/ink.bin" "$src/omit" "$dst/recovered.bin" > "$dst/recovered.jsonl"
  fi
done
python -m "$m.pool" "$F" --fit 4 --together 4 --model "$F/fitted.json"
cp "$P/src/coherence.json" "$F/coherence.json"
python -m "$m.pool" "$F" --model "$F/coherence.json" --evaluate val test extra
python -m "$m.recover" "$F" val test extra
```

`fitted.json` は再学習したもの、`coherence.json` は Rust に組み込んだ版です。再学習後の定数を使うには、別の作業ツリーで定数を替え、実行ファイルを作り直してから `--recover` を再実行します。評価時は Rust の原稿と順位を照合し、印字は実際に出力したマスクを読みます。

```sh
X="$PARTSLAB/../regional"
python -m "$m.regional" "$DUMP" "$F" "$X"
cat "$F/part-list.txt" "$X/more.txt" > "$X/join.txt"
"$T/release/collect" "$DUMP" "$X/join.txt" "$X/all.json"
python -m "$m.regional" "$DUMP" "$F" "$X" --revisions
for part in more versions
do
  "$cli" component-atlas --dump "$DUMP" --params "$ENGINE/presets/mincho-v6.json" \
    --names "$X/$part.txt" --out "$X/$part"
done
python -m "$m.regional" "$DUMP" "$F" "$X" --build
python -m "$m.coverage" "$T/release/examples/pair_check"
```

`DUMP` と同じ場所に対応する履歴アーカイブ `dump.tar.gz` と `LICENSE.txt` が必要です。`collect` は既存ファイルを上書きしません。推定を行う32,722件と量子化モデルは以前の辞書からそのまま引き継ぎます。[収録処理](../scripts/inklab/kage_bench/parts_lab/regional.py)・[手動指定の検査](../scripts/inklab/kage_bench/parts_lab/coverage.py)

### 保存版の確認

[ブラウザー用のビルド](https://github.com/sorane-dev/moji/tree/feat/kage-proof/experiments/part-reader#ブラウザー用のビルド)で `wasm32-unknown-unknown` にコンパイルします。バイナリには開発用パスを含めないよう Rust の `--remap-path-prefix` を使います。辞書を読み込む前にブラウザー内で SHA-256 を照合します。

```sh
export RUSTFLAGS="--remap-path-prefix=$ENGINE=. --remap-path-prefix=$HOME/.cargo=/cargo --remap-path-prefix=$HOME/.rustup=/rustup --remap-path-prefix=$HOME=/local"
cargo build --manifest-path "$P/Cargo.toml" --locked --release --target-dir "$T" \
  --target wasm32-unknown-unknown --lib
cp "$T/wasm32-unknown-unknown/release/moji_part_reader.wasm" "$X/reader.wasm"
cargo metadata --manifest-path "$P/Cargo.toml" --locked --format-version 1 \
  --filter-platform wasm32-unknown-unknown > "$F/../reader/meta.json"
python -m "$m.site" "$ENGINE" "$DUMP" --variants --wasm "$X/reader.wasm" --out "$X/read.html"
python -m "$m.test_recover" "$X/read.html"
for group in test extra
do
  python -m "$m.recover_browser" "$X/read.html" "$group" "$X/$group-browser.json" --variants
done
```

`test_recover` は任意の見本で案を変えても Studio に渡す定義が一致し、ひとつ戻せることを検査します。`--browser firefox` と `--browser webkit` も利用できます。`recover_browser` は Chrome のワーカーで集合全体の案の並び、得点、使った分割と原稿を確認します。

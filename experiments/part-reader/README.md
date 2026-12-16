# 二つの部品からKAGE原稿を起こす

一字分の黒い印字から、左右か上下かを推定して画素を分け、既存の部品を二つ選んで再配置する。結果は `99` で始まる編集可能なKAGE原稿。同じ原稿で明朝・ゴシックを試し、筆端を変える実験もできる。ブラウザーでは、塗り分けの修正、部品の手指定、配置の調整、やり直しができる。

[作字台の保存版と実験記録](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-read.md) ・ [エンジンと校正手順](../../docs/terminal-review.md)

## 「嵐」をCLIで読む

Rust 1.98.1 と Python 3.12 で確認。独立した Cargo ワークスペースなので、以下はこのディレクトリで実行する。推論用のGPU、Pythonパッケージ、外部のフォントは不要。

```sh
curl --fail --location https://raw.githubusercontent.com/sorane-dev/moji/feat/ink-lab/presets/ink-lab/read.html -o read.html
python3 extract.py read.html example
cargo test --locked --lib
cargo build --release --locked --bin read
"${CARGO_TARGET_DIR:-target}/release/read" example/parts.gz --png example/arashi.png 嵐 > example/result.json
python3 -c 'import json; print(json.load(open("example/result.json"))["trial"]["kage"])'
```

`extract.py` は保存版をテキストとして読み、部品辞書のハッシュを照合する。新しいディレクトリに辞書、見本の印字1枚、利用条件を置く。HTMLのスクリプトは実行しない。出力例は次の通り。

```text
99:0:0:1:-5:201:152:u5c71-03$99:0:0:3:46:203:202:u98a8-j
```

`--png` は白地に黒の128×128px、文字の全角枠を一杯に取ったPNG。グレースケール、RGB、透過に対応。最後の一文字は**使用を禁止する親字**。入力可能なら指定する。`嵐` なら、`u5d50` とその変種を展開中に見つけた場合にも候補を除く。印字のみで文字の符号が不明なときは、同じ親字の利用を排除した保証は付かない。

`trial.kage` と `proof.root` が原稿、`proof.dependencies` が試し刷りで展開した部品、`proof.paths` が描画見本。`review_only` を付ける。Studioや共有辞書で部品の版が異なると結果が変わる。認識用の部品は32,722件。初版の辞書には依存先を含む39,561定義を収録した。照合用の別形を加えた版には、同じ認識用部品と依存先を含む103,206定義がある。辞書外の新字、三部品以上、囲みや崩し字の一般的な復元精度は測っていない。

## どう原稿を選ぶか

1. `network.rs` と `image.rs` で、配置と各画素の所属を推定する。字の親コードを入力特徴に使わない。
2. `lookup.rs` が分離した墨を正規化し、学習した特徴量と小さな印影で部品を検索する。同じ輪郭を持つ別名も候補に残す。
3. `order.rs` が左右上下の位置で使われる頻度などを用いて、部品とその変種を順番に選ぶ。`src/order.json` は訓練集合から学んだ係数と出典のハッシュ。似た変種の数で票が増えないようにする。
4. Rustの `moji_kage_ai::structure` で最大8×8案を仮組みし、最大8案の枠を詰める。原稿優先では最初の組を優先し、残りは印字で比較。形優先では再描画の点数で選ぶ。点数は正答確率ではない。

`--batch` と `--control` は上の2方式の一括評価。第1引数は1画素1バイトで墨が255の128×128画像を順に連結したファイル、第2引数は使用禁止のUnicodeスカラー値を10進で1行ずつ記したファイル。順序と個数を合わせる。`--short` は並べ替え前の候補を学習用に返す。`--fingerprint` はネットワークの移植を調べる中間結果を出す。`collect` は研究用の部品一覧から依存するKAGE定義を版付きで解決し、未解決なら中止する。

## 部品の境界を調べる

同じ PNG を `--png-control` で読むと形を優先した案を、`--png-spaced` で読むと部品名を変えずに明朝で画間を詰め直した案を、`--png-guarded` で読むとさらにゴシックの接触と枠外の墨に費用を加えた案を出す。いずれも第1案の `trial.kage`、`proof.paths`、`proof.review` を比較できる。

`proof.review` の順は明朝、筆端と囲みを生成した明朝、ゴシック。墨の重なりと隣接は部品別に描いた192pxの試し刷りで確認し、`near` があれば全角200での拡大位置を示す。意図してつながる字もあるので、警告をすべて消すことを目的にしない。枠を200からはみ出して置いた場合も、判定には実際の曲線の端を使う。

### 接したままの案も見る

「排」は同じ手偏と「非」を置いても、手偏の端と左の横画の関係が変わる。`--png-adaptive` は、もとの印字を分割した墨と、明朝で一度組んだ二部品を見て、原稿で接しそうかを推定する。`contact` は元のKAGEを3通りで描いた際に二部品が隣接・重複する割合の推定値。0.5以上なら接触にかける費用を1/8に下げ、もう一度配置する。出力での実測は `proof.review` を見る。この値だけで接続の正誤、美しさ、元の部品名の正しさは決まらない。

```sh
python3 extract.py read.html compare --char 排
reader="${CARGO_TARGET_DIR:-target}/release/read"
for kind in adaptive guarded
do
  "$reader" compare/parts.gz "--png-$kind" compare/u6392.png 排 > "compare/$kind.json"
done
python3 - <<'PY'
import json
for kind in ("adaptive", "guarded"):
    x = json.load(open("compare/" + kind + ".json"))
    print(kind, x["contact"], x["trial"]["kage"])
    print([bool(style["near"]) for style in x["proof"]["review"]])
PY
```

上の結果では `u624c-01` と `u975e-02` をどちらも保った。推定値は約0.807。推定を使った配置は3書体すべてで接し、すき間を優先した配置は3書体すべてで離れた。手偏の横画の端は、原稿にもある接触が望ましいかを確認したい場所だ。

一括処理は `--spaced`、`--guarded`、`--adaptive` を選択できる。`--batch` と同様に、任意の最終引数に明朝・ゴシックの128×128の濃度を交互に連結したファイル名を与えると、JSON Lines とは別に試し刷りも出力する。

```sh
reader="${CARGO_TARGET_DIR:-target}/release/read"
"$reader" example/parts.gz --png-guarded example/arashi.png 嵐 > example/gaps.json
# ink.bin と omit は独自の一括入力。1件ごとに16,384バイトと1行。
"$reader" example/parts.gz --guarded ink.bin omit guarded.bin > guarded.jsonl
"$reader" example/parts.gz --inspect guarded.jsonl > guarded.inspection
# 比較用の正解原稿は2部品のKAGEに限る。推論終了後にだけ別途読む。
"$reader" example/parts.gz --reference "$DUMP" omit > source.inspection
```

`--paper ink.bin omit` で印字の107特徴、`--proposal spaced.jsonl` で配置案の230特徴を記録する。どちらも特徴に親字のコードや部品名を含まない。`--polish adaptive ink.bin spaced.jsonl adaptive.bin` なら同じ配置案を出発点に再検査できる。線形モデルは [contact.json](src/contact.json) に固定した。[学習と検証](https://github.com/sorane-dev/moji/blob/feat/ink-lab/scripts/inklab/kage_bench/parts_lab/air_learn.py) では親字を分け、検査用の書体を学習から外した。

## 「搗」の右側を確認する

```sh
python3 extract.py read.html tsuku --char 搗
"${CARGO_TARGET_DIR:-target}/release/read" tsuku/parts.gz --png tsuku/u6417.png 搗 > tsuku/choice.json
python3 - <<'PY'
import json
with open("tsuku/choice.json") as f:
    x = json.load(f)
print(x["trial"]["kage"], x["inspection"]["check"])
for candidate in x["alternatives"][1]:
    print(candidate["trial"]["kage"])
PY
```

最初の案は `u624c-01` と `u9ce5-02`（手偏と鳥）。重なりは65.8%でも、右側の識別に注意が出る。別案を組み直して、下が「山」の島と、四点を持つ鳥・烏を元の印字で見比べる。検査用の正解を候補の選択に使わない。人が部品を選ぶまで、第一案はそのまま残る。

* `inspection.check` は左右または上下2つのフラグ。両側に注意が出た場合は分割も疑う。`priority` は校正する順序を決めるための数値で、正解率ではない。`--batch` では各行で2つの値の大きい方を優先度として使える。
* [16項目の判定](src/triage.rs)には他の種類との検索得点差、役割ごとの使用数、別案を実際に組んだ後の差などを使う。部品名は同じ部品の枝番をまとめるためにだけ使う。訓練用の親字で学習し、開発用の結果で閾値を決めた。[訓練・比較](https://github.com/sorane-dev/moji/blob/feat/ink-lab/scripts/inklab/kage_bench/parts_lab/triage.py) に条件と対照をまとめた。
* `--png` は注意の出た側について、最初の案と種類が異なる最大2案を再配置し、描画できたものを `alternatives` に入れる。`trial` と `proof` は同じ原稿を指す。`--png-control`、手で分割した結果、修正済みの案は自動の選別対象にしない。
* 字面の端で切れている試案は、画素化の際に必要に応じて24pxの余白を取り、中央の128pxを検査する。識別モデルでは指数関数を倍精度で評価してから単精度に戻す。どちらも同じ原稿をネイティブ版とブラウザー版で選べるようにするための処理。

## ブラウザー用のビルド

```sh
rustup target add wasm32-unknown-unknown
cargo build --locked --release --target wasm32-unknown-unknown --lib
```

成果物は `moji_part_reader.wasm`。`src/web.rs` のバイト列入出力をWeb Workerから呼び出す。WASM自体のインポートは0件。保存版の生成時にはローカルパスを除去し、データ本体を同梱する。辞書の入力形式、訓練、画面、比較系、出典は[研究側のコード](https://github.com/sorane-dev/moji/tree/feat/ink-lab/scripts/inklab/kage_bench/parts_lab)にある。通常のKAGE StudioとCLIの依存関係にこの実験を加えていない。

部品は [GlyphWiki](https://glyphwiki.org/)、印字例は [しっぽり明朝](https://github.com/fontdasu/ShipporiMincho)（SIL OFL 1.1）。保存版の謝辞と抽出時の `NOTICE.txt` を参照。手本のフォント本体は含まない。

## 別案が実際に組めるか

単字の `--png` と同じ手順で、確認を促した側の別案を最大二つ作る。`--choices` は `--batch` の第一案を変えずに `alternatives` を追加する。対照の `--all-choices` は注意の有無にかかわらず両側を調べる。どちらも、一度に片側の部品だけを替え、両方の位置を合わせ直す。

```sh
"$reader" example/parts.gz --all-choices ink.bin omit all.bin > all.jsonl
```

`alternatives` は左と右、または上と下の順。それぞれに、現在の部品と異なる種類を選び、展開・印刷した案を順に収める。`trial.kage` は再配置後の原稿。`review` に標準明朝、試作明朝、ゴシックの確認点を付ける。比較用なので SVG 一式は含めない。

末尾の `all.bin` は省略できる。指定すると、一字ごとに第一案、最初の側の別案二つ、次の側の別案二つの計5組を出力する。各組は明朝、ゴシックの順に128×128画素ずつ、1画素1バイト。空きはゼロで埋める。一字あたり163,840バイト。`--batch` の出力形式とは異なる。部品の種類が合ったか、辞書内で展開できたか、希望した字体に合うかは別々に調べる。

## 複数の分け方を試す

手偏と旁が入り組む「搗」や、点が孤立する「恫」では、一度だけの分割で左右どちらかの画を見失うことがある。`--png-reread` は学習した境界、墨の少ない直線、墨を避けて曲がる境界で区切り、複数の読みから一字の案を作る。`--png` の挙動は従来通り。

```sh
python3 extract.py read.html split --char 恫
reader="${CARGO_TARGET_DIR:-target}/release/read"
"$reader" split/parts.gz --png-reread split/u606b.png 恫 > split/best.json
"$reader" split/parts.gz --png-recover split/u606b.png 恫 > split/menu.json
python3 - <<'PY'
import json
with open("split/menu.json") as f:
    for item in json.load(f)["alternatives"]:
        if item["proof"]:
            print(item["reading"]["methods"], item["proof"]["root"])
PY
```

`--png-recover` は上位3案を軸が異なる場合も含めて試し刷りする。`--png-reread` は一つの編集画面で使えるよう、組み立てられる第一案と同じ軸の候補を残す。左右と上下を混ぜず、両方の部品を推定した後で一字として配置し直す。塗り分け画面では最初の側を読んだときの境界を使う。`recovery` の `entries` と `methods` は各側の由来。`support` は候補間で比較する値で、正答確率ではない。

まとめて検査する場合は次の通り。`--divisions` は読み取り候補を保存し、`--recover` は各候補の根拠と再配置後の一字を記録する。採点用の親字の定義は引かず、`omit` の字は候補と展開時の依存先から外す。

```sh
"$reader" split/parts.gz --divisions ink.bin omit > divisions.jsonl
"$reader" split/parts.gz --recover ink.bin omit recovered.bin > recovered.jsonl
```

`recovered.bin` は省略可。入力ごとに上位3案について明朝・ゴシックの順に128×128の濃度を出力する。失敗した案はゼロで埋める。一字98,304バイト。学習に使ったプログラムと独立の検査結果は[印字から原稿を起こす実験](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-read.md)を参照。

## 人が指定した部品・版を照合する

ブラウザーの「辞書から選ぶ」と `Reader::variants` で使う別形を追加した。従来の対照用辞書と拡張版は `extract.py` が SHA-256 で区別する。照合用の63,664件のうち60,413件は地域形・異体字・枝番、3,251件は参照先に存在する履歴版。分類の32,722候補の得票、役割別の頻度、親字の除外は変えない。

`u5203-g02` はその枝番のみ、`u8a01-01@3` はその版のみを探す。版指定が未収録のときも他の版には読み替えない。元の候補と同じように、参照先に入力文字自身がある場合、部品を展開できない場合は候補から除く。

横長の「亠」のように、推定した墨の寸法をそのまま満たそうとすると定義の枠が大きくなりすぎる場合がある。手で部品名を指定したときだけ、外に近い墨の端を保ちながら枠を調整する。すでに決まった99番の枠や伸縮を一括で上書きする仕組みではない。

次の例は「訒」の元の部品名を人が与えて、実際に組めることを試す。2列目の `0` は左右、`1` は上下。印字からの推定とデータを混ぜない。印字まで通っても、等分した配置が原稿に正確に一致するとは限らない。

```sh
python3 extract.py read.html regional --char 訒
echo '[35346,0,["u8a01-01@3","u5203-g02"]]' | cargo run --locked --quiet --release --example pair_check -- regional/parts.gz
```

[照合範囲の比較とモデルの再現](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-read.md#部品の形と版を選ぶ)

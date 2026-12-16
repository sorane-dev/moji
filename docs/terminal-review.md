# KAGEの試し刷りと外字の校正

原稿の判断と、書体に応じた描画の判断を分ける。ここでは、同じ形を何度も書く縦画・横画であっても、近くの墨や、残すべき白に応じて先端の輪郭を描き分ける。複数の書体を試しても同じ位置に欠陥が残るときは、KAGE原稿の修正を検討する。どちらも既定の出力、原稿、承認記録には反映しない。

[筆端の学習と対照実験](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-finish.md) ・ [外字の比較図と検査結果](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-proof.md) ・ [原資料の取得と利用条件](sources.md)

[完成フォントで一画を選び直す](trial-catalog.md)では、7字11案を明朝3ウェイトとゴシックで組んだ。GJ006562 は下の縦画を1縮める案と1.5縮める案で、12pxの上半分まで違いが出る。比較図と、候補をStudioで開く手順を掲載した。

[印字から部品を推定する作字台](../experiments/part-reader/) では、画像から原稿を新しく起こし、誤読した部品を直せる。以下は元の原稿が手元にある場合の校正手順。

## 最初の1字

RustのCLIだけで試せる。筆端の推論にGPU、Python、対象書体の画像、文字ごとの学習表は不要。`DUMP` は版を固定した GlyphWiki の `dump_newest_only.txt` とする。以下はリポジトリのルートで実行する。

```sh
cargo build --release --locked -p moji-kage-cli --bin moji-kage \
  --features definition-review,terminal-trace
cli="${CARGO_TARGET_DIR:-target}/release/moji-kage"
mkdir -p work/terminal
for pen in original book wide
do
  "$cli" render --dump "$DUMP" --glyph u6c38 --params presets/mincho-v6.json \
    --finish "$pen" --out "work/terminal/永-$pen.svg"
done
```

「永」U+6C38 のはねと左右の払いを比べる。短い横画は「三」U+4E09、曲がった画から出るはねは「力」U+529B が例になる。`render` のほか `build-font` と `quality-audit` も同じ指定を受け取る。

| 指定 | 作用 |
| --- | --- |
| 省略 | `--weight regular --finish original`。従来どおり明朝の標準を描く。 |
| `--weight light`、`regular`、`medium` | 同じKAGE原稿から300・400・500の静的ウェイトを生成。`--response balanced` が既定で、線幅と筆端の変化量を画ごとに調整する。 |
| `--finish book` | 明朝の3ウェイトで鱗・左右の払い・直線や曲線のはねに、新しい曲線を生成。 |
| `--finish wide` | 別の手本の筆使いを、標準だけで比較する。 |
| `--finish-plan PATH` | 原稿・展開結果・描いた輪郭・ウェイトの条件が合う対象だけで筆端を替える。未掲載や変更済みの字は元の描画に戻し、`stale` も数える。太さの選択そのものは維持する。 |

`moji-kage-engine::optical` が線幅を、`finish` が切り口の先を扱う。切り口の幅・向き・近傍25点の空きなどを入力し、角や途中の点、接線を予測して3次ベジェでつなぐ。周囲の画との接触、白の開閉、TTFの2048単位とCFFの1000単位への丸めも調べる。定義の座標、部品や版の指定は変えない。ゴシックの新しい筆端はこのモデルの対象外。

KAGE Studio は `ink-proof` を有効にしたビルドで「筆端の試し刷り」が使える。編集中のKAGEをその場で展開し、補正前後と各箇所を拡大比較できる。通常のSVG保存や申請データには混ぜない。部品未解決・循環・展開深度超過は表示を止める。これは選別前の描画見本で、出荷用の検査結果ではない。

```sh
cargo check -p moji-kage-editor --target wasm32-unknown-unknown --features ink-proof
(cd crates/moji-kage-editor && trunk serve --features ink-proof)
```

### 囲みを一対で描く

`terminal-trace` を有効にすると、`--finish book-frame` は囲みの足だけを、`book-combined` は鱗・払い・はねと囲みの足を同じ原稿で描く。`wide-frame` と `wide-combined` は標準のみ。`book-fixed`、`wide-fixed`、`book-frame-fixed` は学習標本の中央値で形を固定した対照。

GJ006562 で下の囲みに注目。左の縦画だけを短くする案に加え、下の横画から左右の縦画がどのくらい突き出すかを、横画の両端・周辺の白・密度などから**左右一緒に**予測する。片方が狭いときに反対側をどの程度保つかが書体設計の問題になる。編集画面は三つの比較方法（筆端・囲み・両方）と四つの書体条件で確認できる。`--finish-plan` の条件が変わるため、二つの単独の選別結果を合成することはできない。

## 定義生成のあとに行う検査

`moji-kage-ai::endpoint` に、警告の位置に近い単独の画の端を動かす探索を追加した。これは機械学習による字形復元とは区別する。端点以外や共通部品には手を加えない。直線の縦横を保ち、最大12点、0.5刻み、移動距離1.5以内を調べる。次に、直したい場所が改善し、別の箇所を壊さないか検査する。

* **範囲**　公開カタログの生成外字で、既存の原稿が見つかる字は対象から外す。元のレビュー状態を選択の根拠にしない。
* **書体**　明朝3ウェイト、Book 3ウェイト、Wide、ゴシックの8条件。編集時の画、組み立てた輪郭、TTFとCFFの試験用グリフを検査。24pxの内白・重なりも確認する。
* **追加検査**　FreeTypeでヒントを切り、画素数と描画位置を変えて両形式を再描画する。同じ位置に改善が続くか、新たな警告が出ないかを調べる。通過した案だけを別IDの下書きとして扱う。表示上の変化を人が見て承認するまで、原稿はそのままにする。
* **見落とし**　例えば GJ006562 は下に白が開いても、縦画の先が尖って残る。書体特有の違いを許しながら字形を確認する必要がある。ゴシックだけで効く3字は描画側での接続処理も検討したい。

下のコマンドはすべてローカルで動く。`ACGJM` はデジタル庁の参照フォントZIP、`REPERTOIRE` は[文字一覧のPDF](https://www.digital.go.jp/policies/local_governments/character-specification)。`--originals` は省略できる。指定時は `data/sources.json` の両ハッシュを確認し、`pdftotext` で図形名・仮の符号位置・該当ページを照合する。私用符号はこの版の対応付け専用。PDFと参照フォントはHTMLに含めない。

```sh
python -m pip install numpy opencv-python-headless freetype-py fonttools
python scripts/terminal_proof.py definitions work/terminal/one \
  --cli "$cli" --dump "$DUMP" --acgjm "$ACGJM" \
  --originals "$REPERTOIRE" --glyph GJ006562
```

`work/terminal/one/book/proofs.html` を開く。`--glyph` を外すと全件を検査できる。出力には毎回新しいディレクトリを指定する。比較対象が1案もない場合は校正台を作れない。個別に結果だけを調べるときは `review-definitions --help` を参照。`--proofs-dir` のフォントは比較専用で、U+E000 が元原稿、それ以降が候補の並び。公的な文字コードとは関係がない。

```sh
d=work/terminal/one
python scripts/definition_draft.py crates/moji-kage-editor/public/gj-catalog.json \
  "$d/results.json" "$d/grids.json" --glyph GJ006562 --tile 57345 \
  --out "$d/draft.json"
```

この手順は原稿のSHA-256、差分の範囲、検査結果の対応を確認し、別IDでStudioに取り込めるファイルを作る。`proof-` から始まるIDは正式な図形名ではない。既存のレビュー、公開データ、カタログは更新しない。

## 印刷字から部品を読む二つの用途

同じ部品候補を使って、既存の原稿を直す仕事と、原稿がない字を組む仕事を別々に試せる。検索器の学習とデータの作り方は[部品の実験](https://github.com/sorane-dev/moji/tree/feat/ink-lab/scripts/inklab/kage_bench/parts_lab)を参照。`component-atlas` が部品辞書の印影を出力し、`parts_lab` の検索器が左右・上下を判定して、順序のついた部品名と矩形の候補を返す。Rust の `moji_kage_ai::structure` がこれを実際に描き直して絞る。

### 既存の生成外字がある場合

候補 JSONL の各行は `figure` に図形名、`source` に元のKAGE文字列の SHA-256、`drafts` に候補の配列を持つ。候補の `id` は行内で一意、`confidence` は検索用のスコア、`parts` は `name` と `rect`（左・上・右・下）の配列。`confidence` は承認の確率を表さない。

`--spacing` を指定すると、展開した私用コピーの結合した角や縦横線を保ったまま画間を調整する。`--graft-count` を指定すると、近くの一画、あるいは部品単位の変更も試す。子部品は書き換えない。`--frame-checks` は単独の囲み2条件と筆端との併用4条件を追加し、14条件を試す。

```sh
q=work/terminal/repair
mkdir -p "$q"
"$cli" review-definitions --dump "$DUMP" --acgjm "$ACGJM" \
  --ai-catalog crates/moji-kage-editor/public/gj-catalog.json \
  --mincho-params presets/mincho-v6.json --gothic-params presets/gothic-v4.json \
  --component-proposals "$QUERIES" --fit-count 8 --print-count 2 \
  --spacing 0.18 --graft-count 32 --frame-checks \
  --proofs-dir "$q/fonts" --out "$q/review.json"
python scripts/check_definition_prints.py "$q/review.json" "$q/fonts" \
  "$ACGJM" "$q/free.json" --extra --finalists
python scripts/definition_draft.py crates/moji-kage-editor/public/gj-catalog.json \
  "$q/review.json" "$q/free.json"
```

最後のコマンドは候補を表示する。`--glyph`、`--tile`、`--out` を加えると一画限定の下書きを保存できる。証拠となった画と原稿行の対応、カタログのハッシュ、検査した候補のハッシュを再照合する。たとえば GJ006632 の小さな「口」の横画に、長さと始終筆の役割を移す案がある。GJ007393 で下の「取」に当たる10行を替える案は、印刷の検査を通ってもこの出力に含めない。

### 既存の原稿を見せない場合

`parts_lab.compositor` の出力先を `SOURCE` とする。`--png` で正方形に収めた白地の黒字1字を指定することもできる。`ink.bin` は一辺128画素、白が0、黒が255の印影を順に連結したもの。JSONL の各行は `ink` にこの1枚の SHA-256、`drafts` に候補を持つ。任意の `omit` は除外するUnicodeスカラー値。直接参照、位置変種、版指定、別の部品を介した参照のいずれからも対象の `uXXXX` を展開できないようにする。評価時に検索器でも対象を候補から除く。

```sh
"$cli" compose-ink --dump "$DUMP" \
  --mincho-params presets/mincho-v6.json --gothic-params presets/gothic-v4.json \
  --queries "$SOURCE/net-blend.jsonl" --masks "$SOURCE/ink.bin" \
  --out "$SOURCE/net-blend"
```

`drafts.jsonl` に選んだ2行の `root` と解決した子部品 `dependencies`、次点、2書体の輪郭を返す。`prints.bin` は各行の明朝・ゴシックの順。候補がない行では原稿は `null`、2枚は白紙。選別には明朝しか使わない。ゴシックも同じ原稿から出せることを確認し、部品や字種の取り違えがないか目視する。読み取りは左右・上下の二部品に限定される。

## フォントとしての検査

[ウェイト #62](https://github.com/sorane-dev/moji/issues/62) に対応する試作。出力には [部品解決 #67](https://github.com/sorane-dev/moji/pull/67) と [CFF #68](https://github.com/sorane-dev/moji/pull/68) を含む本流の処理を使う。書体名はウェイトごとの旧式ファミリー名、共通の組版用ファミリー名とサブファミリー名、`OS/2.usWeightClass` を検査する。[小サイズのヒント #65](https://github.com/sorane-dev/moji/issues/65) には[本流の実装 #69](https://github.com/sorane-dev/moji/pull/69)がある。TTFの既定はヒントなしで、`--tt-hinting stem-grid` を選べる。[#70](https://github.com/sorane-dev/moji/pull/70) のCFF出力は `--cff-hinting auto` が既定になった。`terminal_proof.py` では輪郭を調べるため明示的に `--cff-hinting none` を使う。ここでの輪郭検査とヒント命令の効き目は別に測る。

`IPAMJ` は `ipamjm00601.zip`。全巻を複数回生成するため数時間かかる。再現用のフル実行は、数GB以上の空きがある場所を指定する。各段階のコマンドは標準出力から確認できる。

```sh
python scripts/terminal_proof.py family work/terminal/family \
  --cli "$cli" --dump "$DUMP" --acgjm "$ACGJM" --ipamj "$IPAMJ"
```

1. `next` に未選別の各条件を描き、`--by-glyph` の判定と、`--proof-mj`、`--proof-gj` で完成したTTF・CFFを読み直した判定を別に残す。参照フォントのGIDを流用せず、符号と異体字セレクタを対応付ける。
2. `check_finish_prints.py` が生成外字を3通りのFreeType描画で比較する。`finish_plan.py` は同じ位置の内白・点・接合部、24pxの白、4サイズの重なり、IVSの混同や消失を調べ、悪化したものを戻す。異体字の組は同じ処理にそろえる。`proof` は微小な重なりの低下を許し、`exact` は標準で4サイズのどれかが少しでも下がれば戻す。
3. 計画で再生成し、元の結果と候補の該当行のどちらかに一致することを全件で確認する。欠落・入力変更・予期しないIVSの変化はエラーとする。
4. `check_weight_order.py` は3ウェイトのマッピング、送り、ファミリー名と各グリフの墨量を24・192・512pxで比較する。選別後に太さが逆転した場合は `hold_family.py` で原稿に対応付け、3ウェイトと関連する異体字をまとめて戻して `family` に再生成する。墨量の順序だけで線の美しさや可読性を保証することはできない。

`plans` のJSONは検査に使った書体と原稿に対する判断記録で、汎用的な良否の学習ラベルではない。字形や設定を変更したら再検査する。`trace-mincho` は指定したMJ原稿で、筆端の学習に使った評価コードと実際に描いた輪郭を照合する研究用のコマンド。

### 「量」の鱗を残して、囲みの足だけを替える

同じ字の鱗と囲みを一緒に描き替えると、一方の改善が他方の警告で失われることがある。[「量」の図](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-frame.md#量の足と鱗を別々に判断する)では、同じ原稿から作った4案を比べられる。

`terminal-trace` を有効にして次を実行する。新しい出力先を指定する。全巻の書き出しと読み直しを繰り返すので、数十GBの空きと数時間以上を見込む。

```sh
python scripts/terminal_proof.py family work/terminal/press \
  --cli "$cli" --dump "$DUMP" --acgjm "$ACGJM" --ipamj "$IPAMJ" \
  --panel common --panel press
```

* `--panel subset` が最初の比較。筆端だけ、足だけ、両方の3案を別々に生成、検査し、各案の承認記録を作る。IVSでつながる全原稿に許可がある案から、完成フォントで領域の警告が消える字が多い案、次に接続の警告が減る案を選ぶ。同点なら両方、足だけ、筆端だけの順で、通る案がなければ元の描画に戻る。複数の案から画を切り貼りしない。
* `--panel common` は同じ組に属する全ウェイトで同じ種類の仕上げを選ぶ対照。`subset` はウェイトごとに選ぶ。いずれも個々の出力と、IVSの組み合わせの双方が、該当する単独案か元の描画と一致することを検査する。Light・Regular・Medium の順序は書き出したフォントで再検査する。
* `--panel press` には `subset` を含む。GJ は有効な全字、MJ は選別を通った全字について、TTFとCFFを256、384、512 px/emで読み直す。位置も順に0、1/4、1/2画素ずらす。各格子で元の描画と比べ、増えた警告が1件でもあれば、その原稿とIVSでつながる原稿を全ウェイトで保留する。通った案だけを使って全巻を生成し直し、同じ検査を再度行う。`plans/press/verified.json` は両回の検査と照合を終えたときにのみ書く。

`--finish-plan` の `format: 2` では、`allow` のうち `subset` にも載せた原稿に限り、依頼した仕上げの一部を外せる。例えば `BookCombined` の指定を `BookFrame` か `Book` に狭める。字形、太さ、書体、生成結果のハッシュが合わない案は使わない。`press` の保留は削除だけを許し、新たな許可は出さない。画素格子の間にある破綻、小さい文字のヒント処理、人がどの案を好むかは、この検査だけでは判定できない。

## 囲みの中の横画だけを扱う

`--features terminal-trace` で使える `--finish book-bar` は、明朝の囲みの中で右の縦画につないでいない横画に限り、**鱗を置く位置まで**描き分ける。原稿、部品、他の画の筆端は変更しない。`--finish book-bar-fixed` は同じ箇所にウェイト別の一定の寸法を当てる対照。どちらも試し刷り用で、既定の描画には組み込んでいない。

[単字を試す](../experiments/open-bar/README.md) ・ [判定と推論](../crates/moji-kage-engine/src/finish/crossbar.rs) ・ [出力を拡大して比べる](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-serif.md)

1. `rooms` は横画の始端・終端と上下左右の画のつながりを確認する。横画の末端が `2` の「日」は対象外。内側に他の画が入る場合も避ける。
2. `Stop::propose` はウェイトを反映した実際の輪郭から寸法を読み、右壁までの残り、鱗の幅、高さ、角や曲線を推定する。Noto Serif CJK JP の3ウェイトから学んだ小さなモデルを同梱した。左側の接合を残し、鱗の周りを通れる円の直径が広がる案だけを試す。
3. `bar_survey` で候補を集め、`quality-audit` と完成フォントで照合する。`bar_masks` で白の個数の変化を追う。上下の白が通じると個数は一つ減る。もとの白が全部残り、当該画の上下だけが合流した場合に限って、個数の警告を選別の例外とする。検査記録には残す。
4. 3ウェイトと TTF・CFF のいずれでも開く必要があり、いずれでも十分に開くことを条件とする。小サイズでの異体字の差、追加警告、他の内白も確認する。選んだ3原稿に限って `--finish-plan` を渡し、両形式のヒントあり・なしで全グリフを照合した。

`jmj-047991` の右の囲みでは、Regular の TTF で通れる円の直径が全角1,000あたり 0.49 → 18.07 になった。中央値でも 16.11 まで開く。`jmj-013152` は元から 13.18 あり、学習案では 46.39 まで広がるため元のままにした。`Changed` は局所的に通路が広がったという意味で、字形として承認したという意味は持たない。

全巻の再現手順と計測の限界は[実験記録](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-serif.md#追試の手順)を参照。KAGE 定義を直した場合、太さ、プリセット、部品の版を変更した場合は、いずれも候補の発見からやり直す。

## 検証環境と参照データ

試験時は Rust 1.98.1、Python 3.12、NumPy 2.5.3、OpenCV 5.1.0.95、fontTools 4.69.1、freetype-py 2.5.1 と FreeType 2.14.2 を使用。Pythonパッケージの同梱ライブラリでバージョンが変わり得る。`python -c 'import freetype as f; print(f.version())'` で確認する。参照画像や原本フォントは再配布しない。

| 入力 | SHA-256 |
| --- | --- |
| GlyphWiki dump | `a19d114f52c42d519487fbbefa981dba5570bba35f2fb55c4f3bbc167b1fc759` |
| IPAmj | `35494e0f2896f38b3f7369a8421a895cea6440a42c0a66ac95eab47d6ed25b68` |
| acgjm ZIP | `b016e08a994158adfe5a89cd7a3e893986fb10e24b1239a0e971ceaf74583ee2` |
| GJ-2026-12-15.1 | `9043f3577dce5c60dcf59a6d8744b430b7bc69610ed770d12c539c4cd89c7d97` |

モデルは[学習実験の記録・出典](https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-finish.md)に従う。学習の手本は Noto Serif JP と BIZ UD明朝（SIL OFL 1.1）。画の対応付けには KanjiVG（Ulrich Apel ほか、CC BY-SA 3.0）を利用した。原稿と参照資料の条件は[出典一覧](sources.md)と各提供元の案内を確認する。

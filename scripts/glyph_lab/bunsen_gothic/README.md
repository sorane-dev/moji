# 文選ゴシックの品質検査

[文選ゴシック v0.23.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.23.0) の[前版との比較と注意点](QUALITY.md)に測定値を、[配布と再構築](RELEASE.md)に編集用データからの再作成方法と正式版の検査手順をまとめた。

## 配布ファイルからの回帰検査

`regressions.tsv` は v0.20.0 で、予測から TrueType への変換中に 256px 換算で面積 20px² 以上の輪郭を落としたことを再現できた 465 字。GID、MJ のグリフ名、最終フォントでの入力列を固定した。内訳は外周 420 字、白抜き 47 字、うち両方 2 字。学習用データに加えない。

リポジトリのルートで実行する。フォントの準備は実物の検査にのみ必要。

```bash
python -m pip install -r scripts/glyph_lab/requirements-replay.txt
python -m unittest discover -s scripts/glyph_lab/bunsen_gothic
python scripts/glyph_lab/bunsen_gothic/audit_gothic.py \
  work/BunsenGothic-v0.22.0/BunsenGothic-VF.otc \
  --report work/gothic-audit.json --report-only
```

IPAmj 明朝は展開した配布ディレクトリの `MJ/Original/ipamjm00601.zip` から読む。別の場所では `--ipamj path/to/ipamjm.ttf` を指定できる。通常は要確認字があれば終了コード 1 となる。`--report-only` は旧版の計測用で、入力不備や GID 順の不一致はエラーになる。

HarfBuzz で MJ 面の入力列と GID を照合し、FreeType で太さ 400 を 256px、ヒンティングなしで再描画する。黒い 8 連結成分のうち 20px 以上、白い 4 連結成分のうち外部につながらず 25px 以上のものを検査する。対応する成分と重なる面積が元の 19% 未満の黒、18% 未満の白を警告する。別のグリフが出るケースと空の字形も検知する。

v0.22.0 の配布版は 465 字中 417 字で原字と構造の差があり、入力列の不一致は 0 件。原字との書風の違いでも警告は出る。数が減っても全字の正しさは保証されない。輪郭化の段階では同じ予測に対する再描画の一致度と、両方向の成分の欠落を別途検査する。

## 教師ペアと再学習

リポジトリのルートで、既存の `classify_ipamj.py` の出力と原字、基礎モデル、部首表、基礎モデルの訓練用マニフェストを指定する。出力先には新しいディレクトリを使う。実行に必要なモデルや教師フォント、生成したマスクはコミットしない。

```bash
lab=scripts/glyph_lab/bunsen_gothic
run=work/gothic-adapter
src=work/issue-133
cargo build --release -p moji-kage-ai-cli --example glyph_transfer
python "$lab/gothic_data.py" --out "$run/data" \
  --radicals "$src/inverse/radicals.tsv" \
  --base-manifest "$src/lab2/train/manifest.json" \
  --noto "$src/switch/libre/pan/sources/serif/NotoSerifCJKjp-VF.otf" \
         "$src/switch/pan/sources/sans/NotoSansCJKjp-VF.otf"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/ipa"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/noto" --noto --epochs 2
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/transfer" \
  --initial "$run/noto/epoch-002.bpk"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/focus" \
  --initial "$run/transfer/epoch-004.bpk" --epochs 2 --lr 0.00021 --boost 1.5
```

- IPAex明朝→IPAexゴシックと Noto Serif CJK JP→Noto Sans CJK JP を別々に生成する。Noto は日本語面の太さ400、共通のベースライン226pxで描く。Noto を使わない場合はデータ作成時の `--noto` を外す。CPU では `--device flex`。従来の1,024字での再現用スクリプトは `train_ipaex_adapter.py`。
- 部首番号を10で割った余りが1なら検証用、0なら最終評価用。他の部首から学習する。既存の1,024字と基礎モデルの訓練記録に現れる文字は互換正規化も含め評価側から除いた。Noto の追加教師は Tier 2 の単一符号位置に限り、Tier 1 や回帰対象に対応する文字は採らない。各画像の完全一致も照合する。
- 再現時の IPAex は学習7,777、検証539、評価1,506字。Noto は学習7,777、検証512、評価512字。検証用で方式を選び、最終評価は選定後に行う。画像の形状・ダイジェスト・部首区分を学習前に再検査する。
- 基礎モデルからの追加学習は256px、バッチ16、4エポック、初期学習率0.0005。縮小画像と局所の極値にも損失をかける。`--boost` は教師の細い画と狭い空白の画素に追加の重みを与える比較条件。重みを変えた実験間では訓練損失の数字を直接比較しない。

狭い囲みだけの追加実験では `--enclosed --boost 1.5` を指定する。教師の白い4連結成分の面積が25〜300px²なら重みを最大とし、1,000px²まで線形に下げる。幅6pxの外側の画にも重みを付ける。IPAexの学習7,777字で3,189字、Notoの学習7,777字で3,133字が該当した。元のペアと訓練・検証の区分は変わらない。例として、後述の `matched` から3エポック追加するには次のように実行する。

```bash
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/open" \
  --initial "$run/matched/epoch-004.bpk" --epochs 3 --lr 0.00017 --enclosed --boost 1.5
```

角の丸まりに対する追加実験では `--corners --boost 1.5` を指定する。256pxのゴシック教師上の各頂点で四方に6×6pxの窓を取り、黒か白が一つの象限だけに偏るほど強く学習する。直線の途上はほぼ無反応になり、画端と交点の内角・外角を同時に扱える。`--separators`、`--enclosed`とは同時に使わない。

```bash
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/corner" \
  --initial "$run/matched/epoch-004.bpk" --epochs 3 --lr 0.00018 --corners --boost 1.5
```

### 元の全分割から独立した追加評価

`gothic_holdout.py` で、同じ原字と教師ファイルから未使用のNoto評価文字を追加できる。元のマニフェストと6分割は変更しない。パラメータ選定を終えてから、確定した校正版を測るために使う。

```bash
python "$lab/gothic_holdout.py" --data "$run/data" --out "$run/reserve" \
  --radicals "$src/inverse/radicals.tsv" --base-manifest "$src/lab2/train/manifest.json" \
  --noto "$src/switch/libre/pan/sources/serif/NotoSerifCJKjp-VF.otf" \
         "$src/switch/pan/sources/sans/NotoSansCJKjp-VF.otf" --count 1536
```

- 元の6分割すべてのGID、互換正規化した文字、IPAmj・明朝・ゴシックの各画像のハッシュを記録して除外する。既存の選別条件も適用し、評価部首の残りから抽出する。新しい `manifest.json` の `excluded_manifest` に除外元のハッシュを残す。
- `--data "$run/reserve" --split noto-test` を評価に渡す。元の512字と別に集計する。追加評価も同じ部首群からの抽出なので、新たな部首への汎化は示さない。追加データに学習用・検証用の分割は含まれない。

## かな

`gothic_kana.py` は同音の大小・清濁・ひらがな・カタカナをまとめて分割する。今回の標準かな176字では学習139字、検証18字、評価19字となる。IPAmjの字形にIPAexゴシックを対にし、同じアフィン変換で1,024組に増やす。はみ出す変換は採らない。オプションの `--noto SERIF SANS` は訓練の4組に1組を同音の Noto のペアに替える。かな用の重みは漢字用と別々に評価する。

```bash
python "$lab/gothic_kana.py" --out "$run/kana-data"
python "$lab/gothic_train.py" --device wgpu --data "$run/kana-data" \
  --initial "$run/transfer/epoch-004.bpk" --out "$run/kana" --lr 0.00032
```

## 輪郭とキャッシュ

輪郭検査には C++20 コンパイラが必要。Linux では `c++`、または環境変数 `CXX` の実行ファイルで、`compact_health.h` を使う検査を一時ディレクトリにビルドする。検査に失敗したときの無条件のポリゴン代替は行わない。

- `build_full_gothic.py infer` と `build_v2_gothic.py`、`rescue_zero_fallback.py` には同じ `--ckpt` と `--device` を指定する。モデル・原字・実行ファイル・描画条件・GID列の一致を確認する。変位推論では点列・フラグ・メトリクスを含む入力TTFと、字ごとの点数も照合する。旧キャッシュは再推論が必要。ビルド時は不足・不整合で停止し、対象外の古いチャンクを読み込まない。
- 面積12px²以上の輪郭を近似できなければ、外周も内周も字全体を取り直す。判定用マスクを固定して、二値化のしきい値と近似許容誤差を変える。整数化後に交差・接触・面積ゼロの輪郭を検査し、一時TTFをFreeTypeで読み直す。予測との黒量比0.90〜1.065、IoU 0.84以上、双方向の画と囲みの保持、さらに原字との構造検査をすべて満たす案だけを受け入れる。
- `fit_retries.json` と `rescue_report.json` に再試行、失敗理由、採用パラメータを記録する。救済時は端切れを余白付きで再推論する。しきい値や鮮鋭化で解決しない場合、原字から失われた成分の位置だけを補正した予測を候補に加える。補正前後の二値マスクのIoUが0.93未満なら棄却する。元の予測への忠実度と区別するため、補正を使った字には `guided` と補正前後のIoUを残す。未解決字があればOTCの出力前に停止する。
- 縦組みでは元の縦原点から新しい輪郭の上端を引いて上余白を再計算する。IPAexの縦用字形にはそのメトリクスを使う。

## 保存後の字形でモデルを選ぶ

`gothic_bench.py` は検証用の明朝画像から予測し、輪郭化・整数化・TTF への保存を経た字形を 16・32・64・256px で再描画する。Gothic の教師画像を輪郭の選択には渡さない。棄却された字は空の字形として分母に残す。比較する 2 件の入力、教師、文字の順、部首、FreeType の版が一致しない場合は停止する。

```bash
python "$lab/gothic_bench.py" --data "$run/data" --split valid --device wgpu \
  --model work/bunsen-gothic-proto/ipaex_train_1k/ckpt/epoch-004.bpk \
  --out "$run/valid/old.json"
python "$lab/gothic_bench.py" --data "$run/data" --split valid --device wgpu \
  --model "$run/transfer/epoch-004.bpk" --baseline "$run/valid/old.json" \
  --out "$run/valid/transfer.json" --require-improvement
```

`--model` を複数指定すると予測の平均を使う。`--unfiltered` で平滑化と、欠画が疑われる箇所への原字からの補正を無効にできる。かなは `--data "$run/kana-data"`、Noto は `--split noto-valid --noto SERIF SANS` を指定する。最終評価は選定後に `test` または `noto-test` に切り替え、比較対象も同じ集合で取り直す。

`--require-improvement` は以下のいずれかで終了コード 1 を返す。

- 棄却字がある。教師と比べた画・囲みの欠落字数、囲みの結合字数、原字の画から 6px を超えて離れた未対応領域が 128px² 以上ある字数のいずれかが増える。
- いずれかのサイズで平均 IoU が下がる。あるいは 256px の差の 95% 区間の下端が 0 以下になる。部首（かなは同音群）単位で復元抽出し、対応する字の差の平均を 20,000 回計算する。

## 可変ウェイト

輪郭の最も大きな環の向きをもとに、学習時の前後の方向と特徴量を揃える。原字の点順や穴の向きは維持する。近接する点と同じ軸に揃った点の移動を平滑化し、Light と Bold を別々に検査する。途中で接触する辺は近傍を一緒に動かす。IUP 圧縮は復元後に再度検査し、不合格なら許容誤差を下げるか全点の移動量を格納する。`optimize_vf.py` での再圧縮は既に疎なタプルを維持し、全点が厳密に復元される場合に限る。

生成時の 32 分割の検査は最終確認を兼ねない。完成した OTC には別途 `compact_audit.cc` で 300〜700 の整数ウェイト全域を検査し、太さによる画抜け・白抜きの消失も実描画で確認する。

## 2面版の Regular を再生成する

検証用ディレクトリには抽出した v0.22.0 の2面版と、上記の `data`、`transfer`、`kana` を用意する。IPAex のみの対照は、Noto の2エポックに相当する事前学習も IPAex に置き換え、同じ学習率スケジュールで実行する。下記は Bash 用。輪郭の和集合に `skia-pathops` が必要になる。

```bash
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/preipa" --epochs 2
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --out "$run/matched" \
  --initial "$run/preipa/epoch-002.bpk"
base=work/BunsenGothic-v0.22.0/BunsenGothic-VF.otc
candidate="$run/primary"
rebuild=(--out "$candidate" --device wgpu --model "$run/matched/epoch-004.bpk"
         --kana "$run/kana/epoch-004.bpk" --rescue "$run/transfer/epoch-004.bpk")
python "$lab/rebuild_gothic.py" infer "${rebuild[@]}"
python "$lab/rebuild_gothic.py" fit "${rebuild[@]}"
python "$lab/rebuild_gothic.py" regular "${rebuild[@]}" --base "$base"
```

- IPAmj の分類と GID 順を照合し、既存の縦書き専用字形を保持する。未符号化の字形も含む 49,574 字のうち、同名の `aj` で明朝同士が IoU 0.98 以上の211字は IPAexゴシックを直接使い、ヒントを取り除いた再描画が教師に完全一致することを確認する。
- 変体仮名とその異体字479字には専用モデルを使う。濁点と半濁点は原字から位置を検出し、IPAexの記号を本体と分けて組み直す。判別できない組や本体と接触する案は採用しない。
- ラテン・ギリシャ・キリルの不足字形や記号99字には、基底文字、補助記号、直線を使った合成を優先する。負の座標にある記号も確認するため、再読込時に256pxの仮想ボディに上下左右96pxの余白を加えて照合する。横の送りは IPAmj に合わせる。明朝とゴシックのデザイン差があるため、この群と直接利用した211字については、原字との比較を別に報告する。
- 残りの候補は、元画像の画と囲み、囲み同士の結合、離れた画、採用マスクに対する再描画誤差、曲線同士の接触を検査する。`--rescue` は主モデルで不合格の文字だけに適用し、同じ条件を再度課す。複数指定した場合は指定順に試す。試した内容は `regular-report.json` に、未解決の GID は `rejected.json` に出す。未解決なら `fit` は終了コード1となり、`regular` は保存しない。
- 既存の IPAex 原字に重なる輪郭がある場合、和集合を取り、同一点で接する頂点は必要に応じて1ユニット動かす。元字との16・32・64・256・512pxでの IoU がすべて0.9987以上、かつ256pxで0.9998以上の場合に限る。`overlap-report.json` が字ごとの記録。
- `Regular.ttf` は点の再推定のための中間ファイル。古い可変テーブルを持ち越さない。完成したコレクションも `python "$lab/rebuild_gothic.py" verify "${rebuild[@]}" --base path/to/candidate.otc` で再検査できる。生成物と教師は配布用のリポジトリには含めない。

かなの追加検証では、`gothic_kana.py --fold 0` から `--fold 4` までをそれぞれ別のディレクトリで実行する。元の最終評価19字を全回で除き、残る157字が同音群ごとに一度だけ検証に回る。各回で同じ `transfer` から4エポックずつ学習し、`valid` の各字の予測を連結する。5回の平均値を単純平均すると字数の違いを反映できない。

## 2面版の仕上げと判定

`Regular.ttf` を作成した作業ディレクトリをそのまま使う。前節の Bash 変数を引き継ぐ。C++20、OpenMP、pkg-config、FreeType の開発ファイルが必要。検査バイナリの省略時は一時ディレクトリでコンパイルする。並べ替え、再最適化や変位の追加変更をした場合は、新しいファイルで検査をやり直す。

```bash
cargo build --release -p moji-kage-ai-cli --example glyph_motion
python "$lab/gothic_variable.py" infer --out "$candidate" --device wgpu
python "$lab/gothic_variable.py" build --out "$candidate" --base "$base" --device wgpu
raw="$candidate/axis.otc"
python "$lab/gothic_sweep.py" "$raw" --out "$candidate/initial" --report-only

# 最初の検査で要修正となった面だけを指定する。中間ファイルのGID 0は自動で変更しない。
for i in 0 1; do
  python "$lab/gothic_repair.py" "$raw" --audit "$candidate/initial" --index "$i" \
    --out "$candidate/patch-$i"
done
font="$candidate/BunsenGothic-QA-VF.otc"
python "$lab/gothic_collection.py" "$raw" --out "$font" \
  --mj "$candidate/patch-0" --gj "$candidate/patch-1"
python "$lab/gothic_sweep.py" "$font" --out "$candidate/checked"
python "$lab/gothic_gate.py" "$font" --base "$base" --sweep "$candidate/checked" \
  --report "$candidate/gate.json"
python "$lab/rebuild_gothic.py" verify "${rebuild[@]}" --base "$font"
BUNSEN_ENH_GOTHIC="$font" python -m unittest \
  scripts.glyph_lab.test_bunsen_enhance.TestGothicEnhancements -v
python "$lab/gothic_screen.py" "$font" --base "$base" --out "$candidate/screen"
```

- 推論対象は空白以外のMJ面全字。変位キャッシュは通常輪郭、モデル、バイナリ、設定、GIDと点数を照合する。初期のGJ面は指定した `--base` のものを保つ。GJ面を先に検査した場合、`gothic_collection.py --gj-source "$base"` で元の輪郭、変位、メトリクスが一致するかを確認して修正を適用できる。
- `gothic_sweep.py` は2面を全数検査する。`--mode axis` で太さ300〜700の全整数を16,384pxの座標系で検査し、通常時の交差、途中の新しい接触・交差、輪郭の向きの変化、面積の逆転を記録する。`--mode raster` で300・400・500・600・700を256px、余白64pxで描き、同一フォントの400と比べた画・囲みの欠落、囲み同士の結合、動かない字、黒量の0.1%超の逆転を検査する。両モードの出力先を揃える。GJ面の固定された `.notdef` は集計に残して判定から除く。
- 修正は問題のあった文字だけを抜き出して行う。短い折り返しがある場合は元の点位置でIUPを展開し、曲線の接続点と近い制御点を連動させる。16〜512pxで修正前とのIoUが0.9995以上、かつ256pxで0.9998以上を要求する。ウェイトで消える画や囲みは近くの変位だけを弱める。細長い微小な環は、向きの変化が起きた字に限り、3点以下、長辺10・短辺2フォント単位以内、外接枠に影響しない場合にだけ除去する。再保存後に再検査し、10回で解決できない字は `unresolved.json` に記録して停止する。
- `gothic_gate.py` は検査したファイルのSHA-256、両面の全GID、検査表の整合性を照合する。取り違え、空白の増減、文字選択・レイアウトテーブルの変更、縦横の送りや生成字の縦原点のずれ、短い折り返し、回帰対象465字の警告、容量128,000,000バイト超過を不合格にする。元のHVARで太さにより送りが変わる字は、該当GIDの集合と6ウェイトでの送りを対照と比較する。`--report-only` で途中経過を確認できる。
- `gothic_screen.py` はIPAmjの原字を共通の基準として、一般用モデルの対象のうち名前が `mj` で始まる字の囲みを数える。原字は256px、比較する字は16・32・64px。実際のベースラインと余白を揃え、原字の囲みの各画素中心がどの白領域に入るかを測る。`screen.json` に領域数と字数を別々に、`screen.tsv` に字ごとの件数を出す。書風の差と小サイズの二値化の影響を含むため、構造検査の合否と区別して校正に用いる。
- 完成物は公開済みのファミリーを上書きしない「文選ゴシック QA」として保存される。配布パッケージやタグは作成しない。

## 校正用の分割ファイル

公開先とは別のディレクトリで生成する。フォントを変更せずにインデックスだけを確認するときは `--only index` を付ける。WOFF2 圧縮には Brotli が必要。

```bash
python "$lab/build_compare_subsets.py" --gothic "$font" \
  --mincho work/BunsenMincho-v0.14.0/BunsenMincho-VF.otc \
  --site-out "$candidate/compare" --woff2-out "$candidate/compare/woff2"
```

比較用の表示文字列は、実際に HarfBuzz が目的の GID を返す入力から選ぶ。既定字形の切替により従来の入力では別の字が出る場合に異体字セレクタを付ける。両書体のMJ面で共通の符号位置とIVSの対応、全体の字数を確認する。内部名が失われた明朝でも、未符号化の113字を元のGIDで指定する。比較用の私用符号を追加するのは分割ファイルの中だけ。

分割後のGIDは書体によって異なる。保存したWOFF2を再度開き、分割前後の対応表を用いてMJ・GJの全行と `jp90` の切替をそれぞれ検証する。入力・生成コード・対象字・ライブラリの版・出力のハッシュが合う分割だけを再利用する。インデックスとフォントは同じ回のものを組み合わせる。

## 本文サイズの局所補正

`gothic_screen.py` の結果から該当するMJ字形を選ぶ。直前の合格版を別ファイルで保管し、次の処理に渡す。前述の変数のうち `font` がその合格版、`candidate` は対応する通常字形の予測と輪郭を保存した作業ディレクトリ。補正を終えたOTCについても全ウェイトと通常字形の再検査を行う。

```bash
python "$lab/gothic_optical.py" "$font" --regular "$candidate" \
  --screen "$candidate/screen" --out "$candidate/openings"
python "$lab/gothic_collection.py" "$font" --mj "$candidate/openings" \
  --out "$candidate/openings.otc"
python "$lab/gothic_screen.py" "$candidate/openings.otc" --base "$base" \
  --out "$candidate/screen-2"
python "$lab/gothic_optical.py" "$candidate/openings.otc" --regular "$candidate" \
  --screen "$candidate/screen-2" --divide --out "$candidate/dividers"
python "$lab/gothic_collection.py" "$candidate/openings.otc" --mj "$candidate/dividers" \
  --out "$candidate/dividers.otc"
```

- 32・64pxで消えた囲みは原字と照合し、内部の白い領域だけを広げる案と、細字・太字で近くの点の動きだけを弱める案を比較する。IPAexの学習ペアで小さい囲みの面積比の中央値が約0.8だったため、白い領域を調整する基準を0.82とした。すべての囲みに同じ倍率を掛けない。
- `--divide` は16pxで複数の囲みが1つになる字用。白い領域が十分ある場合に囲みの間の画を太らせる。左右の輪郭を狭める操作には上限を設ける。
- 通常字形が元の予測マスクと原字の検査を引き続き通ること、300・400・700の各字形のIoUが処理前と比べ0.95以上で、黒量比が0.96〜1.03であることを要求する。16・32・64pxで消失・結合が1件でも増えた案は採らない。20・24・28・36・40・48・56・72pxと、6サイズで左右に21/64pxずらした表示も比較する。
- 合格候補は再度可変フォントにして検査する。新規接触や消失を起こした補正はその字だけ棄却する。`review.json` は採用候補と最後の検査で落ちたGID、`edits.json` は適用するGIDとファイルのハッシュ。採用可能な字がない場合、ファイルを変更せずに終了する。検査対象の指定に `--limit` を使った場合は部分試験となる。

### 複数の補正を同じ出発点で比較する

囲みの多い字では `--individual` により、複数の太さ・サイズで消えやすいものから一つずつ補正できる。改善している囲みを別の囲みと交換しないよう、途中の候補でも直前まで区別できた領域を失わないことを確認する。直前の例の `openings.otc` から、`--divide` と `--individual` を独立に実行する。

```bash
python "$lab/gothic_optical.py" "$candidate/openings.otc" --regular "$candidate" \
  --screen "$candidate/screen-2" --individual --out "$candidate/individual"
python "$lab/gothic_stability.py" "$font" \
  --stage "$font" "$candidate/openings" \
  --stage "$candidate/openings.otc" "$candidate/dividers" \
  --stage "$candidate/openings.otc" "$candidate/individual" \
  --out "$candidate/accepted"
final="$candidate/final.otc"
python "$lab/gothic_collection.py" "$font" --mj "$candidate/accepted" --out "$final"
python "$lab/gothic_sweep.py" "$final" --out "$candidate/final-checks"
python "$lab/gothic_gate.py" "$final" --base "$base" --sweep "$candidate/final-checks" \
  --report "$candidate/final-gate.json"
python "$lab/rebuild_gothic.py" verify "${rebuild[@]}" --base "$final"
python "$lab/gothic_screen.py" "$final" --base "$base" --out "$candidate/final-screen"
```

すべての候補を光学補正前のファイルと比較する。基本の3サイズと追加の20条件では各条件で消失・結合が増えないことを求める。さらに10サイズと28通りの表示位置を加え、その38条件では太さごとの消失の合計、結合の合計のどちらも増えないことを求める。全61条件、各3ウェイトで、別々に見えていた2領域が一つになる案を除外する。合格した候補から字ごとに最大1案を採り、再度401ウェイトと5ウェイトの実描画を検査する。選定条件による偏りがあるため、この結果を別の描画環境での保証には使わない。

最後に細い画が途切れた箇所だけ再度検査したい場合は、採用済みの字に対して `--divide --individual` を併用する。16・32・64pxで囲み同士がつながる例をすべて拾い、白い部分を小さくする量を3割に抑えた案も試す。前の案も残して、同じ出発点から比較し直す。

```bash
python "$lab/gothic_optical.py" "$final" --regular "$candidate" \
  --screen "$candidate/final-screen" --divide --individual --out "$candidate/separations"
python "$lab/gothic_stability.py" "$font" \
  --stage "$font" "$candidate/accepted" --stage "$final" "$candidate/separations" \
  --out "$candidate/accepted-2"
next="$candidate/next.otc"
python "$lab/gothic_collection.py" "$font" --mj "$candidate/accepted-2" --out "$next"
python "$lab/rebuild_gothic.py" verify "${rebuild[@]}" --base "$next"
python "$lab/gothic_sweep.py" "$next" --out "$candidate/checks-2"
python "$lab/gothic_screen.py" "$next" --base "$base" --out "$candidate/screen-next"
python "$lab/gothic_gate.py" "$next" --base "$base" --sweep "$candidate/checks-2" \
  --screen "$candidate/screen-next" --report "$candidate/gate-2.json"
```

`gothic_gate.py --screen` は原字・旧版・新版のハッシュ、FreeTypeの版、全対象GIDの順序、TSVのハッシュと集計を検証する。3ウェイト×3サイズで囲みの消失・結合の総数を別々に比較し、18項目のうち一つでも悪化したら不合格とする。集計での改善と個別の文字の改善は別に見る。小さな字で警告が残る場合は、実際に使うレンダラーで対照する。

### 狭い囲みの片側だけを調整する

上の二巡後も32・64pxで消失や結合が残る場合には、左右または上下の片側、あるいは対向する二辺を同じ軸に沿って調整できる。移動は2、5、9、14、19フォント単位から選び、幅や高さの変化が20%を超える案は除く。通常字形を含めて直す案と片方のウェイト端だけで直す案を検査する。最初の合格版と直前の版の両方に対して61条件で比較し、主要3サイズでは見えていた囲みを一つでも失ったら採らない。採用候補はほかの処理と同様に全401段階と実描画で再検査する。

```bash
edges=("$next" --initial "$font" --regular "$candidate" --screen "$candidate/screen-next")
python "$lab/gothic_edges.py" "${edges[@]}" --out "$candidate/narrow"
python "$lab/gothic_edges.py" "${edges[@]}" --opening --out "$candidate/widen"
python "$lab/gothic_stability.py" "$font" \
  --stage "$font" "$candidate/accepted-2" \
  --stage "$next" "$candidate/narrow" --stage "$next" "$candidate/widen" \
  --out "$candidate/accepted-3"
proof="$candidate/proof.otc"
python "$lab/gothic_collection.py" "$font" --mj "$candidate/accepted-3" --out "$proof"
python "$lab/gothic_sweep.py" "$proof" --out "$candidate/checks-3"
python "$lab/rebuild_gothic.py" verify "${rebuild[@]}" --base "$proof"
python "$lab/gothic_screen.py" "$proof" --base "$base" --out "$candidate/screen-3"
audit=("$proof" --base "$base" --sweep "$candidate/checks-3" --screen "$candidate/screen-3")
python "$lab/gothic_gate.py" "${audit[@]}" --report "$candidate/gate-3.json"
```

### オフライン校正と差し戻し

```bash
python "$lab/gothic_proof.py" "$proof" --base "$base" --screen "$candidate/screen-3" \
  --edits "$candidate/accepted-3/edits.json" --edits "$candidate/patch-1/edits.json" \
  --out "$candidate/proof.html"
# 校正画面で書き出したファイルを review.json として保存した場合
python "$lab/gothic_gate.py" "${audit[@]}" --review "$candidate/review.json" \
  --report "$candidate/with-review.json"
```

- `proof.html` はローカルで開く。回帰465字、変体仮名、欧文・記号、IPAex同名字形、本文サイズの警告の多い字、指定した補正を収録する。`--edits` は省略・複数指定できる。補正リストは同じディレクトリの `corrected.ttf` と照合し、対象フォントにその輪郭・変位・送りが実際に入っていることを確認する。検査用の私用符号で元のGIDを指定し、埋め込んだWOFF2の再読込まで確認する。GJ面では比較元と改善案を表示する。
- 文字、GID、MJ番号、符号位置で検索できる。対象字ごとに太さとサイズを調整し、確認済みまたは要修正を選ぶ。左右の矢印キーで移動、1と2で判定できる。ブラウザーによってはローカルストレージが使えないので、終了前に「判定を保存」で書き出す。未判定の字は書き出されない。画面は通信しない。校正用ファイルには原字と比較フォントの一部を含むので、使用したフォントの出典・同梱文書と合わせて管理する。
- `--review` を指定すると元の2ファイルのハッシュ、面とGID、太さ、サイズ、判定を検証する。要修正が一つでも残る場合は終了コード1。校正者が複数いる場合は繰り返し指定する。別の人の承認や自動検査の合格で要修正を打ち消せない。メモは自動検査のログに含めない。判定を指定しなかった場合は自動検査だけとなる。
- 再ビルドしたら、同じ比較元に対し `gothic_proof.py --follow-up 以前の判定.json` を追加できる。以前の要修正を先に並べ、新しいファイルで判定し直す。前の版の承認を流用しない。

## 画の接続を判定する追加実験

明朝で離れた画がゴシックでつながる場合がある。原字の黒い8連結成分（20px以上）ごとに、教師と生成結果のどの成分に19%以上重なるかを求める。どちらでも位置が確認できる成分の対について、教師では分かれているのに生成結果でつながる対を `false_join`、逆を `false_split` とする。三つが一つに合流すると、最大3対になる。一方、`joined` は原字から減った区別の数で、この例では2件。両者を混同しない。教師に対応先があるのに生成結果にない原字の成分数も `contact_missed` として残す。

`gothic_bench.py --require-improvement` は上記3項目（単純な `joined` を除く）の増加も不合格にする。旧集計との比較で接続情報が片側にしかない場合は `missing_contact_baseline` となる。比較元も同じコードで再計測する。IPAexで方式を選ぶ際は、Noto固有の字形との違いを誤りに数えないよう、IPAexゴシックの正解に揃える。

```bash
python "$lab/gothic_train.py" --device wgpu --data "$run/data" \
  --initial "$run/matched/epoch-004.bpk" --epochs 3 --lr 0.00020 \
  --separators --boost 1.5 --out "$run/seam"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" \
  --fresh --wide --noto --epochs 9 --lr 0.00145 --out "$run/broad-noto"
python "$lab/gothic_train.py" --device wgpu --data "$run/data" --wide \
  --initial "$run/broad-noto/epoch-009.bpk" --epochs 7 --lr 0.00072 \
  --out "$run/broad-transfer"
bench=(--device wgpu --data "$run/data" --split valid)
python "$lab/gothic_bench.py" "${bench[@]}" --model "$run/matched/epoch-004.bpk" \
  --out "$run/reference.json"
python "$lab/gothic_bench.py" "${bench[@]}" --model "$run/matched/epoch-004.bpk" \
  --shifted --baseline "$run/reference.json" --out "$run/shifted.json" --require-improvement
python "$lab/gothic_bench.py" "${bench[@]}" --model "$run/broad-transfer/epoch-007.bpk" \
  --wide --baseline "$run/reference.json" --out "$run/broad.json"
```

- `--separators` は学習用ゴシックの離れた画に近い白い隙間と周辺4pxで損失を重くする。各画への距離が等しくなる境界を使い、10px以上離れた位置は無視する。
- `--fresh --wide` で容量の大きなモデルを初期状態から学習する。続けて学習・評価する際は同じ `--wide` を指定する。
- `--shifted` は4×4画素をまとめて処理するモデルの入力を、原位置と (2, 2)、(2, −1)、(−1, 2) px で推論してから元の位置に戻し、平均する。画が画像の反対側に回り込まないよう、はみ出した位置を白で埋める。端に元の画がある場合や、最初の予測で端切れの可能性がある場合は元の結果を保ち、既存の余白付き再推論に渡す。

### 異なるモデルの併用と画の接続

標準モデルと大きなモデルの平均は、片方が切り離していた画を再びつなげることがある。離れた画に挟まれた隙間について、明朝の寸法と局所的な濃度からゴシックでも分ける確率を学習する。IPAexとNotoを使う場合の一例を示す。

```bash
python "$lab/gothic_corridors.py" --data "$run/data" --out "$run/contacts.npz" --workers 4
python "$lab/gothic_bench.py" "${bench[@]}" --model "$run/matched/epoch-004.bpk" \
  --blend-wide "$run/broad-transfer/epoch-007.bpk" --wide-weight 0.5 \
  --corridors "$run/contacts.npz" --preserve --baseline "$run/reference.json" \
  --out "$run/guarded.json" --require-improvement
```

- `gothic_corridors.py` は学習側だけから47特徴と教師の分離ラベルを取り出す。IPAexの36,491組とNotoの36,694組を使用し、IPAmjに近いIPAexの学習例に2倍の重みを置いた。出力は数値の配列と版情報で、再実行時にマニフェスト、プログラム、ライブラリの一致を検査し、各ワーカーで勾配ブースティングを学習する。
- `--corridors` は分離の推定確率が0.96以上でも実際の輪郭でつながった箇所に限って再試行する。原字の画の接続が別の箇所で増える場合、現在の字形とのIoUが0.972を下回る場合、元の予測や原字との検査を通過できない場合は取り消す。
- `--blend-wide` は標準モデルに別構造の大きなモデルの予測を混ぜる。`--preserve` で標準モデル単独の結果も同じ条件で輪郭化し、両者をTrueTypeにして再描画する。原字に対する検査、標準モデルの判定マスク、得られた白黒の連結成分、原字の各画が同じ組に対応するかを確認し、一致しなければ単独の結果を採る。評価用のゴシック教師は選択後の採点にのみ使う。
- 上記は比較実験のコマンドで、配布フォントや既存の再構築キャッシュは変更しない。出力の `raw` は混合直後の予測、`iou256` は選択と再描画を経た最終結果。最終評価の際は両方の `--split` を `test` に替え、別の出力を使う。

## ゴシックの直線・画端を整える

`gothic_crisp.py` は検査を通過した可変フォントのMJ面のうち、生成した漢字にだけ適用する。IPAexの既存の字、異体仮名、合成記号、GJ面は対象外。前段の光学補正後に実行する。ここで `$proof` は補正前OTC、`$regular` は対応する `fits/` と `rescues/` を持つディレクトリ。

```bash
python "$lab/gothic_crisp.py" "$proof" --regular "$regular" --out "$run/strokes" --workers 6
python "$lab/gothic_collection.py" "$proof" --mj "$run/strokes" --out "$run/sharp.otc"
python "$lab/gothic_style.py" "$run/sharp.otc" --base "$proof" --data "$run/data" \
  --split noto-valid --out "$run/style-valid.json" --require-improvement
```

- 曲線の制御点を含めて直線に近い辺を選ぶ。反対側の辺が確認できる長い画は、中央が少し膨らんだ場合もまっすぐにできる。縦横の辺を延長して交点を求め、対向する2辺の先端は傾きに応じて平らに切る。独立した細長い画は9か所の断面から中心線を求め、局所の形を保てる場合だけ等幅の二次曲線に置き換える。
- 元の点列でIUPを展開してから変位を移す。交点では横位置を縦の辺から、縦位置を横の辺から引き継ぐ。修正しない輪郭には元の疎な変位を残す。輪郭の外接矩形が変わる場合は送りを固定し、左右方向の原点と縦組みの原点を保つように余白を更新する。
- 保存した仮フォントから太さ300・400・700を描画する。元の予測との適合、原字の構造、補正前後の白黒の結合と消失、黒量比0.95〜1.045、IoU 0.90以上を確認する。16・32・64pxで囲みの対応を個別に守り、前述の追加58条件も比較する。失敗時は該当する白抜きや周辺の制御点を元に戻す。最後に401段階の輪郭検査と5ウェイトの画像検査を行い、失敗した字を除く。`review.json` の選別記録から `failed` を除いた `edits.json` のGIDが実際の変更対象となる。
- 初めに少数の字で試す場合は `--limit 512` または `--gids 9463 57886` を使う。完成OTCでは別途 `rebuild_gothic.py verify`、両面の `gothic_sweep.py`、`gothic_screen.py`、`gothic_gate.py` を再実行する。

### 保存したOTCの書風判定

Notoのペアと同じ文字指定を持つ生成字だけを使い、比較する両フォントの太さ400とNoto Sans CJK JPを同じ256pxで測る。IPAexの検証用539字は実際のフォントではIPAexの輪郭がそのまま入るため、生成部分の評価から外す。パラメータの選択には `noto-valid`、確定後の評価には `noto-test` を使う。

| 指標 | 測り方 |
| --- | --- |
| `straight` | 0.75pxの許容差で近似した輪郭のうち長さ12px以上、横または縦のずれ1px以内の辺の長さの割合 |
| `right_angles` | 両辺5px以上で方向ベクトルの内積の絶対値が辺長の積の0.235倍以内の角。輪郭長1,000pxあたりの個数 |
| `axis_corners` | 上の角のうち、縦横それぞれのずれが辺長の10%以内のもの |
| `width_change` | 4px離れた断面で、幅6〜25px、開始位置の差3px以内、幅の差4px以内の画を対応付けた線幅差の絶対値の平均 |
| `median_width` | 同じ断面対の平均幅の中央値 |
| `tight_gaps` | 縦横に走査し、両側に黒がある白い区間のうち幅4px以下の割合 |

`--require-improvement` は、表の上4項目それぞれについて、教師からの絶対誤差の減少量を部首単位で10,000回再標本化する。全体と、IPAmj原字の縦横の白黒境界数が上位25%の群の両方で、95%区間の下端が正でなければ終了コード1を返す。過度な直線化も誤差になる。線幅の中央値と隙間は参考値。書風の近さだけで欠画や読みやすさは判定できないため、上記の構造検査と実寸の校正も行う。

### 別の解像度で線幅と接続を再検査する

`gothic_profiles.py` に上記の書風比較の出力を渡す。元のOTC、補正後のOTC、教師データ、分割、GID順が一致することを確認する。

```bash
python "$lab/gothic_profiles.py" "$run/sharp.otc" --base "$proof" --data "$run/data" \
  --style "$run/style-valid.json" --out "$run/profiles-valid.json" --require-improvement
```

- 最適化に使った256pxから離し、太さ300・400・700の192pxと384pxで測る。縦と横の両方向で、中央と前後の3断面を取る。補正前から補正後、補正後から補正前の両方で、3断面すべてが同じ画に対応する場合だけを数える。比較できなかった数も残す。
- アンチエイリアスの濃度から縁の小数位置を求め、幅の変化量と各縁の二階差分の絶対値を走査距離で割る。字ごとに平均し、部首単位で10,000回再標本化する。傾斜が一定の斜画は、縁の向きの変化 `turn` が小さくなる。曲線や角でも値が変わるので書風・画の形も別途確認する。
- 太さ400・256pxではIPAmjの同じ黒領域の組が、それぞれのOTCとNoto Sansでつながるかを比較する。3者すべてに対応する組の中で、Noto Sansと接続が一致するようになった組と、逆に相違するようになった組を別々に数える。領域が消えた場合は改善に数えない。`contacts.changed` から個々のGIDを確認できる。原字の字形差もあるため、接続の相違がすべて誤りとは限らない。
- `counters` は明朝の白い囲みのうち幅と高さが8px以上、外接矩形に対する白の面積比が98.4%以上のものを追跡する。補正前後で同じ囲みと対応し、別の対象と合流していない組について、太さ3段階で面積比の平均と99%以上の数を報告する。対応の消失や、面積比が0.02を超えて低下したGIDは `inspect` に記録する。黒い輪郭の角の数は輪郭長でも変動するため、内側を四角くする処理にはこちらも併用する。
- `--require-improvement` は線幅を整える工程の判定に使う。6条件それぞれで対応率95%以上、全字で比較可能、幅の変化と縁の向きの変化の両指標で改善量の95%区間の下端が正であることを求める。新たな領域の欠落、比較可能な組がない場合、接続・分離いずれかの相違数の純増も失敗にする。目的の違う工程の分析にはこの指定を外して各数値と `review` を確認する。

### 中断再開と校正版どうしの比較

`gothic_crisp.py` に `--cache "$run/stroke-cache"` を追加すると、24字単位で小さな可変TTFと判定記録を保存する。再実行時は同じキャッシュと空の出力先を指定する。元のOTC、IPAmj、実装・ライブラリ、対象GIDと各判定マスクからキーを作り、内容のダイジェストも照合する。候補が残らなかった区間も再利用できる。全区間を読み直した後に可変軸と描画の検査を改めて実施する。

校正画面に前回の完成OTCを加えると、比較元を切り替えたときに輪郭と囲みの計測値が両方切り替わる。二つの本文検査は同じ原字・配布版で行う。大きい補正リストには `--edits-limit` を指定できる。全範囲から均等に抜き出し、重点字・回帰検査・個別に追加した字は別に残す。補正済みの印を付ける字は保存後の輪郭と変位を照合する。元のOTCと修正リストは変更しない。

```bash
python "$lab/gothic_proof.py" "$run/sharp.otc" --base "$base" --screen "$run/sharp-screen" \
  --previous "$proof" --previous-screen "$run/previous-screen" \
  --edits "$run/strokes/edits.json" --edits-limit 2048 --gids 9463 57886 \
  --out "$run/strokes.html"
```

## 条件付き拡散と一段補正の比較

同じ明朝と、凍結したゴシック変換器の濃淡画像を条件にする。拡散の対象は教師のゴシックと変換器の出力の差。訓練では8段階のノイズ量を字ごとに選び、差分に正規ノイズを加え、元の教師画像を予測させる。最終段階では教師由来の成分がゼロになる。推論は入力とシードで決まる正規ノイズから開始し、DDIMの決定的な更新で段階を戻す。字を並べ替えたり、別のバッチに分けたりしても、字ごとの初期ノイズは変わらない。

比較用の `direct` は同じ構造・チャンネル数・損失・教師ペアで学習する。差分の入力をゼロ、時刻を最終段階に固定し、1回の推論で補正する。拡散の訓練損失には途中段階の復元も含まれるので、両方式の損失値を直接比較しない。

```bash
cargo build --release -p moji-kage-ai-cli --features moji-kage-ai/wgpu \
  --example glyph_transfer --example glyph_diffusion
guide=(--device wgpu --data "$run/data" --model "$run/matched/epoch-004.bpk")
python "$lab/gothic_diffusion.py" prepare "${guide[@]}" --noto --out "$run/coarse-noto"
python "$lab/gothic_diffusion.py" prepare "${guide[@]}" --out "$run/coarse-ipa"
python "$lab/gothic_bench.py" "${guide[@]}" --split valid --measure-style \
  --out "$run/single.json"
for method in diffusion direct; do
  python "$lab/gothic_diffusion.py" train "${guide[@]}" --noto --method "$method" \
    --guide "$run/coarse-noto" --lr .0012 --epochs 6 --out "$run/$method-noto"
  python "$lab/gothic_diffusion.py" train "${guide[@]}" --method "$method" \
    --initial "$run/$method-noto/epoch-006.bpk" --guide "$run/coarse-ipa" \
    --lr .00065 --epochs 8 --out "$run/$method-ipa"
  python "$lab/gothic_bench.py" "${guide[@]}" --split valid --measure-style \
    --denoise "$run/$method-ipa/epoch-008.bpk" --baseline "$run/single.json" \
    --out "$run/$method.json"
done
```

- `prepare` と `train` は `train` または `noto-train` のみを使う。推論には訓練時の凍結モデルを指定し、チェックポイントの隣に `inputs.json`、`training.json`、`checkpoints.json` を置く。対応するデータやモデルのハッシュを検査する。
- 拡散の `--steps` は1・2・4・8回から選び、既定は4回。`--temperature` は初期ノイズの倍率で既定は1。ゼロにした結果はノイズなしの対照実験と明記する。`--sample-seed` は既定133。`--strength` は元の予測に混ぜる補正後の比率で既定は1。
- `--measure-style` で通常の構造・接続・一致率に加え、TrueTypeにした輪郭の直線率、直角、幅、画間の教師との差を集計する。空の出力が1字でもあれば書風の集計を無効とする。側ごとの比較には同じ部首分割・原字・教師を使う。採用候補は別途、実際のOTCの保存後に太さ軸、本文サイズ、字形指定を再検査する。

### 推論と同じ手順を再学習する

通常の拡散学習では一度の復元を教師と比べる。追加学習の `--trajectory` では、推論と同じ初期状態から指定した段数のDDIM更新を続け、最終出力と教師の差を全段に逆伝播する。途中の入力に教師画像を渡さない。凍結した変換器と学習済みの拡散モデルを指定する。

```bash
python "$lab/gothic_diffusion.py" train "${guide[@]}" --guide "$run/coarse-ipa" \
  --initial "$run/diffusion-ipa/epoch-008.bpk" --trajectory 4 --train-temperature 0 \
  --lr .00012 --epochs 3 --out "$run/solve4"
python "$lab/gothic_bench.py" "${guide[@]}" --split valid --measure-style \
  --denoise "$run/solve4/epoch-003.bpk" --baseline "$run/single.json" \
  --out "$run/solve4-valid.json"
```

- 段数は1・2・4・8から選ぶ。`--train-temperature` は0〜1で、既定値は1。0は初期ノイズをゼロに固定した反復補正である。推論の段数と初期ノイズはこの設定を引き継ぐ。`--steps` と `--temperature` で明示的に変更できる。
- 対照には同じ初期チェックポイントと学習率で、通常の拡散の継続学習、初期ノイズなしの1段、初期ノイズありの4段も使う。学習データ、教師を見せる回数、シードを揃える。4段では1回の重み更新に必要な計算量が増える。
- 補正前後の重なりに加えて、囲みの消失・合流、誤接続・誤分離、直線性、線幅の揺れを別々に確認する。配布用の輪郭を変える場合は、保存したOTCでの検査も必要になる。

## 字ごとの線幅の推定と、二つ目のモデルの採否

新しい推論器で平均が改善しても、字によっては囲みが潰れたり縦画を離しすぎたりする。以下は第一候補の校正版を固定し、同じ原字に対する別案を字ごとに比較する実験。最初は `gothic_trials.py` に `--gids 9463 57886` などを付けて絞り込める。すべての字で不採用になった場合は `review.json` のみを書き、置換用のフォントは作らない。

```bash
python "$lab/gothic_priors.py" --data "$run/data" --out "$run/priors.npz"
python "$lab/gothic_trials.py" "${guide[@]}" --shifted \
  --blend-wide "$run/broad-transfer/epoch-007.bpk" --out "$run/mixed"
python "$lab/gothic_trial_fit.py" --data "$run/data" --predictions "$run/mixed" \
  --priors "$run/priors.npz" --out "$run/trials"
python "$lab/gothic_variable.py" infer --out "$run/trials" --device wgpu
python "$lab/gothic_challenger.py" "$run/sharp.otc" --regular "$regular" \
  --trials "$run/trials" --out "$run/selected" --device wgpu --cache "$run/trial-cache"
python "$lab/gothic_collection.py" "$run/sharp.otc" --mj "$run/selected" \
  --out "$run/selected.otc"
```

- 訓練用のIPAexとNotoについて、IPAmjの画の密度・長さ・隙間から対応するゴシックの書風6指標と黒面積率を推定する。IPAexの重みは2、Notoの重みは1。配列と版情報だけを保存し、利用時に48本の決定木を再構成する。検証用の教師は誤差の表示だけに使う。
- 別案には4位置で計算した大小2モデルの平均、または前節の `--denoise` を使える。原字・モデル・バイナリ・計算条件・GIDの組を照合する。標準の輪郭化を通過できない字と余白付き再推論が必要な字は、第一候補のままにする。別案の点列から太さの変位を再推論する。
- 第一候補と別案の両方の判定マスクを保ち、外接矩形、送り、輪郭数、太さ300・400・700での画の接続、白抜き、本文サイズと位置ずれの検査で選別する。線幅・角などが推定値に近づいた場合にだけ採用し、改善幅の小さな候補には主要3サイズでの改善も求める。最終的な判定には両面の完成OTCを対象とする前述の検査を使う。

### 画の接続を守りながら局所的にやり直す

直線化で離れていた画がつながる字と、つながっていた画が離れる字の両方がある。補正前後の画像から、互いに近い画の間の中心線をそれぞれ取り、そこで黒と白が入れ替わった領域を太さ300・400・700のどれかで検出する。該当領域を通る辺の両端を固定し、他の部分で直線化をやり直す。本文サイズの囲みが悪化した場合は、その囲みの周囲を固定する。改善しない場合は固定範囲をその輪郭全体まで広げる。

```bash
python "$lab/gothic_refine.py" "$run/sharp.otc" --regular "$regular" \
  --data "$run/data" --priors "$run/priors.npz" --out "$run/retry" \
  --cache "$run/retry-cache"
python "$lab/gothic_collection.py" "$run/sharp.otc" --mj "$run/retry" --out "$run/retried.otc"
```

最大3通りの補正を試し、各6段階まで範囲を広げる。元の接続関係・白抜き・予測マスクへの適合性を確認し、学習した書風の推定値への距離が縮んだ候補だけを、保存後の検査に進める。複数の補正を続けて使う場合は、各段階で直前のOTCに対して新しく候補を判定する。対象のOTCが違う補正は適用できない。

### 別の予測を使って既存の輪郭を微調整する

`gothic_refine.py --guide` は元の判定画像と別案の符号付き距離場の差から、輪郭に垂直な移動量を推定する。角を丸める方向の誤差が両者に共通する場合、差を取るとその影響が小さくなる。次の例では初期ノイズをゼロにした拡散4段の別案を使う。比較用の直接補正は `--denoise` の引数を `direct-ipa` のモデルに替え、`--temperature` を外す。

```bash
python "$lab/gothic_trials.py" "${guide[@]}" --denoise "$run/diffusion-ipa/epoch-008.bpk" \
  --temperature 0 --out "$run/guide-zero"
python "$lab/gothic_refine.py" "$run/selected.otc" --regular "$regular" \
  --data "$run/data" --priors "$run/priors.npz" --guide "$run/guide-zero" \
  --cache "$run/project-cache" --out "$run/project"
python "$lab/gothic_collection.py" "$run/selected.otc" --mj "$run/project" \
  --out "$run/projected.otc"
```

- 字の指定は両コマンドの `--gids` に同じ集合を渡す。部品交換の前に行う。原字の版、予測のハッシュ、GID順、抜け・重複を検査する。
- 移動量は1軸につき最大2.1px相当。直線は13か所で測り、途中で量が大きく変わる場合は移動を抑える。連続する縦線・横線には制御点を含めて同じ変位を与える。始点をまたぐ辺も同様。どれか1点を保護した場合は連なる辺全体をその軸で固定する。
- 点の数、順番、曲線の指定を維持し、太さの変位を各軸0.5フォント単位以内で保持する。元の判定画像に対する検査を通り、別案との重なりと推定した書風への近さがともに改善した字だけを残す。採否の記録は `review.json` の `guide_iou`、`before`、`after`、`screen_delta` にある。

### 向かい合う辺・四角い囲み・斜めの画端

以下の例では、前節で選んだOTCに大小2モデルの予測を重ね、四つの方法を順に試す。ガイドには拡散の予測も使える。各段階の出力を次の段階の入力とし、`--guide` とほかの方法は個別に実行する。途中で採用数が0のときは、直前のOTCをそのまま使う。

```bash
proof_otc="$run/selected.otc"
refine_gothic_proof() {
  local name="$1"
  shift
  python "$lab/gothic_refine.py" "$proof_otc" --regular "$regular" --data "$run/data" \
    --priors "$run/priors.npz" --out "$run/$name-edits" --cache "$run/$name-cache" "$@" || return 1
  if test -f "$run/$name-edits/corrected.ttf"; then
    python "$lab/gothic_collection.py" "$proof_otc" --mj "$run/$name-edits" --out "$run/$name.otc" || return 1
    proof_otc="$run/$name.otc"
  fi
}
refine_gothic_proof projected-mix --guide "$run/mixed" &&
  refine_gothic_proof leveled --parallel-sides &&
  refine_gothic_proof squared --square-counters &&
  refine_gothic_proof sharpened --tangents &&
  refine_gothic_proof curves --smooth-curves
```

- `--parallel-sides` は横と縦の走査で、片側がまっすぐ続く画を探す。反対側の辺の位置を黒の被覆率から求め、近くの点を揃える。斜画や交差を拾いにくくするため、連続する距離・幅の変動・点の進行方向を制限する。同一直線上の点はまとめて動かす。
- `--square-counters` は原字の白い穴が幅・高さともに8px以上で、外接矩形の98.4%以上を占める場合に限る。対応が一意なら四辺の位置と太さによる動きを別々に推定する。小さな菱形では面積を保ちながら原字の縦横比に近づける案も試す。線幅のばらつきが減り、白い領域の矩形への充填率が改善した案を選ぶ。小さいサイズで潰れる穴があればその輪郭を元に戻し、残りを最大2回再検査する。
- `--tangents` は二つの長い線の間にある短い丸みや面取りを探し、両端の接線の交点まで線を延ばす。太さに対する変位も両端で動かした接線から求める。原字で四角い穴は、生成時点で変形していてもこの処理から保護する。
- `--smooth-curves` は両端の接線が少し食い違う継ぎ目をそろえる。角の頂点、水平・垂直の辺の位置、輪郭の外接矩形を固定する。各点とその前後2点を結ぶ直線との距離を求め、隣の制御点にも変位を分ける。反復ごとに元の位置からの総移動を制限し、点数と順序を保つ。
- 対象は標準の太さで折れ角0.86ラジアン以下かつ両隣の点まで1.1px以上のオンカーブ点。制御点そのものは角に数えない。太さ300・400・700で同じ点を測り、各字で接線のずれの絶対値の和と二乗和が両方減り、囲みが保たれる場合だけ採用する。`review.json` の `tangents` に各ウェイトでの絶対値の和の前後、二乗和の前後を順に記録する。
- さらに別の予測を試す場合は、`--guide` に `--protect-counters` を付ける。太さ300・400・700のいずれかで対応する穴が見つからなくなる、矩形の99%以上が白かった穴が99%未満になる、または白の充填率が2ポイントを超えて落ちる場合は棄却する。
- 各案は太さ300・400・700で元の輪郭との重なり、黒の量、接続と囲み、表示位置をずらしたときの潰れを検査する。採用後にも401段階の検査を行う。保存したOTC同士で前述の `gothic_style.py` と `gothic_profiles.py` を実行し、当てはめに使っていない192px・384pxでの線幅と辺の曲がりを確かめる。

### 曲線を滑らかにした後の線幅と辺の検査

接線のずれが減っても、画を横切る走査線の上で測ると線幅や辺の向きの変動が増えることがある。v0.23.0 では曲線補正の後に `gothic_curve_filter.py` を通した。上の例で `curves` の直前のファイルは `sharpened.otc`。実行時には `--smooth-curves` に渡したものと同一のファイルを指定する。

```bash
before="$run/sharpened.otc"
python "$lab/gothic_curve_filter.py" "$before" --edits "$run/curves-edits" \
  --out "$run/verified-curves" --binary "$run/compact_audit" --workers 4
python "$lab/gothic_collection.py" "$before" --mj "$run/verified-curves" \
  --out "$run/verified-curves.otc"
```

- 元の候補のうち、401段階の輪郭検査と5ウェイトの描画検査で残った全字が対象。前のOTCのGIDと、補正用フォントの格納順を照合する。教師や評価用の文字一覧は読み込まない。
- 太さ300・400・700、192px・384pxの6条件で、各字の線幅と辺の向きの変動を比較する。対応する標本が少ない場合（対応率95%未満または対応なし）や、どちらかの変動が増える場合はその字を元に戻す。`review.json` の `profile_rejections` に最初に該当した条件を残す。
- 残った字を再度サブセットにして輪郭と描画を検査する。その後、保存したOTCから書風、線幅、辺の向き、画の接続と囲みを測り直す。6条件の測定はこの段階で候補の選別にも使っている。教師との距離、本文サイズの囲み、異体字の識別などは別に確認する。

## 符号付き距離場の比較

同じ予測に対して、輪郭の内側を正、外側を負とする近似符号付き距離場を学習する。比較用の `coverage` とどちらも2チャンネルで、凍結モデルの出力と明朝の原字を入力する。太さ400・256pxで輪郭から6pxを超える距離は打ち切る。半透明な画素は被覆率で境界位置を近似する。復元時の濃淡の遷移幅は `--field-width` で指定し、既定は3pxとする。

```bash
for domain in noto ipa; do
  opts=()
  if [[ "$domain" == noto ]]; then opts=(--noto); fi
  python "$lab/gothic_distance.py" encode "${guide[@]}" "${opts[@]}" \
    --guide "$run/coarse-$domain" --out "$run/fields-$domain"
done
for rep in distance coverage; do
  initial=()
  for domain in noto ipa; do
    opts=(--epochs 8 --lr .00065)
    if [[ "$domain" == noto ]]; then opts=(--noto --epochs 6 --lr .0012); fi
    if [[ "$rep" == distance ]]; then opts+=(--fields "$run/fields-$domain"); fi
    python "$lab/gothic_distance.py" train "${guide[@]}" "${opts[@]}" "${initial[@]}" \
      --representation "$rep" --guide "$run/coarse-$domain" --out "$run/$rep-$domain"
    initial=(--initial "$run/$rep-noto/epoch-006.bpk")
  done
  python "$lab/gothic_bench.py" "${guide[@]}" --split valid --measure-style \
    --denoise "$run/$rep-ipa/epoch-008.bpk" --baseline "$run/single.json" \
    --out "$run/$rep.json"
done
```

`--denoise` は学習記録から方式を選ぶ。距離場・被覆率のモデルには時間段階・温度・乱数の指定はできない。訓練データ、凍結モデル、表現の種類、距離の範囲とチェックポイントのハッシュを照合する。距離場は学習用画像だけから作り、推論時には新しい原字とその予測をそれぞれ距離場に変換する。

## 異体字の識別性

`gothic_gate.py` に `--variants` を付けると、MJ面のcmap形式14を読み、各基底文字の標準形と異体字をまとめる。同じGIDを指す指定だけを重複として除く。異なるGIDのすべての組を、IPAmj明朝・比較元・校正版で照合する。

- グループの所属を検査してから、256px・余白32pxで太さ300・400・500・600・700を描画する。明朝は同じ原字を各ウェイトの基準に使う。
- 原字と比較元の両方で見分けられる組が校正版で完全に一致した場合を `identical` とする。黒の重なりを1から引いた値が両方で0.005以上あり、校正版でその小さい方の1割未満になった場合を `collapsed` とする。どちらも `variant-contrast` で不合格になる。
- `variants.pairs` は基底文字別の比較数、`distinct_pairs` は複数の基底文字に現れる同一のGID組を一度だけ数えたもの。原字から同じ画像だった組は `source_identical` に残す。この検査だけでは異体字の正しい字形や小さな違いの意味までは確かめられない。

## 明朝で同じ部分だけをIPAexゴシックから移す

さんずいの最終画など、明朝からゴシックへ変わると筆の運びが大きく変わる箇所がある。欠画を防ぐ処理で明朝の画を戻すと、ゴシックの画に重なって塊になりやすい。そこで組み直す箇所を、同じ字のIPAex明朝・IPAexゴシックで対応付けられる部品に限定する。

1. `gothic_parts.py` は学習データの `train` だけから偏・旁・冠・脚の候補を作る。元の校正版に入っている字の座標、輪郭の端点、フラグがIPAexゴシックと同一で、太さの変位を持つことを確認する。IPAmjの各部品は、外接矩形、輪郭数、点数で近い明朝の候補を絞り、位置合わせした濃淡画像を比較する。画と囲みが両方向で対応することを求める。通常は検索時だけ位置合わせを行う。移すゴシックの座標を調整する実験は下記のオプションで指定する。
2. 同じ基底文字の異体字は明朝部品のIoUが0.98以上で、位置合わせのずれがゼロの場合に優先する。他の字から借りる場合は0.94以上、さらに別候補のゴシックとの重なりが0.85以上必要。元のニューラルネットの予測と借りる部品の重なりが0.85以上、または欠画防止処理を経た判定画像より0.02以上その予測に近づくことも求める。
3. 明朝の各画までの距離で元のマスクを分ける。残す側の輪郭は元の点を使い、つなぎ目は既存のオンカーブ点を結ぶ3〜30pxの1本までに制限する。補間に使う点が消えるときは元の変位を展開し、残す点の変位の誤差を各軸0.5フォント単位以下に抑える。
4. 残す側は原字・判定画像との検査、太さ3段階での接続、補正前とのIoU 0.98以上を求める。元の部品から24pxを超える領域での描画差は400でゼロ、300・700でそれぞれ黒1画素分以下。部品と残す側の間に重なり、新しい接触や囲みを許さない。全体の原字に対しても欠画、囲みの消失・合流を検査する。
5. 従来の原字からの距離検査は、書体間で設計が変わる部品にも反応する。組み直した字では、距離検査を残す側と、対応するゴシック部品を置いた全体に適用する。元の明朝全体で測った値も各字の `full_distance_area` として記録し、128以上の件数を `redesigned_distance` に集計する。部品の由来と各点の変位は保存後に再構成して照合する。
6. 形状・本文サイズ・表示位置・401段階の太さを検査する。専用の `gothic_composite.py` が、元のOTCに結びついた部品選択を再実行し、変更外のMJの輪郭と変位、送り、GJ面を照合する。通常の `gothic_collection.py` からこの補正は適用できない。

```bash
# 上で用意した対応する校正版、原字、学習ファイル、Regularの予測・輪郭化キャッシュを使う。
before="$run/selected.otc"
parts=("$before" --data "$run/data")
python "$lab/gothic_parts.py" "${parts[@]}" --out "$run/parts.json"
python "$lab/gothic_part_bench.py" "${parts[@]}" --guide "$run/coarse-ipa" --out "$run/parts-diagnostic.json"
source_parts=("${parts[@]}" --catalog "$run/parts.json" --regular "$regular")
python "$lab/gothic_inlay.py" "${source_parts[@]}" --out "$run/inlays"
output=("${source_parts[@]}" --edits "$run/inlays" --out "$run/composite.otc" --report "$run/components.json")
python "$lab/gothic_composite.py" "${output[@]}"
# rebuild 配列の冒頭にある --out と出力先を除く。同じモデルと救済順を保つ。
python "$lab/gothic_composite.py" "${output[@]}" --verify "${rebuild[@]:2}"
```

`--verify` では入力OTCの全再構築字を従来の方法で検証したうえで、完成OTCと部品ごとの照合を再実行する。さらに完成OTCに対して両面の `gothic_sweep.py`、`gothic_screen.py`、`gothic_gate.py --variants` を行う。部品の移植は通常の直線化や画の分離を終えた後に行う。

`gothic_part_bench.py` は検索対象の文字を候補から除外して明朝部品の検索と採否を調べる。凍結モデルは同じ学習字を見ており、ゴシック教師の部品が分離できる字を扱う。採否の調整に使う学習内の診断であり、最終フォントの精度の推定には使わない。

### 偏と旁を平行移動して再検査する

`--align-donor` を指定しても、最初に各候補の元の位置での検査を終える。すべて不採用で、偏か旁を別字から移す場合だけ、未補正のゴシック予測と重ねて位置を決め直す。元の位置で予測との一致条件を満たした部品、同じ基底文字から選んだ異体字、冠と脚は移動しない。

- 上下・左右の移動はそれぞれ256pxの画像上で最大5px。予測を二値化し、部品側に属する黒に対して重なりを整数で計算する。移動距離の絶対値の和1pxにつき0.0025を引いたIoUで順位を付け、選んだ位置でIoUが0.90に届かなければ使わない。周囲の余白を失う位置も除外する。
- 1pxはMJの8フォント単位。上下の符号を反転して元の座標に足し、部品の形、太さの変位、送りを保つ。組み直した後も比較元と同じ検査を行う。保存後は `offset` を予測から再計算し、部品の点列・各ウェイトでの描画を比較する。
- 上記の例では `gothic_part_bench.py` にも `--align-donor` を指定すると追加分が `translated` に集計される。フォントに適用する場合は `source_parts` 配列に `--align-donor` を追加し、`gothic_inlay.py` と `gothic_composite.py` の組版・検証の全段階で同じ指定を使う。結果の保存先は通常の実験と分ける。

## 局所判別器を使う追加学習

文字の部分画像について、明朝と対になった実際のゴシック、同じ明朝と対になった生成結果を区別する小さな畳み込みモデルを学習する。入力は両方の濃度を同じ式で補正してから2×2または4×4の平均を取る。バッチごとに倍率を交替する。判別器はパッチごとに教師なら1、生成なら0を目指して二乗誤差を最小化する。この更新では生成画像への勾配を切る。続いて判別器の重みを固定し、生成画像を1に近づける勾配を通常の画素・縮小・勾配・局所の極値に関する損失に加えて、変換器だけを更新する。

```bash
cargo build --release -p moji-kage-ai-cli --features moji-kage-ai/wgpu \
  --example glyph_transfer --example glyph_patch
for name in patch plain; do
  weight=.025
  if [[ "$name" == plain ]]; then weight=0; fi
  python "$lab/gothic_patch.py" --data "$run/data" --device wgpu \
    --initial "$run/broad-transfer/epoch-007.bpk" --weight "$weight" \
    --epochs 5 --out "$run/$name"
  python "$lab/gothic_bench.py" --data "$run/data" --device wgpu \
    --model "$run/$name/epoch-005.bpk" --wide --split valid --measure-style \
    --baseline "$run/single.json" --out "$run/$name.json"
done
```

- 同じ初期モデルから始め、学習順、学習率、回数を揃える。`--weight 0` の対照では判別器の訓練も出力も行わない。例の初期モデルはNotoで9エポック、IPAexで7エポック学習した広いモデル。標準幅を使う場合は評価時の `--wide` を外す。
- `gothic_patch.py` は教師ペア・訓練区分・変換器の構造とハッシュを照合する。単独の学習コマンドはIPAex訓練用を使い、`--noto` でNoto訓練用に切り替わる。推論には通常の `glyph_transfer` で `epoch-*.bpk` だけを使う。`judge-*.bpk` は訓練中の判別器の記録。
- 判別器のスコアは字の正しさを表す値ではない。採否には保存後の字形・接続・太さ・書風を用いる。

## 偶然つながった画を局所的に分ける

`gothic_unjoin.py` は複数の判定が揃った場合に限り、黒い輪郭を一つ増やす。通常の `gothic_collection.py` だけではこの変更を適用できない。直線・太さの補正を終えた後、IPAex部品の交換より前に行う。

```bash
# 2つの予測キャッシュは同じGID集合に対して作成する。
separate=("$run/projected.otc" --regular "$regular" --data "$run/data"
  --guide "$run/guide-zero" --confirm "$run/mixed" --corridors "$run/contacts.npz"
  --out "$run/separation-edits" --proof "$run/separated.otc")
python "$lab/gothic_unjoin.py" "${separate[@]}"
python "$lab/gothic_unjoin.py" "${separate[@]}" --verify
```

1. 明朝の2領域を分ける確率が学習済みの判定器で0.96以上、現在のゴシックで接続、別々のモデルを使った2案の両方で分離、の3条件を確認する。この例では初期ノイズをゼロにした拡散と2モデル平均を使う。両案は基礎モデルを共有するため、統計的に独立な判定とはみなさない。
2. 拡散の予測で両側の画から等距離の線を取り、元の輪郭に短い橋があるか確かめる。交差位置が2か所の輪郭だけを扱い、制御多角形を局所的に切って新しい端をオンカーブ点で閉じる。端を整える案も作る。他の輪郭の点と疎なウェイト変位は保つ。
3. 太さ300・400・700で、すべての原字の画が対応することを求め、新たな接続、囲みの欠落・合流・増減を拒否する。1か所を離すと、つながりの先にある別の画の組も離れることがある。変化したすべての組について両案が分離を支持する必要がある。
4. 通常の原字・予測マスク・本文サイズの検査を行う。拡散案との重なりが0.001以上改善し、幅の揺れの増加が0.01以下で、直線・直角を含む総合判定に通ったものを候補とする。保存したサブセットでの追加検査で不合格になった字は変更しない。
5. `--trim-tabs` は、採用した切り口に残る小さな出っ張りを取り除く。候補の新規採用には使わない。両側が同じ方向へ延びる直線で、3ウェイトとも外側に突出している場合にその区間を直線で結ぶ。内側のくぼみは埋めない。補正の前後で元の各画の接続関係が同一かつ各ウェイトで重なりが0.995以上、400で直線比率と線幅の揺れが両方改善し、予測との重なりの減少が0.003以下の場合だけ残す。本文サイズと囲みも再検査する。使うときは上の配列に加えて再検証にも渡す。`review.json` の `trim` に仕上げ後の値、同じレコードの直下に仕上げ前の値を記録する。
6. `--verify` は採用したGIDごとに提案と採否をやり直し、元のOTC、変更サブセット、出力OTCを比較する。輪郭の数が1だけ増えたこと、座標とウェイト変位が再現できること、変更外の輪郭・送り・変位とGJ面に差がないことを確認する。完成版には別途通常の全字検査も行う。

## 2書体の継続学習と位置ずれへの耐性

Notoで事前学習した後にIPAexで調整した同じチェックポイントから出発し、次の2要因を組み合わせる。IPAexとNotoを混ぜるか、IPAexを2回提示するか。位置を固定するか、エポックごとに原字と教師を同じ方向に平行移動するか。各条件の学習率、ミニバッチ数、乱数種、画像の解像度を共通にする。

```bash
joint=(--data "$run/data" --device wgpu --initial "$run/broad-transfer/epoch-007.bpk")
python "$lab/gothic_joint.py" "${joint[@]}" --out "$run/joint-jitter" --jitter
python "$lab/gothic_joint.py" "${joint[@]}" --out "$run/joint"
python "$lab/gothic_joint.py" "${joint[@]}" --out "$run/ipa-jitter" --repeat --jitter
python "$lab/gothic_joint.py" "${joint[@]}" --out "$run/ipa-repeat" --repeat
```

- 読み込むのは `train` と `noto-train` だけ。4pxの平行移動で黒の欠ける可能性があるペアをすべての条件から除き、残った数の少ない方に合わせる。検証環境では各7,660字、各条件15,320組を5エポック。繰り返し条件の2回目も同じIPAexのペアを使う。
- 位置をずらす条件は周囲に4pxの白を足し、264pxから256pxに切り出す。`glyph_transfer` の対の位置選択を利用する。位置を固定する条件は256pxの入力をそのまま使う。
- `selection.json` は両データ内の採用行、`inputs.json` は条件と一時ファイルのダイジェスト。各エポックの記録・入力を再確認し、成功時にのみ `checkpoints.json` を保存する。評価には `gothic_bench.py --wide` を使う。推論時の `--shifted` は学習時の位置移動とは独立に指定できる。

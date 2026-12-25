# 画像から編集可能なKAGE定義を取り戻せるか

[Issue #133](https://github.com/sorane-dev/moji/issues/133) で試した逆変換と部品・筆端の検査を再現する。入力画像と正解を両方用意できる既知のMJで、1字ずつ人が採点せずに条件を比較した。

**字形を配る工程と、筆画や部品を編集できる原稿を作る工程で、合格の条件が違う。** 文選の可変フォントは [輪郭上の点を動かして太さを変える](FAMILIES.md)。配布時の描画に画数、筆順、部品名の推定は要らない。一方、編集用の原稿では、標準の明朝で似ていても別の太さやゴシックで切れると困る。以下の予測は研究用で、配布フォントや公開GJカタログの字母を置き換えていない。

## 既知のMJを伏せて予測する

[データ作成・学習・評価](../../crates/moji-kage-ai-cli/examples/mj_inverse.rs) では、3〜23画で既存のKAGE定義をすべて展開でき、端の種類を表現でき、監査のP0・P1がない字を使った。各字をKAGEの明朝・ゴシック、IPAmj明朝、Noto Serif CJK JPで描画し、墨の外接枠を平行移動と等方拡大で合わせた。字体差の大きな組は除いた。これは教師を選ぶ自動条件で、筆意の人手評価は含まない。

各分割は学習1,600字、検証96字、テスト96字。MJ番号、符号位置、GlyphWikiの親字、展開後の定義を区画間で分離した。**部首分離**では一次部首も分け、**親字分離**では部首の重複を許した。後者で、見覚えのある部品を未知の親字に使えるかを調べる。二つの試験には共通の字があり得る。結果は別々に読む。

### 何が上達し、何が残ったか

予測をKAGE Engineで描き直して、教師KAGEの描画との濃淡IoUを計算した。下の2列は部首分離テスト96字の平均。P0は重大な欠陥が1件以上ある字数。実フォントの字形には複数の作り方があるので、教師の筆順や画数だけで正解は決まらない。

| 予測方法 | IPAmj入力 | Noto入力 | P0字数（IPAmj / Noto） |
| --- | ---: | ---: | ---: |
| 一画ずつ予測、合成字で学習 | 0.152 | 0.155 | 23 / 22 |
| 一画ずつ予測、実フォントも学習 | 0.149 | 0.158 | 22 / 22 |
| 画の始点を空間ごとに予測、計36周 | 0.364 | 0.351 | 24 / 21 |
| さらに描画誤差を学習の対象に含める | 0.380 | 0.363 | 25 / 27 |
| 描画誤差と、画が接する位置を学習 | 0.372 | 0.358 | 19 / 21 |
| 部品名と配置矩形も出力 | 0.306 | 0.299 | 23 / 19 |

一画ずつ予測すると、前の画の誤りが次の入力にも入る。[空間モデル](../../crates/moji-kage-ai/src/neural/spatial_strokes.rs) は画の始点付近に予測を割り当てる。[描画誤差](../../crates/moji-kage-ai/src/neural/spatial_strokes/render_loss.rs) には、予測した中心線をガウス分布の墨として重ねた近似画像を使う。同じ12周のチェックポイントから、描画のみ、接続も考慮、どちらも使わない条件を各24周学習した。

[接続の誤差](../../crates/moji-kage-ai/src/neural/spatial_strokes/joint_loss.rs) を加えるとテストのP0は両書体とも6字減った。ただし検証用IPAmjでは16字から23字に増えた。部首分離の実フォント入力では「IoU 0.6以上かつP0なし」を満たす予測はどの条件にもなかった。この値は比較用の目安で、公開の閾値ではない。

[部品モデル](../../crates/moji-kage-ai-cli/examples/mj_inverse/program.rs) は学習中の10字以上に登場した部品を語彙とする。部品名が一致し配置矩形のIoUが0.5以上なら一致と数えた。

| 試験 | 教師の参照 | 語彙内 | 予測参照（IPAmj / Noto） | 一致（IPAmj / Noto） |
| --- | ---: | ---: | ---: | ---: |
| 部首分離 | 118 | 1 | 6 / 7 | 1 / 1 |
| 親字分離 | 121 | 59 | 33 / 33 | 26 / 27 |

部首分離ではそもそも117個を部品名で答えられない。未知の部品には画像から検索した候補や展開済みの画を使い、語彙にあった部品の配置精度と分けて評価するのが次の課題になる。

## 学習と集計をやり直す

リポジトリ直下で実行する。Python 3.11以降、Rust、Burn 0.22.1のwgpuとディスクリートGPUを使う。入力の出典は[ソース台帳](../../docs/sources.md)を参照。原資料や学習済み重みはこの試験の記録に含めていない。

- `work/type-lab/sources/` の下に `glyphwiki/dump_newest_only.txt`、`ipamj-reference-font/ipamjm.ttf`、`fonts/NotoSerifCJK-Regular.ttc`（先頭が日本語の版）を置く。
- `work/issue-133/Unihan-17.0.0.zip` から一次部首を取り出す。各ファイルのSHA-256と、学習順・ラベルを含む両分割のSHA-256は [replay_inverse.py](replay_inverse.py) に固定した。GlyphWikiの更新版は同一条件の再実行に使えない。
- 既存の成果に混ざらないよう、新しい出力先を指定する。既定の場所以外の入力は `--sources` と `--unihan` で指定できる。出力先の `paired-v1` と `parent-v1` に、それぞれの `frozen-split.json` を保存する。

```bash
lab=scripts/glyph_lab
run=work/issue-133/inverse-replay
# Radeon VIIで使った設定。別のGPUでは環境に合わせる。
export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
python3 "$lab/replay_inverse.py" "$run" prepare
python3 "$lab/replay_inverse.py" "$run" train \
  --vram /sys/class/drm/card1/device/mem_info_vram_used
python3 "$lab/score_inverse.py" "$run" > "$run/scores.json"
diff -u "$lab/samples/inverse-v1.json" "$run/scores.json"
```

[集計プログラム](score_inverse.py) は、検証とテストの全行でID、欠損、重複と報告平均を検査する。[記録した13条件](samples/inverse-v1.json)は4書体のIoU、画数一致率、P0字数、予測列のSHA-256を含む。差の区間は同じ部首の字をまとめて3,000回復元抽出し、両端2.5％ずつを除いた参考値。部首分離のテストは10部首で、学習の乱数も1条件に固定した。ほかのGPUや処理系では演算の丸めによって予測が変わり得る。

2026-12-25にRadeon VII（16 GiB、Mesa RADV、Rust 1.98.1）で両分割を作り直し、バッチ16で13条件を再学習した。学習を含む12回のコマンドの合計は1,262秒。最初のコマンドでは共通の初期モデルから2条件に分かれる。VRAMの最大観測値はGPU全体で1,381 MiB、各コマンド開始時との差の最大は265 MiBだった。初回と同じ種と原資料で、延べ252周の損失と9,984件（13条件 × 4書体 × 検証・テスト各96字）の字別結果がすべて一致した。この再実行は再現性の確認で、未知のテスト字を追加した試験ではない。

### 画像を1枚だけ試す

GPU学習後、黒字に白または透明の背景を使ったPNGを `input.png` として用意する。[画像変換の例](../../crates/moji-kage-ai-cli/examples/kage_inverse_image.rs) の `spatial` はKAGE文字列を、`program` は参照先の部品を含むJSONを出力する。

```bash
cargo build --release --locked -p moji-kage-ai-cli \
  --features moji-kage-ai/wgpu --example kage_inverse_image
convert=${CARGO_TARGET_DIR:-target}/release/examples/kage_inverse_image
"$convert" --mode spatial --image input.png \
  --checkpoint "$run/paired-v1/spatial-render.bpk"
"$convert" --mode program --image input.png \
  --checkpoint "$run/parent-v1/spatial-program.bpk" \
  --vocabulary "$run/parent-v1/program-vocabulary.json"
```

### GPUが実際に働いているか

[小規模な学習試験](probe_wgpu.py) はエンコーダと筆画モデルをバッチ16、各3周で学習し、[CPUとGPUの出力照合](../../crates/moji-kage-ai-cli/examples/glyph_backend.rs) と32件の索引作成まで行う。単一の合成入力で128次元の埋め込みの最大絶対差が0.001未満かを調べる。FP16は32×32の行列積の値と勾配だけを検査し、モデルの学習はFP32で行う。

```bash
python3 scripts/glyph_lab/probe_wgpu.py work/issue-133/gpu-probe \
  --vram /sys/class/drm/card1/device/mem_info_vram_used
```

`--vram` は任意。指定時は0.1秒間隔でGPU全体の使用量を読み、開始時と最大値をバイトで記録する。他のプロセスも含む。`train` の各ディレクトリの `timings.jsonl` は入力読込や検査を含む経過秒数、各 `*.train.json` は学習結果を収める。

同日の小規模試験ではエンコーダ256件の損失が2.662から1.781へ、筆画モデル242件の損失が5.527から4.485へ下がった。所要時間はそれぞれ16.44秒、18.74秒。埋め込みの最大絶対差は0.00000006。ウォームアップ後に1字ずつ20回実行した平均はGPUが2.554 ms、CPUが1.046 ms。学習と単発の推論では適した処理装置が異なる。

## 既存のGJを一部だけ直す場合

対象はカタログ `GJ-2026-12-21.2` の2,709字。崩し字候補116字と既存字形を優先する3字（GJ001808、GJ002662、GJ006030）を除いた2,590字を調べた。この区分は、配布版のGJ面で選べる9,420字とも、初期の[フィットギャップの2,706字](PAN_COMPACT.md)とも異なる。

### 部品の置き換えで、どこが変わるか

[部品の検査](../../crates/moji-kage-cli/examples/gj_component_audit.rs) は、連続する直書きの画と種類、始端、終端が一致する部品を探す。位置と縦横の倍率を合わせ、展開後の制御点のずれをKAGE座標で0.15以内に抑えた。P0・P1件数が増える候補は除き、明朝300・400・700とゴシック400を各24、48、128pxで描き直す。各字で比較する置換は1か所ずつ。元のカタログは書き換えない。

- カタログ内の195部品からは4字に候補が出た。GlyphWikiの位置別部品を含めた7,878部品からは8字。12条件の画像がすべて同じ候補は0字だった。
- 8字のうち7字は濃度102と128で二値化した線と空白のつながりを維持した。残るGJ008343では、2画を `u4e8c-04` に置き換えると最低IoUが0.99894でも下表の差が生じた。全体の一致度だけではこの差を検出しにくい。

| 明朝の太さ | サイズ | しきい値 | 判定が変わる座標と濃度（左上が原点） |
| ---: | ---: | ---: | --- |
| 300 | 48px | 102 | (15, 13) で 112 → 96 |
| 700 | 128px | 128 | (40, 32) で 135 → 113、(43, 36) で 128 → 96 |

### 横画のウロコ

[筆端の試験](../gj_uroko_pilot.py) は正解が分かっている横画の端を入れ替え、元に戻せるかを測る。部首・字系列・展開定義の重複を除いた学習1,806字、校正639字、テスト677字を使った。校正で正常な例の変更率が0.5％以下になるように、方向ごとに判定のしきい値を決めた。

| テストでの復元 | 終端 0 → 2 | 終端 2 → 0 | 正常例の誤変更（方向順） |
| --- | ---: | ---: | ---: |
| 従来の規則 | 52 / 376 | 79 / 301 | 0 / 301、0 / 376 |
| 幾何特徴のロジスティック回帰と構造検査 | 267 / 376 | 173 / 301 | 0 / 301、0 / 376 |
| 局所画像を加えたMLPと構造検査 | 266 / 376 | 173 / 301 | 0 / 301、1 / 376 |

実際のGJでは対象の横画がある2,575字のうち、幾何モデルが1,978字に変更を提案し、1,254字が構造と描画差の条件を通った。そのうち原字に対する終端周辺の濃淡差が減ったのは231字、増えたのは1,022字、同じだったのは1字。濃淡差と正しい終端かどうかは別の指標だが、対照実験の復元率だけで自動採択すると危うい。まず元の定義を残し、既知の正例で画の位置ずれや隣の画との接触も再現してから評価する。

### 検査を再実行する

前節と同じ原資料に加え、[追加文字行政事務標準明朝](../../docs/sources.md) の `acgjm.ttf`（20260818、SHA-256 `8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85`）と、scikit-learn 1.8.0 を入れたPython環境を使う。次の例はリポジトリ直下から実行する。部品の検査だけなら `acgjm.ttf` とscikit-learnは不要。

```bash
set -eu
out=work/issue-133/gj-replay
dump=work/type-lab/sources/glyphwiki/dump_newest_only.txt
bin=${CARGO_TARGET_DIR:-target}/release/examples
mkdir -p work/issue-133
mkdir "$out"
cargo build --release --locked -p moji-kage-cli \
  --example gj_component_audit --example gj_terminal_audit

PYTHONPATH=scripts python3 - "$out" <<'PY'
import json, sys
from pathlib import Path
from gj_cursive import RECORDED, VISUAL
from gj_terminal_gate import EXISTING

exclude = {f"gj{i:06d}" for i in RECORDED | VISUAL} | EXISTING
catalog = json.loads(Path("crates/moji-kage-editor/public/gj-catalog.json").read_text())
catalog["items"] = [r for r in catalog["items"] if r["figure_name"].lower() not in exclude]
assert len(catalog["items"]) == 2590
(Path(sys.argv[1]) / "catalog.json").write_text(json.dumps(catalog))
PY
"$bin/gj_component_audit" --catalog "$out/catalog.json" --dump "$dump" > "$out/components.json"
# --dump を省くとカタログの部品だけを使う。例示した字の条件を表示する。
jq '.rows[] | select(.id == "GJ008343") | .candidate.topology_failures' "$out/components.json"

# GJ_FONT に acgjm.ttf のパスを指定する。
"$bin/gj_terminal_audit" --acgjm "$GJ_FONT" --dump "$dump" \
  --uroko-features > "$out/features.json"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 scripts/gj_uroko_pilot.py \
  "$out/features.json" --dump "$dump" --unihan work/issue-133/Unihan-17.0.0.zip \
  > "$out/uroko.json"
"$bin/gj_terminal_audit" --catalog "$out/catalog.json" --acgjm "$GJ_FONT" \
  --dump "$dump" --uroko-review-model "$out/uroko.json" --uroko-review-dir "$out/rendered"
python3 scripts/build_gj_uroko_review.py "$out/rendered" "$out/dist"
```

`dist/index.html` では、提案64字と見送り対照16字を混ぜて、明朝とゴシックを切り替えて比較できる。層ごとの出題数をそろえた80字なので、その正答率を全体の精度には使わない。

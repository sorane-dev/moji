# 文選明朝 OFL 自治体試作のビルドと分担校正

[基準版 007](mincho-ofl.md) の MJ 面を保ち、GJ の一部を Noto Serif CJK の部品で組み直します。同じ判定票から 2 面のコレクションと、MJ・GJ を一つの書体名で指定できる OFF5 を作ります。どちらも Regular 400 です。[既存の OFF5 実験](../off5-beyond64k.md)とはビルド入力と検査項目が異なります。

## まず校正する人へ

`GJ-Review.zip` を展開し、`index.html` を開きます。フォントのインストールは不要です。外部通信はありません。図形の絞り込みや判定票の保存はブラウザ内で行います。

1. 担当番号を選びます。既定の分担は下表のとおりです。「検査通過」「検査保留」で絞り込み、左右の矢印で移動できます。
2. 同じ GJ 番号で原字・初案・校正案・実収録を見比べます。実収録は現在の 2 面版から描画しています。「類似字」は意図的に別の番号と比べるモードです。例えば GJ007765 と GJ007770 では、広の中の「黄」と「黃」で横画と縦画のつながりに注目します。
3. 数字キーで 1 採用、2 要修正、3 原字維持、4 保留を選べます。警告がある案は採用できません。要修正のときは部位と差をメモします。判定を変えると次回のビルドから反映されます。
4. 画面上の保存ボタンから `part-01-xxxxxxxxxxxx.tsv` のような名前のファイルを保存し、**ファイル名を保って**担当者に返します。絞り込んだ状態でも担当内の判定済みの全行が入ります。`assignments/` は照合用の一覧です。自動保存に頼らず作業途中でも TSV を手元に残してください。

| 担当 | 最初〜最後の案 | 検査通過 | 警告あり | 計 |
| --- | --- | ---: | ---: | ---: |
| part-01 | GJ000004〜GJ002697 | 267 | 185 | 452 |
| part-02 | GJ002699〜GJ004775 | 300 | 152 | 452 |
| part-03 | GJ004776〜GJ006660 | 315 | 137 | 452 |
| part-04 | GJ006661〜GJ009411 | 293 | 158 | 451 |
| 合計 | | **1,175** | **632** | **1,807** |

初期判定は試作を作るための AI による画像照合を含みます。初期値のままの行や空欄から人の確認済み件数は算出できません。試験の目的、受領者、文字対応表の版と対象範囲を共有してください。メモに住民の情報や実際の帳票を入れないでください。検証用の一時ファイルは `work/` 以下に置きます。

## ビルドする人へ

リポジトリのルートで実行します。入力を揃える手順と必要なコマンドは [基準版](mincho-ofl.md) と共通です。基準版を作成済みなら同じ `work` と `run` を指定して自治体試作のコマンドから始めます。生成先には新しいディレクトリを指定します。

```bash
work=work/bunsen-mincho-ofl
mkdir -p "$work"
run=$(mktemp -d "$work/candidate.XXXXXXXX")
bash scripts/build_bunsen_mincho_ofl.sh "$work/inputs" "$run/dist"

pilot="$run/civic"
bash scripts/build_bunsen_mincho_civic.sh --jobs 4 --groups 4 \
  "$run/dist" "$work/inputs" "$work/references" "$pilot"
(cd "$pilot/dist/BunsenMinchoOFL-Civic-v0.007" && sha256sum --check --quiet SHA256SUMS.txt)
(cd "$pilot/GJ-Review" && sha256sum --check --quiet SHA256SUMS.txt)
```

- 実行時に行政文字の照合資料を取得します。準備済みの資料・Python 環境を使う場合は `--offline` を付けられます。外部フォントを読み込む処理はローカルで完結します。
- `--jobs` は組み立てと再配置の並列度、`--groups` は分担数です。`--raster` は OFF5 対応の FreeType 2.15 以降を読み込む環境でのみ指定できます。省略しても輪郭、横縦メトリクス、文字対応、組版を照合します。
- 成果物は `$pilot/dist/BunsenMinchoOFL-Civic-v0.007.zip`、校正用は `$pilot/GJ-Review.zip` です。後者には校正用画像、手順、担当範囲、初期判定、由来を収録します。作業中のメモを含む判定票で再生成する場合は、受け渡し前に記載内容を点検してください。
- 作業ディレクトリには部品照合の `readings/`、初案の `initial/`、再検査の `proof/`、使用した `decisions.tsv` が残ります。各段階の `summary.json` に入力・出力のハッシュと件数を記録します。

### 返却票を取り込み、再ビルドする

以下の Python コマンドは [requirements-replay.txt](../../scripts/glyph_lab/requirements-replay.txt) を入れた環境で実行します。受領したファイルだけを `$run/returns/` に集めます。1 担当からでも取り込めます。

```bash
export PYTHONPATH="$PWD/scripts/glyph_lab"
export OPENBLAS_NUM_THREADS=1 OPENCV_FOR_THREADS_NUM=1
python -m noto_bunsen.components gj-merge \
  "$work/inputs/acgjm.ttf" "$pilot/proof" "$pilot/decisions.tsv" \
  "$run/merged" "$run/returns/"*.tsv --assignments "$pilot/GJ-Review"

bash scripts/build_bunsen_mincho_civic.sh --jobs 4 --groups 4 \
  --reuse "$pilot" --decisions "$run/merged/gj-merged.tsv" \
  "$run/dist" "$work/inputs" "$work/references" "$run/revised"
```

- `gj-merge` は全票を同じ初期判定と比較し、変更分だけを統合します。返却のない担当は元の判定を維持します。同じ字に異なる変更があれば文字図形名を列挙して停止します。メモだけの競合も対象です。内容を見直してから統合をやり直します。
- `--assignments` は元の校正フォルダを指定します。ファイル名と担当範囲、初期判定の行の脱落、入力列、署名を検査します。全件票や差分だけの票を明示的に統合する際はこの引数を省略します。どちらでも古い署名、重複行、警告のある案の採用は拒否します。
- `--reuse` は同じ校正案で判定だけを変える場合に限ります。部品・輪郭・規則の変更後は [部品の検査手順](mincho-components.md) に沿って案から作り直します。採用から外すと該当スロットは追加明朝由来の字形に戻ります。
- 変更箇所と根拠を確認したうえで、共有する採否とメモを [gj-reviewed.tsv](../../scripts/glyph_lab/noto_bunsen/mincho/civic/gj-reviewed.tsv) に反映します。個別の返却ファイルはコミットに含めません。

### 統合後の検査と文書用 TTF

```bash
pkg="$pilot/dist/BunsenMinchoOFL-Civic-v0.007"
cargo run -p moji-kage-cli --locked --release --bin moji-kage -- \
  verify-font --font "$pkg/BunsenMinchoOFL-Civic-OFF5-Regular.ttf" --json "$run/off5.json"
python -m noto_bunsen.mincho.civic subset "$pkg" "$run/doc" \
  --figures MJ006373 MJ031204 GJ007765 GJ007770
# FreeType が OFF5 に対応した環境で追加実行
python -m noto_bunsen.mincho.civic raster "$pkg"
```

文書の UTF-8 テキストを使う場合は `subset` に `--text-file` を指定します。IVS は基底文字と組にして渡します。未対応入力、異体字セレクターの脱落、変換後の組版の不一致はエラーにします。ローカルのテキストを使い、個人情報の含まれるデータを共有しないでください。

## 読み方と検査実績

- 2 面の 65,436 ＋ 9,422 スロットから、共通の欠字記号と空白だけをまとめて 74,856 グリフにしました。面内の GID と統合先は `DATA/gid-map.json`、文字図形名と入力は `DATA/administrative.tsv`、採用レシピは `DATA/gj-parts.jsonl` で追跡できます。全 68,549 図形の統合先 GID は互いに異なります。
- 007 の試作では 74,858 スロットの輪郭と横縦メトリクス、両面の入力 79,904 ＋ 9,422 件（重複を除くと 89,324 件）の横組み・縦組み計 178,652 回、旧 JIS 形への切り替え 320 回を確認します。件数の詳細は `QA.json` を参照してください。FreeType 2.15 で 24 と 128 ppem の 149,716 件も比較しました。
- 同じ仕様での再現時は `QA.json` の `proof`、`decision_sheet`、`revision`、`fonts` を比較します。判定を差し戻した 4 件の輪郭だけが変わり全入力経路が維持される往復試験も実施しました。実機の印刷や PDF 生成・再表示、アプリケーションごとの IVS と縦組み、全字形の人による校正は別の確認項目です。

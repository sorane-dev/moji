# 既知字での書体変換と輪郭復元

[文選の3書体と太さの作り方](FAMILIES.md) に、v0.13.0の書体名、見本、技術記事、再現・検査手順をまとめました。

- **文選明朝**（旧Duo）は、標準400の輪郭を保ちながら細い側と太い側へ点を動かします。本文向けの通常版とヒントを残した画面版があります。
- **文選KAGE明朝・文選KAGEゴシック**（旧Pan-CJK）は、MJ・GJ・EXの広い範囲を同じ太さの軸で組める2書体です。

### 旧版の測定と経緯

[広域軽量版 v0.12.0](PAN_COMPACT.md) は明朝123.67 MB、ゴシック118.04 MBです。各OTCにMJ・GJ・EXの3面と太さ300〜700の可変ウェイトを収録しました。

[小さい表示とヒント](HINTING.md) では、実寸の本文と、同じ基底文字から選べる異体字の表示を調べています。
[PDFの太さと文字抽出](PRINTING.md) では、PangoとChromeで印刷時のウェイトと異体字を検査する方法を説明しています。

![文選明朝の広域軽量版で組んだ本文とMJ、GJ、EXの字形](samples/bunsen-mincho-pan-compact.png)

![文選ゴシックの広域軽量版で組んだ本文とMJ、GJ、EXの字形](samples/bunsen-gothic-pan-compact.png)

[文選明朝 二面版 v0.11.0](COMPACT.md) の可変OTCは軽量版が72.31 MB、ヒント付きの画面版が93.21 MBです。収録文字・異体字・可変ウェイトを維持しています。

[フィットギャップのローカル比較](FIT_GAP.md) では、Duo・KAGE版の差やヒントの効果を小さい文字の本文と拡大図で確認できます。

![文選明朝 二面版 軽量版を使い本文、異体字、GJを5ウェイトで組んだ見本](samples/bunsen-mincho-duo-compact.png)

文選 v0.10.0 の導入・再ビルド・配布物の検査方法は [リリース手順](RELEASE.md) を参照。以下は探索段階の記録。

試作は[明朝MJのKAGE版とゴシックの検証記録](PAN_MJ.md)を参照。実フォントの見本、字母の内訳、学習・検査の手順をまとめた。

[画像からKAGE定義を戻す実験](INVERSE.md)では、既知のMJで13条件を試し、GJの筆端と部品の置き換えを検査しました。部首を分けた場合と、既知部品を未知の親字で再利用できる場合の違いも確認できます。

2026-12-23 の issue #133 実験。明朝画像からゴシックを予測する場合と、与えた画像のまま静的な輪郭を作る場合を別々に測る。後者は書体設計の評価には使わない。出力先はローカル実験用。仮符号を割り当てた OTF はメモリ上で評価し、公開カタログや配布フォントには混ぜない。

## 再実行

リポジトリ直下から Rust、Vulkan、Python 3.12、Potrace 1.16 を使う。今回の原資料は次のとおり。

- `work/type-lab/sources/fonts/Noto{Serif,Sans}CJK-Regular.ttc` の日本語フェイス、`work/type-lab/sources/ipamj-reference-font/ipamjm.ttf`、`~/.local/share/ibisOffice/fonts/ACGJMincho/acgjm.ttf`
- `work/issue-133/inverse/radicals.tsv` と `work/issue-133/inverse/paired-v1/frozen-split.json`。ない場合は `work/issue-133/Unihan-17.0.0.zip` と `work/type-lab/sources/glyphwiki/dump_newest_only.txt` から生成する。原資料の版と利用条件は [ソース台帳](../../docs/sources.md) を参照。
- 文選明朝 v10、文選ゴシック v7、GJ-2026-12-21.2 の KAGE 定義。ビルド済みのリリース版に対する評価は別途必要。

```bash
uv venv --python 3.12 work/issue-133/lab-env
export PYTHON=work/issue-133/lab-env/bin/python
uv pip install --python "$PYTHON" numpy==2.5.5 scipy==1.18.1 freetype-py==2.5.1 pillow==13.0.0
# システムの potrace または POTRACE で指定した実行ファイルを使う
scripts/glyph_lab/run.sh work/issue-133/new-run
```

既存環境では次の設定で保存済み重みから再評価できる。

```bash
export PYTHON=work/issue-133/outline/env/bin/python
export POTRACE="$PWD/work/issue-133/outline/usr/bin/potrace"
export LD_LIBRARY_PATH="$PWD/work/issue-133/outline/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
scripts/glyph_lab/run.sh work/issue-133/lab test
"$PYTHON" scripts/glyph_lab/test_lab.py
```

変更を比較する際は新しい出力先で `prepare train select` を実行する。入力と分割を再利用するときは `train select` から開始できる。検証結果に基づいて条件を決めたら `test audit` を実行する。各ステージは同じ名前の実験ファイルを更新する。シェル引数の省略時は順に全ステージを実行する。テスト結果を見て再設計する場合は新しい最終評価群を用意する。

## 評価設計

- Unihan の一次部首番号の末尾が 0 の字をテスト、1 を検証、残りを学習に割り当てる。Noto は U+3400〜U+9FFF の候補から固定シードで抽出し、同じ書体の同一マスクを除外。MJ は前回の部首分離、3〜23画の既知字を再利用。両集合を通して符号位置の区画重複を検査する。異体字系列すべての分離までは保証しない。
- 学習は Burn wgpu、FP32、バッチ64。128×128 の濃淡画像を 4×4 ごとの16チャネルに並べ替え、スキップ接続付きの小型 U-Net で差分を予測する。学習ラベルは濃淡または輪郭からの符号付き距離（約±4pxで打ち切り）。Noto 6周を共通の初期重みとし、文選は各10周、Noto の距離場はさらに3周。追加学習は重みを引き継ぎ、AdamW は再初期化する。
- 各方式の初回、偶数回、最後の重みについて、平滑化とコントラストを検証群で選ぶ。位置平均は入力を上下左右の各軸で0または2pxずらした4通りの推論を元の位置で平均する。比較用に上下方向の線幅調整量も検証で選ぶ。暫定選択指標は平均濃淡 IoU から、構造不一致率の0.1倍と独立領域消失率の0.5倍を引く。重みは実験用の仮定。
- 各方式の上位候補を Potrace で輪郭化し、Rust の `moji-kage-font` で静的 CFF/OTF に変換、FreeType でヒンティングなしで再描画して検証群で選択する。結果は `*-eval/selection.json`、選択後の比較は `*-eval/test.json`。重みと入力は SHA-256 で検査する。
- 濃淡 IoU は墨の最小値の総和を最大値の総和で割った値。構造不一致は濃度128以上の黒の8連結成分数か白の4連結の穴数が目標と異なる字。消失は目標の独立した黒領域のうち一つでも予測の黒と重ならない字。低解像度での閾値付近の変動も数える。KAGE の P0 検査、異体字識別の正誤とは異なる。
- GJ の直接トレースは acgjm を入力と照合先に使う。入力解像度ごとに濃淡を2倍補間して輪郭化。現行 KAGE と同じ OTF 生成・描画条件で24/48/128/256pxを比較する。全サイズで構造不一致・領域消失・枠外の墨がなく、各 IoU が現行以上の例を `preserved` として記録する。ゴシックの独立した正解はないため、書体変換は現行定義をゴシックで描いた画像との整合性だけを測る。

## 初回結果

Radeon VII で Noto 16,384 字 × 6 周が223秒（約441例/秒）。5回の学習・追加学習の合計は約442秒。GPU 全体の VRAM 使用量は初回学習中の0.5秒間隔サンプルで最大1,328 MiB。単一シードでの結果。

|検証で選んだ方式|テスト字数|線幅調整 IoU|生成 OTF IoU|線幅調整の構造不一致|生成 OTF の構造不一致|
|---|---:|---:|---:|---:|---:|
|Noto 明朝→ゴシック、濃淡・4位置平均|512|0.632|0.716|339|323|
|文選明朝→ゴシック、濃淡の追加学習|96|0.714|0.873|53|60|

文選の距離場は0.863、4位置平均は0.874（構造不一致55字）。後者は検証で濃淡単独を上回らなかった。IPAmj 入力ではテスト0.686。IPAmj でも8周追加学習した別試行は検証で0.678→0.700、構造不一致59→65字。

GJ 2,709字で現行ゴシックとの一致は文選明朝入力0.812、acgjm 入力0.785。直接トレースの4サイズ通過は128px入力851字、256px入力1,233字（一般1,180字、崩し字候補53字）。24pxでの独立領域消失は後者でも25字。これらは自動採用の判定には不足する。次は局所的な画の間隔と接続の保持、線端と角の形状を教師に追加し、同じ書体内での入力と外部書体の入力を分けて検証する。

初回の `work/issue-133/lab/summary.json` に集計、`mj-eval`、`noto-eval`、`gj` の各 `comparison.png` に比較例を置いた。原資料の輪郭や派生物の利用範囲は公開前に個別に確認する。

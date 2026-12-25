# 文選の字母を検証する　issue #133

[公開版と二面版の手順](RELEASE.md) には検査済みフォントの再現方法を記載した。以下は2026-12-24（日本時間）の公開前のローカル試作。今回の成果物は `work/issue-133/switch-book/` にある。`switch/` は一つ前の実験と共通の作業データを保持している。配布中の v0.9.0 とシステムにインストールした書体は変更していない。

## 見る場所

| パス（`switch-book/` からの相対パス） | 確認できる内容 |
| --- | --- |
| `collections/BunsenVariants.html` | 旧版とKAGE版の異体字、太さの変更、同形の49組。オフラインで開ける |
| `collections/BunsenProof.html` | 実フォントのサブセットで本文を縦組み・横組み。MJ、GJ、EXの混植と学習補正の比較 |
| `collections/{Mincho,Gothic}/Bunsen{Mincho,Gothic}Proof-VF.zip` | 書体ごとに1本のOTC。明朝のMJ面はKAGE版。各ZIPに字母の台帳 `sources.tsv`、ライセンス、検証値を同梱 |
| `ofl-candidates/BunsenMincho{Kage,Blend}-MJ-{Regular,VF}.zip` | MJ単体の標準400、可変300〜700。BlendはNoto併用 |
| `collections/Flow/BunsenMinchoFlow-MJ-VF.zip` | 学習による輪郭補正を試す明朝MJ単体 |
| `review/{MJ-KAGE.tsv,same49.tsv,summary.json}` | 2時点のGlyphWikiから再描画した結果、同形組の符号列と定義名、測定値 |
| `recipes/models.json` | 使用した重み、学習記録、処理条件のダイジェスト。保存先は `recipes/models/` |

実験用サーバーのルートは `work/issue-133/switch/serve/`。旧版の見本は `switch/weights-before-book/` に退避し、`serve/fit-gap/weights` は今回の見本に接続した。サーバー停止後はリポジトリ直下で次を実行する。

```sh
python3 -m http.server 8733 --bind 127.0.0.1 --directory work/issue-133/switch/serve
```

- [異体字の拡大](http://127.0.0.1:8733/fit-gap/weights/variants/?zoom=1&w=400) の上段は文選明朝 v0.9.0。下段左では「田」の下を左へ払う。
- [組版見本](http://127.0.0.1:8733/fit-gap/weights/text/) は左がKAGE版で、右側の書体を切り替えられる。
- [字母を比較](http://127.0.0.1:8733/fit-gap/weights/?mj=1) では従前のIPAmj試作も比較対象として表示する。`serve/` 全体の公開や再配布は避ける。配布を検討する単位は個別に確認したZIP。
- [全書体](http://127.0.0.1:8733/fit-gap/weights/?style=Both) の明朝MJの既定値はKAGE版。ビューアでGID指定に使う一時的な私用符号はデスクトップ版に加えていない。

## 字母と権利関係

| 面 | 明朝 | ゴシック |
| --- | --- | --- |
| MJ | 文選 v0.9.0 のKAGE由来 65,466、GlyphWiki直接描画 1 | 文選 38,250、Noto Sans 27,217 |
| GJ | 追加文字行政事務標準明朝 9,420 | 文選 5,837、同明朝から書体変換 3,583 |
| EX | 文選 46,169、Noto Serif 4,832 | 文選 45,718、Noto Sans 5,283 |

各書体の3フェイス合計は125,895スロット。空白4と `.notdef` 3を除くと125,888字形。縦書き専用字形、同じ符号に対応する別面の字形、GJの私用領域などを含む。GJの9,421には空白1を含める。先行の2,709字形は全整数ウェイトで維持し、フィットギャップの2,706字は従前の計測値と一致した。ゴシックGJには全字を照合できる教師書体がなく、変換先としての字体の妥当性には確認が残る。

- 字母の入口は[文選 v0.9.0](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.9.0) と同梱の権利表示、[GlyphWiki](https://glyphwiki.org/wiki/jmj-059401) のダンプ、[デジタル庁](https://www.digital.go.jp/policies/local_governments/character-specification) の acgjm-20260818（OFLの条件を選択）、[Noto Serif](https://github.com/notofonts/noto-cjk/blob/main/Serif/LICENSE) と [Noto Sans](https://github.com/notofonts/noto-cjk/blob/main/Sans/LICENSE)。KAGE版の明朝にも、太さを予測するためにNoto Serifで学習したモデルを使う。
- [Unicodeの利用条件](https://unicode.org/copyright.html) と [フォントFAQ](https://unicode.org/faq/font_keyboard.html) はコード表PDFからのフォントデータ抽出と製品利用を制限している。[IVDの登録テキスト](https://www.unicode.org/ivd/data/2026-08-03/) は符号列とMJ番号の対応確認に使った。PDF由来の字形は使っていない。
- [IPAフォントライセンス](https://opensource.org/license/ipa) の条件を考慮し、以前のIPAmj画像復元版は内部比較に限った。MJのKAGE版とNoto併用版は `pan_open.py` で入力から分離した。第三者比較用の識別子やスコアを、配布候補の輪郭や学習画像として使わない。
- フォント本体の配布候補は [SIL OFL 1.1](https://openfontlicense.org/open-font-license-official-text/)。原典の著作権表示、予約フォント名、各素材の条件を個別に確認し、`NOTICE.txt`、`OFL.txt`、`LICENSES/` と併せて扱う。フォントと素材・比較データはそれぞれに適用される条件がある。

## データから分かったこと

`U+2B9E4 U+E0102`（MJ059401）は従前の公開パッチにより `u2b9e4-ue0103`（MJ059402と同じ参照先）に置き換わっていた。この一字だけ `jmj-059401` に戻し、`mincho-v10-bunsen`、`bunsen-aesthetic` と `--finish book --finish-feet --finish-crossbar` で2,000pxに描いた。その後、ほかの字と同じ手順で輪郭とウェイトを求めた。3種類のMJ試作で、直前の試作から変更したCFFとCFF2の文字プログラムはGID 59353だけ。公開パッチそのものには手を加えていない。

| 検査 | 結果と読み方 |
| --- | --- |
| 字母の保持 | KAGE版の標準400、65,467字形。採用字母と完成フォントの濃淡の重なりは128px平均99.36%、24px平均96.01%。字母をどれだけ再現したかの測定 |
| IVD | Moji_Johoの11,392符号列すべてが引ける。11,390個のGIDに対応し、全件に `jmj-` 定義あり。U+535AとU+2B9E4にまたがる重複を含む |
| 再描画 | 登録分を含む59,129件を比較。58,481件はMJ名、648件は対応が一意な単一符号からの参照。2026-12-22版の定義で描いた256pxの平均の重なりは98.59%。同一系統の字母で、公式なMJ適合率を表す値ではない |
| 異体字 | MJで同一親文字を持つ16,962組のうち、標準400・128pxで同じ画像だったのは49組。従来の静的な文選から増えた同形組は0。49組はパッチを外して2,000pxで描いても同形で、8組は双方にMJ登録がある |
| 可変軸 | 両OTCの元になる6フェイスで300〜700の全整数を検査。100,962,176字形・ウェイトで検出した輪郭交差は0。整数1刻みの小さな面積逆転、点の合流、太りの弱さ等は `cosmetic_flags` に別記。代表ウェイト5点と全整数の判定を区別した |
| 組版 | 各書体145,470キーを横・縦の両方で検査。単体版とOTCで一致。MJのソフトハイフンに対するHarfBuzzの処理も元どおり |

ダンプはファイルのSHA-256で固定した。リリース作成スクリプトの日付定数だけでは実際に採用された全定義を特定できない。12月14日相当のダンプと12月22日のダンプで全件を別々に測った。前者で90%未満だった228件は後者で全件90%以上になった。後者の90%未満2件（MJ022683、MJ022684）は前者で90%以上。字形ごとに都合のよいダンプを選ぶ処理はしていない。

### 機械学習の位置付け

太さ推定に加え、KAGE由来の字形をNoto Serifに近づける変形量を学習した。Radeon VIIで学習12,288件、検証1,024件。残した20部首の1,280件をテストした。第10エポックを採用し、輪郭や穴の保持を検査した後に45,539字形で補正を使った。未学習の部首では128pxの平均が50.42%から54.24%に上がり、833件が改善、84件が悪化、363件が同じだった。

別途、IPAmj明朝を最終比較にだけ使った。3試作に共通する60,779件での重なりはKAGE版50.75%、Noto併用版51.66%、輪郭補正版52.42%。補正版はKAGE版に対し30,713件で増加、11,615件で減少し、3,343件は5ポイント超低下した。別書体との類似度には書風と位置の差も出る。品質の判定に単独では使わない。

補正を弱める別実験は前の試作で実施した。追加のGPU推論25,152件から信頼度を推定した。独立の2,048件で5ポイント超の悪化は18件から13件に減ったが、平均が54.01%から53.90%に下がり、事前の許容幅を超えた。両方の学習実験は既定のMJ面には採用していない。

### MJ番号と異体字列を別々にたどる

`review/IVD-routes.tsv` は、2時点の各11,392符号列について、GlyphWikiの `jmj-xxxxxx` と `uXXXX-ue01xx` をそれぞれ公開パッチなしで描画したもの。256px、標準400、同じ仕上げと部品プロファイルで比べた。両経路とも欠落は0件。両日とも10,457件は同じ定義へ到達し、7件は別名で定義本文が共通、928件は別定義だった。濃淡が一致したのは10,465件。重なりが90%未満だったのは12月14日版429件、12月22日版427件だった。

現在の試作に1ポイント超近いのはMJ名の経路が711件と709件、異体字列の経路が各1件だった。唯一の逆転はMJ019707（U+7C34 U+E0101）。既存の `data/public-kage-patches.json` が参照先を `u7c34` に指定しており、異体字列の経路と一致する。`jmj-` は文選の再現に適した第一候補だが、両経路の違いだけでどちらが正しいかは判定できない。

「蔗」では、MJ022683が `koseki-359410` から `u8517-var-001` に移り、MJ022684は `u8517-ue0101` 内の部品が `u5eb6-itaiji-001@7` から `u2f88d` に変わった。今回のフォントはどちらも文選 v0.9.0 に従った。ダンプの改訂による差と、輪郭復元で生じた差を区別する。

## 実行の手引き

下記はこのワークスペースの固定済み資料と学習済み重みを使う。`work/` はGit管理外。別の環境では同じファイルを準備する。`pan_plan.py`、`pan_direct.py`、`pan_snapshot.py`、`pan_recipe.py` に入力の検査がある。ソース、版、重み、出力先を混ぜない。新しいツールやデータで再生成するときは別ディレクトリを使う。バイナリ照合で差が出たら原因を調べ、既知のチェック値を結果に合わせて緩めない。

### 実験環境

```sh
lab=scripts/glyph_lab
work=$PWD/work/issue-133
d=$work/lab2
prev=$work/switch
sw=$work/switch-book
pan=$sw/pan
py=$work/outline/env/bin/python
ots=$d/ots/usr/bin/ots-sanitize
bin=$PWD/target/release/examples
export PYTHONPATH="$PWD/$lab:$prev/pan/shape-env:$d/geometry-env:$d/pathops-env:$d/flow-env:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="$d/ots/usr/lib/x86_64-linux-gnu:$work/outline/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
export POTRACE="$work/outline/usr/bin/potrace" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export WGPU_BACKEND=vulkan
# 検証機のRadeon VIIではRADVを明示した
export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
ivd=$pan/evidence/IVD_Sequences.txt
dump=$sw/originals/glyphwiki/dump_newest_only.txt
model=$d/motion/projected/epoch-026.bpk

cargo build --locked --release -p moji-kage-cli --bin moji-kage \
  --example fit_gj --example glyph_style_masks --example glyph_mj_reference
cargo build --locked --release -p moji-kage-ai-cli --features moji-kage-ai/wgpu --example glyph_probe \
  --example glyph_motion --example glyph_transfer --example glyph_warp --example glyph_lab_otf
```

環境はRust、Python 3.12、Vulkan、Potrace、FreeType、HarfBuzz、OpenType Sanitizerを使う。`dump_all_versions.txt` を `dump_newest_only.txt` と同じ場所に用意する。重みは `recipes/models/lab2/motion/projected/epoch-026.bpk` にも保存した。

### 明朝MJを再作成する

新しい出力先で実施する。以下の明朝KAGE版はIPAmj照合のための `switch/pan/plan-MJ.json` を使わずに作る。

```sh
root=$work/rebuild-book/kage
"$py" "$lab/pan_open.py" "$root" prepare "$sw/base/BunsenMincho-PanCJK.otc"
g++ -O3 -Wall -Wextra -std=c++17 "$lab/pan_verify.cc" \
  $(pkg-config freetype2 --cflags --libs) -o "$root/pan/pan_verify"
"$py" "$lab/pan_open.py" "$root" trace
"$py" "$lab/pan_predict.py" "$root" Mincho MJ "$model"
"$py" "$lab/pan_axis.py" "$root" Mincho MJ
"$py" "$lab/pan_repair.py" "$root/pan/Mincho/MJ"

direct=$work/rebuild-book/pan/evidence/unpatched
"$py" "$lab/pan_direct.py" capture "$direct" "$dump"
"$py" "$lab/pan_direct.py" restore "$root" "$direct" "$ivd" "$model"
"$py" "$lab/pan_font.py" "$root" Mincho MJ --edits direct
"$py" "$lab/pan_font.py" "$root" Mincho MJ --variable --edits direct
"$py" "$lab/pan_guard.py" "$root" Mincho MJ --workers 3 --label integer
"$py" "$lab/pan_fix.py" "$root" Mincho MJ
"$py" "$lab/pan_font.py" "$root" Mincho MJ --variable --edits direct fixed
```

Noto併用版は別の `root` で `prepare` の末尾に `"$d/motion/teacher/NotoSerifCJKjp-VF.otf"` を加える。`LICENSE` も同じディレクトリに置く。`pan_repair.py` の直後に次の手順を加え、以降の `--edits direct` を `--edits separated direct` にする。

```sh
"$py" "$lab/pan_open_extra.py" "$root"
"$py" "$lab/pan_extra.py" "$root" motion "$model" --group MJ --inputs exclusive-camera --output exclusive
"$py" "$lab/pan_font.py" "$root" Mincho MJ --edits exclusive
"$py" "$lab/pan_variants.py" "$root" plan
"$py" "$lab/pan_extra.py" "$root" motion "$model" --group MJ --inputs variant-camera --output variant-motion
"$py" "$lab/pan_variants.py" "$root" merge
```

### 実フォントでの検査と単体ZIP

```sh
fonts=$root/pan/Mincho/fonts
"$py" "$lab/pan_layout.py" "$root" "$fonts/BunsenMinchoStudy-MJ.otf" "$fonts/BunsenMinchoStudy-MJ-VF.otf"
"$py" "$lab/pan_identical.py" "$root" Mincho MJ
"$py" "$lab/pan_identical.py" "$root" Mincho MJ --variable
"$py" "$lab/pan_registry.py" "$root" "$ivd" "$dump"
"$py" "$lab/pan_open_check.py" "$root"
"$py" "$lab/pan_web.py" "$root" Mincho MJ --desktop
"$py" "$lab/pan_guard.py" "$root" Mincho MJ --workers 3 --label passed
for opt in '' --variable; do
  "$py" "$lab/pan_package.py" "$root" "$sw/source/BunsenMincho-PanCJK-OTC-v0.9.0.zip" \
    "$work/rebuild-book/ofl-candidates" --ots "$ots" $opt --terms "$d/motion/teacher/LICENSE"
done
```

今回の仕上げ変更では前試作の不変部分を再利用し、`pan_delta.py` でCFF/CFF2の共有辞書、字順、他テーブルと全GIDのバイトコードを照合した。いずれの工程も追試した候補のSHA-256を保存する。`pan_guard.py` の `--stride` や `--geometry` を粗くした試験は配布検査に使わない。

### 学習をやり直す場合

`pan_refine.py capture` に渡すのはNoto併用作業領域、`radicals.tsv`、新しい学習出力先の順。`pan_warp.py` で局所変形の教師を生成した。GPUの利用は `gpu_observe.py` が各プロセスのDRMエンジン時間を採取する。シードを固定してもGPUでの学習結果には差が出る可能性がある。

```sh
exp=$work/rebuild-book/pan/refinement
"$py" "$lab/pan_refine.py" capture "$sw/libre" "$work/inverse/radicals.tsv" "$exp"
"$py" "$lab/pan_warp.py" "$exp"
"$py" "$lab/gpu_observe.py" "$exp/warp-drm.jsonl" --run "$bin/glyph_warp" \
  --device wgpu --input "$exp/train/src.raw" --labels "$exp/train/flow.f32" \
  --out "$exp/warp" --epochs 14 --samples 12288 --batch 64 --lr .0013 --seed 413307
```

`pan_flow_font.py` は5、7、10、14エポックのモデルを各3設定（`.78 .20 4`、`.96 .85 3.5`、`1.08 1.1 2.8`）で検証し、採用条件を記録してから `--test` を実行する。`pan_full.py` は `prepare`、`estimate`、`initialize`、`run`、`merge` の順で全字に広げる。`pan_flow_check.py` で不採用字の保持を含めて検証する。信頼度推定の比較実験は `pan_confidence.py` の `reserve`、`jitter`、`measure`、`select`、`test` で再現できる。

### 現行の証跡と見本

下記は既存の6面、モデル、2時点のダンプ、比較実験の結果がそろった作業領域での検査。`pan_replay.py` はゴシック変換用の訓練データをKAGE定義とNotoから再構成して照合する。`pan_recipe.py` で学習モデルと記録を保全する。`pan_family.py` は検査済みのフェイスだけをOTCにする。元のフォント名、GIDごとの入力、全字のレイアウト、梱包後のハッシュをチェックする。

```sh
"$py" "$lab/pan_expansion.py" "$sw"
"$py" "$lab/pan_expansion.py" "$sw" --extended
"$py" "$lab/pan_snapshot.py" "$sw"
"$py" "$lab/pan_ivs_routes.py" "$sw"
"$py" "$lab/pan_alias.py" "$sw" "$dump" --named
"$py" "$lab/pan_recipe.py" "$sw"
"$py" "$lab/pan_review.py" "$sw" --external
"$py" "$lab/pan_compare.py" "$sw" variable --with-collections --with-flow
"$py" "$lab/pan_proof_ivs.py" "$sw" --ots "$ots"
"$py" "$lab/pan_text.py" "$sw" --ots "$ots"
"$py" -m unittest discover -s "$lab" -p 'test_*.py'
```

`--external` は既存スコアの後集計だけを追加する。通常の再生成やKAGE検証にIPAmjとの照合は必要ない。`pan_compare.py` は内部での比較用なのでIPAmjを含む旧試作の環境を要する。`pan_proof_ivs.py` と `pan_text.py` が出力するオフライン見本は比較用の旧IPAmj試作を含まない。

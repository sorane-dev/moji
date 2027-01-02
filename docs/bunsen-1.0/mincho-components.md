# 文選明朝の部品認識と作字

[007 の基準版](mincho-ofl.md) ・ [GJ の分担校正と OFF5](mincho-civic.md) ・ [実装](../../scripts/glyph_lab/noto_bunsen/components/)

処理の境界を分けています。字形を読み取る段階では画像を使い、実際の作字では使用を認めたフォントの輪郭に戻ります。文字図形名は照合の鍵です。異なるフォントの GID や輪郭番号はそのまま流用できません。

| 工程 | 入力と出力 | 確認点 |
| --- | --- | --- |
| `recognize` | 描画から左右構造を読み、`structures.jsonl` と `read.tsv` を出力 | 衤・礻・示の区別や頭の点と縦画。認識器に正解の文字列を渡さない |
| `deconstruct` | Noto Serif CJK Regular または基準版の輪郭を部品に分解 | 正確に戻せるものを採用。構造表と輪郭、座標の台帳を分ける |
| `assemble` | 目的の構造と部品から見本フォントを作成 | 元の構成への復元、再描画後の読み直し、完成フォントとの比較 |
| `identify`、`harvest`、`compose` | 旁の同定、別の漢字からの採取、対象を除外した構成実験 | Noto の複数の地域面を通じて対象字からの採取を防ぐ。類似字や不確実な分割は保留 |
| `gj-match`、`gj-compose`、`gj-refine` | GJ の左右・上下配置を認識し、候補の作字と再検査 | 原字を参照して Noto から組み直し、全 GJ との取り違えを検査 |

書体・ウェイトを越えて再利用を試せるのは構造、対象とする部位、意図した画の違いです。切り出しや線幅の数値は Regular 400 用です。別ウェイトやゴシックにはドナーを選び直し、寸法、接筆、縦組み、画の過不足を再検査します。

## 局所検査の例

[基準版と校正画面](mincho-ofl.md) を作成した環境で `work` と `run` を引き継ぎます。各コマンドは新しい出力先を要求します。

```bash
export PYTHONPATH="$PWD/scripts/glyph_lab"
export OPENBLAS_NUM_THREADS=1 OPENCV_FOR_THREADS_NUM=1
reg="$run/proof/registry.tsv"
ofl="$run/dist/BunsenMinchoOFL-v0.007/BunsenMinchoOFL-Regular.otc"
noto="$work/inputs/NotoSerifCJK-Regular.ttc"
python -m noto_bunsen.components recognize "$ofl" "$run/read" --registry "$reg"
python -m noto_bunsen.components deconstruct "$ofl" "$run/read" "$run/base"
python -m noto_bunsen.components recognize "$noto" "$run/templates"
python -m noto_bunsen.components deconstruct "$noto" "$run/templates" "$run/donors"
python -m noto_bunsen.components assemble "$run/base" "$run/donors" "$run/roundtrip" --verify "$ofl"
```

`--target` を省略した上記の例で元の字形を戻せることを確認してから、指定箇所の構造を変更します。検証側で IPAmj を使う場合も輪郭の採取先は明示的に制限しています。適用範囲は個々のコマンドの `--help` と出力先の `summary.json` で確認してください。

### 旁の名前を推定する実験

面ごとの図形から濃度の分布と局所の方向を計算し、近いテンプレートを照合します。IDS は試験対象の選定と採点に使います。パラメーター調整に使った木・亻・口・氵と、次の評価群を分けました。

| 偏の群 | 比較対象あり | 先頭候補が IDS と一致 | 推定を提示 | 提示した中で不一致 |
| --- | ---: | ---: | ---: | ---: |
| 扌・女・訁・釒 | 2,716 | 2,676 | 2,431 | 6 |
| 土・火・石・日・月・糹 | 1,654 | 1,628 | 1,499 | 5 |

[Andrew West の IDS](https://www.babelstone.co.uk/CJK/IDS.HTML) の Unicode 16.0 版（`IDS.TXT` の SHA-256 は `cc2a0a97e6a51ed6ebe59870ef2af66e83f3c3c27387d79b4441bb2d791d78b1`）を使った集計です。対応するテンプレートが見つからない行は別集計です。この試験は左右構成の旁と IDS の符号位置の一致を測ります。GJ 全体や異体字の正答率を表しません。

```bash
python -m noto_bunsen.components benchmark "$noto" "$ids" "$run/test1" --groups 扌女訁釒
python -m noto_bunsen.components benchmark "$noto" "$ids" "$run/test2" --groups 土火石日月糹
```

## GJ の判定を直すとき

1. 追加明朝の文字図形名・符号・GID を照合します。変体仮名の記載がある 7 件と、目視で分けた崩し字等 154 件は保持します。残る 9,259 件で左右・上下に分けられるかを調べます。
2. 候補 3,243 件から、異なる供給元の部品を用いて 1,807 案を作成しました。輪郭の衝突、永続化後の描画、分割の再現性、160・256・384・512 ppem での連結や画の差を調べます。初案に対して部品修正 47 件、縦画補正 53 件、再配置 292 件を記録しています。各工程の件数には重なりがあります。
3. 全 9,420 件を相手に最近傍の原字、次点との距離、同じ画像になる別案を調べます。部品間隔は 512 ppem で 6〜27 px を通過域とし、局所と全体の検査を併用します。`proof/figures.tsv` で警告を確認し、原字・初案・校正案を同じ図形名で開きます。検査を通った 1,175 案を試作用に採用しました。警告が残る 632 案を含む 8,245 件は追加明朝をもとにした字形です。
4. 局所差は `gj_signs.py`、`gj_marks.py`、配置は `gj_balance.py`、個別の字形修正は `gj_adjust.py`、`gj_patch.py`、`gj_strokes.py` で扱います。対象名だけでなく軸・供給元・輪郭を確かめ、同系字や混同しそうな別字を一緒に比較します。警告を緩めて通すことはしません。
5. 部品を更新したときは `gj-refine` まで再計算します。署名は入力フォント・番号・符号・構成・加工指示・結果の輪郭を結びます。古い採用票でビルドが停止した場合は、新旧の `figures.jsonl` を照合し、変更された案をいったん採用から外して校正し直します。旧票の署名だけを差し替えると再確認を迂回するので避けます。
6. [判定票を統合](mincho-civic.md)した後、台帳と実ファイルを再度開き、狙った図形だけが変わったことを確認します。GID の比較には各面の対応表を使います。試作用の承認、目視での校了、実機での動作確認は区別します。

## 拡張認識と GJ 追加候補の検証（実験・オプトイン）

007 の既定再現と `gj-reviewed.tsv` の署名を保ったまま、精度と GJ 候補カバレッジを拡張するためのオプトイン経路を追加しています。

- **ソフト双線形ビニング（`--soft` / `--matcher soft`）**: `orientation.py` に分母 12 の完全整数 `int64` 双線形空間補間（512 次元）を追加しました。生距離が約 0.54 倍に縮小するため、校正済み閾値（`SOFT_LIMIT=28,000`・`SOFT_MARGIN=620`、GJ 部品側は `SOFT_LIMIT=17,300`・`SOFT_LOW=12,000`）を既定適用します。`benchmark --soft --prefer-unified` では互換漢字補遺より統合漢字を優先名にし、誤採用を増やさず保留を削減します。
- **連続 24×24 シフト許容＋局所 6×6 最悪パッチ検査（`fine.py`）**: 細線化を使わず整数平滑した 24×24×8 勾配マップで `±2 px` シフト許容照合と局所パッチ最大差を計算します。`gj_eval.audit(..., fine_limit=8400)` で微細な 1 点・1 画差を `"local"` 警告として検出します。
- **GJ 拡張探索・単独ドナー作字（`gj-match-ext`・`gj-compose-ext`）**: 通常の 2 部品探索に加え、単独 Noto 字形辞書（47,927 字）へのフォールバック、1 段階再帰の 3 部品探索（`⿰(L, ⿱(T,B))` 等）、未分割字に対する参照 TTF 閉輪郭グループ発見（認識専用、輪郭は出力へ持ち込まない）を実行します。`gj-compose-ext` は単独ドナーを `regional.piece` 互換の単調 2 ノット `axis="xy"` で配置し、輪郭幾何・4 サイズ検査・全 9,420 GJ 混同検査・局所パッチ検査を一括で通します。校正済み `SOFT_LIMIT=17,300` での実測では、GJ 全ペア候補が 3,243 件から 4,438 件（2 部品 3,340・単独 Noto 590・3 部品 337・参照輪郭分割 171）に増え、単独 Noto 590 件の作字で 264 件を作字・うち 86 件が全検査を無警告通過しました。
- **全字クロスフォント射影（`fit-projection`）**: `body.txt` の検証済み IPAmj↔Noto 対応から閉形式 Ridge 射影行列（`.npz`）を生成します。全字検索では Top-1 誤率を大きく減らす一方、半側切り出し部品には空間分布が異なるため転用せず、全字照合の Stage-1 用途に限定します。

```bash
python -m noto_bunsen.components benchmark "$noto" "$ids" "$run/bench-soft" --groups 扌女訁釒 --soft --prefer-unified
python -m noto_bunsen.components gj-match-ext "$noto" "$acgjm" "$run/gj-ext" --soft --standalone --three-part --vector-hints
python -m noto_bunsen.components gj-compose-ext "$noto" "$acgjm" "$run/gj-ext" "$run/gj-ext-proof" --jobs 4
```

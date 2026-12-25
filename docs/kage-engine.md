# Rust 版 KAGE Engine と基準フォント適合ループ

[構想](vision.md) と [設計方針](design.md) に基づき、既存の GPL v3 実装に依存しない**クリーンルーム Rust 実装の KAGE Engine** をワークスペース直下に構築した。あわせて、[IPAmj 明朝](sources.md)（`ipamjm.ttf`）および行政事務標準文字追加明朝（`acgjm.ttf`）を固定の比較ベンチマークに用いる定量評価・大域パラメータ最適化ループを整備し、輪郭の直接流用を一切行わずに明朝体グリフおよび TrueType フォントを生成できる基盤を実装した。

[文選KAGE明朝の固定3ウェイトを同じ原稿から生成する](static-weights.md) ・ [配布用OTCの可変ウェイトと書体名](../scripts/glyph_lab/FAMILIES.md)

以下の開発記録には、文選KAGE明朝・文選KAGEゴシックの当時の名称やプリセット名が登場する。

## ライセンスとクリーンルーム境界

| 対象 | ライセンス・方針 | 根拠・検証 |
| :--- | :--- | :--- |
| 独自コード（Rust クレート、スクリプト等）・設定・文書 | `MIT OR Apache-2.0` | リポジトリの [LICENSE](../LICENSE) とワークスペースの [Cargo.toml](../Cargo.toml) |
| KAGE 合成ロジック | クリーンルーム新規実装 | GPL v3 実装の閲覧・移植を禁止し、データ仕様と幾何モデルから独自実装 |
| 基準フォント（`ipamjm.ttf` / `acgjm.ttf`） | 評価・検証専用 | 輪郭・制御点の複製や字形別ルール追加は行わず、大域 32 パラメータの最適化とギャップ計測にのみ使用 |
| 依存クレート監査 | 必須コピーレフト 0 件 | `cargo metadata --format-version 1`（全 109 パッケージ中、必須 GPL/AGPL/LGPL/不明ライセンス 0 件; `r-efi` のみ `MIT OR Apache-2.0 OR LGPL-2.1-or-later` の選択型） |

## ワークスペース構成と処理パイプライン

```mermaid
flowchart LR
    Dump["GlyphWiki ダンプ (.txt / .tar.gz)"] --> Fmt["moji-kage-format (構文・部品展開)"]
    Fmt --> Eng["moji-kage-engine (geometry + mincho-v5 / gothic-v3)"]
    Params["MinchoParams / GothicParams (presets/mincho-v5.json, gothic-v3.json)"] --> Eng
    Eng --> Font["moji-kage-font (write-fonts TrueType 生成)"]
    Eng --> Eval["moji-kage-eval (DT Chamfer / IoU / SSIM / 内白 / IVS / 全件監査)"]
    Ref["基準フォント (ipamjm.ttf / acgjm.ttf / NotoSansCJKjp)"] --> Eval
    Eval --> Tune["bounded_pattern_search (結合座標・Powell 最適化)"]
    Tune --> Params
```

| クレート | 役割 | 主な技術要素 |
| :--- | :--- | :--- |
| `moji-kage-format` | `dump_newest_only.txt`・`dump_all_versions.txt`（`.tar.gz` / 隣接ファイル）からの推移的 `@N` 版履歴読込（`load_dump_with_history`）、基本筆画・修飾コード・部品参照（`99:` 11列 2軸伸縮含む）・ボックス変換の実解決キー循環判定付き再帰展開、`doc` 編集 AST | 単一アリーナ `MemoryGlyphStore`（最新版 `2,100,848` 行＋履歴 `@N` `166,742` 行＝計 `2,267,590` 行） |
| `moji-kage-engine` | `mincho-v5` 明朝・`gothic-v3` ゴシック・骨格の統一レンダラ（CLI / `/fit-gap/` / AI / WASM エディター共通）、`geometry.rs` 共通幾何カーネル＋`ribbon.rs` 共線畳み込み・内角カスプ切除、重なり除去（`boolean-ops`）、ラスタ化（`raster`） | `kurbo`・`linesweeper`・`tiny-skia` |
| `moji-kage-font` | KAGE 座標（`200x200` y-down）から EM 座標（`upem=2048, ascender=1802, descender=-246`）への変換と SFNT 出力 | `write-fonts`（`cmap` Format 4/12/14 IVS, `post` v2.0, `vhea`/`vmtx`） |
| `moji-kage-eval` | 基準フォントのラスタ比較（128px / 96px / 24px）、`RefDistanceField` 事前計算 Chamfer、ギャップ原因分類、`bounded_pattern_search`（結合ペア＋Powell 外挿＋`--scope weight-density`）、明朝・ゴシック全件監査、コンタクトシート生成 | `read-fonts`・`skrifa`・`tiny-skia`・`rayon` |
| `moji-kage-cli` | 単体描画（`render`）・評価（`eval` / `eval-gothic`）・最適化（`tune` / `tune-gothic`）・全件監査（`audit-all` / `audit-gothic`）・Web ビューア起動（`serve`）・静的出力（`export-site`）・TTF 生成（`build-font`）を提供する `moji-kage` CLI | `clap` |

### CLI の主な使い方

```bash
# 評価（612 字種 + IVS 20 ペア）
cargo run --release -p moji-kage-cli -- eval \
  --dump /tmp/moji-originals/glyphwiki/dump_newest_only.txt \
  --ipamj /tmp/moji-originals/ipamj-reference-font/ipamjm00601.zip \
  --acgjm /tmp/moji-originals/gj-reference-font/acgjm-20260818.zip \
  --out-dir /tmp/moji-eval/eval

# 大域パラメータ最適化（tuning 300 字で探索し holdout 300 字で汎化検証）
cargo run --release -p moji-kage-cli -- tune \
  --dump /tmp/moji-originals/glyphwiki/dump_newest_only.txt \
  --ipamj /tmp/moji-originals/ipamj-reference-font/ipamjm00601.zip \
  --acgjm /tmp/moji-originals/gj-reference-font/acgjm-20260818.zip \
  --out-dir /tmp/moji-eval/tune --rounds 5 --eval-size 96

# 全到達可能グリフ監査（IPAmj 60,783 字 + acgjm 9,421 字 + コホート別 summary.json）
cargo run --release -p moji-kage-cli -- audit-all \
  --dump /tmp/moji-originals/glyphwiki/dump_newest_only.txt \
  --ipamj /tmp/moji-originals/ipamj-reference-font/ipamjm00601.zip \
  --acgjm /tmp/moji-originals/gj-reference-font/acgjm-20260818.zip \
  --params presets/mincho-v5.json \
  --out-dir /tmp/moji-eval/full-scan-v5

# 全件監査結果のオンデマンド Web 比較ビューアを起動（--editor-dist で /kage-editor/ 連携も同時配信）
cargo run --release -p moji-kage-cli -- serve \
  --audit-dir /tmp/moji-eval/full-scan-v5 \
  --dump /tmp/moji-originals/glyphwiki/dump_newest_only.txt \
  --ipamj /tmp/moji-originals/ipamj-reference-font/ipamjm00601.zip \
  --acgjm /tmp/moji-originals/gj-reference-font/acgjm-20260818.zip \
  --params presets/mincho-v5.json \
  --editor-dist site/public/kage-editor \
  --host 127.0.0.1 --port 8787

# ゴシック体（gothic-v3 vs Noto Sans CJK JP）のライブ API ビューアを起動
cargo run --release -p moji-kage-cli -- serve \
  --style gothic \
  --audit-dir /tmp/moji-eval/full-scan-gothic-v3 \
  --dump /tmp/moji-originals/glyphwiki/dump_newest_only.txt \
  --ref-font /tmp/moji-originals/noto-sans-cjk-jp/NotoSansCJKjp-Regular.otf \
  --params presets/gothic-v3.json \
  --host 127.0.0.1 --port 8787

# Cloudflare Workers Static Assets 向けの静的バンドル出力（明朝 + ゴシック両書体一括出力時は --style both）
bash scripts/build_fit_gap_site.sh \
  --style both \
  --out site/public/fit-gap \
  --originals /tmp/moji-originals \
  --audit-dir /tmp/moji-eval/full-scan-v5 \
  --gothic-audit-dir /tmp/moji-eval/full-scan-gothic-v3 \
  --data-only

# 静的サイトをローカルでプレビュー（http://127.0.0.1:8787/fit-gap/ および /fit-gap/?style=gothic）
cargo run --release -p moji-kage-cli -- serve --static-dir site/public --host 127.0.0.1 --port 8787

# 学習済みプリセットを用いた本番 TrueType フォント生成（MJ/GJ 全字種分冊・AI カタログ・検証）
cargo run --release -p moji-kage-cli -- build-font \
  --style mincho --set all \
  --dump /tmp/moji-originals/glyphwiki/dump_newest_only.txt \
  --ipamj /tmp/moji-originals/ipamj-reference-font/ipamjm00601.zip \
  --acgjm /tmp/moji-originals/gj-reference-font/acgjm-20260818.zip \
  --ai-catalog crates/moji-kage-editor/public/gj-catalog.json \
  --params presets/mincho-v5.json \
  --remove-overlaps \
  --out /tmp/moji-eval/bunsen-mincho-v5-clean

# 生成済み TTF の SFNT / cmap / IVS / 全輪郭構造検証
cargo run --release -p moji-kage-cli -- verify-font \
  --font /tmp/moji-eval/bunsen-mincho-v5-clean/BunsenMincho-MJ.ttf
```

## 基準フォントとのフィットギャップ計測・改善ループ

評価コーパスは計 `612` 字種（IPAmj 調整用 `200`・IPAmj ホールドアウト `200`・acgjm 調整用 `100`・acgjm ホールドアウト `100`・主要代表字形 `12`）と、IVS 異体字ペア `20` 組で構成した。過学習を防ぐため、最適化ループは調整用 `300` 字（`tuning`）のみを参照し、未見の `300` 字（`holdout`）および代表字形で汎化性能を検証した。

### 反復ごとのアルゴリズム改善

1. **Iteration 0（初期クリーンルーム実装）**:
   - 基本的な明朝要素（うろこ・打ち込み・はね・払い・点）を実装した初期ベースライン。
   - 課題: 全体的に線幅が基準フォントより約 15% 細く（`ink_diff = -0.0326`）、重心が平均約 `2.5` KAGE 単位上方に偏位し、`ThinStart + Open` を右払い以外に誤適用した仮名・左払い画や、`VertSweep`（`7:`）の途中細りが見られた。
2. **Iteration 1（筆画合成ロジックの洗練）**:
   - `build_curved_centerline` に `curved_directional_half_w` を導入し、縦基準幅との二重縮小を解消。
   - `HeadShape::ThinConnect`（接続頭）が点・曲線始点で細らないよう分離し、右払い判定を「始点が細く終端が開放で右下方向へ十分に伸びる画（`pn.x > p0.x + 15.0 && pn.y >= p0.y - 5.0`）」へ限定、2 サンプルの払いの足（foot）を追加。
   - `VertSweep` に `straight_split` を導入して縦画部の太さを保持したまま曲がり開始位置から滑らかに抜き、`CornerTopRight`（`22`）を 3 点面取り屋根形状に、`OtsuCurve`（`4:`）と鉤手（はね直前 `10%` 膨らみ）を改善。
   - 課題: 手動初期値（`horiz_half_w=3.4` 等）が重め側へ振り切れ、`ink_diff` が `+0.0313` となったため自動最適化で全体バランスを調整する必要が生じた。
3. **Iteration 2（大域 32 パラメータ最適化 + `RightSweep` 先端調整）**:
   - `stroke_width_profile` の右払いを `t=0.88` ピーク・末端微減衰とし、`optimize.rs` の目的関数をハード IoU とソフト IoU の加重和（`0.35 * iou + 0.65 * soft_iou`）+ 最良方向への連続探索へ改善。
   - 4 ラウンドの最適化で目的関数が `0.42000 -> 0.47397` へ単調改善し、ホールドアウト指標が IPAmj・acgjm の双方で向上した。

### 定量比較結果（Iteration 0 → 1 → 2）

| 指標 / 分割 | Iteration 0 | Iteration 1 | Iteration 2 (`mincho-v1`) | 変化 (0→2) |
| :--- | :---: | :---: | :---: | :---: |
| 全体 `mean_iou` (`N=612`) | `0.4421` | `0.4737` | `0.5038` | `+0.0617` |
| 全体 `median_iou` | `0.4544` | `0.4888` | `0.5166` | `+0.0622` |
| 全体 `p10_iou` | `0.2949` | `0.3278` | `0.3459` | `+0.0510` |
| 全体 `aligned_iou`（位置合わせ後） | `0.5428` | `0.5730` | `0.5945` | `+0.0517` |
| 全体 `chamfer_px`（輪郭平均距離） | `1.87 px` | `1.96 px` | `1.74 px` | `-0.13 px` |
| 全体 `ssim` | `0.5555` | `0.5257` | `0.5737` | `+0.0182` |
| 全体 `ink_diff`（黒面積差） | `-0.0326` | `+0.0313` | `+0.0067` | 黒率ほぼ一致 |
| 全体 内白保持率（128px / 24px） | `0.908` | `0.964` | `0.953` | `+0.045` |
| IPAmj ホールドアウト `mean_iou` (`N=200`) | `0.4553` | `0.4944` | `0.5246` | `+0.0693` |
| IPAmj ホールドアウト `chamfer_px` | `1.75 px` | `1.82 px` | `1.59 px` | `-0.16 px` |
| acgjm ホールドアウト `mean_iou` (`N=100`) | `0.4065` | `0.4381` | `0.4595` | `+0.0530` |
| acgjm ホールドアウト `chamfer_px` | `2.08 px` | `2.17 px` | `1.97 px` | `-0.11 px` |
| IVS 異体字識別維持率（20 ペア） | `100.0%` | `100.0%` | `100.0%` | `100.0%` 維持 |

### 残余ギャップの要因分析

Iteration 2 における全 `612` 字種の要因内訳は `frame_or_placement` が `294` 件、`stroke_rendering` が `275` 件、`style_parameter` が `40` 件、`good_fit` が `3` 件であった。代表的な例として、`一`（`U+4E00` / `mj006294`）は生 IoU `0.329` に対し位置合わせ後の `aligned_iou` が `0.896`（`ink_gen=0.028 / ink_ref=0.028`）に達しており、`国`（`U+56FD` / `mj008851`）は IoU `0.664`・Chamfer `0.88 px`、`永`（`U+6C38` / `jmj-015039` / `mj015039`）は IoU `0.619`・Chamfer `1.36 px` を記録している。すなわち、大域線幅・筆画形状自体は基準フォントへ近づいており、残差の多くは上流 KAGE 定義側の字枠・骨格座標（例: `口` `U+53E3` / `mj008023` の上下幅 `bd_h=-0.125` や、仮名・異体字コンポーネントの位置決め）に起因することが確認された。

## 段階的改善ループ（全到達可能 `67,498` グリフ監査）

全到達可能グリフ監査（`moji-kage audit-all`: IPAmj `60,783` 字・acgjm `6,715` 字、計 `67,498` 字）で抽出した定義側・展開側・描画側の課題に対し、以下の 3 段階で改善を実施した。

1. **Stage 1（`moji-kage-format`: 構文・部品展開修正）**:
   - `parser.rs`: `0:97`（`FlipVertical`）と `0:98`（`FlipHorizontal`）の反転方向取り違えを修正し、11 列 `99:` 部品参照の `opt`（第 8 列）・`sx2`（第 9 列）・`sy2`（第 10 列）を解析するよう更新。
   - `expand.rs`: 2 軸ピボット区分線形伸縮 `piecewise_stretch`（`sx > 100` 時の `dp_x = sx - 200 + 100` 変換および `(sp_x, sp_y)` ピボット対応）を実装。
   - 検証効果（`mincho-v1` 固定の前後比較）: `has_oob_coords` が `39 → 2` に激減し、`used_box_transform` (`N=33`) は IoU `0.1941 → 0.2434`（Chamfer `7.90 → 3.80 px`）、`used_99_stretch` (`N=3,920`) は IoU `0.4957 → 0.5119` へ改善。
2. **Stage 2（`moji-kage-engine` + `optimize.rs` + Iteration 3 `iter3c` → `mincho-v2`）**:
   - `mincho.rs`: 拡張細線ティア減衰 `extended_head_thin_scale`（`head >= 1000`）、曲線方向幅指数調整（`.powf(0.70)`）、`VertSweep`（`7:`）の縦基準幅上限・`Cubic` 0.92 倍光学補正、長仮名向け `ThinStart + DotStop` 幅補間（`len <= 72` 閾値）、短画の足・はね減衰閾値緩和（`len/28`, `len/42`）、`ConnectVert` 丸め始点キャップを追加。
   - `params.rs`・`optimize.rs`: 最適化前に初期 `MinchoParams` を `tunable_specs()` 境界へクランプし、4 ラウンドのパターン探索（`iter3c`）を実施（`obj 0.47356 → 0.47454`）。
   - `612` 字コーパス成果（Iteration 2 → Iteration 3 `mincho-v2`）: 全体 `mean_iou` `0.5038 → 0.5044`、`median_iou` `0.5166 → 0.5170`、`aligned_iou` `0.5945 → 0.5963`、`chamfer_px` `1.74 → 1.73 px`、内白保持率 `0.953 → 0.956`、IPAmj ホールドアウト `0.5246 → 0.5265`（Chamfer `1.59 → 1.58 px`）、acgjm ホールドアウト `0.4595 → 0.4604`（Chamfer `1.97 → 1.94 px`）。
3. **Stage 3（`moji-kage-eval`・`moji-kage-cli`: コホート別監査統計）**:
   - `audit.rs`・`main.rs`: `results.tsv` の 51 列互換を保ったまま、KAGE 定義欠陥（空定義 `2` 件・未解決参照 `11` 件、計 `13` 件）を分離したクリーン漢字・非漢字全角/半角・伸縮/ボックス変換コホート統計 `AuditSummaryReport`（`summary.json` および CLI 表出力）を実装。

### 全到達可能グリフの 3 段階推移（Baseline → Stage 1 → Stage 2+3）

| コホート | 件数 (`N`) | Baseline (`mincho-v1`) | Stage 1 (`parser/expand`) | Stage 2+3 (`mincho-v2`) | Chamfer (`Base → S2+3`) | `S2+3` 内白保持 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `IPAmj total` | `60,783` | `0.5069` | `0.5078` | **`0.5082`** | `1.69 → 1.68 px` | `0.9321` |
| `IPAmj Kanji (clean)` | `58,472` | `0.5137` | `0.5147` | **`0.5155`** | `1.58 → 1.57 px` | `0.9321` |
| `acgjm total` | `6,715` | `0.4968` | `0.4980` | **`0.4987`** | `1.71 → 1.69 px` | `0.9346` |
| `acgjm (clean)` | `6,712` | `0.4969` | `0.4982` | **`0.4989`** | `1.68 → 1.67 px` | `0.9346` |
| `used_99_stretch` (clean) | `3,920` | `0.4957` | `0.5119` | **`0.5131`** | `1.63 → 1.54 px` | `0.9267` |
| `kana` (clean) | `205` | `0.4963` | `0.4963` | **`0.4980`** | `2.00 → 1.97 px` | `0.9759` |
| `has_vert_sweep` (clean) | `19,805` | `0.5188` | `0.5203` | `0.5199` | `1.58 → 1.57 px` | `0.9349` |
| `has_cubic` (clean) | `7,949` | `0.4835` | `0.4849` | `0.4824` | `2.03 → 2.01 px` | `0.9310` |
| `nonkanji_fullwidth` (clean) | `1,815` | `0.3692` | `0.3707` | `0.3573` | `4.15 → 4.12 px` | `0.9314` |
| `nonkanji_halfwidth` (clean) | `486` | `0.2034` | `0.2049` | `0.2007` | `5.29 → 5.20 px` | `0.9395` |
| `used_box_transform` (clean) | `33` | `0.1941` | `0.2434` | `0.2144` | `7.90 → 4.00 px` | `0.9333` |
| `ext_head (>=1000)` (clean) | `486` | `0.2920` | `0.2934` | `0.2388` | `4.42 → 4.33 px` | `0.9127` |
| `data_defects`（空/欠損参照） | `13` | `0.1680` | `0.1680` | `0.1694` | `31.70 → 31.72 px` | `0.5680` |

- 全件監査により、漢字本体（IPAmj `58,472` 字・acgjm `6,712` 字・計 `65,184` 字）と仮名・伸縮部品は一貫して向上し、輪郭距離（Chamfer）と過インク量（`has_cubic` `+0.01311 → +0.00922`、`has_vert_sweep` `+0.01056 → +0.00991`）も縮小した。
- 一方、拡張コード（`head >= 1000`、`N=486`、主に `7032` 等の罫線・記号）では `extended_head_thin_scale` により `ink_diff` が `+0.03818 → -0.01747` と細り過ぎた傾向（Chamfer は `4.42 → 4.33 px` 改善するも IoU `0.2934 → 0.2388`）が確認されており、漢字画と罫線・非漢字記号での階層減衰係数の調整が次段の明確な改善対象となる。

## Stage 4 / Iteration 4: 黒面積バランス改善と `ext_head` 回復（`mincho-v3`）

`mincho-v2` の全件監査で見えた 2 点の課題（(1) IPAmj クリーン `N=60,773` で平均黒面積差 `ink_diff = +0.0076`、77.4% が基準より太め、特に `9–16` 画帯で `+0.0090 〜 +0.0093`・約 84% が過多、(2) `ext_head >= 1000` の `7032` 記号等で `0.43x` まで急減衰し 24px 内白保持が `0.246` まで低下）を解消した。

1. **拡張ヘッダ減衰の連続軸別化（`crates/moji-kage-engine/src/mincho.rs`）**:
   - `extended_head_thin_scale` の `tier >= 5` での急落（`0.52 → 0.32`）を廃止し、縦画系 `scale_v = (1.0 - 0.022 * tier).clamp(0.80, 1.0)`、横画系 `scale_h = (1.0 - 0.010 * tier).clamp(0.92, 1.0)` の連続関数 `extended_head_scales` に変更。
2. **太さ優先・SSIM 導入・連動スケーリング最適化（`params.rs`・`optimize.rs`）**:
   - `MinchoParams::tunable_specs()` に `density_global_thresh` を追加し、太さ・密度パラメータを EM 枠（`scale_x` / `scale_y` / `offset_*`）より先に配置。
   - `score_params` を `0.70 * blended_iou + 0.30 * ssim - 3.0 * (chamfer / size) - 1.8 * |ink_err| - 0.20 * counter_pen - 0.35 * bbox_pen` およびコーパス全体の二次黒面積バイアスペナルティ（`-120.0 * mean_ink_bias^2 - 0.6 * |mean_ink_bias|`）へ刷新し、各ラウンド冒頭に縦画・曲線・払い・点・うろこを均等伸縮する `scale_stem_weights` を組み込んだ。
3. **結果（`presets/mincho-v2.json` → `presets/mincho-v3.json`、`obj 0.43344 → 0.44837`）**:
   - **パラメータ変化**: 横画幅（`horiz_half_w = 2.8243`）と EM 枠（`scale_x = 1.0189`, `scale_y = 1.0132`）を維持したまま、`vert_half_w` `6.2971 → 5.9822`（`-5.0%`）、`curve_half_w` `7.4905 → 7.1160`（`-5.0%`）、`right_sweep_max_w` `7.1465 → 6.7892`（`-5.0%`）、`dot_end_w` `6.4775 → 6.1536`（`-5.0%`）、`uroko_w` `21.975 → 21.683`、`uroko_h` `11.303 → 10.315`（`-8.7%`）へ均衡調整。
   - **612 字コーパス（`mincho-v2 → mincho-v3`）**: 全体 `ink_diff` `+0.0078 → -0.0001`、`|ink_diff|` `0.0106 → 0.0078`（`-26.4%`）、`Chamfer` `1.728 → 1.714 px`、`SSIM` `0.5748 → 0.5771`、`Aligned IoU` `0.5963 → 0.5943`、`Ctr128 = 0.991`、`Ctr24 = 0.775`、IVS 保持 `100.0%`。IPAmj ホールドアウトは `Chamfer 1.583 → 1.572 px`・`SSIM 0.5878 → 0.5897`・`|ink_diff| 0.0099 → 0.0077`、acgjm ホールドアウトも `Chamfer 1.943 → 1.933 px`・`SSIM 0.5458 → 0.5473`・`|ink_diff| 0.0118 → 0.0079` へ改善。

| 全件監査コホート（`67,498` 字） | 件数 (`N`) | IoU (`v2 → v3`) | `Aligned IoU` (`v2 → v3`) | `Chamfer` (`v2 → v3`) | `ink_diff` (`v2 → v3`) | `v3` 内白保持 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `IPAmj total` | `60,783` | `0.5082 → 0.5037` | `0.5559 → 0.5521` | `1.68 → 1.67 px` | **`+0.0076 → -0.0007`** | `0.9284` |
| `IPAmj Kanji (clean)` | `58,472` | `0.5155 → 0.5105` | `0.5599 → 0.5558` | `1.57 → 1.56 px` | **`+0.0080 → -0.0007`** | `0.9281` |
| `acgjm total` | `6,715` | `0.4987 → 0.4931` | `0.5498 → 0.5459` | `1.69 → 1.68 px` | **`+0.0079 → -0.0002`** | `0.9318` |
| `used_99_stretch` | `3,920` | `0.5131 → 0.5080` | `0.5559 → 0.5519` | `1.54 → 1.52 px` | **`+0.0093 → +0.0003`** | `0.9225` |
| `used_box_transform` | `33` | `0.2144 → 0.2317` | `0.4208 → 0.4488` | **`4.00 → 3.82 px`** | **`-0.0186 → -0.0059`** | `0.9455` |
| `nonkanji_fullwidth` | `1,815` | **`0.3573 → 0.3654`** | `0.4602 → 0.4641` | `4.12 → 4.08 px` | `-0.0016 → +0.0015` | `0.9356` |
| `nonkanji_halfwidth` | `486` | `0.2007 → 0.2035` | `0.4424 → 0.4372` | `5.20 → 5.17 px` | `-0.0030 → -0.0017` | `0.9457` |
| `ext_head (>=1000)` (clean) | `503` | **`0.2338 → 0.2744`** | **`0.4121 → 0.4380`** | `4.42 → 4.32 px` | `-0.0176 → +0.0145` | `c24: 0.246 → 0.626` |
| `kana` (IPAmj clean) | `205` | `0.4980 → 0.4977` | `0.6059 → 0.6053` | `1.97 → 1.95 px` | `+0.0114 → +0.0079` | `c128: 1.000` |

## Stage 5 / Iteration 5: 仮名 `DotStop` トポロジー分離と高画数密度飽和曲線（`mincho-v4`）

`mincho-v3` の全 `67,498` 字監査で抽出した 2 点の構造課題（(1) 仮名 `N=205` の長曲線 `2:7:8` / `2:32:8` / `6:7:8` / `6:32:8` が漢字点止め幅 `dot_end_w` へ過剰膨張して `ink_diff = +0.00789` と過密、(2) 線形グローバル間引きにより `23–30` 画 `ink_diff = -0.00488`・`31+` 画 `ink_diff = -0.01247` と高画数漢字が細り過ぎていた課題）を構造修正＋局所再最適化で解消した。

1. **トポロジー別仮名 `DotStop` 分離（[`analyze.rs`](../crates/moji-kage-engine/src/analyze.rs)・[`mincho.rs`](../crates/moji-kage-engine/src/mincho.rs)）**:
   - `analyze_strokes` に `dot_tail_chained`（終端 `DotStop` が後続の `HeadShape::ConnectVert` [`head=32`] + `TailShape::DotStop` 始点と `<= 10.0` KAGE 単位で連続接続するか判定）を追加し、`2:7:8 -> 2:32:8` 仮名連結と `2:7:8 -> 2:32:7` 漢字折り返し点を分離した。
   - `stroke_width_profile` で独立漢字点画（`is_teardrop_dot == true`）の `dot_end_w` 膨張を維持したまま、仮名系の連結導入画・上向き/水平 `QuadCurve` (`2:7:8`)・`CubicCurve` (`6:7:8`)・`ConnectVert` 連結曲線 (`2:32:8` / `6:32:8`) に対して `base_hw * 0.94` 上限の方向性線幅変調を適用した。
2. **高画数グローバル密度のサブ線形飽和曲線（[`analyze.rs`](../crates/moji-kage-engine/src/analyze.rs)）**:
   - `global_thin` の過密画数項を `effective_excess = excess_strokes / (1.0 + excess_strokes / 64.0)`（`tau = 64.0`）へ平滑飽和化し、`11–15` 画の中画数バランスを保ったまま `23–30+` 画の過剰細りを抑止した。
3. **`--scope weight-density`・`128px` 目的関数最適化（[`params.rs`](../crates/moji-kage-engine/src/params.rs)・[`optimize.rs`](../crates/moji-kage-eval/src/optimize.rs)）**:
   - 収束済み明朝装飾（うろこ・打ち込み・はね・EM 枠）の 300 字過学習を防ぐため、7 核パラメータ群 `tunable_weight_density_specs()`（`--scope weight-density`）と `128px` 評価解像度・`23+` 画平滑二乗インクペナルティを追加し、`presets/mincho-v3.json` から 4 ラウンド探索を実施した（`obj 0.45238 -> 0.45265`）。
   - **パラメータ変化（`v3 -> v4`）**: `curve_half_w` `7.1160 -> 6.9660`、 `uroko_h` `10.3152 -> 10.8152`、 `density_strength` `0.42 -> 0.433`、 `density_global_thresh` `10.3169 -> 10.6419`（他 38 項目は無変更保持）。
   - **612 字コーパス（`mincho-v3 -> mincho-v4`）**: `Aligned IoU 0.5943 -> 0.5945`、`Chamfer 1.7140 -> 1.7139 px`、`SSIM 0.5771 -> 0.5773`、`ink_diff -0.0001 -> -0.000005`、`|ink_diff| 0.00784 -> 0.00756`（`-3.6%`）、`Ctr128 = 0.991`、`Ctr24 0.775 -> 0.781`、IVS 保持 `100.0%`。IPAmj ホールドアウト（`N=200`）は `IoU 0.5216 -> 0.5218`・`Chamfer 1.5715 -> 1.5712 px`・`SSIM 0.5897 -> 0.5899`・`|ink_diff| 0.00772 -> 0.00764` と全指標が向上し、`acgjm` ホールドアウトも `|ink_diff| 0.00789 -> 0.00755`（`-4.3%`）へ改善した（生 IoU `0.4547 -> 0.4541` は収録変体仮名 12 件の過剰黒率改善による）。

| 全件監査コホート / 画数帯（`67,498` 字） | 件数 (`N`) | IoU (`v3 -> v4`) | `Aligned IoU` (`v3 -> v4`) | `Chamfer` (`v3 -> v4`) | `ink_diff` (`v3 -> v4`) | `|ink_diff|` (`v3 -> v4`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `IPAmj total` | `60,783` | `0.5037 -> 0.5043` | `0.5521 -> 0.5526` | `1.67 -> 1.67 px` | `-0.00066 -> +0.00034` | `0.00833 -> 0.00800` |
| `IPAmj Kanji (clean)` | `58,472` | **`0.5105 -> 0.5112`** | **`0.5558 -> 0.5564`** | `1.56 -> 1.56 px` | `-0.00069 -> +0.00042` | `0.00780 -> 0.00753` (TSV CJK) |
| `acgjm total` | `6,715` | `0.4931 -> 0.4933` | `0.5459 -> 0.5461` | `1.68 -> 1.68 px` | `-0.00017 -> +0.00019` | `0.00711 -> 0.00695` |
| `used_99_stretch` | `3,920` | `0.5080 -> 0.5091` | `0.5519 -> 0.5528` | `1.52 -> 1.52 px` | `+0.00034 -> +0.00213` | `0.00816 -> 0.00796` |
| `kana` (`IPAmj clean`) | `205` | `0.4977 -> 0.4849` | `0.6053 -> 0.5899` | **`1.95 -> 1.92 px`** | **`+0.00789 -> -0.00204`** | **`0.00952 -> 0.00658`** (`-30.9%`) |
| `IPAmj 漢字 23–30画` | `7,416` | **`0.5005 -> 0.5036`** | **`0.5382 -> 0.5407`** | `1.45 -> 1.45 px` | **`-0.00488 -> +0.00020`** | **`0.01023 -> 0.00913`** (`-10.8%`) |
| `IPAmj 漢字 31–200画` | `864` | **`0.4810 -> 0.4888`** | **`0.5199 -> 0.5272`** | `1.39 -> 1.39 px` | **`-0.01247 -> +0.00133`** | **`0.01583 -> 0.01139`** (`-28.0%`) |

## Stage 6: 版指定コンポーネント参照（`@N`）の推移的解決と循環検出修正

`mincho-v4` の全件監査後に `鬱`（`U+9B31` / `jmj-029003`、`IoU = 0.3752`、`centroid_dy = -13.9`）を調査したところ、エンジン側の描画バグではなく、`u9b31-j` が参照する `u2ff1-u5196-u2ff0-u9b2f-u5f61@3`（さらに内部で `u2ff0-u9b2f-u5f61-var-001@1` を参照）の厳密版をロードせず最新版へフォールバックしていたため、後年全枠化（`200x200`）された最新版 `冖・鬯彡` が上部の `木缶木` に丸かぶりしていたことが判明した。全 67,498 字のうち `13,767` 字（`20.40%`）が `@N` 参照を含み、`12,595` 字（`18.66%`）が最新版と異なる `@N`（削除済みベース含む）を参照していた。

1. **推移的 `@N` 履歴ローダの実装（[`dump.rs`](../crates/moji-kage-format/src/dump.rs)・[`lib.rs`](../crates/moji-kage-format/src/lib.rs)）**:
   - `moji-handwriting`（[`build_cjk`](../crates/moji-handwriting/src/bin/handwriting/main.rs)）の既定挙動を維持するため `load_dump_file` は最新版専用として保持しつつ、新たに `load_dump_with_history` と `populate_dump_history` を追加した。
   - `.tar.gz`/`.tgz` 内の `dump_all_versions.txt`、または `dump_newest_only.txt` と同階層の `dump_all_versions.txt` / `dump.tar.gz` から、全到達可能 `@N` 部品をバイト列レベル高速走査＋最大 16 パスの推移閉包で補完する（最新 `2,100,848` 行＋履歴 `166,742` 行＝`2,267,590` 行ロード、単体描画は展開済み時 `16.66s` / `.tar.gz` 直読時 `25.09s`）。
2. **実解決キー循環判定と自己旧版参照対応（[`expand.rs`](../crates/moji-kage-format/src/expand.rs)）**:
   - `GlyphStore::get_resolved` と `MemoryGlyphStore::contains_exact` を追加し、展開時の `visiting` 集合を無条件ベース名ではなく実際に解決されたキー（厳密一致時は `foo@N`、フォールバック時のみ `foo`）で管理することで、自己旧版参照（`X -> X@N`、`109` 件）の誤循環停止を解消しつつ未ロード循環の検出を維持した。
3. **CLI・周辺クレート・サイトビルドスクリプト連携**:
   - [`moji-kage-cli`](../crates/moji-kage-cli/src/main.rs)（`render` / `eval` / `tune` / `build-font` / `audit-all`、`BuildFont` では `!n.contains('@')` フィルタ付与）・[`export_site.rs`](../crates/moji-kage-cli/src/export_site.rs)・[`serve.rs`](../crates/moji-kage-cli/src/serve.rs)・[`moji-glyph-io`](../crates/moji-glyph-io/src/glyphwiki.rs) を履歴ロード対応へ切り替え、[`scripts/build_fit_gap_site.sh`](../scripts/build_fit_gap_site.sh) でも `dump.tar.gz` から `dump_all_versions.txt` を展開するよう更新した。

| 全件監査コホート / 代表回復グリフ（`mincho-v4` 固定） | 変更前（最新版のみ） | 変更後（`@N` 履歴解決） | 変化 / 備考 |
| :--- | :---: | :---: | :--- |
| `ipamj_total` (`N=60,783`) | `IoU 0.50425` / `Ch 1.666 px` | **`IoU 0.50450`** / **`Ch 1.662 px`** | `Aln 0.55259 -> 0.55281` |
| `ipamj_kanji_clean` (`N=58,472 -> 58,481`) | `IoU 0.51121` / `Ink +0.00042` | **`IoU 0.51140`** / **`Ink +0.00036`** | 非 `@N` 変化字形 = **`0` 件** |
| `acgjm_total` (`N=6,715`) | `IoU 0.49330` / `Ch 1.683 px` | **`IoU 0.49342`** / **`Ch 1.676 px`** | `acgjm_clean` `6,712 -> 6,714` |
| `used_99_stretch` (`N=3,920 -> 3,718`) | `IoU 0.50915` | **`IoU 0.51003`** | `Aln 0.55283 -> 0.55411` |
| `@N` 変化コーパス（`N=9,998`） | `IoU 0.49355` | **`IoU 0.49513`** | `+0.00158` 改善 |
| 未解決参照 `missing_refs` / `data_defects` | `12` 件 / `13` 件 | **`0` 件 / `1` 件** | 残 `1` 件は空白 `acgjm:u0020` のみ |
| `鬱` (`U+9B31` / `jmj-029003`) | `IoU 0.3752` / `Ch 2.04 px` / `dy -13.9` | **`IoU 0.5952` / `Ch 1.20 px` / `dy -0.6`** | `+0.2200`・上部重なり解消 |
| `𦏱` (`U+263F1` / `jmj-045090`) | `0` 画 / `IoU 0.0000` (`missing=3`) | **`33` 画 / `IoU 0.6426`** (`Ch 0.97 px`) | 空白状態から完全回復 |
| `gj008263` (`U+10E4E8` / `jgj-008263`) | `1` 画 / `IoU 0.0187` (`missing=1`) | **`13` 画 / `IoU 0.4439`** (`Ch 1.91 px`) | `+0.4251`・完全回復 |
| `𧅃` (`U+27143` / `jmj-047306`) | `4` 画 / `IoU 0.1171` (`dy -76.2`) | **`25` 画 / `IoU 0.5249`** (`dy +0.4`) | `+0.4078`・完全回復 |
| `𧂧` (`U+270A7` / `jmj-047214`) | `4` 画 / `IoU 0.1336` (`dy -73.9`) | **`24` 画 / `IoU 0.4741`** (`dy -3.9`) | `+0.3405`・完全回復 |
| `𣤃` (`U+23903` / `jmj-038605`) | `5` 画 / `IoU 0.1275` (`dy +58.5`) | **`17` 画 / `IoU 0.4404`** (`dy -2.5`) | `+0.3129`・完全回復 |
| `gj003408` (`U+107F71` / `jgj-003408`) | `4` 画 / `IoU 0.2124` (`dy +63.5`) | **`14` 画 / `IoU 0.4979`** (`dy +1.2`) | `+0.2855`・完全回復 |
| `鬉` (`U+9B09` / `jmj-028955`) | `11` 画 / `IoU 0.2525` (`dy -54.4`) | **`22` 画 / `IoU 0.4897`** (`dy -2.4`) | `+0.2371`・完全回復 |

## Stage 7: クリーンルーム角ゴシック合成器（`gothic-v1`）と 2 階層全件監査

`mincho-v4` および推移的 `@N` 解決基盤に続き、GPL v3 実装を参照しないクリーンルーム構成で日本語角ゴシック体合成器（`gothic-v1`）および定量評価・最適化・2階層監査パイプラインを実装した。既存の `MinchoParams` / 明朝出力は一切変更せず 0 回帰で共存する。

1. **角ゴシック体合成器（[`gothic.rs`](../crates/moji-kage-engine/src/gothic.rs)・[`params.rs`](../crates/moji-kage-engine/src/params.rs)・[`analyze.rs`](../crates/moji-kage-engine/src/analyze.rs)・[`styled.rs`](../crates/moji-kage-engine/src/styled.rs)・[`raster.rs`](../crates/moji-kage-engine/src/raster.rs)）**:
   - **共通密度・仮名トポロジー解析**: `analyze_strokes_with_density(&strokes, &DensityConfig)` を抽出し、明朝（`DensityConfig::from_mincho`）とゴシック（`DensityConfig::from_gothic`）で密画数飽和減衰（`tau = 64.0`）・局所混み合い間引き・仮名 `DotStop` 連鎖分離（`dot_tail_chained`）を共有化。`StrokeRasterCache`（`moji-kage-ai`・WASM エディタ連携）も `FontStyle::Gothic` を完全サポートする。
   - **角ゴシック固有ジオメトリ**: 打ち込み・鱗を排したフラット／微オーバーハング端・垂直／水平接続重ね（`connect_overlap` / `corner_overhang`）、囲み隅の角張り＋下駄（`box_bottom_overhang`）、角ゴシック専用台形はね（`build_gothic_hook_polygon`・`hook_left_*` / `hook_up_*`）、滑らかな方向性線幅補間（`diag_contrast`）、左払いテーパ（`sweep_taper_*`）、右払い拡幅（`right_sweep_*`）、仮名曲線比率（`kana_curve_ratio`）を `GothicParams`（32 調整項目）でパラメータ化。
2. **ゴシック定量評価・パターン探索・2 階層監査（[`eval/gothic.rs`](../crates/moji-kage-eval/src/gothic.rs)・[`ref_font.rs`](../crates/moji-kage-eval/src/ref_font.rs)・[`main.rs`](../crates/moji-kage-cli/src/main.rs)）**:
   - **参照フォント CFF/OTF 縦枠整合**: [`RefFont::load`](../crates/moji-kage-eval/src/ref_font.rs) に ZIP 内 `.otf` 抽出対応と `OS/2 sTypoAscender/sTypoDescender` 優先ロジックを追加。`NotoSansCJKjp-Regular.otf`（`upem=1000`, `hhea=(1160, -288)`, `sTypo=(880, -120)`）を IPAmj/acgjm（`upem=2048`, `1802/-246`）と非破壊共存させつつ KAGE 200×200 枠へ正確に配置（垂直重心ずれ `cy_dy = -1.20`）。
   - **層化コーパス・多目的最適化**: `resolve_jp_kage_name`（`-j` 優先・基底フォールバック）と `build_gothic_corpus`（113 件見本字 + 仮名 `N=54/54` 層化を含む `tuning=300` / `holdout=300` + `40` IVS ペア、結合濁点 `U+3099`/`U+309A` 除外）を構築。`tune_gothic_params` では仮名適合・高画数（`>=13` 画）二次過剰インキ抑止・`内白`保持・比例太さスケーリングを組み込んだパターン探索を実行。
   - **CLI サブコマンド**: `moji-kage render --style gothic` / `build-font --style gothic` に加え、`eval-gothic`・`tune-gothic`・`audit-gothic` を追加。

### 定量評価・2 階層全件監査結果（`NotoSansCJKjp-Regular.otf` `Sans2.004` + MJ/GJ）

| 評価セット / コホート | 件数 (`N`) | 初期 → `gothic-v1` IoU | `Aligned IoU` | `Chamfer` | `ink_diff` | 内白保持 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Tuning Split | `300` | `0.4603 → 0.5662` | `0.6631` | `2.45 → 2.17 px` | `-0.0820 → -0.0054` | `0.991` |
| **Holdout Split（未知字形）** | `300` | **`0.4440 → 0.5525`** | `0.6450` | `2.59 → 2.29 px` | `-0.0806 → -0.0054` | `0.987` |
| Holdout（Kanji） | `246` | `0.4732 → 0.5836` | `0.6683` | `2.11 px` | `-0.0059` | `0.985` |
| Holdout（Kana） | `54` | `0.3112 → 0.4106` | `0.5389` | `3.09 px` | `-0.0028` | `0.993` |
| **Tier 1 全件監査（`NotoSansCJKjp` 全一致）** | `45,364` | `Mean 0.5054` / `p50 0.5493` | `0.5876` | `2.41 px` | `-0.0027` | `0.964` |
| **Tier 1 漢字コホート** | **`30,937`** | **`Mean 0.5931`** / **`p50 0.6006`** | **`0.6336`** | **`1.85 px`** | **`+0.0005`** | **`0.974`** |
| Tier 1 仮名コホート | `201` | `Mean 0.4410` / `p50 0.4413` | `0.5622` | `3.01 px` | `-0.0056` | `0.996` |
| Tier 1 高画数（`>=13` 画） | `33,617` | `Mean 0.4920` / `p50 0.5336` | `0.5787` | `2.28 px` | `+0.0008` | `0.960` |

- **Tier 1 カバレッジ**: `NotoSansCJKjp-Regular.otf` の到達可能 GID `45,373` 件を **100.0%（`matched=45,373` / `unmatched=0`）** 照合し、`kage_empty=0`, `missing_refs=0`、`evaluated=45,368`（空白 5 件除く）を記録。
- **Tier 2 内在構造監査（IPAmj + acgjm 全 `67,501` 件）**: 稀少行政事務漢字を含む `67,495` 件を正常描画（`missing_refs=0`, `truncated_depth=0`, `non_finite_or_empty_path=0`、`kage_empty=4` のみ元定義空）、`mean_ink=0.3372` / `p95_ink=0.4168`、`dense (N=47,933) mean_ink=0.3631`、**24px 内白保持率 `99.76%`（`56,541 / 56,678`）** を達成。
3. **ゴシック体フィットギャップビューアと KAGE Studio `gothic-v1` / `mincho-v4` 連携**:
   - **統一 51 列監査・二重配信**: [`eval/gothic.rs`](../crates/moji-kage-eval/src/gothic.rs) が 51 列 `results.tsv`（`source = "NotoSansCJKjp"`）と `coverage.json` を併設出力し、[`serve.rs`](../crates/moji-kage-cli/src/serve.rs) / [`export_site.rs`](../crates/moji-kage-cli/src/export_site.rs) が `--style <mincho|gothic>`・`--ref-font` に対応。静的サイト ([`fit-gap/index.html`](../site/public/fit-gap/index.html)) はヘッダの書体切替タブ (`/fit-gap/?style=gothic`) で `./data-gothic/`（`45,368` 字 / `1,418` シート / `178` 詳細シャード = `1,598` ファイル、明朝アーカイブと合算計 `3,983` ファイル・最大 `6.15 MB` で Cloudflare 上限 `20,000` ファイル・`25 MiB` を充足）へ切り替わる。
   - **KAGE Studio 連携（[`moji-kage-editor`](../crates/moji-kage-editor/src/main.rs)）**: ツールバー表記を `文選明朝 (v4)` / `文選ゴシック (v1)` へ更新し、`?style=gothic` やフィットギャップからの `#import=` ハンドオフで選択書体と仮名ヒント（`ScriptHint::Kana`）を引き継ぎ、SVG (`render_gothic_v1_svg_doc`) / TTF (`build_single_glyph_ttf`) も書体別に生成・ダウンロード可能とした。

## プリセットとサンプル TrueType フォント検証

- 明朝系プリセットとして [presets/mincho-v1.json](../presets/mincho-v1.json)（Iteration 2）、[presets/mincho-v2.json](../presets/mincho-v2.json)（Stage 2 / `iter3c`）、[presets/mincho-v3.json](../presets/mincho-v3.json)（Stage 4）、[presets/mincho-v4.json](../presets/mincho-v4.json)（Stage 5 / 6）を保持し、最新の `mincho-v5` を `crates/moji-kage-engine/src/params.rs` の `MinchoParams::default()` および [presets/mincho-v5.json](../presets/mincho-v5.json) として規定した（既定値と `presets/mincho-v5.json` は `metrics.json` 差分 0）。
- 角ゴシック系プリセットとして [presets/gothic-v1.json](../presets/gothic-v1.json)（Stage 7）、[presets/gothic-v2.json](../presets/gothic-v2.json)（Stage 8）を保持し、最新の仮名・密度・幾何改善版 `gothic-v3` を [presets/gothic-v3.json](../presets/gothic-v3.json) および `GothicParams::default()` として規定した（`per_glyph.tsv` 差分 0）。
- **明朝サンプル TTF (`mincho-v5`)**: `moji-kage build-font --style mincho --params presets/mincho-v5.json --limit 500` による出力（`sample-mincho-v5.ttf`、`551,280` バイト、`.notdef` 含む `501` グリフ・25 IVS マッピング、`mincho-v4` の `593,848` バイトから `-7.2%` 軽量化）を検証した。
- **ゴシックサンプル TTF (`gothic-v3`)**: `moji-kage build-font --style gothic --params presets/gothic-v3.json --limit 500` による出力（`sample-gothic-v3.ttf`、`459,992` バイト、`.notdef` 含む `501` グリフ・25 IVS マッピング、`gothic-v2` の `504,776` バイトから `-8.9%` 軽量化）を検証した。

## Stage 8: 角ゴシック `gothic-v2` 精度改善（密度曲線・角ゴシック幾何・全件監査）

`gothic-v1` の全 `45,368` 字 Tier 1 監査で見えた 3 点の構造課題——(1) 1–5 画 (`ratio = 0.863–0.885`) が細く 25–60 画 (`ratio = 1.040–1.050`) が太い急勾配な画数対黒率スロープ、(2) 12 以上のパラメータが探索上限・下限に張り付いた境界飽和、(3) 仮名連結 `2:7:8 -> 2:32:7` 欠落・丸端キャップ・はね下端の出っ張り耳・隅角ノッチ等の明朝体由来の丸み——をクリーンルームのまま解消し、`mincho-v4` への 0 回帰を保って `gothic-v2` へ更新した。

1. **密度飽和曲線と一般接続連鎖の書体分離（[`analyze.rs`](../crates/moji-kage-engine/src/analyze.rs)・[`raster.rs`](../crates/moji-kage-engine/src/raster.rs)）**:
   - `DensityConfig` に `global_slope` / `global_tau` / `count_curved_crowding` / `smooth_combine` / `chain_all_connect_starts` を導入。`from_mincho` は旧定数（`0.015`, `64.0`, 全フラグ `false`）を厳密維持し、`from_gothic` は急峻かつ早め（`thresh = 8.04`）に立ち上がり `tau = 20.0` で頭打ちとなる曲線（`global_slope = 0.030`, `global_tau = 20.0`）へ更新した。平均 50.4 画のハングル音節（`N=11,172`）を含む超多画数群での二重間引きを防ぐため `count_curved_crowding = false` / `smooth_combine = false` を維持し、過密萎縮を抑止した。
   - `chain_all_connect_starts = true` により `DotStop` 後続の `ConnectVert` / `ThinConnect` 始点全般（カタカナ `2:7:8 -> 2:32:7` 等）で中間点膨張を抑制した。あわせて `StrokeRasterCache` の合成を `tiny_skia` `fill_path` と同一の SourceOver アルファ合成（`1 - (1 - dst)(1 - src)`）へ統一した。
2. **角ゴシック固有ジオメトリ刷新と探索改善（[`gothic.rs`](../crates/moji-kage-engine/src/gothic.rs)・[`params.rs`](../crates/moji-kage-engine/src/params.rs)・[`eval/gothic.rs`](../crates/moji-kage-eval/src/gothic.rs)）**:
   - 水平画の接続重ね基準を縦画幅（`vert_hw * connect_overlap` / `CornerTopLeft => vert_hw.max(hw * corner_overhang)`）へ改め、箱型隅の右下足（`CornerBottomRight`）を `0.85 -> 0.98` へ対称化。
   - `ThinStart` の先細り区間を `0.80 + 0.20 * u`（`t < 0.18`）、仮名曲線始端下限を `0.86` に引き上げ、全ストローク（`ThinStart` / `DotStop` / `SweepSharp` / `HookLeft` / `HookUpRight`）を `RibbonCap::Flat` へ統一。さらに `build_gothic_hook_polygon` に縦幹進行方向ベクトル（`stem_dir`）を渡し、幹端と面一でマイター接続する台形はねへ刷新した。
   - `GothicParams::tunable_specs()` の飽和境界を解放し、`score_gothic_params` に `0.18 * mean_ssim` と少画数（`<=9` 画）・超高画数（`>=22` 画）の帯域別黒率均衡ペナルティを、`tune_gothic_params` に `(density_global_thresh, stem_scale)` の 2 次元結合初期スイープを導入して 5 ラウンド (`96px`)＋2 ラウンド `weight-density` (`128px`) で最適化した。
3. **定量評価・全件監査結果（`gothic-v1` → `gothic-v2`）**:

| 評価セット / コホート | 件数 (`N`) | IoU (`v1 → v2`) | `Aligned IoU` (`v1 → v2`) | `Chamfer` (`v1 → v2`) | `ink_diff` (`v1 → v2`) | 内白保持 (`v2`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Tuning Split | `300` | `0.5662 → 0.5763` | `0.6631 → 0.6710` | `2.17 → 2.16 px` | `-0.0054 → -0.0020` | `0.986` |
| **Holdout Split（未知字形）** | `300` | **`0.5525 → 0.5607`** | **`0.6450 → 0.6526`** | **`2.29 → 2.28 px`** | **`-0.0054 → -0.0019`** | `0.981` |
| Holdout（Kanji） | `246` | **`0.5836 → 0.5900`** | **`0.6683 → 0.6746`** | `2.11 → 2.11 px` | **`-0.0059 → -0.0025`** | `0.979` |
| **Holdout（Kana）** | `54` | **`0.4106 → 0.4274`** | **`0.5389 → 0.5529`** | **`3.09 → 3.06 px`** | **`-0.0028 → +0.0005`** | **`0.993`** |
| **Tier 1 全件監査（`NotoSansCJKjp`）** | `45,364` | **`0.5054 → 0.5068`** | **`0.5876 → 0.5898`** | **`2.41 → 2.40 px`** | `-0.0027 → -0.0059` | `0.953` |
| Tier 1 全角コホート | `44,827` | **`0.5082 → 0.5096`** | **`0.5887 → 0.5907`** | `2.35 → 2.35 px` | `-0.0027 → -0.0060` | `0.952` |
| Tier 1 漢字コホート | `30,937` | **`0.5931 → 0.5941`** | `0.6336 → 0.6323` | **`1.85 → 1.84 px`** | `+0.0005 → -0.0066` | `0.961` |
| **Tier 1 仮名コホート** | `201` | **`0.4410 → 0.4575`** | **`0.5622 → 0.5755`** | **`3.01 → 2.99 px`** | **`-0.0056 → -0.0005`** | **`0.998`** |
| Tier 1 非漢字コホート | `14,226` | **`0.3156 → 0.3176`** | **`0.4881 → 0.4975`** | `3.61 → 3.62 px` | **`-0.0095 → -0.0045`** | `0.935` |

| Tier 1 漢字画数帯（`v1 → v2`） | 件数 (`N`) | IoU (`v1 → v2`) | `ink_diff` (`v1 → v2`) | 黒率比 (`gen / ref`, `v1 → v2`) |
| :--- | :---: | :---: | :---: | :---: |
| `1–3` 画 | `81` | `0.4497 → 0.4571` (`+0.0073`) | `-0.0166 → -0.0082` | `0.873 → 0.937` |
| `4–5` 画 | `319` | `0.5122 → 0.5302` (`+0.0179`) | `-0.0246 → -0.0106` | `0.885 → 0.950` |
| `6–7` 画 | `945` | `0.5666 → 0.5849` (`+0.0182`) | `-0.0217 → -0.0043` | `0.916 → 0.983` |
| `8–9` 画 | `2,339` | `0.5838 → 0.5982` (`+0.0144`) | `-0.0159 → -0.0002` | `0.945 → 0.999` |
| `10–11` 画 | `3,721` | `0.5973 → 0.6046` (`+0.0074`) | `-0.0093 → -0.0037` | `0.970 → 0.988` |
| `25–30` 画 | `1,469` | `0.5896 → 0.5801` | **`+0.0157 → -0.0033`** | **`1.041 → 0.991`** |
| `31–60` 画 | `205` | `0.5680 → 0.5613` | **`+0.0202 → +0.0042`** | **`1.051 → 1.011`** |

- **Tier 2 内在構造監査（MJ/GJ 全 `67,501` 件）**: `clean=67,495` (`invalid_path=0`, `missing_refs=0`, `truncated_depth=0`), `mean_ink=0.3296`, `p95_ink=0.4028` (`v1 0.4168`), `dense (N=47,933) mean_ink=0.3492` (`v1 0.3631`), **24px 内白保持率 `99.61%`（`55,357 / 55,573`）**。
- **明朝 0 回帰と既定値一致**: `moji-kage eval --params presets/mincho-v4.json` は `mincho-v4` 記録値と全 612 字で完全一致（`metrics.json` 差分 0）、`moji-kage eval-gothic` 既定値と `presets/gothic-v2.json` も `per_glyph.tsv` 差分 0 を確認した。
- **フィットギャップビューア / KAGE Studio 連携**: [`scripts/build_fit_gap_site.sh`](../scripts/build_fit_gap_site.sh)・[`site/public/fit-gap/index.html`](../site/public/fit-gap/index.html)・[`moji-kage-editor`](../crates/moji-kage-editor/src/main.rs)（`文選ゴシック (v2)` 表示、`handoff.rs` で `gothic` / `gothic-v1` / `gothic-v2` 後方互換受理、`ai_panel.rs` `gothic-v2` タグ出力）を更新した。

## Stage 9: コア幾何共通化・DT Chamfer・結合最適化と `mincho-v5` / `gothic-v3`

`mincho-v4` と `gothic-v2` の基盤を共通化し、探索アルゴリズムと輪郭生成品質を一段引き上げたうえで、両書体を同時に再最適化（`mincho-v5`・`gothic-v3`）した。

1. **クリーンルーム幾何カーネル共通化・リボン輪郭改善（[`geometry.rs`](../crates/moji-kage-engine/src/geometry.rs)・[`ribbon.rs`](../crates/moji-kage-engine/src/ribbon.rs)）**:
   - `mincho.rs` / `gothic.rs` に重複していた向き判定・直線/ベジエ中心線（`Centerline`）・折れ幾何（`BendGeometry`）・統一描画ドライバ（`StrokeStylist`）・汎用パラメータメタデータ（`ParamSpec<P>`）を `geometry.rs` へ集約（0 回帰を確認）。
   - [`ribbon.rs`](../crates/moji-kage-engine/src/ribbon.rs) に共線 `LineTo` 畳み込みと急峻内角カスプ切除（`remove_inner_cusps`）を導入し、フォント輪郭を `7.2%`–`8.9%` 軽量化しつつ IoU/内白回帰 0（`<= 0.00001`）を達成。
2. **評価・最適化基盤刷新（[`moji-kage-eval`](../crates/moji-kage-eval/src/optimize.rs)）**:
   - 事前計算済み基準距離場 [`RefDistanceField`](../crates/moji-kage-eval/src/metrics.rs) による `O(N)` `chamfer_with_ref_dt` と、単軸・結合ペア対角探索・Powell/Hooke-Jeeves 多次元外挿を組み合わせた汎用 `bounded_pattern_search` を実装（`gothic/` サブモジュール分割）。
   - 両書体に可変 `density_global_tau` と `C¹` smoothstep 近接密集カーネル（`< 32px`）を導入し、飽和していた明朝 10 軸・ゴシック 3 軸の探索境界を拡張。
   - ゴシック体では横向きカタカナ `2:32:7` 上辺（`is_horiz_kana_bar_sweep`）の針先細り解消、ほぼ水平な `2:7:8` 孤のしずく化抑止、3 次ベジエ太さ比 `cubic_width_ratio` の分離を実施し、`gothic/optimize.rs` に `RefDistanceField` Chamfer・中密漢字（`14–24` 画）均衡項・ひらがな/カタカナ（`U+31F0..U+31FF` 含む）分離評価を導入。
3. **`mincho-v4` → `mincho-v5` 定量評価・全件監査結果（67,498 字）**:

| 評価セット / コホート | 件数 (`N`) | IoU (`v4 → v5`) | `Aligned IoU` (`v4 → v5`) | `Chamfer` (`v4 → v5`) | `ink_diff` (`v4 → v5`) | 内白保持 (`v5`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Tuning Split | `300` | `0.5038 → 0.5055` | `0.5959 → 0.5979` | `1.71 → 1.70 px` | `+0.0001 → +0.0009` | `0.945` |
| **Holdout Split（全体）** | `300` | **`0.4971 → 0.5009`** | **`0.5920 → 0.5952`** | **`1.70 → 1.68 px`** | `-0.0001 → +0.0007` | **`0.959`** |
| **IPAmj Holdout** | `200` | **`0.5213 → 0.5254`** | **`0.6064 → 0.6098`** | **`1.57 → 1.55 px`** | **`-0.0009 → +0.0000`** | **`0.970`** |
| **acgjm Holdout** | `100` | **`0.4486 → 0.4518`** | **`0.5633 → 0.5659`** | **`1.97 → 1.96 px`** | `+0.0013 → +0.0020` | `0.936` |
| 構造バケット全 8 帯域 | `612` | 全 8 帯域改善（例: `low_density 0.4495 → 0.4558`, `has_bend_otsu 0.4969 → 0.5018`） | — | — | `IVS 100.0%` 維持 | `0.953` |
| **全件監査 `ipamj_total`** | `60,783` | **`0.5045 → 0.5064`** | **`0.5528 → 0.5546`** | **`1.66 → 1.65 px`** | `+0.00031 → +0.00047` | **`0.9302`** |
| **全件監査 `ipamj_kanji_clean`** | `58,481` | **`0.5114 → 0.5134`** | **`0.5566 → 0.5584`** | **`1.56 → 1.54 px`** | `+0.00036 → +0.00053` | **`0.9300`** |
| **全件監査 `acgjm_clean`** | `6,714` | **`0.4935 → 0.4957`** | **`0.5465 → 0.5483`** | **`1.66 → 1.64 px`** | `+0.00025 → +0.00049` | `0.9300` |
| `acgjm_ai`（AI 補完 GJ） | `2,706` | `0.8690` | `0.8690` | `0.39 px` | `+0.00663` | `0.9419` |

4. **`gothic-v2` → `gothic-v3` 定量評価・全件 2 階層監査結果（45,368 + 67,501 字）**:

| 評価セット / コホート | 件数 (`N`) | IoU (`v2 → v3`) | `Aligned IoU` (`v2 → v3`) | `Chamfer` (`v2 → v3`) | `ink_diff` (`v2 → v3`) | 内白保持 (`v3`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Overall Corpus (`713`) | `713` | `0.5654 → 0.5678` | `0.6603 → 0.6632` | `2.26 → 2.26 px` | **`-0.0028 → +0.0001`** | `0.984` |
| **Holdout Split（全体）** | `300` | **`0.5607 → 0.5637`** | **`0.6526 → 0.6553`** | `2.28 → 2.28 px` | **`-0.0019 → +0.0010`** | **`0.982`** |
| **Holdout（Kanji）** | `246` | **`0.5900 → 0.5935`** | **`0.6746 → 0.6777`** | `2.11 → 2.11 px` | **`-0.0025 → +0.0008`** | **`0.980`** |
| **Holdout（Kana）** | `54` | **`0.4274 → 0.4278`** | **`0.5529 → 0.5530`** | `3.06 → 3.07 px` | `+0.0005 → +0.0023` | `0.993` (`IVS 90.0%`) |
| **Tier 1 全件監査（`NotoSansCJKjp`）** | `45,364` | **`0.5068 → 0.5103`** | **`0.5898 → 0.5924`** | `2.40 → 2.40 px` | **`-0.0059 → -0.0029`** | **`0.955`** |
| Tier 1 全角コホート | `44,827` | **`0.5096 → 0.5131`** | **`0.5907 → 0.5933`** | **`2.35 → 2.34 px`** | **`-0.0060 → -0.0030`** | **`0.954`** |
| **Tier 1 漢字コホート** | `30,937` | **`0.5941 → 0.5983`** | **`0.6323 → 0.6364`** | **`1.84 → 1.83 px`** | **`-0.0066 → -0.0020`** | **`0.963`** |
| **Tier 1 仮名コホート** | `201` | **`0.4575 → 0.4600`** | **`0.5755 → 0.5785`** | `2.99 → 3.00 px` | `-0.0005 → +0.0013` | `0.998` |
| Tier 1 カタカナ（全角/拡張） | `111` | **`0.4162 → 0.4212`** | **`0.5620 → 0.5669`** | — | **`-0.0091 → -0.0063`** | ratio `0.936 → 0.956` |
| Tier 1 高密漢字（`12–16` / `17–24` 画） | `21,916` | 全 9 漢字画数帯（`1–60` 画）すべて IoU 上昇 | — | — | `-0.0080 → -0.0039` | `0.961` |
| **Tier 2 内在構造（MJ/GJ 全件）** | `67,501` | `clean = 67,495` (`invalid_path=0`, `missing_refs=0`) | — | — | `mean_ink = 0.3339` | 24px 内白保持 **`99.69%`** (`v2 99.61%`) |
- ビューア / Studio / ビルドスクリプト ([`build_fit_gap_site.sh`](../scripts/build_fit_gap_site.sh)・[`fit-gap/index.html`](../site/public/fit-gap/index.html)・[`moji-kage-editor`](../crates/moji-kage-editor/src/main.rs)) も `mincho-v5` / `gothic-v3`（`handoff.rs` 後方互換維持）へ同期した。

## Stage 10: 本番フルフォントビルドパイプライン（文選明朝 v5 / 文選ゴシック v3）

1. **TrueType フォント生成基盤と自己交差除去の製品化**:
   - **[`moji-kage-font`](../crates/moji-kage-font/src/lib.rs)**: WASM 向けの軽量な既定構成（`default = []`）を維持したまま、機能フラグ `parallel`（Rayon 並列輪郭変換）・`verify`（`read-fonts`/`skrifa` 全字形 SFNT/cmap/IVS 検証）・`verify-raster`（`tiny-skia` ラスタ一致検証 `verify_ttf_raster_parity`）を追加した。また、全 Unicode コードポイントに基づく動的 `OS/2` `ulUnicodeRange`・平均字幅・日本語 `name` レコード（`0x0411`: `文選明朝 MJ/GJ`, `文選ゴシック MJ/GJ`）・グリフ別 `overlap` フラグ、および [`outline.rs`](../crates/moji-kage-font/src/outline.rs) の終点重複 `LineTo` 除去・縮退輪郭安全スキップを実装した。
   - **[`remove_overlaps_checked`](../crates/moji-kage-engine/src/boolean.rs)**: バウンディングボックス接続成分分解（Union-Find）、3〜4 頂点凸多角形パス（矩形筆画）の `linesweeper` バイパス、WASM 外での永続ワーカ＋コンポーネント単位 `1500ms` タイムアウト＋微小回転（`0.01731 rad`）リトライ、`catch_unwind`＋BBox 整合性検証を導入し、`linesweeper 0.5.0` がゴシック `u2171`（並置 `u0069` の水平同一座標）等で起こす非推移順序サイクル由来の無限ループを解消した（回帰テスト `remove_overlaps_checked_handles_gothic_u2171_without_hanging` 追加）。
   - **[`build_font.rs`](../crates/moji-kage-cli/src/build_font.rs) & [`verify-font`](../crates/moji-kage-cli/src/main.rs)**: IPAmj 全 `60,786` 字種（IVS `11,474` 件・U+0000..=U+10FFFF 全範囲・半角 `1024` / 結合 `0` / 全角 `2048` `hmtx`・版付き部品参照履歴 `13,038` 字）と acgjm + `GJ-2026-12-13.2` AI カタログ全 `9,421` 字種（`6,714` 公式 + `2,615` 高信頼 + `91` レビュー + `1` UCP、版付き参照 `749` 字）を `--set all` で `MJ` / `GJ` 分冊ビルドし、`manifest.json` 出力・SFNT 全件構造検証・64 字種層化ラスタ IoU 検証を実行できるよう統合した（`--overlay-kage` / `--ai-catalog` / `65,534` 上限時の自動チャンク分割対応）。

2. **本番フルフォントビルド・検証結果（全 4 構成 × 全 8 TTF）**:

| ビルド構成 | 分冊 | 字種数 (`cmap` / `IVS`) | 自己交差除去 / Fallback | ファイルサイズ | ビルド時間 | `draw_err` / 非有限 | 64 字ラスタparity (`mean` / `min` IoU) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **文選明朝 `v5`（既定）** | `MJ` | `60,787` (`54,576` / `11,474`) | OFF | `85,315,988 B` | `20.91s` | `0` / `0` | `0.9920` / `0.9655` |
| 文選明朝 `v5`（既定） | `GJ` | `9,422` (`9,422` / `0`) | OFF | `14,266,780 B` | `2.02s` | `0` / `0` | `0.9931` / `0.9719` |
| **文選明朝 `v5`（`--remove-overlaps`）** | `MJ` | `60,787` (`54,576` / `11,474`) | `60,783` / **`0`** | **`80,672,888 B` (`-5.4%`)** | `86.61s` | `0` / `0` | `0.9920` / `0.9657` |
| 文選明朝 `v5`（`--remove-overlaps`） | `GJ` | `9,422` (`9,422` / `0`) | `9,420` / **`0`** | **`12,918,436 B` (`-9.4%`)** | `13.08s` | `0` / `0` | `0.9930` / `0.9713` |
| **文選ゴシック `v3`（既定）** | `MJ` | `60,787` (`54,576` / `11,474`) | OFF | `71,504,888 B` | `34.16s` | `0` / `0` | `0.9942` / `0.9695` |
| 文選ゴシック `v3`（既定） | `GJ` | `9,422` (`9,422` / `0`) | OFF | `11,766,068 B` | `1.78s` | `0` / `0` | `0.9950` / `0.9802` |
| **文選ゴシック `v3`（`--remove-overlaps`）** | `MJ` | `60,787` (`54,576` / `11,474`) | `60,783` / **`0`** | **`65,810,140 B` (`-8.0%`)** | `124.28s` | `0` / `0` | `0.9941` / `0.9695` |
| 文選ゴシック `v3`（`--remove-overlaps`） | `GJ` | `9,422` (`9,422` / `0`) | `9,420` / **`0`** | **`10,360,816 B` (`-11.9%`)** | `9.60s` | `0` / `0` | `0.9950` / `0.9797` |

- 全 8 TTF で `verify-font` 全項目（`checked_cmap_ok == cmap_mappings`・`checked_ivs_ok == ivs_mappings`・`outline_draw_errors == 0`・`non_finite_coords == 0`・`missing_ref_glyphs == 0`）をパスし、`--remove-overlaps` 有効時の輪郭数は明朝 `MJ -46.3%` / `GJ -52.5%`・ゴシック `MJ -60.1%` / `GJ -66.4%` まで簡素化しつつ `min_iou >= 0.9657` を維持した。

## Stage 11: `mincho-v6` / `gothic-v4` + PR #59 公開パッチ 70,207 字種リリースビルド・ビューア刷新

1. **リリース再現スクリプトと静的 Fit-Gap パイプライン統合**:
   - **[`scripts/build_bunsen_fonts.sh`](../scripts/build_bunsen_fonts.sh)**: `presets/mincho-v6.json` + `presets/gothic-v4.json` に `crates/moji-kage-editor/public/gj-catalog.json`（`GJ-2026-12-15.1`、`2,706` 件適用）と `data/public-kage-patches.json`（`8` 件適用、`skip=0`）を重ね、通常版／`--remove-overlaps` 版（`--both-variants`）の全 4 構成 × 8 TTF を `--set all --verify true` で再現ビルドできるようにした。
   - **[`scripts/build_fit_gap_site.sh`](../scripts/build_fit_gap_site.sh)・[`export_site.rs`](../crates/moji-kage-cli/src/export_site.rs)・[`fit-gap/index.html`](../site/public/fit-gap/index.html)・[`deploy-site.yml`](../.github/workflows/deploy-site.yml)**: `--overlay-kage`（既定 `data/public-kage-patches.json`）を明朝・ゴシック双方の監査・静的エクスポートへ通し、`StaticBuildInfo.overlay_kage_note`（例: `kage-patches:8 (public-kage-patches)`）をキャッシュバストキー（`computeStaticDataVersion`）とフッター（`buildInfoFooter`）へ出力するとともに、本番デプロイキャッシュキーを `fit-gap-data-v4` へ更新した。

2. **フルフォント検証結果（`mincho-v6` / `gothic-v4` + `GJ-2026-12-15.1` + PR #59 公開パッチ 8 件）**:

| ビルド構成 | 分冊 | 字種数 (`cmap` / `IVS`) | 自己交差除去 / Fallback | 輪郭数 | ファイルサイズ | ビルド時間 | `draw_err` / 非有限 | 64 字ラスタ parity (`mean` / `min` IoU) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **文選明朝 `v6` + PR #59（標準）** | `MJ` | `60,787` (`54,576` / `11,474`) | OFF | `1,031,211` | `48,037,032 B` | `20.21s` | `0` / `0` | `0.9917` / `0.9671` |
| 文選明朝 `v6` + PR #59（標準） | `GJ` | `9,422` (`9,422` / `0`) | OFF | `168,659` | `8,313,308 B` | `1.70s` | `0` / `0` | `0.9878` / `0.9237` |
| **文選明朝 `v6` + PR #59（`--remove-overlaps`）** | `MJ` | `60,787` (`54,576` / `11,474`) | `60,783` / **`0`** | **`553,443` (`-46.3%`)** | **`45,519,092 B` (`-5.2%`)** | `63.40s` | `0` / `0` | `0.9919` / `0.9674` |
| 文選明朝 `v6` + PR #59（`--remove-overlaps`） | `GJ` | `9,422` (`9,422` / `0`) | `9,420` / **`0`** | **`80,311` (`-52.4%`)** | **`7,585,236 B` (`-8.8%`)** | `9.64s` | `0` / `0` | `0.9880` / `0.9242` |
| **文選ゴシック `v4` + PR #59（標準）** | `MJ` | `60,787` (`54,576` / `11,474`) | OFF | `1,031,211` | `35,454,852 B` | `18.29s` | `0` / `0` | `0.9931` / `0.9687` |
| 文選ゴシック `v4` + PR #59（標準） | `GJ` | `9,422` (`9,422` / `0`) | OFF | `168,659` | `6,008,368 B` | `1.39s` | `0` / `0` | `0.9942` / `0.9787` |
| **文選ゴシック `v4` + PR #59（`--remove-overlaps`）** | `MJ` | `60,787` (`54,576` / `11,474`) | `60,783` / **`0`** | **`408,236` (`-60.4%`)** | **`33,544,036 B` (`-5.4%`)** | `48.45s` | `0` / `0` | `0.9933` / `0.9690` |
| 文選ゴシック `v4` + PR #59（`--remove-overlaps`） | `GJ` | `9,422` (`9,422` / `0`) | `9,420` / **`0`** | **`56,733` (`-66.4%`)** | **`5,479,408 B` (`-8.8%`)** | `6.86s` | `0` / `0` | `0.9944` / `0.9788` |

3. **静的 Fit-Gap ビューア更新値**:
   - **明朝 (`site/public/fit-gap/data/`)**: `70,204` 字（`IPAmj` `60,783` `MeanIoU = 0.5087`, `acgjm_clean` `6,714` `0.4985`, `acgjm_ai` `2,706` `0.8666`）を `2,194` シート・`275` 詳細シャード（`301.14 MiB`）で出力。
   - **ゴシック (`site/public/fit-gap/data-gothic/`)**: `45,368` 字（`NotoSansCJKjp` Tier 1 `45,364` `MeanIoU = 0.5104`, `tier1_kanji` `30,937` `0.5984`, `tier1_kana` `201` `0.5220`）を `1,418` シート・`178` 詳細シャード（`168.02 MiB`）で出力。

## Stage 12: 多目的パラメーター最適化基盤（`--scope multi-objective`）と 70k 全件検証（`mincho-v6` / `gothic-v4` 据え置き判定）

1. **多目的最適化器・高速化・境界整合の実装**:
   - **[`params.rs`](../crates/moji-kage-engine/src/params.rs) & [`engine_tests.rs`](../crates/moji-kage-engine/tests/engine_tests.rs)**: [`GothicParams::tunable_specs`](../crates/moji-kage-engine/src/params.rs) と [`GothicParams::tunable_kana_balance_specs`](../crates/moji-kage-engine/src/params.rs) の探索境界を現行規定値と整合させ（`hook_left_dx <= 36.0`・`hook_left_dy >= 0.0`・`sweep_tip_w >= 0.04`・`kana_ornament_scale >= 0.20`・`kana_scale_x <= 1.15`・`kana_short_y_boost <= 0.50`）、エントリー時のクランプを解消した。回帰テスト `default_params_lie_within_tunable_specs_bounds` を追加。
   - **[`quality.rs`](../crates/moji-kage-eval/src/quality.rs) & [`metrics.rs`](../crates/moji-kage-eval/src/metrics.rs)**: 最適化ループでのトポロジ評価・距離変換・穴数計数をゼロアロケーション化するため、参照画像側の [`PreparedRefTopology`](../crates/moji-kage-eval/src/quality.rs)（`TopoEvalScratch`）とスレッドローカルな `EdtScratch` / `CounterScratch` を導入し、厳密等価テスト `prepared_ref_topology_matches_compute_topology_summary` を追加した。
   - **[`corpus.rs`](../crates/moji-kage-eval/src/corpus.rs)・[`optimize.rs`](../crates/moji-kage-eval/src/optimize.rs)・[`gothic/optimize.rs`](../crates/moji-kage-eval/src/gothic/optimize.rs)・[`main.rs`](../crates/moji-kage-cli/src/main.rs)**: IPAmj IVS サンプルを Unicode 全体へ層化抽出（最大 `60` ペア）へ拡張し、`tune` / `tune-gothic` に `--scope multi-objective`・`--ai-catalog`・`--overlay-kage` を統合した（`score_params_multi_objective`・`score_gothic_params_multi_objective`・偽新規穴ペナルティ単体テスト `score_params_multi_objective_penalizes_spurious_new_counters`）。

2. **Sweep 1（`mo1`）・Sweep 2（`mo2`）フルスケール監査結果（基準: `mincho-v6` / `gothic-v4` + PR #59）**:

   **明朝（`quality-audit` 70,203 字 & `audit-all`）**:

| 指標 / コホート | 基準 (`mincho-v6` + PR #59) | Sweep 1 (`mo1`) | Sweep 2 (`mo2`) |
| :--- | :---: | :---: | :---: |
| `overall_all` `IoU128` / `IoU48` / `IoU24` / `IoU16` | `0.52151` / `0.51265` / `0.54788` / `0.55788` | `0.51848` / `0.50930` / `0.54477` / `0.55455` | `0.52093` / `0.51179` / `0.54710` / **`0.55881`** |
| `overall_all` `MInkDiff` / `MC24%` | `+0.00383` / `87.42%` | **`-0.00012`** / `86.74%` | `+0.00229` / `86.69%` |
| `overall_all` `TopoErr` (`open` / `new` / `miss`) | `22,162` (`2,847` / `36,567` / `474`) | **`21,089`** (`2,909` / **`33,839`** / `485`) | `22,299` (**`2,769`** / `36,976` / `480`) |
| `overall_all` `TGaps` (`decl` / `prox`) | `1,177` (`29` / `1,150`) | `1,261` (`33` / `1,231`) | `1,244` (`31` / `1,215`) |
| `acgjm_ai` (`N=2,706`) `M_IoU128` / `M_IoU24` / `M_TopoErr` / `TGaps` | `0.86656` / `0.85985` / `54` / `22 (d=8)` | `0.86346` / `0.85743` / `132` / `28 (d=10)` | **`0.86762`** / **`0.86173`** / `138` / `28 (d=10)` |
| `IVS` (`8,261` pairs) `margin` / `confused` / `collapsed` | `+0.01586` / `2,861` / `59` | `+0.01565` / `2,895` / `65` | `+0.01568` / `2,866` / `59` |
| `audit-all` `ipamj_total` (`60,783`) `MeanIoU` / `Cham` / `InkDiff` / `Ctrs` | `0.50869` / `1.6387px` / `+0.00363` / `0.94909` | `0.50568` / `1.6398px` / `-0.00035` / `0.94632` | `0.50807` / **`1.6373px`** / `+0.00212` / `0.94738` |
| `audit-all` `acgjm_clean` (`6,714`) `MeanIoU` | `0.49851` | `0.49538` | `0.49768` |

   **ゴシック（`audit-gothic` & `quality-audit`）**:

| 指標 / コホート | 基準 (`gothic-v4` + PR #59) | Sweep 1 (`mo1`) | Sweep 2 (`mo2`) |
| :--- | :---: | :---: | :---: |
| `tier1_overall` (`45,364`) `MeanIoU` / `Cham` / `InkDiff` / `Ctrs` | `0.51043` / `2.3963px` / `-0.00211` / `0.95616` | **`0.51046`** / **`2.3880px`** / `-0.00590` / `0.95489` | `0.50854` / `2.3960px` / `-0.00478` / `0.95447` |
| `tier1_kanji` (`30,937`) `MeanIoU` / `InkDiff` / `Ctrs` | `0.59845` / `-0.00055` / `0.96542` | `0.59706` / `-0.00665` / `0.96176` | `0.59618` / `-0.00545` / `0.96212` |
| `tier1_kana` (`201`) `MeanIoU` / `Cham` / `InkDiff` / `Ctrs` | `0.52198` / `2.6518px` / `+0.00758` / `0.99801` | `0.51653` / `2.6039px` / `-0.00097` / `0.99502` | **`0.52257`** / **`2.6232px`** / **`+0.00576`** / **`1.00000`** |
| `tier1_high_density` (`33,617`) / `tier1_nonkanji` (`14,226`) `MeanIoU` | `0.49298` / `0.31885` | **`0.49336`** / **`0.32203`** | `0.49148` / `0.31776` |
| `QA` `GTGaps` / `GC24%` / `IVS collapsed(G)` | `567` / `99.71%` / `108` | **`563`** / `99.60%` / `106` | `784` / `99.69%` / **`102`** |
| `acgjm_ai` (`N=2,706`) `GTGaps` / `zero_ctr128` / `ctr_loss>=2` | `15` / `6` / `3` | `30` / `12` / `8` | `76` / `21` / `14` |

3. **ゼロ回帰ゲート判定と既定プリセット据え置き判断**:
   - **明朝**: Sweep 2 (`mo2`) で `acgjm_ai MeanIoU` (`0.86656 -> 0.86762`) や全件 `Chamfer` (`1.6387 -> 1.6373px`)・`IoU16` は伸びたものの、細線化側に振れて全件 `overall IoU128` (`0.52151 -> 0.52093`)・`ipamj_total Ctrs` (`0.94909 -> 0.94738`)・`TopoErr`（`22,162 -> 22,299`, `acgjm_ai` `54 -> 138`）・`TGaps`（`1,177 -> 1,244`）がゼロ回帰ゲートを下回ったため、`mincho-v7` への無理な昇格は見送り **`mincho-v6` を維持** した。
   - **ゴシック**: Sweep 2 (`mo2`) で仮名コホート（`tier1_kana MeanIoU 0.52198 -> 0.52257`, `Ctrs 1.00000`）は顕著に改善した一方、`density_global_thresh` 低下（`9.52 -> 7.87`）と `open_end_ext` 縮小（`0.228 -> 0.150`）により漢字コホート `MeanIoU`（`0.59845 -> 0.59618`）および `acgjm_ai`（`GTGaps 15 -> 76`, `zero_ctr 6 -> 21`）が後退したため、`gothic-v5` への昇格も見送り **`gothic-v4` を維持** した。
   - この結果は、グローバルな線形スタイルパラメーター調整単体が現行エンジンのパレートフロンティア近傍に達していることを裏付けており、次段階では **KAGE 定義パッチ・部品共有構造・AI GJ / IVS の直接修正** によってトポロジ欠陥と結合隙間を局所解消する方針を採る。

## Stage 13: 版・描画プロファイル制御型の部品置換基盤（Issue #63）

1. **参照版セレクタ・プロファイル駆動オーバーレイ・静的検証（`moji-kage-format`）**:
   - [`subst.rs`](../crates/moji-kage-format/src/subst.rs) に [`VersionSelector`](../crates/moji-kage-format/src/subst.rs)（`latest_only` / `any` / `exact` / `range`）・[`PartSubstitutionRule`](../crates/moji-kage-format/src/subst.rs)・[`PartSubstitutionProfile`](../crates/moji-kage-format/src/subst.rs)（`extends` 継承対応）・[`PartSubstitutionConfig`](../crates/moji-kage-format/src/subst.rs)（JSON および `subst_parts.conf` 形式 [`from_subst_parts_conf`](../crates/moji-kage-format/src/subst.rs)）・[`ResolvedPartProfile`](../crates/moji-kage-format/src/subst.rs)・非破壊ラッパー [`ProfiledGlyphStore`](../crates/moji-kage-format/src/subst.rs) を実装した（`std::fs` 非依存のため Web KAGE Studio の `wasm32-unknown-unknown` 構成とも共有可能）。
   - [`expand.rs`](../crates/moji-kage-format/src/expand.rs) および [`doc.rs`](../crates/moji-kage-format/src/doc.rs) で [`GlyphStore::get_exact`](../crates/moji-kage-format/src/expand.rs) / [`GlyphStore::resolve_component`](../crates/moji-kage-format/src/expand.rs) を追加し、`99:` 参照ごとにベースストアの `@N -> latest` フォールバックより先にプロファイル規則を評価するよう統合した。あわせて `validate_profile`（`MissingTarget`・`RuleChainCycle`・`ExpansionCycle`・`MissingTargetDependency` の検出）・`inspect_glyphs_with_profile` / `SubstitutionImpactBuilder`・[`SubstitutionEvent`](../crates/moji-kage-format/src/expand.rs) トレースを整備した。
   - [`dump.rs`](../crates/moji-kage-format/src/dump.rs) に [`populate_dump_history_for_refs`](../crates/moji-kage-format/src/dump.rs) を追加し、ベースダンプから未参照の `@N` 置換先リビジョンと推移的依存だけを `dump_all_versions.txt` から事前ロードできるようにした。

2. **承認済みプロファイルパック・CLI / プレビュー / フォントビルド統合**:
   - [`part-substitution-profiles.json`](../data/part-substitution-profiles.json) に `default`（置換なし）と `approved-tgap`（PR #59 で多字種ゲート検証済みの共有部品 `u7a74-03` latest・`u7a74-03@11`・`u5b80-03@8` の 3 規則）を定義した。
   - [`parts_profile.rs`](../crates/moji-kage-cli/src/parts_profile.rs)・[`main.rs`](../crates/moji-kage-cli/src/main.rs)・[`build_font.rs`](../crates/moji-kage-cli/src/build_font.rs)・[`serve.rs`](../crates/moji-kage-cli/src/serve.rs)・[`export_site.rs`](../crates/moji-kage-cli/src/export_site.rs) に `--parts-config` / `--parts-profile`（`serve` では `/api/glyph/*`・`/api/tile/*` の `?profile=` 動的切替にも対応）および影響監査コマンド `inspect-parts` を統合した。AI GJ カタログの凍結ストア（`overlay.frozen` / `ai_frozen`）はプロファイル置換の対象外に保ち、他プロファイル導入時の欠損波及を防止した。
   - [`moji-kage-editor`](../crates/moji-kage-editor/src/state.rs) のプレビュー描画・部品展開・SVG/TTF 出力に `ProfiledGlyphStore` を組み込み、単体テスト [`preview_and_font_build_expansion_match_under_part_profile`](../crates/moji-kage-editor/src/engine_bridge.rs) で両経路の展開一致を検証した。

3. **約 7 万字実コーパスでの影響・品質検証（`mincho-v6` / `gothic-v4` + `gj-catalog.json`）**:
   - **`inspect-parts` 影響集計（非 AI `67,500` 字）**:
     - `approved-tgap`（[`part-substitution-profiles.json`](../data/part-substitution-profiles.json)）: `valid = true`・診断エラー `0`、対象 **`957` 字 / `961` ヒット**（`u7a74-03` latest: `464` 字・`u7a74-03@11`: `63` 字・`u5b80-03@8`: `431` 字 / `434` ヒット）。対象外リビジョン（`u5b80-03` latest 等）は非改変。
     - `/tmp` 実験用範囲ピン留め試行（`radical-range-trial`: `approved-tgap` を継承し `u6c35-01 >=10,latest -> u6c35-01@8` と `u72ad-01 >=13,latest -> u72ad-01@5` を追加）: `valid = true`・診断エラー `0`、対象 **`4,238` 字 / `4,296` ヒット**（`u6c35-01`: `2,691` 字 / `2,694` ヒット [`latest`, `@10`, `@13`, `@14`, `@16`]、`u72ad-01`: `640` 字 / `641` ヒット）。
   - **70k `quality-audit` 比較（`N = 70,203` 字クリーン評価）**:

| 指標 / コホート | ベースライン（オーバーレイなし） | `approved-tgap`（同梱プロファイル） | `/tmp` `radical-range-trial`（未採用試行） |
| :--- | :---: | :---: | :---: |
| `overall_all` `IoU128` / `IoU48` / `IoU24` / `IoU16` | `0.52151` / `0.51265` / `0.54788` / `0.55788` | `0.52151` / `0.51265` / `0.54788` / `0.55788` | `0.52122` / `0.51230` / `0.54757` / `0.55802` |
| `overall_all` `TopoErr` (`open` / `new` / `miss`) | `22,163` (`2,848` / `36,567` / `474`) | `22,163` (`2,848` / `36,567` / `474`) | `22,298` (`2,848` / `36,779` / `475`) |
| `overall_all` 明朝 `TGaps` (`decl` / `prox`)・`MC24%` | `1,178` (`30` / `1,150`)・`87.42%` | `1,178` (`30` / `1,150`)・`87.42%` | `1,178` (`30` / `1,150`)・`87.46%` |
| `overall_all` ゴシック `GTGaps` (`g_decl_tot` / `g_prox_tot`)・`GC24%` | `575` (`8` / `650`)・`99.71%` | **`568` (`1` / `650`)**・`99.71%` | `568` (`1` / `650`)・`99.70%` |
| `acgjm_clean` (`N = 6,714`) `IoU128` / `TopoErr` / `TGaps` / `GTGaps` | `0.49851` / `1,744` / `103` / `43` | `0.49851` / `1,744` / `103` / `43` | **`0.49904`** / `1,753` / `103` / `43` |
| `acgjm_ai` (`N = 2,706`) `IoU128` / `TopoErr` / `TGaps` / `GTGaps` | `0.86656` / `54` / `22` / `15` | `0.86656` / `54` / `22` / `15` | `0.86656` / `54` / `22` / `15` |
| `IVS` (`8,261` ペア) `margin` / `confused` / `collapsed(M/G)` | `+0.01586` / `2,861` / `59` / `108` | `+0.01586` / `2,861` / `59` / `108` | `+0.01587` / `2,864` / `58` / `108` |

   - **評価と判断**: `approved-tgap` は `IVS`・`acgjm_ai` への悪影響ゼロのままゴシック宣言 T-gap 総数を `8 -> 1`（`GTGaps 575 -> 568`）へ削減した一方、一括範囲ピン留め試行（`radical-range-trial`）では `acgjm_clean IoU128` 改善（`+0.00053`）と引き換えに全体 `IoU128` 低下（`-0.00029`）・`TopoErr +135`・`IVS confused +3` の副作用が観測された。そのため広範囲な仮説ルールはリポジトリの既定パックへ混入させず、`inspect-parts` と 70k `quality-audit` で非回帰を確認した規則のみをプロファイルへ昇格する運用を確立した。

4. **プレビュー（`render`）vs フォントビルド（`build-font --verify true`）パリティ検証**:
   - 代表 5 字（`jmj-032627` [`u7a74-03` latest], `jmj-012932` [`u7a74-03@11`], `jmj-056654` [`u5b80-03@8`], 非対象対照 `jmj-000740` [`u5b80-03` latest], 試行比較 `jmj-015227` [`u6c35-01` latest]）を `baseline` / `approved-tgap` / `radical-range-trial` でそれぞれ `render --report-json` と `build-font --verify true` に通した結果、`substitution_summary`（影響字種数・ヒット数 `0 / 3 / 4` および解決ペア集合）が完全一致し、非該当字種（`jmj-000740` 等）の画像バイト列が厳密一致、ビルド済み TTF 検証も全構成で `outline_draw_errors = 0`・`raster_parity min_iou = 0.9462`（`mean_iou = 0.9839〜0.9842`）を達成した。

## Stage 14: OpenType/CFF 直接出力（Issue #64）

1. **クリーンルーム CFF v1.0 / Type 2 CharString エンコーダ（`moji-kage-font`）**:
   - [`cff.rs`](../crates/moji-kage-font/src/cff.rs) に KAGE エンジンが出力する 3 次ベジェ曲線（`PathEl::CurveTo`）を 2 次近似せずそのまま Type 2 `rrcurveto` / `hvcurveto` / `vhcurveto` にエンコードする CFF v1.0 ビルダーを実装した（既存の 2 次ベジェ曲線は 3 次へ昇格し、直線は `rlineto` / `hlineto` / `vlineto` を使用）。
   - PostScript 規約に合わせ、KAGE 空間（y 下向き外輪郭正面積）→ フォント EM 空間（y 上向き外輪郭負面積）への変換後にサブパスを反転し、**外側輪郭 CCW（正面積）・穴輪郭 CW（負面積）**を保証した。Type 2 スタック上限（48 要素）を超える長大輪郭は自動フラッシュ分割（曲線 7 本＝42 引数 / 直線 23 本＝46 引数ごと）し、`i16` 整数座標範囲・`defaultWidthX` / `nominalWidthX` 幅差分・`Charset` Format 0/2 の自動選択に対応した。
   - グリフ名の追加文字列が 16-bit SID 上限（65,000）以内に収まる規模（MJ `60,787` 字・GJ `9,422` 字を含む全構成）では Name-keyed CFF1 として出力し `skrifa::MetadataProvider::glyph_names()` で実グリフ名を保持する一方、上限超過時は `Adobe-Identity-0` CID-keyed CFF1（`ROS` / `CIDCount` / `FDArray` / `FDSelect` Format 3）へ自動フォールバックする構成とした。
   - [`metrics.rs`](../crates/moji-kage-font/src/metrics.rs) に [`FontMetrics::cff_default`](../crates/moji-kage-font/src/metrics.rs)（`1000` UPEM・`ascender = 880`・`descender = -120`）を追加し、[`builder.rs`](../crates/moji-kage-font/src/builder.rs) で [`FontFormat::{Ttf, Otf}`](../crates/moji-kage-font/src/builder.rs) と [`build_font`](../crates/moji-kage-font/src/builder.rs) / [`build_otf`](../crates/moji-kage-font/src/builder.rs) を統合した。OTF 時は `OTTO` SFNT ヘッダ・`CFF ` テーブル・`post` v3.0・`maxp` v0.5 を出力する（従来の既定 `TTF` / `2048` UPEM・[`build_ttf`](../crates/moji-kage-font/src/builder.rs) は完全維持）。なお CFF ヒンティング（`BlueValues` / `StdHW` / `StemSnap`）は Issue #64 のスコープ外とした。

2. **検証・CLI / ビルドスクリプト対応**:
   - [`verify.rs`](../crates/moji-kage-font/src/verify.rs) に TTF/OTF 両対応の [`verify_font`](../crates/moji-kage-font/src/verify.rs) と [`verify_font_raster_parity`](../crates/moji-kage-font/src/verify.rs) を実装し、`outline_format`（`"glyf"` / `"cff"`）・`total_cubic_commands`・`total_quad_commands` 計測および `post` v3.0 / `maxp` v0.5 整合検査を追加した（既存 [`verify_ttf`](../crates/moji-kage-font/src/verify.rs) / [`verify_ttf_raster_parity`](../crates/moji-kage-font/src/verify.rs) も後方互換ラッパーとして維持）。
   - [`main.rs`](../crates/moji-kage-cli/src/main.rs)・[`build_font.rs`](../crates/moji-kage-cli/src/build_font.rs)・[`build_bunsen_fonts.sh`](../scripts/build_bunsen_fonts.sh) に `--format <ttf|otf>`（既定 `ttf`）を追加し、`--format otf` 指定時は `1000` UPEM・半角 `500`・全角 `1000` で `Bunsen*-MJ.otf` / `Bunsen*-GJ.otf` を生成する。

3. **約 7 万字実コーパスでの TTF vs OTF 計測結果（`approved-tgap` + `gj-catalog.json`, `--set all --verify true`）**:
   - 全 8 構成で `glyph_count`（MJ `60,787` / GJ `9,422`）・`cmap`（MJ `54,576` / GJ `9,422`）・`IVS`（MJ `11,474` / GJ `0`）・半角/全角カウントが TTF/OTF 間で厳密一致し、`checked_cmap_failed = 0`・`checked_ivs_failed = 0`・`outline_draw_errors = 0`・`non_finite_coords = 0` を達成した。

| 構成・ボリューム | TTF サイズ (`2048` UPEM) | OTF サイズ (`1000` UPEM) | 容量比 (OTF/TTF) | TTF 生成時間 | OTF 生成時間 | TTF コマンド数 (`quad`) | OTF コマンド数 (`cubic`) | `skrifa` パリティ (TTF / OTF min IoU) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Mincho Std — MJ** | `48,037,032 B` | `41,307,412 B` | `85.99%` | `17.94s` | `10.08s` | `11,843,072` (`6,138,315`) | `9,728,529` (`4,047,230`) | `0.9917` (min `0.9671`) / `0.9904` (min `0.9666`) |
| **Mincho Std — GJ** | `8,313,312 B` | `7,090,672 B` | `85.29%` | `1.40s` | `1.14s` | `2,021,792` (`1,106,164`) | `1,625,858` (`718,687`) | `0.9878` (min `0.9237`) / `0.9884` (min `0.9495`) |
| **Mincho Clean — MJ** | `45,519,092 B` | `40,853,416 B` | `89.75%` | `53.98s` | `47.60s` | `11,147,734` (`5,776,377`) | `9,392,702` (`4,119,892`) | `0.9919` (min `0.9674`) / `0.9906` (min `0.9660`) |
| **Mincho Clean — GJ** | `7,585,236 B` | `6,831,376 B` | `90.06%` | `8.22s` | `7.96s` | `1,829,435` (`972,478`) | `1,542,583` (`701,002`) | `0.9880` (min `0.9242`) / `0.9886` (min `0.9493`) |
| **Gothic Std — MJ** | `35,454,848 B` | `29,846,896 B` | `84.18%` | `14.29s` | `8.03s` | `8,766,957` (`4,157,106`) | `7,187,151` (`2,577,317`) | `0.9931` (min `0.9687`) / `0.9909` (min `0.9723`) |
| **Gothic Std — GJ** | `6,008,404 B` | `5,031,612 B` | `83.74%` | `1.15s` | `0.93s` | `1,464,974` (`698,500`) | `1,205,108` (`438,659`) | `0.9942` (min `0.9787`) / `0.9934` (min `0.9659`) |
| **Gothic Clean — MJ** | `33,544,012 B` | `30,450,416 B` | `90.78%` | `40.59s` | `34.40s` | `8,674,561` (`3,797,771`) | `7,366,305` (`2,659,825`) | `0.9933` (min `0.9690`) / `0.9908` (min `0.9720`) |
| **Gothic Clean — GJ** | `5,479,444 B` | `4,942,208 B` | `90.20%` | `5.70s` | `5.41s` | `1,395,667` (`600,154`) | `1,200,350` (`428,057`) | `0.9944` (min `0.9788`) / `0.9933` (min `0.9659`) |

   - **FreeType（Pillow `ImageFont.truetype`）視覚・輪郭パリティ検証**:
     - 代表 11 字（`一`, `口`, `永`, `国`, `明`, `鬱`, `あ`, `の`, `A`, 面16 GJ `U+100000`, `U+100001`）を FreeType 経由でラスタライズし、全構成で欠落ゼロ・正常な外側 CCW / 穴 CW ワインディングを確認した。`@256px` の TTF vs OTF IoU は **Mincho Std mean `0.9787` (min `0.9406`)・Mincho Clean mean `0.9768` (min `0.9371`)・Gothic Std mean `0.9829` (min `0.9610`)・Gothic Clean mean `0.9786` (min `0.9581`)**。`@128px` では CFF 無ヒント構成に対する FreeType 既定オートヒンタの極細横画（`口` 2px 前後）エッジスナップ差により Mincho Std `口` が `0.8403` となるものの、同一輪郭が `@256px` では `0.9561`（`@512px` では `0.9688`、Gothic Clean `@512px` で `0.9998`）へ収束し、輪郭の忠実な 3 次保持と容量 `9〜16%` 削減・ビルド高速化（標準版総計 `46.08s -> 31.39s` / `35.63s -> 29.01s`）を両立した。

## Stage 15: TrueType ヒンティングの小サイズ（9〜18 ppem）検証（Issue #65）

1. **クリーンルーム純 Rust オプトイン TrueType ヒンティング試作（`moji-kage-font`）**:
   - [`tt_hint.rs`](../crates/moji-kage-font/src/tt_hint.rs) に輪郭頂点・オン/オフカーブ座標を一切改変しない純 Rust ヒンティング実装（[`TrueTypeHinting::{None, StemGrid}`](../crates/moji-kage-font/src/tt_hint.rs#L12-L18)・[`HintingTables`](../crates/moji-kage-font/src/tt_hint.rs#L22-L34)・[`hint_simple_glyph`](../crates/moji-kage-font/src/tt_hint.rs#L302-L323)・[`apply_stem_grid_hinting`](../crates/moji-kage-font/src/tt_hint.rs#L363-L430)）を追加した。
   - 外輪郭（CW）と穴輪郭（CCW）の水平・垂直フラットエッジを走査して素性ステム（各軸最大 10 本）を検出し、`fpgm`（`FDEF 0`: `MDAP[1]` + `MDRP[0,1,1,01]` + `SHP[1]/SHP[0]`）・`prep`（`SCANTYPE 2`・`SCANCTRL 0x01FF`・`SMD 64`・`SCVTCI 68`・`MPPEM > 48 => INSTCTRL(1, 1)`）・5 エントリ `cvt `（`[0, top_zone, bottom_zone, std_h_stem, std_v_stem]`）・`gasp` v1 を生成し、`head.flags` に `INSTRUCTIONS_MAY_DEPEND_ON_POINT_SIZE | FORCE_INTEGER_PPEM` を設定して [`builder.rs`](../crates/moji-kage-font/src/builder.rs) に組み込んだ。
   - [`verify.rs`](../crates/moji-kage-font/src/verify.rs) に `max_size_of_instructions` および `skrifa::outline::Engine::Interpreter`（`14.0` ppem）による `hinted_draw_errors` 検査を追加し、CLI（[`main.rs`](../crates/moji-kage-cli/src/main.rs)・[`build_font.rs`](../crates/moji-kage-cli/src/build_font.rs)）へ `--tt-hinting <none|stem-grid>`（既定 `none`）を導入した。

2. **同一輪郭での生成コスト・検証比較（`approved-tgap`, MJ `60,787` 字 / 500 字サブセット）**:
   - 比較対象として無ヒント TTF・純 Rust `StemGrid`・`ttfautohint 1.8.4`・`fontforge 20230101`（謎乃明朝 `AutoHint(); AutoInstr()` 手順）・OpenType/CFF（`.otf`）を同一輪郭から生成して検証した。
   - `ttfautohint` は `-f hani` 非対応（`Unknown script tag 'hani'`）のためシンボルモード `-s -n` で計測したが、Gothic MJ では複雑グリフ（GID `966` `aj8216` / `U+2601`：`225` 輪郭 / `4,722` 点、`13,776 B -> 80,652 B`）が `glyf` 16-bit `instructionLength` 上限を超過ラップアラウンドし `verify-font` で `outline_draw_errors = 1, hinted_draw_errors = 1` を検出した（`-r 24` 指定で解消）。

| バリアント（MJ `60,787` 字 / 一部サブセット） | ファイルサイズ（対 Unhinted 比） | ビルド / 後処理時間 | `max_instr` | `draw_err` / `hinted_err` | `skrifa` パリティ (`mean` / `min`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Mincho Unhinted TTF** | `48,037,032 B` (`100.0%`) | `19.68s` vol (`40.69s` tot) | `0` | `0 / 0` | `0.9917` / `0.9671` |
| **Mincho Rust `StemGrid` TTF** | `53,523,932 B` (`+11.4%`) | `18.89s` vol (`39.74s` tot) | `279` | `0 / 0` | `0.9917` / `0.9671` |
| **Mincho Clean Unhinted TTF** | `45,519,092 B` (`100.0%`) | `56.09s` vol (`77.93s` tot) | `0` | `0 / 0` | `0.9919` / `0.9674` |
| **Mincho Clean Rust `StemGrid` TTF** | `51,066,460 B` (`+12.2%`) | `59.87s` vol (`80.56s` tot) | `279` | `0 / 0` | `0.9919` / `0.9674` |
| **Mincho `ttfautohint -s -n`** | `82,373,584 B` (`+71.5%`) | `65.48s` (後処理のみ) | `57,852` | `0 / 0` | — |
| **Mincho Clean `ttfautohint -s -n`** | `84,128,212 B` (`+84.8%`) | `65.07s` (後処理のみ) | `11,211` | `0 / 0` | — |
| **Mincho `ttfautohint` 500 字 / FontForge 500 字** | `478,336 B` / `483,412 B` (`+57.0%`) | `0.40s` / `6.13s` (`12.23 ms/字`) | `6,484` / `1,076` | `0 / 0` | — |
| **Mincho OTF (CFF)** | `41,307,412 B` | `11.46s` vol (`32.02s` tot) | `—` | `0 / —` | `0.9904` / `0.9666` |
| **Gothic Unhinted TTF** | `35,454,848 B` (`100.0%`) | `15.26s` vol (`36.05s` tot) | `0` | `0 / 0` | `0.9931` / `0.9687` |
| **Gothic Rust `StemGrid` TTF** | `40,771,660 B` (`+15.0%`) | `16.26s` vol (`37.50s` tot) | `279` | `0 / 0` | `0.9931` / `0.9687` |
| **Gothic `ttfautohint -s -n`（既定範囲）** | `107,774,508 B` (`+204.0%`) | `46.45s` (後処理のみ) | (overflow) | `1 / 1` (GID `966`) | — |
| **Gothic `ttfautohint -s -n -r 24`** | `96,946,344 B` (`+173.4%`) | `19.92s` (後処理のみ) | `49,671` | `0 / 0` | — |
| **Gothic `ttfautohint` 500 字 / FontForge 500 字** | `643,168 B` / `381,628 B` (`+66.6%`) | `0.27s` / `3.90s` (`7.78 ms/字`) | `4,587` / `—` | `0 / 0` | — |
| **Gothic OTF (CFF)** | `29,846,896 B` | `8.52s` vol (`28.98s` tot) | `—` | `0 / —` | `0.9909` / `0.9723` |

3. **FreeType（`libfreetype.so.6`）9〜18 ppem 定量評価（Normal / Mono）・Chromium 実機確認**:
   - インク比（対無ヒント `NO_HINTING` 比 `ink`・横画分散 `std`）・懐保持率 `ctr`（`9-12` / `13-18` / 潰れ数 `crushed0`）・`一二三` 分離率 `123bars`・線割れ数 `splits` / 消失 `vanish`・点画残存率 `dots`・IVS 40 ペア × 9 サイズ（`360` 比較）の近接衝突数 `IVS_coll96`（完全一致 `exact0`）を計測した。

| 書体・モード・方式（9〜18 ppem 集計） | `ink` (`std`) | `ctr` (`9-12` / `13-18`, `crushed0`) | `123bars` | `splits` (`vanish`) | `dots` | `IVS_coll96` (`exact0`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Mincho Unhinted (`NO_HINTING`)** | `1.013` (`0.008`) | `0.147` (`0.080` / `0.200`, `119`) | `0.593` | `331` (`4`) | `0.965` | `2/360` (`0`) |
| **Mincho Unhinted (`FT_DEFAULT` autohint)** | `1.326` (`0.095`) | `0.607` (`0.447` / `0.736`, `11`) | `1.000` | `18` (`0`) | `0.891` | `4/360` (`0`) |
| **Mincho Unhinted (`FT_LIGHT` autohint)** | `1.017` (`0.009`) | `0.151` (`0.073` / `0.213`, `117`) | `0.556` | `303` (`6`) | `0.957` | `1/360` (`0`) |
| **Mincho Rust `StemGrid` (`FT_DEFAULT`)** | `1.352` (`0.455`) | `0.470` (`0.287` / `0.616`, `34`) | `1.000` | `74` (`0`) | `0.896` | `5/360` (`0`) |
| **Mincho Clean Rust `StemGrid` (`FT_DEFAULT`)** | `1.316` (`0.423`) | `0.447` (`0.297` / `0.568`, `29`) | `1.000` | `115` (`0`) | `0.905` | `5/360` (`0`) |
| **Mincho `ttfautohint -s` (`FT_DEFAULT`)** | `1.250` (`0.569`) | `0.326` (`0.163` / `0.456`, `82`) | `0.889` | `119` (`0`) | `0.899` | `5/360` (`0`) |
| **Mincho FontForge (`FT_DEFAULT`)** | `1.525` (`0.408`) | `0.545` (`0.370` / `0.685`, `21`) | `1.000` | `44` (`0`) | `0.849` | `4/360` (`0`) |
| **Mincho OTF (CFF, `FT_DEFAULT`)** | `1.070` (`0.032`) | `0.145` (`0.077` / `0.200`, `120`) | `0.593` | `349` (`5`) | `0.955` | `2/360` (`0`) |
| **Mincho IPAmj Reference (`FT_DEFAULT`)** | `1.411` (`0.363`) | `0.496` (`0.317` / `0.640`, `28`) | `1.000` | `44` (`0`) | `0.927` | `6/360` (`0`) |
| **Mincho MONO Unhinted (`FT_MONO`)** | `1.623` (`0.326`) | `0.833` (`0.753` / `0.896`, `3`) | `1.000` | `1` (`0`) | `0.831` | `2/360` (`0`) |
| **Mincho MONO Rust `StemGrid` (`FT_MONO`)** | `1.401` (`0.386`) | `0.649` (`0.483` / `0.781`, `9`) | `1.000` | `46` (`0`) | `0.906` | `9/360` (`1`) |
| **Gothic Unhinted (`NO_HINTING`)** | `1.015` (`0.005`) | `0.617` (`0.394` / `0.794`, `23`) | `0.815` | `10` (`1`) | `0.868` | `13/360` (`0`) |
| **Gothic Unhinted (`FT_DEFAULT` autohint)** | `1.050` (`0.020`) | `0.693` (`0.518` / `0.834`, `9`) | `1.000` | `14` (`0`) | `0.872` | `4/360` (`0`) |
| **Gothic Rust `StemGrid` (`FT_DEFAULT`)** | `1.093` (`0.088`) | `0.673` (`0.468` / `0.837`, `15`) | `1.000` | `12` (`0`) | `0.866` | `8/360` (`0`) |
| **Gothic `ttfautohint -r24` (`FT_DEFAULT`)** | `1.063` (`0.047`) | `0.624` (`0.398` / `0.806`, `22`) | `1.000` | `12` (`0`) | `0.895` | `5/360` (`0`) |
| **Gothic FontForge (`FT_DEFAULT`)** | `1.173` (`0.093`) | `0.714` (`0.556` / `0.839`, `9`) | `1.000` | `21` (`0`) | `0.815` | `11/360` (`0`) |
| **Gothic OTF (CFF, `FT_DEFAULT`)** | `1.090` (`0.037`) | `0.646` (`0.401` / `0.842`, `20`) | `0.815` | `11` (`1`) | `0.842` | `5/360` (`0`) |

   - **評価とトレードオフ（改善点と悪化点）**:
     - **明朝体 `FT_DEFAULT`（無ヒント想定外比較：`NO_HINTING` 比）**: 純 Rust `StemGrid` は無ヒント時のかすれ（`123bars 0.593 -> 1.000`, `splits 331 -> 74`, `vanish 4 -> 0`, `ctr 0.147 -> 0.470`）を大幅に改善し、モノクロ時でも点画残存率（`dots 0.831 -> 0.906`）を回復させた。一方、OpenType/CFF 無ヒント版は `ink 1.070 / ctr 0.145 / 123bars 0.593 / splits 349` と無ヒント TTF と同等に明朝極細横画が弱く出た。
     - **悪化点・回帰**: Unhinted TTF を現代のラスタライザ既定オートヒンタ（FreeType `FT_DEFAULT`）へ委ねた場合と比べると、静的バイトコード付き `StemGrid` は横画太さ分散（`bar_std 0.095 -> 0.455`）・懐保持（`0.607 -> 0.470`）・線割れ（`18 -> 74`）すべてで劣り、モノクロ（`FT_MONO`）では線割れ増加（`1 -> 46`）・Gothic IVS 衝突増加（`6/360 [exact0=1] -> 17/360 [exact0=3]`）も招いた。`FontForge` は高い懐保持を示すが `ink = 1.525` の黒潰れ傾向と `+57〜67%` 容量増・低速性（`12.23 ms/字`、60,787 字外挿約 `743s`）、`ttfautohint` は `+71.5〜204.0%` 肥大と複雑字オーバーフロー（およびモノクロ点画劣化 `0.599`）が課題となった。
     - **ヘッドレス Chromium 実機確認（`9px`〜`18px`・10 書体 `@font-face`）**: 全 10 書体ロード完了（`M_Unhinted:1 ... G_OTF:1`）と IVS ペア（`辺󠄁/辺󠄂`, `葛󠄂/葛󠄃`, `辻󠄂/辻󠄃`, `祇󠄂/祇󠄃`）描画を確認し、`12px〜14px` では OTF (CFF) より `Mincho Unhinted TTF` / `StemGrid TTF` の横画コントラストが鮮明、FontForge は濃く潰れ気味、`16px〜18px` では方式間差が急速に縮まる実挙動を確認した。

4. **結論・採用方針（既定維持＋オプトイン継続）**:
   - **既定ビルドは `--tt-hinting none`（無ヒント TTF）を維持**する。容量増ゼロ・生成高速・`bar_std` 最小であり、現代ブラウザ/OS のランタイム・オートヒンタ（FreeType `FT_DEFAULT` 等）との協調で最もバランスが良い。
   - 同時に、`ttfautohint` / `FontForge` のような外部ツール依存や極端な肥大なしに `0 bytecode errors`・ビルド時間劣化ほぼゼロ（`+11.4〜15.0%` 容量）で動作する純 Rust **`--tt-hinting stem-grid` をオプトイン機能として維持**し、無ヒントをそのまま描画する環境や ClearType 等で明朝横画の補強が必要な用途向けに選択肢を残す。

---

## Stage 16: OpenType/CFF ヒンティング実装と 9〜18 ppem 検証

TTF の `glyf` 向けヒント（Stage 15）は外部オートヒンタより小容量かつ安全だった一方、Web/Linux 等の近代環境では CFF の 3 次ベジェそのままの OpenType/CFF（`.otf`）に対し **Private DICT + Type 2 CharString ヒンティング（`hstem`/`vstem`/`cntrmask`/`hintmask`）** を実装することで、輪郭を一切歪めずに Adobe/FreeType CFF ヒンタ（`hinting-engine=1`）と協調できる。本ステージでは外部ツール不要の純 Rust クリーンルーム CFF ヒンタを実装し、70,207 グリフ規模の検証・FreeType 3 モード（`no-stem-darkening=1`, `darken=ON`, `FT_MONO`）および実機 Chrome による 9〜18 ppem 評価を実施した。

1. **クリーンルーム純 Rust OpenType/CFF ヒンティング設計（`crates/moji-kage-font`）**:
   - **`cff_hint.rs`（`CffHinting::{Auto, None}`・既定 `Auto`）**:
     - **Private DICT 自動校正（`CffPrivateHintParams::from_glyphs`）**: 全グリフの実測 H/V ステム幅ヒストグラムから最頻値 `StdHW` / `StdVW` および最大 6 モード昇順の `StemSnapH` / `StemSnapV` を抽出し、CJK em-box アライメントを有効化する `BlueValues = [-scale_1000(250, upem), -scale_1000(250, upem), scale_1000(1100, upem), scale_1000(1100, upem)]`（UPEM=1000 で `[-250, -250, 1100, 1100]`）、`BlueScale = 0.039625`、`BlueShift = 7`、`BlueFuzz = 1`、`LanguageGroup = 1` を生成（`Noto Serif/Sans CJK JP` の漢字 FD と同構成）。
     - **Type 2 ステム・マスク生成（`compute_glyph_cff_hints`）**: 直線辺＋3 次ベジェ極値・端点水平/垂直接線から対向エッジを抽出し、同輪郭または逆巻き（外輪郭 CCW ↔ 穴 CW）ペアを優先検出。スタック上限（48）に収まる `MAX_H_STEMS = 23` / `MAX_V_STEMS = 23` 上限、縦線専用グリフ（`丨`・`川`）向けゴーストヒント（`-21`/`-20`）、X 重複する 3 本以上の H ステム群への `cntrmask`、重複ステム存在時の輪郭別優先 `hintmask` および Clean 輪郭の水平バー接続位置に同期した輪郭途中 `hintmask` 切替を実装。
     - **KAGE 重複輪郭対策（`pair_stems` 修正）**: `--remove-overlaps` 無効（Std）時は直交画の端辺が相手画の中心線内部に貫入し、第 3 の外輪郭（CCW）の内部端辺が本来 60 単位ある縦画・31 単位ある横画を分断して半幅ノイズステム（28/14 単位）を生む問題を確認。`valid_geometry` のブロッカー判定を「同輪郭または穴（CW）輪郭」に限定し、Pass 2 フォールバックを「穴輪郭同士（`Clean` の `日`/`目`/`田` 中段バー等）のみ」に制限した結果、Std でも `口`/`日`/`王`/`正`/`明`/`目` および `StdVW` が Clean と一致する完全なステム集合を得た。
   - **`cff.rs` / `verify.rs` / CLI 統合**:
     - `encode_charstring` に先頭幅デルタ＋デルタ符号化 `hstem`/`vstem`/`hstemhm`/`cntrmask`/暗黙 `vstemhm`+`hintmask`・`hintmask` 分割出力を追加、`build_cff_table` に Private DICT オペレータ群を追加。
     - `verify.rs` で CFF に対する `skrifa` Adobe CFF ヒンタ実行（`14.0 ppem`, `hinted_draw_errors`）および Top DICT / `FDArray` / CharString 走査による `CffHintingReport` を検証可能に拡張。
     - `moji-kage build-font` と `scripts/build_bunsen_fonts.sh` に `--cff-hinting <auto|none>`（既定 `auto`）を追加。

2. **70,207 グリフ（MJ 60,787 + GJ 9,422）ビルド＆ `skrifa` 検証結果**:
   - 全 10 ビルドで **`draw_err = 0`・`hinted_err = 0`・`non_finite_coords = 0`**、`skrifa` ラスタ一致度（Unhinted との比較維持）も `mean IoU 0.9884〜0.9934`（変化なし）、サイズ増加は **`+7.22%〜+9.61%`**、ヒント付与に伴うビルド時間増は MJ あたりわずか `+0.49s〜+1.47s` で完結した。

   | バリアント | サイズ (bytes) | 容量比 (vs Unhinted) | 描画時間 | `StdHW` / `StdVW` | `StemSnapH` | `StemSnapV` | H/V ステム数 (MJ: 60,784 / GJ: 9,421 hinted) | `hintmasks` / `cntrmasks` |
   | --- | ---: | ---: | ---: | --- | --- | --- | --- | --- |
   | `Mincho MJ Unhinted` | 41,307,412 | — | 15.04s | `None` / `None` | `[]` | `[]` | `0` / `0` | `0` / `0` |
   | `Mincho MJ Hinted (Std)` | 44,602,860 | +7.98% | 16.18s | `29` / `57` | `[29]` | `[52, 57]` | `379,620` / `377,448` | `51,320` / `50,851` |
   | `Mincho MJ Clean Unhinted` | 40,853,416 | — | 58.02s | `None` / `None` | `[]` | `[]` | `0` / `0` | `0` / `0` |
   | `Mincho MJ Clean Hinted` | 43,801,756 | +7.22% | 58.51s | `29` / `56` | `[29]` | `[56, 61]` | `367,940` / `363,871` | `49,100` / `50,273` |
   | `Gothic MJ Unhinted` | 29,846,896 | — | 11.03s | `None` / `None` | `[]` | `[]` | `0` / `0` | `0` / `0` |
   | `Gothic MJ Hinted (Std)` | 32,715,024 | +9.61% | 12.50s | `56` / `68` | `[51, 56, 61, 66]` | `[63, 68, 74, 82]` | `364,278` / `332,074` | `45,892` / `51,237` |
   | `Gothic MJ Clean Unhinted` | 30,450,428 | — | 40.71s | `None` / `None` | `[]` | `[]` | `0` / `0` | `0` / `0` |
   | `Gothic MJ Clean Hinted` | 32,872,684 | +7.95% | 42.37s | `56` / `68` | `[51, 56, 61, 66]` | `[63, 68, 74, 82]` | `350,520` / `311,764` | `43,006` / `50,655` |
   | `Mincho GJ Hinted (Std)` | 7,689,916 | — | 1.95s | `29` / `57` | `[29]` | `[52, 57, 62]` | `59,389` / `59,981` | `8,058` / `7,857` |
   | `Gothic GJ Hinted (Std)` | 5,519,396 | — | 1.62s | `56` / `64` | `[51, 56, 61, 66]` | `[59, 64, 70, 77, 82]` | `54,841` / `49,924` | `6,977` / `7,851` |

   - （参考）`Noto Serif CJK JP` の漢字 FD は `StdHW=30, StdVW=28, LanguageGroup=1`、`Noto Sans CJK JP` の漢字 FD は `StdHW=58, StdVW=63, LanguageGroup=1` であり、自動校正された横画基準幅（明朝 `29`・ゴシック `56`）はほぼ一致した。

3. **9〜18 ppem 定量評価（FreeType 3 モード・`一/二/三` `bar_rows` 診断含む）**:
   - Ubuntu 24.04 の `libfreetype.so.6` 既定（Adobe hinter, `no-stem-darkening=1`）、ステム太らせ有効（`no-stem-darkening=0`、macOS/DirectWrite 相当）、および 1-bit `FT_MONO` の 3 モードで評価（`PPEMS=[9,10,11,12,13,14,15,16,18]`、`40` IVS ペア × 9 = `360` 判定、`bar_rows` は `一/二/三` 中央列 `x = w//2` の非ゼロ画素行数を期待本数で割った平均＝`1.00` が 1px 単一行スナップ）。

   **明朝 MJ（Mincho MJ・9〜18 ppem）**:

   | モード・方式 | `ink` | `bar_std` | `ctr` (`9-12` / `13-18`) | `crushed0` | `123bars` | `bar_rows` | `splits` | `vanish` | `dots` | `IVS_coll96` |
   | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
   | `OTF Unhinted (NO_HINTING)` | 1.070 | 0.026 | 0.144 (0.078 / 0.197) | 120 | 0.593 | 1.35 | 350 | 4 | 0.961 | 1/360 |
   | `OTF Unhinted (FT_DEFAULT, nd=1)` | 1.070 | 0.022 | 0.147 (0.078 / 0.203) | 120 | 0.593 | 1.35 | 349 | 5 | 0.957 | 2/360 |
   | **`OTF Hinted Std (FT_DEFAULT, nd=1)`** | **1.131** | **0.043** | **0.153** (0.081 / 0.211) | 121 | 0.444 | **1.00** | **346** | 7 | **0.964** | **1/360** |
   | `OTF Hinted Clean (FT_DEFAULT, nd=1)` | 1.044 | 0.027 | 0.120 (0.054 / 0.173) | 130 | 0.444 | 1.00 | 335 | 7 | 0.966 | 1/360 |
   | `TTF Unhinted (FT_DEFAULT autohint)` | 1.327 | 0.111 | 0.616 (0.453 / 0.746) | 11 | 1.000 | 1.00 | 18 | 0 | 0.895 | 4/360 |
   | `Noto Serif CJK JP (FT_DEFAULT, nd=1)` | 1.165 | 0.086 | 0.168 (0.057 / 0.257) | 125 | 0.852 | 1.00 | 343 | 0 | 0.977 | — |
   | `OTF Unhinted (darken=ON)` | 1.616 | 0.055 | 0.676 (0.530 / 0.792) | 14 | 0.926 | 1.65 | 32 | 1 | 0.744 | 15/360 |
   | **`OTF Hinted Std (darken=ON)`** | **1.725** | **0.040** | **0.812** (0.686 / 0.914) | **4** | **1.000** | **1.00** | **3** | **0** | 0.694 | **8/360** |
   | `OTF Hinted Clean (darken=ON)` | 1.607 | 0.051 | 0.820 (0.699 / 0.916) | 4 | 1.000 | 1.00 | 3 | 0 | 0.701 | 8/360 |
   | `Noto Serif CJK JP (darken=ON)` | 1.743 | 0.106 | 0.841 (0.726 / 0.932) | 2 | 1.000 | 1.00 | 0 | 0 | 0.771 | — |
   | `MONO OTF Unhinted (FT_MONO)` | 1.450 | 0.292 | 0.772 (0.645 / 0.873) | 10 | 1.000 | 1.00 | 31 | 0 | 0.757 | 0/360 |
   | `MONO OTF Hinted Std (FT_MONO)` | 1.466 | 0.226 | 0.742 (0.591 / 0.862) | 20 | 1.000 | 1.00 | 59 | 0 | 0.816 | 0/360 |
   | **`MONO OTF Hinted Clean (FT_MONO)`** | **1.538** | **0.180** | **0.916** (0.851 / 0.968) | **0** | **1.000** | **1.00** | **0** | **0** | 0.738 | **0/360** |
   | `MONO Noto Serif CJK JP (FT_MONO)` | 1.631 | 0.171 | 0.902 (0.831 / 0.959) | 0 | 1.000 | 1.00 | 0 | 0 | 0.795 | — |

   **ゴシック MJ（Gothic MJ・9〜18 ppem）**:

   | モード・方式 | `ink` | `bar_std` | `ctr` (`9-12` / `13-18`) | `crushed0` | `123bars` | `bar_rows` | `splits` | `vanish` | `dots` | `IVS_coll96` |
   | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
   | `OTF Unhinted (NO_HINTING)` | 1.088 | 0.035 | 0.634 (0.401 / 0.821) | 23 | 0.815 | 1.83 | 10 | 1 | 0.841 | 2/360 |
   | `OTF Unhinted (FT_DEFAULT, nd=1)` | 1.088 | 0.037 | 0.649 (0.412 / 0.838) | 20 | 0.815 | 1.83 | 11 | 1 | 0.842 | 5/360 |
   | **`OTF Hinted Std (FT_DEFAULT, nd=1)`** | **1.127** | **0.050** | **0.729** (0.518 / 0.897) | **14** | **1.000** | **1.27** | 13 | **0** | **0.886** | **4/360** |
   | `OTF Hinted Clean (FT_DEFAULT, nd=1)` | 1.043 | 0.026 | 0.680 (0.460 / 0.856) | 20 | 1.000 | 1.27 | 13 | 0 | 0.911 | 5/360 |
   | `TTF Unhinted (FT_DEFAULT autohint)` | 1.049 | 0.020 | 0.698 (0.533 / 0.829) | 9 | 1.000 | 1.25 | 14 | 0 | 0.872 | 4/360 |
   | `Noto Sans CJK JP (FT_DEFAULT, nd=1)` | 1.078 | 0.064 | 0.714 (0.478 / 0.903) | 13 | 1.000 | 1.52 | 62 | 0 | 0.926 | — |
   | `OTF Unhinted (darken=ON)` | 1.437 | 0.028 | 0.817 (0.658 / 0.944) | 9 | 0.926 | 2.07 | 0 | 1 | 0.618 | 19/360 |
   | **`OTF Hinted Std (darken=ON)`** | **1.488** | **0.041** | **0.871** (0.768 / 0.953) | **0** | **1.000** | **1.73** | **0** | **0** | **0.635** | **16/360** |
   | `OTF Hinted Clean (darken=ON)` | 1.397 | 0.032 | 0.873 (0.776 / 0.950) | 0 | 1.000 | 1.73 | 0 | 0 | 0.651 | 11/360 |
   | `Noto Sans CJK JP (darken=ON)` | 1.427 | 0.086 | 0.917 (0.846 / 0.974) | 0 | 1.000 | 1.96 | 15 | 0 | 0.735 | — |
   | `MONO OTF Unhinted (FT_MONO)` | 1.135 | 0.150 | 0.874 (0.794 / 0.938) | 1 | 1.000 | 1.06 | 0 | 0 | 0.772 | 9/360 |
   | **`MONO OTF Hinted Std (FT_MONO)`** | **1.203** | **0.121** | **0.887** (0.801 / 0.956) | 3 | **1.000** | **1.00** | **0** | **0** | **0.786** | 10/360 |
   | `MONO OTF Hinted Clean (FT_MONO)` | 1.209 | 0.121 | 0.899 (0.838 / 0.947) | 0 | 1.000 | 1.00 | 0 | 0 | 0.768 | 10/360 |
   | `MONO Noto Sans CJK JP (FT_MONO)` | 1.220 | 0.134 | 0.926 (0.882 / 0.962) | 0 | 1.000 | 1.02 | 20 | 0 | 0.845 | — |

   - **知見と正直なトレードオフ**:
     - **横画 1px スナップの実証（`bar_rows`）**: 明朝体 Hinted は `nd=1` でも `bar_rows = 1.35 → 1.00` と `Noto Serif CJK JP`（`1.00`）同等へ改善し、16 ppem でも 1 本あたり単一行に揃う。`nd=1` 指標の `123bars` が `0.593 → 0.444` に見えたのは、太らせ無効時の 29 単位横画（物理被覆 `75〜123/255`）が二値化閾値 `128` を下回るための計測上の境界現象（実際の単一行スナップは向上）。ゴシック体 `nd=1` も `bar_rows = 1.83 → 1.27`（`Noto Sans CJK JP` `1.52` より良好）、`ctr = 0.649 → 0.729`、`123bars = 0.815 → 1.000`、`vanish = 1 → 0` と明確に改善。
     - **ステム太らせ有効（`darken=ON`）での劇的改善**: 明朝 `Hinted Std` は `ctr = 0.676 → 0.812`、`crushed0 = 14 → 4`、`123bars = 0.926 → 1.000`、`splits = 32 → 3` と大幅に改善し、`Noto Serif CJK JP`（`ctr = 0.841, crushed0 = 2`）に肉薄（IVS 衝突も `15/360 → 8/360` へ半減）。ゴシック `Hinted Std` も `ctr = 0.817 → 0.871`、`crushed0 = 9 → 0` を達成。
     - **1-bit `FT_MONO` での `Std` vs `Clean` の構造差**: アンチエイリアスありでは `Std` と `Clean` の差がほぼ消滅（`darken=ON` で `splits = 3 vs 3`）したが、1-bit 画素中心サンプル（`FT_MONO`）では `Mincho Hinted Std` のみが `ctr = 0.772 → 0.742`、`splits = 31 → 59` へ悪化した。ビットマップ検証の結果、非ブール和（`--remove-overlaps` なし）の明朝 `口` では水平バー端点が垂直幹の中間に位置するため無ヒントでも角の 1px 欠けが起き、外縁ステムスナップにより内部継ぎ目の 1px 隙が強調される構造要因と判明。一方、`--remove-overlaps` 併用の `Mincho Hinted Clean` は **`ctr = 0.916, crushed0 = 0, splits = 0, bar_rows = 1.00`** となり `Noto Serif`（`ctr = 0.902`）を上回った。

4. **ヘッドレス Chromium 実機確認（`9px〜18px`・8 書体 `@font-face` + 4 IVS ペア）**:
   - `M_UnhintedOTF`, `M_HintedOTF`, `M_CleanHintOTF`, `M_UnhintedTTF`, `G_UnhintedOTF`, `G_HintedOTF`, `G_CleanHintOTF`, `G_UnhintedTTF` の全 8 書体ロード完了（`:1`）と IVS 4 ペア（`辺+E0101/E0102`, `葛+E0102/E0103`, `辻+E0102/E0103`, `祇+E0102/E0103`）描画を確認。`9px〜12px` において明朝・ゴシックともに Hinted OTF の横画コントラストと視認性が Unhinted OTF より鮮明であり、輪郭破綻は認められない。

5. **採用方針**:
   - **OpenType/CFF ビルド（`--format otf`）では `--cff-hinting auto` を既定**とし、`--cff-hinting none` を無ヒント出力用オプトアウトとして維持する（容量 `+7.2〜+9.6%`・描画時間差 `+0.5〜+1.5s`、`draw_err = 0 / hinted_err = 0`）。
   - 1-bit モノクロ環境（`FT_MONO`）や厳格な重複解消済みクリーン CFF アウトラインが求められる用途では `--remove-overlaps` の併用を推奨する。
   - **TrueType ビルド（`--format ttf`）の既定は `--tt-hinting none` を維持**し（Stage 15 結論）、`--tt-hinting stem-grid` はオプトイン継続とする。

---

## Stage 17: CFF アウトライン整理・CID-keyed 化・サブルーチン圧縮・OTC パック統合（OpenType/CFF 容量半減と 70,207 字単一ファイル配布）

Stage 16 で実装した OTF/CFF ヒント付き 60,787 字ビルド（PR #70：`Mincho Clean 43.80 MB`・`Mincho Std 44.60 MB`・`Gothic Clean 32.87 MB`）は name-keyed（単一 FD・サブルーチンなし）かつ微小ベジェの整理や Type 2 特殊オペレータ圧縮を行っていなかったため容量が大きく、また MJ と GJ が別ファイルに分かれていた。本ステージでは外部ツール（AFDKO 等）に依存しない純 Rust クリーンルーム実装として **1-A（アウトライン整理 + Type 2 演算子圧縮）・1-B（CID-keyed CFF1 化 + 用字別 3-FD 分離）・1-C（Suffix Array + Kasai LCP サブルーチン化 + OTS 互換制約）・1-D（`.otc` / `.ttc` SFNT Collection パック）** を一括実装した。

1. **4 段階のクリーンルーム実装（`crates/moji-kage-font`・`crates/moji-kage-cli`・`scripts/build_bunsen_fonts.sh`）**:
   - **1-A: CFF アウトライン単純化 & Type 2 特化演算子圧縮（`cff_simplify.rs`・`cff.rs`・既定 `--cff-simplify true`）**:
     - Em 空間の量子化前輪郭に対し、極微小セグメント除去（`0.6 * scale`）、連続 G1 3 次ベジェ連鎖のエルミート再フィット（`curv_tol = 1.15 * scale`, `bb_tol = 1.4 * scale`, `ta·tb >= 0.98`）、平坦 3 次ベジェの直線化（`0.65 * scale`）、共線直線の結合（`0.50 * scale`）を適用し、量子化後に閉曲線終端重複点と共線頂点を整理（Mincho Clean の 3 次曲線コマンド数を **`4,119,892 → 1,980,397`（`-51.93%`）** へ削減）。
     - Type 2 CharString エンコーダに交互水平/垂直線・曲線・複合列特化オペレータ（`hmoveto`・`vmoveto`・`hlineto`・`vlineto`・`hvcurveto`・`vhcurveto`・`hhcurveto`・`vvcurveto`・`rlinecurve`・`rcurveline`）と 48 スロット上限内のスタックバッチ符号化を導入。
   - **1-B: CID-keyed CFF1 (`Adobe-Identity-0`) と用字別マルチ FD 分離（`cff.rs`・`cff_hint.rs`・`verify.rs`・既定 `--cff-keying cid`）**:
     - Top DICT に `ROS = ("Adobe", "Identity", 0)`・`CIDCount`・`FDArray`・`FDSelect`（format 0 / format 3 自動選択）を出力し、65,535 SID 上限に依存しない CID-keyed 構造へ移行（従来 name-keyed 互換向けに `--cff-keying name` も維持）。
     - MJ（60,787 字）を **3 FD**（`FD 0`：漢字 / 記号・`LanguageGroup=1`、`FD 1`：仮名・`LanguageGroup=1`、`FD 2`：半角・欧文系・`LanguageGroup=0`）、GJ（9,422 字）を **2 FD**（全角漢字系 `LanguageGroup=1` / 半角欧文系 `LanguageGroup=0`）に自動分類し、FD ごとに `StdHW` / `StdVW` / `StemSnapH` / `StemSnapV` を独立校正。
     - `verify.rs` の CFF 検証を GID 基準走査（`verify_font_with_gids` / `verify_font_raster_parity_by_gid`）に修正し、CID CFF（`< 391` の CID を誤って標準 SID 名と解釈する `skrifa::glyph_names` の罠を回避）と name-keyed CFF の双方を正確に検証可能にした。
   - **1-C: 純 Rust CharString サブルーチン化と Chromium/OTS 互換性対応（`cff_subr.rs`・`builder.rs`・既定 `--cff-subroutinize true`）**:
     - `DrawOp` トークン列上の 2-パス Suffix Array（prefix doubling 5 回・`MAX_SUBR_LEN = 32`）＋ Kasai LCP ＋頻度 `< 2` トークン境界での無損失シングルトン分割を用い、全 60,787 字から繰返し部分列を抽出。複数 FD 横断パターンは `GlobalSubrs`、単一 FD 内パターンは各 FD の `LocalSubrs` へ振り分け、バイアス帯域別の呼出コストモデル（`107 / 1131`）と 4 ラウンド不動点剪定で純減するもののみ採択し、頻度降順に CFF バイアス中心へスロット配置した。
     - **ヘッドレス Chromium OTS 検証で判明した構造制約の修正**: 実機 Chrome の `@font-face` デコード時に `OTS parsing error: CFF : Failed validating CharStrings INDEX` を検出し、合成 `.otf` 二分探索により「Chromium OTS が Type 2 CharString の負の 3 バイト整数（`0x1c` かつ MSB = 1、すなわち `-32768..-1132`）を `callsubr` / `callgsubr` 引数で誤デコードする（`n >= 33,900` でバイアスが `32,768` へ跳ねると発生）」と特定。各 Index のサブルーチン上限を **`MAX_SUBRS_PER_INDEX = 33_899`**（バイアス `<= 1131`、全オペランドを `-1131..=32_767` の 1/2 バイト表現または正の `0x1c` に限定）へ制限しつつ、`!has_local_call` の単一 FD 候補を自動的に `GlobalSubrs` へ逃がす既存パスにより高い圧縮率と **Chromium OTS エラー 0 件** を両立した。
   - **1-D: OpenType Collection（`.otc` / `.ttc`）生成・検証統合（`collection.rs`・`verify.rs`・CLI・シェルスクリプト）**:
     - SFNT Collection ヘッダ（`ttcf` `TTCHeader v1.0`）を出力する `build_sfnt_collection`（ソート済みディレクトリ・`head[8..12]` ゼロ化・複数フェイス間の同一テーブルバイト重複排除）および `verify_collection` を実装。
     - `moji-kage build-font` と `scripts/build_bunsen_fonts.sh` に `--format <ttf|otf|otc>`・`--pack-otc`・`--cff-keying <cid|name>`・`--cff-simplify <true|false>`・`--cff-subroutinize <true|false>` を追加し、MJ + GJ 計 70,207 字を単一の `BunsenMincho.otc` / `BunsenGothic.otc` として梱包・検証（`verify-font` の `ttcf` 対応）できるようにした。

2. **アブレーション評価（`Mincho Clean MJ`・60,787 グリフ）**:
   - Stage 17 の 4 要素が `Mincho Clean MJ` 容量・コマンド数・品質へ与えた寄与を段階別に計測した（PR #70 ベースラインのみ `--parts-profile approved-tgap` 併用、Run A〜D は `data/public-kage-patches.json` + AI GJ 補完ベースで統一）。

   | 段階 | 設定 | サイズ (bytes) | PR #70 比 | 前段比 | 描画時間 | `commands` / `cubics` | `CID` / `FDs` | `GSubrs` / `LSubrs` | パリティ `mean` / `min IoU` |
   | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
   | `PR #70 (Base)` | `name`, 無整理, 無Subr | `43,801,756` | `100.0%` | — | `58.51s` | `9,392,701` / `4,119,892` | `false` / `1` | `0` / `0` | `0.9906` / `0.9660` |
   | `Run A (+op-enc)` | Type 2 特殊演算子圧縮 | `41,623,008` | **`-4.97%`** | `-4.97%` | `55.97s` | `9,392,701` / `4,119,892` | `false` / `1` | `0` / `0` | `0.9906` / `0.9660` |
   | `Run B (+1A)` | `+ cff_simplify` | `29,496,240` | **`-32.66%`** | `-29.13%` | `58.68s` | `7,495,983` / `1,980,397` (`-51.93%`) | `false` / `1` | `0` / `0` | `0.9876` / `0.9635` |
   | `Run C (+1B)` | `+ CID 3-FD` | `28,830,916` | **`-34.18%`** | `-2.26%` | `57.97s` | `7,495,983` / `1,980,397` | `true` / `3` | `0` / `0` | `0.9876` / `0.9635` |
   | **`Run D (+1C 最終)`** | `+ Subr (OTS 33,899 上限)` | **`23,563,492`** | **`-46.20%`** | **`-18.27%`** | `86.92s` | `7,495,983` / `1,980,397` | `true` / `3` | `6,093` / `31,461` (`31,298 / 50 / 113`) | `0.9876` / `0.9635` |

3. **全 4 バリアント 70,207 字 `.otc` リリースビルド結果（`MJ 60,787` + `GJ 9,422` = `70,209` 総グリフ）**:
   - 全 4 バリアント × 2 フェイスすべてで `draw_err = 0`・`hinted_err = 0`・`non_finite = 0` を達成した。

   | バリアント | `MJ.otf` サイズ (PR #70 比) | MJ 時間 | `MJ` `GSubrs` / `LSubrs [FD0/FD1/FD2]` | MJ パリティ | `GJ.otf` サイズ (PR #70 比) | GJ 時間 | `.otc` 単一ファイル (合計時間) |
   | --- | ---: | ---: | --- | --- | ---: | ---: | ---: |
   | **`Mincho Clean`** | **`23,563,492 B`** (`-46.20%`) | `86.92s` | `6,093` / `31,461` [`31,298/50/113`] | `0.9876` / `0.9635` | `4,237,012 B` | `11.05s` | **`27,800,492 B`** (`121.34s`) |
   | **`Mincho Std`** | **`24,566,520 B`** (`-44.92%`) | `43.60s` | `20,467` / `32,961` [`32,670/95/196`] | `0.9868` / `0.9621` | `4,667,420 B` (`-39.30%`) | `3.99s` | **`29,233,928 B`** (`71.03s`) |
   | **`Gothic Clean`** | **`18,934,932 B`** (`-42.40%`) | `63.08s` | `136` / `27,884` [`27,768/29/87`] | `0.9888` / `0.9706` | `3,341,468 B` | `7.58s` | **`22,276,388 B`** (`93.96s`) |
   | **`Gothic Std`** | **`20,639,480 B`** (`-36.91%`) | `30.18s` | `1,307` / `33,317` [`33,141/42/134`] | `0.9886` / `0.9700` | `3,852,860 B` (`-30.19%`) | `2.77s` | **`24,492,328 B`** (`55.86s`) |

   - （注）`Clean` MJ は 1 ファイルを従来の約半分（明朝 `23.56 MB`・ゴシック `18.93 MB`）へ圧縮し、GJ 9,421 字まで同梱した `.otc` でも **`22.28〜29.23 MB`** の単一ファイルで配布可能となった。

4. **FreeType（`libfreetype.so.6`）およびヘッドレス Chromium 実機検証結果**:
   - **FreeType `.otc` 全フェイス検証**: 4 つすべての `.otc`（各 `num_faces = 2`・`face[0] = 60,787` 字・`face[1] = 9,422` 字・Plane-16 `U+100000` 含む）でエラー 0 件の正常描画を確認。
   - **FreeType 品質回帰テスト（対 PR #70 ベースライン・48 字 `128px` + `9〜18 ppem` 3 モード）**:
     - **`Mincho Clean`**: `128px` 無ヒント IoU **`0.9913`**（最小 `ア = 0.9756`）、ヒント付き IoU **`0.9679`**（最小 `3 = 0.8562`）。`9〜18 ppem` すべてで `vanish = 0`（`FT_DEFAULT nd=1`: `ctr 0.354 vs 0.351`, `splits 15 vs 15` / `FT_DARKEN_ON`: `ctr 0.519 vs 0.523`, `splits 12 vs 13` / `FT_MONO`: `ctr 0.686 vs 0.689`, `splits 51 vs 52`）。
     - **`Gothic Clean`**: `128px` 無ヒント IoU **`0.9951`**（最小 `イ = 0.9864`）、ヒント付き IoU **`0.9781`**（最小 `8 = 0.9063`）。`9〜18 ppem` すべてで `vanish = 0`（`FT_DEFAULT nd=1`: `ctr 0.569 vs 0.565`, `splits 19 vs 19` / `FT_DARKEN_ON`: `ctr 0.660 vs 0.655`, `splits 12 vs 12` / `FT_MONO`: `ctr 0.687 vs 0.683`, `splits 69 vs 72`）。
   - **ヘッドレス Chromium OTS・実字形確認**: 全 10 書体（`PR70_Mincho_Clean`・`S17_Mincho_Clean`・`S17_Mincho_Std`・`PR70_Gothic_Clean`・`S17_Gothic_Clean`・`S17_Gothic_Std` の OTF 6 種 ＋ `.otc` 4 種）すべてが `document.fonts.load` で `:1` ロード完了し、**`OTS parsing error = 0` 件** を確認。`9px〜18px` の `鬱・鑿・鷹・龍・鑑・議・明・永・口・一二三`、仮名、半角英数および IVS 4 ペア（`辺󠄁/辺󠄂`, `葛󠄂/葛󠄃`, `辻󠄂/辻󠄃`, `祇󠄂/祇󠄃`）がシステム代替なしで正常描画されることを目視確認した。

5. **CLI・既定構成**:
   - `moji-kage build-font` の OpenType/CFF 既定は `--cff-keying cid --cff-simplify true --cff-subroutinize true --cff-hinting auto` とし、`--format otc` または `--pack-otc` により MJ+GJ 単一 `.otc` を出力可能にした。後方互換やデバッグ用途向けに `--cff-keying name`・`--cff-simplify false`・`--cff-subroutinize false` オプションを保持している。

---

## Stage 18: 縦書き OpenType 対応（`VORG`・`GSUB vert`・`vhea`/`vmtx` 整合・UAX #50 準拠）

Stage 17 までのフォントは `vhea` / `vmtx` を出力していたものの `VORG` および `GSUB vert` を持たず、縦書き（`writing-mode: vertical-rl`）で括弧類・約物・小書き仮名・長音符・組文字が横書きのまま描画される問題があった。本ステージでは外部ツールに依存しない純 Rust クリーンルーム実装として OpenType 縦書き対応を一括実装した。

1. **設計・クリーンルーム実装（`crates/moji-kage-font/src/vertical.rs`・`builder.rs`・`verify.rs`・`crates/moji-kage-cli/src/build_font.rs`・`scripts/build_bunsen_fonts.sh`）**:
   - **`VORG` テーブル（CFF/OTF 専用）と `vhea`/`vmtx` 整合**:
     - `build_vorg_table` により `VORG` v1.0（`defaultVertOriginY = 880`, GID 昇順ソート済み `vertOriginYMetrics`、既定値と一致するグリフは省略）を生成し、`build_otf` のみに出力する。TrueType（`glyf`）の `build_ttf` では OpenType 仕様通り `VORG` を一切出力せず、`verify.rs`（`inspect_vertical_tables`）側でも `glyf` フォント内の `VORG` を明示拒否する検証を追加した。
     - 全グリフの `vmtx` `topSideBearing`（TSB）および `vhea` 集計値（`minTopSideBearing` / `minBottomSideBearing` / `yMaxExtent`）を、`vertOriginY`（`= 880` 相当）を基準に厳密整合させた（`TTF` では `y_max` 整合）。
   - **`GSUB vert` 縦組字形置換（OTF / TTF 共通）**:
     - `build_gsub_vert_table` により `GSUB` v1.0（`DFLT`・`cyrl`・`grek`・`hani`・`kana`・`latn` の 6 Script すべてで `defaultLangSys` のみを出力し `LangSysRecord` 配列空・重複特徴なし、Feature `vert` のみ出力して誤った `vrt2` は出さない、`SingleSubst` Format 1 delta / Format 2 map 自動選択）を構築し、`OS/2.usMaxContext` を `1` に設定した。
     - CID-keyed CFF1 出力では、元の仮名グリフの `CffFdKind::Kana` を対応する `.vert` 異体字へ自動継承させ、同じ仮名 Private DICT / ヒント設定で描画されるようにした。
   - **UAX #50（`Vertical_Orientation`）準拠と共有 cmap GID 防御（`collect_vertical_alternates`）**:
     - `--vertical <auto|none>`（既定 `auto`）を追加。`auto` 時は **(A) GlyphWiki `uXXXX-vert` 定義（`177` 字）** ＋ **(B) `-vert` 定義のない UAX #50 `Tr` 全角記号の 90° CW 回転合成（`；` `U+FF1B` / `〰` `U+3030`、`1` 字）** から計 **`178` ペア** を生成する。
     - ブラウザおよび組版エンジンの実挙動検証により判明した 2 つの罠を根本対策した:
       1. **UAX #50 `vo = R` の過剰置換回避**: 矢印（`←↑→↓`・`⇦⇧⇨⇩`）・罫線素片（`U+2500..2542`）・欧文ハイフン/クォート（`U+2010..2014`・`U+2018..201D`）・全角 `－＜＞` 等、`Vertical_Orientation = R` の文字を `vert` に含めると、`text-orientation: upright` 指定時に意図せず回転したり、`font-feature-settings: "vert" 1` 指定時に二重 180° 回転を起こす。JIS 縦書き例外として定着している **`U+2015 (―)`・`U+2025 (‥)`・`U+2026 (…)`・`U+FF1D (＝)`** の 4 字のみを保持し、他の `vo = R` は `GSUB vert` から除外して UAX #50 標準の自動回転へ委ねた（UAX #50 区分：`Tu = 137`, `Tr = 34 GID / 35 CP`, `R = 4` (`―‥…＝`), `U = 3` (`‖〓〻`)）。
       2. **共有 cmap GID 防御と孤立グリフ根絶**: `U+002D (-)` と `U+2010 (‐)`、結合記号 `U+0336` と `U+2014`、および `U+301C (〜)` と `U+FF5E (～)` のような共有 GID に対し、`<= U+036F` を含む共有 GID の巻き添え置換を禁止（`entry_has_non_vertical_shared_cp`）するとともに、`base_idx` 単位の重複排除（`mapped_base_indices`）により孤立 `.vert` グリフを **0 件**（`vertical_glyphs_added == gsub_vert_count == 178`）に保った。

2. **全 4 バリアント 70,387 字 `.otc` ＋ `MJ.ttf` リリースビルド・検証結果**:
   - 全 5 ビルドすべてで `draw_err = 0`・`hinted_err = 0`・`non_finite = 0`・`gsub_invalid_target_gids = 0` を達成した。

   | バリアント | 形式 | 総グリフ (`MJ + GJ`) | `GSUB vert` (`MJ / GJ`) | `VORG` | サイズ (Stage 17 比) | 構築時間 | MJ パリティ `mean` / `min IoU` |
   | --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
   | **`Mincho Clean`** | `.otc` (2 faces) | `70,387` (`60,965 + 9,422`) | `178` / `0` | `Some(880)` | **`27,855,324 B`** (`+54.8 KB / +0.20%`) | `133.23s` | `0.9870` / `0.9574` |
   | **`Mincho Std`** | `.otc` (2 faces) | `70,387` (`60,965 + 9,422`) | `178` / `0` | `Some(880)` | **`29,316,044 B`** (`+82.1 KB / +0.28%`) | `76.43s` | `0.9860` / `0.9544` |
   | **`Gothic Clean`** | `.otc` (2 faces) | `70,387` (`60,965 + 9,422`) | `178` / `0` | `Some(880)` | **`22,326,636 B`** (`+50.2 KB / +0.23%`) | `100.19s` | `0.9909` / `0.9583` |
   | **`Gothic Std`** | `.otc` (2 faces) | `70,387` (`60,965 + 9,422`) | `178` / `0` | `Some(880)` | **`24,567,244 B`** (`+74.9 KB / +0.31%`) | `60.24s` | `0.9906` / `0.9555` |
   | **`Mincho MJ TTF`** | `.ttf` (`glyf`) | `60,965` (`MJ` のみ) | `178` | **`None`** (仕様準拠) | **`48,212,696 B`** | `35.04s` | `0.9907` / `0.9579` |

3. **FreeType (`FT_LOAD_VERTICAL_LAYOUT`) およびヘッドレス Chromium 実機検証結果**:
   - **FreeType 全置換ペア・全対象検証**: 全 5 フォントの `face[0]` について `GSUB vert` 全 178 組の置換元＋置換先 **計 356 GID** を `FT_LOAD_VERTICAL_LAYOUT | FT_LOAD_RENDER`（48px）でラスタライズし、全書体で **`ft_errors = 0`・`zero_vert_adv = 0`・`non_empty = 356/356`・`kanji_vert_adv = 3072`** を確認した。
   - **ヘッドレス Chromium（`writing-mode: vertical-rl`・OTS・視覚検査）**: `S17_Mincho_OTC`（Before）および Stage 18 4 書体（`S18_Mincho_Clean_OTC`・`S18_Mincho_Std_OTC`・`S18_Gothic_Clean_OTC`・`S18_Mincho_TTF`）を `@font-face` で同時ロードし、`document.fonts.load` 全書体 `:1` 完了・**`OTS parsing error = 0` 件** を確認した。標準の `text-orientation: mixed`（指定なし）で括弧類・句読点（`、。`）・小書き仮名・長音符（`ー`）・組文字（`㍻㋿㍿`）・波ダッシュ（`〜～`）が正しく縦組配置され、`text-orientation: upright` 帯（`漢－＜＞←↑漢；：＝―…‥`）でも `vo = R` 記号が立位を保ち、`font-feature-settings: "vert" 1` 帯でも矢印・罫線の二重 180° 回転が一切生じないことを目視確認した。

---

## Stage 19: 個別グリフ品質パッチ拡充（IVS 異体字エイリアス修復・AI GJ 精緻化・70k ゲート検証）

Stage 18 の縦書き (`VORG` / `GSUB vert`) 対応に続き、エンジン本体の汎用規則ではなく個別の KAGE 定義不備に起因する品質課題（IVS 異体字の単一グリフエイリアス縮退、AI GJ の宣言済み・近接 T-Gap 破損）を対象に、公的 GlyphWiki オーバーレイと AI GJ カタログを拡充・厳格検証した。

### 1. パッチ探索・自動修復ロジックの高度化 (`crates/moji-kage-eval/src/public_patches.rs` / `moji-kage-cli`)
- **IVS 異体字エイリアス修復パス (`run_ivs_alias_fix_pass`, `PatchCategory::IvsAliasFix`)**:
  - 同一基底 Unicode の IVS グループ内で参照側が別字形（`ref_pair_iou < 0.92`）にもかかわらず生成側が縮退・混同している単一ターゲットのエイリアス定義を検出し、公的 GlyphWiki の兄弟異体字定義で置換候補を探索した。
  - 明朝・ゴシック双方で全ペアが非縮退（`< 0.95`）・T-Gap 非増加・位相エラー（`missing_marks` / `opened_counters` / `new_counters`）非悪化、`own_iou_after >= 0.35` かつ `+0.02` 以上の改善を満たし、かつ位置指定部品サフィックス（`-01`..`-05`, `-08`..`-13`）を除外した候補のみを採用可能とするガードレールを設けた。
- **宣言済み・近接 T-Gap と AI GJ 修復パス (`run_ai_gj_tgap_repair`, `--repair-ai-gj`)**:
  - `point_touches_curve_or_sweep` を導入し、直線だけでなく `VertSweep` / `Bend` / `QuadCurve` / `OtsuCurve` / `CubicCurve` へ接続している終端の偽陽性クリアを防止した。
  - `DeclaredTGap` に対して非負 IoU (`mincho_iou_delta_mean >= 0.0`)、一般公的 `ProximityTGap` に対して `(5.0, 6.5)` 上限を維持したうえで、`audit-public-patches --repair-ai-gj` により AI GJ 2,706 字の宣言済み・近接 T-Gap 修復を独立検証する CLI パイプラインを追加した。

### 2. 全候補のリファレンス目視照合と採否キュレーション
- **公的 KAGE パッチ (`data/public-kage-patches.json`: 計 `57` 件)**:
  - 候補 65 件および PR #59 既存パッチ 8 件すべてについて IPAmj / ACGJM リファレンス画像と Before / After（明朝・ゴシック）を目視照合し、**PR #59 既存 8 件**（`oob_coords: 1`, `declared_t_gap: 7`）＋ **検証済み新規 `ivs_alias_fix` 49 件**の計 **`57` 件**を採用した。
  - リファレンス照合により、意図的な部品間隙（`广`/`広` 屋根と内部・`艹` 縦画下端・`壽` `寸` 等）を潰す近接 T-Gap 6 件、非対称ウロコを生じる宣言 T-Code クリア 1 件（`u8c50-01-var-003`）、および対立バリアントを逆転させる IVS 候補 4 件（`jmj-000184`, `jmj-011225`, `jmj-031960`, `jmj-056904`）の計 11 件の偽陽性を除外し、同傾向の再発を防ぐ閾値を `public_patches.rs` へ反映した。
- **共有部品プロファイル (`data/part-substitution-profiles.json`: `approved-tgap`)**:
  - 目視照合で新規複数ターゲット部品候補がすべて除外されたため、`approved-tgap` は検証済みの共有部品 3 件（`u7a74-03`, `u7a74-03@11`, `u5b80-03@8`; `957` 字 / `961` ヒット）と 100% 同期しており、`inspect-parts` にて **`diagnostics = 0`** を確認した。
- **AI GJ カタログ (`crates/moji-kage-editor/public/gj-catalog.json`: 計 `10` 件修復)**:
  - `--repair-ai-gj` が抽出した 11 件の T-Gap 修復候補を目視検証し、短画の過延長で不自然な突起を生じた 1 件（`jgj-008400`）を除外した **`10` 件**（`jgj-002226`, `jgj-002990`, `jgj-005694`, `jgj-006632`, `jgj-006981`, `jgj-007574`, `jgj-008371`, `jgj-008632`, `jgj-008644`, `jgj-008829`）を反映した（2,709 エントリ維持・メタデータ無変更）。

### 3. 全 70,204 字 Before / After 品質ゲート & 70,387 字 `.otc` リリース検証結果
- `quality-audit`（`step4-baseline2` vs `step4-stage19-qa-after`, `applied = 57`, `skipped_upstream_changed = 0`）で全コホート・全評価軸において**リグレッション 0 件**・有意な改善を確認した:

  | 評価軸 | 指標 | Before (`step4-baseline2`) | After (`Stage 19`) | 差分 |
  | --- | --- | ---: | ---: | ---: |
  | **`overall_all` (`N=70,204`)** | `mean_iou_128` | `0.52151` | **`0.52159`** | **`+0.00008`** |
  | **`overall_all`** | `topo_error_glyphs` | `22,162` | **`22,158`** | **`-4`** |
  | **`overall_all`** | `t_gap` (`decl` / `prox` / `total`) | `29` / `1,148` / `1,177` | **`26` / `1,146` / `1,172`** | **`-3` / `-2` / `-5`** |
  | **`overall_all`** | `opened_counters` / `new_counters` | `2,847` / `36,567` | **`2,846` / `36,559`** | **`-1` / `-8`** |
  | **`overall_all`** | `gothic_t_gap_glyphs` | `567` | **`563`** | **`-4`** |
  | **`ivs_summary` (`8,261` ペア)** | `mincho_mean_gen_pair_iou` / `gothic` | `0.6720` / `0.7319` | **`0.6706` / `0.7306`** | **`-0.0014` / `-0.0013`** |
  | **`ivs_summary`** | `mincho_mean_min_margin` | `+0.0159` | **`+0.0171`** | **`+0.0013`** |
  | **`ivs_summary`** | `mincho_confused_count` | `2,861` | **`2,791`** | **`-70`** |
  | **`ivs_summary`** | `mincho_collapsed` / `gothic_collapsed` | `59` / `108` | **`57` / `103`** | **`-2` / `-5`** |
  | **`acgjm_ai` (`N=2,706`)** | `t_gap` (`decl` / `prox` / `total`) | `8` / `15` / `22` | **`5` / `14` / `19`** | **`-3` / `-1` / `-3`** |
  | **`acgjm_ai`** | `gothic_t_gap_glyphs` | `15` | **`11`** | **`-4`** |

- **`build_bunsen_fonts.sh --style both --format otc --remove-overlaps`（全 70,387 字 × 2 書体）**:
  - **`Mincho Clean`** (`BunsenMincho.otc`, `27,854,916 B`): `MJ` (`60,965` 字) `draw_err = 0`, `hinted_err = 0`, `parity = 0.9870 / 0.9574`, `gsub_vert = 178`, `vorg = Some(880)`, `invalid_targets = 0`; `GJ` (`9,422` 字) `draw_err = 0`, `hinted_err = 0`, `parity = 0.9855 / 0.9474`, `gsub_vert = 0`, `invalid_targets = 0`。
  - **`Gothic Clean`** (`BunsenGothic.otc`, `22,326,948 B`): `MJ` (`60,965` 字) `draw_err = 0`, `hinted_err = 0`, `parity = 0.9909 / 0.9583`, `gsub_vert = 178`, `vorg = Some(880)`, `invalid_targets = 0`; `GJ` (`9,422` 字) `draw_err = 0`, `hinted_err = 0`, `parity = 0.9915 / 0.9618`, `gsub_vert = 0`, `invalid_targets = 0`。


---

## Stage 20: OpenType `GPOS`・約物詰め・プロポーショナル欧文（`chws` / `vchw` / `halt` / `vhal` / `palt` / `vpal` / `kern`）

全角ベタ組の組版規律を保ちつつ、OpenType `GPOS` による標準的な約物詰め・縦組み位置補正と、衝突のないプロポーショナル欧文組版（光学カーニング含む）を純 Rust クリーンルーム実装で追加した。

### 1. アーキテクチャと設計 (`moji-kage-font` / `moji-kage-cli`)
- **`GPOS` テーブルビルダー・検証器 (`crates/moji-kage-font/src/gpos.rs`, `builder.rs`, `verify.rs`)**:
  - `SinglePos`（Format 1 / Format 2 自動選択）と `PairPos`（Format 1 / 密再マップ `1..=K` の Class-based Format 2）を生成する [`build_gpos_table`](../crates/moji-kage-font/src/gpos.rs) を実装した。
  - `GPOS.ScriptList`（`DFLT`, `cyrl`, `grek`, `hani`, `kana`, `latn`）および `FeatureList`（`chws`, `halt`, `kern`, `palt`, `vchw`, `vhal`, `vkrn`, `vpal`）を厳密昇順で出力し、サブテーブル単位で統一 `ValueFormat` を明示指定した。`chws` / `vchw` / `kern` / `vkrn` では `second_value` を空（`valueFormat2 == 0`）に保つことで、3 字以上連続する約物（`「（「`・`」。」`）や連続カーニングペアが連鎖適用される。
  - `FontBuildOptions.gpos` 経由で TTF・OTF 共通に出力し、`OS/2.usMaxContext` を `max(gsub_ctx, gpos_ctx)`（`PairPos` 有効時は `2`）へ自動設定した。`cff_hint.rs` の `classify_glyph_fd` では欧文カーリークォート (`U+2018..=U+201D`) も `Halfwidth` FD に含めた。
  - `verify.rs` に [`GposTableReport`](../crates/moji-kage-font/src/verify.rs) と `inspect_gpos_table` を追加し、Script/Feature ソート順、全カバレッジ／PairSet／ClassDef の GID 範囲（`< num_glyphs`）、および `OS/2.usMaxContext` の整合性を検査する。
- **クリーンルーム約物・プロポーショナル欧文ジェネレータ (`crates/moji-kage-cli/src/gpos_gen.rs`, `build_font.rs`, `main.rs`, `scripts/build_bunsen_fonts.sh`)**:
  - CLI／ビルドスクリプトに `--gpos <auto|none>`（既定 `auto`）と `--latin-metrics <proportional|halfwidth>`（既定 `proportional`）を追加した。
  - **デフォルト CJK ベタ組維持**: 漢字・仮名・全角約物の既定 `advance_width` / `advance_height` は変更せず、厳密な `1000`-em（TTF `2048`-em）正方形を維持する。
  - **プロポーショナル欧文 (`adjust_glyph_metrics_for_latin`)**: 空白 (`U+0020` / `U+00A0`) を `0.28 * upem`（`280` / `573`）、等幅数字 `'0'..='9'` を `upem / 2`（`500` / `1024`、枠外は自動センタリング）とし、印字 ASCII（`U+0021..=U+007E`）および半角欧文補助字形のアウトラインを光学サイドベアリング（`0.0..=0.065 * upem`）へ平行移動して `xMin < 0` / `xMax > adv` 衝突を完全に解消した（`--latin-metrics halfwidth` で従来の固定半角へ切替可能）。
  - **約物 `halt` / `vhal` & `chws` / `vchw`**: 生成グリフの幾何学余白が `>= 0.48 * upem`（中黒系は両側 `>= 0.24 * upem`）の半角系約物のみを対象とし、`left_blank=376` 前後の《》は `halt`/`vhal`/`chws`/`vchw` から自動除外しつつ `palt`/`vpal` では適切にプロポーショナル詰めを行った。`vhal` / `vchw` は HarfBuzz 縦組規約に合わせて `y_placement >= 0`・`y_advance = -500 / -250` を出力する。
  - **輪郭ベース光学 `kern`（`PairPosFormat1`）**: 32 バンド水平走査プロファイル（`±1` バンド近傍比較、同一約物連続除外・数字除外）で対角・オーバーハング欧文ペア（`AV`, `VA`, `To`, `Wa`, `P.` 等）へ負のカーニングを生成した。

### 2. 全 70,387 字 `.otc` ＋ `MJ.ttf` リリースビルド・実機検証結果
- **テスト・Lint**: `moji-kage-font --all-features` 全 42 件（26 unit + 1 `family_names` + 15 `font_tests`）、`moji-kage-cli` 全 32 件 + `static_weights`、ワークスペース全テスト、および両クレート `clippy --all-targets -- -D warnings` がすべて成功した。
- **70,387 字 `.otc` ＋ 60,965 字 `MJ.ttf` 実測サマリー (`MJ` face 0 / `GJ` face 1 は `gpos=false`)**:

| バリアント | ファイルサイズ (Stage 19 比) | `GPOS` サイズ | `GPOS` Feature 構成 (`OS/2.usMaxContext = 2`, `invalid_gids = 0`) | 検証・パリティ (`mean / min IoU`) |
| --- | ---: | ---: | --- | --- |
| **`Mincho Clean` (`.otc`)** | `27,893,036 B` (`+38.1 KB / +0.14%`) | `12,210 B` | `chws`(30字,4×4), `halt`(30), `kern`(59字/`2,238`対), `palt`(186), `vchw`(29字,4×4), `vhal`(29), `vpal`(191) | `draw_err=0`, `hinted_err=0`, MJ `0.9870 / 0.9574` |
| **`Gothic Clean` (`.otc`)** | `22,343,840 B` (`+16.9 KB / +0.08%`) | `11,650 B` | `chws`(30字,4×4), `halt`(30), `kern`(59字/`2,196`対), `palt`(135), `vchw`(29字,4×4), `vhal`(29), `vpal`(126) | `draw_err=0`, `hinted_err=0`, MJ `0.9909 / 0.9583` |
| **`Mincho MJ` (`.ttf`)** | `45,648,208 B` (`2048 upem`) | `11,258 B` | `chws`(30字,4×4), `halt`(30), `kern`(59字/`2,001`対), `palt`(185), `vchw`(29字,4×4), `vhal`(29), `vpal`(191) | `draw_err=0`, `hinted_err=0`, MJ `0.9910 / 0.9576` |

- **FreeType / HarfBuzz / ヘッドレス Chromium 実機検証**:
  - **FreeType (`FT_LOAD_NO_SCALE`, `0x20..=0x7E`)**: `Mincho Clean` (`adv_range=[181, 615]`)・`Gothic Clean` (`adv_range=[199, 664]`)・`Mincho MJ TTF` (`adv_range=[370, 1259]`) の全 3 書体で衝突件数 **`collisions = 0`**、空白 `280 / 573`、数字 `500 / 1024`、および漢字・仮名・GJ face[1] の正方形メトリクス保持を確認した。
  - **HarfBuzz (`libharfbuzz.so.0`)**: `'AVATAR To Wa P.'` で `kern` 差分 **`-755` (Mincho) / `-765` (Gothic) / `-1,560` (TTF)**、`chws` / `vert+vchw` で 3 連括弧 `「（「` (`500, 500, 1000` / `-500, -500, -1000`) および `」。」` の連鎖縮小と `「」`・`「テスト」`・`《》` の非重複保持、`halt` / `vhal` / `palt` / `vpal` の実座標を全書体で合格確認した。
  - **Chromium (`--headless=new`)**: Stage 19 vs Stage 20 の 5 `@font-face` を同時ロード（`LOADED:1,1,1,1,1`）・**`OTS_ERROR_COUNT = 0`** を確認し、横組欧文カーニング・ベタ組/`chws`/`halt`/`palt`・`vertical-rl` の `vchw`/`vpal` 描画を視覚確認した。


---

## Stage 21: OpenType Variable Fonts（`CFF2` / TrueType `gvar`）とマルチウェイト展開（`wght` 300–700）

明朝・ゴシックの両書体について、ネイティブ 3 次ベジェ OpenType `CFF2` 可変フォント（70,387 字 `.otc`）および TrueType `glyf`+`gvar` 可変フォント（`.ttf`）と、静的 `--weight` 拡張（明朝 Bold `700`・ゴシック Light/Medium/Bold）を純 Rust クリーンルーム実装で追加した。

### 1. アーキテクチャと設計 (`moji-kage-engine` / `moji-kage-font` / `moji-kage-cli`)
- **同期マルチマスター合成 (`crates/moji-kage-engine/src/ribbon.rs`, `mincho.rs`, `gothic.rs`, `preserve.rs`, `variable.rs`)**:
  - Light (`300`)・Regular (`400`, 既定)・Medium (`500`)・Bold (`700`) の 4 マスター間でアウトライン分割数とコマンド列トポロジーを完全一致させる [`build_ribbon_synced`](../crates/moji-kage-engine/src/ribbon.rs)、`PartSink` + `ref_params`、[`enforce_synced`](../crates/moji-kage-engine/src/preserve.rs) を実装した。
  - [`variable.rs`](../crates/moji-kage-engine/src/variable.rs) に [`MinchoMasterRenderer`](../crates/moji-kage-engine/src/variable.rs)（`300/400/500` ニューラル `Pen` + `preserve`、および校正済み Bold `700` [`render_mincho_bold_static`](../crates/moji-kage-engine/src/variable.rs)）と [`GothicMasterRenderer`](../crates/moji-kage-engine/src/variable.rs)（[`gothic_params_for_weight`](../crates/moji-kage-engine/src/variable.rs) による `300/400/500/700` 光学スケーリング）を追加した。
- **可変テーブル & `CFF2` / `gvar` ビルダー (`crates/moji-kage-font/src/variable.rs`, `cff2.rs`, `gvar_builder.rs`, `builder.rs`, `verify.rs`)**:
  - [`variable.rs`](../crates/moji-kage-font/src/variable.rs) で `fvar`（`wght 300..400..700`・5 名前付きインスタンス `300/400/500/600/700`）・`avar`（`500` = `1/3 -> 0.5` 非線形写像）・`STAT` v1.2・`HVAR`・[`build_vvar_table`](../crates/moji-kage-font/src/variable.rs)（HarfBuzz 8+ 縦組み `CFF2` 用ゼロデルタ `VVAR`）、および `nameID 25`（[`append_variable_name_records`](../crates/moji-kage-font/src/variable.rs)）を生成する。
  - [`cff2.rs`](../crates/moji-kage-font/src/cff2.rs) の [`build_variable_otf`](../crates/moji-kage-font/src/cff2.rs) は `CFF2`（`blend`、`FDSelect`、Private DICT ヒント、`vstore`）を出力する。0 デルタ軸への `hmoveto`/`vmoveto`/`hlineto`/`vlineto`/`hvcurveto`/`vhcurveto` 縮約・連続オペランドバッチ（スタック上限 <= 48）・2 状態 DP による選択的 `blend`（[`emit_blended_args`](../crates/moji-kage-font/src/cff2.rs)）により、`BunsenMincho-MJ-VF.otf` を損失ゼロのまま `159.7 MB` から **`129.7 MB`（`123.68 MiB`）** へ圧縮した。
  - [`gvar_builder.rs`](../crates/moji-kage-font/src/gvar_builder.rs) の [`build_variable_ttf`](../crates/moji-kage-font/src/gvar_builder.rs) は [`bezpaths_to_synced_quad_paths`](../crates/moji-kage-font/src/gvar_builder.rs)（`upem` 比例トレランス・対称 2 次分割定数 `62.3538`）・4 ファントムポイント・`upem` 比例 `iup_delta_optimize` を実装し、`BunsenMincho-MJ-VF.ttf` を `172.0 MB` から **`95.4 MB`（`90.94 MiB`）** へ軽量化した。
  - [`verify.rs`](../crates/moji-kage-font/src/verify.rs) に [`VariableFontReport`](../crates/moji-kage-font/src/verify.rs)（`fvar`/`avar`/`STAT`/`HVAR`/`VVAR`/`gvar`/`CFF2` 検査および `wght 300/350/400/500/600/700` 全スイープ描画エラー検査）を追加した。
- **CLI / リリースビルドスクリプト (`crates/moji-kage-cli/src/weight.rs`, `main.rs`, `build_font.rs`, `scripts/build_bunsen_fonts.sh`)**:
  - `--variable`（`-VF` 命名・`manifest-vf.json`）および明朝 `--weight bold`・ゴシック `--weight light|regular|medium|bold` を追加した。

### 2. 全 70,387 字 CFF2 OTC ＋ 60,965 字 MJ TrueType `gvar` ビルド・実機検証結果
- **70,387 字 OTC ＋ 60,965 字 MJ 可変フォント実測サマリー（全ボリューム `incompatible_parts = 0`, `draw_err = 0`, `hinted_err = 0`, `sampled_draw_err = 0`, `VVAR = true`）**:

| バリアント | ファイルサイズ | グリフ / `cmap` / IVS | 形式・テーブル | パリティ (`mean / min IoU`) |
| --- | ---: | --- | --- | --- |
| **`BunsenMincho-MJ-VF.otf`** | `129,690,596 B` (`123.68 MiB`) | `60,965` / `54,576` / `11,474` | `CFF2`, `VORG`, `GSUB vert=178`, `GPOS`, `HVAR`, `VVAR` | `0.9901 / 0.9600` |
| **`BunsenMincho-GJ-VF.otf`** | `22,805,928 B` (`21.75 MiB`) | `9,422` / `9,422` / `0` | `CFF2`, `VORG`, `HVAR`, `VVAR` | `0.9885 / 0.9505` |
| **`BunsenMincho-VF.otc`** | `152,496,224 B` (`145.43 MiB`) | `70,387`（2 フェイス） | `CFF2` OTC collection | — |
| **`BunsenGothic-MJ-VF.otf`** | `96,528,476 B` (`92.06 MiB`) | `60,965` / `54,576` / `11,474` | `CFF2`, `VORG`, `GSUB vert=178`, `GPOS`, `HVAR`, `VVAR` | `0.9933 / 0.9617` |
| **`BunsenGothic-GJ-VF.otf`** | `16,685,916 B` (`15.91 MiB`) | `9,422` / `9,422` / `0` | `CFF2`, `VORG`, `HVAR`, `VVAR` | `0.9933 / 0.9652` |
| **`BunsenGothic-VF.otc`** | `113,214,092 B` (`107.97 MiB`) | `70,387`（2 フェイス） | `CFF2` OTC collection | — |
| **`BunsenMincho-MJ-VF.ttf`** | `95,362,652 B` (`90.94 MiB`) | `60,965` / `54,576` / `11,474` | `glyf`+`gvar`, `GSUB vert=178`, `GPOS`, `HVAR`, `VVAR` | `0.9911 / 0.9586` |
| **`BunsenGothic-MJ-VF.ttf`** | `79,103,548 B` (`75.44 MiB`) | `60,965` / `54,576` / `11,474` | `glyf`+`gvar`, `GSUB vert=178`, `GPOS`, `HVAR`, `VVAR` | `0.9921 / 0.9670` |

- **FreeType / HarfBuzz / ヘッドレス Chromium 実機検証**:
  - **FreeType (`libfreetype.so.6`, 96px, 8 フェイス)**: `Mincho/Gothic` × `MJ CFF2 / OTC[0:MJ] / OTC[1:GJ] / MJ gvar` 全 8 フェイスで `wght 300..400..700`・5 インスタンス、`300/350/400/500/600/700` 全ステップでの単調増加インク（漢字・仮名・PUA GJ・欧文・数字）、CJK 固定幅 `96.0`、プロポーショナル欧文 `'B'` の `HVAR` 送り幅増加（Mincho `49.82 -> 52.51`・Gothic `49.82 -> 53.09` CFF2）を確認した。
  - **HarfBuzz `8.3.0` (`libharfbuzz.so.0`, 6 ターゲット)**: 全 `wght` 値で `avar(500) = 0.5000`、`kern`（`-125/-140` CFF2, `-260/-290` `gvar`）、`chws`（`-500 / -1024`）、`vert`（`323 -> 60797`）、`vchw`（`-500 / -1024`、`VVAR` により縦送り維持）の正常動作を確認した。
  - **Chromium (`--headless=new`)**: 全 4 つの MJ 可変フォント（いずれも `< 128 MiB`）で **`OTS_ERROR_COUNT = 0`** となり、明朝・ゴシック × CFF2・`gvar` の `300..700` 階調、欧文カーニング、および縦組み `vert`+`vchw` 描画を視覚確認した。
- **オフラインテスト & Clippy**: `moji-kage-font --all-features` 全 45 件（28 unit + 1 `family_names` + 16 `font_tests`）、`moji-kage-cli` 全 35 件（34 unit + 1 `static_weights`）、両クレート `clippy --all-targets -- -D warnings`、およびワークスペース／エディタ／WASM／Worker テスト一式がすべて成功した。


---

## Stage 22: 美観・白抜き保持 polish とコンテキスト依存終端フィニッシュ（Pillar 1 + Pillar 2）

密集字画における白抜き（カウンター）の潰れ防止と、コンテキスト依存フィニッシュ（[`finish`](../crates/moji-kage-engine/src/finish/mod.rs)）の CLI / ビルドパイプライン統合・高速化を実施した。

### 1. 実装内容 (`moji-kage-engine` / `moji-kage-cli` / `scripts/build_bunsen_fonts.sh`)
- **Pillar 1 — 中心線ベース・幾何クリアランスガード ([`analyze.rs`](../crates/moji-kage-engine/src/analyze.rs), [`mincho.rs`](../crates/moji-kage-engine/src/mincho.rs))**:
  - すべて中心線のみから算出し、Light/Regular/Medium/Bold の各マスターで完全共有することで Variable Font トポロジー互換（`variable_incompatible_parts == 0`）を保持した。
  - **頭上うろこ抑制 (`uroko_scale`)**: 直上横画との縦間隙 `gap_above < 10.5` の開放横画でのみうろこを段階減衰（密集キャッシュ基準 `>= 11.0` を非破壊維持）。
  - **横画左端延長抑制 (`horiz_left_ext_scale`)**: 左端開放横画（`Open` / `Beak`）が縦画の右近傍 `4.0..=11.0` にある場合、`left_ext` を抑制して左縦棒との癒着を解消（例: `興`・`同` の内側横画）。
  - **左鉤・上鉤クリアランス (`hook_clearance_scale`)**: `scale_v` でスケーリングしたプローブ線分により `HookLeft` (`hit_dist = 6.2`, `0.42..=1.0`)・`HookUpRight` (`hit_dist = 8.5`, `0.28..=1.0`) の鉤長を短縮し、隣接画への干渉を回避。なお `QuadCurve`/`CubicCurve` + `ThinStart`（`2:7:4`・`6:7:4` の `阝` 耳輪）は除外し、耳ループ保持を維持した。
  - **涙滴点クリアランス＆短点始端トリム (`dot_clearance_scale`, `dot_start_trim`)**: 非連結な孤立涙滴点（`ThinStart + DotStop`）に対して近接開始・中腹・終端距離から太さを減衰（`ds_sw = s_w * ds^1.35`、`ds_ew = e_w * (0.62 + 0.38 * ds)`）するとともに、短い点（弦長 `<= 55.0` かつ `4.0 < d_start < 10.5`）は中心線評価区間 `[trim, 1.0]`（最大 `0.18`）へ始端トリムして `糸へん` 等の連結・潰れを解消した。
- **Pillar 2 — コンテキスト依存フィニッシュ統合 & 2 倍以上高速化 ([`finish/mod.rs`](../crates/moji-kage-engine/src/finish/mod.rs), [`paper.rs`](../crates/moji-kage-engine/src/finish/paper.rs), [`guard.rs`](../crates/moji-kage-engine/src/finish/guard.rs), [`raster.rs`](../crates/moji-kage-engine/src/raster.rs), [`weight.rs`](../crates/moji-kage-cli/src/weight.rs), [`build_font.rs`](../crates/moji-kage-cli/src/build_font.rs))**:
  - `moji-kage render`・`moji-kage build-font`・[`scripts/build_bunsen_fonts.sh`](../scripts/build_bunsen_fonts.sh) に `--finish <none|book|wide>`・`--finish-feet`・`--finish-crossbar` オプションと検証・マニフェスト出力（[`FinishTelemetry`](../crates/moji-kage-cli/src/weight.rs)）を追加した（既定値は高速かつ VF 互換の `--finish none`）。
  - [`apply_suite_with_summary`](../crates/moji-kage-engine/src/finish/mod.rs) により **Crossbar → Pen (via `skip` マスク) → Feet** の非干渉順で適用。
  - [`finish/paper.rs`](../crates/moji-kage-engine/src/finish/paper.rs) で `Pixmap`／ラスター配列の再利用、`print_mask_into` の `PathBuilder` 直接ストリーミング、閾値差分ゼロ時の即時リターン、マップ・量子化グリッドの遅延キャッシュ、および `128x128` BFS をビット等価な **2-pass 行ラン 4 連結 CCL + enclosed-run 限定 `hits` 集計** に置換。さらに [`finish/guard.rs`](../crates/moji-kage-engine/src/finish/guard.rs) の `Layer` を `OnceCell<Vec<Edge>>` による遅延フラット化へ変更し、10,000 字 `--finish book --finish-crossbar` ビルド時間を **`33.74s -> 16.59s`（総時間 `53.47s -> 37.10s`、2 倍超の高速化）** へ短縮した。

### 2. 定量ベンチマーク・ウェイト・70k OTC / VF 検証結果
- **2,000 共有 BMP 漢字（128px）＋ 400 共有 IVS ペア A/B 比較**:

| 候補フォント | Build / Total (MJ 60,786字) | ファイルサイズ | vs IPAmj (`IoU / al / ink / ctr / exactH / exactCC / crush0`) | vs Noto Serif (`IoU / al / ctr / exactH`) |
| --- | ---: | ---: | --- | --- |
| **Bunsen v6 Baseline OTF** | — | `44,602,860 B` | `0.5321 / 0.5179 / 1.015x / 0.8667 / 0.727 / 0.440 / 5` | `0.4988 / 0.5096 / 0.8546 / 0.692` |
| **Stage 22 `none`** | `40.52s / 61.05s` | `24,631,172 B` | `0.5295 / 0.5150 / 1.001x / 0.9037 / 0.784 / 0.457 / 15` | `0.4964 / 0.5071 / 0.8939 / 0.757` |
| **Stage 22 `crossbar`** (`cross=25`) | `39.50s / 60.23s` | `24,631,412 B` | `0.5295 / 0.5150 / 1.001x / 0.9037 / 0.784 / 0.457 / 15` | `0.4964 / 0.5071 / 0.8939 / 0.757` |
| **Stage 22 `book+crossbar`** (`term=276,189, cross=25`) | `143.48s / 164.50s` | `25,530,244 B` | `0.5288 / 0.5203 / 1.010x / 0.9046 / 0.785 / 0.470 / 15` | `0.4976 / 0.5150 / 0.8949 / 0.759` |
| **Stage 22 `book+all`** (`term=276,189, feet=76,500, cross=25`) | `142.61s / 163.76s` | `25,936,900 B` | **`0.5304 / 0.5224 / 1.015x / 0.9073 / 0.793 / 0.486 / 15`** | **`0.4990 / 0.5182 / 0.8969 / 0.766`** |
| **Stage 22 `wide+crossbar`** (`term=261,073, cross=25`) | `137.47s / 158.55s` | `25,480,072 B` | `0.5301 / 0.5205 / 1.026x / 0.9040 / 0.785 / 0.473 / 15` | `0.4977 / 0.5117 / 0.8951 / 0.762` |
| **NazonoMincho Regular OTF** | — | `17,474,820 B` | `0.4875 / 0.5148 / 1.021x / 0.9187 / 0.829 / 0.583 / 32` | `0.5251 / 0.5120 / 0.9279 / 0.824` |

- **主要部首コホート（Baseline → Stage 22 `book+all`, vs IPAmj）**:
  - `ito_糸` (`n=20`): `exactH 0.05 -> 0.95`（**+90pp**, `ctr = 0.990`）
  - `tora_虍` (`n=8`): `exactH 0.00 -> 0.38`
  - `ana_穴` (`n=13`): `exactH 0.54 -> 0.77`, `IoU 0.479 -> 0.479`
  - `shinnyu_辶` (`n=20`): `exactH 0.75 -> 0.90`, `IoU 0.551 -> 0.554`
  - `ki_hayashi_木林` (`n=20`): `exactH 0.75 -> 0.90`, `IoU 0.551 -> 0.552`
  - `sanzui_氵` (`n=25`): `exactH 0.88 -> 0.92`
  - `kozato_ozato_阝` (`n=20`): `exactH 0.85 -> 0.85`（`2:7:4`・`6:7:4` の耳輪を保持し `綁` `holes=1`・`釹` `holes=1` を維持）
  - `crush0` 15 件の内訳検証: 5 件は Baseline 既知 (`僇 孖 炙 珁 銹`)、残り 10 件は `巾`/`而` における縦棒手前での鉤クリアランス開放（8 件、Noto Serif 準拠）および `剻` (`u670b-ue0101` 肉月短点)・`麳`（來の払い干渉解消）の意図的な離隔分離であることを視覚確認した。
  - **IVS 識別監査（400 ペア）**: Baseline `coll96 = 8/400` (`exact=1`) → `Stage 22 book+all` `coll96 = 7/400` (`exact=1`, `vs_IPAmj=0.5100`)。
- **ウェイト単調性検証（`ctypes + libfreetype.so.6`、24px / 128px）**:
  - 上流補助スクリプト `scripts/check_weight_{order,details}.py` が依存する `freetype-py`/`fontTools`/`cv2` が環境未導入のため、`libfreetype.so.6` 直接呼び出しで全件計測を実施した。
  - `--finish none`（共有 BMP 漢字 2,000 字）: `128px` インク比 `[0.9002, 1.0, 1.1286]`・`24px` `[0.9006, 1.0, 1.1277]` で **Light < Regular < Medium 反転 `0 / 2,000` 件**（24px/128px 共）。
  - `--finish book --finish-feet --finish-crossbar`（10k ビルド共有 BMP 漢字 1,843 字）: `128px` `[0.8874, 1.0, 1.1447]`・`24px` `[0.8875, 1.0, 1.1444]` で **反転 `0 / 1,843` 件**。14 種の代表漢字スポットでも全 3 ウェイトでカウンターと単調インクを維持した。
- **クリーンルーム部品置換監査**:
  - [`inspect-parts`](../crates/moji-kage-cli/src/main.rs) で `approved-tgap`（[`data/part-substitution-profiles.json`](../data/part-substitution-profiles.json), 3 ルール, 67,500 字走査, `affected=957`, `hits=961`, `diagnostics=0`）の整合性を確認。残余 2,000 字中の IoU・ホール乖離上位部品（`-g`/`-j` 字形差 `u7d2e-g`/`u7030-g`/`u6d35-g`、およびクリーンな KAGE 定義を持つ構造密度差 `u9adf-03`/`u864d-10`/`u6c35-01`/`u72ad-01`）は部品定義破損ではないため、`approved-tgap` は変更せず維持した。
- **70k OTC & Variable Font ビルド検証 (`--verify true`)**:
  - **70,387 字明朝 OTC (`BunsenMincho.otc`)**: `29,288,424 B`（`67.82s`）、MJ `60,965` 字 (`parity mean=0.9856, min=0.9506`)・GJ `9,422` 字 (`parity mean=0.9847, min=0.9442`) ともに `draw_err = 0, hinted_err = 0`。
  - **60,965 字 MJ 可変 `CFF2` (`--variable`)**: `125,797,508 B`、`incompatible_parts = 0`、`draw_err = 0, hinted_err = 0, sampled_draw_err = 0` (`300/350/400/500/600/700`)、`parity mean=0.9900, min=0.9576`。


---

## Stage 23: `CFF2` Variable Font 圧縮（同期単純化・サブルーチン化）と WOFF 2.0 出力

`CFF2` 可変フォントのファイルサイズ（従来 MJ 単独で `125.8 MB`・OTC 全体で `152.5 MB`）を大幅削減するため、全マスター間のトポロジー同期を保ったまま輪郭単純化と `CFF2` `GlobalSubrs`/`LocalSubrs` サブルーチン化を導入し、あわせて純 Rust の W3C WOFF 2.0 SFNT コンテナパッカーと CLI ワークフローを実装した。

### 1. アーキテクチャと設計 (`moji-kage-font` / `moji-kage-cli` / `scripts/build_bunsen_fonts.sh`)
- **同期マルチマスター輪郭単純化 ([`cff_simplify.rs`](../crates/moji-kage-font/src/cff_simplify.rs), [`cff2.rs`](../crates/moji-kage-font/src/cff2.rs))**:
  - `paths_to_em_segs_synced` → `simplify_em_subpaths_synced`（微小セグメント除去 `drop_micro_segments_synced`、全マスター共通平坦性判定に基づく 3 次ベジェ直線化 `flatten_flat_cubics_synced`、共線直線統合 `merge_collinear_lines_synced`、`G1` 連続 3 次ベジェ連鎖統合 `merge_g1_cubic_chains_synced`）→ `cleanup_quant_contours_synced`（整数グリッド量子化後の零長・冗長閉終端整理）を `extract_cff2_glyph_ops` に配線した。
  - 単一マスターでも平坦・共線でない外れ値があれば統合・平坦化をスキップする保守的な同期判定とし、`--cff-simplify true` により全 60,965 字の 3 次ベジェコマンド数を `4,188,444 -> 2,165,258`（**-48.30%**）、総アウトラインコマンド数を `9,801,903 -> 7,773,897`（**-20.69%**）へ削減しつつ、全輪郭数 `1,033,654` を 100% 保持した。
- **フルコンパクト `CFF2` CharString & `GlobalSubrs`/`LocalSubrs` ([`cff2.rs`](../crates/moji-kage-font/src/cff2.rs), [`cff2_subr.rs`](../crates/moji-kage-font/src/cff2_subr.rs), [`cff_subr.rs`](../crates/moji-kage-font/src/cff_subr.rs))**:
  - [`encode_cff2_draw_ops`](../crates/moji-kage-font/src/cff2.rs) で `hmoveto`/`vmoveto`/`rmoveto`、交互軸 `hlineto`/`vlineto`、`rlinecurve`、`hvcurveto`/`vhcurveto`/`hhcurveto`/`vvcurveto`/`rrcurveto`/`rcurveline` をすべて `blend` 対応で発行する。
  - [`subroutinize_cff2_charstrings`](../crates/moji-kage-font/src/cff2_subr.rs) は Suffix Array + LCP の 2 パス抽出と固定点バイアス認識剪定により FD 間共通列を `GlobalSubrs`、同一 FD 内共通列を各 FD `LocalSubrs`（Private DICT オペレータ `19` `Subrs` 相対オフセット自動収束）へ振り分ける。CFF2 仕様に従いサブルーチン末尾に `return` (`11`) / `endchar` (`14`) を出力せず（暗黙復帰）、4 バイトカウント [`encode_cff2_index`](../crates/moji-kage-font/src/cff2.rs) と OTS 3 バイト負バイアス超過回避上限 `MAX_SUBRS_PER_INDEX = 33,899` を適用した。
  - [`verify.rs`](../crates/moji-kage-font/src/verify.rs) の [`VariableFontReport`](../crates/moji-kage-font/src/verify.rs) に `cff2_global_subrs`・`cff2_local_subrs_total` 集計を追加した。
- **W3C WOFF 2.0 SFNT パッカー & CLI (`crates/moji-kage-font/src/woff2.rs`, `crates/moji-kage-cli/src/{woff2_io.rs,main.rs,build_font.rs}`, `scripts/build_bunsen_fonts.sh`)**:
  - [`woff2.rs`](../crates/moji-kage-font/src/woff2.rs) に `pack_woff2_with_compressor` / `unpack_woff2_with_decompressor`（`UIntBase128`、63 既知テーブルタグ、WOFF2 spec 準拠で `CFF`/`CFF2` は transform version `0`（`transformLength` 省略）、`glyf`/`loca` は null transform `3`（`0b11 << 6`）、全フォントストリーム単一 Brotli 圧縮、4 バイトパディング、`totalSfntSize` 検証）を純 Rust で実装した。
  - [`woff2_io.rs`](../crates/moji-kage-cli/src/woff2_io.rs) で Node.js `zlib`（`BROTLI_MODE_FONT`, quality `1..=11`, `brotli` CLI フォールバック付）経由の実行時圧縮とラウンドトリップ検証を行い、`moji-kage build-font --woff2 --woff2-quality <1..11>`・`moji-kage to-woff2` サブコマンド・`verify-font`（`.woff2` 直接検証対応）・[`scripts/build_bunsen_fonts.sh`](../scripts/build_bunsen_fonts.sh) `--woff2` オプションを追加した。

### 2. 60,965 字明朝 MJ A/B ベンチマーク・70k リリースビルド・実機検証結果
- **60,965 字 Mincho MJ Variable (`CFF2`) A/B 比較**（Stage 22 と同一条件 `--overlay-kage data/public-kage-patches.json --parts-config data/part-substitution-profiles.json --parts-profile approved-tgap`, `cmap=54,576`, `IVS=11,474`, `vert=178`, `incompatible_parts=0`, `draw_err=0`, `sampled_draw_err=0`）:

| バリアント | `.otf` サイズ | 対 Baseline 削減 | `.woff2` (q=9 / q=11) | サブルーチン数 / 備考 |
| --- | ---: | ---: | ---: | --- |
| **Stage 22 Baseline (`simplify=false, subr=false`)** | `125,797,508 B` (`119.97 MiB`) | — | `46.44 MiB` @ q=9（`48.73 MiB` @ q=6 / `51.05 MiB` @ q=4） | `cubics=4,188,444`, `cmds=9,801,903` |
| **Variant A (`simplify=true, subr=false`)** | `84,204,064 B` (`80.30 MiB`) | **-33.06%** | **`34,259,436 B`** (`32.67 MiB` @ q=9, `40.7%`, `36.73s`) | `cubics=2,165,258` (**-48.30%**), `cmds=7,773,897` (**-20.69%**) |
| **Variant B (`simplify=true, subr=true`)** | **`75,104,268 B`** (`71.63 MiB`) | **-40.30%**（A 比 `-10.81%`） | `34,548,044 B` (`32.95 MiB` @ q=9, `46.0%`, `35.01s`) / **`30,877,224 B`** (`29.45 MiB` @ q=11, `41.1%`, `290.22s`, **-75.45%**) | `GlobalSubrs=33,899`, `LocalSubrs=34,285`, `build=391.03s` |

  > 注: Brotli `q=9` では `callgsubr`/`callsubr` 呼び出しによる局所バイト列分断のため Variant A（`34.26 MB`）が Variant B（`34.55 MB`）よりわずかに小サイズとなる一方、`.otf` 単体では Variant B が `-9.10 MB` 小さく、Brotli `q=11` の広域窓探索では Variant B が **`30.88 MB`（元 `125.80 MB` の `24.55%`）** まで圧縮される。

- **全 4 マスターウェイト FreeType IoU（1,198 層化グリフ @ 64px vs Stage 22 Baseline、Variant A / B 完全ビット一致）**:
  - `wght=300`: `soft_mean_iou = 0.990331` (`min = 0.951110`), `errors = 0`
  - `wght=400`: `soft_mean_iou = 0.991430` (`min = 0.961911`), `errors = 0`
  - `wght=500`: `soft_mean_iou = 0.992512` (`min = 0.968183`), `errors = 0`
  - `wght=700`: `soft_mean_iou = 0.993504` (`min = 0.973955`), `errors = 0`
- **全 70,387 字明朝・ゴシック `CFF2` VF + OTC + WOFF2 & サンプル TTF WOFF2（`scripts/build_bunsen_fonts.sh --variable --pack-otc --woff2`）**:

| 成果物 | `.otf` / `.ttf` / `.otc` サイズ | `.woff2` (q=9) サイズ | 構成・検証 |
| --- | ---: | ---: | --- |
| **`BunsenMincho-MJ-VF`** | `75,104,268 B` | `34,548,044 B` (`46.0%`) | `60,965` 字, `gsubrs=33,899`, `lsubrs=34,285`, `parity mean=0.9864 min=0.9524` |
| **`BunsenMincho-GJ-VF`** | `14,264,108 B` | `7,151,664 B` (`50.1%`) | `9,422` 字, `gsubrs=0`, `lsubrs=11,576`, `parity mean=0.9849 min=0.9450` |
| **`BunsenMincho-VF.otc`** | **`89,368,076 B`** (`85.23 MiB`, Stage 21 比 `-41.40%`) | — | `70,387` 字（2 フェイス）, `draw_err=0`, `hinted_err=0` |
| **`BunsenGothic-MJ-VF`** | `59,975,260 B` | `29,641,740 B` (`49.4%`) | `60,965` 字, `gsubrs=29,240`, `lsubrs=34,077`, `parity mean=0.9912 min=0.9581` |
| **`BunsenGothic-GJ-VF`** | `11,493,944 B` | `6,134,808 B` (`53.4%`) | `9,422` 字, `gsubrs=0`, `lsubrs=3,859`, `parity mean=0.9915 min=0.9652` |
| **`BunsenGothic-VF.otc`** | **`71,468,904 B`** (`68.16 MiB`, Stage 21 比 `-36.87%`) | — | `70,387` 字（2 フェイス）, `draw_err=0`, `hinted_err=0` |
| **`bunsen-sample.ttf`** | `229,140 B` | `141,904 B` (`61.9%`, null transform `3`) | `502` 字, `cmap=39`, `ivs=25`, `gsub_vert=1`, `gpos=true`, `draw_err=0` |

- **独立デコーダ・FreeType・HarfBuzz・実機 Chrome 検証**:
  - **`libwoff2dec.so.1.0.2`**: 上記全 8 件の `.woff2`（CFF2 VF q=9/q=11・MJ/GJ 明朝/ゴシック・サンプル TTF）を `ComputeWOFF2FinalSize` + `ConvertWOFF2ToTTF` で元のバイト長・SFNT ヘッダー (`OTTO` / `0x00010000`) へ厳密復元。
  - **`libfreetype.so.6` + `libharfbuzz.so.0` (96px, 9 SFNT ターゲット)**: `Mincho/Gothic` × `MJ OTF` / `GJ OTF` / `OTC[face=0,1]` + `bunsen-sample.ttf` の全ターゲットで、`wght 300/350/400/500/600/700` 全段階の厳密単調インク増加と横組みカーニング・縦組み `vert` シェーピングの正常動作を確認。
  - **Google Chrome `158.0.8127.36` (`--headless=new` CDP)**: `BunsenMincho-MJ-VF`（WOFF2 & OTF）・`BunsenGothic-MJ-VF.woff2`・`BunsenMincho-GJ-VF.woff2`・`BunsenGothic-GJ-VF.woff2`・`bunsen-sample.woff2` 全 6 フォントで `status === "loaded"`, `badCount = 0`, **`OTS_ERROR_COUNT = 0`** を確認し、`wght 300..700`・GJ PUA・TTF WOFF2・`vertical-rl` 描画をスクリーンショットで視覚確認した。


---

## Stage 24: Unicode 18.0 Pan-CJK 全漢字 3 フェイス OTC（MJ / GJ / EX + IVD 全 6 コレクション・SVS・Plane-16 PUP）

Unicode 18.0.0（Ext J 含む）の全漢字・CJK 補助ブロック・IVD 全 6 コレクション・CJK 互換異体字 SVS・デジタル庁 Plane-16 私用領域（PUP）を単一 OpenType Collection に統合する **3 フェイス Pan-CJK OTC (`Bunsen*-PanCJK.otc` / `Bunsen*-PanCJK-VF.otc`)** パイプラインを実装し、明朝・ゴシック × Static / Variable (`CFF2`) 全 4 種の OTC および 12 種の WOFF 2.0 ファイルを生成・検証した。

### 1. アーキテクチャとカバレッジ設計
- **3 フェイス 65,535 GID 収容と 0-GID IVS/SVS 再利用 ([`pancjk.rs`](../crates/moji-kage-cli/src/pancjk.rs))**:
  - `UnicodeData.txt`（`parse_unicode_cjk_and_aux`）・`StandardizedVariants.txt`（`parse_cjk_svs`）・`IVD_Sequences.txt`（`parse_ivd_sequences`）をパースし、エイリアス展開（`99:0:0:0:0:200:200:<target>`）および KAGE 本体文字列一致で同一字形に重複 GID を消費しない 0-GID 共有プランナー（`plan_pancjk_volumes`, `MJ_VERT_HEADROOM = 200`）を実装した。
  - 同一ベース文字とその全 IVS/SVS ペアを必ず同一 SFNT フェイス（Face 0 `MJ` または Face 2 `EX`）に同居させ、`cmap` Format 14 仕様準拠（IVS/SVS のフォールバック分割破損ゼロ）と 1 フェイスあたり `<= 65,535` GID 制約の両立を達成した（MJ からの EX オーバーフロー **`0` 件**）。
  - **Unicode 18.0 + IVD (2026-08-03) + GJ PUP 実測カバレッジ**:
    - **CJK 統合・互換漢字**: **`102,999 / 102,999` (100.0%, `unresolved = 0`)** — BMP, Ext A..J (`4E00..323AF` + Ext J `323B0..`), Compat, Compat Supp すべて KAGE 解決。
    - **CJK 補助ブロック**: **`787 / 787` (100.0%, `unresolved = 0`)** — 部首補助 (`2E80..2EFF`), 康熙部首 (`2F00..2FDF`), IDS (`2FF0..2FFF`), CJK 記号 (`3000..303F`), 漢文 (`3190..319F`), CJK 筆画 (`31C0..31EF`), カタカナ拡張 (`31F0..31FF`), 仮名補助 (`1B000..1B0FF`), 仮名拡張A (`1B100..1B12F`), 小書き仮名 (`1B130..1B16F`)。
    - **CJK 互換漢字 SVS**: **`1,002 / 1,002` (100.0%, `unresolved = 0`)**。
    - **IVD 全 6 コレクション**: **`29,642 / 29,642` (100.0%, `unresolved = 0`)** — `Adobe-Japan1` (`14,684`), `Hanyo-Denshi` (`13,045`), `Moji_Joho` (`11,392`), `CAAPH` (`198`), `MSARG` (`154`), `KRName` (`36`)（重複コレクション所属含む）。
    - **フェイス内訳（計 `125,710` 文字ターゲット / `125,902` OTC 総グリフ）**:
      - Face 0 `MJ`: `65,299` ターゲット（IPAmj 基底 + `14,371` 0-GID IVS/SVS 再利用 + `4,513` 新規 UVS + `178` 縦組 `vert` + `.notdef` = **`65,478` グリフ** <= `65,535`, `cmap=54,576`, `ivs=30,358`）
      - Face 1 `GJ`: `9,421` ターゲット（Plane-16 PUP `U+100000`〜 = **`9,422` グリフ**, `cmap=9,422`）
      - Face 2 `EX`: `50,990` ターゲット（`50,828` スカラー + `124` 0-GID 再利用 + `162` 新規 EX 基底 UVS + `11` `vert` + `.notdef` = **`51,002` グリフ**, `cmap=50,828`, `ivs=286`）
- **フォントビルダー・CLI・スクリプト拡張 ([`builder.rs`](../crates/moji-kage-font/src/builder.rs), [`build_font.rs`](../crates/moji-kage-cli/src/build_font.rs), [`main.rs`](../crates/moji-kage-cli/src/main.rs), [`scripts/build_bunsen_fonts.sh`](../scripts/build_bunsen_fonts.sh))**:
  - `compute_unicode_ranges` に `0x1B000..=0x1B16F`（bit 49）・`0x31C0..=0x31EF`（bit 59）を追加した。
  - `build_single_volume` / `build_single_variable_volume` で `(base, vs)` の `seen_ivs` 重複排除を追加し、`tag_overlay_provenance` でオーバーレイ由来タグ付けと単一コードポイント重畳を分離した。
  - `--set <ex|pancjk>`, `--unicode-data`, `--ivd`, `--svs`, `--face <all|mj|gj|ex>` および複数 SFNT を結合・検証する `moji-kage pack-otc` サブコマンドを追加し、`scripts/build_bunsen_fonts.sh` に `--set pancjk --face <all|mj|gj|ex>` を統合した。

### 2. 全 4 種 Pan-CJK OTC / 12 種 WOFF 2.0 ビルド・独立検証結果

| 成果物 (`stage24-pancjk`) | `.otc` / `.otf` サイズ | `.woff2` (q=9) サイズ | グリフ / テーブル / 品質指標 |
| --- | ---: | ---: | --- |
| **`BunsenMincho-PanCJK.otc`** | **`52,053,768 B`** (`49.64 MiB`) | `34,897,348 B` 計 | 3 フェイス `125,902` 字 (`133.61s`), `draw_err=0, hinted_err=0` |
| — Face 0 `BunsenMincho-MJ` | `26,320,540 B` | `17,282,948 B` (`65.7%`) | `65,478` 字, `cmap=54,576, ivs=30,358`, `parity=0.9868/0.9632` |
| — Face 1 `BunsenMincho-GJ` | `4,657,272 B` | `3,474,304 B` (`74.6%`) | `9,422` 字, `cmap=9,422`, `parity=0.9847/0.9442` |
| — Face 2 `BunsenMincho-EX` | `21,076,012 B` | `14,140,096 B` (`67.1%`) | `51,002` 字, `cmap=50,828, ivs=286`, `parity=0.9873/0.9578` |
| **`BunsenGothic-PanCJK.otc`** | **`43,597,916 B`** (`41.58 MiB`) | `31,863,104 B` 計 | 3 フェイス `125,902` 字 (`102.73s`), `draw_err=0, hinted_err=0` |
| — Face 0 `BunsenGothic-MJ` | `22,296,924 B` | `15,847,916 B` (`71.1%`) | `65,478` 字, `cmap=54,576, ivs=30,358`, `parity=0.9908/0.9772` |
| — Face 1 `BunsenGothic-GJ` | `3,852,884 B` | `3,044,700 B` (`79.0%`) | `9,422` 字, `cmap=9,422`, `parity=0.9912/0.9646` |
| — Face 2 `BunsenGothic-EX` | `17,448,164 B` | `12,970,488 B` (`74.3%`) | `51,002` 字, `cmap=50,828, ivs=286`, `parity=0.9909/0.9667` |
| **`BunsenMincho-PanCJK-VF.otc`** (`CFF2`) | **`158,165,232 B`** (`150.83 MiB`) | `74,647,356 B` 計 | 3 フェイス `125,902` 字, `incompatible_parts=0`, `draw_err=0, sampled_draw_err=0` |
| — Face 0 `BunsenMincho-MJ-VF` | `80,216,672 B` | `36,894,148 B` (`46.0%`) | `65,478` 字, `gsubrs=33,899, lsubrs=34,289` |
| — Face 1 `BunsenMincho-GJ-VF` | `14,264,108 B` | `7,151,664 B` (`50.1%`) | `9,422` 字, `gsubrs=0, lsubrs=11,576`, `parity=0.9849/0.9450` |
| — Face 2 `BunsenMincho-EX-VF` | `63,685,124 B` | `30,601,544 B` (`48.1%`) | `51,002` 字, `gsubrs=33,899, lsubrs=33,873`, `parity=0.9877/0.9592` |
| **`BunsenGothic-PanCJK-VF.otc`** (`CFF2`) | **`126,915,484 B`** (`121.04 MiB`) | `63,707,668 B` 計 | 3 フェイス `125,902` 字, `incompatible_parts=0`, `draw_err=0, sampled_draw_err=0` |
| — Face 0 `BunsenGothic-MJ-VF` | `63,340,228 B` | `31,359,712 B` (`49.5%`) | `65,478` 字, `gsubrs=33,889, lsubrs=34,077`, `parity=0.9910/0.9772` |
| — Face 1 `BunsenGothic-GJ-VF` | `11,493,944 B` | `6,134,808 B` (`53.4%`) | `9,422` 字, `gsubrs=0, lsubrs=3,859`, `parity=0.9915/0.9652` |
| — Face 2 `BunsenGothic-EX-VF` | `52,081,984 B` | `26,213,148 B` (`50.3%`) | `51,002` 字, `gsubrs=15,697, lsubrs=33,899`, `parity=0.9911/0.9656` |

- **独立マルチツール検証 (`verify_stage24_pancjk.py` / `verify_stage24_chrome.mjs`)**:
  - **`libwoff2dec.so.1.0.2`**: 上記全 12 件の `.woff2` ファイルについて `ComputeWOFF2FinalSize` + `ConvertWOFF2ToTTF` により元 `.otf` と完全同一バイト長・`OTTO` ヘッダーへの復元を確認。
  - **`libfreetype.so.6` + `libharfbuzz.so.0` (96px, 4 OTC × 3 フェイス = 全 12 SFNT フェイス)**:
    - Face 0 (`MJ`): `Adobe-Japan1` (`14,630` checked / `3,061` distinct GID), `CAAPH` (`183` / `161`), `Hanyo-Denshi` (`12,875` / `7,346`), `KRName` (`36` / `21`), `MSARG` (`119` / `113`), `Moji_Joho` (`11,392` / `6,332`) の全 6 コレクション IVD と SVS (`990` checked) および横組カーニング・縦組 `vert` シェーピングの正常動作を確認。
    - Face 1 (`GJ`): Plane-16 PUP (`U+100000`〜) の実ビットマップ描画を確認。
    - Face 2 (`EX`): CJK 統合拡張 A〜J・互換・補助 23 ブロック（EX 単独 22 ブロック + MJ/EX 和集合 23/23 全網羅）および EX 基底 IVD `274` 件の実描画を確認。両 VF OTC 全 3 フェイスについて `wght 300/350/400/500/600/700` 全段階の厳密単調インク増加を確認。
  - **実機 Google Chrome (`--headless=new` CDP)**: 全 12 WOFF2 フェイスを CSS 3 フェイスフォールバック構成（Ext A..J・補助ブロック・Plane-16 PUP・全 6 コレクション IVD・SVS・EX 基底 IVS・`wght 300..700`・`vertical-rl`）でロードし、`loadedCount = 12`, `badCount = 0`, **`OTS_ERROR_COUNT = 0`** および実描画スクリーンショットを視覚確認した。


---

## v0.2.0 品質・圧縮・リリース基盤強化（Axes 1–5）

`bunsen-v0.1.x` から `bunsen-v0.2.0` に向け、OpenType バージョニング統合・参照フリー 7 軸品質監査（Axis 5）、コンパクトバイナリ仕上げコーデックと Bold/4-Master VF コンテクスチュアル仕上げ（Axis 1）、CFF1 アウトライン衛生と 4-pass ネストサブルーチン圧縮（Axis 2）、`mincho-v7-bunsen` 仮名調整・欧文ベースライン正規化・`bunsen-aesthetic` 共通部首修復（Axis 3）、およびモジュール構造整理・リリース 7 軸ゲート（Axis 4）を段階的に統合した。

### 1. Axis 5: 統一バージョニングと参照フリー 7 軸独立品質評価（PR #89）
- **OpenType バージョン統一 ([`mod.rs`](../crates/moji-kage-cli/src/build_font/mod.rs), [`build_bunsen_fonts.sh`](../scripts/build_bunsen_fonts.sh), [`.github/workflows/release-fonts.yml`](../.github/workflows/release-fonts.yml))**: `parse_font_revision_from_version_str` / `resolve_font_revision` により、`--version-str "Version 0.2.0"` を指定した Static / Variable ビルドで OpenType `name` ID 5 と `head.fontRevision`（`0.2`）を同時設定する。
- **7 軸独立品質ゲート ([`intrinsic.rs`](../crates/moji-kage-eval/src/intrinsic.rs), [`specimen.rs`](../crates/moji-kage-eval/src/specimen.rs), [`intrinsic_cmd.rs`](../crates/moji-kage-cli/src/intrinsic_cmd.rs))**: 外部基準フォントに依存せず、構造整合（T字隙間・カウンター漏れ）・微細可読性（48/24/16px 開口保持）・タイポグラフィ濃度均衡・ファミリー一貫性（`--check-weights` 単調性と VF 互換）・組版/約物/欧文/IVS（SFNT テーブル要約含む）・アウトライン衛生・KAGE 作字技巧の 7 軸を評価する `moji-kage intrinsic-audit`（KAGE モード / コンパイル済み `--font --face-index` モード、JSON/SVG 出力、`--compare-baseline --fail-on-regression`）を導入した。
  - AI-GJ カタログ N=200 `--check-weights` ベースライン実測: `overall 78.59`（`structure=70.20, legibility=68.95, color_balance=85.62, consistency=79.97, typesetting=100.00, outline_hygiene=96.30, kage_craft=49.11`）。

### 2. Axis 1: バイナリ仕上げコーデックと Bold / 4-Master VF 同期仕上げ（PR #90）
- **コンパクトバイナリコーデック `MKFP` / `MKFF` / `MKFC` ([`build.rs`](../crates/moji-kage-engine/build.rs), [`codec.rs`](../crates/moji-kage-engine/src/finish/codec.rs))**: `book`/`wide`/`feet`/`crossbar` モデルをビルド時にバイナリ化し、`Vec<Vec<...>>` を連続配列推論へ平坦化した（`book`: `1,081,415 B -> 210,269 B` [`5.14x`], `wide`: `1,081,284 B -> 210,269 B` [`5.14x`], `feet`: `41,646 B -> 16,425 B` [`2.54x`], `crossbar`: `37,817 B -> 15,142 B` [`2.50x`]）。
- **Bold (700) ＆ 4-Master VF 同期仕上げ ([`variable.rs`](../crates/moji-kage-engine/src/variable.rs), [`weight.rs`](../crates/moji-kage-cli/src/weight.rs))**: `w = 2`（実効特徴座標 `1.5`）および `wght 300/400/500/700` 全 4 マスターへポイント互換性判定（`paths_are_compatible`）付きのコンテクスチュアル仕上げを適用した（`--set ex` 検証で Static Bold `overall=88.80`, VF `overall=85.71`, `incompatible_parts=0`, `draw_err=0`, `font_revision=0.2000`）。

### 3. Axis 2: CFF1 アウトライン衛生と 4-Pass ネストサブルーチン圧縮（PR #91）
- **単一マスター CFF1 衛生最適化 ([`cff_simplify.rs`](../crates/moji-kage-font/src/cff_simplify.rs), [`cff.rs`](../crates/moji-kage-font/src/cff.rs))**: `cff2.rs` 側の VF マスター同期パスを保持したまま、CFF1 量子化後に極小ハンドル吸着（`snap_quant_handles`）・ヘアピン折返し除去（`collapse_quant_hairpins`）・最重コスト直線後への輪郭開始位置回転（`canonicalize_quant_contour_start`）・ヒントマスクグループ別最近傍輪郭並べ替え（`reorder_contours_and_hints`）を実施。
- **4-Pass ネストサブルーチン化 ([`cff_subr.rs`](../crates/moji-kage-font/src/cff_subr.rs))**: `MAX_SUBR_LEN=48`, `MAX_PASSES=4`, `MAX_CALL_DEPTH=6`（OTS 上限 `33,899` 維持）へ拡張し、生存サブルーチン本体も再帰走査する。
  - **500-GJ Bold OTF 実測**: `245,832 B -> 237,056 B`（`-8,776 B`, **`-3.57%`**）、`lsubrs 472 -> 239`、`hintmasks 3,018 (10,059 B) -> 1,918 (6,391 B)`、`intrinsic-audit` `overall 94.80 -> 94.87 (+0.07) [PASS]`, `outline_hygiene 97.47 -> 97.88 (+0.41)`（`spikes 105 -> 88`, `tiny_seg 5 -> 3`）, parity `mean=0.9907 min=0.9539`。

### 4. Axis 3: `mincho-v7-bunsen` 仮名調整・欧文ベースライン正規化・`bunsen-aesthetic`（PR #92）
- **仮名フレーミング (`presets/mincho-v7-bunsen.json`)**: 中性デフォルトの `kana_scale_x/y=0.96`, `kana_width_ratio=1.14`, `small_kana_scale=0.97` を [`params.rs`](../crates/moji-kage-engine/src/params.rs)・[`analyze.rs`](../crates/moji-kage-engine/src/analyze.rs)・[`mincho.rs`](../crates/moji-kage-engine/src/mincho.rs)・[`styled.rs`](../crates/moji-kage-engine/src/styled.rs)・[`variable.rs`](../crates/moji-kage-engine/src/variable.rs) に導入し、`is_fullwidth_kana_topology`（`topo.is_calligraphic_kana && topo.base_bbox[2] > 112.0`）により半角欧文（`g`, `c`, `s` 等）への誤適用を防止。
- **欧文ベースライン正規化 ([`latin.rs`](../crates/moji-kage-cli/src/build_font/latin.rs))**: Static・4-Master VF 双方の `--latin-metrics proportional` でフラット底辺を `y_em=0`、丸字形を `-7 EM` 光学オーバーシュートへ統一（`halfwidth` は無変更）。
- **`bunsen-aesthetic` 共通部首プロファイル ([`part-substitution-profiles.json`](../data/part-substitution-profiles.json))**: `approved-tgap`（3 ルール）に共通部首 5 件（`u25ad7-03`, `u91d2-01`, `u27fb7-01`, `u571f-01`, `u7cf8-01`）を加えた計 8 ルール / 8 カスタム部首を [`build_bunsen_fonts.sh`](../scripts/build_bunsen_fonts.sh) の既定設定へ配線。
  - **A/B 実測**: Global KAGE（N=400, `--check-weights`）で Mincho `78.31 -> 78.40 (+0.09) [PASS]`・Gothic `82.73 -> 82.73 [PASS]`、Compiled MJ OTF（1,200字, `cmap=1224`）で Static `79.18 -> 80.17 (+0.99) [PASS]`（`structure 97.00 -> 98.00`, `legibility 48.53 -> 54.14`）・4-Master VF `79.00 -> 80.01 (+1.01) [PASS]`（`incompatible_parts=0`, `sampled_draw_errors=0`）。

### 5. Axis 4: 構造整理・デプロイ耐性・リリース 7 軸品質ゲート（PR 5）
- [`optical::draw`](../crates/moji-kage-engine/src/optical.rs) を [`mincho_params_with_controls`](../crates/moji-kage-engine/src/variable.rs) へ共通化し、`crates/moji-kage-cli/src/build_font.rs`（7,134 行）を [`crates/moji-kage-cli/src/build_font/`](../crates/moji-kage-cli/src/build_font/mod.rs)（`mod`, `targets`, `latin`, `vertical`, `static_volume`, `variable_volume`, `verify`, `tests`）へ機能別分割。
- [`scripts/score_gj_catalog.mjs`](../scripts/score_gj_catalog.mjs) にハイフン付きプリセット名検証と非回帰ゲート付き `--refresh-dist` を追加。
- [`.github/workflows/release-fonts.yml`](../.github/workflows/release-fonts.yml) と [`scripts/package_bunsen_release.py`](../scripts/package_bunsen_release.py) に全 4 OTC × 3 フェイス（計 12 フェイス）の `intrinsic-audit` リリースゲートおよびビルド設定・監査結果バンドル統合を実装。

### 6. `bunsen-v0.2.0` 公開リリースアセット外部マルチツール実検証
GitHub Release [`bunsen-v0.2.0`](https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.2.0)（コミット `0c0fa96`）からダウンロードした実配信アーカイブ全 8 件（OTC/VF-OTC/WOFF2 ZIP 計 6 件 + `release-manifest.json` + `SHA256SUMS.txt`）に対する外部独立検証結果:
- **整合性 (`sha256sum -c SHA256SUMS.txt`)**: 全 7 ターゲット（6 ZIP 合計 `463,784,153 B` + `release-manifest.json`）が `OK`。展開後の OTC 4 件は `BunsenMincho-PanCJK.otc` (`52,480,824 B`), `BunsenGothic-PanCJK.otc` (`43,128,988 B`), `BunsenMincho-PanCJK-VF.otc` (`168,562,112 B`), `BunsenGothic-PanCJK-VF.otc` (`126,553,656 B`)。
- **`libwoff2dec.so.1.0.2` + `FT_New_Memory_Face`**: 公開 WOFF2 全 12 ファイル（Static MJ/GJ/EX + VF MJ/GJ/EX × Mincho/Gothic）が `OTTO` マジックへ完全復元され、`65,476 / 9,422 / 51,002` グリフの FreeType メモリロードに成功。
- **`libfreetype.so.6` + `libharfbuzz.so.0` (96px, 4 OTC × 3 フェイス)**:
  - Face 0 (`MJ`, `65,476` 字): 全 6 IVD コレクション（`Adobe-Japan1=14630(3059), CAAPH=183(161), Hanyo-Denshi=12875(7346), KRName=36(21), MSARG=119(113), Moji_Joho=11392(6332)`）、CJK SVS (`990` 件)、プロポーショナル欧文（`AV` 前送り Mincho `443` / Gothic `506`）、縦組 `「ー」`（`vert`）をすべて確認。
  - Face 1 (`GJ`, `9,422` 字): Plane-16 PUP (`U+100000..`) サンプルの実ビットマップ描画および VF 単調増加を確認。
  - Face 2 (`EX`, `51,002` 字): Ext A..J + 補助 23 ブロック（EX 単独 22 ブロック + MJ/EX 和集合 `23/23`）、EX 基底 IVD `274` 件を確認。両 VF OTC 全 3 フェイスで `wght 300/400/500/600/700` の単調インク増加を確認。
- **実機 Google Chrome Headless (`--headless=new` CDP)**: 公開 12 WOFF2 フェイスを同時ロードし、`loadedCount = 12`, `badCount = 0`, **`OTS_ERROR_COUNT = 0`** で Ext A..J・PUP・全 6 IVD・SVS・EX-IVD・縦組・`wght 300..700` の実描画を確認。

## v0.3.0 Wave 2A: `mincho-v8-bunsen` / `gothic-v5-bunsen` と `bunsen-aesthetic` 28 部首拡張

- **明朝プリセット [`presets/mincho-v8-bunsen.json`](../presets/mincho-v8-bunsen.json)**: 明朝の縦横コントラスト（`vert_half_w : horiz_half_w = 6.40 : 3.70 = 1.73 : 1`）を保ちつつ、横画密度減衰を抑制（`horiz_density_ratio: 0.992 -> 0.15`, `horiz_enclosed_ratio: 1.01 -> 1.07`）し、全体濃度補償（`density_strength: 0.514 -> 0.92`, `density_global_thresh: 7.53 -> 4.5`, `density_global_tau: 81.0 -> 105.0`, `density_min_scale: 0.64 -> 0.58`）と仮名幅（`kana_width_ratio: 1.14 -> 1.26`）を最適化（`mincho-v6.json` / `mincho-v7-bunsen.json` は無変更で保持）。
- **ゴシックプリセット [`presets/gothic-v5-bunsen.json`](../presets/gothic-v5-bunsen.json)**: `connect_overlap: 0.824 -> 1.20`, `open_end_ext: 0.228 -> 0.30`, `density_min_scale: 0.54 -> 0.48`, `density_strength: 0.956 -> 1.04` へ調整し、Noto Sans CJK JP パリティを維持（`mean_iou=0.5840`, `chamfer=2.27px`, `counter=0.984`）しながら角部・T-junction の白漏れ（`counter_leak`）を低減（`gothic-v4.json` は無変更で保持）。
- **共通部首プロファイル `bunsen-aesthetic` 拡張 ([`data/part-substitution-profiles.json`](../data/part-substitution-profiles.json))**: 既存 8 ルール（`approved-tgap` 3 件 + v0.2.0 5 件）に高頻度 CJK 部首 20 件（`u866b-01`, `u91d2-g`, `u8864-01`, `u25ad7-03-var-001`, `u91d2-01-var-002`, `u91d2-01-var-003`, `u5c71-g01`, `u866b-04`, `u8864-g01`, `u8d70-05`, `u793b-g`, `u5f73-g01`, `u4ebb-01-var-001`, `u9adf-03`, `u793b-01`, `u9ed1-01`, `u8d70-v05`, `u51fa-j`, `u8863-04`, `u7cf8-04`）を解析的 Bézier 交点スナップで追加し、計 **28 ルール / 28 カスタム部首**（`extra_history_loaded=0`, `diagnostics=0`）へ拡張。
- **7 軸内在品質 A/B 実測 (`intrinsic-audit --compare-baseline --fail-on-regression`)**:

| コーパス / スタイル | 比較 | 全体 | 構造 | 可読性 | 濃度バランス | 整合性 | 線衛生 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 400字 (`dump+gj`, `--check-weights`) Mincho | `v7 + approved-tgap` → `v8 + bunsen-aesthetic` | `77.17 → 79.71 (+2.54)` | `69.25 → 68.60` | `66.52 → 80.87 (+14.35)` | `62.11 → 66.19 (+4.08)` | `93.83 → 93.90` | `96.92 → 96.88` |
| 400字 (`dump+gj`, `--check-weights`) Gothic | `v4 + approved-tgap` → `v5 + bunsen-aesthetic` | `82.90 → 84.58 (+1.68)` | `68.00 → 79.00 (+11.00)` | `98.27 → 97.84` | `68.50 → 69.53 (+1.03)` | `94.48 → 94.60` | `99.53 → 99.57` |
| 600字 (`dump-only`) Mincho | `v7 + approved-tgap` → `v8 + bunsen-aesthetic` | `82.04 → 85.15 (+3.11)` | `86.90 → 86.90` | `69.88 → 86.96 (+17.08)` | `59.94 → 64.52 (+4.58)` | `93.05 → 93.12` | `98.68 → 98.75` |
| 600字 (`dump-only`) Gothic | `v4 + approved-tgap` → `v5 + bunsen-aesthetic` | `86.12 → 86.52 (+0.40)` | `76.00 → 78.00 (+2.00)` | `99.72 → 99.52` | `67.63 → 68.46 (+0.83)` | `93.70 → 93.85` | `99.99 → 99.99` |

  両スタイルとも 400字 `--check-weights` で `weight_mono=64/64`, `vf_compat=64/64`, `fallback_parts_total=0` を達成。

## v0.3.0 Wave 2B: CFF2 VF 圧縮・GPOS 組版拡張・`build_font` 構造整理

- **CFF2 Variable Font 圧縮 ([`cff2.rs`](../crates/moji-kage-font/src/cff2.rs), [`cff2_subr.rs`](../crates/moji-kage-font/src/cff2_subr.rs), [`cff_simplify.rs`](../crates/moji-kage-font/src/cff_simplify.rs), [`variable.rs`](../crates/moji-kage-font/src/variable.rs))**:
  - `avar(500)` マッピングを `13/32 (0.40625)`（`F2Dot14` 厳密表現）へ調整し、適応 2/3-region `ItemVariationStore`（`vstore` / `vsindex`）を導入。線形許容内（`CFF2_ADAPTIVE_MED_TOL_EM = 1.2`、三次曲線制御点は Bernstein 重み `0.60`）のグリフは 2-region `vsindex=0`（`[Light, Bold]`）、それ以外は非重複厳密 3-region `vsindex=1`（`[Light, Med, Bold]`、`VariationRegionList` 計 4 region）で符号化し、全 4 マスターの厳密性と `skrifa` unscaled でのフロア誤差ゼロを両立。
  - `cff2_subr.rs` を `vsindex` スコープ分離付き 4-pass 入れ子サブルーチン化（`MAX_CALL_DEPTH=6`、`blend_overhead` 見積もり、6 ラウンド剪定、サブルーチン内 `return`/`endchar`/`vsindex` 禁止）へ刷新し、WOFF2 圧縮率を悪化させていた 1-op 曲線重複排除を削除。
  - 同期済み量子化後ハイジーン（非単調 span-1 振動に限定したオンカーブジッタスナップ、ハンドル軸スナップ、ヘアピン統合、輪郭始点正規化、輪郭近傍順序最適化）を追加。
- **GPOS 組版拡張 ([`gpos_gen.rs`](../crates/moji-kage-cli/src/gpos_gen.rs))**:
  - JIS ノノカギ（`〝`/`〞`/`〟`）を `halt`/`vhal`/`chws`/`vchw`/`palt`/`vpal` に追加。
  - `/`・`?`・`!` および Latin-1 アクセント文字（`À..Ö`, `Ø..ö`, `ø..ÿ`）を ASCII 基底文字クラス共有・無損失行列重複排除付き `PairPosFormat2` クラスカーニングへ移行し、等幅数字（`0-9`）の非カーニングを維持したまま `GPOS` サイズを削減。
- **アーキテクチャ整理 ([`build_font/`](../crates/moji-kage-cli/src/build_font/mod.rs), [`cff.rs`](../crates/moji-kage-font/src/cff.rs), [`cff_subr.rs`](../crates/moji-kage-font/src/cff_subr.rs), [`verify.rs`](../crates/moji-kage-font/src/verify.rs))**:
  - 26–29 引数のボリュームビルド呼び出しを `VolumeBuildContext` + `VolumeBuildRequest` + `resolve_face_families` へ集約し、本番ビルダーの `clippy::too_many_arguments` 抑制を撤去。`is_finite_point` およびサブルーチン定数（`MAX_SUBR_LEN`, `MAX_CALL_DEPTH`, `FD_GLOBAL`）を共通化し、CI Clippy 警告 0 件を達成。

### 3,000字 MJ 4-Master CFF2 VF 実測（`mincho-v8-bunsen` / `gothic-v5-bunsen` + `bunsen-aesthetic`）

| 指標（3,178 glyphs） | Mincho Before | Mincho After | 差分 | Gothic Before | Gothic After | 差分 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `.otf` 合計 | `3,572,224 B` | `3,390,740 B` | `-5.08%` | `2,973,760 B` | `2,703,028 B` | `-9.10%` |
| `CFF2` テーブル | `3,512,156 B` | `3,331,181 B` | `-5.15%` | `2,914,138 B` | `2,643,735 B` | `-9.28%` |
| `.woff2` (q=9) | `1,806,380 B` | `1,784,640 B` | `-1.20%` | `1,593,456 B` | `1,576,032 B` | `-1.09%` |
| `GPOS` テーブル | `12,070 B` | `11,560 B` | `-4.23%` | `11,616 B` | `11,288 B` | `-2.82%` |
| `vsindex` 分割 (`vs0 / vs1`) | — | `899 (28.3%) / 2,279 (71.7%)` | — | — | `1,512 (47.6%) / 1,666 (52.4%)` | — |
| `gsubrs / lsubrs` | `254 / 2,082` | `149 / 2,434` | — | `99 / 1,164` | `153 / 1,523` | — |
| ラスタパリティ (`mean / min`) | `0.9895 / 0.9659` | `0.9895 / 0.9659` | `+0.0000` | `0.9908 / 0.9707` | `0.9908 / 0.9707` | `+0.0000` |
| `draw_err / sampled_draw_err` | `0 / 0` | `0 / 0` | `0` | `0 / 0` | `0 / 0` | `0` |

- **実機 Headless Chrome 検証**: Mincho/Gothic 両方の `.otf`・`.woff2`（4 フェイス、`wght 300/400/500/700`）で `loaded=4, failed=0, OTS_ERROR_COUNT=0` を確認。標本テキスト（`「〝文選明朝〟」『日本語組版』永東国鬱` / `AV To Wa T/A A/V W? P! ÁV ÄW ÖT ÉP 2026 1080`）の描画・ノノカギ約物・カーニング・等幅数字整合を目視確認済み。

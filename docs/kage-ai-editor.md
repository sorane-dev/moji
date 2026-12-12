# Pure Rust KAGE AI エンジンと Web エディター

このドキュメントでは、`moji` における **クリーンルーム実装の Pure Rust KAGE エンジン**、**Pure Rust AI KAGE 導出エンジン**（[Burn](https://burn.dev/) + 構造解析のハイブリッド構成）、および **Leptos WASM 製の Web 版 KAGE エディター** の設計と検証結果をまとめています。

> **クリーンルーム設計とコア統合**
> すべての KAGE クレートはゼロから設計・実装しており、GPL-3.0 ライセンスの `kurgm/kage-engine` / `kurgm/kage-editor` のソースコードは参照・流用していません。以前は AI/エディター系と本流レンダラでパーサ・展開・描画クレートが並存していましたが、現在は全系統が [`crates/moji-kage-format`](kage-engine.md)（形式解析・部品展開）と [`crates/moji-kage-engine`](kage-engine.md)（`mincho-v2` 明朝・ゴシック・骨格レンダリング・SVG/ラスタ化）へ一本化されています（`MIT OR Apache-2.0`）。Phase 4 より [`crates/moji-kage-engine`](kage-engine.md)（`mincho-v2` 文選明朝合成）および `crates/moji-kage-font`（TrueType `.ttf` 生成）を `moji-kage-ai-cli`（`export-kage --ttf`）と Web エディター（WASM 直接描画・SVG/TTF 書き出し）の双方へ統合し、AI 導出・エディター編集・実フォント生成を一気通貫のクリーンルーム・パイプラインとして運用できます。

## ワークスペース構成

Web エディター・AI 導出系は共通の KAGE コア（`moji-kage-format` + `moji-kage-engine`）の上に構築し、ネイティブ（CLI/サーバー）と `wasm32-unknown-unknown`（ブラウザ WASM）の双方で同じ構造展開と `mincho-v2`・`moji-kage-font` 生成を利用します。

```mermaid
flowchart LR
    FMT["moji-kage-format (構文・doc AST・部品展開)"] --> ENG["moji-kage-engine (mincho-v2 / ゴシック / 骨格 / ラスタ)"]
    FMT --> IO["moji-glyph-io (TTF/PNG/GlyphWiki/GJ)"]
    FMT --> AI["moji-kage-ai (Hybrid + Burn 0.22.1)"]
    ENG --> AI
    IO --> AI
    FMT --> ED["moji-kage-editor (Leptos 0.8.23 WASM)"]
    ENG --> ED
    FNT["moji-kage-font (TrueType TTF 生成)"] --> ED
    IO --> ED
    AI --> ED
    FMT --> CLI["moji-kage-ai-cli (CLI + Axum 0.8.9)"]
    ENG --> CLI
    FNT --> CLI
    IO --> CLI
    AI --> CLI
```

| クレート | 主な責務 | 主な型・関数 | ターゲット |
| --- | --- | --- | --- |
| `crates/moji-kage-format` | 200x200 KAGE パーサ、`doc` 編集 AST、`99:` 部品展開、GlyphWiki ダンプ読込（`native-io`） | `KageGlyph`, `parse_kage_doc`, `resolve_glyph`, `expand_glyph`, `MemoryGlyphStore` | Native / WASM (`native-io` 除く) |
| `crates/moji-kage-engine` | `mincho-v2` 明朝・ゴシック・骨格レンダリング、重なり除去（`boolean-ops`）、SVG/ラスタ化（`raster`） | `render_glyph`, `render_doc_glyph`, `rendered_to_svg`, `rasterize_doc_glyph`, `StyleParams` | Native / WASM |
| `crates/moji-glyph-io` | TTF/OTF 抽出（`ttf-parser`）、画像二値化・スケルトン・EDT、GlyphWiki データセット構築、未定義 GJ 監査 | `TargetGlyph`, `GlyphWikiDataset`, `GjAuditReport`, `audit_missing_gj` | Native / WASM (`native-io` 除く) |
| `crates/moji-kage-ai` | 検索索引（`.mki`）、部品合成・骨格トレース・逆レンダリング座標最適化、Burn 学習・推論 | `GlyphIndex`, `HybridKageDeriver`, `GlyphEncoderNet`, `KageStrokeNet`, `optimize_kage`, `evaluate_kage` | Native / WASM (推論・最適化) |
| `crates/moji-kage-ai-cli` | `moji-kage-ai` CLI（`audit-gj`, `index-glyphwiki`, `train`, `derive --resume --jobs`, `eval`, `bench`, `render`, `export-kage --ttf`, `export-showcase`, `serve`）と Axum API サーバー | `build_router`, `ServerState`, `SavedDraftRecord`, `collect_export_bundle`, `build_bundle_ttf`, `build_showcase_pack` | Native |
| `crates/moji-kage-editor` | ブラウザ完結 Pure Rust Web KAGE エディター（`mincho-v2` 描画 + TTF/SVG 出力 + WASM スナップ + 静的 `gj-showcase.json` レビュー & `localStorage`） | `App`, `EditorState`, `GlyphCanvas`, `StrokeInspector`, `LeftSidebar`, `AiPanel`, `build_single_glyph_ttf` | WASM (`wasm32-unknown-unknown`) |

## 行政事務標準文字（GJ）の未KAGE定義監査

行政事務標準文字の原典データ（`acgjm-20260818.zip` / `gj-codes.csv`、Plane 16 外字領域 `U+100000` 以降）と GlyphWiki ダンプ（`dump.tar.gz`、全 `2,100,848` 件、`jgj-DDDDDD` 命名形式）を突合した結果、`audit-gj` は次の通り未定義・要修正対象を特定しました。

| 項目 | 件数・内訳 | 備考 |
| --- | --- | --- |
| 対象 GJ 総数 (`total_gj`) | `9,420` 件 | `acgjm.ttf` (`unitsPerEm=2048`, `numGlyphs=9422`) |
| GlyphWiki 定義済み (`defined_in_glyphwiki`) | `6,711` 件 | `jgj-DDDDDD` として実データまたは別名先が定義済み |
| GlyphWiki 未定義 (`missing_in_glyphwiki`) | `2,706` 件 | 例: `GJ000557` (`U+10030B`), `GJ000559` (`U+10030F`), `GJ000560` (`U+100318`), `GJ000561` (`U+10032A`) |
| 空定義・壊れた別名 (`broken_or_empty_target`) | `3` 件 | `GJ001808` (`u2ff0-u5341-u26271-var-001`), `GJ002662` (`u2ff0-u2ff1-u4e1a-u3405-u5bf8`), `GJ006030` (`u2ff0-u79be-u591b`) |
| 要作字・導出合計 | `2,709` 件 | 漢字領域 `2,709` 件・仮名領域 `0` 件 (`missing-gj.csv` / `missing-gj.jsonl`) |

## ハイブリッド Neuro-Symbolic AI エンジン（Pure Rust + Burn）

漢字・かな・崩し字・未定義 GJ の形状多様性に対応するため、単一モデルではなく複数の幾何・ニューラル手法を統合し、レンダリング結果同士を比較（IoU / Chamfer 距離 / 最大欠損連結成分 `max_missing_blob`）して最良候補を選ぶ構成を採用しています。

```mermaid
flowchart TD
    IN["入力 (GJ TTF / 画像 PNG / 任意TTF)"] --> FEAT["正規化200x200輪郭・骨格・距離場・64次元記述子"]
    FEAT --> S1["戦略1: 類似グリフ検索 + 残差ストローク修正"]
    FEAT --> S2["戦略2: 99部品組合せ + 変位探索"]
    FEAT --> S3["戦略3: Zhang-Suen細線化 + 3次Bezier抽出 + StrokeNet補正"]
    S1 --> OPT["逆レンダリング座標最適化 (optimize_kage)"]
    S2 --> OPT
    S3 --> OPT
    OPT --> EVAL["品質トリアージ (HighConfidence / NeedsReview / Abstain)"]
```

### Burn `0.22.1` ニューラルモデルとハードウェアバックエンド

- **`GlyphEncoderNet`**（学習済み重み例 `encoder.bpk` 約 572 KB）: 64x64 2値マスクから 128 次元の視覚埋め込みベクトルを出力し、全体検索・領域部品検索（`+compswap` / `ComponentCompose`）の双方に利用します（索引 `.mki` へは `int8` 量子化して格納）。
- **`KageStrokeNet`**（学習済み重み例 `stroke.bpk` 約 2.5 MB）: グリフ画像表現と候補画特徴を入力に、筆画パラメータ補正量を予測します。
- **バックエンド選択**: 標準では `burn` の `flex`（Pure Rust CPU + SIMD）で動作し、外部 C++/Python 依存を持ちません。GPU を使う場合は `crates/moji-kage-ai` の Feature Flag（`wgpu` / `cuda` / `metal`）を有効化してビルドできます。

### 実測ベンチマーク

以下は本リポジトリで実際にコマンドを実行して得た計測結果です（モデル重み・索引 `.mki`・ベンチマーク JSON・作業 JSONL はリポジトリ外の `.cache/moji-work/` に出力し、Git には含めていません）。

1. **Burn 学習 & 拡張検索索引 (`--device flex --epochs 6 --batch-size 16` + 55k 拡張インデックス)**
   - `GlyphEncoderNet`（1,200 層別サンプル / epoch loss）: `[1.5869169, 0.7561971, 0.51800287, 0.35275868, 0.31195828, 0.28658864]`
   - `KageStrokeNet`（614 マルチスクリプトサンプル / epoch loss）: `[5.031079, 4.386783, 4.187099, 4.0205035, 3.9062734, 3.8238573]`
   - `index-glyphwiki --encoder-model encoder.bpk --max-entries 55000`: 優先度表を見直して正規 `u*-01..-10`・`u2e80..u2fdf`・BMP 漢字・仮名・`jgj-*`・`-j/-jv` を網羅した `54,967` 件を構築（128 次元 `neural_emb_i8` 付き、索引約 `38.4 MB`）。

2. **精度改善ループ `Before (v0) → Phase 1 → Phase 2 → Phase 3` ベンチマーク比較 (`moji-kage-ai bench --compare`)**
   - **Phase 1**: 索引 Ext-F/Ext-G 部首・仮名誤認修正、`skeleton_trace` T 字交差分割・SDF ギャップ検証、`optimizer` Phase C 累積ドリフト制限付き剪定、`fill_residual_holes` 導入。
   - **Phase 2**: 量子化埋め込み付き和集合検索（`cos64` ∪ `neural_emb_i8`）、再帰別名展開と `local_iou >= 0.72 && outside <= 0.18` 局所部品一致判定、`Case A/B` 最悪部品分割および `+compswap` / `+partsurg`、崩し字 PUA 向けデュアルスクリプト骨格トレースを導入。
   - **Phase 3**: `54,967` 件への索引拡大、`80 + 40` 和集合検索と異体字ベース重複排除（上位 8 件）、2 パス反復 `fill_residual_holes`、`+partsurg` の単独整列歪み除去とマージン補正付き `fit_component_box_to_region`（`+compswap` / `ComponentCompose` + Burn 領域埋め込み）、および `--approved-drafts` 再学習・`export-kage` 閉ループを導入。

| コホート | 件数 (v0→P1→P2→P3) | Mean IoU (v0→P1→P2→P3) | Chamfer (v0→P1→P2→P3) | 画数中央値 (v0→P1→P2→P3) | 微小画 `<9` (v0→P1→P2→P3) | 部品再利用 `99:` (v0→P1→P2→P3) | `HighConfidence` (v0→P1→P2→P3) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `gj_early_15` | `15 → 15 → 15 → 15` | `0.762 → 0.788 → 0.798 → 0.807` (`+0.009` vs P2) | `0.44 → 0.28 → 0.24 → 0.23` | `51 → 22 → 21 → 16` | `27.7 → 0.4 → 0.5 → 0.5` | `0.0% → 0.0% → 0.0% → 6.7%` | `4/15 → 9/15 → 9/15 → 10/15` |
| `gj_kanji_15` | `15 → 15 → 15 → 15` | `0.820 → 0.818 → 0.818 → 0.834` (`+0.016` vs P2) | `0.23 → 0.23 → 0.24 → 0.20` | `98 → 27 → 28 → 30` | `57.7 → 0.3 → 0.2 → 0.4` | `0.0% → 0.0% → 33.3% → 13.3%` | `9/15 → 9/15 → 11/15 → 12/15` |
| `gj_complex_15` | `15 → 15 → 15 → 15` | `0.819 → 0.863 → 0.849 → 0.854` (`+0.005` vs P2) | `0.30 → 0.18 → 0.20 → 0.19` | `58 → 27 → 27 → 26` | `27.8 → 0.8 → 0.6 → 1.0` | `0.0% → 0.0% → 100.0% → 100.0%` | `10/15 → 11/15 → 10/15 → 11/15` |
| `heldout_multi` | `16 → 13 → 13 → 12` | `0.925 → 0.940 → 0.940 → 0.933` (`-0.007` vs P2) | `0.09 → 0.06 → 0.06 → 0.07` | `15 → 13 → 10 → 9` | `2.4 → 0.2 → 0.4 → 0.2` | `25.0% → 23.1% → 61.5% → 41.7%` | `13/16 → 12/13 → 12/13 → 11/12` |

3. **実データ導出サマリー & `export-kage` 出力検証（Phase 3 適用後）**

| 評価セット | 件数 | Mean IoU | Mean Chamfer (KAGE単位) | 画数中央値 | 部品 (`99:`) 採用 | トリアージ内訳 |
| --- | --- | --- | --- | --- | --- | --- |
| 未定義 GJ 先頭バッチ (`GJ000557`..`GJ000596`) | `30` | `0.816342` | `0.211669` | `16` | `1` 件 (`3.3%`) | `high_confidence=23`, `needs_review=7`, `abstain=0` |
| 未定義 GJ 漢字バッチ (`--offset 800 --limit 15`, `GJ006438`..`GJ006457`) | `15` | `0.834340` | `0.203772` | `30` | `2` 件 (`13.3%`) | `high_confidence=12`, `needs_review=3`, `abstain=0` |
| 崩し字画像 (`sample-kuzushiji.png --script kuzushiji`) | `1` | `0.927812` | `0.063077` | `25` | `0` 件 (`0.0%`) | `high_confidence=1` (`WholeGlyphEdit` / `u1b0f6+surgery+fill`) |

- **`export-kage` 検証（Phase 3）**: 上記 45 件の GJ 下書きから `--min-status high_confidence` で `exported_count=35` 件（推移的 `99:` 依存解決済み部品 `dependency_count=2` 件、`unresolved_dependencies=[]`）を `gj-kage-dump.txt` + `gj-kage-manifest.json` として書き出しました。

4. **Phase 4 層別 100 字種バッチ・`mincho-v2` TTF 生成・静的レビュー統合**

| 層別バッチ区間 (`missing-gj.jsonl`) | 件数 | Mean IoU | Mean Chamfer | 画数中央値 | 部品 (`99:`) 採用 | トリアージ内訳 |
| --- | --- | --- | --- | --- | --- | --- |
| 初期バッチ (`--offset 0 --limit 30`) | `30` | `0.8163` | `0.2117` | `16` | `1` 件 (`3.3%`) | `high=23`, `review=7`, `abstain=0` |
| 漢字バッチ (`--offset 800 --limit 25`) | `25` | `0.8343` | `0.2048` | `29` | `4` 件 (`16.0%`) | `high=21`, `review=4`, `abstain=0` |
| 複合漢字バッチ (`--offset 1500 --limit 25`) | `25` | `0.8410` | `0.2148` | `31` | `16` 件 (`64.0%`) | `high=18`, `review=7`, `abstain=0` |
| 後半バッチ (`--offset 2200 --limit 20`) | `20` | `0.8391` | `0.2178` | `25.5` | `12` 件 (`60.0%`) | `high=16`, `review=4`, `abstain=0` |
| **合計（層別 100 字種）** | **`100`** | **`0.8315`** | **`0.2119`** | **`27`** | **`33` 件 (`33.0%`)** | **`high=78`, `review=22`, `abstain=0`** |

- **`export-kage --ttf`（`moji-kage-engine` `mincho-v2` + `moji-kage-font`）検証**: `gj-drafts-100.jsonl` から `--min-status high_confidence` で `exported_count=78` 件（依存部品 `dependency_count=12` 件、`unresolved_dependencies=[]`）を抽出し、`gj-kage-mincho.ttf`（`compiled_glyphs=78`, `skipped_glyphs=0`, `252,868 bytes` / `247 KB`, Plane-16 `U+100000` 台 `cmap` Format 12 + `ttf-parser` 検証通過, `mean_mincho_v2_iou=0.7304`）をビルドしました。
- **静的ブラウザレビュー用パック (`export-showcase`)**: 上記 100 字種と推移的 `99:` 依存部品 `23` 件、64x64 参照字形 PNG、上位 2 候補を `crates/moji-kage-editor/public/gj-showcase.json`（`698,869 bytes` / `683 KB`）へ同梱しています。

## Pure Rust Web 版 KAGE エディター (`moji-kage-editor`)

[Leptos](https://leptos.dev/) (`0.8.23` / CSR) で構築し、`trunk build --release --public-url ./ --dist ../../site/public/kage-editor` で Pure Rust WASM バンドルを生成します。

- **SVG 直接編集 + `文選明朝 (v2)`**: `moji-kage-engine`（`mincho-v2` 文選明朝合成）・ゴシック・骨格の即時切替に対応しつつ、`200x200` 座標系での画・部品ドラッグ、制御点編集、グリッドスナップ、Undo / Redo、新規ストローク追加（直線/曲線/折れ/複曲線/縦払）、部品展開 (`Expand to Strokes`) がそのまま動作します。
- **ブラウザ内 WASM 支援・直接フォント出力**: ローカル画像・TTF/OTF 読込、オーバーレイ・左右比較・差分ヒートマップ（`compute_diff_rgba`）、リアルタイム IoU / Chamfer 表示、`WASM スナップ`、オフライン複数候補導出（`derive_skeleton_candidates`）、`mincho-v2` + `linesweeper` 重なり除去 SVG 出力、単体 **`TTF 出力`**（`moji-kage-font` による Plane-16 暫定符号または `U+E000` 入りの実 `.ttf` 生成）、および **`KAGE+依存出力`** を提供します。
- **静的 GJ レビューモード & Axum サーバー連携 (`moji-kage-ai serve`)**: `moji-kage-ai serve` 未接続の静的ホスティング環境でも自動的に `gj-showcase.json`（層別 100 字種）を読み込み、`?gj=GJxxxxxx` URL クエリによる直結オープン・状態フィルタ（`要確認` / `高信頼` / `承認済` / `99:部品`）・ブラウザ `localStorage`（`moji_kage_reviews_v1`）への判定保存と **`レビューJSONL出力`**（`train --approved-drafts` / `export-kage` 互換）をブラウザ完結で利用できます。

## 実行手順

```bash
# 1. 原資料の取得・GJコード抽出
python3 scripts/fetch_sources.py --dest ~/.cache/moji-originals
python3 scripts/extract_gj_codes.py --originals ~/.cache/moji-originals --out ~/.cache/moji-originals/gj-codes.csv

# 2. CLI のリリースビルド（GPU 利用時は crates/moji-kage-ai の feature を有効化）
cargo build --release -p moji-kage-ai-cli

# 3. 未定義 GJ の監査・学習・55k索引化・並列レジューム導出・TTF/ショーケース出力
./target/release/moji-kage-ai audit-gj --originals ~/.cache/moji-originals --out-dir ~/.cache/moji-work
./target/release/moji-kage-ai train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --model encoder --out ~/.cache/moji-work/encoder.bpk --epochs 6 --batch-size 16 --max-samples 1200 --device flex
./target/release/moji-kage-ai train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --model stroke --out ~/.cache/moji-work/stroke.bpk --epochs 6 --batch-size 16 --max-samples 614 --device flex
./target/release/moji-kage-ai index-glyphwiki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --encoder-model ~/.cache/moji-work/encoder.bpk --out ~/.cache/moji-work/glyphwiki.mki --max-entries 55000
for spec in "0 30" "800 25" "1500 25" "2200 20"; do
  set -- $spec
  ./target/release/moji-kage-ai derive --index ~/.cache/moji-work/glyphwiki.mki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --encoder-model ~/.cache/moji-work/encoder.bpk --stroke-model ~/.cache/moji-work/stroke.bpk --missing-gj ~/.cache/moji-work/missing-gj.jsonl --acgjm ~/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip --offset "$1" --limit "$2" --resume --jobs 2 --out ~/.cache/moji-work/gj-drafts-100.jsonl
done
./target/release/moji-kage-ai export-kage --drafts ~/.cache/moji-work/gj-drafts-100.jsonl --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --acgjm ~/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip --min-status high_confidence --out-dir ~/.cache/moji-work/gj-export-100 --ttf ~/.cache/moji-work/gj-export-100/gj-kage-mincho.ttf
./target/release/moji-kage-ai export-showcase --drafts ~/.cache/moji-work/gj-drafts-100.jsonl --missing-gj ~/.cache/moji-work/missing-gj.jsonl --acgjm ~/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --out crates/moji-kage-editor/public/gj-showcase.json --phase "Phase 4"
# ブラウザから出力した gj-local-reviews.jsonl 等を閉ループで再学習・索引へ還流する場合:
./target/release/moji-kage-ai train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --approved-drafts ~/.cache/moji-work/gj-local-reviews.jsonl --model stroke --out ~/.cache/moji-work/stroke-v2.bpk --epochs 6 --batch-size 16 --max-samples 614 --device flex
./target/release/moji-kage-ai index-glyphwiki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --approved-drafts ~/.cache/moji-work/gj-local-reviews.jsonl --encoder-model ~/.cache/moji-work/encoder.bpk --out ~/.cache/moji-work/glyphwiki.mki --max-entries 55000
./target/release/moji-kage-ai bench --index ~/.cache/moji-work/glyphwiki.mki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --missing-gj ~/.cache/moji-work/missing-gj.jsonl --acgjm ~/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip --encoder-model ~/.cache/moji-work/encoder.bpk --stroke-model ~/.cache/moji-work/stroke.bpk --out ~/.cache/moji-work/bench-phase3.json --compare ~/.cache/moji-work/bench-phase2.json

# 4. Web エディターの WASM ビルドとサーバー起動
(cd crates/moji-kage-editor && trunk build --release --public-url ./ --dist ../../site/public/kage-editor)
./target/release/moji-kage-ai serve \
  --dist site/public/kage-editor \
  --originals ~/.cache/moji-originals \
  --index ~/.cache/moji-work/glyphwiki.mki \
  --drafts ~/.cache/moji-work/gj-drafts-100.jsonl \
  --encoder-model ~/.cache/moji-work/encoder.bpk \
  --stroke-model ~/.cache/moji-work/stroke.bpk \
  --port 8787
```

## 公開サイト統合 (`https://moji.sorane.dev/kage-editor/`)

[`.github/workflows/deploy-site.yml`](../.github/workflows/deploy-site.yml) により、`main` への反映時に `crates/moji-kage-editor` を `site/public/kage-editor/` へビルドしたうえで Cloudflare Worker `moji`（[`site/wrangler.jsonc`](../site/wrangler.jsonc)）およびキャッシュ・MIME ヘッダー設定（[`site/public/_headers`](../site/public/_headers)）とともに `https://moji.sorane.dev/` へデプロイします。

- 公開パス:
  - `https://moji.sorane.dev/kage-editor/` — Web 版 KAGE エディター（`mincho-v2` + 単体 `.ttf` 生成 + 静的 GJ 100 字種レビュー対応、`?gj=GJxxxxxx` 指定可）
  - `https://moji.sorane.dev/kage-editor/report.html` — 静的視覚精度レポート（[`crates/moji-kage-editor/public/report.html`](../crates/moji-kage-editor/public/report.html) · 各 GJ からエディター直結リンク対応）
  - `https://moji.sorane.dev/kage-editor/gj-showcase.json` — 静的レビュー用 100 字種パック（[`crates/moji-kage-editor/public/gj-showcase.json`](../crates/moji-kage-editor/public/gj-showcase.json)）
- 公開サイト上ではサーバー API 無しでも `gj-showcase.json` による未定義 GJ 100 字種のレビュー、`文選明朝 (v2)` 表示、`WASM スナップ`、ブラウザ `localStorage` 保存と **`レビューJSONL出力`**、SVG / **`TTF 出力`** / **`KAGE+依存出力`** がブラウザ完結で動作します（全 2,709 件の検索・Burn AI 再導出・一括承認エクスポートを使う場合はローカルで `moji-kage-ai serve` を起動してください）。
- PR や push の検証は [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) が全クレートの `cargo test` と WASM ビルドを自動チェックします。

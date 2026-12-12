# Pure Rust KAGE AI エンジンと Web エディター

このドキュメントでは、`moji` における **クリーンルーム実装の Pure Rust KAGE エンジン**、**Pure Rust AI KAGE 導出エンジン**（[Burn](https://burn.dev/) + 構造解析のハイブリッド構成）、および **Leptos WASM 製の Web 版 KAGE エディター** の設計と検証結果をまとめています。

> **クリーンルーム設計と既存エンジンとの共存・統合方針**
> `crates/moji-kage` および `crates/moji-kage-editor` はゼロから設計・実装しており、GPL-3.0 ライセンスの `kurgm/kage-engine` / `kurgm/kage-editor` のソースコードは参照・流用していません。`main` ブランチの [`crates/moji-kage-{format,engine,font,eval,cli}`](kage-engine.md)（`MIT OR Apache-2.0`）とはクレート・バイナリ名を分離（AI/サーバー CLI は `crates/moji-kage-ai-cli` / バイナリ `moji-kage-ai`）して共存させており、後続フェーズで `moji-kage-engine` (`mincho-v2`) 側へレンダリングを段階的に一本化していく構成です。

## ワークスペース構成

Web エディター・AI 導出系は次の 5 クレートで構成し、コアエンジン・文字 I/O・構造最適化部分はネイティブ（CLI/サーバー）と `wasm32-unknown-unknown`（ブラウザ WASM）の双方で共通利用します。

```mermaid
flowchart LR
    K["moji-kage (Native/WASM KAGE)"] --> IO["moji-glyph-io (TTF/PNG/GlyphWiki/GJ)"]
    K --> AI["moji-kage-ai (Hybrid + Burn 0.22.1)"]
    IO --> AI
    K --> ED["moji-kage-editor (Leptos 0.8.23 WASM)"]
    IO --> ED
    AI --> ED
    K --> CLI["moji-kage-ai-cli (CLI + Axum 0.8.9)"]
    IO --> CLI
    AI --> CLI
```

| クレート | 主な責務 | 主な型・関数 | ターゲット |
| --- | --- | --- | --- |
| `crates/moji-kage` | 200x200 KAGE パーサ、`99:` 部品展開、明朝/ゴシック/骨格レンダリング、SVG/ラスタ化 | `KageGlyph`, `parse_kage`, `resolve_glyph`, `render_glyph`, `to_svg`, `rasterize_glyph` | Native / WASM |
| `crates/moji-glyph-io` | TTF/OTF 抽出（`ttf-parser`）、画像二値化・スケルトン・EDT、GlyphWiki ダンプ読込、未定義 GJ 監査 | `TargetGlyph`, `GlyphWikiDataset`, `GjAuditReport`, `audit_missing_gj` | Native / WASM (`native-io` 除く) |
| `crates/moji-kage-ai` | 検索索引（`.mki`）、部品合成・骨格トレース・逆レンダリング座標最適化、Burn 学習・推論 | `GlyphIndex`, `HybridKageDeriver`, `GlyphEncoderNet`, `KageStrokeNet`, `optimize_kage`, `evaluate_kage` | Native / WASM (推論・最適化) |
| `crates/moji-kage-ai-cli` | `moji-kage-ai` CLI（`audit-gj`, `index-glyphwiki`, `train`, `derive`, `eval`, `bench`, `render`, `export-kage`, `serve`）と Axum API サーバー | `build_router`, `ServerState`, `SavedDraftRecord`, `collect_export_bundle` | Native |
| `crates/moji-kage-editor` | ブラウザ上で完結する Pure Rust Web KAGE エディター（SVG 直接編集 + WASM スナップ + AI/GJ 連携） | `App`, `EditorState`, `GlyphCanvas`, `StrokeInspector`, `LeftSidebar`, `AiPanel` | WASM (`wasm32-unknown-unknown`) |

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

- **`export-kage` 検証**: 上記 45 件の GJ 下書きから `--min-status high_confidence` で `exported_count=35` 件（推移的 `99:` 依存解決済み部品 `dependency_count=2` 件、`unresolved_dependencies=[]`）を `gj-kage-dump.txt` + `gj-kage-manifest.json` として書き出しました。

## Pure Rust Web 版 KAGE エディター (`moji-kage-editor`)

[Leptos](https://leptos.dev/) (`0.8.23` / CSR) で構築し、`trunk build --release --public-url ./ --dist ../../site/public/kage-editor` で Pure Rust WASM バンドルを生成します。

- **SVG 直接編集**: `200x200` 座標系での画・部品のドラッグ移動、制御点ハンドル編集、グリッドスナップ、Undo / Redo、新規ストローク追加（直線/曲線/折れ/複曲線/縦払）、部品展開 (`Expand to Strokes`)、明朝・ゴシック・骨格の即時切替。
- **ブラウザ内 WASM 支援**: ローカル画像（PNG/JPEG/WebP）および TTF/OTF フォントのクライアント側読込、背景オーバーレイと差分ヒートマップ（`compute_diff_rgba`）、リアルタイム IoU / Chamfer 表示、`WASM スナップ`、スタンドアロン状態でも複数候補（`derive_skeleton_candidates`）を生成するオフライン導出、および推移的 `99:` 依存部品ごと GlyphWiki 形式で保存する **`KAGE+依存出力`**。
- **Axum サーバー連携 (`moji-kage-ai serve`)**: 未定義 GJ キュー（2,709 件）の検索・参照字形読込、GlyphWiki 部品検索、`AI 自動導出` (`POST /api/derive`)、レビュー判定付き下書き保存 (`POST /api/drafts/{id}`)、および承認済み下書き＋依存部品のエクスポート API (`GET /api/export`) を提供します。

## 実行手順

```bash
# 1. 原資料の取得・GJコード抽出
python3 scripts/fetch_sources.py --dest ~/.cache/moji-originals
python3 scripts/extract_gj_codes.py --originals ~/.cache/moji-originals --out ~/.cache/moji-originals/gj-codes.csv

# 2. CLI のリリースビルド（GPU 利用時は crates/moji-kage-ai の feature を有効化）
cargo build --release -p moji-kage-ai-cli

# 3. 未定義 GJ の監査・学習・55k索引化・導出・定量的ベンチマーク比較・閉ループ出力
./target/release/moji-kage-ai audit-gj --originals ~/.cache/moji-originals --out-dir ~/.cache/moji-work
./target/release/moji-kage-ai train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --model encoder --out ~/.cache/moji-work/encoder.bpk --epochs 6 --batch-size 16 --max-samples 1200 --device flex
./target/release/moji-kage-ai train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --model stroke --out ~/.cache/moji-work/stroke.bpk --epochs 6 --batch-size 16 --max-samples 614 --device flex
./target/release/moji-kage-ai index-glyphwiki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --encoder-model ~/.cache/moji-work/encoder.bpk --out ~/.cache/moji-work/glyphwiki.mki --max-entries 55000
./target/release/moji-kage-ai derive --index ~/.cache/moji-work/glyphwiki.mki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --encoder-model ~/.cache/moji-work/encoder.bpk --stroke-model ~/.cache/moji-work/stroke.bpk --missing-gj ~/.cache/moji-work/missing-gj.jsonl --acgjm ~/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip --offset 0 --limit 30 --out ~/.cache/moji-work/gj-drafts.jsonl --html ~/.cache/moji-work/report.html
./target/release/moji-kage-ai export-kage --drafts ~/.cache/moji-work/gj-drafts.jsonl --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --min-status high_confidence --out-dir ~/.cache/moji-work/gj-export
# 人手レビュー・承認済み下書きを閉ループで再学習・索引へ還流する場合:
./target/release/moji-kage-ai train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --approved-drafts ~/.cache/moji-work/gj-drafts.jsonl --model stroke --out ~/.cache/moji-work/stroke-v2.bpk --epochs 6 --batch-size 16 --max-samples 614 --device flex
./target/release/moji-kage-ai index-glyphwiki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --approved-drafts ~/.cache/moji-work/gj-drafts.jsonl --encoder-model ~/.cache/moji-work/encoder.bpk --out ~/.cache/moji-work/glyphwiki.mki --max-entries 55000
./target/release/moji-kage-ai bench --index ~/.cache/moji-work/glyphwiki.mki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --missing-gj ~/.cache/moji-work/missing-gj.jsonl --acgjm ~/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip --encoder-model ~/.cache/moji-work/encoder.bpk --stroke-model ~/.cache/moji-work/stroke.bpk --out ~/.cache/moji-work/bench-phase3.json --compare ~/.cache/moji-work/bench-phase2.json

# 4. Web エディターの WASM ビルドとサーバー起動
(cd crates/moji-kage-editor && trunk build --release --public-url ./ --dist ../../site/public/kage-editor)
./target/release/moji-kage-ai serve \
  --dist site/public/kage-editor \
  --originals ~/.cache/moji-originals \
  --index ~/.cache/moji-work/glyphwiki.mki \
  --drafts ~/.cache/moji-work/gj-drafts.jsonl \
  --encoder-model ~/.cache/moji-work/encoder.bpk \
  --stroke-model ~/.cache/moji-work/stroke.bpk \
  --port 8787
```

## 公開サイト統合 (`https://moji.sorane.dev/kage-editor/`)

[`.github/workflows/deploy-site.yml`](../.github/workflows/deploy-site.yml) により、`main` への反映時に `crates/moji-kage-editor` を `site/public/kage-editor/` へビルドしたうえで Cloudflare Worker `moji`（[`site/wrangler.jsonc`](../site/wrangler.jsonc)）およびキャッシュ・MIME ヘッダー設定（[`site/public/_headers`](../site/public/_headers)）とともに `https://moji.sorane.dev/` へデプロイします。

- 公開パス:
  - `https://moji.sorane.dev/kage-editor/` — Web 版 KAGE エディター（スタンドアロン WASM モード）
  - `https://moji.sorane.dev/kage-editor/report.html` — 静的視覚精度レポート（[`crates/moji-kage-editor/public/report.html`](../crates/moji-kage-editor/public/report.html)）
- 公開サイト上ではサーバー API 無しの **スタンドアロン WASM モード** で起動し、ローカル画像・TTF/OTF フォント読込、自由作字、複数候補対応オフライン WASM 導出、`WASM スナップ`、SVG 書き出し・`KAGE+依存出力`・KAGE コピーがブラウザ完結で動作します（未定義 GJ キューやサーバー側 `Burn` AI 導出・一括承認エクスポートを使う場合はローカルで `moji-kage-ai serve` を起動してください）。
- PR や push の検証は [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) が全クレートの `cargo test` と WASM ビルドを自動チェックします。

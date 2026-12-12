# Pure Rust KAGE AI エンジンと Web エディター

このドキュメントでは、`moji` における **MIT ライセンス・クリーンルーム実装の Pure Rust KAGE エンジン**、**Pure Rust AI KAGE 導出エンジン**（[Burn](https://burn.dev/) + 構造解析のハイブリッド構成）、および **Leptos WASM 製の Web 版 KAGE エディター** の設計と検証結果をまとめています。

> **クリーンルーム設計方針**
> `crates/moji-kage` および `crates/moji-kage-editor` はすべて MIT ライセンスとしてゼロから設計・実装しており、GPL-3.0 ライセンスの `kurgm/kage-engine` / `kurgm/kage-editor` のソースコードは参照・流用していません。

## ワークスペース構成

5 つの Rust クレートで構成し、コアエンジン・文字 I/O・構造最適化部分はネイティブ（CLI/サーバー）と `wasm32-unknown-unknown`（ブラウザ WASM）の双方で共通利用します。

```mermaid
flowchart LR
    K["moji-kage (MIT Pure Rust KAGE)"] --> IO["moji-glyph-io (TTF/PNG/GlyphWiki/GJ)"]
    K --> AI["moji-kage-ai (Hybrid + Burn 0.22.1)"]
    IO --> AI
    K --> ED["moji-kage-editor (Leptos 0.8.23 WASM)"]
    IO --> ED
    AI --> ED
    K --> CLI["moji-kage-cli (CLI + Axum 0.8.9)"]
    IO --> CLI
    AI --> CLI
```

| クレート | 主な責務 | 主な型・関数 | ターゲット |
| --- | --- | --- | --- |
| `crates/moji-kage` | 200x200 KAGE パーサ、`99:` 部品展開、明朝/ゴシック/骨格レンダリング、SVG/ラスタ化 | `KageGlyph`, `parse_kage`, `resolve_glyph`, `render_glyph`, `to_svg`, `rasterize_glyph` | Native / WASM |
| `crates/moji-glyph-io` | TTF/OTF 抽出（`ttf-parser`）、画像二値化・スケルトン・EDT、GlyphWiki ダンプ読込、未定義 GJ 監査 | `TargetGlyph`, `GlyphWikiDataset`, `GjAuditReport`, `audit_missing_gj` | Native / WASM (`native-io` 除く) |
| `crates/moji-kage-ai` | 検索索引（`.mki`）、部品合成・骨格トレース・逆レンダリング座標最適化、Burn 学習・推論 | `GlyphIndex`, `HybridKageDeriver`, `GlyphEncoderNet`, `KageStrokeNet`, `optimize_kage`, `evaluate_kage` | Native / WASM (推論・最適化) |
| `crates/moji-kage-cli` | `moji-kage` CLI（`audit-gj`, `index-glyphwiki`, `train`, `derive`, `eval`, `render`, `serve`）と Axum API サーバー | `build_router`, `ServerState`, `SavedDraftRecord` | Native |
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

- **`GlyphEncoderNet`**（学習済み重み例 `encoder.bpk` 572 KB）: 64x64 2値マスクから 64 次元の視覚埋め込みベクトルを出力し、近似部品・近似グリフ検索に利用します。
- **`KageStrokeNet`**（学習済み重み例 `stroke.bpk` 2.6 MB）: グリフ画像表現と候補画特徴を入力に、筆画パラメータ補正量を予測します。
- **バックエンド選択**: 標準では `burn` の `flex`（Pure Rust CPU + SIMD）で動作し、外部 C++/Python 依存を持ちません。GPU を使う場合は `crates/moji-kage-ai` の Feature Flag（`wgpu` / `cuda` / `metal`）を有効化してビルドできます。

### 実測ベンチマーク

以下は本リポジトリで実際にコマンドを実行して得た計測結果です（モデル重み・索引 `.mki`・作業 JSONL はリポジトリ外の `.cache/moji-work/` に出力し、Git には含めていません）。

1. **Burn 学習（`--device flex --epochs 3 --batch-size 8 --max-samples 160`）**
   - `GlyphEncoderNet` epoch loss: `[1.8750341, 1.3139106, 0.85838]`
   - `KageStrokeNet` epoch loss: `[6.039825, 5.166683, 4.6197796]`

2. **実データ導出・ホールドアウト評価**

| 評価セット | 件数 | Mean IoU | Mean Chamfer (KAGE単位) | トリアージ内訳 |
| --- | --- | --- | --- | --- |
| 未定義 GJ 先頭バッチ (`GJ000557`..`GJ000596`) | `30` | `0.777365` | `0.380185` | `high_confidence=12`, `needs_review=18`, `abstain=0` |
| 未定義 GJ 漢字バッチ (`--offset 800 --limit 15`, `GJ006438`..`GJ006457`) | `15` | `0.820124` | `0.232960` | `high_confidence=9`, `needs_review=6`, `abstain=0` |
| 崩し字画像 (`sample-kuzushiji.png --script kuzushiji`) | `1` | `0.796905` | `0.246923` | 単一サンプル検証 |
| ホールドアウト評価: 漢字 (`kanji`) | `8` | `0.982366` | `0.027502` | `high_confidence=8`, `mean_max_missing_blob=0.75` |
| ホールドアウト評価: かな・変体仮名 (`kana`) | `6` | `0.896229` | `0.166394` | `high_confidence=3`, `mean_max_missing_blob=16.0` |
| ホールドアウト評価: 崩し字 (`kuzushiji`) | `8` | `0.895592` | `0.094890` | `high_confidence=8`, `mean_max_missing_blob=5.875` |

## Pure Rust Web 版 KAGE エディター (`moji-kage-editor`)

[Leptos](https://leptos.dev/) (`0.8.23` / CSR) で構築し、`trunk build --release` で Pure Rust WASM バンドル（合計約 `3.5 MB`、`.wasm` 本体約 `3.4 MB`）を生成します。

- **SVG 直接編集**: `200x200` 座標系での画・部品のドラッグ移動、制御点ハンドル編集、グリッドスナップ、Undo / Redo、新規ストローク追加（直線/曲線/折れ/複曲線/縦払）、部品展開 (`Expand to Strokes`)、明朝・ゴシック・骨格の即時切替。
- **ブラウザ内 WASM 支援**: ローカル画像（PNG/JPEG/WebP）および TTF/OTF フォントのクライアント側読込、背景オーバーレイと差分ヒートマップ（`compute_diff_rgba`）、リアルタイム IoU / Chamfer 表示、および **`WASM スナップ`** による逆レンダリング座標最適化。
- **Axum サーバー連携 (`moji-kage serve`)**: 未定義 GJ キュー（2,709 件）の検索・参照字形読込、GlyphWiki 部品検索、`AI 自動導出` (`POST /api/derive`)、レビュー判定付き下書き保存 (`POST /api/drafts/{id}`) を提供します。

## 実行手順

```bash
# 1. 原資料の取得・GJコード抽出
python3 scripts/fetch_sources.py --dest ~/.cache/moji-originals
python3 scripts/extract_gj_codes.py --originals ~/.cache/moji-originals --out ~/.cache/moji-originals/gj-codes.csv

# 2. CLI のリリースビルド（GPU 利用時は crates/moji-kage-ai の feature を有効化）
cargo build --release -p moji-kage-cli

# 3. 未定義 GJ の監査・索引化・学習・導出・評価
./target/release/moji-kage audit-gj --originals ~/.cache/moji-originals --out-dir ~/.cache/moji-work
./target/release/moji-kage index-glyphwiki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --out ~/.cache/moji-work/glyphwiki.mki --max-entries 30000
./target/release/moji-kage train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --model encoder --out ~/.cache/moji-work/encoder.bpk --epochs 3 --batch-size 8 --max-samples 160 --device flex
./target/release/moji-kage train --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --model stroke --out ~/.cache/moji-work/stroke.bpk --epochs 3 --batch-size 8 --max-samples 160 --device flex
./target/release/moji-kage derive --index ~/.cache/moji-work/glyphwiki.mki --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --encoder-model ~/.cache/moji-work/encoder.bpk --stroke-model ~/.cache/moji-work/stroke.bpk --missing-gj ~/.cache/moji-work/missing-gj.jsonl --acgjm ~/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip --offset 0 --limit 30 --out ~/.cache/moji-work/gj-drafts.jsonl --html ~/.cache/moji-work/report.html
./target/release/moji-kage eval --dump ~/.cache/moji-originals/glyphwiki/dump.tar.gz --index ~/.cache/moji-work/glyphwiki.mki --encoder-model ~/.cache/moji-work/encoder.bpk --stroke-model ~/.cache/moji-work/stroke.bpk --samples 24

# 4. Web エディターの WASM ビルドとサーバー起動
(cd crates/moji-kage-editor && trunk build --release --public-url ./)
./target/release/moji-kage serve \
  --dist crates/moji-kage-editor/dist \
  --originals ~/.cache/moji-originals \
  --index ~/.cache/moji-work/glyphwiki.mki \
  --drafts ~/.cache/moji-work/gj-drafts.jsonl \
  --encoder-model ~/.cache/moji-work/encoder.bpk \
  --stroke-model ~/.cache/moji-work/stroke.bpk \
  --port 8787
```

## CI と Cloudflare Pages (`moji.sorane.dev`) デプロイ

[`wrangler.toml`](../wrangler.toml)、[`crates/moji-kage-editor/public/_headers`](../crates/moji-kage-editor/public/_headers)（`.wasm` MIME とキャッシュ制御）、[`scripts/build-cloudflare-pages.sh`](../scripts/build-cloudflare-pages.sh)、および [`.github/workflows/ci-cloudflare-pages.yml`](../.github/workflows/ci-cloudflare-pages.yml) により、`moji.sorane.dev` 向けの Cloudflare Pages デプロイを構成しています。

### 方法 A（推奨）: GitHub Actions 経由の Direct Upload デプロイ

1. リポジトリの **Settings → Secrets and variables → Actions** に以下を設定します。
   - Secrets:
     - `CLOUDFLARE_API_TOKEN`（**Cloudflare Pages: Edit** 権限付きの API トークン）
     - `CLOUDFLARE_ACCOUNT_ID`（Cloudflare アカウント ID）
   - Variable（任意・プロジェクト名を変える場合）:
     - `CLOUDFLARE_PAGES_PROJECT`（未設定時の既定値は `moji`）
2. PR 作成時はワークスペース全テスト・WASM 検証後に Cloudflare Pages の Preview URL へデプロイされ、`main` マージ時は本番ブランチへ公開されます（シークレット未設定の間はデプロイステップのみ安全にスキップされ、CI 自体は緑のまま通ります）。
3. Cloudflare Dashboard の対象 Pages プロジェクト **Custom domains** に `moji.sorane.dev` を紐付けます（既存の `moji.sorane.dev` コンテンツ・`gjs` ルートと併用する場合は事前に Preview URL やサブパス構成を確認したうえで切り替えてください）。

### 方法 B: Cloudflare Pages Git 連携による直接ビルド

- **Build command**: `bash scripts/build-cloudflare-pages.sh`
- **Build output directory**: `crates/moji-kage-editor/dist`

### スタンドアロン WASM モードとローカルサーバー併用

Cloudflare Pages 上の静的配信時はサーバー API 無しの **スタンドアロン WASM モード** で起動し、ローカル画像・TTF/OTF フォント読込、自由作字、`WASM スナップ`、SVG 書き出し・KAGE コピーおよび静的精度レポート（`./report.html`）がブラウザ完結で動作します。未定義 GJ キューやサーバー側 `Burn` AI 導出を使う場合はローカルで `moji-kage serve` を起動してください。

# ISO/IEC 14496-22:2026（OFF 第5版 / Beyond 64K）と KAGE × `VARC` 実験

2026年7月に発行された **ISO/IEC 14496-22:2026（Open Font Format 第5版）** へのエコシステム対応状況、文選KAGE明朝・文選KAGEゴシック（v0.14.0、全3面 SIL OFL 1.1）の単一フォント化（**Track A**）、および KAGE の部品構造と `VARC`（Variable Components）を組み合わせた高圧縮プロトタイプ（**Track B**）の実測結果をまとめます。

---

## 1. Track A: 文選KAGE明朝・ゴシックの OFF 第5版単一可変 TTF

### ビルド・QA・パッケージング手順

Python 3.12 + `fonttools==4.69.1`（および QA に `uharfbuzz==0.57.0` / HarfBuzz 15.0+ / FreeType 2.15.0+ / Fontconfig 2.19+ / `moji-kage`）を使用します。

```sh
# 1. 3 面可変 OTC -> 単一 OFF5 可変 TTF（クロス面重複排除あり）
python scripts/glyph_lab/bunsen_off5_merge.py \
  BunsenKAGEMincho-VF.otc work/off5/BunsenKAGEMincho-OFF5-VF.ttf \
  --dedup-cross-face \
  --gid-map-out work/off5/mincho-gid-map.json \
  --json-out work/off5/mincho-build.json \
  --force

# 2. 全符号・IVS・jp90・vert・コンポジット wght 伝播・降格・Rust verify-font QA
python scripts/glyph_lab/check_off5.py \
  BunsenKAGEMincho-VF.otc work/off5/BunsenKAGEMincho-OFF5-VF.ttf \
  --gid-map work/off5/mincho-gid-map.json \
  --report-json work/off5/mincho-verification.json

# 3. 配布 ZIP 組み立て
python scripts/glyph_lab/package_off5.py \
  BunsenKAGEMincho-v0.14.0.zip work/off5/BunsenKAGEMincho-OFF5-VF.ttf \
  --gid-map work/off5/mincho-gid-map.json \
  --qa-json work/off5/mincho-verification.json \
  --out-zip work/dist/BunsenKAGEMincho-OFF5-v0.14.0.zip
```

> [!NOTE]
> 文選明朝（Duo）は MJ 面（IPAフォントライセンスv1.0）と GJ 面（SIL OFL 1.1）が混在するため、`bunsen_off5_merge.py` は既定で統合を拒否します（個人手元検証のみ `--allow-mixed-license-local-only`）。一般配布可能な OFF 第5版単一フォントの対象は、全 3 面が SIL OFL 1.1 の文選KAGE明朝・文選KAGEゴシックです。

### 実験リリース（Pre-release）

- タグ: [`bunsen-kage-off5-v0.14.0-preview.1`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.1)（Pre-release、安定版 `Latest` は未変更）
- 配布物:
  - `BunsenKAGEMincho-OFF5-v0.14.0.zip`（124,691,352 B）
  - `BunsenKAGEGothic-OFF5-v0.14.0.zip`（118,907,110 B）
  - `SHA256SUMS.txt`（200 B）

### 容量と構成（126,094 グリフ）

| 書体・構成 | 総バイト数 | 元 3 面 OTC 比 | `GVAR` | `GLYF` | `GVAR + GLYF` |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 文選KAGE明朝（元 OTC） | 123,916,460 B | — | — | — | — |
| 文選KAGE明朝 OFF5（単純統合） | 124,148,548 B | +232,088 B (+0.19%) | 67,309,743 B | 55,145,182 B | 98.64% |
| **文選KAGE明朝 OFF5（dedup）** | **123,165,524 B** | **−750,936 B (−0.72 MiB)** | 66,761,125 B | 54,710,776 B | 98.62% |
| 文選KAGEゴシック（元 OTC） | 118,311,616 B | — | — | — | — |
| 文選KAGEゴシック OFF5（単純統合） | 118,542,376 B | +230,760 B (+0.19%) | 66,696,029 B | 50,050,745 B | 98.49% |
| **文選KAGEゴシック OFF5（dedup）** | **117,352,584 B** | **−959,032 B (−0.91 MiB)** | 66,002,707 B | 49,554,279 B | 98.47% |

- **QA 実績（`check_off5.py`、`wght ∈ {300, 400, 500, 700}`）**:
  - 明朝: HarfBuzz 15 シェーピング **624,912 件 / 不一致 0**、`dedup` 1,219 件 + 層化サンプル（HB `draw_glyph` **7,268 件**・FreeType 2.15.0 **7,268 件**）すべて不一致 0、降格サブセット 44 グリフ（30,180 B）、`moji-kage verify-font` 合格。
  - ゴシック: HarfBuzz 15 シェーピング **624,912 件 / 不一致 0**、`dedup` 1,292 件（GJ 155 + EX 1,137）+ 層化サンプル（HB `draw_glyph` **7,556 件**・FreeType 2.15.0 **7,556 件**）すべて不一致 0、降格サブセット 41 グリフ（25,528 B）、`moji-kage verify-font` 合格。

- `MAXP.numGlyphs=126,094`、`cmap` Format 12（125,235 符号）+ Format 15（UVS 30,644 件: MJ 30,358 + EX 286）、`GSUB v0x10002`（`jp90`, `vert`）、`GPOS v0x10002`（`chws`, `halt`, `kern`, `palt`, `vchw`, `vhal`, `vpal` 計 11 lookups）。
- 残余テーブル（`cmap`, `LOCA`, `HMTX`, `VMTX`, `GPOS`, `GSUB` 等）は全体の約 1.5% のみ。

### 処理系・プラットフォーム対応マトリクス（2026年末時点）

| 処理系 / プラットフォーム | 状態 | 備考 |
| :--- | :---: | :--- |
| **HarfBuzz 15.0+** (`hb-shape` / `hb-view` / `hb-subset`) | **対応** | 24-bit GID・`cmap` 15・`jp90`/`vert`・`wght`・`libharfbuzz-raster`/`vector`/`gpu` 動作。 |
| **FreeType 2.15.0+** | **対応** | 大文字テーブル群・`VARC`・混在曲線 `GLYF` 動作。 |
| **fontTools 4.69.0+** | **対応** | `ttLib.beyond64k` による相互変換・`subset`・`merge` 対応。 |
| **Fontations** (`read-fonts 0.47+` / `skrifa 0.50+`) | **読み取り対応** | `moji-kage verify-font` も `selected_*()` API・24-bit `GSUB`/`GPOS`・`VARC` 検証に対応済み（`write-fonts 0.56` は書き出し未対応）。 |
| **Fontconfig 2.19+** / **Pango 1.59+ + Cairo 1.18.6+** | **条件付き対応** | `PANGOCAIRO_BACKEND=fc` で PNG・ベクタ PDF（`/CIDFontType0C` 16-bit サブセット + `/ToUnicode`）ともトーフ 0 個。macOS 既定の CoreText バックエンドでは非対応。 |
| **Windows (DirectWrite / GDI)**・**macOS/iOS (CoreText)**・**Skia** | **非対応** | 16-bit GID 制約により直接読み込み不可。 |
| **ブラウザ (`@font-face` / OTS 9.3 / WOFF2)** | **非対応** | 一般配布には従来の 3 面 `.otc` を併用すること。 |

### 既存環境向け 16-bit 降格レシピ

OFF 第5版単一フォントをマスター正本として保持し、文書や Web ページ単位でサブセット化してから `beyond64k lower` を通すと、**macOS CoreText / Windows / ブラウザ / WOFF2 対応の 16-bit OpenType 1.x** へ無損失降格できます。

```sh
hb-subset BunsenKAGEMincho-OFF5-VF.ttf --text-file=doc.txt --layout-features='*' -o sub.ttf
python -m fontTools.ttLib.beyond64k lower sub.ttf -o sub-ot1.ttf
```

---

## 2. Track B: KAGE 部品 × `VARC` / 3 次 `GLYF` 高圧縮の検証

### 2.1 全 126,094 字形の GlyphWiki `99:` 部品カバレッジと容量内訳

GlyphWiki 最新ダンプ（`dump_newest_only.txt`, 2,105,516 エントリ）と文選KAGE明朝 v0.14.0 OFF5（`sources.tsv` + `GLYF` 54,710,776 B + `GVAR` 66,256,718 B = **120.97 MB**、残余テーブル 2.20 MB）を突き合わせた実測です。

| 面・分類 | 字形数 | `GLYF` | `GVAR` | 平均 B/字形 |
| :--- | ---: | ---: | ---: | ---: |
| MJ `pure_99_std`（標準 `99:0:0` のみ） | 56,392 | 25.41 MB | 30.74 MB | 995.8 B |
| EX `pure_99_std`（標準 `99:0:0` のみ） | 40,278 | 17.89 MB | 21.57 MB | 979.8 B |
| **小計: `pure_99_std`** | **96,670 (76.7%)** | **43.30 MB** | **52.31 MB** | **95.61 MB (79.0%)** |
| MJ+EX `pure_99_affine`（変形 `99:` 含む） | 5,414 | 2.45 MB | 2.97 MB | 1,000.7 B |
| MJ+EX `mixed_99`（部品＋直書き混在） | 6,154 | 2.44 MB | 2.95 MB | 877.9 B |
| MJ+EX `raw_strokes`（直書きのみ） | 2,911 | 0.63 MB | 0.77 MB | 483.7 B |
| GJ `acgjm` + EX `Noto`（非 KAGE 外部） | 14,252 | 5.62 MB | 6.94 MB | 880.8 B |
| 未マッチ KAGE / 特殊 | 494 | 0.17 MB | 0.21 MB | — |

- トップレベル `99:0:0` 参照 216,992 件（ユニーク 27,491 部品）のうち、2 回以上再利用される **12,746 部品が 93.2%（202,247 件）** をカバーします（上位 5,000 部品でも 83.2%）。
- すなわち全容量の **79.0%（95.61 MB）** が `pure_99_std` に集中しており、**Tier 2（`VARC`）** の実戦的効果は極めて大きくなります。

### 2.2 `moji-kage-engine` 多軸部品同期の実装（54.5% → 100.0%）

- `analyze_strokes_with_topology_and_thin_override`（[analyze.rs](../crates/moji-kage-engine/src/analyze.rs)）を追加し、部品単体でも親字由来の `global_thin` を再現可能にしました。
- `resample_ribbon_samples` / `build_ribbon_synced_resampled`（[ribbon.rs](../crates/moji-kage-engine/src/ribbon.rs)）で弧長リサンプリングとキャップ種別整合を行い、`MinchoMasterRenderer::render_variant_masters`（[variable.rs](../crates/moji-kage-engine/src/variable.rs)）で箱サイズ・ウェイト・密度の全マスターを同時同期しました（従来の `render_masters` はビット完全維持）。
- 部品側の `sparse_boost` を `0.0` に固定し、隠し軸 `DENS`（0..1、`global_thin` 1.0 → `density_min_scale`）および `wght × DENS` / `CWDT × CHGT` 双線形コーナー差分を追加しました（[varc_kage_export.rs](../crates/moji-kage-cli/examples/varc_kage_export.rs), [bunsen_varc_proto.py](../scripts/glyph_lab/bunsen_varc_proto.py)）。
- 同期率の改善結果:
  - **DS1**（`gj-catalog.json` 856 字）: `48/88 (54.5%)` → **`88/88 (100.0%)`, `part_fallbacks=0`**
  - **DS2**（純部品合成 400 字、24 部品）: **`24/24 (100.0%)`, `part_fallbacks=0`**
  - **DS3**（GlyphWiki 実 BMP `pure_99_std` 1,000 字、181 共有部品）: **`181/181 (100.0%)`, `part_fallbacks=0`**

### 2.3 実測ベンチマーク（DS1 / DS2 / DS3 — FreeType 2.15.0 / HarfBuzz 15.2 / `skrifa 0.50`）

#### DS1（`gj-catalog` 856 実字形、部品＋直書き混在）

| 構成 | 総バイト数 | 対 Flat 比 | 24px IoU | 128px IoU (300/400/700) | p05 / min | FT 速度 |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: |
| Flat（2 次 `glyf`） | 2,792,996 B | — | — | — | — | 1.00× |
| `VARC` `CWDT`/`CHGT` | 2,587,256 B | −7.4% | — | 0.93460 (0.950 / 0.939 / 0.915) | 0.849 / 0.632 | 1.65× |
| `VARC` `+ DENS` | 2,604,596 B | −6.7% | — | 0.95796 (0.970 / 0.967 / 0.937) | 0.892 / 0.630 | 1.63× |
| `VARC` `+ DENS + wght×DENS` | 2,619,360 B | −6.2% | — | 0.96278 (0.970 / 0.967 / 0.951) | 0.916 / 0.630 | 1.62× |
| **`VARC` `+ Corners (14m)`** | **2,664,848 B** | **−4.6%** | **0.96461** | **0.96342 (0.972 / 0.968 / 0.951)** | **0.917 / 0.631** | **1.63×** |

#### DS2（純部品合成 400 字、24 共有部品）

| 構成 | 総バイト数 | 対 Flat 比 | 24px IoU | 128px IoU (300/400/700) | p05 / min | FT 速度 |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: |
| Flat（2 次 `glyf`） | 495,560 B | — | — | — | — | 1.00× |
| `VARC` 単純アフィン対照 | 34,048 B | −93.1% | — | 0.73007 (0.722 / 0.729 / 0.738) | 0.637 / 0.565 | 1.88× |
| `VARC` `CWDT`/`CHGT` | 60,972 B | −87.7% | — | 0.90574 (0.900 / 0.914 / 0.904) | 0.818 / 0.774 | 1.86× |
| `VARC` `+ DENS + wght×DENS` | 72,204 B | −85.4% | — | 0.93198 (0.923 / 0.937 / 0.937) | 0.872 / 0.827 | 1.86× |
| **`VARC` `+ Corners` (OFF5)** | **92,480 B** | **−81.3%** | **0.93485** | **0.93263 (0.924 / 0.939 / 0.936)** | **0.871 / 0.834** | **1.90×** |

#### DS3（GlyphWiki 実 BMP `pure_99_std` 1,000 字、OFF5、181 共有部品 + 112 単独部品）

| 構成 | 総バイト数 | 対 Flat 比 | `GLYF` / `GVAR` / `VARC` | 24px IoU | 128px IoU (300/400/700) | p05 / min | FT 速度 |
| :--- | ---: | ---: | ---: | ---: | :--- | ---: | ---: |
| Flat Quad（OFF5 基準） | 1,748,184 B | — | 796K / 936K / 0 | — | — | — | 1.00× |
| **Tier 1: Flat Cubic `GLYF`** | **1,441,056 B** | **−17.6%** | **659K / 765K / 0** | **0.99104** | **0.99733 (0.997 / 0.997 / 0.998)** | **0.994 / 0.988** | **0.91〜0.97×** |
| `VARC` `CWDT`/`CHGT` (Q) | 469,100 B | −73.2% | 130K / 301K / 21K | — | 0.87234 (0.887 / 0.884 / 0.846) | 0.787 / 0.703 | 1.79× |
| `VARC` `+ DENS` (Q) | 518,608 B | −70.3% | 130K / 346K / 25K | — | 0.92708 (0.938 / 0.950 / 0.893) | 0.856 / 0.756 | 1.79× |
| `VARC` `+ DENS+int` (Q) | 560,764 B | −67.9% | 130K / 388K / 25K | — | 0.93752 (0.938 / 0.950 / 0.925) | 0.887 / 0.794 | 1.77× |
| `VARC` `+ Corners` (Q) | 648,864 B | −62.9% | 130K / 476K / 25K | 0.93952 | 0.93898 (0.942 / 0.951 / 0.925) | 0.886 / 0.804 | 1.80× |
| **Tier 1+2: `VARC` `+ DENS+int` (Cubic)** | **466,732 B** | **−73.3%** | **108K / 316K / 25K** | — | **0.93754 (0.938 / 0.950 / 0.925)** | **0.888 / 0.796** | **1.71×** |
| **Tier 1+2: `VARC` `+ Corners` (Cubic)** | **536,612 B** | **−69.3%** | **108K / 386K / 25K** | **0.93817** | **0.93896 (0.941 / 0.950 / 0.925)** | **0.886 / 0.806** | **1.73〜1.80×** |

### 2.4 3 次 `GLYF`（`flagCubic = 0x80`）の処理系互換性

- **`fontTools 4.69.1`**: `GLYF` 大文字テーブル（`beyond64k.upper_tables`）適用時は `flagCubic = 0x80` の 3 次・2 次混在アウトラインと `GVAR` をそのままコンパイル可能（従来の `glyf` 小文字テーブルはエラーで拒否される）。
- **FreeType 2.15.0**: ラスタライズ完全動作。DS3 Flat 1,000 字で **24px IoU 0.99104 / 128px IoU 0.99733**、描画速度も **0.91〜0.97×（2 次曲線より高速）**。
- **HarfBuzz 15.2**: `hb-view` による `wght=400/700` PNG 描画とも破綻なし（最悪 5 字形 `燚靴鎺翈翗` を含めて目視差ほぼゼロ）。
- **Fontations（`moji-kage verify-font` / `skrifa 0.50`）**: `ds3-flat-cubic-off5-vf.ttf`（`cubics=46,422, quads=5,090`）・`ds3-varc-dens-cubic-off5-vf.ttf`（`cubics=59,522, quads=5,890, varc=true`）とも **`outline_draw_errors=0, hinted_draw_errors=0, non_finite_coords=0`**。

### 2.5 文選KAGE明朝 OFF5 全 126,094 字形の容量見込み

2.1 の実測バイト内訳に 2.3 の実測圧縮率を適用した推計です（非アウトラインテーブル 2.20 MB 込み）。

| 構成 | 推定総容量 | 対 2 次基準比 | 特徴 |
| :--- | ---: | ---: | :--- |
| 現行 OFF5（2 次 `GLYF`） | **123.17 MB** | 100.0% | 公開済み実験版（`bunsen-kage-off5-v0.14.0-preview.1`） |
| **Tier 1: 3 次 `GLYF` のみ** | **~101.7 MB** | **−17.4%** | **画質劣化ゼロ（IoU 0.997）・高速化（0.91〜0.97×）** |
| **Tier 2: 2 次 `GLYF` + `VARC`**（`pure_99_std`） | **~68.8 MB** | **−44.1%** | 12,746 共有部品 + 14,745 単独部品（IoU ~0.94–0.96） |
| **Tier 1+2: 3 次 `GLYF` + `VARC` ハイブリッド** | **~57.3 MB** | **−53.5%** | 部品圧縮＋非 `99:` 外部字形（12.56 MB）も 3 次化 |
| 理論上限（`pure_99_affine` + 2 段入れ子分解 ~6k 部品） | **~30.7 MB** | **−75.1%** | 将来検討（2 段 DAG 展開・アフィン部品 `VARC` 化） |

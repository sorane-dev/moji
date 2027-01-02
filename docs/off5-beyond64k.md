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

- **`bunsen-kage-off5-v0.14.0-preview.3`**（NativePanCJK Step 3: 部分 `VARC` + 1 軸残差 + Plane-16 PUP + 狭小軸畳み込み、OTC テンプレート不使用・100% 純 KAGE）: [`bunsen-kage-off5-v0.14.0-preview.3`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.3)（Pre-release、安定版 `Latest` は未変更）
  - `BunsenKAGEMincho-OFF5-Native-v0.14.0.zip`（32,545,492 B、`sha256: 17e50fdfa5ef7b1cc02f243cf556c39714ddd8e4f6681ab9617c015425b85c9c`）
  - `BunsenKAGEGothic-OFF5-Native-v0.14.0.zip`（29,897,961 B、`sha256: ebc9a5ea4d330c6db45411a71968a0d641e437b9e07a10b0feea1d866d337bc9`）
  - `SHA256SUMS.txt`（214 B）
- **`bunsen-kage-off5-v0.14.0-preview.2`**（Hybrid `VARC` + 3 次 `GLYF`）: [`bunsen-kage-off5-v0.14.0-preview.2`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.2)（Pre-release、安定版 `Latest` は未変更）
  - `BunsenKAGEMincho-OFF5-Hybrid-v0.14.0.zip`（41,814,685 B、`sha256: 3cf5bc2f2d9a214ff6f16f29add5c5a82eb05309a951d4688478244b2a7dd24f`）
  - `BunsenKAGEGothic-OFF5-Hybrid-v0.14.0.zip`（59,414,812 B、`sha256: f3d0dbb6916af205826eb0d7872b88a76b230bd84fed1320c4c306072c1282eb`）
  - `SHA256SUMS.txt`（214 B）
- **`bunsen-kage-off5-v0.14.0-preview.1`**（平文 2 次 `GLYF` OFF5）: [`bunsen-kage-off5-v0.14.0-preview.1`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.1)（Pre-release、安定版 `Latest` は未変更）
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
# 任意の OFF5 フォント（Plain / Hybrid VARC+cubic / Native）を 1 コマンドで 16-bit OT 1.x + WOFF2 へ降格
python scripts/glyph_lab/bunsen_off5_lower.py \
  BunsenKAGEMincho-OFF5-Hybrid-VF.ttf \
  --text-file doc.txt --wght 400 \
  -o sub-ot1.ttf --woff2 sub-ot1.woff2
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

---

## 3. Track B2 & フルスケール 126,094 字形ハイブリッド実証

### 3.1 `simplify_em_subpaths_synced`・`GVAR` IUP・入れ子 `VARC`（DS3 1,000 字）

`moji-kage-font` の `simplify_em_subpaths_synced` を公開し、`varc_kage_export.rs` の 3 次 `GLYF` 出力と `bunsen_varc_proto.py` の `fontTools.varLib.iup.iup_delta_optimize` に組み込んで実測しました。

| DS3 構成（OFF5、基準 Flat Quad = `1,748,184 B`） | 総バイト数 | 対 Flat 比 | `GLYF` / `GVAR` / `VARC` | 128px IoU (300/400/700) | min | FT 速度 |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: |
| Flat Quad + IUP (`tol=0.5`) | 1,779,940 B | +1.8% | 796K / 967K / 0 | 0.99965 (0.999/1.000/1.000) | 0.998 | 1.04× |
| **Flat Cubic + 簡略化（IUP なし）** | **955,580 B** | **−45.3%** | **447K / 491K / 0** | **0.99428 (0.993/0.994/0.995)** | **0.977** | **0.94×** |
| Flat Cubic + 簡略化 + IUP (`tol=0.5`) | 1,034,824 B | −40.8% | 447K / 571K / 0 | 0.99416 (0.993/0.994/0.995) | 0.976 | 0.94× |
| **Flat Cubic + 簡略化 + IUP (`tol=1.0`)** | **923,856 B** | **−47.2%** | **447K / 460K / 0** | **0.99335 (0.991/0.994/0.995)** | **0.975** | **0.95×** |
| `VARC` `+ DENS+int` + 簡略 3 次 + IUP (`0.5`) | **346,640 B** | **−80.2%** | **73K / 231K / 25K** | 0.93697 (0.937/0.949/0.925) | 0.798 | 1.71× |
| 同上（再帰リーフ展開） | **343,996 B** | **−80.3%** | **71K / 229K / 27K** | 0.93619 (0.937/0.948/0.924) | 0.798 | 1.71× |

- **IUP 最適化の注意点**: `tol=0.5` では大部分の点が動くため点番号テーブルが膨張して `GVAR` が逆に +16% 増える。フルスケール実装では「28% 以上の点が省略できるときだけ IUP を採用（それ以外は dense 保持）」とする選択ルールを導入した。
- **2 段入れ子 `VARC`**: `top -> sub -> leaf (CWDT=0.5)` のスモークテストは **FreeType 2.15.0・HarfBuzz 15.2・`skrifa 0.50`（`moji-kage verify-font`）の 3 処理系すべてで正確に軸伝播**することを確認。
- **既結合 2 次 `GLYF` への事後 `qu2cu` 検証**: 本番 `BunsenKAGEMincho-OFF5-VF.ttf` のブール結合済み 1,000 字形に対して `fontTools.qu2cu.quadratic_to_curves` をかけても `tol=1.0` で `cubics=0`、`tol=2.0` で `cubics=11`（`GLYF +6.5%`）に留まった。3 次 `GLYF` の大幅圧縮は、**2 次細分化前の KAGE 3 次ソースから `simplify_em_subpaths_synced` 経由で直接出力した場合にのみ効く**。

### 3.2 フルスケール 126,094 字形 OFF5 ハイブリッド実測（`UPEM=4096, HHEA.ascent=3605`）

[off5_hybrid.rs](../crates/moji-kage-cli/src/off5_hybrid.rs)（`moji-kage export-off5-hybrid`、`rayon` 並列）と [bunsen_off5_hybrid.py](../scripts/glyph_lab/bunsen_off5_hybrid.py) で、MJ/GJ/EX 全 3 面・`cmap` 12+15（UVS 30,644）・`GSUB`・`GPOS`・`STAT`・`avar`・`HMTX`/`VMTX` を保持した完全な単一 OFF5 可変 TTF を生成・検証しました。

| フォント（`UPEM=4096`、2-tuple `wght` 300/700、`iup_tol=3.0`） | `.ttf` 総容量 | 対基準比 | `.zip` (`-9`) | `GLYF` | `GVAR` | `VARC` | 総グリフ / 部品 / `VARC` 字形 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 基準 `BunsenKAGEMincho-OFF5-VF.ttf`（2 次） | **123.17 MB** | 100.0% | 124.69 MB | 54.71 MB | 66.26 MB | 0 | 126,094 / 0 / 0 |
| **`Hybrid-2w`**（トップレベル `99:`） | **70.70 MB** | **−42.6%** | **45 MB** | 28.69 MB | 37.19 MB | 3.03 MB | 138,346 / 12,252 / 82,556 |
| **`HybridLeaves-2w`**（再帰リーフ展開） | **51.22 MB** | **−58.4%** | **33 MB** | **19.77 MB** | **25.54 MB** | 4.15 MB | 133,864 / **7,770** / **91,911** |

- **Rust `moji-kage verify-font`（`read-fonts 0.47` / `skrifa 0.50`）**:
  - `Hybrid-2w`: 138,346 字形（`cubics=4,330,799, quads=498,535, varc=82,556`）→ **`outline_draw_errors=0, hinted_draw_errors=0, non_finite_coords=0`**
  - `HybridLeaves-2w`: 133,864 字形（`cubics=4,348,869, quads=498,535, varc=91,911`）→ **`outline_draw_errors=0, hinted_draw_errors=0, non_finite_coords=0`**
- **FreeType 2.15.0 成層 1,000 字形（500 MJ + 100 GJ + 400 EX、`wght ∈ {300, 400, 500, 700}`）**:
  - `Hybrid-2w`: 24px mean **`0.88193`**（`400=0.9045`）、128px mean **`0.88068`**（GJ **`1.00000`**, EX `0.88148` / `400=0.9176`, MJ `0.85618` / `400=0.8927`）、速度 2.07×〜2.87×。
  - `HybridLeaves-2w`: 24px mean **`0.87915`**（`400=0.9000`）、128px mean **`0.87806`**（GJ **`1.00000`**, EX `0.87831` / `400=0.9113`, MJ `0.85347` / `400=0.8876`）、速度 2.39×〜2.80×。
- **HarfBuzz 15.2**: 水平シェーピング（`jp90`, IVS, GJ/EX）は基準と**完全一致**。`hb-view`（`wght=300/400/700`）とも破綻なし。（縦書き `VMTX` の `tsb` は `VARC` 字形でも元値を保持するよう `bunsen_off5_hybrid.py` を修正済み。）
- **Pango 1.59 + Cairo 1.18.6 (`PANGOCAIRO_BACKEND=fc`)**: `HybridLeaves-2w` 単体から PNG（24 KB）・ベクタ PDF（8.4 KB）ともトーフ 0 個で正常描画。
- **`hb-subset` + `beyond64k lower`（16-bit OpenType 1.x 降格）**:
  - `hb-subset` 自体は `VARC` + 3 次 `GLYF` のまま 41 KB にサブセット化成功。
  - `beyond64k lower` は `flagCubic`（3 次曲線）を含むためそのままでは拒否されるが、`fontTools` の `getGlyphSet().draw(Cu2QuPen(TTGlyphPen))` で `VARC` 展開＋2 次変換し `VARC`/`GVAR`/`fvar`/`avar`/`STAT` を落としてから `lower_tables()` を通すことで、**21 KB の標準 16-bit OpenType 1.x TTF** へ正常変換・`hb-view` 描画を確認済み。
- **実装上の知見（`fontTools 4.69.1`）**: 9 万件超の `VARC` を含むフォントを `font.save()` すると、`head.compile()` が全 `VARC` グリフの bbox 再計算で `ttGlyphSet` 内の `glyphName in varc.Coverage.glyphs` を反復し `O(N^2)` になる。`TTFont(..., recalcBBoxes=False)` を指定すれば保存が数十分→数秒へ短縮される。
- **未結合出力の注意**: 本番 `BunsenKAGEMincho-OFF5-VF.ttf` はブール結合（輪郭統合）済みのため、単純に全字形を未結合の 3 次輪郭へ置き換えると（`UPEM=2048` での試算でも）`178.19 MB` と逆に膨張する。**ブール結合なしでも 51.22 MB（−58.4%、ZIP 33 MB）へ圧縮できるのは `VARC` 部品再利用の効果**であり、さらに **non-`VARC` 字形へのブール結合適用**と **非結合 `VARC` の 12〜24px 視認性検証**が製品化に向けた次の焦点となる。

### 3.3 P0 + P1 + Finish 品質改善（`HybridLeaves-v2` / `v3` / `v3-nc`）

前節 `HybridLeaves-2w` の診断結果に基づき、以下を実装して再計測しました。

- **P0（対象限定・キー精度・そのまま保持）**:
  - `off5_hybrid.rs`（`moji-kage export-off5-hybrid`）に `--keep-flat-verbatim` を追加し、非 `VARC` 字形はテンプレート（既結合 2 次 `GLYF`）を無変更で保持（`IoU = 1.00000`・外れ値解消）。
  - `VARC` 候補を CJK 統合漢字（`U+3400..=4DBF`, `U+4E00..=9FFF`, `U+F900..=FAFF`, `U+20000..=323AF`）に厳格限定（キリル文字 `gid1627` 等の誤置換を根絶）。
  - `--ivd`（Unicode 2026-08-03 `IVD_Sequences.txt` の `Moji_Joho` 11,392 件 → `jmj-*`）、`--patches`（`data/public-kage-patches.json` 279 件適用 / 0 件スキップ）、`--parts-config` + `--parts-profile bunsen-aesthetic`（47 ルール / 47 カスタム部品）、`--skip-fallback-parts`（フォールバック発生部品 7〜8 件を除外）を導入。
- **P1（多軸白抜き同期・局所 `DENS`・双線形コーナー・Finish）**:
  - `MinchoMasterRenderer::render_variant_masters`（[variable.rs](../crates/moji-kage-engine/src/variable.rs)）に `crate::preserve::enforce_synced`（`#[cfg(feature = "optical-weights")]`）を追加し、非 400 ウェイトマスターの白抜き連結性を同一 `strokes`・同一 `global_thin_override` の 400 マスターと同期。
  - 親字形解析結果の部品スライス `analyzed[start..end]` から部品単位の `DENS`（`(scale_h + scale_v)/2`）を算出。
  - `wght=300 × DENS=1` 双線形コーナー（index 10）と、使用頻度閾値 `--corner-min-uses 15` 以上の部品向け `CWDT × CHGT` 4 隅双線形コーナー（indices 11..14、494 部品）を追加。
  - `render_variant_masters` と `off5_hybrid.rs` に `VariableFinishConfig`（`--finish-book --finish-feet --finish-crossbar`）を接続（`t=10,080, f=2,348, c=4`、追加フォールバック 0）。
- **縦書き `VMTX` 修正**:
  - [bunsen_off5_hybrid.py](../scripts/glyph_lab/bunsen_off5_hybrid.py) で、空 `GLYF` となる `VARC` グリフの `vmtx.tsb` を `orig_tsb + orig_ymax`（例: `384 + 3221 = 3605`）に設定し、HarfBuzz の縦書き原点計算（`vertOriginY = gl.yMax + tsb`）を基準フォントと完全一致させた。

| 構成（`UPEM=4096`、`iup_tol=3.0`、成層 1,000 字形 = 698 `VARC` + 302 保持） | `.ttf` | `.zip` (`-9`) | 部品 / `VARC` 字形 | 128px `ALL` IoU (`300/400/500/700`, `min`) | `VARC-only` IoU | `Verbatim` IoU | HB 横/縦 | `verify-font` | FT 速度 (`ALL`) |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: | :---: | :---: | ---: |
| 基準 `v0.14.0` OFF5（2 次） | 123.17 MB | 124.69 MB | 0 / 0 | 1.00000 | — | 1.00000 | 基準 | 0 err | 1.00× |
| `Hybrid-2w`（トップレベル `99:`） | 70.70 MB | 45 MB | 12,252 / 82,556 | 0.88068 (`0.8820/0.9134/0.8933/0.8341`, `0.2617`) | — | — | 横 PASS | 0 err | 2.07–2.87× |
| `HybridLeaves-2w`（ベースライン） | 51.22 MB | 33 MB | 7,770 / 91,911 | 0.87806 (`0.8796/0.9083/0.8904/0.8338`, `0.2617`) | — | — | 横 PASS | 0 err | 2.39–2.80× |
| `HybridLeaves-v2`（P0 + P1） | 53.20 MB | 39 MB | 7,442 (494c) / 86,831 | 0.90226 (`0.9064/0.9247/0.9116/0.8664`, `0.3703`) | 0.85997 | **1.00000** | 横 PASS / 縦 FAIL | 0 err | 1.97× (`24px: 2.37×`) |
| **`HybridLeaves-v3`（+Finish + `VMTX`）** | **53.60 MB** | **39 MB** | 7,442 (494c) / 86,831 | **0.90707** (`0.9115/0.9300/0.9167/0.8702`, **`0.3718`**) | **0.86686** | **1.00000** | **横 PASS / 縦 PASS** | **0 err** | 2.01× (`24px: 2.39×`) |
| `HybridLeaves-v3-nc`（コーナーなし） | 53.32 MB | 39 MB | 7,443 (0c) / 86,941 | **0.90712** (`0.9115/0.9300/0.9168/0.8703`, `0.3673`) | **0.86694** | **1.00000** | **横 PASS / 縦 PASS** | **0 err** | 1.64× (`24px: 2.94×`) |

主な確認知見:
1. **非 `VARC` 保持と CJK 厳格限定**により、非漢字の外れ値が解消され最小 IoU が `0.2617 -> 0.3718` へ改善（`gid1627` キリル文字・GJ 面・`Verbatim` 302 字形はすべて `1.00000`）。
2. **`VariableFinishConfig`（`book + feet + crossbar`）+ `enforce_synced` + 部品別 `DENS` + `wght=300 × DENS=1`** により、`ALL` 128px 平均 IoU が `0.87806 -> 0.90707`（`400=0.9300`, `700=0.8702`）、24px が `0.90679`（`700=0.8803`）へ上昇し、1,010 字形の `d_height` 平均ドリフトが `-35.0u -> -14.2u`（**59% 削減**）へ改善。
3. **`VMTX` の `tsb = orig_tsb + orig_ymax` 修正**で、HarfBuzz 15.2 の水平・縦書き（`--direction=ttb --features=vert`）シェーピングがともに基準と**完全一致**。Pango 1.59 + Cairo 1.18.6 (`fc`) の PNG/PDF 描画もトーフ 0 個。
4. **巻き方向監査**: `HybridLeaves-v3` の全 7,442 `VARC` 部品（66,568 輪郭）で反転（CCW）輪郭は **0 件**。
5. **フラット `render_masters` との整合**: `明`・`選`・`朝`・`u3552` 等で `HybridLeaves-v3` と現行 KAGE エンジンのフラット `render_masters`（2× `Cubic-VF`）は ~1〜15u 以内で一致（例: `u3552 wght=700` はフラット `(176,-342,3910,3354)` 対 `v3` `(177,-343,3911,3355)`）。`v0.14.0` OTC との残差は **`VARC` 近似劣化ではなく上流 `v0.14.0` のアウトライン/ウェイト生成差**である。
6. **コーナーマスターのアブレーション**: 494 個の `CWDT × CHGT` 双線形コーナーの容量増分は **+0.28 MB（+0.5%）** に留まり、最小 IoU が `0.3673 -> 0.3718` と微増（`ALL` 平均は `0.90707` 対 `0.90712` でほぼ同等）。

### 3.4 ゴシック版 OFF5 ハイブリッド実証 & `iup_tol` / `min_part_uses` スイープ

`GothicMasterRenderer::render_variant_masters`（[variable.rs](../crates/moji-kage-engine/src/variable.rs)）および `off5_hybrid.rs` の `--style gothic`（[gothic-v7-bunsen.json](../presets/gothic-v7-bunsen.json)）を実装し、明朝・ゴシック両書体で `iup_tol ∈ {3.0, 6.0}` と `min_part_uses ∈ {2, 5}` の比較を行いました。

- **重要な不具合修正（`GLYF` 複合グリフの子保護）**:
  - 初期ゴシック版検証中に GJ `gid=69871` / `69964` が `IoU=0.0000`（空白描画）となる現象を検出。調査の結果、テンプレート内の `dedup` 済み TrueType 複合グリフ（`numberOfContours == -1`）が参照する子グリフを `VARC`（空 `GLYF`）へ置換していたため、FreeType / HarfBuzz が空白を描画していた（**明朝 629 件・ゴシック 356 件**）。
  - [bunsen_off5_hybrid.py](../scripts/glyph_lab/bunsen_off5_hybrid.py) でテンプレート複合グリフの参照子集合 `protected_gns`（明朝 1,386 / ゴシック 1,357）を `VARC` 置換から保護し、**`broken GLYF->VARC composites = 0`・全候補で `GJ = 1.00000`・`Verbatim = 1.00000`** を確認。

| 構成（すべて `corner_min_uses=15`・`protected_gns` 適用済み） | `.ttf` | `.zip` (`-9`) | 部品 / `VARC` 字形 (`prot_skip`) | 24px `ALL` IoU | 128px `ALL` IoU (`300/400/500/700`, `min`) | `VARC-only` (128px) | `Verbatim` / `GJ` | HB 横/縦 | FT 速度 (`ALL` 128px / 24px) |
| :--- | ---: | ---: | ---: | ---: | :--- | ---: | :---: | :---: | ---: |
| 明朝 基準 `v0.14.0` OFF5 | 123.17 MB | 124.69 MB | 0 / 0 | 1.00000 | 1.00000 | — | 1.00000 | 基準 | 1.00× |
| `mincho-mpu2-iup3` | 54.16 MB | 40 MB | 7,442 / 86,209 (622) | 0.90745 | 0.90774 (`0.9121/0.9304/0.9173/0.8712`, `0.3718`) | 0.86687 | 1.00000 | PASS / PASS | 1.99× / 2.39× |
| **`mincho-mpu2-iup6`（推奨・最小）** | **52.24 MB** | **38 MB** | 7,442 / 86,209 (622) | **0.90696** | **0.90730** (`0.9110/0.9302/0.9170/0.8710`, **`0.3750`**) | 0.86624 | **1.00000** | **PASS / PASS** | 1.99× / 2.40× |
| `mincho-mpu5-iup6`（画質・速度重視） | 55.69 MB | 42 MB | 4,345 / 78,434 (577) | 0.91533 | **0.91582** (`0.9194/0.9371/0.9248/0.8821`, `0.3750`) | 0.86785 | **1.00000** | **PASS / PASS** | **1.91×** / 2.27× |
| ゴシック 基準 `v0.14.0` OFF5 | 117.35 MB | — | 0 / 0 | 1.00000 | 1.00000 | — | 1.00000 | 基準 | 1.00× |
| `gothic-mpu2-iup3` | 72.03 MB | 56 MB | 6,849 / 60,015 (350) | 0.93683 | 0.93636 (`0.9025/0.9592/0.9520/0.9318`, `0.3253`) | 0.87221 | 1.00000 | PASS / PASS | 1.64× / 1.86× |
| **`gothic-mpu2-iup6`（推奨・最小）** | **70.65 MB** | **55 MB** | 6,849 / 60,015 (350) | **0.93683** | **0.93635** (`0.9025/0.9592/0.9520/0.9317`, `0.3255`) | 0.87220 | **1.00000** | **PASS / PASS** | 1.64× / 1.85× |
| `gothic-mpu5-iup6`（画質・速度重視） | 73.95 MB | 59 MB | 3,853 / 52,733 (305) | 0.94394 | **0.94361** (`0.9132/0.9644/0.9577/0.9391`, `0.3255`) | 0.87384 | **1.00000** | **PASS / PASS** | **1.59×** / 1.77× |

- **全 6 候補の検証**: `moji-kage verify-font` で `outline_draw_errors=0, hinted_draw_errors=0, non_finite_coords=0`、HarfBuzz 15.2 の水平・縦書き完全一致。ゴシック全 6,849 `VARC` 部品（61,189 輪郭）の反転輪郭は **0 件**。Pango 1.59 + Cairo 1.18.6 (`fc`) での PNG/PDF 描画もトーフ 0 個。
- **ゴシックの圧縮率が明朝より控えめな理由**: ゴシック `v0.14.0` には `NotoSansCJKjp-Regular` 由来の 32,500 字形（MJ 27,217 + EX 5,283）と GJ 9,420 字形が含まれ、これらを verbatim 保持しているため `VARC` 置換対象が 60,015 字形（明朝の 86,209 字形より少ない）となる。
- **`iup_tol=6.0` の有効性**: `UPEM=4096` におけるテンプレート `gvar_builder.rs` 相当（`~6.14`）の `iup_tol=6.0` に引き上げることで、IoU をほぼ全く落とさず（明朝 `−0.00044`、ゴシック `−0.00001`）**明朝 −1.92 MB / ゴシック −1.39 MB** を追加削減できた。

### 3.5 12〜24px 視認性 QA・全件監査・処理系/コンテナ互換・preview.2 パッケージ準備

推奨構成 `mincho-mpu2-iup6` / `gothic-mpu2-iup6` に対して、全件非空白監査・全レパートリ HarfBuzz 照合・小サイズ視認性検証・コンテナ比較・配布用 ZIP の検証を行い、GitHub Pre-release（[`bunsen-kage-off5-v0.14.0-preview.2`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.2)、`--prerelease --latest=false`）として公開しました。

- **全 126,094 字形 非空白監査（FreeType 2.15.0, `px=32, wght=400`, unhinted）**:
  - 明朝: **`newly_blank=0, newly_inked=0`**（`both_blank=3`）
  - ゴシック: **`newly_blank=0, newly_inked=0`**（`both_blank=3`）
- **HarfBuzz 15.2 全件シェーピング完全一致（不一致 0）**:
  - 明朝・ゴシックともに **`cmap` format 12: 125,235 件（mm=0） / IVS (`format 15`): 30,644 件（mm=0） / `vert` 500 字＋約物（mm=0） / `jp90` 500 字（mm=0）**
- **12〜24px 小サイズ視認性・ウェイト単調性（成層 1,000 字形、`unhinted` / `default`）**:

| 書体・モード | `12px` `ALL` / `VARC` | `14px` `ALL` / `VARC` | `16px` `ALL` / `VARC` | `18px` `ALL` / `VARC` | `24px` `ALL` / `VARC` | 空白欠落 | 単調性 (`300≤400≤500≤700`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 明朝 `unhinted` | 0.9033 / 0.8605 | 0.9028 / 0.8598 | 0.9041 / 0.8616 | 0.9043 / 0.8619 | 0.9070 / 0.8657 | **0** | **693/693 (100.0%)** |
| 明朝 `default`（autohint） | 0.7811 / 0.6862 | 0.7836 / 0.6904 | 0.7899 / 0.6982 | 0.7781 / 0.6824 | 0.8057 / 0.7247 | **0** | **693/693 (100.0%)** |
| ゴシック `unhinted` | 0.9319 / 0.8633 | 0.9332 / 0.8659 | 0.9345 / 0.8685 | 0.9351 / 0.8696 | 0.9368 / 0.8732 | **0** | **498/498 (100.0%)** |
| ゴシック `default`（autohint） | 0.8535 / 0.7059 | 0.8618 / 0.7225 | 0.8652 / 0.7293 | 0.8683 / 0.7355 | 0.8900 / 0.7791 | **0** | **498/498 (100.0%)** |

  - `12px`/`16px`/`24px` の拡大比較標本（日常語・密集漢字 `鬱薔薇鑑響曜`・重なり漢字 `政務義国`・Ext-B `𠮟𪚲`、`wght=400/700`）を目視確認し、画欠落・反転・くり抜き破綻はゼロ。`default` モードの低 IoU は FreeType オートヒンタとテンプレート既存 TT ヒントのスナップ差由来で、視覚上の可読性は良好（むしろ `HYB` 側が均一な箇所あり）。
- **クロス処理系・コンテナ圧縮・サブセット降格**:

| 書体 | `.ttf` | `zip -9` (配布 ZIP) | `brotli -9` | `zstd -19` | `woff2` (`fontTools 4.69.1`) | `hb-subset` OFF5 → 16-bit OT 1.x | Pango 1.59 + Cairo 1.18.6 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **明朝 Hybrid** | 52.24 MB | 41.81 MB (`-66.5%` vs p1) | 38.23 MB | 37.71 MB | **35.75 MB** (`-71.0%`) | 118.9 KB → **63.5 KB** (151 g) | PNG 29 KB / PDF 16 KB (トーフ 0) |
| **ゴシック Hybrid** | 70.65 MB | 59.41 MB (`-50.0%` vs p1) | 55.19 MB | 53.85 MB | **52.04 MB** (`-55.7%`) | 57.6 KB → **27.6 KB** (98 g) | PNG 25 KB / PDF 13 KB (トーフ 0) |

- **公開済みパッケージ**（[`bunsen-kage-off5-v0.14.0-preview.2`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.2)、`unzip -t` 検証済み・SIL OFL 1.1 / `NOTICE.txt` / `LICENSES/` / `DATA/` / リマップ済み `sources.tsv` / `QA/` / `SHA256SUMS.txt` 同梱）:
  - `BunsenKAGEMincho-OFF5-Hybrid-v0.14.0.zip`: `41,814,685 B` (`sha256: 3cf5bc2f2d9a214ff6f16f29add5c5a82eb05309a951d4688478244b2a7dd24f`)
  - `BunsenKAGEGothic-OFF5-Hybrid-v0.14.0.zip`: `59,414,812 B` (`sha256: f3d0dbb6916af205826eb0d7872b88a76b230bd84fed1320c4c306072c1282eb`)
  - ※ `fontTools 4.69.1` の `woff2` 変換は成功するが、ブラウザ（OTS / WOFF2 デコーダ）は OFF5 `VARC` / `flagCubic` / 32-bit テーブルに未対応のため、Web 配布は引き続きサブセット降格または従来 `.otc`/`.woff2` を利用する。

---

## 4. ネイティブ KAGE → OFF5 `VARC` パイプライン統合（Step 4）

旧 `examples/off5_hybrid_export.rs` を正式な CLI サブコマンド **`moji-kage export-off5-hybrid`**（[off5_hybrid.rs](../crates/moji-kage-cli/src/off5_hybrid.rs)）へ昇格させ、[bunsen_off5_hybrid.py](../scripts/glyph_lab/bunsen_off5_hybrid.py) にテンプレート不要の **`--native` スタンドアロン OFF5 VF ビルダー**を追加しました。

- **統合・保護仕様**:
  - `off5_hybrid.rs` は `kage_overlay::load_kage_overlay`（`--patches`）と `parts_profile::prepare_active_profile`（`--parts-config` / `--parts-profile`）を直接再利用。
  - **2 モード対応**: 既存 OTC からの差し替えモード（`--sources` + `--gid-map`）と、単一 KAGE ソースから `manifest.json` 付きで直接生成するネイティブモード（`--native-chars` / `--native-list` / `--native-cjk-limit`）。
  - **回帰テスト**（[test_bunsen_off5.py](../scripts/test_bunsen_off5.py) + `off5_hybrid::tests`）: テンプレート `GLYF` 複合グリフ子保護・縦書き `vmtx.tsb` 補正・ネイティブ OFF5 `VARC` ラウンドトリップを自動検証。

### 4.1 使い方（ネイティブ単一ソース生成）

```bash
target/release/moji-kage export-off5-hybrid \
  --style mincho \
  --gw-dump dump_newest_only.txt \
  --params presets/mincho-v10-bunsen.json \
  --mode hybrid --flatten-leaves --min-part-uses 2 --skip-fallback-parts --corner-min-uses 15 \
  --native-cjk-limit 10000 \
  --finish-book --finish-feet --finish-crossbar \
  --patches data/public-kage-patches.json \
  --parts-config data/part-substitution-profiles.json --parts-profile bunsen-aesthetic \
  --out-dir out_native

python scripts/glyph_lab/bunsen_off5_hybrid.py \
  --native --two-weight --iup-tol 6.0 \
  --export-dir out_native \
  --out BunsenKAGEMincho-Native10K-OFF5-VF.ttf
```

### 4.2 単一 KAGE ソース 10,000 漢字実証（テンプレートなし、`UPEM=4096`、`iup_tol=6.0`）

同一の GlyphWiki 10,000 漢字から生成した **フラット 3 次 `GLYF`（基準）** と **ハイブリッド `VARC` + 3 次 `GLYF`** を直接比較しました（`skipped_or_errors=0`、`quads=0`）。

| フォント | `.ttf` | `.zip` (`-9`) | 構成（部品 / `VARC` / Flat） | 24px `ALL` IoU (`300/400/500/700`, `min`) | 128px `ALL` IoU (`300/400/500/700`, `min`) | `VARC-only` (128px) | `Flat-only` | HB 横/縦 | `verify-font` | FT 速度 (`128px` / `24px`) |
| :--- | ---: | ---: | :--- | :--- | :--- | ---: | ---: | :---: | :---: | ---: |
| `native-10k-flat.ttf` | **9.59 MB** | 5.9 MB | 0 / 0 / 10,000 (`cubics=335,267`) | 基準 | 基準 | — | 基準 | 基準 | **0 err** | 1.00× |
| **`native-10k-varc.ttf`** | **5.05 MB (−47.3%)** | **3.3 MB (−44.1%)** | 2,007 (18c) / 7,587 / 2,413 (`cubics=404,274`) | **0.94360** (`0.9425/0.9479/0.9464/0.9375`, `0.8027`) | **0.94117** (`0.9395/0.9459/0.9444/0.9348`, **`0.7950`**) | **0.92157** (`0.9194/0.9279/0.9259/0.9131`) | **1.00000** | **PASS / PASS** | **0 err** | 1.89× / 1.92× |

- **純粋な `VARC` 再現精度の確定**: 上流 `v0.14.0` との生成差を含まない単一 KAGE ソース比較では、`ALL` 平均 IoU **`0.94117`**（`24px: 0.94360`）・最小 **`0.79504`**・ウェイト差わずか `0.011`（`400=0.9459` 対 `700=0.9348`）で、かつファイルサイズ **−47.3%**（`9.59 MB → 5.05 MB`）を達成。
- Pango 1.59 + Cairo 1.18.6 (`fc`) の PNG（17 KB）/ PDF（7.0 KB）および `hb-view`（`wght=400/700`）ともトーフ 0 個で正常描画。

### 4.3 完全ネイティブ単一ソース ~126K Pan-CJK OFF5 VF（OTC テンプレート不使用）

`--native-pancjk` により、既存の `build_font` ターゲット計画・JIS X 0213 既定字形/`jp90`・後方互換 Plane-16 PUP・AI カタログ・プロポーショナル欧文メトリクス（`aw_m` ファントム点デルタ対応）・縦書き異体字（`uXXXX-vert` + 90°回転）・`GPOS` 生成（`chws`/`halt`/`kern`/`palt`/`vchw`/`vhal`/`vpal`）をそのまま再利用し、OTC テンプレートなしで **126,095 基本字形（`cmap` 12: 125,235 / IVS・SVS `cmap` 15: 30,644）** の単一 OFF5 可変 TTF を直接生成しました。

```bash
target/release/moji-kage export-off5-hybrid \
  --native-pancjk --style mincho \
  --gw-dump dump_newest_only.txt \
  --ipamj ipamjm00601.zip --acgjm acgjm-20260818.zip \
  --unicode-data UnicodeData.txt --ivd IVD_Sequences.txt --svs StandardizedVariants.txt \
  --ai-catalog crates/moji-kage-editor/public/gj-catalog.json \
  --patches data/public-kage-patches.json \
  --jisx0213-overrides data/jisx0213-default-overrides.json \
  --backward-compat-pup data/backward-compat-pup.json \
  --parts-config data/part-substitution-profiles.json --parts-profile bunsen-aesthetic \
  --params presets/mincho-v10-bunsen.json \
  --mode hybrid --flatten-leaves --min-part-uses 2 --skip-fallback-parts --corner-min-uses 15 \
  --finish-book --finish-feet --finish-crossbar \
  --out-dir out_native_mincho

python scripts/glyph_lab/bunsen_off5_hybrid.py \
  --native --two-weight --iup-tol 6.0 \
  --export-dir out_native_mincho \
  --out BunsenKAGEMincho-NativePanCJK-OFF5-VF.ttf
```

| 書体（`UPEM=4096`、`iup_tol=6.0`、`quads=0`） | `.ttf` 総容量 | `.zip` (`-9`) | 総グリフ（`VARC` / Flat / 部品） | `GLYF` / `GVAR` / `VARC` | `cmap` 12 / 15 | `GSUB` / `GPOS` (`v0x10002`) | `verify-font` | 空白字形 | 16-bit 降格往復 (`400`/`700`) | Pango PNG / PDF |
| :--- | ---: | ---: | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **文選KAGE明朝 NativePanCJK** | **61.50 MB** | **40.21 MB** | 134,689（83,921 / 42,170 / 8,594） | 29.80 / 26.10 / 3.77 MB | 125,235 / 30,644 | `jp90`(160), `vert`(189) / 7 lookups | **0 err** | 2（`U+2002`/`U+2003`） | `H=PASS, V=PASS` (`9.1–9.2 KB`, WOFF2 `5.3–5.5 KB`) | 12.6 KB / 6.7 KB |
| **文選KAGEゴシック NativePanCJK** | **58.76 MB** | **37.45 MB** | 134,569（79,863 / 46,228 / 8,474） | 25.47 / 27.87 / 3.59 MB | 125,235 / 30,644 | `jp90`(160), `vert`(189) / 7 lookups | **0 err** | 2（`U+2002`/`U+2003`） | `H=PASS, V=PASS` (`7.7–7.8 KB`, WOFF2 `4.4–4.5 KB`) | 11.7 KB / 6.3 KB |

- **ゴシック版の大幅軽量化**: テンプレート方式（`preview.2`: TTF `70.65 MB` / ZIP `59.41 MB`）で 32,500 字形を占めていた `NotoSansCJKjp` verbatim 字形をすべて KAGE + `VARC` へ統一したため、**TTF −11.89 MB（−16.8%）/ ZIP −21.96 MB（−37.0%）** を達成（エクスポートも `14.05s` と高速）。
- **HarfBuzz 15 動作検証**: 両書体とも `vert`・`jp90` 置換有効、`chws`（`」「`: `4096 → 2048`）、`halt`（`「`: `2048`）、`kern`（明朝 `AV`: `2327 → 1827`、ゴシック `AV`: `2776 → 2196`）、可変文字幅 `aw_m`（ゴシック `A`: `400=2776 → 700=2955`、`bunsen_off5_lower.py` の `gs[gn].width` 反映も確認済み）。
- **構造安全性**: `OS/2 v4`（`usMaxContext=2`）、`broken GLYF->VARC composites = 0`、`invalid_gids = 0`、`invalid_targets = 0`、`sampled_draw_err = 0`。

### 4.4 高圧縮 `VARC` 最適化（部分 `VARC` + 1 軸残差・Plane-16 PUP 解禁・`--axis-min-span`）

Step 2（NativePanCJK 明朝 `61.50 MB`）の内訳で、`gj_pup_flat`（19,831 字形 / `20.93 MB`）・`cjk_flat`（15,475 字形 / `16.22 MB`）・使用回数 2 回の低頻度 `VARC` 部品（2,129 部品 / `2.89 MB`, `1,356 B/part`）が容量の上位を占めていたことを受け、以下 3 点を [off5_hybrid.rs](../crates/moji-kage-cli/src/off5_hybrid.rs) と [bunsen_off5_hybrid.py](../scripts/glyph_lab/bunsen_off5_hybrid.py) に実装しました。

- **対象範囲拡大（`is_varc_eligible_codepoint`）**: CJK 部首・IDC（`U+2E80..=2FDF`, `U+2FF0..=2FFF`）と Plane-16 PUP（`U+100000..=10FFFD`）を `VARC` 候補に解禁。ただし変体仮名＋合成濁点・半濁点の `combining_pup`（`U+10022A..=1002F3` / `provenance == "combining_pup"`, 202 字形）はゴシックの `kana_voiced_offset` を保持するため明示的にフラット維持（初期検証で見つかった `pup_1002ee@300` IoU `0.4510` 外れ値を解消 → 修正後 `min=0.8991`）。
- **部分 `VARC` + 1 軸残差（`--partial-varc`, `--partial-min-shared-strokes 2`）**: 共有部品を `flatten_partial_leaves` で抽出し、1 回の親 `analyze_strokes_with_global_thin` で共有部品の `DENS` と残差グリフ（`vr{gid:06d}`、`wght` 1 軸のみ、明朝は過太化防止のため `residual_renderer` で `sparse_boost=0.0`）を同期生成。
- **狭小軸の畳み込み（`--axis-min-span 4.0`）**: `synthesize_varc_parts` で `CWDT`/`CHGT` の変動幅が閾値未満の軸を中央値へ丸め、不要なマスターおよびコーナー差分を削除。

推奨フラグ:

```bash
--partial-varc --partial-min-shared-strokes 2 --axis-min-span 4.0 --min-part-uses 3
```

#### 単一ソース 10,000 漢字 パレート検証（`UPEM=4096`, `iup_tol=6.0`, `span=4.0`）

| 構成 | `.ttf` | `.zip` (`-9`) | 部品 / `VARC`（うち部分） / Flat | 24px IoU (`min`) | 128px IoU (`min`) | FT 速度 (`128px / 24px`) |
| :--- | ---: | ---: | :--- | :---: | :---: | :---: |
| `native-10k-flat.ttf`（基準） | 9.59 MB | 5.9 MB | 0 / 0 / 10,000 | 基準 | 基準 | 1.00× |
| Step 2 `native-10k-varc.ttf` | 5.05 MB | 3.3 MB | 2,007 / 7,587 (0) / 2,413 | 0.94360 (`0.8027`) | 0.94117 (`0.7950`) | 1.89× / 1.92× |
| `pvarc-mpu2-span4` | 4.40 MB | 3.04 MB | 2,048 / 9,523 (1,906) / 477 | 0.93047 (`0.8027`) | 0.92733 (`0.7950`) | 1.81× / 2.08× |
| **`pvarc-mpu3-span4`（推奨）** | **4.34 MB** | **2.99 MB** | **1,452 / 9,446 (2,882) / 554** | **0.93297 (`0.8027`)** | **0.92999 (`0.7950`)** | **1.79× / 2.03×** |
| `pvarc-mpu4-span4` | 4.48 MB | 3.09 MB | 1,121 / 9,363 (3,660) / 637 | 0.93498 (`0.8027`) | 0.93208 (`0.7950`) | 1.78× / 2.01× |

使用回数 2 回の部品は 4 軸 `GLYF`+`GVAR` で約 `1,356 B/part` を消費するため、`--partial-varc` 併用時は `min_part_uses=3` として高頻度部品＋ 1 軸残差へ寄せる方が、**容量・IoU の双方で `min_part_uses=2` を上回ります**。

#### フルスケール ~126K NativePanCJK Step 3 実測（`preview.1` → `preview.2` → Step 2 → `preview.3`）

本ビルドは [`bunsen-kage-off5-v0.14.0-preview.3`](https://github.com/sorane-dev/moji/releases/tag/bunsen-kage-off5-v0.14.0-preview.3)（Pre-release、`--prerelease --latest=false`）として公開しています（配布 ZIP: 明朝 `32,545,492 B` / ゴシック `29,897,961 B`）。

| 書体・段階 | `.ttf` 総容量 | `.zip` (`-9`) | `.zst` (`-19`) | `.woff2` | `GLYF` / `GVAR` / `VARC` | 総グリフ（`VARC` [部分] / Flat / 部品 [角]） |
| :--- | ---: | ---: | ---: | ---: | :--- | :--- |
| 明朝 `preview.1`（平文 OFF5） | 123.17 MB | 124.69 MB | — | — | 54.71 / 66.26 / 0 MB | 126,094（0 / 126,094 / 0） |
| 明朝 `preview.2`（Hybrid OTC） | 52.24 MB | 41.81 MB | 37.71 MB | 35.75 MB | — | —（86,209 / — / 7,442） |
| 明朝 Step 2（NativePanCJK） | 61.50 MB | 40.21 MB | — | — | 29.80 / 26.10 / 3.77 MB | 134,689（83,921 [0] / 42,170 / 8,594） |
| **明朝 Step 3（+最適化）** | **49.44 MB** (`−59.9%` vs p1, `−19.6%` vs S2) | **32.38 MB** | **27.29 MB** | **26.04 MB** (`−78.9%` vs p1) | **22.43 / 19.61 / 5.18 MB** | **183,640**（114,706 [52,300] / 11,385 / 5,245 [591c]） |
| ゴシック `preview.1`（平文 OFF5） | 117.35 MB | 118.91 MB | — | — | 49.55 / 66.00 / 0 MB | 126,094（0 / 126,094 / 0） |
| ゴシック `preview.2`（Hybrid OTC） | 70.65 MB | 59.41 MB | 53.85 MB | 52.04 MB | — | —（60,015 / — / 6,849） |
| ゴシック Step 2（NativePanCJK） | 58.76 MB | 37.45 MB | — | — | 25.47 / 27.87 / 3.59 MB | 134,569（79,863 [0] / 46,228 / 8,474） |
| **ゴシック Step 3（+最適化）** | **46.25 MB** (`−60.6%` vs p1, `−34.6%` vs p2, `−21.3%` vs S2) | **29.73 MB** | **24.89 MB** | **23.69 MB** (`−79.8%` vs p1) | **18.62 / 20.27 / 5.11 MB** | **186,733**（114,452 [55,491] / 11,639 / 5,147 [572c]） |

- **Step 3 構造・互換 QA（両書体とも `combining_pup` ガード適用済み）**:
  - 明朝: `49,444,932 B`（ZIP `32,379,440 B` / zst `27,294,398 B` / WOFF2 `26,037,740 B`）、`verify-font` **0 err**、`broken_glyf_varc_composites=0`、`cmap12=125,235 / uvs=30,644`、`GSUB/GPOS v0x10002`（`jp90`, `vert`, 7 lookups）、`blank=2`（`U+2002`/`U+2003`）、16-bit 降格往復 `400`/`700` H+V PASS（`9.4–9.5 KB`, WOFF2 `5.7–5.9 KB`）、Pango PNG `12.9 KB` / PDF `6.9 KB`。
  - ゴシック: `46,250,428 B`（ZIP `29,731,920 B` / zst `24,892,042 B` / WOFF2 `23,693,996 B`）、`verify-font` **0 err**、`broken_glyf_varc_composites=0`、`cmap12=125,235 / uvs=30,644`、`GSUB/GPOS v0x10002`（`jp90`, `vert`, 7 lookups）、`blank=2`（`U+2002`/`U+2003`）、16-bit 降格往復 `400`/`700` H+V PASS（`7.9–8.0 KB`, WOFF2 `4.6–4.7 KB`）、Pango PNG `12.5 KB` / PDF `6.3 KB`。
- **FreeType 2.15.0 IoU 監査（Step 3 対 Step 2）**:
  - 明朝: `PARTIAL`（400g）**24px `0.94697`（`min=0.8229`） / 128px `0.94468`（`min=0.8188`）**、`NEW_FULL`（300g）24px `0.92207` / 128px `0.91961`、`FLAT_SAME` **`1.00000`**。
  - ゴシック: `PARTIAL`（400g）**24px `0.97077`（`min=0.9086`） / 128px `0.97072`（`min=0.8991`）**、`NEW_FULL`（300g）24px `0.93570` / 128px `0.93486`、`FLAT_SAME` **`1.00000`**。

---

## 5. 実運用ツール・QA スイート・再現リリース自動化

`preview.2` までの手動検証パイプラインを、任意の文選KAGEリリースへ追従できるツール群として整備しました。

| ファイル | 役割 |
| :--- | :--- |
| [bunsen_off5_lower.py](../scripts/glyph_lab/bunsen_off5_lower.py) | `uharfbuzz` インプロセス 24-bit サブセット → 2 パス `VARC` 展開・`Cu2QuPen` 2 次変換（`vertOriginY` 保持）→ `beyond64k.lower_tables()` → 不要部品刈り込み → `.ttf` / `.woff2` 出力を 1 コマンド化。平文 2 次 OFF5 向け `--keep-vf`（`VARC`/3 次を含む場合は拒否）も実装。 |
| [check_off5_hybrid.py](../scripts/glyph_lab/check_off5_hybrid.py) | 構成検証（`GLYF -> VARC` 破損参照 0 件）、HarfBuzz 15 シェーピング照合（`cmap` 12 / IVS 14・15 / `vert` / `jp90`）、全件非空白監査、16-bit 降格往復（`wght=400/700` 水平・縦書き一致 + WOFF2）、Rust `moji-kage verify-font` を一括実行。 |
| [package_off5.py](../scripts/glyph_lab/package_off5.py) | `--hybrid` モードを追加。ライセンス・`DATA/`・リマップ済み `sources.tsv`・`QA/hybrid-qa.json`・`QA/verify-font.json`・`bunsen_off5_lower.py`・`README.txt`・`SHA256SUMS.txt` を ZIP（deflate level 9）に同梱。 |
| [build_off5_hybrid.sh](../scripts/build_off5_hybrid.sh) | 上流 ZIP 展開 → `bunsen_off5_merge.py` → `moji-kage export-off5-hybrid` → `bunsen_off5_hybrid.py` → `check_off5_hybrid.py` → `package_off5.py --hybrid` → `SHA256SUMS.txt` 生成・検証を一気通貫実行。 |
| [release-off5.yml](../.github/workflows/release-off5.yml) | `workflow_dispatch` 専用の再現ビルド・SLSA provenance 付与・Pre-release 公開（既定 `publish: false`、公開時は常に `--prerelease --latest=false`）。 |

### 主な使い方

```sh
# 1. OFF5 Hybrid -> 16-bit OpenType 1.x + WOFF2（任意ウェイトで静的インスタンス化）
python scripts/glyph_lab/bunsen_off5_lower.py \
  BunsenKAGEMincho-OFF5-Hybrid-VF.ttf \
  --text-file doc.txt --wght 700 \
  -o doc-bold.ttf --woff2 doc-bold.woff2

# 2. リリース一式を再現ビルド・QA・パッケージ化
bash scripts/build_off5_hybrid.sh \
  --style both \
  --release-tag bunsen-v0.14.0 \
  --version-tag v0.14.0 \
  --originals work/originals \
  --out work/off5-hybrid \
  --python /path/to/python3.12 \
  --allow-rolling-glyphwiki
```

---

## 6. 上流エコシステムへの知見・既知の制約と改善提案メモ

Track A〜B および Step 1〜3 の実装・全件検証で得た、各処理系・仕様の具体的な注意点と回避策をまとめます。

### `fontTools 4.69.1`

- **`head.compile()` + `ttGlyphSet` の `O(N^2)` bbox 再計算**: 9 万件超の `VARC` を含むフォントを `font.save()` すると、`ttGlyphSet` が `glyphName in varc.Coverage.glyphs`（線形探索）を繰り返して保存に数十分かかる。
  - 回避策: `TTFont(..., recalcBBoxes=False)` を指定する（数秒へ短縮）。
  - 上流改善案: `varc.Coverage.glyphs` をキャッシュした `set`/インデックスで参照する。
- **`Subsetter` 実行後の stale `maxp.numGlyphs`**: `fontTools.subset.Subsetter` は `save()` 前だとメモリ上の `maxp.numGlyphs` を更新しない。
  - 回避策: `beyond64k.lower_tables()` 前に `tt["maxp"].numGlyphs = len(tt.getGlyphOrder())` を明示設定する。
- **`beyond64k.lower_tables()` の対象外テーブル・曲線**: `VARC` および `flagCubic`（3 次 `GLYF`）はそのままでは 16-bit OpenType 1.x へ降格できない。
  - 回避策: [bunsen_off5_lower.py](../scripts/glyph_lab/bunsen_off5_lower.py) で、読み取り専用の 2 パス展開（`DecomposingRecordingPen` + `Cu2QuPen`）と `hmtx`/`vmtx`（`aw_m`・`vertOriginY`）保持を行ってから `lower_tables()` を通す。
- **OFF5 バイナリレイアウトの注意点**:
  - `GSUB`/`GPOS v0x10002` は `FeatureList`/`LookupList` ではなく `FeatureList2`/`LookupList2` を格納する（`LookupType == 7` `ExtensionSubst` アンラップにも注意）。
  - `GVAR` ヘッダーは 22 バイト（`glyphCount` が `uint32`）。
  - `fsSelection=0x00C0`（`USE_TYPO_METRICS`）を使うには `OS/2 v4`、`sstruct.pack` のためには `panose` 全 10 キー、`PairPos` を持つフォントで `verify-font` を通すには `OS/2.usMaxContext=2` が必要。

### HarfBuzz 15.x / FreeType 2.15.0

- **`GLYF` 複合グリフの子を `VARC` 化した際の空白描画**: テンプレート内の `GLYF` 複合グリフ（`numberOfContours == -1`）が参照する子グリフを `VARC`（空 `GLYF`）へ置換すると空白描画になる（明朝 629 件・ゴシック 356 件で再現）。
  - 回避策: `protected_gns` で複合グリフの参照子を `VARC` 置換から保護するか、親側も `VARC` へ統一する。
- **空 `GLYF` `VARC` グリフの縦書き原点**: `VARC` グリフは `GLYF` 自体が空のため、HarfBuzz の縦書き原点計算（`vertOriginY = gl.yMax + tsb`）に合わせるには `vmtx.tsb = orig_tsb + orig_ymax` を設定する必要がある。
- **入れ子 `VARC` と混在曲線 `GLYF`**: 2 段入れ子 `VARC` の軸伝播および `flagCubic = 0x80` 混在 `GLYF` は、FreeType 2.15.0・HarfBuzz 15.2・`skrifa 0.50` の 3 処理系で整合動作を確認済み。

### Fontations（`read-fonts 0.47+` / `skrifa 0.50+` / `write-fonts 0.56`）

- 読み取り・描画・可変軸・`VARC`・24-bit `GSUB`/`GPOS` 検証は完全動作（~186K グリフ規模の `moji-kage verify-font` でエラー 0）。
- 一方 `write-fonts 0.56` は OFF5 大文字テーブル（`GLYF`/`GVAR`/`VARC`/24-bit `GSUB`/`GPOS`）の書き出しに未対応のため、現時点では「Rust エクスポート → Python `fontTools` 組み立て」のハイブリッド構成を採っている。

### OS / ブラウザ / WOFF2

- `fontTools 4.69.1` による OFF5 WOFF2 変換は動作し、Step 3 フル ~126K でも **明朝 26.04 MB / ゴシック 23.69 MB** まで圧縮できる。
- ただし OTS 9.3・ブラウザ WOFF2 デコーダ・DirectWrite・CoreText・Skia は依然 16-bit OpenType 1.x のみの対応であるため、標準環境が OFF5 に対応するまでは「OFF5 単一正本 + [bunsen_off5_lower.py](../scripts/glyph_lab/bunsen_off5_lower.py) による文書・ページ単位の 16-bit 降格」で運用する。

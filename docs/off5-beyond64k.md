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

## 2. Track B（調査・試作）: KAGE 部品 × `VARC` 高圧縮プロトタイプ

[varc_kage_export.rs](../crates/moji-kage-cli/examples/varc_kage_export.rs) と [bunsen_varc_proto.py](../scripts/glyph_lab/bunsen_varc_proto.py) により、KAGE 部品を `[default(w_med,h_med,400), w300, w700, cw_min, cw_max, ch_min, ch_max]` の 7 マスター同期 2 次輪郭として書き出し、隠し軸 `CWDT`/`CHGT` + `wght` の `VARC` フォントを実測しました（FreeType 2.15.0 / HarfBuzz 15.2.0 / `skrifa 0.50.0` 全通過）。

| データセット / 構成 | 総バイト数 | 対 Flat 比 | 24px IoU (平均) | 128px IoU (平均) | FT 描画速度倍率 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| DS1 実データ (`gj-catalog` 856 字, Flat) | 2,792,996 B | — | — | — | 1.00× |
| DS1 実データ (`VARC` 隠し軸, 48/88 部品同期) | 2,714,172 B | −2.8% | 0.90431 | 0.89705 | 1.36〜1.38× |
| DS2 純部品合成 (400 字, Flat) | 198,496 B | — | — | — | 1.00× |
| **DS2 純部品 (`VARC` 隠し軸 `CWDT`/`CHGT`)** | **21,692 B** | **−89.1%** | **0.91386** | **0.91090** | 2.34〜2.35× |
| DS2 純部品 (`VARC` 単純アフィン対照) | 19,048 B | −90.4% | 0.73689 | 0.71321 | 1.85〜2.21× |
| **DS2 純部品 (`VARC` + OFF5 大文字テーブル)** | **21,700 B** | **−89.1% (+8 B)** | — | **0.91090** | 1.78× |

### Track B の次フェーズ課題

1. **元データの部品化率**: `gj-catalog.json` は `99:` 参照行が全体の 1.6%（1 字に 1 部品＋残余直書き）だったため −2.8% に留まった一方、純部品構成では **−89.1%** を達成。全 126K 規模では GlyphWiki 本来の `99:` DAG 全体を入力にするか、直書き字形の部首分解＋3 次 `GLYF` とのハイブリッド設計が必要。
2. **多軸トポロジー同期率**: 未改修の `MinchoMasterRenderer` では 48/88 部品（54.5%）が同期し、残り 40 部品の多くは 1〜3 点差で弾かれた。曲線分割数やうろこ閾値判定をデフォルトマスター基準で固定すれば同期率を大幅に上げられる。
3. **画質ギャップ（IoU 0.91 → 0.98+）**: 部品合成時に親字の総画数が失われるため、`sparse_boost` 無効化と第 3 の隠し軸 `DENS`（光学密度・過密字ダンピング）の導入、`CWDT × CHGT` 交差項 / `avar2` 活用、`NONZERO` 重なり描画の 12〜24px 検証が鍵。

# 漢字検索再構築 全量ビルド・差分監査レポート

実施日: 2026-12-20（v4: 異体字クラスタ拡張・NIJL/互換漢字/人名用漢字・包含図 UI 対応）
親仕様書: [漢字検索再構築仕様書](kanji-search-spec.md) · 前段レポート: [Phase 0 PoC・監査レポート](kanji-search-phase0-poc.md)

[`scripts/fetch_sources.py`](../scripts/fetch_sources.py) で SHA-256 を検証した固定原本 **17 ソース（27 ファイル）** を使い、`moji-search-ingest`（release ビルド）で全量ビルド・エクスポート・`gjs.db` との `eval-diff` 差分監査を実施した結果を記録します。

---

## 1. 取得・検証した固定原本（17 ソース / 27 ファイル）

すべて `scripts/fetch_sources.py --check --out <scratch>/originals` によりサイズおよび SHA-256 一致を確認済みです。

- **v1 から継続（9 ソース / 16 ファイル）**
  - `unicode-ucd` (`18.0.0`): `UnicodeData.txt`, `Blocks.txt`, `StandardizedVariants.txt`, `CJKRadicals.txt`
  - `unicode-unihan` (`18.0.0`): `Unihan.zip`
  - `unicode-ivd` (`2026-08-03`): `IVD_Sequences.txt`, `IVD_Collections.txt`
  - `mj-shrink` (`1.2.0`): `MJSU.1.2.0.json`（CC BY-SA 2.1 JP）
  - `toki-shrink` (`2015-09-30`): `TKSU0930.json`（CC BY-SA 2.1 JP）
  - `mj-components` (`005.01`): `mjdc.zip`（同梱 XSD に CC BY 4.0 明記）
  - `mozc-variants` (`6ae94251`): `variant_rule.txt`, `LICENSE`
  - `opencc-variants` (`6aa8c54e`): `JPShinjitaiCharacters.txt`, `LICENSE`
  - `cjkvi-ids` (`86b4d161`): `ids.txt`, `README.md`（オプトイン `--include-ids` で検証）
- **v2 で追加（6 ソース / 7 ファイル）**
  - `mj-list` (`006.02`): `mji.00602.xlsx`（CC BY-SA 2.1 JP、`mj-cc-by-sa` 層）
  - `mj-hentaigana` (`002.01`): `MJIH00201-xlsx.zip`（CC BY-SA 2.1 JP、`mj-cc-by-sa` 層）
  - `joyo` (`平成22年内閣告示第2号`): `joyokanjihyo_20101130.pdf`（`base` 層、Poppler `pdftotext` で抽出）
  - `jinmei` (`2026-06-26施行版`): `family-register-rules.json`（下記注記参照）
  - `gj-repertoire` (`2026-03-24`): `character-specification.pdf`, `changes.xlsx`（`base` 層、`pdftotext` で抽出）
  - `gj-reference-font` (`2026-08-18公開ZIP`): `acgjm-20260818.zip`（同梱 `characters-map.pdf`、`base` 層）
- **v3 で追加（1 ソース / 2 ファイル、`acquisition: "manual"`）**
  - `gj-substitute-map` (`1.0版・令和6年3月29日付け事務連絡`):
    - `substitute_jisx0213_gj_1.0.txt`（GJ → JIS X 0213、著作権法13条2号として **`base` 層**）
    - `substitute_jisx0213_mj_1.0.txt`（MJ → JIS X 0213、`MJSU` 採用分 97.7% を含むため **`mj-cc-by-sa` 層限定**）

- **v4 で追加（1 ソース / 2 ファイル + Unihan 拡張）**
  - `nijl-variants` (`0fe0da90`): `kokusho_itaiji.sql`, `LICENSE`（MIT、`base` 層、漢字単字ペアのみ取り込み）
  - `unicode-unihan` 拡張: `kCompatibilityVariant`（互換漢字 1,002 件）、`kJinmeiyoKanji`（人名用漢字 **864** 件・新旧字体辺 230 件、`base` 層）
  - クラスタ計算を全層取り込み後に移動し、`traditional_variant` / `simplified_variant` / `semantic_variant` / `compatibility_variant` / `gj_substitution` / `mj_substitution`（`--layer all` 時）を統合

> **注記（`jinmei`）**: e-Gov API v2 JSON（2026-06-26 施行版）の `別表第三` は JPEG 画像参照のみですが、v4 から Unihan 18.0.0 の `kJinmeiyoKanji` により **`base` 層でも 864 件**の人名用漢字を収録しています（`--layer all` では `mj-list` の `人名用漢字` 858 件と統合）。

---

## 2. ビルド時間・サイズ・整合性（v1 → v4）

| 構成 | ビルド時間 (`release`) | `integrity_check` | `foreign_key_check` | `cluster_members` | `mj-cc-by-sa` 行数 |
| --- | ---: | --- | --- | ---: | ---: |
| v3 `--layer base` | 15.19 秒 | `ok` | 0 件 | 1,646 | **0** |
| **v4 `--layer base`** | **14.49 秒** | `ok` | 0 件 | **22,456（8,686 クラスタ）** | **0（全 16 テーブル検査済）** |
| v3 `--layer all --include-ids` | 19.13 秒 | `ok` | 0 件 | 1,646 | あり |
| **v4 `--layer all --include-ids`** | **27.58 秒** | `ok` | 0 件 | **35,380（9,709 クラスタ）** | あり（+ `mj_substitution`） |

---

## 3. `eval-diff` 差分監査（対 `gjs/data/output/gjs.db`）

| 指標 | v1 | v2 | **v3 (`full-v3-all`)** | `gjs.db` (基準) | 差分の理由・達成状況 |
| --- | ---: | ---: | ---: | ---: | --- |
| **`shrinkmaps`** | 62,075 | 62,075 | **70,778** | 62,075 | `mj` 58,862 + `tk` 3,213（**完全一致**）+ `gj` **8,703**（新マイグレーション `0008`） |
| **`components` (`mjdc`)** | 1,384,978 | 1,384,978 | **1,384,978** | **1,384,978** | **100.00% 完全一致** |
| `characters` | 310,341 | 319,764 | **319,764** | 297,269 | Unicode 18.0 + GJ **9,420** + UCS 未対応 MJ 図形 3 件 |
| `ivd_sequences` | 39,509 | 39,509 | **39,509** | 26,258 | IVD `2026-08-03` vs `2022-09-13` |
| `ids_entries` (`--include-ids`) | 92,555 | 92,555 | **92,555** | 88,475 | 固定版 `cjkvi-ids` (`86b4d161`) |
| `readings` | 137,818 | 244,833 | **244,833** | 369,966 | MJ `読み(参考)` +107,015。残差は主に ICU/CNS 由来 `bopomofo`/`hangul` |
| `meanings` | 23,310 | 23,310 | **23,310** | 217,270 | Unihan `kDefinition` のみ |
| `admin_codes` | 32,884 | 274,274 | **274,274** | 835,566 | `mj`/`koseki`/`juki`/`toki`/`x0213`/`jisx0212`/`joyo`/`jinmei`/`gj`/`gj_pua` |
| `ivs_admin_codes` | 0 | 36,713 | **36,713** | — | IVS 単位の `mj`/`koseki`/`juki`/`x0213`/`jisx0212` |
| `dict_refs` | 166,969 | 240,632 | **240,632** | 379,830 | `新大字典`/`日本語漢字辞典`/`大漢語林`/`大字源`/`大漢和` |
| `variant_edges` | 21,478 | 21,838 | **56,433** | 40,588 | GJ 代替 **8,703** (`base`) + MJ 代替 **25,892** (`mj-cc-by-sa`) |
| **`hentaigana`** | 0 | 299 | **412** | 399 | GJ **113** (`base`) + MJIH **299**（UCS 付き 286 完全一致 + 統合済み 13 行保持） |

### 代替マップ内訳（v3）

- **`search_shrinkmaps`**
  - `gj`（`base`）: **8,703**（区分1: 3,130 + 区分2: 5,573、区分3 未定義 472 除外）
  - `mj`（`mj-cc-by-sa`）: **58,862**
  - `tk`（`mj-cc-by-sa`）: **3,213**
- **`search_hentaigana`**（`search_hentaigana_onka` 425 件）
  - `base`（GJ 代替マップのひらがな変換先 `U+3040..=U+309F`）: **113**
  - `mj-cc-by-sa`（`MJIH00201.xlsx`）: **299**
- **`search_variant_edges`**（`gj-substitute-map` / `gj-substitute-map-mj`）
  - `gj-substitute-map` / `gj_substitution`（`base`）: **3,130**
  - `gj-substitute-map` / `gj_approximation`（`base`）: **5,573**
  - `gj-substitute-map-mj` / `mj_substitution`（`mj-cc-by-sa`）: **18,714**
  - `gj-substitute-map-mj` / `mj_approximation`（`mj-cc-by-sa`）: **7,178**

### 異体字クラスタ重複監査（`cluster_overlap` / v4）

- **共有文字**: **31,382 / 35,380**（v3 の 1,634 から **19.2 倍**）
- **同クラスタペア一致率**: **58,944 / 63,457（92.9%）**
- **代表例・最大クラスタサイズ**（肥大化なし）:
  - `斎` (`U+658E`): v3 **2 字** → v4 `base` **33 字** / `full` **53 字**
  - `辺` (`U+8FBA`): v4 `base` **23 字** / `full` **32 字**
  - 全データセット最大クラスタ: `base` **33 字** / `full` **53 字**
- **`variant_edges`**: **59,318**（v3: 56,433）、**`variant_closures`**: **176,972**（v3: 1,886）

---

## 4. 本番投入前に残る後続改善項目（更新: 2026-12-22）

1. **Mozc `variant_rule.txt` の採否レビュー（完了）**: `戝`/`財`、`劵`/`倦`、`偖`/`扠` を `CURATED_MOZC_SEPARATIONS` として分離し、間接迂回結合もクラスタ構築時に自動遮断するガードを追加済み。追加の境界ペアは編集環境（`editorial-preview`）から随時追記可能。
2. **`jinmei` の機械可読一次資料の選定**: e-Gov API v2 JSON では `別表第三` が JPEG 画像のみのため、現行は Unihan `kJinmeiyoKanji`（864 件）で `base` 層を補完済み。将来的に法務省公表のテキスト/PDF 原典が追加公開された際に差し替え可能。
3. **`cjkvi-ids` のライセンス最終確認**: 全量ビルド（92,555 件）ではオプトイン `--include-ids` として動作確認済み。公開配布時は CHISE 上流条件の再確認結果に従い `base` 層同梱可否を決定する。
4. **`MJIH00201` 統合済み 13 行の扱い（UI 案内追加済み）**: 現行の 412 件構成を維持しつつ、`/hentaigana` 画面上で UCS 未割当 / MJ 統合済み図形であることをバッジ・注記で明示するよう改善済み。
5. **頻度スコア・読み・混同字の拡張（完了）**: Unihan `kJapanese`（現代日本語かな読み）・`kFrequency`/`kGradeLevel`＋規格重みによる複合 `freq_score`、および UTS #39 `confusables.txt` パーサーを `moji-search-ingest` へ追加済み。


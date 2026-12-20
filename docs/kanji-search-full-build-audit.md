# 漢字検索再構築 全量ビルド・差分監査レポート

実施日: 2026-12-20
親仕様書: [漢字検索再構築仕様書](kanji-search-spec.md) · 前段レポート: [Phase 0 PoC・監査レポート](kanji-search-phase0-poc.md)

[`scripts/fetch_sources.py`](../scripts/fetch_sources.py) で SHA-256 を検証した固定原本 9 ソース（16 ファイル）を使い、`moji-search-ingest`（release ビルド）で全量ビルド・エクスポート・`gjs.db` との `eval-diff` 差分監査を実施した結果を記録します。

---

## 1. 取得・検証した固定原本（9 ソース / 16 ファイル）

すべて `scripts/fetch_sources.py --out <scratch>/originals` によりサイズおよび SHA-256 一致を確認済みです。

- `unicode-ucd` (`18.0.0`): `UnicodeData.txt`, `Blocks.txt`, `StandardizedVariants.txt`, `CJKRadicals.txt`
- `unicode-unihan` (`18.0.0`): `Unihan.zip`
- `unicode-ivd` (`2026-08-03`): `IVD_Sequences.txt`, `IVD_Collections.txt`
- `mj-shrink` (`1.2.0`): `MJSU.1.2.0.json`（CC BY-SA 2.1 JP）
- `toki-shrink` (`2015-09-30`): `TKSU0930.json`（CC BY-SA 2.1 JP）
- `mj-components` (`005.01`): `mjdc.zip`（同梱 XSD に CC BY 4.0 明記）
- `mozc-variants` (`6ae94251`): `variant_rule.txt`, `LICENSE`
- `opencc-variants` (`6aa8c54e`): `JPShinjitaiCharacters.txt`, `LICENSE`
- `cjkvi-ids` (`86b4d161`): `ids.txt`, `README.md`（オプトイン `--include-ids` で検証）

---

## 2. ビルド時間・サイズ・整合性

| 構成 | ビルド時間 (`release`) | SQLite サイズ | `integrity_check` | `foreign_key_check` | `mj-cc-by-sa` 帰属行数 |
| --- | ---: | ---: | --- | --- | ---: |
| `--layer base` | **8.03 秒** | 342 MiB | `ok` | 0 件 | **0** |
| `--layer all --include-ids` | **10.81 秒** | 371 MiB | `ok` | 0 件 | あり（`mj-shrink`, `toki-shrink`） |

### エクスポート結果（`--layer all --include-ids`）

- **Codemap JSON** (`export-codemap`): **353 Unicode ブロック** / 85 KiB
- **Relate ブラウザ向け `variants` スライス** (`export-relate --slice variants --layer base`):
  - ノード数: **16,813** / 辺数: **21,478**
  - JSON サイズ: 非圧縮 **4.39 MiB**（4,598,593 B） / **`gzip -9`: 0.40 MiB**（422,644 B）
  - 備考: Phase 0 の `@relate/relate-wasm` 実測（45,985 ノードでも 1.1 秒投入・P95 < 1.5 ms）を大幅に下回る軽量サイズで、ブラウザ Web Worker への配信に十分収まります。

---

## 3. `eval-diff` 差分監査（対 `gjs/data/output/gjs.db`）

| 指標 | `moji` (`2026-12-20-audit`) | `gjs.db` (基準) | 差分の理由 |
| --- | ---: | ---: | --- |
| **`shrinkmaps` (MJSU+TKSU)** | **62,075** | **62,075** | **100.00% 完全一致**（IPA 実データの配列形式 `{ "meta", "content": [...] }` 対応で一致） |
| **`components` (`mjdc`)** | **1,384,978** | **1,384,978** | **100.00% 完全一致** |
| `characters` | 310,341 | 297,269 | Unicode 18.0.0 vs 17.0.0 および範囲展開の差（+13,072） |
| `ivd_sequences` | 39,509 | 26,258 | IVD `2026-08-03` vs `2022-09-13`（全コレクション取り込み、+13,251） |
| `ids_entries` (`--include-ids`) | 92,555 | 88,475 | 固定版 `cjkvi-ids` (`86b4d161`) との版差（+4,080） |
| `readings` | 137,818 | 369,966 | `moji` は現時点で Unihan のみ。`mj-list` XLSX・ICU/CNS 等は後続パーサーで追加予定 |
| `meanings` | 23,310 | 217,270 | 同上（Unihan `kDefinition` のみ） |
| `admin_codes` | 32,884 | 835,566 | 同上（Unihan `kJIS0213`/`kCangjie` のみ。`mj-list` / `joyo` / `jinmei` / `gj-repertoire` を後続で取り込む） |
| `dict_refs` | 166,969 | 379,830 | 同上（Unihan 辞典索引のみ） |
| `variant_edges` | 21,478 | 40,588 | 現時点は Unihan 18.0 + OpenCC + Mozc のみ（MJ/戸籍/`v2n` 系未取り込み） |
| `hentaigana` | 0 | 399 | 固定原本 `MJIH00201-xlsx.zip` の XLSX パーサー未実装（TSV 入力には対応済み） |

### 候補エッジ内訳（`2026-12-20-audit`）

- `unicode-unihan` / `traditional_variant`: 7,354
- `unicode-unihan` / `simplified_variant`: 7,354
- `unicode-unihan` / `semantic_variant`: 4,362
- `unicode-unihan` / `specialized_semantic_variant`: 608
- `unicode-unihan` / `japanese_new_form`: 364（Unihan 18.0 全件一致）
- `unicode-unihan` / `variant_equivalent`: 180
- `mozc-variants` / `variant_equivalent`: 842
- `opencc-variants` / `variant_equivalent`: 414

### 異体字クラスタ重複監査（`cluster_overlap`）

- 共有文字: **1,634 / 1,646**（`moji` のみ 12 字: `𫸔`, `𫾟`, `侭`, `凅`, `堺`, `嬢`, `溌`, `舗`, `軅`, `軈`, `陂`, `靤`）
- 同クラスタペア一致率: **894 / 929（96.2%）**
- 不一致 **35 ペア** の主な内訳:
  1. **Unihan 18.0 `kJapaneseNewVariant` との差**: 例 `壹` (`U+58F9`)–`壱` (`U+58F1`)、`穩` (`U+7A69`)–`穏` (`U+7A4F`)。`gjs.db` では別クラスタ（553 vs 1562、2637 vs 4396）だが、Unihan 18.0・OpenCC・Mozc の三者すべてで新旧字体対応が一致。
  2. **`mozc-variants/variant_rule.txt` の非等価ペア（要キュレーション）**: 原ファイルに `戝\t財`、`劵\t倦`、`偖\t扠`、`偖\t扨` のように「異体字クラスタ上の同値ではないが入力補助で扱う組」が含まれており、現行インジェストが無条件で `variant_equivalent` として取り込んでいたことを検出。

---

## 4. 本番投入前に残る後続改善項目

1. **Mozc `variant_rule.txt` の採否レビュー**: `戝`/`財`、`劵`/`倦`、`偖`/`扠` 等のペアを `variant_cluster_separations`（または個別 `exclude` 判断）で分離する。
2. **追加一次資料パーサー**: `mj-list`（`mji.00602.xlsx`）、`mj-hentaigana`（`MJIH00201-xlsx.zip`）、`joyo` PDF、`jinmei` JSON、`gj-repertoire` PDF/XLSX の取り込みを追加し、行政コード・読み・変体仮名の網羅率を `gjs.db` 水準へ引き上げる。
3. **`cjkvi-ids` のライセンス最終確認**: 全量ビルド（92,555 件）ではオプトイン `--include-ids` として動作確認済み。公開配布時は CHISE 上流条件の再確認結果に従い `base` 層同梱可否を決定する。
